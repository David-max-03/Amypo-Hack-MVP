"""Tier 1 hardening (final-phase review A5 / A2 / A3 findings): each test pins one fix.

A5-H1 oversized subtopic list rejected by size before the quadratic validator
A2-7  whitespace-only /verify response_text -> 422
A5-M3 since_hours beyond a finite bound -> 422, never 500
A5-M4 a corrupt store is preserved aside, never silently overwritten
A5-M5 question-bank CSV export neutralises spreadsheet formulas
A3-D1 one transient model error does not discard an assessment; a model that stays down still fails it
A5-M1 request bodies must be declared JSON (415 otherwise); Compose publishes on loopback only
A4-3  Compose defaults to generation concurrency 4
"""

from __future__ import annotations

import csv
import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core import storage
from backend.app.core.ollama_client import OllamaUnavailable
from backend.app.main import app
from backend.app.ps8 import assessment as A
from backend.app.schemas import VerifyRequest

from .test_assessment import RoutingFake, request

API = "/api/v1"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(temp_data_dir):
    return TestClient(app, raise_server_exceptions=False)


# ---- A5-H1 -------------------------------------------------------------
def test_oversized_subtopic_list_is_rejected_quickly():
    started = time.perf_counter()
    with pytest.raises(Exception):
        request(subtopics=[f"s{i}" for i in range(16000)])
    assert time.perf_counter() - started < 0.5


def test_ten_unique_subtopics_still_accepted_and_duplicates_still_collapse():
    assert len(request(subtopics=[f"topic {i}" for i in range(10)]).subtopics) == 10
    assert request(subtopics=["Merge sort", "merge sort", "Quick sort"]).subtopics == ["Merge sort", "Quick sort"]
    with pytest.raises(Exception):
        request(subtopics=[f"topic {i}" for i in range(11)])


# ---- A2-7 --------------------------------------------------------------
@pytest.mark.parametrize("text", ["   ", "\n\t  ", "   "])
def test_whitespace_only_response_text_is_rejected(text):
    with pytest.raises(Exception):
        VerifyRequest(response_text=text)


def test_whitespace_only_verify_is_422_and_real_text_still_200(client):
    assert client.post(API + "/verify", json={"response_text": "   \n\t "}).status_code == 422
    r = client.post(API + "/verify", json={"response_text": "Binary search runs in O(log n) time on a sorted array."})
    assert r.status_code == 200 and r.json()["verdict"]


# ---- A5-M3 -------------------------------------------------------------
@pytest.mark.parametrize("path", ["/validation-reports?since_hours=1e308", "/validation-reports?since_hours=inf",
                                  "/validation-reports/stats?since_hours=1e308", "/validation-reports/stats?since_hours=876001"])
def test_out_of_range_since_hours_is_422(client, path):
    assert client.get(API + path).status_code == 422


def test_reasonable_since_hours_still_works(client):
    assert client.get(API + "/validation-reports?since_hours=24").status_code == 200
    assert client.get(API + "/validation-reports/stats?since_hours=876000").status_code == 200


# ---- A5-M4 -------------------------------------------------------------
def test_corrupt_store_is_preserved_not_overwritten(temp_data_dir):
    path = temp_data_dir / "question_bank.json"
    good = json.dumps({"questions": [{"id": f"q{i}", "question": "x"} for i in range(5)]})
    path.write_text(good[:-3])  # truncated, e.g. disk full
    storage.save_accepted_question({"id": "new", "question": "y"})
    backups = [p for p in temp_data_dir.iterdir() if p.name.startswith("question_bank.json.corrupt-")]
    assert len(backups) == 1 and backups[0].read_text() == good[:-3]  # the old bytes survive untouched
    assert [q["id"] for q in json.loads(path.read_text())["questions"]] == ["new"]


def test_non_utf8_store_does_not_crash_reads(client, temp_data_dir):
    (temp_data_dir / "question_bank.json").write_bytes(b'{"questions": ["\xff\xfe"]}')
    assert client.get(API + "/questions").status_code == 200
    assert any(p.name.startswith("question_bank.json.corrupt-") for p in temp_data_dir.iterdir())


# ---- A5-M5 -------------------------------------------------------------
def test_bank_csv_export_neutralises_formulas(client):
    formulas = ["=HYPERLINK(\"http://evil.example\",\"x\")", "+1+cmd|' /C calc'!A0", "-2+3", "@SUM(1+1)"]
    for i, f in enumerate(formulas):
        storage.save_accepted_question({"id": f"q{i}", "question": f, "answer_key": f, "topic": f})
    rows = list(csv.reader(io.StringIO(client.get(API + "/export", params={"fmt": "csv"}).text)))[1:]
    assert len(rows) == len(formulas)
    assert all(not cell.startswith(("=", "+", "-", "@")) for row in rows for cell in row)
    assert any(cell == "'=HYPERLINK(\"http://evil.example\",\"x\")" for row in rows for cell in row)


def test_bank_json_export_keeps_raw_values(client):
    storage.save_accepted_question({"id": "q1", "question": "=1+1"})
    assert client.get(API + "/export", params={"fmt": "json"}).json()["questions"][0]["question"] == "=1+1"


# ---- A3-D1 -------------------------------------------------------------
class _FailOnce(RoutingFake):
    """Raises OllamaUnavailable on the n-th generation call only (a transient error or one timeout)."""

    def __init__(self, fail_call: int, **kw):
        super().__init__(**kw)
        self.fail_call, self.calls = fail_call, 0

    def generate(self, prompt, **kw):
        with self.lock:
            self.calls += 1
            n = self.calls
        if n == self.fail_call:
            raise OllamaUnavailable("HTTP 500 (transient)")
        return super().generate(prompt, **kw)


def test_one_transient_model_error_does_not_discard_the_assessment(temp_data_dir):
    asmt, fatal = A.generate_assessment(request(total_questions=4), client=_FailOnce(fail_call=3))
    assert fatal is None
    assert asmt.summary.generated == 4 and asmt.summary.shortfall == []


def test_a_model_that_stays_down_still_fails_the_run(temp_data_dir):
    asmt, fatal = A.generate_assessment(request(total_questions=2), client=RoutingFake(fail=True))
    assert fatal and "Local model unavailable" in fatal
    assert asmt.summary.generated == 0


# ---- A5-M1 -------------------------------------------------------------
def test_body_without_json_content_type_is_refused(client):
    r = client.post(API + "/verify", content=b'{"response_text": "hello there"}',
                    headers={"Content-Type": "text/plain", "Origin": "https://evil.example"})
    assert r.status_code == 415
    r = client.post(API + "/verify", content=b'{"response_text": "hello there"}')  # no Content-Type at all
    assert r.status_code == 415


def test_json_bodies_and_bodyless_posts_still_work(client):
    assert client.post(API + "/verify", json={"response_text": "Binary search halves the range."}).status_code == 200
    r = client.post(API + "/verify", content=b'{"response_text": "Binary search halves the range."}',
                    headers={"Content-Type": "application/json; charset=utf-8"})
    assert r.status_code == 200
    assert client.post(API + "/jobs/does-not-exist/cancel").status_code == 404  # no body: not a 415


def test_compose_publishes_on_loopback_only_with_concurrency_4():
    text = (REPO / "docker-compose.yml").read_text()
    assert '"127.0.0.1:8000:8000"' in text and '"127.0.0.1:5173:80"' in text
    assert "AMYPO_GENERATION_CONCURRENCY: ${AMYPO_GENERATION_CONCURRENCY:-4}" in text
