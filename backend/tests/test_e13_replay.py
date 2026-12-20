"""E1.3 replay tool (scripts/e13_replay.py): exact request matching against recorded captures, and miss behaviour.

Synthetic captures only: no model, no Docker, no frozen evidence.
"""

from __future__ import annotations

import importlib.util

import httpx
import pytest

from backend.app.config import settings
from backend.app.core.ollama_client import OllamaClient, OllamaUnavailable

from .conftest import REPO_ROOT


def _load():
    spec = importlib.util.spec_from_file_location("e13_replay_under_test", REPO_ROOT / "scripts" / "e13_replay.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _load()
T0 = 1767225600.0  # 2026-01-01T00:00:00Z
MODEL = "qwen2.5-coder:7b"


def _req(prompt="Solve this question", seed=7, **over):
    body = {"model": MODEL, "prompt": prompt, "stream": False, "system": "You are an expert",
            "options": {"temperature": 0.2, "top_p": settings.generation_top_p, "num_predict": 1200, "seed": seed},
            "format": "json"}
    body.update(over)
    return body


def _cap(seq, t, request, text):
    return {"seq": seq, "method": "POST", "path": "/api/generate", "status": 200, "t_start": T0 + t, "t_end": T0 + t + 3,
            "request": request, "response": {"model": MODEL, "response": text, "done": True}}


ATTEMPTS = [  # two attempts of 10 s each; second-resolution stamps, as the harness writes them
    {"item_id": "x", "attempt": 1, "started": "2026-01-01T00:00:00Z", "finished": "2026-01-01T00:00:10Z"},
    {"item_id": "y", "attempt": 1, "started": "2026-01-01T00:00:10Z", "finished": "2026-01-01T00:00:20Z"},
    {"item_id": "x", "attempt": 2, "started": "2026-01-01T00:00:20Z", "finished": "2026-01-01T00:00:30Z"},
]
# The same request in x#1 and x#2 got different answers (as a seeded model occasionally does); x#1 also asked
# a second question; seq 5 belongs to no attempt (a call of an attempt that was never written).
CAPTURES = [
    _cap(1, 1, _req(), "x1-first"),
    _cap(2, 5, _req(prompt="Second question"), "x1-second"),
    _cap(3, 11, _req(prompt="Y question"), "y1"),
    _cap(4, 21, _req(), "x2-first"),
    _cap(5, 40, _req(prompt="Stranded question"), "stranded"),
]


@pytest.fixture
def store():
    return R.ReplayStore(CAPTURES, ATTEMPTS)


def _text(entry):
    return entry["response"]["response"]


def test_captures_are_assigned_to_their_attempt_by_time_window(store):
    assert store.recorded_per_attempt == {("x", 1): 2, ("y", 1): 1, ("x", 2): 1}
    assert store.unassigned == [5] and store.ambiguous == []


def test_identical_request_is_answered_from_the_running_attempt(store):
    store.begin(("x", 1))
    assert _text(store.lookup(_req())) == "x1-first"
    assert _text(store.lookup(_req(prompt="Second question"))) == "x1-second"
    store.begin(("x", 2))
    assert _text(store.lookup(_req())) == "x2-first"       # not x#1's answer to the same request
    assert {s["source"] for s in store.served} == {"attempt"}
    assert store.unused_for(("x", 1)) == 0 and store.unused_for(("x", 2)) == 0


def test_key_order_does_not_matter_but_every_field_does(store):
    store.begin(("x", 1))
    reordered = dict(reversed(list(_req().items())))
    assert _text(store.lookup(reordered)) == "x1-first"
    for changed in (_req(seed=8), _req(options={**_req()["options"], "temperature": 0.6}),
                    _req(options={**_req()["options"], "num_predict": 1199}), _req(system="other"),
                    _req(format=None), _req(model="other:7b"), _req(stream=True), _req(prompt="Solve this question ")):
        assert store.lookup(changed) is None
    assert len(store.misses) == 8
    assert all(m["source"] == "miss" and m["item_id"] == "x" and m["attempt"] == 1 for m in store.misses)


def test_miss_records_the_prompt_head(store):
    store.begin(("y", 1))
    long_prompt = "Q" * 500
    assert store.lookup(_req(prompt=long_prompt)) is None
    assert store.misses[0]["prompt_head"] == "Q" * 200


def test_a_request_recorded_elsewhere_in_the_set_is_a_fallback_not_a_miss(store):
    store.begin(("y", 1))
    assert _text(store.lookup(_req(prompt="Second question"))) == "x1-second"
    assert _text(store.lookup(_req(prompt="Stranded question"))) == "stranded"
    assert [s["source"] for s in store.served] == ["set-fallback", "set-fallback"]
    assert store.misses == []
    assert store.unused_for(("y", 1)) == 1                  # y#1's own recorded call was not made


def test_repeat_of_a_used_up_recording_serves_the_last_one_again(store):
    store.begin(("y", 1))
    assert _text(store.lookup(_req(prompt="Y question"))) == "y1"
    assert _text(store.lookup(_req(prompt="Y question"))) == "y1"
    assert [s["source"] for s in store.served] == ["attempt", "attempt-repeat"]


@pytest.fixture
def server(store):
    srv = R.start_server(store, MODEL)
    yield store, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def test_server_returns_the_recorded_response_to_the_real_client(server):
    store, host = server
    store.begin(("x", 1))
    client = OllamaClient(host=host, model=MODEL)
    out = client.generate("Solve this question", system="You are an expert", temperature=0.2, max_tokens=1200, seed=7)
    assert out == "x1-first"
    assert client.status().model_available


def test_unrecorded_request_makes_the_client_raise_unavailable_without_retry(server):
    store, host = server
    store.begin(("x", 1))
    client = OllamaClient(host=host, model=MODEL)
    with pytest.raises(OllamaUnavailable):
        client.generate("Solve this question", system="You are an expert", temperature=0.2, max_tokens=1200, seed=99)
    assert len(store.served) == 1 and len(store.misses) == 1   # 4xx: the client did not retry
    resp = httpx.post(f"{host}/api/generate", json=_req(seed=123))
    assert 400 <= resp.status_code < 500
