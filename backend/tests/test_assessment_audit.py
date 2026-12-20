"""A3 audit of PS8 assessment generation (no live model).

Edge cases of allocation, slot planning, validation, duplicate detection, MCQ key
formats, answer-key checks, failure handling, cancellation, concurrency and export.

Two kinds of test live here:

* ordinary tests        - the behaviour is correct and is pinned.
* ``xfail(strict=True)`` - a DEFECT the audit found. The test states the behaviour
                          the product should have; it fails today, so it is marked
                          xfail. ``strict`` makes it turn red (XPASS) once the defect
                          is fixed, so the marker must then be removed. Run with
                          ``--runxfail`` to see every defect as a plain failure.

Tests named ``test_characterise_*`` pin current behaviour that is a design weakness
rather than a bug (they pass; the report discusses them).
"""

from __future__ import annotations

import csv
import io
import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.core import ollama_client as oc
from backend.app.core.ollama_client import OllamaUnavailable
from backend.app.main import app
from backend.app.ps8 import assessment as A
from backend.app.schemas import AnswerValidation, EvidenceItem, ReliabilityVerification

ALL_TYPES = ["mcq", "fill_in_blank", "coding", "descriptive"]
TYPE_MARKERS = {"multiple-choice question.": "mcq", "fill-in-the-blank": "fill_in_blank",
                "coding question": "coding", "short-answer question": "descriptive"}

# Distinct nonsense vocabulary per item so default items never trip the duplicate check.
_SYL = ["ka", "lo", "mi", "nu", "pe", "ri", "so", "tu", "va", "xe", "yo", "zi"]


def _vocab(n: int) -> str:
    a, b, c = _SYL[n % 12], _SYL[(n // 12) % 12], _SYL[(n // 144) % 12]
    return f"{a}{b}{c}word {b}{c}{a}term {c}{a}{b}idea"


def default_item(qtype: str, n: int) -> dict:
    v = _vocab(n)
    if qtype == "mcq":
        return {"question": f"Which statement about {v} is correct?",
                "options": [f"right answer {n}", f"wrong first {n}", f"wrong second {n}", f"wrong third {n}"],
                "answer_key": f"right answer {n}", "explanation": "Because.", "subtopic": "Model subtopic"}
    if qtype == "fill_in_blank":
        return {"question": f"In {v}, the ____ is updated each step.", "answer_key": "pointer",
                "explanation": "By definition.", "subtopic": "Model subtopic"}
    if qtype == "coding":
        return {"question": f"Write a Python function solve(xs) for {v}.",
                "answer_key": "def solve(xs):\n    return sorted(xs)", "explanation": "Sort.",
                "subtopic": "Model subtopic"}
    return {"question": f"Explain the main idea behind {v}.",
            "answer_key": "It trades memory for speed by caching results of earlier calls.",
            "explanation": "Core idea.", "subtopic": "Model subtopic"}


def qtype_of(prompt: str) -> str:
    return next(t for marker, t in TYPE_MARKERS.items() if marker in prompt)


class AuditFake:
    """Routing fake for generation and solver prompts.

    gen(qtype, prompt, n) -> item | raw str | None (None = a fresh default item).
    The MCQ solver picks the option that contains `mcq_pick` (default "right"), so it
    follows the key through the option shuffle. `fail_when(call_no, prompt)` -> an
    exception instance to raise. In-flight calls are counted (max_inflight)."""

    def __init__(self, gen=None, mcq_pick="right", blank_answer="pointer", delay=0.0, fail_when=None):
        self.gen, self.mcq_pick, self.blank_answer = gen, mcq_pick, blank_answer
        self.delay, self.fail_when = delay, fail_when
        self.prompts: list[str] = []
        self.counter = 0
        self.calls = 0
        self.inflight = 0
        self.max_inflight = 0
        self.lock = threading.Lock()

    def generate(self, prompt: str, **kwargs) -> str:
        with self.lock:
            self.calls += 1
            call_no = self.calls
            self.inflight += 1
            self.max_inflight = max(self.max_inflight, self.inflight)
        try:
            if self.fail_when is not None:
                exc = self.fail_when(call_no, prompt)
                if exc is not None:
                    raise exc
            time.sleep(self.delay)
            with self.lock:
                self.prompts.append(prompt)
                if prompt.startswith("Answer this multiple-choice"):
                    lines = [ln for ln in prompt.splitlines() if ln[:2] in ("A)", "B)", "C)", "D)")]
                    pick = next((ln[0] for ln in lines if self.mcq_pick in ln), "?")
                    return json.dumps({"answer": pick})
                if prompt.startswith("Fill in the blank"):
                    return json.dumps({"answer": self.blank_answer})
                qtype = qtype_of(prompt)
                self.counter += 1
                item = self.gen(qtype, prompt, self.counter) if self.gen else None
                if item is None:
                    item = default_item(qtype, self.counter)
                return item if isinstance(item, str) else json.dumps(item)
        finally:
            with self.lock:
                self.inflight -= 1


def req(**kw) -> A.AssessmentRequest:
    body = {"topic": "Algorithms", "total_questions": 4,
            "difficulty_distribution": {"easy": 25, "medium": 50, "hard": 25},
            "question_types": ALL_TYPES, "verify_answer_keys": False}
    body.update(kw)
    return A.AssessmentRequest(**body)


def dist(e, m, h):
    return {"easy": e, "medium": m, "hard": h}


@pytest.fixture(autouse=True)
def _semantic_duplicates_off(monkeypatch):
    monkeypatch.setattr(A, "SEMANTIC_DUPLICATES", False, raising=False)


@pytest.fixture
def conc4(monkeypatch):
    monkeypatch.setattr(settings, "generation_concurrency", 4)


@pytest.fixture
def no_shuffle(monkeypatch):
    monkeypatch.setattr(A.random.Random, "shuffle", lambda self, x: None)


# ======================================================================
# 1. Edge distributions, totals and types (full generation runs)
# ======================================================================
class TestEdgeDistributions:
    @pytest.mark.parametrize("pct,total,expected", [
        ((100, 0, 0), 5, (5, 0, 0)),
        ((0, 0, 100), 5, (0, 0, 5)),
        ((0, 100, 0), 1, (0, 1, 0)),
        ((33, 33, 34), 10, (3, 3, 4)),
        ((33, 33, 34), 1, (0, 0, 1)),
        ((34, 33, 33), 1, (1, 0, 0)),
        ((33, 33, 34), 3, (1, 1, 1)),
        ((33, 33, 34), 60, (20, 20, 20)),
        ((1, 1, 98), 60, (1, 0, 59)),  # 0.6/0.6/58.8: the tie goes to easy
    ])
    def test_counts_and_tags(self, temp_data_dir, conc4, pct, total, expected):
        asmt, fatal = A.generate_assessment(req(total_questions=total, difficulty_distribution=dist(*pct)),
                                            client=AuditFake())
        assert fatal is None and asmt.summary.shortfall == []
        assert asmt.summary.generated == total == len(asmt.questions)
        assert asmt.summary.by_difficulty == dict(zip(A.DIFFICULTIES, expected))
        assert [q.id for q in asmt.questions] == [f"q{i}" for i in range(1, total + 1)]
        for q in asmt.questions:
            assert q.tags.difficulty == q.difficulty and q.tags.question_type == q.question_type
            assert q.tags.topic == "Algorithms" and q.tags.domain == "programming"
            assert q.answer_key.strip()

    def test_total_60_all_types_parallel(self, temp_data_dir, conc4):
        fake = AuditFake(delay=0.002)
        asmt, fatal = A.generate_assessment(req(total_questions=60, difficulty_distribution=dist(20, 50, 30)),
                                            client=fake)
        assert fatal is None and asmt.summary.generated == 60
        assert asmt.summary.by_type == {t: 15 for t in ALL_TYPES}
        assert asmt.summary.by_difficulty == {"easy": 12, "medium": 30, "hard": 18}
        texts = [q.question for q in asmt.questions]
        for i, t in enumerate(texts):  # the delivered set holds no near-duplicates
            assert A.is_duplicate(t, texts[:i]) is None
        assert asmt.timings_ms["model_calls"] == 60 and asmt.timings_ms["regenerations"] == 0
        assert 1 < fake.max_inflight <= 4  # really parallel, bounded by the setting
        # delivered order follows the slot order (easy..hard), whatever the finish order
        order = [A.DIFFICULTIES.index(q.difficulty) for q in asmt.questions]
        assert order == sorted(order)

    @pytest.mark.parametrize("qtype", ALL_TYPES)
    def test_single_type(self, temp_data_dir, qtype):
        asmt, _ = A.generate_assessment(req(total_questions=6, question_types=[qtype]), client=AuditFake())
        assert {q.question_type for q in asmt.questions} == {qtype}
        assert asmt.summary.by_type == {qtype: 6}
        assert all((q.options is not None) == (qtype == "mcq") for q in asmt.questions)

    def test_duplicate_types_in_request_are_merged(self):
        r = req(question_types=["mcq", "mcq", "coding"])
        assert r.question_types == ["mcq", "coding"]

    @pytest.mark.xfail(strict=True, reason="DEFECT A3-D10 (low): types are dealt round-robin over the "
                       "easy->hard ordered slots, so a type can miss a difficulty it should get "
                       "(e.g. 4 questions, 3 types, 25/50/25: the MCQs are easy+hard, no medium). "
                       "49 of 1680 configurations have a type/difficulty cell off by >= 1.")
    def test_each_type_gets_its_share_of_each_difficulty(self):
        offenders = []
        for pct in [(25, 50, 25), (50, 25, 25), (20, 30, 50), (34, 33, 33), (10, 80, 10), (40, 40, 20)]:
            for k in range(1, 5):
                for total in range(1, 61):
                    r = req(total_questions=total, difficulty_distribution=dist(*pct), question_types=ALL_TYPES[:k])
                    slots = A.plan_slots(r)
                    cnt = {d: sum(1 for s in slots if s.difficulty == d) for d in A.DIFFICULTIES}
                    for t in r.question_types:
                        ts = [s for s in slots if s.question_type == t]
                        for d in A.DIFFICULTIES:
                            got = sum(1 for s in ts if s.difficulty == d)
                            if abs(got - len(ts) * cnt[d] / total) >= 1:
                                offenders.append((pct, k, total, t, d))
        assert offenders == [], f"{len(offenders)} offending cells, e.g. {offenders[:3]}"


# ======================================================================
# 2. Subtopics
# ======================================================================
class TestSubtopics:
    def test_fewer_subtopics_than_slots_are_all_used_evenly(self):
        slots = A.plan_slots(req(total_questions=7, subtopics=["S1", "S2", "S3"]))
        used = [s.subtopic for s in slots]
        counts = {s: used.count(s) for s in ("S1", "S2", "S3")}
        assert set(used) == {"S1", "S2", "S3"} and max(counts.values()) - min(counts.values()) <= 1

    def test_characterise_more_subtopics_than_slots_silently_drops_some(self, temp_data_dir):
        subs = ["S1", "S2", "S3", "S4", "S5"]
        asmt, _ = A.generate_assessment(req(total_questions=3, subtopics=subs, question_types=["mcq"]),
                                        client=AuditFake())
        used = {q.tags.subtopic for q in asmt.questions}
        assert used == {"S1", "S2", "S3"}
        assert asmt.summary.uncovered_subtopics == ["S4", "S5"]  # P3-A4: now reported

    # A3-D9: fixed by P3-A4 fix_subtopic_coverage
    def test_uncovered_subtopics_are_reported(self, temp_data_dir):
        asmt, _ = A.generate_assessment(req(total_questions=2, subtopics=["S1", "S2", "S3"], question_types=["mcq"]),
                                        client=AuditFake())
        assert "S3" in json.dumps(asmt.summary.model_dump())

    def test_characterise_requested_subtopic_overrides_what_the_model_wrote(self, temp_data_dir):
        def gen(qtype, prompt, n):
            item = default_item(qtype, n)
            item["subtopic"] = "Graph colouring"  # the model drifted to another subtopic
            return item
        asmt, _ = A.generate_assessment(req(total_questions=2, subtopics=["Sorting"], question_types=["mcq"]),
                                        client=AuditFake(gen=gen))
        # the tag is the requested subtopic; the model's own label is discarded unchecked
        assert {q.tags.subtopic for q in asmt.questions} == {"Sorting"}

    def test_no_subtopics_and_model_omits_one_falls_back_to_topic(self, temp_data_dir):
        def gen(qtype, prompt, n):
            item = default_item(qtype, n)
            item.pop("subtopic")
            return item
        asmt, _ = A.generate_assessment(req(total_questions=1, question_types=["mcq"]), client=AuditFake(gen=gen))
        assert asmt.questions[0].tags.subtopic == "Algorithms"

    def test_subtopics_dedupe_case_insensitively(self):
        assert req(subtopics=["Sorting", "sorting ", "Graphs"]).subtopics == ["Sorting", "Graphs"]


# ======================================================================
# 3. Duplicate detection
# ======================================================================
FIXED_Q = "Which data structure follows the last in first out discipline for its elements?"


class TestDuplicates:
    def test_injected_duplicate_on_every_retry_becomes_a_shortfall(self, temp_data_dir):
        def gen(qtype, prompt, n):
            return {**default_item(qtype, n), "question": FIXED_Q}
        asmt, fatal = A.generate_assessment(req(total_questions=2, question_types=["mcq"],
                                                difficulty_distribution=dist(50, 50, 0)),
                                            client=AuditFake(gen=gen))
        assert fatal is None and asmt.summary.generated == 1
        [miss] = asmt.summary.shortfall
        assert "near-duplicate" in miss.reason
        assert asmt.timings_ms["model_calls"] == 1 + 1 + A.MAX_RETRIES

    def test_parallel_identical_outputs_only_one_is_accepted(self, temp_data_dir, conc4):
        def gen(qtype, prompt, n):  # the first 4 generations (one per worker) are identical
            return {**default_item(qtype, n), "question": FIXED_Q} if n <= 4 else None
        fake = AuditFake(gen=gen, delay=0.02)
        asmt, _ = A.generate_assessment(req(total_questions=4, question_types=["mcq"]), client=fake)
        texts = [q.question for q in asmt.questions]
        assert texts.count(FIXED_Q) == 1 and len(set(texts)) == 4
        assert asmt.timings_ms["regenerations"] == 3

    def test_characterise_cross_type_rewording_is_not_caught(self):
        # the blank "____" is itself a content token, so a fill-in restating an MCQ scores 4/6
        first = "Which data structure follows LIFO?"
        assert A.jaccard("The ____ data structure follows LIFO.", first) < A.DUPLICATE_JACCARD
        assert A.is_duplicate("The ____ data structure follows LIFO.", [first]) is None

    @pytest.mark.parametrize("a,b", [
        ("Which data structure follows LIFO order?",
         "Which data structure works in a last-in, first-out manner?"),
        ("What is the time complexity of binary search on a sorted array?",
         "How fast is binary search on a sorted array in Big-O terms?"),
        ("Write a Python function reverse_list(items) that returns the list reversed.",
         "Write a Python function rev(xs) returning xs in reverse order."),
    ])
    def test_characterise_paraphrases_are_not_detected(self, a, b):
        # lexical content-token Jaccard >= 0.8 only: same-meaning rewordings pass
        assert A.is_duplicate(b, [a]) is None

    def test_characterise_scope_is_one_run_only(self, temp_data_dir):
        def gen(qtype, prompt, n):
            return {**default_item(qtype, n), "question": FIXED_Q}
        first, _ = A.generate_assessment(req(total_questions=1, question_types=["mcq"]), client=AuditFake(gen=gen))
        A.save_assessment(first)
        second, _ = A.generate_assessment(req(total_questions=1, question_types=["mcq"]), client=AuditFake(gen=gen))
        assert second.questions[0].question == first.questions[0].question  # not checked across saved sets

    def test_a_key_rejected_question_is_kept_as_a_do_not_repeat(self, temp_data_dir, no_shuffle):
        def gen(qtype, prompt, n):
            item = default_item(qtype, n)
            if n == 1:
                item["answer_key"] = item["options"][1]  # wrong key -> the solver disagrees
            if n == 2:
                item["question"] = default_item(qtype, 1)["question"]  # tries the rejected text again
            return item
        fake = AuditFake(gen=gen)
        asmt, _ = A.generate_assessment(req(total_questions=1, question_types=["mcq"], verify_answer_keys=True),
                                        client=fake)
        [q] = asmt.questions
        assert q.question != default_item("mcq", 1)["question"]
        assert q.answer_check.status == "verified"
        assert asmt.timings_ms["regenerations"] == 2


# ======================================================================
# 4. MCQ key and option formats
# ======================================================================
OPTS = ["Alpha option", "Bravo option", "Charlie option", "Delta option"]


class TestMcqFormats:
    @pytest.mark.parametrize("key", ["B", "b", "(B)", "B)", "b.", "Option B", "option b", "B) Bravo option",
                                     "B. Bravo option", "B: Bravo option", "B - Bravo option", "Bravo option",
                                     " bravo option. ", "BRAVO OPTION"])
    def test_accepted_key_forms(self, key):
        assert A.normalise_mcq_key(key, OPTS) == "Bravo option"

    @pytest.mark.parametrize("key", ["B) Charlie option", "E", "Echo", "Bravo", "", "AB"])
    def test_rejected_key_forms(self, key):
        assert A.normalise_mcq_key(key, OPTS) is None

    # A3-D11: fixed by P3-A4 fix_mcq_formats
    @pytest.mark.parametrize("key", ["Answer: B", "B)Bravo option", "The answer is B"])
    def test_more_key_forms(self, key):
        assert A.normalise_mcq_key(key, OPTS) == "Bravo option"

    def test_options_as_dict_and_letter_key(self):
        item, reasons = A.validate_item("mcq", {"question": "Which of these is the third option here?",
                                                "options": {"A": "x one", "B": "x two", "C": "x three", "D": "x four"},
                                                "answer_key": "C"}, [])
        assert reasons == [] and item["answer_key"] == "x three"

    def test_options_with_letters_are_stripped(self):
        item, _ = A.validate_item("mcq", {"question": "Which of these is the second option here?",
                                          "options": ["(A) x one", "(B) x two", "(C) x three", "(D) x four"],
                                          "answer_key": "B"}, [])
        assert item["options"] == ["x one", "x two", "x three", "x four"] and item["answer_key"] == "x two"

    def test_option_texts_that_are_letters(self):
        assert A.normalise_mcq_key("B", ["B", "A", "C", "D"]) == "B"  # exact text wins over the letter

    # A3-D5: fixed by P3-A4 fix_mcq_formats
    def test_unspaced_letters_are_stripped(self):
        item, _ = A.validate_item("mcq", {"question": "Which of these is the second option here?",
                                          "options": ["A)one", "B)two", "C)three", "D)four"], "answer_key": "B"}, [])
        assert item["options"] == ["one", "two", "three", "four"]

    # A3-D4: fixed by P3-A4 fix_mcq_formats
    @pytest.mark.parametrize("bad", ["All of the above", "Both A and B", "None of the above"])
    def test_positional_options_are_not_shuffled_into_nonsense(self, temp_data_dir, bad):
        def gen(qtype, prompt, n):
            item = default_item(qtype, n)
            item["options"][3] = bad
            return item
        asmt, _ = A.generate_assessment(req(total_questions=6, question_types=["mcq"]), client=AuditFake(gen=gen))
        for q in asmt.questions:  # either rejected/regenerated, or kept in the last position
            assert bad not in q.options or q.options.index(bad) == 3

    def test_solver_letter_is_mapped_after_the_shuffle(self, temp_data_dir):
        asmt, _ = A.generate_assessment(req(total_questions=8, question_types=["mcq"], verify_answer_keys=True),
                                        client=AuditFake())
        assert [q.answer_check.status for q in asmt.questions] == ["verified"] * 8
        assert len({q.options.index(q.answer_key) for q in asmt.questions}) > 1


# ======================================================================
# 5. Fill-in-the-blank checks
# ======================================================================
class TestFillIn:
    def _check(self, key, solver, question="In a binary heap, the ____ holds the minimum."):
        slot = A.Slot(index=0, difficulty="easy", question_type="fill_in_blank")
        item = {"question": question, "answer_key": key, "options": None}
        return A.check_answer(item, slot, "Heaps", "programming", verify=True,
                              client=AuditFake(blank_answer=solver))

    @pytest.mark.parametrize("key,solver", [("1,000", "1000"), ("Root", "the root"), ("O(n log n)", "O(nlogn)")])
    def test_equivalent_forms_verified(self, temp_data_dir, key, solver):
        assert self._check(key, solver).status == "verified"

    # A3-D2: fixed by P3-A4 fix_fill_numeric
    @pytest.mark.parametrize("key,solver", [("3", "3.0"), ("0.5", ".5"), ("1000", "1e3"), ("2.50", "2.5")])
    def test_numerically_equal_answers_are_not_failed(self, temp_data_dir, key, solver):
        assert self._check(key, solver).status != "failed"

    def test_different_numbers_fail(self, temp_data_dir):
        assert self._check("12", "13").status == "failed"

    def test_characterise_percent_ignored_units_unverifiable(self, temp_data_dir):
        assert self._check("50", "50%").status == "verified"  # punctuation incl. % is dropped
        assert self._check("5 cm", "5").status == "unverifiable"

    # A3-D6: fixed by P3-A4 fix_fill_blank_rules
    def test_multiple_blanks_rejected(self):
        item, _ = A.validate_item("fill_in_blank", {"question": "The ____ points to the ____ of the list.",
                                                    "answer_key": "head"}, [])
        assert item is None

    # A3-D7: fixed by P3-A4 fix_fill_blank_rules
    def test_answer_given_away_in_question_rejected(self):
        item, _ = A.validate_item("fill_in_blank", {"question": "A stack follows ____ (LIFO) ordering of elements.",
                                                    "answer_key": "LIFO"}, [])
        assert item is None


# ======================================================================
# 6. Other validation weaknesses
# ======================================================================
class TestValidationWeaknesses:
    def test_characterise_three_word_descriptive_key_is_accepted(self):
        item, reasons = A.validate_item("descriptive", {"question": "Explain why quicksort is fast on average.",
                                                        "answer_key": "Good pivot partitioning."}, [])
        assert reasons == [] and item is not None  # prompt asks for 2-4 sentences; 3 words pass

    def test_characterise_non_python_code_key_is_accepted(self):
        item, reasons = A.validate_item("coding", {"question": "Write a Python function add(a, b) returning a+b.",
                                                   "answer_key": "function add(a, b) { return a + b; }"}, [])
        assert reasons == [] and item is not None  # the prompt asks for Python; JS passes validation

    def test_characterise_difficulty_label_is_the_requested_one(self, temp_data_dir):
        def gen(qtype, prompt, n):
            return {**default_item(qtype, n), "question": f"What does the acronym CPU{n} stand for in computing?"}
        asmt, _ = A.generate_assessment(req(total_questions=1, question_types=["mcq"],
                                            difficulty_distribution=dist(0, 0, 100)), client=AuditFake(gen=gen))
        assert asmt.questions[0].difficulty == "hard"  # no content-based difficulty check exists


# ======================================================================
# 7. Failed answer keys: regenerate -> exclude, and status mapping
# ======================================================================
class TestFailedKeys:
    def test_only_the_failing_slot_is_excluded_under_parallelism(self, temp_data_dir, conc4, no_shuffle):
        def gen(qtype, prompt, n):
            item = default_item(qtype, n)
            if "hard (analyse" in prompt:  # the hard slot's key is wrong on every attempt
                item["options"] = [f"cursed key {n}", f"right decoy {n}", f"wrong two {n}", f"wrong three {n}"]
                item["answer_key"] = item["options"][0]
            return item
        asmt, fatal = A.generate_assessment(
            req(total_questions=4, question_types=["mcq"], verify_answer_keys=True), client=AuditFake(gen=gen))
        assert fatal is None
        assert [q.difficulty for q in asmt.questions] == ["easy", "medium", "medium"]
        assert all(q.answer_check.status == "verified" for q in asmt.questions)
        [miss] = asmt.summary.shortfall
        assert miss.difficulty == "hard" and "right decoy" in miss.reason
        assert asmt.summary.answer_checks["failed"] == 0

    def test_every_attempt_failed_excluded_with_reason(self, temp_data_dir, no_shuffle):
        fake = AuditFake(mcq_pick="wrong first")
        asmt, _ = A.generate_assessment(req(total_questions=2, question_types=["mcq"], verify_answer_keys=True,
                                            difficulty_distribution=dist(50, 50, 0)), client=fake)
        assert asmt.questions == []
        assert [m.reason.startswith("answer key failed its check") for m in asmt.summary.shortfall] == [True, True]
        assert asmt.timings_ms["model_calls"] == 2 * (1 + A.MAX_RETRIES)

    def test_characterise_solver_choice_is_fed_back_to_the_generator(self, temp_data_dir, no_shuffle):
        fake = AuditFake(mcq_pick="wrong first")
        A.generate_assessment(req(total_questions=1, question_types=["mcq"], verify_answer_keys=True), client=fake)
        regen = [p for p in fake.prompts if "previous attempt was rejected" in p]
        assert regen and "wrong first 1" in regen[0]  # the checker's answer leaks into the next generation

    @pytest.mark.answer_verification
    def test_coding_fail_then_pass_is_delivered_verified(self, temp_data_dir, monkeypatch):
        results = iter(["FAIL", "PASS"])
        monkeypatch.setattr(A.answer_validator, "validate_answer", lambda c, s, r, client=None: AnswerValidation(
            status=next(results), method="execution", tests_run=6, tests_passed=6, failure_reason="2/6 differ"))
        asmt, _ = A.generate_assessment(req(total_questions=1, question_types=["coding"], verify_answer_keys=True),
                                        client=AuditFake())
        [q] = asmt.questions
        assert q.answer_check.status == "verified" and asmt.timings_ms["regenerations"] == 1

    @pytest.mark.answer_verification  # A3-D3: fixed by P3-A4 fix_coding_contradicted
    def test_false_premise_coding_question_is_not_delivered(self, temp_data_dir, monkeypatch):
        monkeypatch.setattr(A.answer_validator, "validate_answer", lambda c, s, r, client=None: AnswerValidation(
            status="SKIPPED", method="premise",
            failure_reason="the question's premise is false: the given code is correct"))
        asmt, _ = A.generate_assessment(req(total_questions=1, question_types=["coding"], verify_answer_keys=True),
                                        client=AuditFake())
        assert asmt.questions == [] or "premise is false" not in (asmt.questions[0].answer_check.reason or "")

    def test_descriptive_ps2_fabricated_every_time_is_excluded(self, temp_data_dir, monkeypatch):
        ev = [EvidenceItem(claim="c", supported=False, status="contradicted", similarity=0.9, keyword_grounding=0.9)]
        monkeypatch.setattr(A.ps2_engine, "verify_candidate", lambda c: ReliabilityVerification(
            reliability_score=0.1, confidence_score=0.8, hallucination_probability=0.9, verdict="fabricated",
            evidence=ev, reasons=["contradiction"]))
        asmt, _ = A.generate_assessment(req(total_questions=1, question_types=["descriptive"],
                                            verify_answer_keys=True), client=AuditFake())
        assert asmt.questions == [] and "PS2 verdict fabricated" in asmt.summary.shortfall[0].reason

    def test_mcq_solver_unparseable_is_unverifiable_and_delivered(self, temp_data_dir):
        asmt, _ = A.generate_assessment(req(total_questions=1, question_types=["mcq"], verify_answer_keys=True),
                                        client=AuditFake(mcq_pick="no-such-option"))
        assert asmt.questions[0].answer_check.status == "unverifiable"


# ======================================================================
# 8. Model failures mid-job
# ======================================================================
def _wait(client, job_id, timeout=30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/api/v1/assessments/jobs/{job_id}").json()
        if job["status"] in A.TERMINAL:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


BODY = {"topic": "Sorting algorithms", "domain": "algorithms", "total_questions": 8,
        "difficulty_distribution": {"easy": 25, "medium": 50, "hard": 25},
        "question_types": ALL_TYPES, "verify_answer_keys": False}


@pytest.fixture
def api(temp_data_dir, monkeypatch):
    holder = {"fake": AuditFake()}
    monkeypatch.setattr(A, "_default_client", lambda: holder["fake"])
    yield TestClient(app), holder
    assert A.assessment_jobs.wait_idle(timeout=30), "an assessment job outlived its test"


class TestModelFailures:
    def test_down_mid_job_parallel_keeps_partial_result_but_does_not_save(self, api, conc4):
        client, holder = api
        holder["fake"] = AuditFake(delay=0.01, fail_when=lambda n, p: OllamaUnavailable("connection refused")
                                   if n > 3 else None)
        job = _wait(client, client.post("/api/v1/assessments/jobs", json=BODY).json()["job_id"])
        assert job["status"] == "failed" and "Local model unavailable" in job["error"]
        res = job["result"]
        assert 1 <= res["summary"]["generated"] <= 3
        assert res["summary"]["generated"] + len(res["summary"]["shortfall"]) == 8
        assert all("unavailable" in s["reason"] for s in res["summary"]["shortfall"])
        assert job["assessment_id"] is None and client.get("/api/v1/assessments").json() == []

    # A3-D1: fixed by Tier 1 (a transient model error is retried within the slot's budget)
    def test_single_transient_error_does_not_discard_the_set(self, api):
        client, holder = api
        holder["fake"] = AuditFake(fail_when=lambda n, p: OllamaUnavailable("HTTP 500") if n == 8 else None)
        job = _wait(client, client.post("/api/v1/assessments/jobs", json=BODY).json()["job_id"])
        assert job["status"] == "completed" and client.get("/api/v1/assessments").json() != []

    def test_characterise_timeout_is_reported_as_unavailable(self, monkeypatch):
        def boom(self, *a, **k):
            raise httpx.ReadTimeout("timed out")
        monkeypatch.setattr(httpx.Client, "post", boom)
        with pytest.raises(OllamaUnavailable, match="ReadTimeout"):
            oc.OllamaClient(host="http://127.0.0.1:1").generate("x")

    def test_solver_down_on_last_call_completes_with_unverifiable(self, api):
        client, holder = api
        holder["fake"] = AuditFake(fail_when=lambda n, p: OllamaUnavailable("refused")
                                   if p.startswith("Answer this multiple-choice") else None)
        job = _wait(client, client.post("/api/v1/assessments/jobs", json={
            **BODY, "total_questions": 1, "question_types": ["mcq"], "verify_answer_keys": True}).json()["job_id"])
        assert job["status"] == "completed"
        check = job["result"]["questions"][0]["answer_check"]
        assert check["status"] == "unverifiable" and "unavailable" in check["reason"]

    def test_characterise_unexpected_client_error_loses_partial_result(self, api):
        client, holder = api
        holder["fake"] = AuditFake(fail_when=lambda n, p: ValueError("bad payload") if n == 3 else None)
        job = _wait(client, client.post("/api/v1/assessments/jobs", json=BODY).json()["job_id"])
        assert job["status"] == "failed" and "ValueError" in job["error"]
        assert job["result"] is None  # the questions already generated are gone

    def test_down_from_the_start(self, api):
        client, holder = api
        holder["fake"] = AuditFake(fail_when=lambda n, p: OllamaUnavailable("refused"))
        job = _wait(client, client.post("/api/v1/assessments/jobs", json=BODY).json()["job_id"])
        assert job["status"] == "failed" and job["result"]["summary"]["generated"] == 0


# ======================================================================
# 9. Cancel, job lifecycle, concurrency
# ======================================================================
class TestJobs:
    def test_cancel_parallel_stops_new_generations(self, api, conc4):
        client, holder = api
        fake = AuditFake(delay=0.05)
        holder["fake"] = fake
        job_id = client.post("/api/v1/assessments/jobs", json={**BODY, "total_questions": 40}).json()["job_id"]
        time.sleep(0.2)
        assert client.post(f"/api/v1/assessments/jobs/{job_id}/cancel").status_code == 200
        calls_at_cancel = fake.calls
        job = _wait(client, job_id)
        assert job["status"] == "cancelled" and job["assessment_id"] is None
        assert fake.calls - calls_at_cancel <= 4  # at most the in-flight calls finish
        res = job["result"]["summary"]
        assert 0 < res["generated"] < 40 and res["generated"] + len(res["shortfall"]) == 40
        assert client.get("/api/v1/assessments").json() == []

    def test_cancel_after_completion_is_a_noop(self, api):
        client, _ = api
        job_id = client.post("/api/v1/assessments/jobs", json={**BODY, "total_questions": 1}).json()["job_id"]
        job = _wait(client, job_id)
        resp = client.post(f"/api/v1/assessments/jobs/{job_id}/cancel").json()
        assert resp["status"] == "completed"
        assert client.get(f"/api/v1/assessments/jobs/{job_id}").json()["status"] == "completed"
        assert client.get(f"/api/v1/assessments/{job['assessment_id']}").status_code == 200

    def test_characterise_cancel_does_not_stop_a_started_answer_check(self, api, conc4):
        client, holder = api
        gate = threading.Event()

        def fail_when(n, p):
            if p.startswith("Answer this multiple-choice"):
                gate.wait(2)  # the solver call is still running when cancel arrives
            return None
        holder["fake"] = AuditFake(fail_when=fail_when)
        job_id = client.post("/api/v1/assessments/jobs", json={
            **BODY, "total_questions": 4, "question_types": ["mcq"], "verify_answer_keys": True}).json()["job_id"]
        time.sleep(0.2)
        client.post(f"/api/v1/assessments/jobs/{job_id}/cancel")
        gate.set()
        job = _wait(client, job_id)
        # questions whose generation finished before the cancel are still checked and returned
        assert job["status"] == "cancelled" and job["result"]["summary"]["generated"] >= 1

    def test_characterise_no_global_cap_across_jobs(self, api, conc4):
        client, holder = api
        fake = AuditFake(delay=0.05)
        holder["fake"] = fake
        ids = [client.post("/api/v1/assessments/jobs", json={**BODY, "total_questions": 8}).json()["job_id"]
               for _ in range(2)]
        for j in ids:
            assert _wait(client, j)["status"] == "completed"
        assert fake.max_inflight > 4  # two jobs x 4 workers each hit the model at once

    def test_progress_is_monotonic_and_ends_at_total(self, temp_data_dir, conc4):
        events = []
        A.generate_assessment(req(total_questions=12), client=AuditFake(delay=0.002), progress=events.append)
        dones = [e["done"] for e in events]
        assert dones == sorted(dones) and dones[-1] == 12 and all(e["total"] == 12 for e in events)


# ======================================================================
# 10. Export vs API
# ======================================================================
class TestExport:
    def _saved(self, client, holder, gen):
        holder["fake"] = AuditFake(gen=gen)
        job = _wait(client, client.post("/api/v1/assessments/jobs", json={
            **BODY, "total_questions": 4, "subtopics": ["Merge sort"]}).json()["job_id"])
        return job

    def test_csv_matches_api_except_formula_guard(self, api):
        client, holder = api

        def gen(qtype, prompt, n):
            item = default_item(qtype, n)
            if qtype == "fill_in_blank":
                item["question"] = f"The value of 2 - 7 in {_vocab(n)} is ____."
                item["answer_key"] = "-5"
            return item
        job = self._saved(client, holder, gen)
        aid = job["assessment_id"]
        api_q = client.get(f"/api/v1/assessments/{aid}").json()["questions"]
        assert json.loads(client.get(f"/api/v1/assessments/{aid}/export?format=json").content)["questions"] == api_q
        rows = list(csv.DictReader(io.StringIO(client.get(f"/api/v1/assessments/{aid}/export?format=csv").text)))
        assert len(rows) == len(api_q)
        for row, q in zip(rows, api_q):
            assert row["id"] == q["id"] and row["question_type"] == q["question_type"]
            assert row["question"] == q["question"] and row["difficulty"] == q["difficulty"]
            assert row["subtopic"] == q["tags"]["subtopic"] == "Merge sort"
            assert row["answer_check_status"] == q["answer_check"]["status"]
            if q["options"]:
                assert row["options"].split(" | ") == q["options"]
            if q["answer_key"] == "-5":
                # characterise: the formula guard changes a negative numeric key in the CSV
                assert row["answer_key"] == "'-5"
            else:
                assert row["answer_key"] == q["answer_key"]

    def test_characterise_pipe_in_option_is_ambiguous_in_csv(self, api):
        client, holder = api

        def gen(qtype, prompt, n):
            item = default_item(qtype, n)
            if qtype == "mcq":
                item["options"][1] = "a | b"
            return item
        job = self._saved(client, holder, gen)
        rows = list(csv.DictReader(io.StringIO(client.get(
            f"/api/v1/assessments/{job['assessment_id']}/export?format=csv").text)))
        assert len(rows[0]["options"].split(" | ")) == 5  # 4 options read back as 5

    def test_csv_has_no_answer_check_reason_or_method(self):
        assert "answer_check_reason" not in A.CSV_COLUMNS and "answer_check_method" not in A.CSV_COLUMNS

    @pytest.mark.parametrize("value", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1"])
    def test_formula_guard(self, value):
        assert A._csv_safe(value).startswith("'")
