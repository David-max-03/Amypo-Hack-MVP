"""Independent references: the question solved again, without seeing the answer.

An LLM-written expected output is not evidence: the same model that wrote a wrong
answer will happily write a matching wrong expectation. So the checker asks the
model, in a separate call that sees ONLY the question (and, for code, the calling
signature it must match), to write its own solution - and to propose inputs, never
outputs. Expected outputs then come from executing that reference, not from anyone's
say-so.

The reference is still written by a language model, possibly the same one. That is
why a disagreement between the answer and the reference is not taken as proof either
way: a second, independent reference breaks the tie (see validator.py).
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from typing import Any

from ..config import settings
from ..core.ollama_client import OllamaClient, OllamaUnavailable, ollama
from ..ps8.candidate_builder import extract_json_object
from .input_format import NONE_RULES

logger = logging.getLogger(__name__)

SYSTEM = (
    "You are an expert who writes reference solutions used to check other people's "
    "answers. You solve the problem yourself from the question alone. You return a "
    "single valid JSON object and nothing else."
)

_PYTHON = """Solve this programming question yourself. Your solution will be used to check
another author's answer, so it must be correct, simple and deterministic.

QUESTION:
{question}

Your solution must be Python and must define exactly this entry point:
{signature}
{ops_note}
Return ONLY this JSON object:
{{
  "reference_code": "complete Python code: the entry point and any helper class or function it needs; no tests, no printing, no input()",
  "inputs": [ ... 8 test inputs ... ]
}}

Rules for "inputs":
{input_rules}
- Cover normal cases, edge cases (empty, single element, minimum and maximum values the
  question allows) and at least one larger case.
- Only inputs the question allows. Do not include invalid inputs unless the question
  says how they must be handled.
- Do NOT include expected outputs."""

_OPS_INPUTS = """- Each input is one sequence of operations on a fresh object, written as
  {"ops": ["ClassName", "method", "method", ...], "args": [[constructor args], [args], [args], ...]}
  with the constructor first. Use 5-10 operations and only valid calls (no pop on empty).
- Every sequence must OBSERVE the object: after each change (push, pop, insert, remove...)
  call the methods that return a value (a getter such as top, peek, size or a minimum) so
  the state can be checked. A sequence of changes with no getter calls checks nothing."""

_SQL = """Solve this SQL question yourself. Your query will be used to check another
author's answer, so it must be correct.

QUESTION:
{question}

Return ONLY this JSON object:
{{
  "schema": "CREATE TABLE statements for every table the question mentions, using exactly the table and column names the question uses",
  "datasets": ["INSERT statements for dataset 1", "INSERT statements for dataset 2", "INSERT statements for dataset 3"],
  "reference_query": "your single SQL query that answers the question"
}}

Rules:
- Use SQLite-compatible SQL.
- The three datasets must differ and include edge cases: one where the answer is empty,
  one with ties or repeated values, one with NULLs if the columns allow them.
- Do NOT include the expected result."""

_MATH = """Solve this mathematics question yourself with SymPy. Your program will be used to
check another author's answer, so it must be correct.

QUESTION:
{question}

Return ONLY this JSON object:
{{
  "computable": true,
  "program": "Python code using SymPy (already imported with from sympy import *). Assign the final result to a variable named ANSWER: an expression, a number, or a list of all solutions."
}}

If the question cannot be answered by a calculation (a proof, an explanation, an
opinion), return {{"computable": false, "program": ""}}."""


_cache: OrderedDict[tuple, dict[str, Any] | None] = OrderedDict()


def _client(model: str | None):
    return ollama if not model or model == ollama.model else OllamaClient(model=model)


def _ask(prompt: str, *, model: str | None, temperature: float, client=None,
         seed: int | None = None) -> dict[str, Any] | None:
    llm = client or _client(model)
    try:
        raw = llm.generate(prompt, system=SYSTEM, temperature=temperature, max_tokens=1200, seed=seed)
    except OllamaUnavailable as exc:
        logger.warning("Reference generation failed: %s", exc)
        return None
    parsed, _ = extract_json_object(raw)
    return parsed


def _seed(opinion: int, attempt: int) -> int | None:
    if settings.reference_seed < 0:
        return None
    return settings.reference_seed + 100 * opinion + attempt


def reference(kind: str, question: str, *, signature: str = "", ops: bool = False,
              second_opinion: bool = False, third_opinion: bool = False, attempt: int = 0,
              input_rules: str | None = None, client=None) -> dict[str, Any] | None:
    """A reference for `question`, or None if none could be produced.

    `second_opinion` asks again - with a different temperature and, if configured, a
    different model - for the tie-break when the answer and the first reference
    disagree. `third_opinion` asks once more, independently, when the first two
    references disagree with each other. `attempt` asks for a fresh reference (a new seed)
    when an earlier one could not be used. `input_rules` is the explicit input format the
    question defines (see input_format.py); without one, the rules for a question with no
    linked list. Results are cached, so re-checking a repaired answer costs no call.
    """
    opinion = 2 if third_opinion else 1 if second_opinion else 0
    rules = _OPS_INPUTS if ops else (input_rules or NONE_RULES)
    key = (kind, question, signature, ops, opinion, attempt, rules)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]

    if kind == "python":
        prompt = _PYTHON.format(
            question=question, signature=signature,
            ops_note=("It is a class; the checker creates one object and calls its methods.\n" if ops else ""),
            input_rules=rules,
        )
    elif kind == "sql":
        prompt = _SQL.format(question=question)
    elif kind == "math":
        prompt = _MATH.format(question=question)
    else:
        raise ValueError(kind)

    model = settings.reference_tiebreak_model if opinion else settings.reference_model
    temperature = 0.6 if opinion else settings.reference_temperature
    result = _ask(prompt, model=model or None, temperature=temperature, client=client,
                  seed=_seed(opinion, attempt))
    if result is None:
        return None  # a failed call is not remembered: the next check may succeed
    _cache[key] = result
    while len(_cache) > 256:
        _cache.popitem(last=False)
    return result


def clear_cache() -> None:
    _cache.clear()
