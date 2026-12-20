"""P3-A4 fix_coding_contradicted: A3-D8 and A3-D3.

A coding key the checker saw contradicted, or a question whose premise is false, is
regenerated and, if it never clears, excluded - never delivered as merely "unverifiable".
Deterministic: the validator is replaced by scripted AnswerValidation results whose
failure_reason strings are the ones answers/validator.py produces.
"""

from __future__ import annotations

import inspect

import pytest

from backend.app.answers import validator as answer_validator
from backend.app.ps8 import assessment as A
from backend.app.schemas import AnswerValidation

from .test_assessment import RoutingFake, request

SPLIT = ("the first reference contradicts the answer on 2 of 6 inputs and another reference agrees with the "
         "answer; with the references split, the answer is not passed")
UNSETTLED = ("the answer and the independent reference disagree on 3 of 5 inputs and the other references "
             "did not settle it")


def _script(monkeypatch, outcomes):
    seq = iter(outcomes)
    calls = []

    def fake(candidate, seed, reference, client=None):
        calls.append(candidate.question)
        status, method, reason = next(seq)
        return AnswerValidation(status=status, method=method, tests_run=6, tests_passed=4, failure_reason=reason)
    monkeypatch.setattr(A.answer_validator, "validate_answer", fake)
    return calls


def _run():
    return A.generate_assessment(request(total_questions=1, question_types=["coding"], verify_answer_keys=True),
                                 client=RoutingFake())


@pytest.mark.answer_verification
@pytest.mark.parametrize("reason", [SPLIT, UNSETTLED, "the answer's query and the reference disagree on 2 dataset(s)",
                                    "the answer and the independent calculation disagree and a second calculation did "
                                    "not settle it"])
def test_contradicted_key_is_never_delivered_as_unverifiable(temp_data_dir, monkeypatch, reason):
    calls = _script(monkeypatch, [("UNVERIFIABLE", "execution", reason)] * 3)
    asmt, fatal = _run()
    assert fatal is None and asmt.questions == []
    assert len(calls) == 1 + A.MAX_RETRIES  # regenerated, then excluded
    [miss] = asmt.summary.shortfall
    assert "contradicted by an independent reference" in miss.reason


@pytest.mark.answer_verification
def test_contradicted_then_pass_is_delivered_verified(temp_data_dir, monkeypatch):
    _script(monkeypatch, [("UNVERIFIABLE", "execution", SPLIT), ("PASS", "execution", None)])
    asmt, _ = _run()
    [q] = asmt.questions
    assert q.answer_check.status == "verified" and asmt.timings_ms["regenerations"] == 1


@pytest.mark.answer_verification
def test_false_premise_is_regenerated_then_excluded(temp_data_dir, monkeypatch):
    calls = _script(monkeypatch, [("SKIPPED", "premise", "the question's premise is false: the code is correct")] * 3)
    asmt, _ = _run()
    assert asmt.questions == [] and len(calls) == 3
    assert "the question is defective" in asmt.summary.shortfall[0].reason


@pytest.mark.answer_verification
@pytest.mark.parametrize("status,method,reason", [
    ("UNVERIFIABLE", "execution", "no independent reference could be produced for this question"),
    ("UNVERIFIABLE", "execution", "only 2 usable test input(s); at least 3 are needed"),
    ("UNVERIFIABLE", "execution", "the sandbox could not run the check: docker down"),
    ("UNVERIFIABLE", "execution", "the answer works on plain Python lists, but the question defines nodes"),
    ("SKIPPED", "none", "answer verification is disabled"),
])
def test_other_unverifiable_outcomes_are_still_delivered_honestly(temp_data_dir, monkeypatch, status, method, reason):
    _script(monkeypatch, [(status, method, reason)])
    asmt, _ = _run()
    [q] = asmt.questions
    assert q.answer_check.status == "unverifiable" and q.answer_check.reason == reason


def test_the_matched_phrases_are_the_validators_own():
    # Guard against drift: the two disputed-input reasons are produced by the validator.
    src = inspect.getsource(answer_validator)
    assert "the first reference contradicts the answer on" in src
    assert "the answer and the independent reference disagree on" in src
    assert "the answer's query and the reference disagree on" in src
    assert "the answer and the independent calculation disagree" in src
    assert A._CONTRADICTED_RE.match(SPLIT) and A._CONTRADICTED_RE.match(UNSETTLED)
