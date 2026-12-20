"""PS8 assessment generation: allocation, validation, retries, answer checks, API, export.

No live model: a routing fake answers generation and solver prompts by their content.
"""

from __future__ import annotations

import csv
import io
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.core.ollama_client import OllamaUnavailable
from backend.app.main import app
from backend.app.ps8 import assessment as A
from backend.app.schemas import AnswerValidation, EvidenceItem, ReliabilityVerification

# Distinct vocabulary per generated item, so the fake never trips the duplicate check.
WORDS = [
    "stack overflow recursion depth", "hash collision chaining buckets", "binary heap priority sift",
    "graph traversal breadth queue", "dynamic programming memo table", "sorting stability merge runs",
    "tree rotation balance height", "string matching prefix automaton", "bit masking subsets parity",
    "sliding window maximum deque", "union find path compression", "matrix exponent fibonacci power",
    "trie autocomplete children nodes", "interval scheduling greedy finish", "topological order dependencies",
    "shortest path dijkstra weights", "linked cycle detection floyd", "binary search rotated array",
    "bloom filter false positives", "lru cache eviction policy",
]


def mcq(i: int, key: str = "Alpha option") -> dict:
    return {"question": f"Which statement about {WORDS[i % len(WORDS)]} is correct?",
            "options": ["Alpha option", "Bravo option", "Charlie option", "Delta option"],
            "answer_key": key, "explanation": "Because.", "subtopic": "Basics"}


def blank(i: int, key: str = "pointer") -> dict:
    return {"question": f"In {WORDS[i % len(WORDS)]}, the ____ is updated each step.",
            "answer_key": key, "explanation": "By definition.", "subtopic": "Terms"}


def coding(i: int, key: str = "def solve(xs):\n    return sorted(xs)") -> dict:
    return {"question": f"Write a Python function solve(xs) for {WORDS[i % len(WORDS)]}.",
            "answer_key": key, "explanation": "Sort it.", "subtopic": "Implementation"}


def descriptive(i: int, key: str = "It trades memory for speed by caching results of earlier calls.") -> dict:
    return {"question": f"Explain the main idea behind {WORDS[i % len(WORDS)]}.",
            "answer_key": key, "explanation": "Core concept.", "subtopic": "Concepts"}


MAKERS = {"mcq": mcq, "fill_in_blank": blank, "coding": coding, "descriptive": descriptive}
TYPE_MARKERS = {"multiple-choice question.": "mcq", "fill-in-the-blank": "fill_in_blank",
                "coding question": "coding", "short-answer question": "descriptive"}


class RoutingFake:
    """Answers generation prompts by question type and solver prompts by kind.

    `scripted[type]` is a list of raw responses consumed first; after that a fresh
    valid item is produced. `solver_mcq` / `solver_blank` are the solver's answers."""

    def __init__(self, scripted=None, solver_mcq="A", solver_blank="pointer", delay=0.0, fail=False):
        self.scripted = {k: list(v) for k, v in (scripted or {}).items()}
        self.solver_mcq, self.solver_blank = solver_mcq, solver_blank
        self.delay, self.fail = delay, fail
        self.prompts: list[str] = []
        self.counter = 0
        self.lock = threading.Lock()

    def generate(self, prompt: str, **kwargs) -> str:
        if self.fail:
            raise OllamaUnavailable("Could not reach Ollama at fake (ConnectError)")
        time.sleep(self.delay)
        with self.lock:
            self.prompts.append(prompt)
            if prompt.startswith("Answer this multiple-choice"):
                return json.dumps({"answer": self.solver_mcq})
            if prompt.startswith("Fill in the blank"):
                return json.dumps({"answer": self.solver_blank})
            qtype = next(t for marker, t in TYPE_MARKERS.items() if marker in prompt)
            queue = self.scripted.get(qtype)
            if queue:
                item = queue.pop(0)
                return item if isinstance(item, str) else json.dumps(item)
            self.counter += 1
            return json.dumps(MAKERS[qtype](self.counter))


def request(**kw) -> A.AssessmentRequest:
    body = {"topic": "Algorithms", "total_questions": 4,
            "difficulty_distribution": {"easy": 25, "medium": 50, "hard": 25},
            "question_types": ["mcq", "fill_in_blank", "coding", "descriptive"],
            "verify_answer_keys": False}
    body.update(kw)
    return A.AssessmentRequest(**body)


# ----------------------------------------------------------------------
# Allocation
# ----------------------------------------------------------------------
class TestAllocation:
    @pytest.mark.parametrize("dist", [(34, 33, 33), (100, 0, 0), (0, 0, 100), (50, 50, 0), (20, 30, 50),
                                      (10, 10, 80), (33, 34, 33), (1, 1, 98)])
    def test_counts_always_sum_to_total(self, dist):
        pct = dict(zip(A.DIFFICULTIES, dist))
        for total in range(1, 61):
            counts = A.allocate_difficulties(total, pct)
            assert sum(counts.values()) == total
            for d in A.DIFFICULTIES:  # largest remainder: never more than 1 off the exact share
                assert abs(counts[d] - total * pct[d] / 100) < 1
                if pct[d] == 0:
                    assert counts[d] == 0

    def test_known_values(self):
        assert A.allocate_difficulties(4, {"easy": 25, "medium": 50, "hard": 25}) == {"easy": 1, "medium": 2, "hard": 1}
        assert A.allocate_difficulties(10, {"easy": 34, "medium": 33, "hard": 33}) == {"easy": 4, "medium": 3, "hard": 3}
        assert A.allocate_difficulties(1, {"easy": 33, "medium": 34, "hard": 33}) == {"easy": 0, "medium": 1, "hard": 0}
        assert A.allocate_difficulties(7, {"easy": 20, "medium": 30, "hard": 50}) == {"easy": 1, "medium": 2, "hard": 4}

    def test_types_and_subtopics_are_spread(self):
        req = request(total_questions=12, subtopics=["Sorting", "Graphs"],
                      difficulty_distribution={"easy": 34, "medium": 33, "hard": 33})
        slots = A.plan_slots(req)
        assert len(slots) == 12
        by_type = {t: sum(1 for s in slots if s.question_type == t) for t in req.question_types}
        assert set(by_type.values()) == {3}
        assert {s.subtopic for s in slots} == {"Sorting", "Graphs"}
        for t in req.question_types:  # a type is not always paired with one subtopic
            assert {s.subtopic for s in slots if s.question_type == t} == {"Sorting", "Graphs"}
        assert sum(1 for s in slots if s.subtopic == "Sorting") == 6

    def test_no_subtopics_leaves_the_choice_to_the_model(self):
        assert all(s.subtopic is None for s in A.plan_slots(request()))


# ----------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------
OPTS = ["Alpha option", "Bravo option", "Charlie option", "Delta option"]


class TestValidation:
    @pytest.mark.parametrize("key,expected", [
        ("B", "Bravo option"), ("Option B", "Bravo option"), ("(c)", "Charlie option"), ("d.", "Delta option"),
        ("B) Bravo option", "Bravo option"), ("bravo option", "Bravo option"), ("Delta option.", "Delta option"),
        ("B) Charlie option", None), ("Echo", None), ("", None), ("E", None),
    ])
    def test_mcq_key_normalisation(self, key, expected):
        assert A.normalise_mcq_key(key, OPTS) == expected

    def test_mcq_letter_prefixes_are_stripped_only_when_lettered(self):
        assert A.strip_option_letters(["A) x1", "B) x2", "C) x3", "D) x4"]) == ["x1", "x2", "x3", "x4"]
        assert A.strip_option_letters(["a: 1", "b: 2", "x", "y"]) == ["a: 1", "b: 2", "x", "y"]

    def test_valid_mcq_key_becomes_option_text(self):
        item, reasons = A.validate_item("mcq", {**mcq(1), "answer_key": "Option C"}, [])
        assert reasons == [] and item["answer_key"] == "Charlie option"

    @pytest.mark.parametrize("change,reason", [
        ({"options": OPTS[:3]}, "exactly 4 options"),
        ({"options": OPTS[:3] + ["alpha option"]}, "not distinct"),
        ({"options": OPTS[:3] + [""]}, "empty"),
        ({"answer_key": "Echo option"}, "does not match exactly one option"),
        ({"options": None}, "needs an options list"),
        ({"answer_key": ""}, "answer key is empty"),
        ({"question": ""}, "question is empty"),
    ])
    def test_invalid_mcq(self, change, reason):
        item, reasons = A.validate_item("mcq", {**mcq(1), **change}, [])
        assert item is None and any(reason in r for r in reasons), reasons

    def test_fill_in_blank_needs_a_blank(self):
        assert A.validate_item("fill_in_blank", blank(1), [])[0] is not None
        assert A.validate_item("fill_in_blank", {**blank(1), "question": "In a heap, the ___ is the root."}, [])[0]
        item, reasons = A.validate_item("fill_in_blank", {**blank(1), "question": "What is updated each step?"}, [])
        assert item is None and "no blank" in reasons[0]

    def test_coding_needs_code(self):
        assert A.validate_item("coding", coding(1), [])[0] is not None
        item, reasons = A.validate_item("coding", coding(1, key="Sort the list and return it."), [])
        assert item is None and "no code" in reasons[0]

    def test_descriptive_needs_a_real_answer(self):
        item, reasons = A.validate_item("descriptive", descriptive(1, key="Caching."), [])
        assert item is None and "too short" in reasons[0]

    def test_near_duplicates_are_rejected(self):
        first = "Which statement about hash collision chaining buckets is correct?"
        item, reasons = A.validate_item("mcq", {**mcq(1), "question": first + " "}, [first])
        assert item is None and "near-duplicate" in reasons[0]
        reworded = "Which statement about chaining buckets in hash collision is correct?"
        assert A.is_duplicate(reworded, [first]) == first
        one_word_changed = "Which statement regarding hash collision chaining buckets is correct?"  # 7/9 = 0.78
        assert A.jaccard(one_word_changed, first) < A.DUPLICATE_JACCARD  # lexically below the bar;
        # P3-A4 fix_duplicates: the semantic check (MiniLM >= 0.86) now flags this paraphrase
        assert A.is_duplicate("Explain union find path compression.", [first]) is None

    def test_not_json(self):
        assert A.validate_item("mcq", None, [])[1] == ["the model output was not a JSON object"]


# ----------------------------------------------------------------------
# Generation: retries, shortfall, answer checks
# ----------------------------------------------------------------------
class TestGeneration:
    def test_full_set_with_metadata(self, temp_data_dir):
        fake = RoutingFake()
        asmt, fatal = A.generate_assessment(request(subtopics=["Sorting"]), client=fake)
        assert fatal is None
        assert [q.question_type for q in asmt.questions] == ["mcq", "fill_in_blank", "coding", "descriptive"]
        assert [q.difficulty for q in asmt.questions] == ["easy", "medium", "medium", "hard"]
        assert [q.id for q in asmt.questions] == ["q1", "q2", "q3", "q4"]
        for q in asmt.questions:
            assert q.tags.topic == "Algorithms" and q.tags.subtopic == "Sorting"
            assert q.tags.difficulty == q.difficulty and q.tags.question_type == q.question_type
            assert q.tags.domain == "programming"
            assert q.answer_key and q.answer_check.status == "not_checked"
        mcq_q = asmt.questions[0]
        assert len(mcq_q.options) == 4 and mcq_q.answer_key in mcq_q.options
        assert all(q.options is None for q in asmt.questions[1:])
        s = asmt.summary
        assert (s.requested, s.generated, s.shortfall) == (4, 4, [])
        assert s.by_difficulty == {"easy": 1, "medium": 2, "hard": 1}
        assert s.by_type == {"mcq": 1, "fill_in_blank": 1, "coding": 1, "descriptive": 1}
        assert s.answer_checks["not_checked"] == 4
        assert asmt.timings_ms["model_calls"] == 4

    def test_model_chosen_subtopic_is_tagged(self, temp_data_dir):
        asmt, _ = A.generate_assessment(request(total_questions=1, question_types=["mcq"]), client=RoutingFake())
        assert asmt.questions[0].tags.subtopic == "Basics"

    def test_invalid_slot_is_regenerated(self, temp_data_dir):
        fake = RoutingFake(scripted={"mcq": ["not json at all", {**mcq(0), "answer_key": "Echo"}]})
        asmt, _ = A.generate_assessment(request(total_questions=1, question_types=["mcq"]), client=fake)
        assert asmt.summary.generated == 1 and asmt.summary.shortfall == []
        assert len(fake.prompts) == 3 and asmt.timings_ms["regenerations"] == 2
        assert "previous attempt was rejected" in fake.prompts[2]
        assert "does not match exactly one option" in fake.prompts[2]

    def test_slot_still_invalid_after_two_retries_is_a_shortfall(self, temp_data_dir):
        bad = {**blank(0), "question": "No blank marker in this sentence at all."}
        fake = RoutingFake(scripted={"fill_in_blank": [bad, bad, bad]})
        asmt, fatal = A.generate_assessment(
            request(total_questions=2, question_types=["fill_in_blank"],
                    difficulty_distribution={"easy": 50, "medium": 50, "hard": 0}), client=fake)
        assert fatal is None
        assert asmt.summary.generated == 1 and len(asmt.questions) == 1
        [miss] = asmt.summary.shortfall
        assert miss.difficulty == "easy" and miss.question_type == "fill_in_blank"
        assert "no blank" in miss.reason

    def test_duplicate_is_regenerated(self, temp_data_dir):
        fake = RoutingFake(scripted={"mcq": [mcq(5), mcq(5)]})
        asmt, _ = A.generate_assessment(request(total_questions=2, question_types=["mcq"]), client=fake)
        assert asmt.summary.generated == 2
        assert asmt.questions[0].question != asmt.questions[1].question
        assert "Do not repeat these questions" in fake.prompts[1]

    def test_ollama_unavailable_fails_with_partial_result(self, temp_data_dir):
        fake = RoutingFake()
        calls = {"n": 0}
        real = fake.generate

        def flaky(prompt, **kw):
            calls["n"] += 1
            if calls["n"] > 1:
                raise OllamaUnavailable("Could not reach Ollama at fake")
            return real(prompt, **kw)

        fake.generate = flaky
        asmt, fatal = A.generate_assessment(request(), client=fake)
        assert fatal and "Local model unavailable" in fatal
        assert asmt.summary.generated == 1 and len(asmt.summary.shortfall) == 3

    def test_options_are_shuffled_deterministically(self, temp_data_dir):
        req = request(total_questions=8, question_types=["mcq"])
        a1, _ = A.generate_assessment(req, client=RoutingFake(), assessment_id="asmt_x")
        a2, _ = A.generate_assessment(req, client=RoutingFake(), assessment_id="asmt_x")
        assert [q.options for q in a1.questions] == [q.options for q in a2.questions]
        assert len({q.options.index(q.answer_key) for q in a1.questions}) > 1  # key not always first


class TestAnswerChecks:
    """The status mapping of each check, called directly on one valid item (generation-level
    handling of a failed check is in TestFailedAnswerKeys)."""

    def _one(self, qtype, fake, item=None):
        valid, reasons = A.validate_item(qtype, item or MAKERS[qtype](0), [])
        assert valid is not None, reasons
        slot = A.Slot(index=0, difficulty="easy", question_type=qtype)
        return A.check_answer(valid, slot, "Algorithms", "programming", verify=True, client=fake)

    @pytest.mark.parametrize("solver,status", [("A", "verified"), ("C", "failed"), ("?", "unverifiable")])
    def test_mcq_independent_solver(self, temp_data_dir, solver, status):
        check = self._one("mcq", RoutingFake(solver_mcq=solver))  # the key is option A
        assert check.status == status and check.method == "independent_solver"

    def test_mcq_solver_never_sees_the_key(self, temp_data_dir):
        fake = RoutingFake()
        self._one("mcq", fake, {**mcq(0), "answer_key": "Charlie option"})
        solver_prompt = fake.prompts[-1]
        assert solver_prompt.startswith("Answer this multiple-choice")
        assert "answer_key" not in solver_prompt and "correct option" not in solver_prompt

    @pytest.mark.parametrize("solver,key,status", [
        ("Pointer", "pointer", "verified"), ("the pointer.", "pointer", "verified"),
        ("O(n log n)", "O(nlogn)", "verified"), ("12", "13", "failed"), ("index", "pointer", "unverifiable"),
        ("", "pointer", "unverifiable"),
    ])
    def test_fill_in_blank_solver(self, temp_data_dir, solver, key, status):
        check = self._one("fill_in_blank", RoutingFake(solver_blank=solver), blank(0, key=key))
        assert check.status == status, check

    @pytest.mark.answer_verification
    @pytest.mark.parametrize("result,status", [("PASS", "verified"), ("FAIL", "failed"),
                                               ("UNVERIFIABLE", "unverifiable"), ("SKIPPED", "unverifiable")])
    def test_coding_maps_execution_result(self, temp_data_dir, monkeypatch, result, status):
        seen = {}

        def fake_validate(candidate, seed, reliability, client=None):
            seen["candidate"] = candidate
            return AnswerValidation(status=result, method="execution", tests_run=5, tests_passed=5,
                                    failure_reason=None if result == "PASS" else "reason here")

        monkeypatch.setattr(A.answer_validator, "validate_answer", fake_validate)
        check = self._one("coding", RoutingFake())
        assert check.status == status and check.method == "execution"
        assert seen["candidate"].question_type == "coding"
        assert ("5/5 sandbox tests" in check.reason) if result == "PASS" else (check.reason == "reason here")

    def test_coding_disabled_execution_is_unverifiable(self, temp_data_dir):
        check = self._one("coding", RoutingFake())  # answer verification is off in the unit suite
        assert check.status == "unverifiable" and "disabled" in check.reason

    @pytest.mark.parametrize("verdict,status", [
        ("trustworthy", "verified"), ("misleading", "failed"), ("fabricated", "failed"),
        ("partially_reliable", "unverifiable"), ("unverifiable", "unverifiable"),
    ])
    def test_descriptive_maps_ps2_verdict(self, temp_data_dir, monkeypatch, verdict, status):
        evidence = [EvidenceItem(claim="c", supported=True, status="supported", similarity=0.9, keyword_grounding=0.9)]
        monkeypatch.setattr(A.ps2_engine, "verify_candidate", lambda c: ReliabilityVerification(
            reliability_score=0.5, confidence_score=0.5, hallucination_probability=0.2, verdict=verdict,
            evidence=evidence))
        check = self._one("descriptive", RoutingFake())
        assert check.status == status and check.method == "ps2" and verdict in check.reason

    def test_trustworthy_without_confirmed_statement_is_not_verified(self, temp_data_dir, monkeypatch):
        monkeypatch.setattr(A.ps2_engine, "verify_candidate", lambda c: ReliabilityVerification(
            reliability_score=0.75, confidence_score=0.5, hallucination_probability=0.0, verdict="trustworthy"))
        check = self._one("descriptive", RoutingFake())
        assert check.status == "unverifiable" and "no statement" in check.reason

    def test_checker_error_is_unverifiable(self, temp_data_dir, monkeypatch):
        def boom(c):
            raise RuntimeError("corpus missing")

        monkeypatch.setattr(A.ps2_engine, "verify_candidate", boom)
        check = self._one("descriptive", RoutingFake())
        assert check.status == "unverifiable" and "corpus missing" in check.reason

    def test_counts_in_summary(self, temp_data_dir, monkeypatch):
        monkeypatch.setattr(A.random.Random, "shuffle", lambda self, x: None)
        asmt, _ = A.generate_assessment(
            request(total_questions=2, question_types=["mcq", "fill_in_blank"], verify_answer_keys=True,
                    difficulty_distribution={"easy": 50, "medium": 50, "hard": 0}),
            client=RoutingFake(solver_mcq="A", solver_blank="index"))
        assert asmt.summary.answer_checks == {"verified": 1, "failed": 0, "unverifiable": 1, "not_checked": 0}


class TestFailedAnswerKeys:
    """A question whose own answer-key check says "failed" is regenerated, and never delivered."""

    @pytest.fixture(autouse=True)
    def _key_stays_option_a(self, monkeypatch):
        monkeypatch.setattr(A.random.Random, "shuffle", lambda self, x: None)

    def _mcq(self, fake, verify=True):
        return A.generate_assessment(
            request(total_questions=1, question_types=["mcq"], verify_answer_keys=verify), client=fake)

    def test_failed_check_is_regenerated_and_the_verified_retry_delivered(self, temp_data_dir):
        wrong_key = {**mcq(0), "answer_key": "Charlie option"}  # the solver picks A (Alpha)
        fake = RoutingFake(scripted={"mcq": [wrong_key]}, solver_mcq="A")
        asmt, fatal = self._mcq(fake)
        assert fatal is None and asmt.summary.shortfall == []
        [q] = asmt.questions
        assert q.answer_check.status == "verified" and q.answer_key == "Alpha option"
        assert q.question != wrong_key["question"]
        assert asmt.timings_ms["regenerations"] == 1 and asmt.timings_ms["model_calls"] == 2
        regen_prompt = fake.prompts[2]  # generate, solve, REGENERATE, solve
        assert "answer key failed its check" in regen_prompt and "Alpha option" in regen_prompt
        assert asmt.summary.answer_checks == {"verified": 1, "failed": 0, "unverifiable": 0, "not_checked": 0}

    def test_key_failing_on_every_attempt_is_excluded_with_a_shortfall_entry(self, temp_data_dir):
        fake = RoutingFake(solver_mcq="C")  # every generated key is Alpha; the solver always says Charlie
        asmt, fatal = self._mcq(fake)
        assert fatal is None
        assert asmt.questions == [] and asmt.summary.generated == 0
        [miss] = asmt.summary.shortfall
        assert (miss.difficulty, miss.question_type) == ("medium", "mcq")  # 1 question at 25/50/25
        assert miss.reason.startswith("answer key failed its check: ")
        assert "Charlie option" in miss.reason
        assert asmt.timings_ms["model_calls"] == 1 + A.MAX_RETRIES
        assert asmt.timings_ms["regenerations"] == A.MAX_RETRIES
        assert asmt.summary.answer_checks["failed"] == 0

    def test_ps2_failed_descriptive_key_is_regenerated(self, temp_data_dir, monkeypatch):
        """The live E2E case: PS2 called a descriptive key misleading."""
        verdicts = iter(["misleading", "trustworthy"])
        evidence = [EvidenceItem(claim="c", supported=True, status="supported", similarity=0.9, keyword_grounding=0.9)]
        monkeypatch.setattr(A.ps2_engine, "verify_candidate", lambda c: ReliabilityVerification(
            reliability_score=0.4, confidence_score=0.5, hallucination_probability=0.5, verdict=next(verdicts),
            evidence=evidence, reasons=["1 contradiction detected"]))
        fake = RoutingFake()
        asmt, _ = A.generate_assessment(
            request(total_questions=1, question_types=["descriptive"], verify_answer_keys=True), client=fake)
        [q] = asmt.questions
        assert q.answer_check.status == "verified" and asmt.timings_ms["regenerations"] == 1
        assert "PS2 verdict misleading" in fake.prompts[1] and "1 contradiction detected" in fake.prompts[1]

    def test_unverifiable_is_still_delivered(self, temp_data_dir):
        asmt, _ = self._mcq(RoutingFake(solver_mcq="?"))
        [q] = asmt.questions
        assert q.answer_check.status == "unverifiable"
        assert asmt.timings_ms["regenerations"] == 0 and asmt.summary.shortfall == []

    def test_unchecked_keys_are_unaffected(self, temp_data_dir):
        fake = RoutingFake(solver_mcq="C")  # would fail, but no check is requested
        asmt, _ = self._mcq(fake, verify=False)
        [q] = asmt.questions
        assert q.answer_check.status == "not_checked" and asmt.timings_ms["regenerations"] == 0
        assert not any(p.startswith("Answer this multiple-choice") for p in fake.prompts)


# ----------------------------------------------------------------------
# API
# ----------------------------------------------------------------------
BODY = {"topic": "Sorting algorithms", "subtopics": ["Merge sort"], "domain": "algorithms", "total_questions": 4,
        "difficulty_distribution": {"easy": 25, "medium": 50, "hard": 25},
        "question_types": ["mcq", "fill_in_blank", "coding", "descriptive"], "verify_answer_keys": False}


def _wait(client, job_id, timeout=30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/api/v1/assessments/jobs/{job_id}").json()
        if job["status"] in A.TERMINAL:
            return job
        time.sleep(0.02)
    raise AssertionError(f"assessment job {job_id} did not finish: {job}")


@pytest.fixture
def api(temp_data_dir, monkeypatch):
    fake = RoutingFake()
    monkeypatch.setattr(A, "_default_client", lambda: fake)
    yield TestClient(app), fake
    assert A.assessment_jobs.wait_idle(timeout=30), "an assessment job outlived its test"


class TestApi:
    @pytest.mark.parametrize("change,needle", [
        ({"topic": "ab"}, "3 to 200"),
        ({"topic": "x" * 201}, "3 to 200"),
        ({"total_questions": 0}, "total_questions"),
        ({"total_questions": 61}, "total_questions"),
        ({"difficulty_distribution": {"easy": 50, "medium": 30, "hard": 10}}, "sum to 100"),
        ({"difficulty_distribution": {"easy": 120, "medium": -20, "hard": 0}}, "difficulty_distribution"),
        ({"question_types": []}, "question_types"),
        ({"question_types": ["essay"]}, "question_types"),
        ({"domain": "astrology"}, "unknown domain"),
        ({"subtopics": [f"s{i}" for i in range(11)]}, "at most 10"),
        ({"subtopics": [" "]}, "empty"),
    ])
    def test_invalid_input_is_422(self, api, change, needle):
        client, fake = api
        resp = client.post("/api/v1/assessments/jobs", json={**BODY, **change})
        assert resp.status_code == 422
        assert needle in json.dumps(resp.json())
        assert fake.prompts == []

    def test_lifecycle_list_get_and_export(self, api):
        client, _ = api
        started = client.post("/api/v1/assessments/jobs", json=BODY)
        assert started.status_code == 202
        assert started.json()["status"] == "queued" and started.json()["job_id"]
        job = _wait(client, started.json()["job_id"])
        assert job["status"] == "completed" and job["error"] is None
        assert job["progress"] == {"done": 4, "total": 4, "stage": "completed"}
        aid = job["assessment_id"]
        assert job["result"]["assessment_id"] == aid
        assert job["result"]["summary"]["generated"] == 4
        assert {q["tags"]["domain"] for q in job["result"]["questions"]} == {"algorithms"}

        listing = client.get("/api/v1/assessments").json()
        assert listing[0]["assessment_id"] == aid and listing[0]["topic"] == "Sorting algorithms"
        assert listing[0]["total"] == 4 and listing[0]["by_difficulty"] == {"easy": 1, "medium": 2, "hard": 1}
        assert listing[0]["by_type"]["coding"] == 1

        full = client.get(f"/api/v1/assessments/{aid}").json()
        assert full == job["result"]

        exp = client.get(f"/api/v1/assessments/{aid}/export?format=json")
        assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
        assert json.loads(exp.content) == full

        exp = client.get(f"/api/v1/assessments/{aid}/export?format=csv")
        assert exp.status_code == 200 and exp.headers["content-type"].startswith("text/csv")
        assert f'{aid}.csv' in exp.headers["content-disposition"]
        rows = list(csv.DictReader(io.StringIO(exp.text)))
        assert list(rows[0].keys()) == A.CSV_COLUMNS
        assert len(rows) == 4
        first = rows[0]
        assert first["question_type"] == "mcq" and first["options"].count(" | ") == 3
        assert first["answer_key"] in first["options"].split(" | ")
        assert first["topic"] == "Sorting algorithms" and first["subtopic"] == "Merge sort"
        assert first["domain"] == "algorithms" and first["answer_check_status"] == "not_checked"
        assert rows[2]["question_type"] == "coding" and "def solve" in rows[2]["answer_key"]
        assert rows[1]["options"] == ""

    def test_newest_first_and_capped(self, api, monkeypatch):
        client, _ = api
        monkeypatch.setattr(A, "MAX_STORED", 3)
        ids = []
        for _ in range(4):
            ids.append(_wait(client, client.post("/api/v1/assessments/jobs",
                                                 json={**BODY, "total_questions": 1}).json()["job_id"])["assessment_id"])
        listing = [a["assessment_id"] for a in client.get("/api/v1/assessments").json()]
        assert listing == list(reversed(ids[1:]))
        assert client.get(f"/api/v1/assessments/{ids[0]}").status_code == 404

    def test_cancel(self, api):
        client, fake = api
        fake.delay = 0.1
        job_id = client.post("/api/v1/assessments/jobs", json={**BODY, "total_questions": 20}).json()["job_id"]
        time.sleep(0.15)
        resp = client.post(f"/api/v1/assessments/jobs/{job_id}/cancel")
        assert resp.status_code == 200 and resp.json()["job_id"] == job_id
        job = _wait(client, job_id)
        assert job["status"] == "cancelled" and job["assessment_id"] is None
        result = job["result"]
        assert 0 < result["summary"]["generated"] < 20  # partial result kept
        assert any("cancelled" in s["reason"] for s in result["summary"]["shortfall"])
        assert client.get("/api/v1/assessments").json() == []  # only completed sets are saved

    def test_ollama_down_fails_with_clear_error(self, api):
        client, fake = api
        fake.fail = True
        job = _wait(client, client.post("/api/v1/assessments/jobs", json=BODY).json()["job_id"])
        assert job["status"] == "failed"
        assert "Local model unavailable" in job["error"] and "Ollama" in job["error"]
        assert job["result"]["summary"]["generated"] == 0

    def test_404s(self, api):
        client, _ = api
        assert client.get("/api/v1/assessments/jobs/nope").status_code == 404
        assert client.post("/api/v1/assessments/jobs/nope/cancel").status_code == 404
        assert client.get("/api/v1/assessments/nope").status_code == 404
        assert client.get("/api/v1/assessments/nope/export?format=csv").status_code == 404

    def test_bad_export_format(self, api):
        client, _ = api
        aid = _wait(client, client.post("/api/v1/assessments/jobs",
                                        json={**BODY, "total_questions": 1}).json()["job_id"])["assessment_id"]
        assert client.get(f"/api/v1/assessments/{aid}/export?format=xml").status_code == 422


def test_csv_export_neutralises_spreadsheet_formulas():
    # Generated text must stay text when the CSV is opened in a spreadsheet.
    assessment = {"request": {"domain": "programming"}, "questions": [{
        "id": "q1", "question": "=HYPERLINK(\"http://x\")", "question_type": "descriptive", "options": None,
        "answer_key": "+1 then -2", "explanation": "@SUM(A1)", "difficulty": "easy",
        "tags": {"topic": "-negative", "subtopic": "safe text", "domain": "programming"},
        "answer_check": {"status": "verified"}}]}
    row = next(csv.DictReader(io.StringIO(A.to_csv(assessment))))
    assert row["question"] == "'=HYPERLINK(\"http://x\")"
    assert row["answer_key"] == "'+1 then -2" and row["explanation"] == "'@SUM(A1)" and row["topic"] == "'-negative"
    assert row["subtopic"] == "safe text"                     # ordinary text untouched
    assert json.loads(A.to_json(assessment))["questions"][0]["question"].startswith("=")   # JSON keeps raw values
