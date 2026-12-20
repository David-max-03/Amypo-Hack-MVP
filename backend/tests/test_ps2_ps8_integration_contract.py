"""P3-A6: the PS8 -> PS2 -> answer-verification -> decision -> store integration contract.

These tests pin the cross-module guarantees the integrated application depends on:

* a failed (or unconfirmed) gate can never come out as PASS, by any path;
* verification results stay attached to the right candidate, with one ID shared by the
  job, the validation report, the review item, the bank entry and the export;
* human approval keeps the machine's verification history;
* the bank export carries the answer-verification status and the review provenance;
* the PS8-only /generate path never writes to the bank or the review queue.

No model is called: generation is scripted and, where a test is about how the gates
combine, the gates themselves are replaced with fixed results.
"""

from __future__ import annotations

import csv
import io
import itertools

import pytest
from fastapi.testclient import TestClient

from backend.app import pipeline
from backend.app.config import settings
from backend.app.core import storage
from backend.app.decision.decision_engine import decide
from backend.app.main import app
from backend.app.schemas import (
    AnswerValidation,
    EvidenceItem,
    FlaggedSpan,
    PremiseValidation,
    ReliabilityVerification,
    StructuralValidation,
)
from backend.tests.conftest import FakeOllama, candidate_json

SEED_TEXT = "Write a function to reverse a singly linked list."
GOOD_VARIATION = (
    "A music app stores its play queue as a singly linked list of track nodes. "
    "Implement a routine that reverses the queue so the last track plays first, "
    "rewiring the existing nodes rather than allocating a new queue."
)


@pytest.fixture(autouse=True)
def _no_live_seed_parse(monkeypatch):
    """The job path parses the seed with the model; keep it offline (heuristic parse)."""
    from backend.app.core.ollama_client import OllamaUnavailable

    class DeadOllama:
        def generate(self, *a, **k):
            raise OllamaUnavailable("offline test")

    monkeypatch.setattr("backend.app.ps8.seed_parser.ollama", DeadOllama())


# ----------------------------------------------------------------------
# Fixed gate results
# ----------------------------------------------------------------------
def structural(passed: bool) -> StructuralValidation:
    return StructuralValidation(
        concept_preserved=passed, difficulty_match=True, is_duplicate=not passed,
        meaningful_variation=True, passed=passed, semantic_similarity=0.5,
        lexical_similarity=0.2, concept_overlap=0.5, difficulty_delta=0.0,
        reasons=[] if passed else ["near-duplicate of the seed"],
    )


def reliability(verdict: str, score: float, halluc: float) -> ReliabilityVerification:
    return ReliabilityVerification(
        reliability_score=score, confidence_score=0.6, hallucination_probability=halluc,
        verdict=verdict,
        flagged_spans=[FlaggedSpan(text="rewiring", reason="unsupported claim")],
        evidence=[EvidenceItem(claim="rewiring", supported=False, status="unsupported",
                               similarity=0.3, keyword_grounding=0.1)],
        reasons=[f"fixed {verdict}"],
    )


def answer(status: str, premise: str | None = None) -> AnswerValidation:
    return AnswerValidation(
        status=status, method="execution", tests_run=3, tests_passed=3 if status == "PASS" else 1,
        failure_reason=None if status == "PASS" else f"fixed {status}",
        premise=PremiseValidation(status=premise, reason=f"premise {premise}") if premise else None,
    )


# ----------------------------------------------------------------------
# 1. No combination of gate results that contains a failure becomes PASS
# ----------------------------------------------------------------------
VERDICTS = ["trustworthy", "partially_reliable", "unverifiable", "misleading", "fabricated"]


def _all_combinations():
    structurals = [None, structural(True), structural(False)]
    reliabilities = [None] + [
        reliability(v, s, h) for v in VERDICTS for s in (0.3, 0.5, 0.72, 0.9) for h in (0.1, 0.5)
    ]
    answers = [None] + [
        answer(a, p) for a in ("PASS", "FAIL", "UNVERIFIABLE", "SKIPPED")
        for p in (None, "TRUE", "FALSE", "UNVERIFIABLE")
    ]
    return itertools.product(structurals, reliabilities, answers)


def test_decide_never_passes_a_failed_or_unconfirmed_gate():
    checked = passes = 0
    for st, rel, ans in _all_combinations():
        result = decide(st, rel, ans)
        checked += 1
        if result.decision != "PASS":
            continue
        passes += 1
        assert st is not None and st.passed
        assert rel is not None
        assert rel.verdict not in {"misleading", "fabricated", "unverifiable"}
        assert rel.reliability_score >= settings.pass_reliability_min
        assert rel.hallucination_probability <= settings.pass_max_hallucination_probability
        if ans is not None:
            assert ans.status not in {"FAIL", "UNVERIFIABLE"}
            if ans.premise is not None:
                assert ans.premise.status not in {"FALSE", "UNVERIFIABLE"}
    assert checked == 3 * 41 * 17 and passes > 0


def test_answer_status_skipped_does_not_block_a_pass_documented_gap():
    """SKIPPED means 'not run' (demo mode or verification switched off): the question
    decision stands. This is the one way a PASS carries no answer verification, so it
    is pinned here and the PASS reason must not claim the answer was verified."""
    result = decide(structural(True), reliability("trustworthy", 0.9, 0.1), answer("SKIPPED"))
    assert result.decision == "PASS"
    assert not any(r.startswith("Answer verified") for r in result.reasons)


# ----------------------------------------------------------------------
# 2. Through the real pipeline loop: a failing answer never ends as PASS
# ----------------------------------------------------------------------
@pytest.fixture
def fixed_gates(monkeypatch):
    """Structural PASS and PS2 trustworthy for every candidate; the answer result is
    whatever the test sets. Generation is scripted with an endless good variation."""
    state = {"answer": answer("FAIL")}

    class EndlessOllama(FakeOllama):
        def generate(self, prompt, **kwargs):
            self.prompts.append(prompt)
            self.calls += 1
            return candidate_json(GOOD_VARIATION)

    monkeypatch.setattr("backend.app.ps8.generation_engine.ollama", EndlessOllama([]))
    monkeypatch.setattr(pipeline, "validate_candidate", lambda *a, **k: structural(True))
    monkeypatch.setattr(pipeline.ps2_engine, "verify_candidate",
                        lambda c: reliability("trustworthy", 0.9, 0.1))
    monkeypatch.setattr(pipeline.answer_validator, "validate_answer",
                        lambda *a, **k: state["answer"].model_copy(deep=True))
    monkeypatch.setattr(pipeline.generation_engine, "repair_answer",
                        lambda seed, candidate, **k: candidate.model_copy(update={"answer_key": candidate.answer_key + "\n# repaired"}))
    monkeypatch.setattr(pipeline.sandbox, "status", lambda *a, **k: (True, "fake"))
    return state


@pytest.mark.parametrize("regenerate,expected", [(True, "REVIEW"), (False, "REJECT")])
def test_persistently_failing_answer_is_never_passed(temp_data_dir, fixed_gates, regenerate, expected):
    fixed_gates["answer"] = answer("FAIL")
    _s, results, summary, _t, _w = pipeline.run_pipeline(
        SEED_TEXT, "programming", 2, use_llm_parser=False, persist=True,
        verify_answers=True, enable_regeneration=regenerate,
    )
    assert [r.decision for r in results] == [expected, expected]
    assert summary.passed == 0 and storage.load_question_bank() == []
    for r in results:
        assert r.answer_validation.status == "FAIL"
        if regenerate:
            assert r.attempts == settings.max_regeneration_attempts + 1
            assert {h["action"] for h in r.regeneration_history} <= {"repair answer", "regenerate question"}


def test_unverifiable_answer_goes_to_review_not_bank(temp_data_dir, fixed_gates):
    fixed_gates["answer"] = answer("UNVERIFIABLE")
    _s, results, _sum, _t, _w = pipeline.run_pipeline(
        SEED_TEXT, "programming", 1, use_llm_parser=False, persist=True, verify_answers=True,
    )
    assert results[0].decision == "REVIEW"
    assert storage.load_question_bank() == []
    queued = storage.load_review_queue()[-1]
    assert queued["answer_validation"]["status"] == "UNVERIFIABLE"
    assert any("could not be verified" in r for r in queued["review_reasons"])


def test_false_premise_is_rejected_and_regenerated(temp_data_dir, fixed_gates):
    fixed_gates["answer"] = answer("SKIPPED", premise="FALSE")
    _s, results, _sum, _t, _w = pipeline.run_pipeline(
        SEED_TEXT, "programming", 1, use_llm_parser=False, persist=False, verify_answers=True,
    )
    assert results[0].decision == "REVIEW"  # still false at the cap -> a human decides
    assert {h["action"] for h in results[0].regeneration_history} == {"regenerate question (false premise)"}


# ----------------------------------------------------------------------
# 3. One ID from job to report, review item, bank entry and export
# ----------------------------------------------------------------------
@pytest.fixture
def client(temp_data_dir):
    return TestClient(app)


def _run_job(client, count: int) -> dict:
    from backend.app.jobs import jobs

    started = client.post("/api/v1/jobs", json={
        "seed_question": SEED_TEXT, "subject_area": "programming", "count": count,
    })
    assert started.status_code == 202
    assert jobs.wait_idle(timeout=60)
    return client.get(f"/api/v1/jobs/{started.json()['job_id']}").json()


@pytest.mark.answer_verification
def test_ids_are_consistent_across_job_report_review_bank_and_export(client, fixed_gates):
    fixed_gates["answer"] = answer("UNVERIFIABLE")
    job = _run_job(client, 2)
    assert job["status"] == "completed"
    job_ids = [r["candidate"]["id"] for r in job["results"]]
    assert len(set(job_ids)) == 2

    reports = client.get(f"/api/v1/validation-reports?job_id={job['job_id']}").json()["reports"]
    assert sorted(r["candidate_id"] for r in reports) == sorted(job_ids)
    by_id = {r["candidate_id"]: r for r in reports}
    for res in job["results"]:
        rep = by_id[res["candidate"]["id"]]
        assert rep["decision"] == res["decision"]
        assert rep["answer_validation"]["status"] == res["answer_validation"]["status"]
        assert rep["reliability_verification"]["verdict"] == res["reliability_verification"]["verdict"]

    queue = client.get("/api/v1/review-queue").json()["items"]
    assert sorted(i["id"] for i in queue) == sorted(job_ids)
    assert {i["job_id"] for i in queue} == {job["job_id"]}

    target = job_ids[0]
    assert client.post(f"/api/v1/review-queue/{target}/approve", json={"note": "checked"}).status_code == 200
    bank = client.get("/api/v1/questions").json()["questions"]
    assert [q["id"] for q in bank] == [target]
    exported = client.get("/api/v1/export?fmt=json").json()["questions"]
    assert [q["id"] for q in exported] == [target]
    rows = list(csv.DictReader(io.StringIO(client.get("/api/v1/export?fmt=csv").text)))
    assert [r["id"] for r in rows] == [target]
    # the report written at decision time is still findable by the same id
    assert target in {r["candidate_id"] for r in client.get("/api/v1/validation-reports").json()["reports"]}


# ----------------------------------------------------------------------
# 4. Approval keeps the verification history
# ----------------------------------------------------------------------
@pytest.mark.answer_verification
def test_approval_keeps_the_verification_history(client, fixed_gates):
    fixed_gates["answer"] = answer("UNVERIFIABLE")
    _run_job(client, 1)
    queued = client.get("/api/v1/review-queue").json()["items"][0]
    client.post(f"/api/v1/review-queue/{queued['id']}/approve", json={"note": "ok"})
    banked = client.get("/api/v1/questions").json()["questions"][0]
    for key in ("answer_validation", "regeneration_history", "review_reasons", "flagged_spans",
                "evidence", "reliability_score", "verdict", "hallucination_probability", "attempts",
                "job_id", "structural_reasons"):
        assert banked[key] == queued[key], key
    assert banked["review_decision"] == "approve" and banked["review_note"] == "ok"
    assert banked["answer_validation"]["status"] == "UNVERIFIABLE"  # not rewritten as verified


# ----------------------------------------------------------------------
# 5. The bank export says whether the answer was verified, and who decided
# ----------------------------------------------------------------------
@pytest.mark.answer_verification
def test_bank_csv_export_carries_answer_status_and_review_provenance(client, fixed_gates):
    fixed_gates["answer"] = answer("PASS")
    _run_job(client, 1)                      # machine PASS, answer verified
    fixed_gates["answer"] = answer("UNVERIFIABLE")
    _run_job(client, 1)                      # REVIEW, then a human approves it
    queued = client.get("/api/v1/review-queue").json()["items"][0]
    client.post(f"/api/v1/review-queue/{queued['id']}/approve")

    rows = list(csv.DictReader(io.StringIO(client.get("/api/v1/export?fmt=csv").text)))
    assert len(rows) == 2
    for col in ("answer_status", "answer_method", "machine_decision", "review_decision", "job_id"):
        assert col in rows[0], col
    machine, human = rows
    assert (machine["decision"], machine["machine_decision"], machine["answer_status"]) == ("PASS", "PASS", "PASS")
    assert machine["review_decision"] == ""
    assert (human["decision"], human["machine_decision"], human["answer_status"]) == ("PASS", "REVIEW", "UNVERIFIABLE")
    assert human["review_decision"] == "approve"


# ----------------------------------------------------------------------
# 6. The PS8-only /generate path cannot put anything into the bank
# ----------------------------------------------------------------------
def test_ps8_only_generate_never_writes_bank_or_review(client, monkeypatch):
    from backend.app.ps8 import seed_parser

    monkeypatch.setattr("backend.app.api.routes_ps8.seed_parser.parse_seed",
                        lambda text, domain: seed_parser.heuristic_parse(text, domain))
    monkeypatch.setattr("backend.app.ps8.generation_engine.ollama",
                        FakeOllama([candidate_json(GOOD_VARIATION)]))
    resp = client.post("/api/v1/generate", json={"seed_question": SEED_TEXT, "domain": "programming",
                                                  "count": 1, "regenerate": False})
    assert resp.status_code == 200
    assert storage.load_question_bank() == [] and storage.load_review_queue() == []
    assert storage.read_json("validation_report.json")["reports"] == []


# ----------------------------------------------------------------------
# 7. A failed job says so in its stage, not "complete"
# ----------------------------------------------------------------------
def test_failed_job_reports_failed_stage(client, monkeypatch):
    from backend.app.core.ollama_client import OllamaUnavailable

    class DeadOllama:
        def generate(self, *a, **k):
            raise OllamaUnavailable("Could not reach Ollama at http://127.0.0.1:1")

    monkeypatch.setattr("backend.app.ps8.generation_engine.ollama", DeadOllama())
    job = _run_job(client, 1)
    assert job["status"] == "failed"
    assert job["current_stage"] == "failed"
    assert job["errors"]
