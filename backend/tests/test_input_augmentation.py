"""E1.3 S6 P1-1: input coverage - deterministic, answer-blind input augmentation.

A model-written reference chooses few, non-adversarial inputs. In E7a three wrong answers
PASSed because no reference input reached their defect: two prime tests (the question fixes
the domain at 2-100; no prime square among the reference's inputs) and a min-stack (no
sequence pushes the current minimum twice). The checker now adds a few inputs derived
from the question and the reference's OWN inputs - never from the answer - and qualifies
them by the reference's own run. A disagreement on them is settled by the usual
tie-break: a FAIL still needs two references that agree with each other and not with the
answer, and nothing here can make a PASS.

The question texts, answers and first references below are the E7a records
(`docs/e13_eval/runs/E7a/mutants_*`); second references are stubs (no model call).
"""

from __future__ import annotations

import json

import pytest

from backend.app.answers import input_format
from backend.app.answers import validator
from backend.app.schemas import Candidate

# ----------------------------------------------------------------------
# E7a records
# ----------------------------------------------------------------------
AGE_Q = (
    "Given an integer `n` representing a student's age, you are tasked with writing a function `is_eligible(n)` "
    "that checks if the student is eligible to participate in a coding competition. A student is eligible if their "
    "age is a prime number. The function should return `True` if the age is prime, and `False` otherwise. The "
    "function should handle ages between 2 and 100, inclusive. For example, `is_eligible(29)` should return `True` "
    "and `is_eligible(30)` should return `False`. Write the function and test it with two examples."
)
AGE_PARENT = (
    "def is_eligible(n):\n    if n <= 1:\n        return False\n    for i in range(2, int(n**0.5) + 1):\n"
    "        if n % i == 0:\n            return False\n    return True\n"
)
AGE_MUTANT = AGE_PARENT.replace("int(n**0.5) + 1", "int(n**0.5)")  # 4, 9, 25, 49 count as prime
AGE_REF = {
    "reference_code": "def is_eligible(n):\n    if n < 2:\n        return False\n    for i in range(2, int(n**0.5) + 1):\n"
                      "        if n % i == 0:\n            return False\n    return True\n",
    "inputs": [[29], [30], [2], [1], [97], [100], [23], [24]],
}
AGE_REF_2 = {  # an independent correct second reference (stub)
    "reference_code": "def is_eligible(n):\n    return n > 1 and all(n % d for d in range(2, n))\n",
    "inputs": [[2], [3], [4]],
}

PRIME_Q = (
    "You are tasked with writing a recursive function `is_prime(n)` that checks if a given number `n` is prime. A "
    "prime number is a natural number greater than 1 that has no positive divisors other than 1 and itself. The "
    "function should return `True` if `n` is prime, and `False` otherwise. The function should handle numbers "
    "between 2 and 100, inclusive. For example, `is_prime(7)` should return `True` and `is_prime(10)` should return "
    "`False`. Write the function and test it with two examples."
)
PRIME_PARENT = (
    "def is_prime(n):\n    if n <= 1:\n        return False\n    if n == 2:\n        return True\n"
    "    if n % 2 == 0:\n        return False\n    def check_divisors(k):\n        if k * k > n:\n"
    "            return True\n        if n % k == 0:\n            return False\n        return check_divisors(k + 2)\n"
    "    return check_divisors(3)\n"
)
PRIME_MUTANT = PRIME_PARENT.replace("k * k > n", "k * k >= n")  # 9, 25, 49 count as prime
PRIME_REF = {
    "reference_code": "def is_prime(n):\n    if n <= 1:\n        return False\n    if n <= 3:\n        return True\n"
                      "    if n % 2 == 0 or n % 3 == 0:\n        return False\n    i = 5\n    while i * i <= n:\n"
                      "        if n % i == 0 or n % (i + 2) == 0:\n            return False\n        i += 6\n"
                      "    return True\n",
    "inputs": [[7], [10], [2], [1], [97], [100], [29], [4]],
}
PRIME_REF_2 = {"reference_code": "def is_prime(n):\n    return n > 1 and all(n % d for d in range(2, n))\n",
               "inputs": [[2]]}

STACK_Q = (
    "You have been given a stack implementation that correctly supports push and pop operations. However, it does "
    "not support retrieving the minimum element efficiently. Modify the provided stack implementation to include a "
    "method that retrieves the minimum element in constant time. The original stack implementation is as follows:"
    "\n\n```python\nclass Stack:\n    def __init__(self):\n        self.stack = []\n\n    def push(self, value):\n"
    "        self.stack.append(value)\n\n    def pop(self):\n        if not self.stack:\n"
    "            raise IndexError('pop from empty stack')\n        return self.stack.pop()\n```\n\n"
    "Modify the class to include a method `get_min` that returns the minimum element in the stack without removing it."
)
STACK_PARENT = (
    "class MinStack:\n    def __init__(self):\n        self.stack = []\n        self.min_stack = []\n\n"
    "    def push(self, value):\n        self.stack.append(value)\n"
    "        if not self.min_stack or value <= self.min_stack[-1]:\n            self.min_stack.append(value)\n\n"
    "    def pop(self):\n        if not self.stack:\n            raise IndexError('pop from empty stack')\n"
    "        value = self.stack.pop()\n        if value == self.min_stack[-1]:\n            self.min_stack.pop()\n"
    "        return value\n\n    def get_min(self):\n        if not self.min_stack:\n"
    "            raise IndexError('get_min from empty stack')\n        return self.min_stack[-1]\n"
)
STACK_MUTANT = STACK_PARENT.replace("value <= self.min_stack[-1]", "value < self.min_stack[-1]")
_SEQS = [
    (["push", "push", "push", "get_min", "pop", "get_min"], [[3], [5], [2], [], [], []]),
    (["push", "push", "push", "push", "pop", "pop", "get_min"], [[1], [2], [3], [4], [], [], []]),
    (["push", "push", "push", "push", "pop", "pop", "pop", "get_min"], [[5], [3], [2], [1], [], [], [], []]),
    (["push", "push", "push", "push", "push", "pop", "pop", "pop", "pop", "get_min"],
     [[1], [2], [3], [4], [5], [], [], [], [], []]),
    (["push", "push", "push", "push", "push", "pop", "pop", "pop", "pop", "pop", "get_min"],
     [[5], [4], [3], [2], [1], [], [], [], [], [], []]),
]
STACK_REF = {"reference_code": STACK_PARENT,
             "inputs": [{"ops": ["MinStack", *ops], "args": [[], *args]} for ops, args in _SEQS]}
STACK_REF_2 = {  # independent: the minimum recomputed on demand
    "reference_code": "class MinStack:\n    def __init__(self):\n        self.items = []\n"
                      "    def push(self, value):\n        self.items.append(value)\n"
                      "    def pop(self):\n        return self.items.pop()\n"
                      "    def get_min(self):\n        return min(self.items)\n",
    "inputs": [],
}


def _candidate(question: str, answer: str) -> Candidate:
    return Candidate(id="q_aug", question=question, answer_key=answer, domain="programming", topic="algorithms",
                     difficulty="medium", question_type="coding", learning_objective="check",
                     variation_strategy="scenario")


class References:
    """First / second / third references replayed (no model call); records every call."""

    def __init__(self, monkeypatch, first, second=None, third=None):
        self.by_opinion, self.calls = [first, second, third], []
        monkeypatch.setattr(validator.refs, "reference", self)

    def __call__(self, kind, question, *, signature="", ops=False, second_opinion=False, third_opinion=False,
                 attempt=0, input_rules=None, client=None):
        opinion = 2 if third_opinion else 1 if second_opinion else 0
        self.calls.append(opinion)
        return self.by_opinion[opinion]


# ----------------------------------------------------------------------
# What is added (pure functions, no sandbox)
# ----------------------------------------------------------------------
class TestStatedRange:
    @pytest.mark.parametrize("text, expected", [
        ("should handle ages between 2 and 100, inclusive.", (2, 100, True)),
        ("handle numbers between 2 and 100 (inclusive)", (2, 100, True)),
        ("a number between 2 and 100.", (2, 100, False)),
        ("where 1 <= n <= 50.", (1, 50, True)),
        ("where 1 ≤ n ≤ 50.", (1, 50, True)),
        ("n is in the range [0, 20].", (0, 20, True)),
        ("from 1 to 30 inclusive", (1, 30, True)),
    ])
    def test_one_stated_range_is_read(self, text, expected):
        assert validator.stated_int_range(text) == expected

    @pytest.mark.parametrize("text", [
        "No range at all.",
        "n between 1 and 10, and k between 0 and 5.",          # two different ranges: which one?
        "n between 1 and 1000000.",                            # not a small domain
        "between 10 and 2",                                    # empty
    ])
    def test_no_range_several_or_too_wide_reads_nothing(self, text):
        assert validator.stated_int_range(text) is None

    def test_the_same_range_stated_twice_is_one_range(self):
        assert validator.stated_int_range("between 2 and 100. Again: between 2 and 100, inclusive") == (2, 100, True)


def _own(values):
    return [{"args": [v]} for v in values]


class TestRangeValues:
    def test_boundaries_and_perfect_squares_not_already_used(self):
        values, why = validator._range_values(AGE_Q, ["n"], _own([29, 30, 2, 1, 97, 100, 23, 24]))
        assert {4, 9, 25, 49} <= set(values)                     # the mutants' defects
        assert not {29, 30, 2, 1, 97, 100, 23, 24} & set(values)  # nothing the reference already chose
        assert all(2 <= v <= 100 for v in values)                # only what the question allows
        assert len(values) <= validator._MAX_AUGMENTED_VALUES
        assert "2..100 inclusive" in why

    def test_bounds_are_left_out_unless_the_question_includes_them(self):
        values, _ = validator._range_values("n between 2 and 100.", ["n"], _own([29]))
        assert values and min(values) >= 3 and max(values) <= 99

    @pytest.mark.parametrize("params, own", [
        (["a", "b"], [{"args": [3, 4]}]),            # not one parameter
        (["n"], [{"args": [[1, 2]]}]),                # the reference's inputs are not integers
        (["n"], [{"args": [True]}]),                  # a bool is not an integer input
        (["n"], _own([500, 600])),                    # no reference input inside the range: another quantity
        (["n"], []),
    ])
    def test_nothing_is_added_outside_the_narrow_case(self, params, own):
        assert validator._range_values(AGE_Q, params, own) == ([], "")

    def test_no_range_in_the_question_adds_nothing(self):
        assert validator._range_values("Write is_prime(n).", ["n"], _own([2, 3])) == ([], "")


class TestDuplicateExtremes:
    def test_each_new_minimum_or_maximum_is_pushed_twice(self):
        item = {"ops": ["MinStack", "push", "push", "push", "get_min", "pop", "get_min"],
                "args": [[], [3], [5], [2], [], [], []]}
        out = validator._duplicate_extremes(item)
        assert out["ops"] == ["MinStack", "push", "push", "push", "push", "push", "push", "get_min", "pop", "get_min"]
        assert out["args"] == [[], [3], [3], [5], [5], [2], [2], [], [], []]

    def test_a_sequence_without_insertions_is_left_alone(self):
        assert validator._duplicate_extremes({"ops": ["S", "size"], "args": [[], []]}) is None

    def test_only_stack_and_queue_insertions_with_one_number(self):
        item = {"ops": ["T", "insert", "add", "push"], "args": [[], [1], [2], ["x"]]}
        assert validator._duplicate_extremes(item) is None    # insert/add (sets, trees) and non-numbers: never

    @pytest.mark.parametrize("question", [
        "Implement a stack of unique integers with get_min.",
        "Implement a queue; it never contains duplicates.",
        "Implement a LRU cache.",                              # not a stack or a queue
    ])
    def test_no_sequences_where_duplicates_may_be_invalid_or_meaningless(self, question):
        extra, why = validator.augmented_cases(STACK_REF, question, [], True, ["get_min"], None, [])
        assert extra == [] and why == ""

    def test_sequences_come_from_the_reference_and_question_only(self):
        a = validator.augmented_cases(STACK_REF, STACK_Q, [], True, ["get_min"], None, [])
        b = validator.augmented_cases(STACK_REF, STACK_Q, [], True, ["get_min"], None, [])
        assert a == b and a[0] and len(a[0]) <= validator._MAX_AUGMENTED_SEQUENCES

    def test_linked_list_questions_get_no_range_values(self):
        fmt = input_format.InputFormat("nodes")
        assert validator.augmented_cases(AGE_REF, AGE_Q, ["head"], False, [], fmt, _own([2]))[0] == []


# ----------------------------------------------------------------------
# End to end (real sandbox)
# ----------------------------------------------------------------------
@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestCoverageMutants:
    @pytest.mark.parametrize("question, mutant, first, second", [
        (AGE_Q, AGE_MUTANT, AGE_REF, AGE_REF_2),
        (PRIME_Q, PRIME_MUTANT, PRIME_REF, PRIME_REF_2),
        (STACK_Q, STACK_MUTANT, STACK_REF, STACK_REF_2),
    ], ids=["programming-2", "programming-3", "data_structures-3"])
    def test_the_e7a_false_pass_now_fails_with_two_agreeing_references(self, question, mutant, first, second,
                                                                      monkeypatch):
        References(monkeypatch, first, second)
        result = validator.validate_python(_candidate(question, mutant))
        assert result.status == "FAIL"
        assert "two independent references agree" in result.reference_agreement
        assert "input(s) added" in result.reference_agreement

    @pytest.mark.parametrize("question, parent, first, second", [
        (AGE_Q, AGE_PARENT, AGE_REF, AGE_REF_2),
        (PRIME_Q, PRIME_PARENT, PRIME_REF, PRIME_REF_2),
        (STACK_Q, STACK_PARENT, STACK_REF, STACK_REF_2),
    ], ids=["programming-2", "programming-3", "data_structures-3"])
    def test_the_correct_parent_still_passes_without_a_second_reference(self, question, parent, first, second,
                                                                       monkeypatch):
        refs = References(monkeypatch, first, second)
        result = validator.validate_python(_candidate(question, parent))
        assert result.status == "PASS"
        assert refs.calls == [0]                     # no disagreement, so no second reference was asked
        assert result.tests_run > len(first["inputs"])

    @pytest.mark.parametrize("question, mutant, first", [
        (AGE_Q, AGE_MUTANT, AGE_REF), (STACK_Q, STACK_MUTANT, STACK_REF)], ids=["prime", "min-stack"])
    def test_without_a_usable_second_reference_it_is_unverifiable_never_pass(self, question, mutant, first,
                                                                             monkeypatch):
        # What the E7a replay does: the second reference was never recorded (a replay miss).
        References(monkeypatch, first, None)
        result = validator.validate_python(_candidate(question, mutant))
        assert result.status == "UNVERIFIABLE"

    def test_a_second_reference_with_the_answers_bug_never_fails_and_never_passes(self, monkeypatch):
        shared_bug = {"reference_code": AGE_MUTANT, "inputs": [[2]]}
        References(monkeypatch, AGE_REF, shared_bug, shared_bug)
        result = validator.validate_python(_candidate(AGE_Q, AGE_MUTANT))
        assert result.status == "UNVERIFIABLE"

    def test_an_added_input_the_reference_cannot_run_is_excluded_not_held_against_the_answer(self, monkeypatch):
        picky = {**AGE_REF, "reference_code": AGE_REF["reference_code"].replace(
            "    if n < 2:", "    if n in (4, 9, 16, 25, 36, 49, 64, 81):\n        raise ValueError(n)\n    if n < 2:")}
        refs = References(monkeypatch, picky, None)
        result = validator.validate_python(_candidate(AGE_Q, AGE_PARENT))
        assert result.status == "PASS" and refs.calls == [0]
        excluded = [e for e in result.evidence if e["status"] == "excluded"]
        assert excluded and all("the reference could not run" in e["reason"] for e in excluded)

    def test_added_inputs_do_not_decide_whether_the_reference_qualifies(self, monkeypatch):
        # The reference runs its own inputs, raises on every added one: still qualified,
        # the answer is judged on the reference's own inputs only.
        picky = {**AGE_REF, "reference_code": "def is_eligible(n):\n    if n not in (29, 30, 2, 1, 97, 100, 23, 24):\n"
                                              "        raise ValueError(n)\n" + AGE_REF["reference_code"].split(":\n", 1)[1]}
        refs = References(monkeypatch, picky, None)
        result = validator.validate_python(_candidate(AGE_Q, AGE_PARENT))
        assert result.status == "PASS" and result.tests_run == 8 and refs.calls == [0]

    def test_the_answer_never_changes_the_inputs(self, monkeypatch):
        seen = []
        real = validator.sandbox.run

        def spy(job):
            if "reference" in job:
                seen.append(json.dumps(job["cases"], sort_keys=True))
            return real(job)
        monkeypatch.setattr(validator.sandbox, "run", spy)
        for answer in (AGE_PARENT, AGE_MUTANT, "def is_eligible(n):\n    return True\n"):
            References(monkeypatch, AGE_REF, None)
            validator.validate_python(_candidate(AGE_Q, answer))
        assert len(seen) == 3 and seen[0] == seen[1] == seen[2]
