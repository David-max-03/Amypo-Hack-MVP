"""Explicit behavioural requirements (E1.3 Stage A1, RC1): the question reader and the
checks on the answer's own behaviour. References are stubs: no model is called."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.answers import reference as refs
from backend.app.answers import requirements, validator
from backend.app.schemas import Candidate

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "e13_questions.json").read_text())
QUESTIONS = FIXTURE["questions"]


class StubReference:
    model = None

    def __init__(self, first: dict, second: dict | None = None) -> None:
        self.first, self.second = first, second or first

    def generate(self, prompt, *, temperature=None, **_):
        return json.dumps(self.second if temperature == 0.6 else self.first)


@pytest.fixture(autouse=True)
def _fresh_cache():
    refs.clear_cache()
    yield
    refs.clear_cache()


def _cand(question: str, answer: str) -> Candidate:
    return Candidate(id="c1", question=question, answer_key=answer, domain="programming", topic="t",
                     difficulty="medium", question_type="coding", learning_objective="o",
                     variation_strategy="scenario")


# ======================================================================
# The reader, over every E7a question (R1-exec and R2) against the approved labels
# ======================================================================
def test_the_fixture_holds_every_e7a_question():
    assert len(QUESTIONS) == 87 and len({q["id"] for q in QUESTIONS}) == 87


@pytest.mark.parametrize("item", [q for q in QUESTIONS if q["label"] == "correct"], ids=lambda q: q["id"])
def test_no_correct_answer_is_held_to_an_unchanged_input_it_may_change(item):
    req = requirements.read(item["question"])
    assert not req.preserve_inputs or req.in_place


@pytest.mark.parametrize("item", [q for q in QUESTIONS if q["reason_group"] == "mutation"], ids=lambda q: q["id"])
def test_every_immutability_violation_question_states_the_requirement(item):
    assert requirements.read(item["question"]).preserve_inputs


def test_the_in_place_questions_with_correct_answers_are_in_place():
    by_id = {q["id"]: q for q in QUESTIONS}
    for qid in ("r2-q_e9de53dc5d", "r2-q_0feb8830dd"):
        req = requirements.read(by_id[qid]["question"])
        assert req.in_place and not req.preserve_inputs and not req.must_return


def test_the_merge_sort_return_contract_is_read():
    by_id = {q["id"]: q for q in QUESTIONS}
    assert requirements.read(by_id["r1-heldout-algorithms-4"]["question"]).must_return
    # No return clause: an in-place design stays acceptable.
    assert not requirements.read(by_id["r1-heldout-algorithms-0"]["question"]).must_return


@pytest.mark.parametrize("text,preserve,must_return,in_place", [
    ("The function must not modify the original list's nodes in any way.", True, False, False),
    ("The original list must not be modified.", True, False, False),
    ("The original array should remain unchanged.", True, False, False),
    ("The original linked list must remain intact.", True, False, False),
    ("Reverse the list without modifying the original list.", True, False, False),
    ("The function should not change the input.", True, False, False),
    ("You are not allowed to modify the `ListNode` class or create any new data structures.", False, False, False),
    ("You must not modify the linked list class.", False, False, False),
    ("Do not change the order of equal elements.", False, False, False),
    ("Implement merge sort and return the sorted array.", False, True, False),
    ("Write reverse(head) that returns the head of the reversed list.", False, True, False),
    ("Return a new list with the items reversed.", False, True, False),
    ("A new list should be returned with the tasks in reverse order.", False, True, False),
    ("The function should return True if n is prime.", False, False, False),
    ("Sort the array in place.", False, False, True),
    ("Sort the array in-place and return the sorted array.", False, False, True),
    ("Modify the list directly without creating any new nodes.", False, False, True),
    # Contradictory: neither is checked.
    ("Reverse the list in place. The original list must remain unchanged.", False, False, True),
    ("", False, False, False),
])
def test_clauses(text, preserve, must_return, in_place):
    req = requirements.read(text)
    assert (req.preserve_inputs, req.must_return, req.in_place) == (preserve, must_return, in_place)


def test_contradictory_requirements_are_reported_as_not_checked():
    req = requirements.read("Reverse the list in place. The original list must remain unchanged.")
    assert "contradictory requirements, not checked" in req.evidence


# ======================================================================
# The checks on the answer's behaviour (sandbox)
# ======================================================================
PRESERVE_Q = ("Given the head of a singly linked list, write reverse_list(head) that returns the head of the "
              "reversed list. The original list must not be modified.")
NO_CLAUSE_Q = "Given the head of a singly linked list, write reverse_list(head) that reverses it."
IN_PLACE_REVERSE = ("class ListNode:\n    def __init__(self, val=0, next=None):\n        self.val = val\n"
                    "        self.next = next\n\ndef reverse_list(head):\n    prev = None\n    while head:\n"
                    "        head.next, prev, head = prev, head, head.next\n    return prev")
COPYING_REVERSE = ("class ListNode:\n    def __init__(self, val=0, next=None):\n        self.val = val\n"
                   "        self.next = next\n\ndef reverse_list(head):\n    prev = None\n    while head:\n"
                   "        prev = ListNode(head.val, prev)\n        head = head.next\n    return prev")
# The reference model mutates the input too (30/30 captured references did).
MUTATING_REF = {
    "reference_code": ("def reverse_list(head):\n    prev = None\n    cur = head\n    while cur:\n"
                       "        nxt = cur.next\n        cur.next = prev\n        prev = cur\n        cur = nxt\n"
                       "    return prev"),
    "inputs": [[[]], [[1]], [[1, 2]], [[1, 2, 3, 4, 5]], [[7, 7, 3]]],
}

SORT_RETURN_Q = "Implement the merge sort algorithm and return the sorted array."
SORT_IN_PLACE_Q = "Implement the merge sort algorithm to sort the array in place."
SORT_REF = {"reference_code": "def merge_sort(arr):\n    return sorted(arr)",
            "inputs": [[[3, 1, 2]], [[5, 3, 8, 4, 2]], [[1]], [[2, 2, 1]], [[9, 8, 7, 6]]]}
IN_PLACE_SORT = "def merge_sort(arr):\n    arr.sort()"
COPY_SORT_PRESERVE_Q = ("Write merge_sort(arr) that returns a new sorted list. The original array must remain "
                        "unchanged.")


@pytest.mark.sandbox
class TestChecks:
    def _run(self, question, answer, ref):
        return validator.validate_python(_cand(question, answer), StubReference(ref))

    def test_a_mutating_answer_fails_even_when_the_reference_mutates_too(self):
        r = self._run(PRESERVE_Q, IN_PLACE_REVERSE, MUTATING_REF)
        assert r.status == "FAIL", r.failure_reason
        assert r.failure_reason.startswith("the question requires the input to stay unchanged; the answer modified "
                                           "it on 3 of 5 inputs")
        assert "The original list must not be modified" in r.failure_reason
        changed = [e for e in r.evidence if e["status"] == "failed"]
        assert len(changed) == 3 and all(e["expected"].startswith("argument unchanged") for e in changed)

    def test_a_copying_answer_passes(self):
        r = self._run(PRESERVE_Q, COPYING_REVERSE, MUTATING_REF)
        assert r.status == "PASS", r.failure_reason

    def test_without_the_clause_an_in_place_answer_is_unchanged(self):
        r = self._run(NO_CLAUSE_Q, IN_PLACE_REVERSE, MUTATING_REF)
        assert r.status == "PASS", r.failure_reason

    def test_a_return_contract_fails_an_answer_that_returns_nothing(self):
        r = self._run(SORT_RETURN_Q, IN_PLACE_SORT, SORT_REF)
        assert r.status == "FAIL" and "the answer returns nothing" in r.failure_reason
        assert "return the sorted array" in r.failure_reason

    def test_an_in_place_question_accepts_an_answer_that_returns_nothing(self):
        r = self._run(SORT_IN_PLACE_Q, IN_PLACE_SORT, SORT_REF)
        assert r.status == "PASS", r.failure_reason

    def test_a_returning_answer_passes_the_return_contract(self):
        r = self._run(SORT_RETURN_Q, "def merge_sort(arr):\n    return sorted(arr)", SORT_REF)
        assert r.status == "PASS", r.failure_reason

    def test_a_plain_list_sorted_in_place_breaks_the_preserve_clause(self):
        r = self._run(COPY_SORT_PRESERVE_Q, "def merge_sort(arr):\n    arr.sort()\n    return arr", SORT_REF)
        assert r.status == "FAIL" and "stay unchanged" in r.failure_reason

    def test_contradictory_requirements_check_nothing(self):
        q = "Implement merge sort in place. The original array must remain unchanged."
        r = self._run(q, IN_PLACE_SORT, SORT_REF)
        assert r.status == "PASS", r.failure_reason

    def test_no_qualifying_input_means_no_check(self):
        # The reference cannot run any input: nothing is checked, nothing is failed.
        broken = {**MUTATING_REF, "reference_code": "def reverse_list(head):\n    raise ValueError('x')"}
        r = self._run(PRESERVE_Q, IN_PLACE_REVERSE, broken)
        assert r.status == "UNVERIFIABLE"
