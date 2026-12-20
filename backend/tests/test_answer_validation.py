"""Answer correctness: is the generated ANSWER right, not only the question?

Two kinds of test:

* unit tests of extraction, routing, the decision gate and the grounding validator,
  which never execute anything;
* execution tests (marked `sandbox`), which run answers in the real isolated
  container and skip when Docker or the image is unavailable.

The model is never called. Independent references are scripted by `ScriptedReference`,
which answers the reference prompts the way a model would: with reference code and
INPUTS only. Expected outputs always come from executing the reference in the sandbox.

Tests A-J of the specification are marked in each test's name.
"""

from __future__ import annotations

import json

import pytest

from backend.app import pipeline
from backend.app.answers import reference as refs
from backend.app.answers import validator
from backend.app.answers.sandbox import SandboxUnavailable, sandbox
from backend.app.config import settings
from backend.app.decision.decision_engine import decide
from backend.app.ps8 import seed_parser
from backend.app.ps8.contract import build_contract
from backend.app.schemas import (
    AnswerValidation,
    Candidate,
    Claim,
    EvidenceItem,
    ReliabilityVerification,
    StructuralValidation,
)
from backend.app.schemas import TestCase as Case

from .conftest import FakeOllama


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
class ScriptedReference:
    """Stands in for the model on reference prompts.

    `first` answers the normal reference request, `second` the tie-break request
    (made at a different temperature).
    """

    model = None

    def __init__(self, first: dict | None, second: dict | None = None) -> None:
        self.first, self.second = first, second
        self.calls: list[float] = []

    def generate(self, prompt, *, temperature=None, **_):
        self.calls.append(temperature)
        reply = self.second if temperature == 0.6 else self.first
        return json.dumps(reply) if reply is not None else "not json"


@pytest.fixture(autouse=True)
def _fresh_reference_cache():
    refs.clear_cache()
    yield
    refs.clear_cache()


def _seed(text: str, domain: str = "programming"):
    seed = seed_parser.heuristic_parse(text, domain)
    return seed.model_copy(update={"contract": build_contract(seed)})


def _cand(question, answer, *, qt="coding", domain="programming", tests=()):
    return Candidate(
        id="c1", question=question, answer_key=answer, domain=domain, topic="t",
        difficulty="medium", question_type=qt, learning_objective="o", variation_strategy="scenario",
        test_cases=[Case(input=i, expected_output=o) for i, o in tests],
    )


def _sv(passed=True):
    return StructuralValidation(
        concept_preserved=passed, difficulty_match=True, is_duplicate=False, meaningful_variation=True,
        passed=passed, semantic_similarity=0.7, lexical_similarity=0.3, concept_overlap=0.8,
        difficulty_delta=0.0, reasons=[] if passed else ["concept drift"],
    )


def _rv(score=0.9, verdict="trustworthy"):
    return ReliabilityVerification(
        reliability_score=score, confidence_score=0.8, hallucination_probability=0.05, verdict=verdict,
    )


# ---- Algorithms: primality ------------------------------------------------
PRIME_SEED = "Write a function to check whether a number is prime."
PRIME_Q = ("A cryptography startup needs a routine that decides if a given integer key candidate "
           "is a prime number. Write the function is_prime(n) and return True or False.")
PRIME_REF = {
    "reference_code": ("def is_prime(n):\n    if n < 2:\n        return False\n    i = 2\n"
                       "    while i * i <= n:\n        if n % i == 0:\n            return False\n"
                       "        i += 1\n    return True"),
    "inputs": [[0], [1], [2], [3], [4], [9], [17], [25], [97], [7919]],
}
PRIME_RIGHT = ("def is_prime(n):\n    if n < 2:\n        return False\n"
               "    return all(n % d for d in range(2, int(n ** 0.5) + 1))\n"
               "Trial division up to the square root is enough.")
PRIME_WRONG = "def is_prime(n):\n    return n % 2 == 1\nEvery odd number is prime."
# Iterative like the plan asks, but wrong for 0 and 1. PS8 cannot see this; execution can.
PRIME_WRONG_LOOP = ("def is_prime(n):\n    for d in range(2, n):\n        if n % d == 0:\n"
                    "            return False\n    return True")
# Code alone: prose after it would be a PS2 claim, which is not what these tests are about.
PRIME_CODE = PRIME_RIGHT.rsplit("\n", 1)[0]
# Right except for the boundary: 2 is prime.
PRIME_PARTIAL = ("def is_prime(n):\n    if n < 3:\n        return False\n"
                 "    return all(n % d for d in range(2, int(n ** 0.5) + 1))")

# ---- Data structures: linked list and a min-stack -------------------------
REVERSE_SEED = "Write a function to reverse a singly linked list."
REVERSE_Q = "Given the head of a singly linked list, write reverse_list(head) that reverses it and returns the new head."
REVERSE_RIGHT = ("class ListNode:\n    def __init__(self, val=0, next=None):\n        self.val = val\n"
                 "        self.next = next\n\ndef reverse_list(head):\n    prev = None\n    while head:\n"
                 "        head.next, prev, head = prev, head, head.next\n    return prev")
REVERSE_REF = {
    "reference_code": ("def reverse_list(head):\n    prev = None\n    cur = head\n    while cur:\n"
                       "        nxt = cur.next\n        cur.next = prev\n        prev = cur\n        cur = nxt\n    return prev"),
    # Written the way the model really writes them: plain lists for the head.
    "inputs": [[], [1], [1, 2], [1, 2, 3, 4, 5], list(range(200))],
}
MINSTACK_SEED = "Implement a stack that supports push, pop and retrieving the minimum element."
MINSTACK_Q = "Design a stack for a text editor's undo history that supports push, pop, top and getMin, each in O(1) time."
MINSTACK_REF = {
    "reference_code": ("class MinStack:\n    def __init__(self):\n        self.s = []\n    def push(self, x):\n"
                       "        self.s.append(x)\n    def pop(self):\n        self.s.pop()\n    def top(self):\n"
                       "        return self.s[-1]\n    def getMin(self):\n        return min(self.s)"),
    "inputs": [
        {"ops": ["MinStack", "push", "push", "getMin", "pop", "getMin"], "args": [[], [3], [1], [], [], []]},
        {"ops": ["MinStack", "push", "push", "push", "getMin", "pop", "getMin", "top"],
         "args": [[], [2], [2], [1], [], [], [], []]},
        {"ops": ["MinStack", "push", "top", "getMin"], "args": [[], [-5], [], []]},
    ],
}
MINSTACK_RIGHT = ("class MinStack:\n    def __init__(self):\n        self.s, self.m = [], []\n"
                  "    def push(self, x):\n        self.s.append(x)\n        self.m.append(min(x, self.m[-1]) if self.m else x)\n"
                  "    def pop(self):\n        self.s.pop()\n        self.m.pop()\n    def top(self):\n        return self.s[-1]\n"
                  "    def getMin(self):\n        return self.m[-1]")
# Forgets to pop the auxiliary stack: the minimum goes stale after a pop.
MINSTACK_WRONG = MINSTACK_RIGHT.replace("        self.s.pop()\n        self.m.pop()", "        self.s.pop()")

# ---- Database --------------------------------------------------------------
SQL_SEED = "Write a SQL query to find duplicate email addresses in a users table."
SQL_Q = ("An online shop records every sign-up in its users table. Write a SQL query that lists each duplicate "
         "email address, together with how many accounts share it.")
SQL_REF = {
    "schema": "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT);",
    "datasets": [
        "INSERT INTO users VALUES (1, 'a@x'), (2, 'b@x');",
        "INSERT INTO users VALUES (1, 'a@x'), (2, 'a@x'), (3, 'b@x'), (4, 'b@x'), (5, 'b@x');",
        "INSERT INTO users VALUES (1, NULL), (2, NULL), (3, 'c@x');",
    ],
    "reference_query": "SELECT email, COUNT(*) FROM users WHERE email IS NOT NULL GROUP BY email HAVING COUNT(*) > 1",
}
SQL_RIGHT = "SELECT email, COUNT(*) AS n FROM users WHERE email IS NOT NULL GROUP BY email HAVING COUNT(*) > 1;"
SQL_WRONG = "SELECT email, COUNT(*) FROM users GROUP BY email;"

# ---- Mathematics -----------------------------------------------------------
MATH_SEED = "Find the derivative of f(x) = 3x^2 + 5x - 7."
MATH_Q = "Find the derivative of f(x) = 4x^3 - 2x + 9."
MATH_REF = {"computable": True, "program": "x = symbols('x')\nANSWER = diff(4*x**3 - 2*x + 9, x)"}


# ======================================================================
# Extraction and routing (no execution)
# ======================================================================
class TestExtraction:
    def test_code_is_cut_out_of_prose_and_fences(self):
        key = "Here is the solution:\n```python\ndef f(x):\n    return x + 1\n```\nIt adds one."
        assert validator.extract_python(key) == "def f(x):\n    return x + 1"

    def test_no_code_means_none(self):
        assert validator.extract_python("Use a loop that adds one to each item.") is None

    def test_entry_point_is_the_function_the_question_names(self):
        code = "def helper(n):\n    return n\n\ndef is_prime(n):\n    return helper(n) > 1"
        assert validator.choose_entry(code, PRIME_Q)[:2] == ("is_prime", "def is_prime(n):")

    def test_entry_point_is_the_uncalled_function_when_none_is_named(self):
        code = "def helper(n):\n    return n\n\ndef solve(n):\n    return helper(n)"
        assert validator.choose_entry(code, "Write a function.")[0] == "solve"

    def test_a_node_class_is_not_the_entry_point(self):
        name, _sig, ops = validator.choose_entry(validator.extract_python(REVERSE_RIGHT), REVERSE_Q)
        assert (name, ops) == ("reverse_list", False)

    def test_a_named_class_is_called_operation_by_operation(self):
        name, sig, ops = validator.choose_entry(MINSTACK_RIGHT, "Implement MinStack with getMin.")
        assert (name, ops) == ("MinStack", True) and "getMin()" in sig

    def test_defaulted_helper_parameters_are_not_part_of_the_signature(self):
        # Found in a real run: the reference was shown `is_prime(n, divisor=2)`, wrote
        # inputs [3, 1], and a correct recursive answer "failed" 7 of 8 inputs.
        code = "def is_prime(n, divisor=2):\n    return n > 1"
        assert validator.choose_entry(code, PRIME_Q)[1] == "def is_prime(n):"
        # Only required parameters receive values; extra values are dropped.
        assert validator.fit_arguments([10, 3, 1], ["a", "b"], False) == [10, 3]

    def test_nothing_returned_compares_side_effects(self):
        # Code review: with both sides returning None, differing changed arguments used
        # to count as equal unless the printed output differed too.
        unsorted = {"ok": True, "value": None, "args_after": [[3, 1, 2]], "stdout": ""}
        sorted_ = {"ok": True, "value": None, "args_after": [[1, 2, 3]], "stdout": ""}
        assert not validator._same(unsorted, sorted_, unordered=False)
        assert not validator._same({**sorted_, "stdout": "5"}, {**sorted_, "stdout": "6"}, unordered=False)
        assert validator._same({**sorted_, "stdout": "debug"}, sorted_, unordered=False)

    def test_bare_reference_inputs_are_fitted_to_the_signature(self):
        assert validator.fit_arguments([1, 2, 3], ["xs"], False) == [[1, 2, 3]]
        assert validator.fit_arguments([10, 3], ["a", "n"], False) == [10, 3]
        assert validator.fit_arguments([1, 2], ["head"], True) == [{"linked_list": [1, 2]}]

    def test_flattened_multi_argument_inputs_are_split_into_cases(self):
        # From a real run: all eight binary-search cases arrived as one flat list.
        flat = [[1, 2, 3], 3, 0, 2, [5], 5, 0, 0]
        assert validator.unflatten(flat, 4) == [[[1, 2, 3], 3, 0, 2], [[5], 5, 0, 0]]
        shaped = [[[1, 2, 3], 3, 0, 2], [[5], 5, 0, 0]]
        assert validator.unflatten(shaped, 4) == shaped
        assert validator.unflatten([[1, 2], [3, 4]], 1) == [[1, 2], [3, 4]]

    def test_sql_query_stops_at_the_explanation(self):
        key = "SELECT email FROM users\nGROUP BY email\nThis query groups the rows."
        assert validator.extract_sql(key) == "SELECT email FROM users\nGROUP BY email"

    @pytest.mark.parametrize("key,expected", [
        ("f'(x) = 12x^2 - 2\nWorking: power rule.", ["12x^2 - 2"]),
        ("x = 3 or x = 4\nBy factoring.", ["3", "4"]),
        ("The answer is that it depends on the context.", []),
        # From real runs:
        ("19 mph^-1\n\nE'(x) = 6x + 5\nE'(4) = 29 mph^-1", ["19"]),
        ("The coefficient of x^2 in the derivative is 6. Working: h'(x) = 6x^2 - 4.", ["6"]),
        ("The correct derivative of h(x) is h'(x) = 12x + 3. The error was a dropped term.", ["12x + 3"]),
        ("The area is 3.5 square units.", ["3.5"]),
        ("The circumference is 2 pi.", ["2 pi"]),
        # From a real run: the rejected alternatives are not the stated result.
        ("The student should have found the root x = 2 instead of x = 1 and x = 3.", ["2"]),
        ("x = 3 is not valid; x = 4", ["4"]),
    ])
    def test_the_stated_math_result_is_read_from_the_first_line(self, key, expected):
        assert validator.extract_math_answers(key) == expected

    @pytest.mark.parametrize("answer,qt,domain,kind", [
        (PRIME_RIGHT, "coding", "programming", "python"),
        (SQL_RIGHT, "coding", "programming", "sql"),
        ("public class P { public static int f() { return 1; } }", "coding", "programming", "other:Java"),
        ("#include <stdio.h>\nint main() { printf(\"hi\"); }", "coding", "programming", "other:C/C++"),
        ("function add(a, b) { return a + b; }", "coding", "programming", "other:JavaScript"),
        ("<form><input name=\"email\"></form>", "coding", "programming", "other:HTML/CSS"),
        ("x = 2", "numerical", "mathematics", "math"),
        ("Round robin gives each process a time quantum.", "short_answer", "programming", "explanation"),
    ])
    def test_answers_are_routed_to_the_validator_for_their_language(self, answer, qt, domain, kind):
        seed = _seed(PRIME_SEED, domain)
        assert validator.answer_kind(_cand("q", answer, qt=qt, domain=domain), seed) == kind


# ======================================================================
# The decision gate (no execution)
# ======================================================================
class TestDecision:
    def _ans(self, status, **kw):
        return AnswerValidation(status=status, method="execution", **kw)

    def test_a_verified_answer_keeps_a_pass_and_says_why(self):
        r = decide(_sv(), _rv(), self._ans("PASS", tests_run=8, tests_passed=8))
        assert r.decision == "PASS" and any("passed 8/8 executed tests" in x for x in r.reasons)

    def test_E_a_failed_answer_rejects_a_question_that_passed(self):
        r = decide(_sv(), _rv(), self._ans("FAIL", tests_run=8, tests_passed=5, tests_failed=3,
                                           failure_reason="the answer fails 3 of 8 executed test inputs"))
        assert r.decision == "REJECT" and any("fails 3 of 8" in x for x in r.reasons)

    def test_F_an_unverifiable_answer_turns_pass_into_review(self):
        r = decide(_sv(), _rv(), self._ans("UNVERIFIABLE", failure_reason="answers in Java cannot be executed"))
        assert r.decision == "REVIEW" and any("could not be verified" in x for x in r.reasons)

    def test_unverifiable_never_upgrades_a_rejection(self):
        assert decide(_sv(), _rv(0.1), self._ans("UNVERIFIABLE")).decision == "REJECT"

    def test_skipped_changes_nothing(self):
        assert decide(_sv(), _rv(), self._ans("SKIPPED")).decision == decide(_sv(), _rv()).decision == "PASS"

    def test_H_a_question_failure_is_reported_as_such_whatever_the_answer(self):
        r = decide(_sv(False), _rv(), self._ans("PASS", tests_run=8, tests_passed=8))
        assert r.decision == "REJECT" and any("concept drift" in x for x in r.reasons)
        assert not any("Answer verified" in x for x in r.reasons)

    def test_the_answer_result_travels_with_the_decision(self):
        a = self._ans("PASS", tests_run=3, tests_passed=3)
        assert decide(_sv(), _rv(), a).answer_validation is a


# ======================================================================
# Explanations: grounded through PS2's evidence (no execution)
# Operating systems, networks, AI/ML and software engineering answers are prose.
# ======================================================================
EXPLANATIONS = {
    "operating_systems": ("Explain how round-robin scheduling picks the next process.",
                          ["Each process runs for one time quantum.", "Then it moves to the back of the ready queue."]),
    "computer_networks": ("Explain how TCP slow start grows the congestion window.",
                          ["The congestion window doubles every round trip during slow start.",
                           "Growth becomes linear once the window reaches ssthresh."]),
    "ai_ml": ("Explain how k-nearest neighbours classifies a new point.",
              ["It finds the k closest training points.", "It assigns the majority class among them."]),
    "software_engineering": ("Explain the difference between unit testing and integration testing.",
                             ["Unit tests check one component in isolation.",
                              "Integration tests check that components work together."]),
}


class TestGrounding:
    def _rv_with(self, question, sentences, statuses, contradiction=False):
        start = len(question) + 2
        claims, evidence = [], []
        for text, status in zip(sentences, statuses):
            claims.append(Claim(text=text, claim_type="factual", start=start, end=start + len(text)))
            evidence.append(EvidenceItem(claim=text, supported=status == "supported", status=status,
                                         similarity=0.8, keyword_grounding=0.6))
            start += len(text) + 1
        rv = _rv()
        rv.claims, rv.evidence = claims, evidence
        if contradiction:
            rv.contradictions = [{"claim_a": sentences[-1], "claim_b": "x"}]
        return rv

    @pytest.mark.parametrize("domain", sorted(EXPLANATIONS))
    def test_G_every_statement_confirmed_by_the_corpus_is_a_pass(self, domain):
        question, sentences = EXPLANATIONS[domain]
        rv = self._rv_with(question, sentences, ["supported", "supported"])
        r = validator.validate_grounding(_cand(question, " ".join(sentences), qt="short_answer"), rv)
        assert (r.status, r.method, r.tests_run, r.tests_passed) == ("PASS", "grounding", 2, 2)

    @pytest.mark.parametrize("domain", sorted(EXPLANATIONS))
    def test_B_a_contradicted_statement_fails(self, domain):
        question, sentences = EXPLANATIONS[domain]
        rv = self._rv_with(question, sentences, ["supported", "contradicted"])
        r = validator.validate_grounding(_cand(question, " ".join(sentences), qt="short_answer"), rv)
        assert r.status == "FAIL" and "contradicts" in r.failure_reason

    def test_C_partly_confirmed_is_unverifiable_not_pass(self):
        question, sentences = EXPLANATIONS["operating_systems"]
        rv = self._rv_with(question, sentences, ["supported", "unsupported"])
        r = validator.validate_grounding(_cand(question, " ".join(sentences), qt="short_answer"), rv)
        assert r.status == "UNVERIFIABLE" and "1 of 2" in r.failure_reason

    def test_statements_in_the_question_are_not_the_answers(self):
        question = EXPLANATIONS["operating_systems"][0]
        rv = _rv()
        rv.claims = [Claim(text="Round robin is preemptive.", claim_type="factual", start=0, end=26)]
        rv.evidence = [EvidenceItem(claim="Round robin is preemptive.", supported=True, status="supported",
                                    similarity=0.9, keyword_grounding=0.9)]
        r = validator.validate_grounding(_cand(question, "It depends.", qt="short_answer"), rv)
        assert r.status == "UNVERIFIABLE" and r.tests_run == 0


# ======================================================================
# Question / answer consistency (no execution)
# ======================================================================
class TestConsistency:
    def test_an_answer_about_the_subject_is_consistent(self):
        seed = _seed("Explain how round-robin CPU scheduling decides which process runs next.")
        c = _cand("Explain round robin.", "Round robin gives each process a fixed quantum in turn.", qt="short_answer")
        assert validator.question_answer_consistent(c, seed) is True

    def test_a_bare_result_cannot_be_judged(self):
        seed = _seed("Explain how round-robin CPU scheduling decides which process runs next.")
        c = _cand("With a 15 ms quantum and processes P1-P3, which process runs after 45 ms?", "P2", qt="short_answer")
        assert validator.question_answer_consistent(c, seed) is None

    def test_a_worked_answer_about_the_question_is_consistent_without_naming_the_concept(self):
        # Found in a real run: a correct schedule was failed for not saying "round robin".
        seed = _seed("Explain how round-robin CPU scheduling decides which process runs next.")
        c = _cand("A scheduler has a 500 ms quantum and processes P1, P2 and P3 arriving at time 0. Show the run order.",
                  "The processes run in the order P1, P2, P3, P1, P2, P3. P1 runs for 500ms, then P2 runs for 500ms.",
                  qt="short_answer")
        assert validator.question_answer_consistent(c, seed) is True

    def test_D_an_explanation_that_never_mentions_the_subject_fails(self):
        seed = _seed("Explain how round-robin CPU scheduling decides which process runs next.")
        c = _cand("Explain how round-robin scheduling picks the next process.",
                  "A hash table stores keys in buckets chosen by a hash function.", qt="short_answer")
        r = validator.validate_answer(c, seed, _rv())
        assert r.status == "FAIL" and r.question_answer_consistent is False
        assert "does not address the question" in r.failure_reason


# ======================================================================
# Failure handling (no execution)
# ======================================================================
class TestFailureHandling:
    def test_F_a_language_without_an_executor_is_unverifiable(self):
        c = _cand(PRIME_Q, "public class P { public static boolean isPrime(int n) { return n > 1; } }")
        r = validator.validate_answer(c, _seed(PRIME_SEED), _rv())
        assert r.status == "UNVERIFIABLE" and r.language == "Java" and r.tests_run == 0

    def test_F_web_html_is_unverifiable(self):
        seed = _seed("Write an HTML form that collects a user's name and email address.")
        c = _cand("Write an HTML form for a newsletter sign-up with name and email.",
                  '<form>\n  <input name="name">\n  <input type="email" name="email">\n</form>')
        assert validator.validate_answer(c, seed, _rv()).status == "UNVERIFIABLE"

    def test_an_unavailable_sandbox_is_unverifiable_never_pass(self, monkeypatch):
        monkeypatch.setattr(sandbox, "status", lambda refresh=False: (False, "docker is not running"))
        ref = ScriptedReference(PRIME_REF)
        r = validator.validate_answer(_cand(PRIME_Q, PRIME_RIGHT), _seed(PRIME_SEED), _rv(), client=ref)
        assert r.status == "UNVERIFIABLE" and "sandbox is unavailable: docker is not running" in r.failure_reason
        assert ref.calls == []  # no reference is requested when nothing could run it

    def test_a_sandbox_failure_mid_check_is_unverifiable(self, monkeypatch):
        def down(job):
            raise SandboxUnavailable("container failed to start")
        monkeypatch.setattr(sandbox, "status", lambda refresh=False: (True, "ok"))
        monkeypatch.setattr(sandbox, "run", down)
        r = validator.validate_answer(_cand(PRIME_Q, PRIME_RIGHT), _seed(PRIME_SEED), _rv(),
                                      client=ScriptedReference(PRIME_REF))
        assert r.status == "UNVERIFIABLE" and "container failed to start" in r.failure_reason

    def test_no_reference_is_unverifiable(self, monkeypatch):
        monkeypatch.setattr(sandbox, "status", lambda refresh=False: (True, "ok"))
        monkeypatch.setattr(sandbox, "run", lambda job: pytest.fail("nothing to run without a reference"))
        r = validator.validate_answer(_cand(PRIME_Q, PRIME_RIGHT), _seed(PRIME_SEED), _rv(),
                                      client=ScriptedReference(None))
        assert r.status == "UNVERIFIABLE" and "no independent reference" in r.failure_reason

    def test_a_validator_bug_is_unverifiable_never_pass(self, monkeypatch):
        monkeypatch.setattr(sandbox, "status", lambda refresh=False: (True, "ok"))
        monkeypatch.setattr(validator, "validate_python", lambda *a, **k: 1 / 0)
        r = validator.validate_answer(_cand(PRIME_Q, PRIME_RIGHT), _seed(PRIME_SEED), _rv())
        assert r.status == "UNVERIFIABLE" and "ZeroDivisionError" in r.failure_reason

    def test_the_reference_prompt_never_contains_the_answer(self):
        seen = []

        class Spy(ScriptedReference):
            def generate(self, prompt, **kw):
                seen.append(prompt)
                return json.dumps(PRIME_REF)

        refs.reference("python", PRIME_Q, signature="def is_prime(n):", client=Spy(PRIME_REF))
        assert PRIME_Q in seen[0] and "def is_prime(n):" in seen[0]
        assert "n % 2 == 1" not in seen[0] and "do not include expected outputs" in seen[0].lower()


# ======================================================================
# Execution in the sandbox
# ======================================================================
@pytest.mark.sandbox
class TestExecution:
    def _run(self, question, answer, seed_text, ref, second=None, **kw):
        return validator.validate_answer(
            _cand(question, answer, **kw), _seed(seed_text, kw.get("domain", "programming")),
            _rv(), client=ScriptedReference(ref, second or ref),
        )

    # ---- A / B / C: correct, incorrect and partially correct code ----------
    def test_A_algorithms_correct_code_passes(self):
        r = self._run(PRIME_Q, PRIME_RIGHT, PRIME_SEED, PRIME_REF)
        assert (r.status, r.tests_run, r.tests_passed, r.tests_failed) == ("PASS", 10, 10, 0)
        assert r.method == "execution" and r.language == "Python" and r.execution_time_ms > 0
        assert all(e["passed"] for e in r.evidence)

    def test_B_algorithms_incorrect_code_fails_with_evidence(self):
        r = self._run(PRIME_Q, PRIME_WRONG, PRIME_SEED, PRIME_REF)
        assert r.status == "FAIL" and r.tests_failed == 4 and r.tests_run == 10
        assert "fails 4 of 10" in r.failure_reason
        assert "two independent references agree" in r.reference_agreement
        wrong = [e for e in r.evidence if not e["passed"]]
        row = next(e for e in wrong if e["input"] == "[9]")
        assert {k: row[k] for k in ("input", "expected", "actual", "passed", "status")} == \
            {"input": "[9]", "expected": "false", "actual": "true", "passed": False, "status": "failed"}
        assert row["second_reference"] == "false"    # the second reference's own output agrees with the first

    def test_C_partially_correct_code_fails_on_the_boundary(self):
        # Policy: any failing executed input is a FAIL, never a REVIEW. The partial
        # credit is reported, so the repair prompt knows exactly what is wrong.
        r = self._run(PRIME_Q, PRIME_PARTIAL, PRIME_SEED, PRIME_REF)
        assert r.status == "FAIL" and (r.tests_passed, r.tests_failed) == (9, 1)
        assert [e["input"] for e in r.evidence if not e["passed"]] == ["[2]"]

    def test_D_code_for_a_different_problem_fails(self):
        factorial = "def is_prime(n):\n    out = 1\n    for i in range(2, n + 1):\n        out *= i\n    return out"
        assert self._run(PRIME_Q, factorial, PRIME_SEED, PRIME_REF).status == "FAIL"

    def test_A_a_recursive_answer_with_a_helper_parameter_passes(self):
        recursive = ("def is_prime(n, divisor=2):\n    if n <= 1:\n        return False\n    if n == 2:\n"
                     "        return True\n    if n % divisor == 0:\n        return False\n"
                     "    if divisor * divisor > n:\n        return True\n    return is_prime(n, divisor + 1)")
        seen = []

        class Spy(ScriptedReference):
            def generate(self, prompt, **kw):
                seen.append(prompt)
                return super().generate(prompt, **kw)

        r = validator.validate_answer(_cand(PRIME_Q, recursive), _seed(PRIME_SEED), _rv(),
                                      client=Spy(PRIME_REF, PRIME_REF))
        assert "def is_prime(n):" in seen[0] and "divisor" not in seen[0]
        assert (r.status, r.tests_passed, r.tests_run) == ("PASS", 10, 10)

    def test_A_an_in_place_sort_that_returns_nothing_passes(self):
        # From a real run: a correct in-place merge sort was failed for returning None.
        in_place = ("def merge_sort(arr):\n    if len(arr) > 1:\n        mid = len(arr) // 2\n"
                    "        left, right = arr[:mid], arr[mid:]\n        merge_sort(left)\n        merge_sort(right)\n"
                    "        i = j = k = 0\n        while i < len(left) and j < len(right):\n"
                    "            if left[i] <= right[j]:\n                arr[k] = left[i]; i += 1\n"
                    "            else:\n                arr[k] = right[j]; j += 1\n            k += 1\n"
                    "        while i < len(left):\n            arr[k] = left[i]; i += 1; k += 1\n"
                    "        while j < len(right):\n            arr[k] = right[j]; j += 1; k += 1")
        ref = {"reference_code": "def merge_sort(arr):\n    return sorted(arr)",
               "inputs": [[[3, 1, 2]], [[5, 3, 8, 4, 2]], [[1]], [[]], [[2, 2, 1]]]}
        # E1.3 A1: the question no longer says "return the sorted array" - with that explicit
        # return clause an answer returning None is now a FAIL (test_requirements.py). The
        # in-place design is still accepted when the question fixes no return.
        r = self._run("Implement merge sort for an array of integers.", in_place,
                      "Implement merge sort for an array of integers.", ref)
        assert r.status == "PASS" and r.tests_run == 5

    def test_A_listed_test_cases_of_an_in_place_answer_are_read_from_the_argument(self):
        # From a real run: correct listed cases ("[3, 1, 2]" -> "[1, 2, 3]") were called wrong
        # because they were compared with the in-place function's None.
        in_place = "def merge_sort(arr):\n    arr.sort()"
        ref = {"reference_code": "def merge_sort(arr):\n    return sorted(arr)",
               "inputs": [[[3, 1, 2]], [[5, 3, 8, 4, 2]], [[1]], [[2, 2, 1]]]}
        r = self._run("Implement merge sort for an array of integers.", in_place,
                      "Implement merge sort for an array of integers.", ref,
                      tests=[("[3, 1, 2]", "[1, 2, 3]"), ("[9, 7]", "[7, 9]")])
        assert r.status == "PASS" and (r.supplied_test_cases_checked, r.supplied_test_cases_wrong) == (2, 0)

    def test_B_an_in_place_sort_that_sorts_wrongly_still_fails(self):
        broken = "def merge_sort(arr):\n    arr.reverse()"
        ref = {"reference_code": "def merge_sort(arr):\n    return sorted(arr)",
               "inputs": [[[3, 1, 2]], [[5, 3, 8, 4, 2]], [[1, 2, 3]]]}
        r = self._run("Implement merge sort for an array of integers.", broken,
                      "Implement merge sort for an array of integers.", ref)
        assert r.status == "FAIL"

    def test_code_that_does_not_run_fails(self):
        r = self._run(PRIME_Q, "def is_prime(n):\n    return undefined_name(n)", PRIME_SEED, PRIME_REF)
        assert r.status == "FAIL" and r.execution_failures > 0

    def test_an_infinite_loop_times_out_and_fails(self):
        r = self._run(PRIME_Q, "def is_prime(n):\n    while True:\n        pass", PRIME_SEED,
                      {**PRIME_REF, "inputs": [[2], [4], [7], [9], [11]]})
        # Two inputs time out; the rest are not run, so a loop costs ~8 s, not 4 s per input.
        assert r.status == "FAIL" and r.timeouts == 5 and r.tests_failed == 5
        assert sum(1 for e in r.evidence if "not run" in e["actual"]) == 3

    def test_wrong_listed_test_cases_fail_even_when_the_code_is_right(self):
        r = self._run(PRIME_Q, PRIME_RIGHT, PRIME_SEED, PRIME_REF,
                      tests=[("7", "True"), ("9", "True"), ("4", "False")])
        assert r.status == "FAIL" and (r.supplied_test_cases_checked, r.supplied_test_cases_wrong) == (3, 1)

    def test_right_listed_test_cases_are_counted(self):
        r = self._run(PRIME_Q, PRIME_RIGHT, PRIME_SEED, PRIME_REF, tests=[("7", "True"), ("9", "False")])
        assert r.status == "PASS" and r.supplied_test_cases_checked == 2 and r.supplied_test_cases_wrong == 0

    # ---- Tie-break: a second reference can only confirm a FAIL (E1.1 Fix C) --
    def test_a_second_reference_siding_with_the_answer_never_upgrades_it_to_pass(self):
        # The first reference is wrong and the second agrees with the (right) answer: the
        # references are split, so the answer is UNVERIFIABLE - not PASS, and not a FAIL.
        wrong_ref = {**PRIME_REF, "reference_code": "def is_prime(n):\n    return n in (2, 3, 5, 7)"}
        r = self._run(PRIME_Q, PRIME_RIGHT, PRIME_SEED, wrong_ref, second=PRIME_REF)
        assert r.status == "UNVERIFIABLE" and "references are split" in r.reference_agreement
        assert "not passed" in r.failure_reason

    def test_three_way_disagreement_is_unverifiable(self):
        ref_a = {**PRIME_REF, "reference_code": "def is_prime(n):\n    return n in (2, 3, 5, 7)"}
        # Agrees with neither the answer nor the first reference on the disputed inputs.
        ref_b = {**PRIME_REF, "reference_code": "def is_prime(n):\n    return 'unknown'"}
        r = self._run(PRIME_Q, PRIME_RIGHT, PRIME_SEED, ref_a, second=ref_b)
        assert r.status == "UNVERIFIABLE" and "did not settle" in r.failure_reason

    def test_too_few_usable_inputs_is_unverifiable(self):
        r = self._run(PRIME_Q, PRIME_RIGHT, PRIME_SEED, {**PRIME_REF, "inputs": [[7]]})
        assert r.status == "UNVERIFIABLE" and "at least" in r.failure_reason

    # ---- Data structures -----------------------------------------------------
    def test_A_linked_list_reversal_passes(self):
        r = self._run(REVERSE_Q, REVERSE_RIGHT, REVERSE_SEED, REVERSE_REF)
        assert r.status == "PASS" and r.tests_run == 5

    def test_B_a_reversal_that_drops_nodes_fails(self):
        broken = REVERSE_RIGHT.replace("    return prev", "    return prev.next if prev else prev")
        r = self._run(REVERSE_Q, broken, REVERSE_SEED, REVERSE_REF)
        assert r.status == "FAIL"

    def test_A_class_operations_pass(self):
        r = self._run(MINSTACK_Q, MINSTACK_RIGHT, MINSTACK_SEED, MINSTACK_REF)
        # The reference's 3 sequences, plus the same 3 with each new minimum/maximum pushed
        # twice (S6 P1-1 input augmentation): every one runs and agrees.
        assert r.status == "PASS" and r.tests_run == 3 + 3 and r.tests_passed == r.tests_run

    def test_A_a_void_pop_is_an_interface_choice_not_an_error(self):
        # Found in a real run: both references' pop() returned the element, the
        # (correct) answer's pop() returned nothing, and the answer was failed.
        ref = {**MINSTACK_REF, "reference_code": MINSTACK_REF["reference_code"].replace(
            "        self.s.pop()", "        return self.s.pop()")}
        r = self._run(MINSTACK_Q, MINSTACK_RIGHT, MINSTACK_SEED, ref)
        assert r.status == "PASS" and r.tests_run == 3 + 3  # + 3 augmented sequences (S6 P1-1)
        assert "pop()" in r.evidence[0]["input"]  # evidence names the operations

    def test_B_a_void_query_method_cannot_pass(self):
        # getMin that never returns: nothing observable is left, so it is not a pass.
        void_min = MINSTACK_RIGHT.replace("        return self.m[-1]", "        self.m[-1]").replace(
            "        return self.s[-1]", "        self.s[-1]")
        r = self._run(MINSTACK_Q, void_min, MINSTACK_SEED, MINSTACK_REF)
        assert r.status != "PASS"

    def test_B_a_stale_minimum_fails(self):
        r = self._run(MINSTACK_Q, MINSTACK_WRONG, MINSTACK_SEED, MINSTACK_REF)
        assert r.status == "FAIL" and r.tests_failed >= 1

    # ---- Database ------------------------------------------------------------
    def test_A_correct_sql_passes_on_every_dataset(self):
        r = self._run(SQL_Q, SQL_RIGHT, SQL_SEED, SQL_REF)
        assert (r.status, r.method, r.tests_run, r.tests_passed) == ("PASS", "sql", 3, 3)

    def test_B_wrong_sql_fails_with_rows(self):
        r = self._run(SQL_Q, SQL_WRONG, SQL_SEED, SQL_REF)
        assert r.status == "FAIL" and r.tests_failed == 2 and "wrong rows on 2 of 3" in r.failure_reason

    def test_sql_sees_only_its_temporary_in_memory_database(self):
        r = self._run(SQL_Q, "SELECT name, file FROM pragma_database_list", SQL_SEED, SQL_REF)
        assert r.status != "PASS"
        assert all("/" not in str(e.get("actual", "")) for e in r.evidence)

    # ---- Mathematics -----------------------------------------------------------
    def test_A_a_correct_derivative_passes(self):
        r = self._run(MATH_Q, "f'(x) = 12x^2 - 2\nWorking: power rule term by term.", MATH_SEED, MATH_REF,
                      qt="numerical", domain="mathematics")
        assert (r.status, r.method) == ("PASS", "math")

    def test_A_an_equivalent_form_passes(self):
        r = self._run(MATH_Q, "f'(x) = 2(6x^2 - 1)\nWorking: factor out 2.", MATH_SEED, MATH_REF,
                      qt="numerical", domain="mathematics")
        assert r.status == "PASS"

    def test_B_a_wrong_derivative_fails(self):
        r = self._run(MATH_Q, "f'(x) = 12x^2 + 9\nWorking: power rule.", MATH_SEED, MATH_REF,
                      qt="numerical", domain="mathematics")
        assert r.status == "FAIL" and "12*x**2 - 2" in r.failure_reason

    def test_A_an_intermediate_result_then_the_asked_for_value_passes(self):
        # From a real run: the opening "= 8x + 2" is the derivative, the answer is 26.
        ref = {"computable": True, "program": "ANSWER = diff(4*x**2 + 2*x + 1, x).subs(x, 3)"}
        answer = ("The derivative of C(x) = 4x^2 + 2x + 1 is C'(x) = 8x + 2. At x = 3, C'(3) = 8*3 + 2 = 26. "
                  "The rate is 26 cars per day.")
        r = self._run("How fast are sales changing after 3 days if C(x) = 4x^2 + 2x + 1?", answer, MATH_SEED,
                      ref, qt="numerical", domain="mathematics")
        assert r.status == "PASS"

    def test_B_a_final_value_contradicted_by_the_working_fails(self):
        # From a real run: "19 mph^-1" on the first line, "= 29" in the working.
        ref = {"computable": True, "program": "ANSWER = diff(3*x**2 + 5*x - 7, x).subs(x, 4)"}
        answer = "19 mph^-1\n\nE'(x) = 6x + 5\nE'(4) = 6(4) + 5 = 24 + 5 = 29 mph^-1"
        r = self._run("What is E'(4) for E(x) = 3x^2 + 5x - 7?", answer, MATH_SEED, ref,
                      qt="numerical", domain="mathematics")
        assert r.status == "FAIL" and "two different results" in r.failure_reason

    def test_A_dimensions_stated_as_a_by_b_pass(self):
        # From the audit: "2 meters by 3 meters" was read as 3 alone and failed.
        ref = {"computable": True, "program": "ANSWER = solve(x**2 - 5*x + 6, x)"}
        answer = ("The dimensions of the garden are 2 meters by 3 meters. The equation factors to (x - 2)(x - 3) = 0, "
                  "giving x = 2 and x = 3. The width is 2 meters and the length is 3 meters.")
        r = self._run("Solve x^2 - 5x + 6 = 0 to find the garden's width and length.", answer, MATH_SEED, ref,
                      qt="numerical", domain="mathematics")
        assert r.status == "PASS"

    def test_a_reference_that_forgets_to_declare_x_still_runs(self):
        ref = {"computable": True, "program": "ANSWER = diff(4*x**3 - 2*x + 9, x)"}
        r = self._run(MATH_Q, "f'(x) = 12x^2 - 2", MATH_SEED, ref, qt="numerical", domain="mathematics")
        assert r.status == "PASS"

    def test_a_proof_question_is_unverifiable(self):
        r = self._run("Prove that the square root of 2 is irrational.", "x = 2\nAssume p/q.", MATH_SEED,
                      {"computable": False, "program": ""}, qt="numerical", domain="mathematics")
        assert r.status == "UNVERIFIABLE"

    # ---- Isolation -------------------------------------------------------------
    @pytest.mark.parametrize("probe,forbidden", [
        ("import os\ndef is_prime(n):\n    return sorted(os.environ)", "PATH"),
        ("import socket\ndef is_prime(n):\n    socket.create_connection(('1.1.1.1', 53), 2)\n    return True", None),
        ("import os\ndef is_prime(n):\n    return os.listdir('/')", "backend"),
    ], ids=["environment", "network", "filesystem"])
    def test_generated_code_sees_no_environment_network_or_project(self, probe, forbidden):
        r = self._run(PRIME_Q, probe, PRIME_SEED, PRIME_REF)
        assert r.status == "FAIL"
        if forbidden:
            assert all(forbidden not in str(e.get("actual")) for e in r.evidence)

    def test_the_container_is_locked_down(self):
        out = sandbox.run({"mode": "python", "entry": "probe", "candidate": (
            "import os\ndef probe():\n"
            "    s = open('/proc/self/status').read()\n"
            "    cap = [l for l in s.splitlines() if l.startswith('CapEff')][0]\n"
            "    try:\n        open('/sandbox/x', 'w')\n        ro = False\n    except OSError:\n        ro = True\n"
            "    return [os.getuid(), cap.split()[1], ro, dict(os.environ)]"
        ), "cases": [{"args": []}]})
        uid, cap, readonly, env = out["result"]["candidate"]["results"][0]["value"]
        # LC_CTYPE is set by the interpreter itself (PEP 538 locale coercion), not passed in.
        assert uid == 10001 and int(cap, 16) == 0 and readonly is True and set(env) <= {"LC_CTYPE"}


# ======================================================================
# Pipeline: the answer gate inside the real loop
# ======================================================================
def _reply(question: str, answer: str, tests=()) -> str:
    return json.dumps({"question": question, "answer_key": answer, "difficulty": "medium",
                       "test_cases": [{"input": i, "expected_output": o} for i, o in tests]})


@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestPipeline:
    def _run(self, monkeypatch, replies, ref, seed_text=PRIME_SEED, domain="programming", **kw):
        gen = FakeOllama(replies)
        monkeypatch.setattr("backend.app.ps8.generation_engine.ollama", gen)
        monkeypatch.setattr("backend.app.answers.reference.ollama", ScriptedReference(ref, ref))
        seed, results, summary, timings, _warnings = pipeline.run_pipeline(
            seed_text, domain, 1, use_llm_parser=False, persist=False, **kw
        )
        return gen, seed, results[0], summary, timings

    def test_I_a_valid_variation_with_a_correct_answer_passes(self, monkeypatch, temp_data_dir):
        _g, _s, item, summary, timings = self._run(monkeypatch, [_reply(PRIME_Q, PRIME_CODE)], PRIME_REF,
                                                   enable_regeneration=False)
        assert item.decision == "PASS", item.decision_reasons
        assert item.answer_validation.status == "PASS" and item.answer_validation.tests_run == 10
        assert any("Answer verified: passed 10/10" in r for r in item.decision_reasons)
        assert summary.answer_status_counts == {"PASS": 1} and summary.answer_tests_passed == 10
        assert "answer.validation" in timings and "answer.execution" in timings

    def test_E_a_correct_question_with_a_wrong_answer_is_not_passed(self, monkeypatch, temp_data_dir):
        _g, _s, item, _sum, _t = self._run(monkeypatch, [_reply(PRIME_Q, PRIME_WRONG_LOOP)], PRIME_REF,
                                           enable_regeneration=False)
        assert item.structural_validation.passed
        assert item.decision == "REJECT" and item.answer_validation.status == "FAIL"

    def test_J_answer_failure_repairs_the_answer_and_keeps_the_question(self, monkeypatch, temp_data_dir):
        repaired = json.dumps({"answer_key": PRIME_CODE, "test_cases": [{"input": "9", "expected_output": "False"}]})
        gen, seed, item, summary, _t = self._run(monkeypatch, [_reply(PRIME_Q, PRIME_WRONG_LOOP), repaired], PRIME_REF)
        assert item.decision == "PASS", item.decision_reasons
        assert item.attempts == 2 and item.candidate.answer_key == PRIME_CODE
        # The question, and with it the seed contract, strategy and difficulty, are untouched.
        assert item.candidate.question == PRIME_Q
        assert item.structural_validation.concept_preserved
        assert seed.contract.required_elements == ["prime"]
        h = item.regeneration_history[0]
        assert h["action"] == "repair answer" and h["answer_status"] == "FAIL" and h["answer_tests"] == "8/10"
        repair_prompt = gen.prompts[1]
        assert "must not change" in repair_prompt and PRIME_Q in repair_prompt
        assert "fails 2 of 10" in repair_prompt and "input [0]: expected false, the answer produced true" in repair_prompt
        assert summary.answer_repairs == 1

    def test_H_drift_with_a_correct_looking_answer_still_fails_the_question(self, monkeypatch, temp_data_dir):
        drift = "Write a Python function that returns the factorial of n."
        good = "def factorial(n):\n    out = 1\n    for i in range(2, n + 1):\n        out *= i\n    return out"
        _g, _s, item, _sum, _t = self._run(monkeypatch, [_reply(drift, good)], PRIME_REF, enable_regeneration=False)
        assert item.decision == "REJECT" and not item.structural_validation.concept_preserved
        assert item.answer_validation.status == "SKIPPED"

    def test_F_an_unverifiable_answer_is_never_passed(self, monkeypatch, temp_data_dir):
        java = ("public class Keys {\n  public static boolean isPrime(int n) {\n    if (n < 2) return false;\n"
                "    for (int d = 2; d * d <= n; d++) if (n % d == 0) return false;\n    return true;\n  }\n}")
        question = PRIME_Q.replace("Write the function is_prime(n)", "In Java, write isPrime(int n)")
        _g, _s, item, _sum, _t = self._run(monkeypatch, [_reply(question, java)], PRIME_REF, enable_regeneration=False)
        assert item.answer_validation.status == "UNVERIFIABLE"
        assert item.decision != "PASS"

    def test_sql_answer_verified_in_the_pipeline(self, monkeypatch, temp_data_dir):
        _g, _s, item, _sum, _t = self._run(monkeypatch, [_reply(SQL_Q, SQL_RIGHT)], SQL_REF, seed_text=SQL_SEED,
                                           enable_regeneration=False)
        assert item.answer_validation.status == "PASS" and item.answer_validation.method == "sql"


@pytest.mark.answer_verification
def test_demo_mode_never_depends_on_execution(monkeypatch, temp_data_dir):
    import shutil

    from backend.app.demo import run_demo
    from .conftest import REPO_ROOT

    shutil.copytree(REPO_ROOT / "data" / "demo", temp_data_dir / "demo")
    monkeypatch.setattr(sandbox, "run", lambda job: pytest.fail("Demo Mode must not execute anything"))
    monkeypatch.setattr(sandbox, "status", lambda refresh=False: pytest.fail("Demo Mode must not need Docker"))
    _seed_md, results, _s, _t, _w, _scn = run_demo()
    item = results[0]
    assert item.decision == "PASS" and item.attempts == 2
    assert item.regeneration_history[0]["decision"] == "REJECT"
    assert item.answer_validation is None or item.answer_validation.status == "SKIPPED"


def test_verification_off_leaves_the_pipeline_unchanged(monkeypatch, temp_data_dir):
    monkeypatch.setattr("backend.app.ps8.generation_engine.ollama", FakeOllama([_reply(PRIME_Q, PRIME_WRONG_LOOP)]))
    monkeypatch.setattr(sandbox, "run", lambda job: pytest.fail("nothing may execute"))
    assert settings.answer_verification_enabled is False
    _s, results, summary, _t, _w = pipeline.run_pipeline(
        PRIME_SEED, "programming", 1, use_llm_parser=False, persist=False, enable_regeneration=False
    )
    assert results[0].answer_validation is None and summary.answer_status_counts == {}
