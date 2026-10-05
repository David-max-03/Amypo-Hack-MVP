"""False-premise validation: a question must not PASS when its own premise is false.

"Find the error in this code" is a valid question only if the code really has an error.
These tests cover detection (unit), the premise check on Python, SQL and maths material
(sandbox), the decision table (unit) and the pipeline's routing (regenerate the QUESTION,
never repair the answer).

H19, H49 and M49 are real candidates from the Phase 2 evaluation that PASSed with a false
premise. Their texts appear here only as regression data; the implementation knows
nothing about them.
"""

from __future__ import annotations

import pytest

from backend.app import pipeline
from backend.app.answers import premise as premise_check
from backend.app.answers import reference as refs
from backend.app.answers import validator
from backend.app.answers.sandbox import sandbox
from backend.app.decision.decision_engine import decide
from backend.app.schemas import AnswerValidation, PremiseValidation

from .conftest import FakeOllama
from .test_answer_validation import (
    PRIME_CODE,
    PRIME_Q,
    PRIME_REF,
    PRIME_SEED,
    PRIME_WRONG,
    ScriptedReference,
    _cand,
    _reply,
    _rv,
    _seed,
    _sv,
)


@pytest.fixture(autouse=True)
def _fresh_reference_cache():
    refs.clear_cache()
    yield
    refs.clear_cache()


# ---- Real regression data (evaluation candidates that PASSed with a false premise) ----
H19_Q = ("The following SQL query is intended to find the second highest salary in the `employees` table. "
         "However, the query does not work as expected. Identify and correct the error in the query. \n\n"
         "```sql\nSELECT MAX(salary) AS second_highest_salary FROM employees WHERE salary < "
         "(SELECT MAX(salary) FROM employees);\n```")
H19_A = "SELECT MAX(salary) AS second_highest_salary FROM employees WHERE salary < (SELECT MAX(salary) FROM employees)"
H49_Q = ("A student attempts to solve the quadratic equation x^2 - 5x + 6 = 0 using the factoring method. The "
         "student factors the quadratic as (x - 2)(x - 3) and concludes that the solutions are x = 2 and x = 3. "
         "However, this solution is incorrect. Identify the error in the student's work and provide the correct solution.")
H49_A = ("The error lies in the factorization. The correct factorization of x^2 - 5x + 6 is (x - 2)(x - 3), so the "
         "solutions are x = 2 and x = 3, which are correct. The student's solution is correct, and there is no error.")
M49_Q = ("Given the function g(x) = 4x^3 - 2x + 6, calculate its derivative and explain any errors in the "
         "following partial solution: \\( g'(x) = 12x^2 - 2 \\).")
M49_A = ("The correct derivative is \\( g'(x) = 12x^2 - 2 \\). The given partial solution is incorrect because it "
         "misses a term.")
# A real candidate whose question names material ("the following function") it does not contain.
H04_Q = ("You are given the following recursive function to calculate the factorial of a non-negative integer. "
         "However, it does not work correctly for the input 0. Find and correct the error in the function to "
         "ensure it works correctly for all non-negative integers, including 0.")

SALARY_SEED = "Write a SQL query to find the second highest salary in an employees table."
SALARY_SQL_REF = {
    "schema": "CREATE TABLE employees (id INTEGER PRIMARY KEY, salary INTEGER);",
    "datasets": [
        "INSERT INTO employees VALUES (1, 100), (2, 200), (3, 300);",
        "INSERT INTO employees VALUES (1, 500), (2, 500), (3, 400), (4, 100);",
        "INSERT INTO employees VALUES (1, 700);",
    ],
    "reference_query": "SELECT MAX(salary) FROM employees WHERE salary < (SELECT MAX(salary) FROM employees)",
}
ROOTS_REF = {"computable": True, "program": "ANSWER = solve(x**2 - 5*x + 6, x)"}
CUBIC_DERIVATIVE_REF = {"computable": True, "program": "ANSWER = diff(4*x**3 - 2*x + 6, x)"}

# ---- Generic fixtures (not taken from any run) ----------------------------------
SUM_SEED = "Write a function that returns the sum of a list of integers."
SUM_REF = {"reference_code": "def total(xs):\n    return sum(xs)",
           "inputs": [[[1, 2, 3]], [[]], [[-5, 5]], [[10]], [list(range(100))]]}
SUM_CORRECT = "def total(xs):\n    s = 0\n    for x in xs:\n        s += x\n    return s"
SUM_BUGGY = "def total(xs):\n    s = 0\n    for x in xs[1:]:\n        s += x\n    return s"
SUM_CLAIMED_BUGGY = ("A shop adds up the prices in a basket with the function below, but a customer reports that "
                     "the total is sometimes wrong. Find and fix the bug in the function total(xs).\n```python\n{code}\n```")


def _prime_debug_question(code: str) -> str:
    return ("A cryptography startup checks key candidates with the routine below, but the team believes it "
            "contains a bug. Find and fix the error in the function is_prime(n), which must return True when "
            f"n is a prime number.\n```python\n{code}\n```")


# ======================================================================
# Detection (unit)
# ======================================================================
class TestDetection:
    @pytest.mark.parametrize("question", [H19_Q, H49_Q, M49_Q, H04_Q], ids=["H19", "H49", "M49", "H04"])
    def test_real_false_premise_questions_claim_a_defect(self, question):
        assert premise_check.premise_claim(question)

    @pytest.mark.parametrize("question", [
        "Here is a function. What's wrong with it?\ndef f(x):\n    return x",
        "The following code is supposed to reverse a list but it is buggy. Debug it.",
        "This query fails to return duplicates. Correct the query.",
        "A student computed the derivative of x^3 as 3x. Point out the mistake in the student's work.",
        "Spot the bug:\n```python\ndef f():\n    pass\n```",
        "The implementation below has a subtle flaw; diagnose it.",
        "There is a bug present in the function below. Find it.",
    ])
    def test_paraphrased_defect_claims_are_detected(self, question):
        assert premise_check.premise_claim(question)

    @pytest.mark.parametrize("question", [
        # Raised in plan review: error vocabulary that claims no defect, with code attached.
        "What is an error-handling strategy for this function?\n```python\ndef f(x):\n    return 1 / x\n```",
        "Add clear error messages to the following function:\ndef f(x):\n    return int(x)",
        "Explain how errors are handled in the following code:\ndef f(x):\n    return 1",
        # Ordinary tasks.
        "Write a function to find errors in a log file.",
        "Write a function that returns False if the password is wrong.",
        "Implement binary search on a sorted array of integers.",
        # Other structure-strategy shapes that claim nothing.
        "Given the partial solution below, complete the function so it returns the sum.\ndef s(xs):\n    total = 0",
        "Here is a worked solution: x = 2 or x = 3. Trace each step and justify it.",
        # From code review: descriptions of behaviour, and error as a quantity.
        "Explain why the following query does not return duplicate rows.\n```sql\nSELECT DISTINCT a FROM t\n```",
        "Explain why the given function does not return None for an empty list.",
        "Find the standard error of the given sample mean.",
        "Estimate the truncation error of the given trapezoidal formula.",
        "Compute the absolute error in the given result.",
    ])
    def test_questions_that_claim_no_defect_are_not_premise_dependent(self, question):
        assert premise_check.premise_claim(question) is None

    def test_no_claim_means_no_extra_work(self, monkeypatch):
        monkeypatch.setattr(sandbox, "run", lambda job: pytest.fail("nothing may run without a claim"))
        monkeypatch.setattr(refs, "reference", lambda *a, **k: pytest.fail("no reference without a claim"))
        p = premise_check.check_premise(_cand(PRIME_Q, PRIME_CODE), "python")
        assert p.status == "NOT_APPLICABLE"


# ======================================================================
# UNVERIFIABLE premises (unit)
# ======================================================================
class TestUnverifiable:
    def test_7_a_claim_about_material_the_question_does_not_contain(self, monkeypatch):
        monkeypatch.setattr(sandbox, "run", lambda job: pytest.fail("no material, nothing to run"))
        p = premise_check.check_premise(_cand(H04_Q, "def factorial(n):\n    return 1"), "python")
        assert p.status == "UNVERIFIABLE" and "does not contain" in p.reason

    def test_7_a_claim_about_prose_cannot_be_checked(self):
        q = "The following explanation of TCP slow start contains an error. Identify the mistake in the explanation."
        p = premise_check.check_premise(_cand(q, "Slow start grows cwnd exponentially.", qt="short_answer"),
                                        "explanation")
        assert p.status == "UNVERIFIABLE"

    def test_7_an_unavailable_sandbox_leaves_the_premise_unverifiable(self, monkeypatch):
        monkeypatch.setattr(sandbox, "status", lambda refresh=False: (False, "docker is not running"))
        ref = ScriptedReference(PRIME_REF)
        a = validator.validate_answer(_cand(_prime_debug_question(PRIME_CODE), PRIME_CODE), _seed(PRIME_SEED),
                                      _rv(), client=ref)
        assert a.premise is not None and a.premise.status == "UNVERIFIABLE" and ref.calls == []
        assert decide(_sv(), _rv(), a).decision != "PASS"


def test_premise_time_is_not_reported_as_answer_execution_time(monkeypatch):
    """Code review: a false premise must not inflate the answer's execution metrics."""
    monkeypatch.setattr(sandbox, "status", lambda refresh=False: (True, "ok"))
    monkeypatch.setattr(premise_check, "check_premise",
                        lambda c, k, client=None: PremiseValidation(status="FALSE", reason="r", execution_time_ms=1234.0))
    a = validator.validate_answer(_cand(_prime_debug_question(PRIME_CODE), PRIME_CODE), _seed(PRIME_SEED), _rv())
    assert a.status == "SKIPPED" and a.execution_time_ms == 0.0 and a.premise.execution_time_ms == 1234.0


# ======================================================================
# Decision table (unit)
# ======================================================================
class TestDecision:
    def _answer(self, status, premise_status):
        return AnswerValidation(status=status, method="execution", tests_run=8, tests_passed=8,
                                premise=PremiseValidation(status=premise_status, reason="evidence"))

    def test_a_false_premise_is_rejected_as_a_question_defect(self):
        r = decide(_sv(), _rv(), self._answer("SKIPPED", "FALSE"))
        assert r.decision == "REJECT" and any(x.startswith("Question premise is false") for x in r.reasons)

    def test_an_unverifiable_premise_never_passes(self):
        assert decide(_sv(), _rv(), self._answer("PASS", "UNVERIFIABLE")).decision == "REVIEW"

    def test_an_unverifiable_premise_does_not_hide_an_answer_failure(self):
        assert decide(_sv(), _rv(), self._answer("FAIL", "UNVERIFIABLE")).decision == "REJECT"

    def test_a_true_premise_changes_nothing(self):
        assert decide(_sv(), _rv(), self._answer("PASS", "TRUE")).decision == "PASS"

    def test_a_question_that_failed_ps8_is_reported_as_such(self):
        r = decide(_sv(False), _rv(), self._answer("SKIPPED", "FALSE"))
        assert r.decision == "REJECT" and not any("premise" in x for x in r.reasons)


# ======================================================================
# Premise checks on real material (sandbox)
# ======================================================================
@pytest.mark.sandbox
class TestPremiseChecks:
    def _validate(self, question, answer, seed_text, ref, **kw):
        return validator.validate_answer(
            _cand(question, answer, **kw), _seed(seed_text, kw.get("domain", "programming")),
            _rv(), client=ScriptedReference(ref, ref))

    # ---- Programming -----------------------------------------------------------
    @pytest.mark.parametrize("question,answer,seed_text,ref", [
        (_prime_debug_question(PRIME_CODE), PRIME_CODE, PRIME_SEED, PRIME_REF),
        (SUM_CLAIMED_BUGGY.format(code=SUM_CORRECT), SUM_CORRECT, SUM_SEED, SUM_REF),
    ], ids=["prime", "sum"])
    def test_1_correct_code_described_as_broken_is_a_false_premise(self, question, answer, seed_text, ref):
        a = self._validate(question, answer, seed_text, ref)
        assert a.premise.status == "FALSE" and a.premise.artifact_kind == "python"
        assert a.status == "SKIPPED" and "premise is false" in a.failure_reason
        assert a.premise.tests_run >= 3 and a.premise.tests_passed == a.premise.tests_run
        assert decide(_sv(), _rv(), a).decision == "REJECT"

    @pytest.mark.parametrize("question,answer,seed_text,ref", [
        (_prime_debug_question("def is_prime(n):\n    return n % 2 == 1"), PRIME_CODE, PRIME_SEED, PRIME_REF),
        (SUM_CLAIMED_BUGGY.format(code=SUM_BUGGY), SUM_CORRECT, SUM_SEED, SUM_REF),
    ], ids=["prime", "sum"])
    def test_2_really_broken_code_is_a_true_premise_and_the_answer_is_still_checked(self, question, answer,
                                                                                    seed_text, ref):
        a = self._validate(question, answer, seed_text, ref)
        assert a.premise.status == "TRUE" and a.premise.tests_passed < a.premise.tests_run
        assert a.status == "PASS" and a.method == "execution"  # the answer went through validation
        assert decide(_sv(), _rv(), a).decision == "PASS"

    def test_2_a_true_premise_with_a_wrong_answer_still_fails_the_answer(self):
        a = self._validate(_prime_debug_question("def is_prime(n):\n    return n > 1"), PRIME_WRONG, PRIME_SEED,
                           PRIME_REF)
        assert a.premise.status == "TRUE" and a.status == "FAIL"

    def test_order_matters_when_proving_material_correct(self):
        # Code review: a "reverse" with no order words compared unordered would call
        # broken material correct. A premise is only FALSE on an exact match.
        ref = {"reference_code": "def rev(xs):\n    return xs[::-1]",
               "inputs": [[[1, 2, 3]], [[5, 4]], [[1, 1, 2]], [[9]]]}
        q = ("The following function should give the items of a list back to front but contains a bug. "
             "Find and fix the error in the function rev(xs).\n```python\ndef rev(xs):\n    return list(xs)\n```")
        a = self._validate(q, "def rev(xs):\n    return xs[::-1]", "Write a function to reverse a list.", ref)
        assert a.premise.status == "TRUE"

    def test_in_place_material_that_does_nothing_is_not_correct(self):
        # Code review: both sides returning None used to compare equal unless the
        # changed arguments AND the output differed.
        ref = {"reference_code": "def sort_in_place(xs):\n    xs.sort()",
               "inputs": [[[3, 1, 2]], [[5, 4]], [[2, 2, 1]], [[9, 0]]]}
        q = ("The function below should sort a list in place but contains a bug. Find and fix the error in "
             "the function sort_in_place(xs).\n```python\ndef sort_in_place(xs):\n    xs[:] = xs\n```")
        a = self._validate(q, "def sort_in_place(xs):\n    xs.sort()", "Write a function to sort a list in place.", ref)
        assert a.premise.status == "TRUE"

    def test_a_non_functional_claim_is_not_refuted_by_correct_outputs(self):
        q = ("The following code has a performance issue. Find and fix the problem in the function total(xs)."
             "\n```python\n" + SUM_CORRECT + "\n```")
        a = self._validate(q, SUM_CORRECT, SUM_SEED, SUM_REF)
        assert a.premise.status == "UNVERIFIABLE"

    # ---- SQL ---------------------------------------------------------------------
    def test_sql_in_a_code_block_is_the_material_not_the_prose(self):
        # Code review: "should select all ..." in prose used to be extracted as the query.
        q = ("The following query should select every salary below the highest one, but it returns too many "
             "rows. Fix the error in the query.\n```sql\nSELECT salary FROM employees\n```")
        a = self._validate(q, H19_A, SALARY_SEED, SALARY_SQL_REF)
        assert a.premise.status == "TRUE"

    def test_identical_reference_results_cannot_prove_material_correct(self):
        # From the Phase 2.2 evaluation: every dataset expected NULL, so a query that
        # always returns NULL would also "pass". That cannot establish a false premise.
        degenerate = {**SALARY_SQL_REF, "datasets": ["INSERT INTO employees VALUES (1, 700);",
                                                      "INSERT INTO employees VALUES (1, 50);",
                                                      "INSERT INTO employees VALUES (1, 9), (2, 9);"]}
        a = self._validate(H19_Q, H19_A, SALARY_SEED, degenerate)
        assert a.premise.status == "UNVERIFIABLE" and "identical" in a.premise.reason

    def test_sql_valid_in_another_dialect_cannot_pass_through_the_premise_check(self):
        # Final Codex review: SQL Server's TOP is valid T-SQL that SQLite rejects. Calling
        # that a real defect (TRUE), followed by a SQLite-compatible answer that verifies,
        # would let a possibly false-premise question PASS.
        q = ("The following SQL Server query is meant to find the second highest salary in the employees table "
             "but it does not work. Fix the error in the query.\n```sql\n"
             "SELECT TOP 1 salary FROM (SELECT DISTINCT TOP 2 salary FROM employees ORDER BY salary DESC) t "
             "ORDER BY salary ASC\n```")
        a = self._validate(q, H19_A, SALARY_SEED, SALARY_SQL_REF)
        assert a.premise.status != "TRUE"
        assert a.premise.status == "UNVERIFIABLE"
        assert a.status == "PASS"  # the SQLite-compatible answer does verify ...
        assert decide(_sv(), _rv(), a).decision == "REVIEW"  # ... but the question cannot PASS

    @pytest.mark.parametrize("query", [
        "SELECT MAX(salary FROM employees WHERE salary <",  # not valid SQL in SQLite
        "SELECT MAX(wage) FROM employees WHERE wage < (SELECT MAX(wage) FROM employees)",  # column not in schema
    ], ids=["syntax-error", "unknown-column"])
    def test_sql_that_does_not_run_is_conservatively_unverifiable(self, query):
        # A query SQLite cannot run is not proof of a defect in a dialect-independent way
        # (the generated schema may also name things differently), so it is not TRUE.
        q = ("The following query is meant to find the second highest salary but it does not work. Fix the "
             f"error in the query.\n```sql\n{query}\n```")
        a = self._validate(q, H19_A, SALARY_SEED, SALARY_SQL_REF)
        assert a.premise.status == "UNVERIFIABLE"
        assert decide(_sv(), _rv(), a).decision != "PASS"

    def test_3_correct_sql_described_as_broken_is_a_false_premise(self):
        a = self._validate(H19_Q, H19_A, SALARY_SEED, SALARY_SQL_REF)
        assert a.premise.status == "FALSE" and a.premise.artifact_kind == "sql"

    def test_4_wrong_sql_is_a_true_premise(self):
        broken = H19_Q.replace(" WHERE salary < (SELECT MAX(salary) FROM employees)", "")
        a = self._validate(broken, H19_A, SALARY_SEED, SALARY_SQL_REF)
        assert a.premise.status == "TRUE" and a.status == "PASS"

    # ---- Mathematics -------------------------------------------------------------
    @pytest.mark.parametrize("question,answer,ref", [
        (H49_Q, H49_A, ROOTS_REF),
        (M49_Q, M49_A, CUBIC_DERIVATIVE_REF),
    ], ids=["H49-roots", "M49-derivative"])
    def test_5_a_correct_calculation_described_as_wrong_is_a_false_premise(self, question, answer, ref):
        a = self._validate(question, answer, "Find the derivative of f(x) = 3x^2 + 5x - 7.", ref,
                           qt="numerical", domain="mathematics")
        assert a.premise.status == "FALSE" and a.premise.artifact_kind == "math"

    def test_6_a_wrong_calculation_is_a_true_premise(self):
        q = H49_Q.replace("x = 2 and x = 3", "x = -2 and x = -3").replace("(x - 2)(x - 3)", "(x + 2)(x + 3)")
        a = self._validate(q, "The correct solutions are x = 2 and x = 3.", "Solve x^2 - 5x + 6 = 0.", ROOTS_REF,
                           qt="numerical", domain="mathematics")
        assert a.premise.status == "TRUE" and a.status == "PASS"

    def test_the_problems_own_equation_is_not_mistaken_for_the_claimed_result(self):
        # "= 0" in the problem statement is not the work being judged; with no attributed
        # result there is nothing to check.
        q = "Solve x^2 - 5x + 6 = 0. A classmate's attempt below is incorrect; identify the mistake."
        a = self._validate(q, "x = 2 or x = 3", "Solve x^2 - 5x + 6 = 0.", ROOTS_REF,
                           qt="numerical", domain="mathematics")
        assert a.premise.status == "UNVERIFIABLE"

    # ---- Regression: the three real false-premise PASSes no longer pass ------------
    @pytest.mark.parametrize("question,answer,seed_text,ref,extra", [
        (H19_Q, H19_A, SALARY_SEED, SALARY_SQL_REF, {}),
        (H49_Q, H49_A, "Solve the quadratic equation x^2 - 5x + 6 = 0.", ROOTS_REF,
         {"qt": "numerical", "domain": "mathematics"}),
        (M49_Q, M49_A, "Find the derivative of f(x) = 3x^2 + 5x - 7.", CUBIC_DERIVATIVE_REF,
         {"qt": "numerical", "domain": "mathematics"}),
    ], ids=["H19", "H49", "M49"])
    def test_14_real_false_premise_candidates_no_longer_pass(self, question, answer, seed_text, ref, extra):
        a = self._validate(question, answer, seed_text, ref, **extra)
        assert a.premise.status == "FALSE"
        assert decide(_sv(), _rv(), a).decision != "PASS"


# ======================================================================
# Pipeline routing (sandbox): regenerate the QUESTION, never repair the answer
# ======================================================================
@pytest.mark.answer_verification
@pytest.mark.sandbox
class TestPipeline:
    def _run(self, monkeypatch, replies, **kw):
        gen = FakeOllama(replies)
        monkeypatch.setattr("backend.app.ps8.generation_engine.ollama", gen)
        monkeypatch.setattr("backend.app.answers.reference.ollama", ScriptedReference(PRIME_REF, PRIME_REF))
        monkeypatch.setattr("backend.app.ps8.generation_engine.repair_answer",
                            lambda *a, **k: pytest.fail("a false premise must never be repaired as an answer"))
        seed, results, summary, timings, _w = pipeline.run_pipeline(
            PRIME_SEED, "programming", 1, use_llm_parser=False, persist=False, **kw)
        return gen, seed, results[0], summary, timings

    def test_8_9_10_false_premise_regenerates_the_question_then_passes(self, monkeypatch, temp_data_dir):
        bad = _prime_debug_question(PRIME_CODE)
        gen, seed, item, summary, timings = self._run(
            monkeypatch, [_reply(bad, PRIME_CODE), _reply(PRIME_Q, PRIME_CODE)])
        assert item.decision == "PASS" and item.attempts == 2
        assert item.candidate.question == PRIME_Q != bad  # a NEW question
        h = item.regeneration_history[0]
        assert h["action"] == "regenerate question (false premise)" and h["premise_status"] == "FALSE"
        assert h["structural_reasons"][0].startswith("false premise:")
        prompt = gen.prompts[1]
        assert "REGENERATION" in prompt and "premise was false" in prompt and "Regenerate the QUESTION" in prompt
        assert seed.contract.required_elements == ["prime"]  # the Seed Contract is untouched
        assert summary.answer_repairs == 0 and "premise.validation" in timings

    def test_8_a_false_premise_every_time_ends_in_review_never_pass(self, monkeypatch, temp_data_dir):
        bad = _reply(_prime_debug_question(PRIME_CODE), PRIME_CODE)
        _g, _s, item, _sum, _t = self._run(monkeypatch, [bad, bad, bad])
        assert item.decision == "REVIEW" and item.answer_validation.premise.status == "FALSE"

    def test_7_a_claim_without_material_goes_to_review(self, monkeypatch, temp_data_dir):
        q = ("A cryptography startup's function is_prime(n) does not work for some inputs. Find and fix the error "
             "in the function so it returns True exactly when n is a prime number.")
        _g, _s, item, _sum, _t = self._run(monkeypatch, [_reply(q, PRIME_CODE)], enable_regeneration=False)
        assert item.answer_validation.premise.status == "UNVERIFIABLE" and item.decision != "PASS"

    def test_11_a_question_without_a_defect_claim_is_unchanged(self, monkeypatch, temp_data_dir):
        _g, _s, item, summary, timings = self._run(monkeypatch, [_reply(PRIME_Q, PRIME_CODE)],
                                                   enable_regeneration=False)
        assert item.decision == "PASS" and item.answer_validation.premise is None
        assert summary.premise_status_counts == {} and "premise.validation" not in timings
