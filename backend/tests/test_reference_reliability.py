"""E1.2: reference reliability - an unusable reference is replaced, never trusted.

A reference that is missing, does not load or cannot run its own inputs says nothing about
the answer, so a fresh one (a new seed) replaces it, up to `reference_max_attempts` calls.
Only the reference's OWN results decide this: the answer's outputs never cause or prevent
a replacement. References are replayed per attempt (no model call); execution tests run
the real sandbox image and skip without Docker.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest

from backend.app.answers import input_format
from backend.app.answers import reference as refs
from backend.app.answers import validator
from backend.app.config import settings
from backend.app.core import ollama_client as oc

from backend.app.schemas import Candidate
from backend.app.schemas import TestCase as Case

from .test_answer_reliability import CANON, CANON_2, INPUTS, QUESTION, TRUNCATE, _candidate, _reverse, _stack_bug

E4 = json.loads((Path(__file__).parent / "fixtures" / "answer_reliability" / "e4_regressions.json").read_text())["cases"]

BROKEN = {"reference_code": "def rev(head)\n    return head\n", "inputs": INPUTS}           # does not load
RAISES = {"reference_code": "def rev(head):\n    raise RuntimeError('crashed')\n", "inputs": INPUTS}
MISREADS = {"reference_code": "def rev(head):\n    return head['linked_list'][::-1]\n", "inputs": INPUTS}  # #7's mistake
PAIRS = {"reference_code": _reverse("next"),                                                # U1: raw pairs
         "inputs": [[[[1, "Alice"], [2, "Bob"]]], [[[3, "Cy"]]], [[[4, "Di"], [5, "Ed"], [6, "Fe"]]]]}
TWO_INPUTS = {"reference_code": _reverse("next"), "inputs": INPUTS[:2]}


class Scripted:
    """References replayed by attempt: `first[n]` / `second[n]` / `third[n]` answer call n
    (the last one repeats; no third reference unless given). Records every call as
    (opinion, attempt) - opinion 0, 1 or 2."""

    def __init__(self, monkeypatch, first: list, second: list | None = None, third: list | None = None) -> None:
        self.scripts, self.calls, self.rules = [first, second or [CANON_2], third or [None]], [], []
        monkeypatch.setattr(validator.refs, "reference", self)

    def __call__(self, kind, question, *, signature="", ops=False, second_opinion=False, third_opinion=False,
                 attempt=0, input_rules=None, client=None):
        opinion = 2 if third_opinion else 1 if second_opinion else 0
        self.calls.append((opinion, attempt))
        self.rules.append(input_rules)
        script = self.scripts[opinion]
        return script[min(attempt, len(script) - 1)]

    def attempts(self, opinion: int | bool = 0) -> list[int]:
        return [a for o, a in self.calls if o == int(opinion)]


def _check(answer: str):
    return validator.validate_python(_candidate(QUESTION, answer))


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestReplacement:
    @pytest.mark.parametrize("bad, why", [(None, "no reference was produced"), (BROKEN, "does not load"),
                                          (RAISES, "runs on only 0"), (MISREADS, "runs on only"),
                                          (PAIRS, "malformed"), (TWO_INPUTS, "runs on only 2")],
                             ids=["missing", "does not load", "raises", "misreads its input", "raw pairs",
                                  "too few inputs"])
    def test_an_unusable_first_reference_is_replaced_and_the_new_one_used(self, bad, why, monkeypatch):
        script = Scripted(monkeypatch, [bad, CANON])
        result = _check(_reverse("next"))
        assert result.status == "PASS" and script.attempts() == [0, 1]
        assert "1 unusable reference(s) replaced first" in result.reference_agreement
        assert why in result.reference_agreement

    def test_a_replaced_reference_still_fails_a_wrong_answer(self, monkeypatch):
        script = Scripted(monkeypatch, [BROKEN, CANON], [CANON_2])
        result = _check(_stack_bug("next"))
        assert result.status == "FAIL" and script.attempts() == [0, 1]
        assert "two independent references agree" in result.reference_agreement

    @pytest.mark.parametrize("bad", [None, BROKEN, RAISES], ids=["missing", "does not load", "raises"])
    def test_the_attempt_limit_is_respected_then_unverifiable(self, bad, monkeypatch):
        script = Scripted(monkeypatch, [bad])
        for answer in (_reverse("next"), _stack_bug("next")):
            script.calls.clear()
            result = _check(answer)
            assert result.status == "UNVERIFIABLE" and script.attempts() == [0, 1, 2]
            assert "3 reference(s) tried, none usable" in result.failure_reason

    def test_one_attempt_restores_the_previous_behaviour(self, monkeypatch):
        monkeypatch.setattr(settings, "reference_max_attempts", 1)
        script = Scripted(monkeypatch, [BROKEN, CANON])
        assert _check(_reverse("next")).status == "UNVERIFIABLE" and script.attempts() == [0]

    def test_the_most_usable_reference_is_kept_when_none_qualifies(self, monkeypatch):
        script = Scripted(monkeypatch, [BROKEN, TWO_INPUTS, RAISES])
        result = _check(_reverse("next"))
        assert script.attempts() == [0, 1, 2]
        assert result.status == "UNVERIFIABLE" and result.tests_run == 2   # TWO_INPUTS, the best of three


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestAnswerIndependence:
    """A replacement is decided by the reference alone, so it cannot steer the verdict."""

    @pytest.mark.parametrize("first", [[CANON], [BROKEN, CANON], [RAISES, PAIRS, CANON]],
                             ids=["usable", "one replaced", "two replaced"])
    def test_the_answer_never_changes_how_many_references_are_requested(self, first, monkeypatch):
        seen = []
        for answer in (_reverse("next"), _stack_bug("next"), "def rev(head):\n    return None\n",
                       "def rev(head):\n    raise ValueError('answer crashed')\n"):
            script = Scripted(monkeypatch, first)
            _check(answer)
            seen.append(script.attempts())
        assert all(s == seen[0] for s in seen) and seen[0] == list(range(len(first)))

    def test_disagreeing_with_the_answer_never_triggers_a_new_first_reference(self, monkeypatch):
        script = Scripted(monkeypatch, [{"reference_code": _stack_bug("next"), "inputs": INPUTS}, CANON], [CANON_2])
        result = _check(_reverse("next"))      # a usable but WRONG first reference
        assert script.attempts() == [0]        # kept: only its own results count, not the disagreement
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0   # Fix C: no spurious FAIL


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestSecondReference:
    @pytest.mark.parametrize("bad", [None, BROKEN, RAISES, MISREADS], ids=["missing", "does not load", "raises",
                                                                          "misreads its input"])
    def test_an_unusable_second_reference_is_replaced(self, bad, monkeypatch):
        script = Scripted(monkeypatch, [CANON], [bad, CANON_2])
        result = _check(_stack_bug("next"))
        assert result.status == "FAIL" and script.attempts(True) == [0, 1]
        assert "1 unusable second reference(s) replaced first" in result.reference_agreement

    @pytest.mark.parametrize("bad", [None, BROKEN, RAISES], ids=["missing", "does not load", "raises"])
    def test_a_second_reference_that_never_qualifies_casts_no_vote(self, bad, monkeypatch):
        script = Scripted(monkeypatch, [CANON], [bad])
        result = _check(_stack_bug("next"))
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0 and script.attempts(True) == [0, 1, 2]
        assert "(3 tried)" in result.reference_agreement

    def test_the_second_reference_sides_with_the_answer_after_a_replacement_still_no_pass(self, monkeypatch):
        script = Scripted(monkeypatch, [CANON], [BROKEN, {"reference_code": _stack_bug("next"), "inputs": INPUTS}])
        result = _check(_stack_bug("next"))
        assert result.status == "UNVERIFIABLE" and "references are split" in result.reference_agreement
        assert script.attempts(True) == [0, 1]


# ----------------------------------------------------------------------
# Seeds and the prompt (no sandbox)
# ----------------------------------------------------------------------
class SeedSpy:
    model = None

    def __init__(self, reply: dict | None) -> None:
        self.reply, self.seeds, self.prompts = reply, [], []

    def generate(self, prompt, *, seed=None, **_):
        self.seeds.append(seed)
        self.prompts.append(prompt)
        return json.dumps(self.reply) if self.reply is not None else "not json"


@pytest.fixture(autouse=True)
def _fresh_reference_cache():
    refs.clear_cache()
    yield
    refs.clear_cache()


def test_each_attempt_is_a_fresh_seeded_call(monkeypatch):
    monkeypatch.setattr(settings, "reference_seed", 7)
    spy = SeedSpy(CANON)
    for attempt in range(3):
        refs.reference("python", QUESTION, signature="def rev(head):", attempt=attempt, client=spy)
    refs.reference("python", QUESTION, signature="def rev(head):", second_opinion=True, client=spy)
    refs.reference("python", QUESTION, signature="def rev(head):", second_opinion=True, third_opinion=True,
                   client=spy)
    refs.reference("python", QUESTION, signature="def rev(head):", attempt=1, client=spy)     # cached: no call
    assert spy.seeds == [7, 8, 9, 107, 207]


def test_a_failed_call_is_not_cached_so_the_same_attempt_can_be_retried(monkeypatch):
    spy = SeedSpy(None)
    assert refs.reference("python", QUESTION, signature="def rev(head):", client=spy) is None
    spy.reply = CANON
    assert refs.reference("python", QUESTION, signature="def rev(head):", client=spy) == CANON
    assert len(spy.seeds) == 2


def test_a_negative_seed_means_unseeded(monkeypatch):
    monkeypatch.setattr(settings, "reference_seed", -1)
    spy = SeedSpy(CANON)
    refs.reference("python", QUESTION, signature="def rev(head):", client=spy)
    assert spy.seeds == [None]


def _captured_payloads(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"response": "{}"})

    real_client = httpx.Client
    monkeypatch.setattr(oc.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    return sent


def test_the_ollama_request_is_unchanged_without_a_seed(monkeypatch):
    sent = _captured_payloads(monkeypatch)
    oc.OllamaClient().generate("p", temperature=0.2)
    oc.OllamaClient().generate("p", temperature=0.2, seed=8)
    assert "seed" not in sent[0]["options"]
    assert sent[1]["options"]["seed"] == 8
    assert {k: v for k, v in sent[1]["options"].items() if k != "seed"} == sent[0]["options"]


# ======================================================================
# Fix A: the reference prompt follows the question's own representation
# ======================================================================
# (Fix A's generic input rules are superseded by Fix A': the rules are now built from the
# format the question defines - see test_input_format.py - and must still carry no example
# values.)
def test_fix_A_the_default_input_rules_carry_no_example_values():
    rules = refs.NONE_RULES
    assert "Alice" not in rules and "Bob" not in rules
    assert not re.search(r"\d", rules)            # no concrete example values at all
    assert "Never use\n  values that are unrelated to the question" in rules


@pytest.mark.answer_verification
@pytest.mark.sandbox
def test_fix_A_the_alice_question_is_asked_for_plain_lists_without_example_values():
    case = E4["alice_regression"]
    spy = SeedSpy(case["e3_first"][0]["reference"])
    validator.validate_python(_recorded(case), spy)
    assert spy.prompts and "Alice" not in spy.prompts[0]
    assert "ordinary Python lists" in spy.prompts[0] and "linked_list\": [...]" not in spy.prompts[0]


def _recorded(case: dict) -> Candidate:
    return Candidate(id=case["id"], question=case["question"], answer_key=case["answer_key"], domain="programming",
                     topic="linked lists", difficulty="medium", question_type="coding",
                     learning_objective="reverse a linked list with a stack", variation_strategy="scenario",
                     test_cases=[Case(**t) for t in case["test_cases"]])


def _refs(entries: list[dict]) -> list[dict]:
    return [e["reference"] for e in entries]


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestFixAAliceRegression:
    """q_cd241fb308: a CORRECT answer to a question whose "linked list" is a plain Python list."""

    def test_the_recorded_e4_references_reproduce_the_regression_and_never_fail_the_answer(self, monkeypatch):
        case = E4["alice_regression"]
        assert all("Alice" in json.dumps(r["inputs"]) for r in _refs(case["e4_first"]))   # copied from the prompt
        script = Scripted(monkeypatch, _refs(case["e4_first"]), _refs(case["e4_second"]))
        result = validator.validate_python(_recorded(case))
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0
        assert "3 reference(s) tried, none usable" in result.failure_reason and script.attempts() == [0, 1, 2]

    def test_a_plain_list_reference_as_fix_A_asks_for_passes_the_answer(self, monkeypatch):
        case = E4["alice_regression"]
        Scripted(monkeypatch, _refs(case["e3_first"])[:1])
        result = validator.validate_python(_recorded(case))
        assert result.status == "PASS" and result.tests_run >= 3


# ======================================================================
# Fix B: a third reference, only when the first two disagree
# ======================================================================
@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestFixBQuestion8:
    """#8 q_6d99be341b: a KNOWN-WRONG answer (stack bug). In E4 the seeded second reference
    had the same bug, so the references were split (UNVERIFIABLE on all three attempts)."""

    def _run(self, monkeypatch, third: list):
        case = E4["q8_split"]
        script = Scripted(monkeypatch, _refs(case["e4_first"]), _refs(case["e4_second"]), third)
        return validator.validate_python(_recorded(case)), script

    def test_the_recorded_split_without_a_third_reference_stays_unverifiable(self, monkeypatch):
        result, script = self._run(monkeypatch, [None])
        assert result.status == "UNVERIFIABLE" and "references are split" in result.reference_agreement
        assert "no third reference (3 tried)" in result.reference_agreement and script.attempts(2) == [0, 1, 2]

    def test_a_third_reference_agreeing_with_the_first_confirms_the_fail(self, monkeypatch):
        third = E4["q8_split"]["e3_second"][0]["reference"]      # a recorded, correct reference
        result, script = self._run(monkeypatch, [third])
        assert result.status == "FAIL" and script.attempts(2) == [0]
        assert "the first, with the second or the third" in result.reference_agreement
        failed = [r for r in result.evidence if r["status"] == "failed"]
        assert failed and all("second_reference" in r and "third_reference" in r for r in failed)

    def test_a_third_reference_with_the_same_bug_never_passes_the_answer(self, monkeypatch):
        result, _ = self._run(monkeypatch, _refs(E4["q8_split"]["e4_second"]))
        assert result.status == "UNVERIFIABLE" and "references are split" in result.reference_agreement

    def test_a_recorded_third_reference_that_does_not_run_casts_no_vote(self, monkeypatch):
        fenced = E4["q8_split"]["e3_second"][2]["reference"]     # recorded: its code starts with "python"
        result, _ = self._run(monkeypatch, [fenced])
        assert result.status == "UNVERIFIABLE" and "the third reference did not run" in result.reference_agreement


BUG = {"reference_code": _stack_bug("next"), "inputs": INPUTS}
CUT = {"reference_code": TRUNCATE, "inputs": INPUTS}


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestFixBSafety:
    def test_no_third_reference_when_the_first_two_agree(self, monkeypatch):
        script = Scripted(monkeypatch, [CANON], [CANON_2], [CANON])
        assert _check(_stack_bug("next")).status == "FAIL" and script.attempts(2) == []

    def test_no_third_reference_when_there_is_no_usable_second(self, monkeypatch):
        script = Scripted(monkeypatch, [CANON], [None], [CANON_2])
        assert _check(_stack_bug("next")).status == "UNVERIFIABLE" and script.attempts(2) == []

    @pytest.mark.parametrize("third", [None, BROKEN, RAISES], ids=["missing", "does not load", "raises"])
    @pytest.mark.parametrize("answer, first, second", [(_stack_bug("next"), CANON, BUG), (_reverse("next"), BUG, CANON_2)],
                             ids=["wrong answer, second shares its bug", "right answer, first wrong"])
    def test_a_missing_or_failed_third_reference_is_unverifiable(self, answer, first, second, third, monkeypatch):
        script = Scripted(monkeypatch, [first], [second], [third])
        result = _check(answer)
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0 and script.attempts(2) == [0, 1, 2]

    @pytest.mark.parametrize("third", [CANON, CUT], ids=["third agrees with the answer", "third agrees with nobody"])
    def test_the_third_reference_cannot_create_a_false_fail(self, third, monkeypatch):
        Scripted(monkeypatch, [BUG], [CANON_2], [third])       # a RIGHT answer, a wrong first reference
        result = _check(_reverse("next"))
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0

    def test_the_third_reference_cannot_create_a_false_pass(self, monkeypatch):
        Scripted(monkeypatch, [CANON], [BUG], [BUG])           # both later references share the answer's bug
        result = _check(_stack_bug("next"))
        assert result.status == "UNVERIFIABLE" and "references are split" in result.reference_agreement

    @pytest.mark.parametrize("answer, first", [(_reverse("next"), BUG), (_stack_bug("next"), CANON)],
                             ids=["right answer", "wrong answer"])
    def test_second_and_third_agreeing_only_with_each_other_settle_nothing(self, answer, first, monkeypatch):
        Scripted(monkeypatch, [first], [CUT], [CUT])
        result = _check(answer)
        assert result.status == "UNVERIFIABLE" and "three references disagree" in result.reference_agreement

    def test_an_unusable_third_reference_is_replaced(self, monkeypatch):
        script = Scripted(monkeypatch, [CANON], [BUG], [BROKEN, CANON_2])
        result = _check(_stack_bug("next"))
        assert result.status == "FAIL" and script.attempts(2) == [0, 1]
        assert "1 unusable third reference(s) replaced first" in result.reference_agreement

    def test_the_answer_output_does_not_decide_whether_a_third_is_asked(self, monkeypatch):
        # The first two references disagree with each other; two wrong answers with different outputs.
        # E1.3 A1: QUESTION says "returns the new head", so an answer returning None on every
        # input now FAILs on that explicit requirement before any tie-break; the second wrong
        # answer therefore returns something (its input, unreversed).
        for answer in (_stack_bug("next"), "def rev(head):\n    return head\n"):
            script = Scripted(monkeypatch, [CANON], [CUT], [CANON_2])
            assert _check(answer).status == "FAIL" and script.attempts(2) == [0]


# ======================================================================
# Fix A': the input format comes from the QUESTION, never from the answer
# ======================================================================
E5 = json.loads((Path(__file__).parent / "fixtures" / "answer_reliability" / "e5_regressions.json").read_text())["cases"]


def _entry_name(answer_key: str) -> str:
    return re.search(r"def (\w+)\(", answer_key).group(1)


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestFixA2RecordedE5Failures:
    """#3, #4, #7, #13: CORRECT answers that were UNVERIFIABLE 3/3 in E5 because the Fix A
    prompt left the representation to the model. Replayed with the exact E5 references."""

    @pytest.mark.parametrize("label, kind, fields", [("q3", "nodes_multi", ["student's ID", "name"]),
                                                     ("q4", "nodes_multi", ["task name", "due date"]),
                                                     ("q7", "nodes", []), ("q13", "nodes", [])])
    def test_each_question_now_gets_an_explicit_format_instruction(self, label, kind, fields, monkeypatch):
        case = E5[label]
        script = Scripted(monkeypatch, _refs(case["e5_first"]))
        validator.validate_python(_recorded(case))
        rules = script.rules[0]
        param = re.search(r"def \w+\((\w+)", case["answer_key"]).group(1)     # the call contract's list argument
        assert rules == input_format.instruction(input_format.resolve(case["question"]), [param])
        assert f"The argument `{param}` is the head of a singly linked list of nodes" in rules
        assert input_format.resolve(case["question"]).kind == kind
        assert all(f in rules for f in fields)
        assert not re.search(r"\d", rules) and "Alice" not in rules
        assert all(r == rules for r in script.rules)              # first, replacement and later references alike

    @pytest.mark.parametrize("label", ["q3", "q4", "q13"])
    def test_the_recorded_references_that_break_the_format_never_fail_the_answer(self, label, monkeypatch):
        case = E5[label]
        Scripted(monkeypatch, _refs(case["e5_first"]))
        result = validator.validate_python(_recorded(case))
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0
        assert "3 reference(s) tried, none usable" in result.failure_reason

    def test_q7_recorded_references_now_verify_because_the_checker_builds_the_questions_nodes(self, monkeypatch):
        # The E5 references wrote plain integer lists for a node question; the question's
        # format turns them into nodes for BOTH sides, so the correct answer is compared.
        case = E5["q7"]
        Scripted(monkeypatch, _refs(case["e5_first"]))
        result = validator.validate_python(_recorded(case))
        assert result.status == "PASS" and result.tests_run >= 3
        assert "input format: linked-list nodes" in result.reference_agreement

    def test_q7_a_wrong_answer_on_the_same_references_is_never_passed(self, monkeypatch):
        case = {**E5["q7"], "answer_key": f"def {_entry_name(E5['q7']['answer_key'])}(head):\n    return head\n",
                "test_cases": []}
        Scripted(monkeypatch, _refs(E5["q7"]["e5_first"]))            # no second reference: cannot confirm
        result = validator.validate_python(_recorded(case))
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0


REV_PLAIN = "def rev(head):\n    return head[::-1]\n"                  # treats the argument as a Python list
REV_BROKEN = "def rev(head):\n    raise ValueError('answer crashed')\n"
REV_NOT_LOADING = "import not_a_module\ndef rev(head):\n    return head[::-1]\n"


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestFixA2CandidateIndependence:
    def _prompts(self, answer: str, question: str = QUESTION) -> list[str]:
        refs.clear_cache()
        spy = SeedSpy(CANON)
        validator.validate_python(_candidate(question, answer), spy)
        return spy.prompts

    def test_the_answer_never_changes_the_reference_prompt(self):
        prompts = [self._prompts(a) for a in (_reverse("next"), REV_PLAIN, REV_BROKEN)]
        firsts = [p[0] for p in prompts]
        assert firsts[0] == firsts[1] == firsts[2]                    # byte-identical
        assert "is the head of a singly linked list of nodes" in firsts[0]

    def test_the_answer_never_changes_the_inputs(self, monkeypatch):
        seen = []
        real = validator.sandbox.run

        def spy_run(job):
            if "reference" in job:
                seen.append(json.dumps(job["cases"], sort_keys=True))
            return real(job)
        monkeypatch.setattr(validator.sandbox, "run", spy_run)
        for answer in (_reverse("next"), REV_PLAIN, REV_BROKEN):
            Scripted(monkeypatch, [CANON])
            validator.validate_python(_candidate(QUESTION, answer))
        assert len(seen) == 3 and seen[0] == seen[1] == seen[2]

    @pytest.mark.parametrize("answer", [REV_PLAIN, REV_NOT_LOADING], ids=["plain-list answer", "and does not load"])
    def test_a_wrong_representation_answer_is_unverifiable_never_pass_or_fail(self, answer, monkeypatch):
        Scripted(monkeypatch, [CANON], [CANON_2], [CANON])
        result = validator.validate_python(_candidate(QUESTION, answer))
        assert result.status == "UNVERIFIABLE" and result.tests_failed == 0
        assert "works on plain Python lists, but the question defines linked-list nodes" in result.failure_reason

    def test_a_node_answer_to_a_plain_list_question_is_unverifiable(self, monkeypatch):
        case = E4["alice_regression"]
        node_answer = "def reverse_linked_list(linked_list):\n    prev = None\n    while linked_list:\n" \
                      "        linked_list.next, prev, linked_list = prev, linked_list, linked_list.next\n    return prev\n"
        Scripted(monkeypatch, _refs(case["e3_first"])[:1])
        result = validator.validate_python(_recorded({**case, "answer_key": node_answer, "test_cases": []}))
        assert result.status == "UNVERIFIABLE" and "works on linked-list nodes" in result.failure_reason

    def test_an_answer_that_ignores_its_argument_is_judged_not_excused(self, monkeypatch):
        # No positive evidence of a list representation: compared normally, and wrong.
        Scripted(monkeypatch, [CANON], [CANON_2])
        result = validator.validate_python(_candidate(QUESTION, "def rev(head):\n    return head\n"))
        assert result.status == "FAIL"


def test_unrelated_values_the_recorded_e5_q3_references_used_names_the_new_prompt_never_shows(monkeypatch):
    case = E5["q3"]
    recorded = json.dumps([r["reference"]["inputs"] for r in case["e5_first"]])
    assert "Alice" in recorded and "Bob" in recorded                  # what E5's references generated
    assert "Alice" not in case["question"] and "Bob" not in case["question"]
    rules = input_format.instruction(input_format.resolve(case["question"]), ["head"])
    spy = SeedSpy(case["e5_first"][0]["reference"])
    refs.reference("python", case["question"], signature="def reverse(head):", input_rules=rules, client=spy)
    prompt = spy.prompts[0]
    assert "Alice" not in prompt and "Bob" not in prompt              # zero values to copy from the prompt
    assert "in this order: student's ID, name" in prompt and "[<student's ID>, <name>]" in prompt
