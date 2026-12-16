"""Phase 3 M2: the progress stream says which real step is running.

Progress events only - these tests pin the order of the stages the UI labels, and that
an answer repair is never reported as a question regeneration. No decision changes.
"""

from __future__ import annotations

import json
import shutil

import pytest

from backend.app import demo, pipeline
from backend.app.answers import validator as answer_validator
from backend.app.answers.sandbox import sandbox
from backend.app.schemas import AnswerValidation

from .conftest import REPO_ROOT, FakeOllama
from .test_answer_validation import PRIME_CODE, PRIME_Q, PRIME_SEED, PRIME_WRONG_LOOP, _reply

PER_ATTEMPT = {"generating", "validating", "verifying", "checking_answer", "regenerating", "repairing_answer"}


def _stages(events):
    return [e["stage"] for e in events]


def _run(monkeypatch, replies, validate, **kw):
    """One variation through the real pipeline; the answer validator is scripted so no
    sandbox is needed. Returns (events, result)."""
    monkeypatch.setattr(sandbox, "status", lambda refresh=False: (True, "ok"))
    monkeypatch.setattr("backend.app.ps8.generation_engine.ollama", FakeOllama(replies))
    monkeypatch.setattr(answer_validator, "validate_answer", validate)
    events: list[dict] = []
    _seed, results, _summary, _timings, _warnings = pipeline.run_pipeline(
        PRIME_SEED, "programming", 1, use_llm_parser=False, persist=False,
        progress=events.append, **kw,
    )
    return events, results[0]


@pytest.mark.answer_verification
def test_an_answer_repair_reports_each_gate_and_is_never_called_a_regeneration(monkeypatch, temp_data_dir):
    verdicts = iter([
        AnswerValidation(status="FAIL", method="execution", language="python", tests_run=10,
                         tests_passed=8, tests_failed=2, failure_reason="fails 2 of 10 test inputs"),
        AnswerValidation(status="PASS", method="execution", language="python", tests_run=10, tests_passed=10),
    ])
    repaired = json.dumps({"answer_key": PRIME_CODE, "test_cases": [{"input": "9", "expected_output": "False"}]})
    events, item = _run(monkeypatch, [_reply(PRIME_Q, PRIME_WRONG_LOOP), repaired],
                        lambda *a, **k: next(verdicts))

    assert _stages(events) == [
        "parsing_seed",
        "generating", "validating", "verifying", "checking_answer",
        "repairing_answer", "validating", "verifying", "checking_answer",
        "decided",
    ]
    # The stage matches what the backend recorded: the question was kept.
    assert item.regeneration_history[0]["action"] == "repair answer"
    assert item.candidate.question == PRIME_Q
    # The first evaluation is attempt 1; the repair and its re-check are attempt 2.
    per_attempt = [(e["stage"], e["attempt"]) for e in events if e["stage"] in PER_ATTEMPT]
    assert per_attempt == [
        ("generating", 1), ("validating", 1), ("verifying", 1), ("checking_answer", 1),
        ("repairing_answer", 2), ("validating", 2), ("verifying", 2), ("checking_answer", 2),
    ]
    assert all(e["variation"] == 1 and e["total"] == 1 for e in events if e["stage"] in PER_ATTEMPT)


@pytest.mark.answer_verification
def test_a_skipped_answer_check_is_never_reported_as_running(monkeypatch, temp_data_dir):
    drift = "Write a Python function that returns the factorial of n."
    good = "def factorial(n):\n    out = 1\n    for i in range(2, n + 1):\n        out *= i\n    return out"
    events, item = _run(monkeypatch, [_reply(drift, good)],
                        lambda *a, **k: pytest.fail("a question that failed PS8 must not have its answer checked"),
                        enable_regeneration=False)
    assert item.answer_validation.status == "SKIPPED"
    assert _stages(events) == ["parsing_seed", "generating", "validating", "verifying", "decided"]


@pytest.fixture
def demo_data(temp_data_dir):
    shutil.copytree(REPO_ROOT / "data" / "demo", temp_data_dir / "demo")
    return temp_data_dir


def test_a_question_regeneration_is_reported_as_one(demo_data):
    # The Demo scenario: PS2 rejects attempt 1, the question is regenerated, attempt 2
    # passes. Answer checks are off in Demo Mode, so none is reported.
    events: list[dict] = []
    demo.run_demo(progress=events.append)
    assert _stages(events) == [
        "parsing_seed",
        "generating", "validating", "verifying",
        "regenerating", "validating", "verifying",
        "decided",
    ]
    per_attempt = [(e["stage"], e["attempt"]) for e in events if e["stage"] in PER_ATTEMPT]
    assert [a for _s, a in per_attempt] == [1, 1, 1, 2, 2, 2]
