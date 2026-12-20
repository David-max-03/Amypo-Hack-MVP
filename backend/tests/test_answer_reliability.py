"""E1.1: answer verification reliability - regression tests.

Execution tests replay RECORDED (from the PS8 evaluation campaign's investigation) or
hand-written references, so no model is ever called, and run the real sandbox image (they
skip without Docker, like the other execution tests). Verdicts:

  PASS          >= 3 compared inputs, all agree with the reference; no checked listed test wrong
  FAIL          demonstrably wrong (two agreeing references, or a checked listed test is wrong)
  UNVERIFIABLE  cannot be decided - never PASS, never FAIL

and every reference input / listed test leaves exactly one evidence row.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from backend.app.answers import validator
from backend.app.answers.validator import _parameters, choose_entry, extract_python, unflatten
from backend.app.ps8 import seed_parser
from backend.app.schemas import AnswerValidation, Candidate
from backend.app.schemas import TestCase as Case

from .conftest import REPO_ROOT

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "answer_reliability"
ORIGINAL_FIXTURES = json.loads((_FIXTURE_DIR / "cases.json").read_text())["cases"]
# Approved label corrections are kept in their own file, so cases.json stays the historical
# record: each one names the original expectation, the corrected one, the requirement and why.
LABEL_CORRECTIONS = json.loads((_FIXTURE_DIR / "label_corrections.json").read_text())["corrections"]


def _corrected(cases: list[dict], corrections: list[dict]) -> list[dict]:
    by_case = {c["case"]: c for c in corrections}
    return [{**case, "expected_status": by_case[case["name"]]["corrected_expected_status"],
             "why": f"{case['why']} [approved label correction: {by_case[case['name']]['reasoning']}]"}
            if case["name"] in by_case else case for case in cases]


FIXTURES = _corrected(ORIGINAL_FIXTURES, LABEL_CORRECTIONS)


def test_every_label_correction_is_recorded_against_the_original_fixture():
    names = {c["name"]: c for c in ORIGINAL_FIXTURES}
    for corr in LABEL_CORRECTIONS:
        original = names.get(corr["case"])
        assert original is not None, f"correction for unknown case {corr['case']}"
        assert original["expected_status"] == corr["original_expected_status"], corr["case"]
        assert corr["corrected_expected_status"] != corr["original_expected_status"]
        assert corr["requirement"] and corr["requirement"] in original["question"], corr["case"]
        assert corr["reasoning"] and corr["approved_by"] and corr["approved_on"]
STATUSES = {"passed", "failed", "excluded", "not_checked"}
QUESTION = "Write a function rev(head) that reverses a singly linked list and returns the new head."
INPUTS = [[{"linked_list": []}], [{"linked_list": [1]}], [{"linked_list": [1, 2]}],
          [{"linked_list": [1, 2, 3, 4, 5]}], [{"linked_list": [5, 4, 3]}], [{"linked_list": [-7, 0, 7, 70]}]]


def _candidate(question: str, answer_key: str, test_cases=()) -> Candidate:
    return Candidate(id="q_test", question=question, answer_key=answer_key, domain="programming",
                     topic="linked lists", difficulty="medium", question_type="coding",
                     learning_objective="reverse a singly linked list", variation_strategy="scenario",
                     test_cases=[Case(**t) if isinstance(t, dict) else Case(input=t[0], expected_output=t[1])
                                 for t in test_cases])


def _use_references(monkeypatch, first: dict, second: dict | None) -> None:
    """The checker's independent references, replayed: no model call."""
    def fake(kind, question, *, signature="", ops=False, second_opinion=False, third_opinion=False, attempt=0,
             input_rules=None, client=None):
        return None if third_opinion else second if second_opinion else first
    monkeypatch.setattr(validator.refs, "reference", fake)


def _assert_no_input_disappears(result, candidate: Candidate, first: dict) -> None:
    code = extract_python(candidate.answer_key)
    entry, _signature, _ops = choose_entry(code, candidate.question)
    fed = len(unflatten(first["inputs"], len(_parameters(code, entry)))[:12])
    assert len(result.evidence) == fed + len(candidate.test_cases), (
        f"{len(result.evidence)} evidence rows for {fed} inputs + {len(candidate.test_cases)} listed tests")
    for row in result.evidence:
        assert row.get("status") in STATUSES, row
        if row["status"] in {"excluded", "not_checked"}:
            assert row.get("reason"), row


def _returned_unchanged(row: dict) -> bool:
    """A multi-node input whose output is the same list in its ORIGINAL order."""
    try:
        args, out = json.loads(row["input"]), json.loads(row["actual"])
    except (TypeError, ValueError):
        return False
    given = args[0].get("linked_list") if args and isinstance(args[0], dict) else None
    return bool(given) and len(given) >= 2 and isinstance(out, dict) and out.get("__linked_list__") == given


# ======================================================================
# The investigated campaign answer keys (B1-B7, B10; the four known-wrong answers)
# ======================================================================
@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestInvestigatedAnswerKeys:
    @pytest.mark.parametrize("case", FIXTURES, ids=[c["name"] for c in FIXTURES])
    def test_verdict_matches_what_the_code_actually_does(self, case, monkeypatch):
        refs = case["references"]
        _use_references(monkeypatch, refs["first"], refs["second"])
        cand = _candidate(case["question"], case["answer_key"], case["test_cases"])
        result = validator.validate_python(cand)
        assert result.status == case["expected_status"], f"{case['why']} -> {result.status}: {result.failure_reason}"
        _assert_no_input_disappears(result, cand, refs["first"])
        if "stack bug" in case["why"] and case["expected_status"] == "FAIL":
            # The evidence shows the bug itself: a multi-node list returned unchanged.
            assert any(_returned_unchanged(r) for r in result.evidence if r["status"] == "failed"), result.evidence

    def test_the_four_known_wrong_answers_all_fail(self, monkeypatch):
        wrong = [c for c in FIXTURES if c["source"].get("investigation_no") in {2, 5, 8, 9}]
        assert len(wrong) == 4
        for case in wrong:
            _use_references(monkeypatch, case["references"]["first"], case["references"]["second"])
            result = validator.validate_python(_candidate(case["question"], case["answer_key"], case["test_cases"]))
            assert result.status == "FAIL", (case["name"], result.failure_reason)

    def test_an_undefined_listnode_is_a_precise_fail_not_an_assumed_node(self, monkeypatch):
        case = next(c for c in FIXTURES if c["source"].get("investigation_no") == 10)
        _use_references(monkeypatch, case["references"]["first"], case["references"]["second"])
        result = validator.validate_python(_candidate(case["question"], case["answer_key"], case["test_cases"]))
        assert result.status == "FAIL"
        assert "`ListNode`" in result.failure_reason and "never defines" in result.failure_reason


# ======================================================================
# Node classes x behaviours (B1, B2, B3): leniency guard
# ======================================================================
def _reverse(p: str) -> str:
    return (f"def rev(head):\n    prev = None\n    while head:\n"
            f"        head.{p}, prev, head = prev, head, head.{p}\n    return prev\n")


def _stack_bug(p: str) -> str:
    return (f"def rev(head):\n    stack = []\n    while head:\n        stack.append(head)\n        head = head.{p}\n"
            f"    new_head = None\n    while stack:\n        node = stack.pop()\n"
            f"        node.{p} = new_head\n        new_head = node\n    return new_head\n")


UNCHANGED = "def rev(head):\n    return head\n"
SHAPES = {
    "harness ListNode (no class)": ("", "next"),
    "Node(data)": ("class Node:\n    def __init__(self, data):\n        self.data = data\n        self.next = None\n", "next"),
    "Employee(name, id)": ("class Employee:\n    def __init__(self, name, id):\n        self.name = name\n"
                           "        self.id = id\n        self.next = None\n", "next"),
    "Task(task_name, due_date)": ("class Task:\n    def __init__(self, task_name, due_date):\n"
                                  "        self.task_name = task_name\n        self.due_date = due_date\n"
                                  "        self.next = None\n", "next"),
    "keyword-only fields": ("class K:\n    def __init__(self, *, key, next=None):\n        self.key = key\n"
                            "        self.next = next\n", "next"),
    "dataclass": ("from dataclasses import dataclass\nfrom typing import Optional\n@dataclass\nclass N:\n"
                  "    val: int\n    next: Optional['N'] = None\n", "next"),
    "next_node pointer": ("class Book:\n    def __init__(self, title):\n        self.title = title\n"
                          "        self.next_node = None\n", "next_node"),
}
CANON = {"reference_code": _reverse("next"), "inputs": INPUTS}
CANON_2 = {"reference_code": ("def rev(head):\n    nodes = []\n    while head:\n        nodes.append(head)\n"
                              "        head = head.next\n    for a, b in zip(nodes[::-1], nodes[::-1][1:] + [None]):\n"
                              "        a.next = b\n    return nodes[-1] if nodes else None\n"), "inputs": INPUTS}


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestNodeShapes:
    @pytest.mark.parametrize("shape", list(SHAPES), ids=list(SHAPES))
    @pytest.mark.parametrize("behaviour, expected", [("correct", "PASS"), ("stack bug", "FAIL"), ("unchanged", "FAIL")])
    def test_every_node_shape_is_built_and_compared(self, shape, behaviour, expected, monkeypatch):
        cls_code, ptr = SHAPES[shape]
        body = {"correct": _reverse(ptr), "stack bug": _stack_bug(ptr), "unchanged": UNCHANGED}[behaviour]
        _use_references(monkeypatch, CANON, CANON_2)
        cand = _candidate(QUESTION, f"{cls_code}\n{body}")
        result = validator.validate_python(cand)
        assert result.status == expected, (shape, behaviour, result.failure_reason, result.evidence)
        assert not any("could not be built" in (r.get("reason") or "") for r in result.evidence), result.evidence
        _assert_no_input_disappears(result, cand, CANON)


# ======================================================================
# Exclusions (B4, B5), formats (B6, B7), evidence (B8)
# ======================================================================
@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestExclusionsAndFormats:
    def test_an_input_the_harness_cannot_build_never_fails_the_answer(self, monkeypatch):
        bad = ("class Bad:\n    def __init__(self, x):\n        raise ValueError('cannot build')\n"
               "        self.next = None\n") + _reverse("next")
        _use_references(monkeypatch, CANON, CANON_2)
        cand = _candidate(QUESTION, bad)
        result = validator.validate_python(cand)
        assert result.status == "UNVERIFIABLE", result.failure_reason      # never FAIL
        assert result.tests_failed == 0 and not [r for r in result.evidence if r["status"] == "failed"]
        built_out = [r for r in result.evidence if r["status"] == "excluded"]
        assert len(built_out) == 5 and all("could not be built for the answer" in r["reason"] for r in built_out)
        assert "5 input(s) excluded" in result.failure_reason
        _assert_no_input_disappears(result, cand, CANON)

    def test_inputs_the_reference_cannot_run_are_recorded_not_dropped(self, monkeypatch):
        picky = {"reference_code": ("def rev(head):\n    n, node = 0, head\n    while node:\n        n += 1\n"
                                    "        node = node.next\n    if n > 2:\n        raise ValueError('too long')\n")
                                   + _reverse("next").split("\n", 1)[1], "inputs": INPUTS}
        _use_references(monkeypatch, picky, picky)
        cand = _candidate(QUESTION, _reverse("next"))
        result = validator.validate_python(cand)
        excluded = [r for r in result.evidence if r["status"] == "excluded"]
        assert len(excluded) == 3 and all("the reference could not run" in r["reason"] for r in excluded)
        assert result.status == "PASS" and result.tests_run == 3       # 3 compared inputs remain
        _assert_no_input_disappears(result, cand, picky)

    def test_too_few_compared_inputs_is_unverifiable_and_says_why(self, monkeypatch):
        picky = {"reference_code": ("def rev(head):\n    if head is not None and head.next is not None:\n"
                                    "        raise ValueError('only short lists')\n    return head\n"),
                 "inputs": INPUTS}
        _use_references(monkeypatch, picky, picky)
        cand = _candidate(QUESTION, _stack_bug("next"))     # wrong, but nothing usable shows it
        result = validator.validate_python(cand)
        assert result.status == "UNVERIFIABLE" and result.tests_run == 2
        assert "only 2 usable test input(s)" in result.failure_reason and "4 input(s) excluded" in result.failure_reason

    def test_a_reference_returning_the_input_encoding_is_compared_canonically(self, monkeypatch):
        as_input = {"reference_code": ("def rev(head):\n    vals = []\n    while head:\n        vals.append(head.val)\n"
                                       "        head = head.next\n    return {'linked_list': vals[::-1] or None}\n"),
                    "inputs": INPUTS}
        _use_references(monkeypatch, as_input, as_input)
        assert validator.validate_python(_candidate(QUESTION, _reverse("next"))).status == "PASS"
        assert validator.validate_python(_candidate(QUESTION, UNCHANGED)).status == "FAIL"

    def test_listed_tests_in_common_notations_are_read_and_judged(self, monkeypatch):
        _use_references(monkeypatch, CANON, CANON_2)
        cand = _candidate(QUESTION, _reverse("next"), [
            ("10", "10"),                                         # a one-node list written as its value
            ("1 -> 2 -> 3 -> None", "3 -> 2 -> 1 -> None"),       # arrow notation
            ("1\n2\n3", "3\n2\n1"),                               # one value per line
            ("Node(1, Node(2))", "Node(2, Node(1))"),             # unreadable: not checked, never wrong
        ])
        result = validator.validate_python(cand)
        assert result.status == "PASS", result.failure_reason
        assert result.supplied_test_cases_checked == 3 and result.supplied_test_cases_wrong == 0
        unread = [r for r in result.evidence if r["status"] == "not_checked"]
        assert len(unread) == 1 and "could not be read" in unread[0]["reason"]
        _assert_no_input_disappears(result, cand, CANON)

    def test_a_listed_none_is_the_empty_list_not_a_node_holding_none(self, monkeypatch):
        _use_references(monkeypatch, CANON, CANON_2)
        result = validator.validate_python(_candidate(QUESTION, _reverse("next"), [("None", "None")]))
        assert result.status == "PASS", result.failure_reason
        assert result.supplied_test_cases_checked == 1 and result.supplied_test_cases_wrong == 0

    def test_a_wrong_listed_test_is_still_a_fail(self, monkeypatch):
        _use_references(monkeypatch, CANON, CANON_2)
        result = validator.validate_python(_candidate(QUESTION, _reverse("next"), [("1 -> 2 -> 3", "1 -> 2 -> 3")]))
        assert result.status == "FAIL" and "listed test cases have a wrong expected output" in result.failure_reason

    def test_evidence_is_never_truncated(self, monkeypatch):
        twelve = {"reference_code": _reverse("next"), "inputs": [[{"linked_list": list(range(k))}] for k in range(12)]}
        _use_references(monkeypatch, twelve, twelve)
        cand = _candidate(QUESTION, _reverse("next"), [("[1, 2]", "[2, 1]"), ("[7]", "[7]")])
        result = validator.validate_python(cand)
        assert len(result.evidence) == 14 and result.status == "PASS"


# ======================================================================
# Defects found by the E1.1 end-to-end run
#   A: a bare listed value against a multi-node output is ambiguous, never "wrong"
#   B: malformed reference inputs are excluded before execution, never blamed on the answer
# ======================================================================
MALFORMED = [[{}], [{"val": 1, "next": None}], [[{"val": 1}, {"val": 2}]]]
DICT_TOLERANT = ("def rev(head):\n    if isinstance(head, (dict, list)):\n        return head\n" +
                 _reverse("next").split("\n", 1)[1])


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestEndToEndDefects:
    def test_A_a_bare_value_for_a_longer_list_is_not_checked(self, monkeypatch):
        _use_references(monkeypatch, CANON, CANON_2)
        cand = _candidate(QUESTION, _reverse("next"), [("1 -> 2 -> 3 -> None", "3"), ("4 -> 5", "5")])
        result = validator.validate_python(cand)
        assert result.status == "PASS", result.failure_reason
        assert result.supplied_test_cases_checked == 0 and result.supplied_test_cases_wrong == 0
        ambiguous = [r for r in result.evidence if r["status"] == "not_checked"]
        assert len(ambiguous) == 2 and all("ambiguous" in r["reason"] for r in ambiguous)
        _assert_no_input_disappears(result, cand, CANON)

    def test_A_a_bare_value_still_checks_a_one_node_list(self, monkeypatch):
        _use_references(monkeypatch, CANON, CANON_2)
        right = validator.validate_python(_candidate(QUESTION, _reverse("next"), [("7", "7")]))
        assert right.status == "PASS" and right.supplied_test_cases_checked == 1
        wrong = validator.validate_python(_candidate(QUESTION, _reverse("next"), [("7", "8")]))
        assert wrong.status == "FAIL" and "listed test cases have a wrong expected output" in wrong.failure_reason

    def test_A_order_is_still_strict_for_full_lists(self, monkeypatch):
        _use_references(monkeypatch, CANON, CANON_2)
        result = validator.validate_python(_candidate(QUESTION, _reverse("next"), [("1 -> 2 -> 3", "1 -> 2 -> 3")]))
        assert result.status == "FAIL"

    def test_B_malformed_reference_inputs_are_excluded_never_run(self, monkeypatch):
        refs = {"reference_code": DICT_TOLERANT, "inputs": MALFORMED + INPUTS}
        _use_references(monkeypatch, refs, refs)
        cand = _candidate(QUESTION, _reverse("next"))
        result = validator.validate_python(cand)
        assert result.status == "PASS", result.failure_reason            # never a spurious FAIL
        bad = [r for r in result.evidence if r["status"] == "excluded"]
        assert len(bad) == 3 and all("malformed reference input" in r["reason"] for r in bad)
        assert result.tests_run == 6 and result.tests_failed == 0
        _assert_no_input_disappears(result, cand, refs)

    def test_B_a_known_wrong_answer_still_fails_beside_malformed_inputs(self, monkeypatch):
        refs = {"reference_code": DICT_TOLERANT, "inputs": MALFORMED + INPUTS}
        _use_references(monkeypatch, refs, {"reference_code": CANON_2["reference_code"], "inputs": refs["inputs"]})
        result = validator.validate_python(_candidate(QUESTION, _stack_bug("next")))
        assert result.status == "FAIL" and result.tests_failed >= 3, result.failure_reason
        assert all(r["status"] != "failed" for r in result.evidence if "malformed" in (r.get("reason") or ""))

    def test_B_every_spelling_of_the_empty_list_is_still_a_valid_input(self, monkeypatch):
        empties = [[None], [{"linked_list": []}], [{"linked_list": None}]]
        refs = {"reference_code": _reverse("next"), "inputs": empties}
        _use_references(monkeypatch, refs, refs)
        result = validator.validate_python(_candidate(QUESTION, _reverse("next")))
        assert result.status == "PASS" and result.tests_run == 3
        assert not [r for r in result.evidence if r["status"] == "excluded"]

    def test_B_multi_field_node_values_are_valid_inputs(self, monkeypatch):
        pairs = [[{"linked_list": [["T1", "d1"], ["T2", "d2"], ["T3", "d3"]]}],
                 [{"linked_list": [["T1", "d1"], ["T2", "d2"]]}], [{"linked_list": [["T9", "d9"]]}]]
        refs = {"reference_code": _reverse("next"), "inputs": pairs}
        _use_references(monkeypatch, refs, {"reference_code": CANON_2["reference_code"], "inputs": pairs})
        assert validator.validate_python(_candidate(QUESTION, _reverse("next"))).status == "PASS"
        assert validator.validate_python(_candidate(QUESTION, _stack_bug("next"))).status == "FAIL"

    def test_B_a_malformed_listed_input_is_not_checked(self, monkeypatch):
        _use_references(monkeypatch, CANON, CANON_2)
        cand = _candidate(QUESTION, _reverse("next"), [("{'val': 1}", "{'val': 1}")])
        result = validator.validate_python(cand)
        assert result.status == "PASS" and result.supplied_test_cases_checked == 0
        unusable = [r for r in result.evidence if r["status"] == "not_checked"]
        assert len(unusable) == 1 and "not a valid linked list" in unusable[0]["reason"]


# ======================================================================
# Fix C: a second reference can only CONFIRM a FAIL - never upgrade to PASS
# ======================================================================
TRUNCATE = "def rev(head):\n    if head is not None:\n        head.next = None\n    return head\n"
BROKEN = "def rev(head)\n    return head\n"                      # does not even load
RAISES = "def rev(head):\n    raise RuntimeError('reference crashed')\n"


def _ref(code: str) -> dict:
    return {"reference_code": code, "inputs": INPUTS}


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestFixC:
    def test_the_recorded_false_pass_on_5_can_no_longer_pass(self, monkeypatch):
        case = next(c for c in FIXTURES if c["name"].startswith("e2e_false_pass"))
        _use_references(monkeypatch, case["references"]["first"], case["references"]["second"])
        result = validator.validate_python(_candidate(case["question"], case["answer_key"], case["test_cases"]))
        assert result.status != "PASS"
        assert result.status == "UNVERIFIABLE" and "references are split" in result.reference_agreement
        split = [r for r in result.evidence if "references are split" in (r.get("reason") or "")]
        assert split and all("second_reference" in r for r in split)   # the disagreement is kept

    def test_direction_1_a_wrong_answer_backed_only_by_the_second_reference_is_unverifiable(self, monkeypatch):
        _use_references(monkeypatch, CANON, _ref(_stack_bug("next")))     # first right, second shares the bug
        result = validator.validate_python(_candidate(QUESTION, _stack_bug("next")))
        assert result.status == "UNVERIFIABLE" and "not passed" in result.failure_reason

    def test_direction_2_a_right_answer_against_a_wrong_first_reference_is_not_failed(self, monkeypatch):
        _use_references(monkeypatch, _ref(_stack_bug("next")), CANON_2)  # first wrong, second right
        result = validator.validate_python(_candidate(QUESTION, _reverse("next")))
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0   # no spurious FAIL, no PASS

    def test_two_agreeing_references_still_fail_a_wrong_answer(self, monkeypatch):
        _use_references(monkeypatch, CANON, CANON_2)
        result = validator.validate_python(_candidate(QUESTION, _stack_bug("next")))
        assert result.status == "FAIL" and "two independent references agree" in result.reference_agreement

    @pytest.mark.parametrize("answer, first", [(_reverse("next"), _stack_bug("next")), (_stack_bug("next"), _reverse("next"))],
                             ids=["right answer", "wrong answer"])
    def test_a_three_way_disagreement_is_unverifiable(self, answer, first, monkeypatch):
        _use_references(monkeypatch, _ref(first), _ref(TRUNCATE))
        result = validator.validate_python(_candidate(QUESTION, answer))
        assert result.status == "UNVERIFIABLE" and "disagree with each other" in result.reference_agreement

    @pytest.mark.parametrize("second, note", [(None, "no second reference"), (_ref(BROKEN), "did not run"),
                                              (_ref(RAISES), "could not run enough inputs")],
                             ids=["missing", "does not load", "cannot run any input"])
    @pytest.mark.parametrize("answer, first", [(_reverse("next"), _stack_bug("next")), (_stack_bug("next"), _reverse("next"))],
                             ids=["right answer", "wrong answer"])
    def test_an_unusable_second_reference_never_votes(self, answer, first, second, note, monkeypatch):
        _use_references(monkeypatch, _ref(first), second)
        result = validator.validate_python(_candidate(QUESTION, answer))
        assert result.status == "UNVERIFIABLE" and note in result.reference_agreement

    @pytest.mark.parametrize("first", [None, _ref(BROKEN)], ids=["missing", "does not load"])
    def test_an_unusable_first_reference_is_unverifiable(self, first, monkeypatch):
        _use_references(monkeypatch, first, CANON_2)
        for answer in (_reverse("next"), _stack_bug("next")):
            assert validator.validate_python(_candidate(QUESTION, answer)).status == "UNVERIFIABLE"


# ======================================================================
# The evaluation harness keeps every verification attempt complete (B9)
# ======================================================================
def _load_harness():
    spec = importlib.util.spec_from_file_location("ps8_eval_under_test", REPO_ROOT / "scripts" / "ps8_eval.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_harness_saves_every_attempt_complete_and_never_overwrites(tmp_path, monkeypatch):
    harness = _load_harness()
    snapshot = tmp_path / "snapshot"
    (snapshot / "data").mkdir(parents=True)
    (snapshot / "data" / "question_bank.json").write_text('{"questions": []}')
    run = tmp_path / "run"
    run.mkdir()
    seed = seed_parser.heuristic_parse("Write a function to reverse a singly linked list.", "programming")
    variation = {"question": QUESTION, "answer_key": _reverse("next"), "domain": "programming", "topic": "linked lists",
                 "subtopic": None, "difficulty_label": "medium", "difficulty": 0.55, "question_type": "coding",
                 "learning_objective": "reverse", "test_cases": [], "variation_strategy": "scenario",
                 "strategy_label": "", "solution_method": "iterative"}
    (run / "manifest.json").write_text(json.dumps({"run_id": "r1", "snapshot": str(snapshot)}))
    (run / "response.json").write_text(json.dumps({"seed_metadata": seed.model_dump(mode="json"), "variations": [
        {**variation, "id": "q1"}, {**variation, "id": "q2"}]}))
    (run / "answers.json").write_text('{"campaign": "frozen evidence"}')
    frozen = hashlib.sha256((run / "answers.json").read_bytes()).hexdigest()

    evidence = [{"input": "[1]", "expected": "1", "actual": "1", "passed": True, "status": "passed"}]
    monkeypatch.setattr("backend.app.answers.validator.validate_answer",
                        lambda c, s, r, **kw: AnswerValidation(status="PASS", method="execution", tests_run=3,
                                                               tests_passed=3, evidence=evidence))
    monkeypatch.setattr(harness, "WORK_ROOT", tmp_path / "work")
    for key in ("AMYPO_DATA_DIR", "AMYPO_OLLAMA_HOST", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        monkeypatch.setenv(key, "restored-after-test")          # the harness sets these; undone at teardown

    harness.cmd_answers(argparse.Namespace(run_dir=str(run), repeat=2))
    out = json.loads((run / "answers_v2.json").read_text())
    assert out["repeat"] == 2 and len(out["attempts"]) == 2
    for attempt in out["attempts"]:
        assert [r["id"] for r in attempt["results"]] == ["q1", "q2"]
        for r in attempt["results"]:
            assert r["answer_validation"]["evidence"] == evidence      # the complete result, per attempt
    assert out["summary"]["identical_across_attempts"] == 2
    assert hashlib.sha256((run / "answers.json").read_bytes()).hexdigest() == frozen

    first = (run / "answers_v2.json").read_bytes()
    harness.cmd_answers(argparse.Namespace(run_dir=str(run), repeat=1))
    assert (run / "answers_v2.json").read_bytes() == first              # never overwritten
    assert len(list(run.glob("answers_v2_*.json"))) == 1
