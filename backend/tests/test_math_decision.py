"""Maths result extraction and the opening/concluding decision (E1.3 Stage A3, RC4).

The answer texts are the real E7a answers and mutants (docs/e13_eval r1_exec.json and
mutants.json), copied verbatim. References are stub SymPy programs: no model is called.
"""

from __future__ import annotations

import json

import pytest

from backend.app.answers import reference as refs
from backend.app.answers import validator
from backend.app.answers.sandbox import sandbox
from backend.app.schemas import Candidate


class StubReference:
    model = None

    def __init__(self, first: dict, second: dict | None = None) -> None:
        self.first, self.second = first, second or first
        self.calls = 0

    def generate(self, prompt, *, temperature=None, **_):
        self.calls += 1
        return json.dumps(self.second if temperature == 0.6 else self.first)


@pytest.fixture(autouse=True)
def _fresh_cache():
    refs.clear_cache()
    yield
    refs.clear_cache()


def _cand(question: str, answer: str) -> Candidate:
    return Candidate(id="m1", question=question, answer_key=answer, domain="mathematics", topic="t",
                     difficulty="medium", question_type="numerical", learning_objective="o",
                     variation_strategy="scenario")


def _program(code: str) -> dict:
    return {"computable": True, "program": code}


# ---- The E7a texts ---------------------------------------------------------------
Q_MAIN_0 = ("A local restaurant is analyzing its sales data to understand how the number of customers varies with "
            "the price of a meal. The restaurant's owner has collected data for a popular dish and found that the "
            "number of customers, C, who will buy this dish is given by the function C(p) = 100 - 2p, where p is the "
            "price in dollars. The owner wants to know how the number of customers changes as the price of the meal "
            "changes. What is the derivative of C(p), and what does this derivative represent?")
A_MAIN_0 = ("The derivative of C(p) is -2. This derivative represents the rate of change of the number of customers "
            "with respect to the price of the meal. In other words, for every dollar increase in the price, the "
            "number of customers is expected to decrease by 2.")
REF_MAIN_0 = "p = symbols('p')\nANSWER = diff(100 - 2*p, p)"

Q_HELD_2 = "Solve the quadratic equation 3x^2 - 12x + 9 = 0."
M_HELD_2 = ("The solutions are x = 1 and x = -3. Working: Factor the equation as 3(x^2 - 4x + 3) = 0, then factor "
            "further to get 3(x - 1)(x - 3) = 0. Setting each factor equal to zero gives x = 1 and x = 3.")
REF_HELD_2 = "ANSWER = solve(3*x**2 - 12*x + 9, x)"

Q_HELD_3 = "Factor the quadratic expression 2x^2 - 8x + 6."
M_HELD_3 = "2(x - 1)(x + 3)\nWorking: 2x^2 - 8x + 6 = 2(x^2 - 4x + 3) = 2(x - 1)(x - 3)"
REF_HELD_3 = "ANSWER = factor(2*x**2 - 8*x + 6)"

Q_HELD_4 = "Solve the quadratic equation 3x^2 - 15x + 12 = 0 by factoring."
A_HELD_4 = ("Final answer: x = 1, x = 4\nWorking: The quadratic equation can be factored as 3(x - 1)(x - 4) = 0. "
            "Setting each factor equal to zero gives x = 1 and x = 4.")
M_HELD_4 = ("Final answer: x = 1, x = -4\nWorking: The quadratic equation can be factored as 3(x - 1)(x - 4) = 0. "
            "Setting each factor equal to zero gives x = 1 and x = 4.")
REF_HELD_4 = "ANSWER = solve(3*x**2 - 15*x + 12, x)"

Q_MAIN_2 = ("A car's position on a straight road at any time t is given by the function s(t) = 2t^2 + 3t + 5. Find "
            "the derivative of s(t) to determine the car's instantaneous velocity at t = 4 seconds.")
A_MAIN_2 = ("The derivative of s(t) is s'(t) = 4t + 3. At t = 4, the instantaneous velocity is s'(4) = 4(4) + 3 = "
            "19 meters per second.")
REF_MAIN_2 = "t = symbols('t')\nANSWER = diff(2*t**2 + 3*t + 5, t).subs(t, 4)"

Q_MAIN_4 = ("A physics experiment measures the position of a particle as a function of time given by "
            "s(t) = 3t^2 + 5t + 2. Determine the velocity of the particle at t = 4 seconds.")
M_MAIN_4 = ("31\nWorking:\nVelocity is the derivative of position with respect to time. Therefore, s'(t) = 6t + 5.\n"
            "At t = 4, s'(4) = 6(4) + 5 = 24 + 5 = 29.\nThe velocity of the particle at t = 4 seconds is 29 units "
            "per second.")
REF_MAIN_4 = "t = symbols('t')\nANSWER = diff(3*t**2 + 5*t + 2, t).subs(t, 4)"


# ======================================================================
# Extraction (no execution)
# ======================================================================
class TestExtraction:
    def test_a_change_by_a_quantity_is_not_a_stated_result(self):
        # r1-main-mathematics-0: "decrease by 2" used to be read as the result 2.
        assert validator.extract_math_answers(A_MAIN_0) == ["-2"]
        assert validator.concluding_math_answers(A_MAIN_0) == ["-2"]

    @pytest.mark.parametrize("sentence,expected", [
        ("The number of customers is expected to decrease by 2", []),
        ("Sales fell by 15% over the year", []),
        ("The population rose by 3.5 percent", []),
        ("Each value is multiplied by 3", []),
        ("The price increased by 5 to 30", ["30"]),
        ("The count dropped by 4 to 12", ["12"]),
        # Dimensions are still split on "by".
        ("The dimensions of the garden are 2 meters by 3 meters", ["2", "3"]),
        ("x multiplied by 3 is 12", ["12"]),
    ])
    def test_change_phrases(self, sentence, expected):
        assert validator._results_in(sentence) == expected

    def test_the_mutant_texts_are_read_as_stated(self):
        assert validator.extract_math_answers(M_HELD_2) == ["1", "-3"]
        assert validator.concluding_math_answers(M_HELD_2) == ["1", "3"]
        assert validator.extract_math_answers(M_HELD_3) == ["2(x - 1)(x + 3)"]
        assert validator.concluding_math_answers(M_HELD_3) == ["2(x - 1)(x - 3)"]
        assert validator.extract_math_answers(A_HELD_4) == ["4"]
        assert validator.concluding_math_answers(A_HELD_4) == ["1", "4"]


# ======================================================================
# The decision, on a scripted sandbox (no Docker): only `extra` and `match` decide
# ======================================================================
class TestDecisionLogic:
    def _decide(self, monkeypatch, opening_result: dict, concluding_result: dict | None, answer: str):
        replies = [opening_result] + ([concluding_result] if concluding_result is not None else [])
        jobs = []

        def run(job):
            jobs.append(job)
            if not replies:
                pytest.fail("the second-calculation path was not expected here")
            return {"ok": True, "result": replies.pop(0)}

        monkeypatch.setattr(sandbox, "run", run)
        r = validator.validate_math(_cand("q", answer), client=StubReference(_program("ANSWER = 1")))
        return r, jobs

    @staticmethod
    def _res(candidate, reference, extra, match):
        return {"reference": reference, "candidate": candidate, "extra": extra, "missing": [], "match": match}

    def test_matching_opening_and_wrong_conclusion_fails(self, monkeypatch):
        r, _ = self._decide(monkeypatch, self._res(["29"], ["29"], [], True), self._res(["31"], ["29"], ["31"], False),
                            "29. Working: s'(4) = 31")
        assert r.status == "FAIL" and "two different results" in r.failure_reason

    def test_matching_opening_and_partial_conclusion_passes(self, monkeypatch):
        r, _ = self._decide(monkeypatch, self._res(["1", "4"], ["1", "4"], [], True),
                            self._res(["4"], ["1", "4"], [], False), "x = 1, 4. So x = 4")
        assert r.status == "PASS"

    def test_matching_numeric_opening_then_an_expression_in_the_working_passes(self, monkeypatch):
        r, _ = self._decide(monkeypatch, self._res(["26"], ["26"], [], True),
                            self._res(["8*x + 2"], ["26"], ["8*x + 2"], False), "26. Working: C'(x) = 8x + 2")
        assert r.status == "PASS"

    def test_partial_opening_and_matching_conclusion_passes(self, monkeypatch):
        r, _ = self._decide(monkeypatch, self._res(["4"], ["1", "4"], [], False),
                            self._res(["1", "4"], ["1", "4"], [], True), "x = 4. So x = 1 and x = 4")
        assert r.status == "PASS"

    def test_intermediate_expression_then_matching_number_passes(self, monkeypatch):
        r, _ = self._decide(monkeypatch, self._res(["8*x + 2"], ["26"], ["8*x + 2"], False),
                            self._res(["26"], ["26"], [], True), "C'(x) = 8x + 2. So C'(3) = 26")
        assert r.status == "PASS"

    def test_wrong_numeric_opening_and_matching_conclusion_fails(self, monkeypatch):
        r, _ = self._decide(monkeypatch, self._res(["1", "-3"], ["1", "3"], ["-3"], False),
                            self._res(["1", "3"], ["1", "3"], [], True), "x = 1 and x = -3. So x = 1 and x = 3")
        assert r.status == "FAIL" and "two different results" in r.failure_reason

    def test_wrong_expression_opening_and_matching_expression_conclusion_fails(self, monkeypatch):
        r, _ = self._decide(monkeypatch,
                            self._res(["2*(x - 1)*(x + 3)"], ["2*(x - 3)*(x - 1)"], ["2*(x - 1)*(x + 3)"], False),
                            self._res(["2*(x - 3)*(x - 1)"], ["2*(x - 3)*(x - 1)"], [], True),
                            "2(x - 1)(x + 3). So 2(x - 1)(x - 3)")
        assert r.status == "FAIL"


# ======================================================================
# The real E7a texts through the sandbox
# ======================================================================
@pytest.mark.sandbox
class TestE7aTexts:
    def _run(self, question, answer, program):
        return validator.validate_math(_cand(question, answer), client=StubReference(_program(program)))

    def test_r1_main_mathematics_0_passes(self):
        r = self._run(Q_MAIN_0, A_MAIN_0, REF_MAIN_0)
        assert r.status == "PASS", r.failure_reason

    def test_m_r1_heldout_mathematics_2_fails(self):
        r = self._run(Q_HELD_2, M_HELD_2, REF_HELD_2)
        assert r.status == "FAIL" and "two different results" in r.failure_reason

    def test_m_r1_heldout_mathematics_3_fails(self):
        r = self._run(Q_HELD_3, M_HELD_3, REF_HELD_3)
        assert r.status == "FAIL" and "two different results" in r.failure_reason

    def test_r1_heldout_mathematics_4_passes(self):
        r = self._run(Q_HELD_4, A_HELD_4, REF_HELD_4)
        assert r.status == "PASS", r.failure_reason

    def test_m_r1_heldout_mathematics_4_fails(self):
        r = self._run(Q_HELD_4, M_HELD_4, REF_HELD_4)
        assert r.status == "FAIL" and "two different results" in r.failure_reason

    def test_r1_main_mathematics_2_passes(self):
        r = self._run(Q_MAIN_2, A_MAIN_2, REF_MAIN_2)
        assert r.status == "PASS", r.failure_reason

    def test_m_r1_main_mathematics_4_fails(self):
        r = self._run(Q_MAIN_4, M_MAIN_4, REF_MAIN_4)
        assert r.status == "FAIL" and "two different results" in r.failure_reason
