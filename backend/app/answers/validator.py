"""Decide whether a candidate's answer is correct.

    code (Python)  execute the answer and an independent reference on the same inputs
    SQL            run both queries on the same in-memory SQLite datasets
    mathematics    compute the result with SymPy from an independent program
    explanation    every checkable statement of the answer confirmed by PS2's corpus
    anything else  UNVERIFIABLE (Java, C, JavaScript, HTML/CSS have no executor here)

Expected results never come from the generator. They come from executing a reference
that a separate model call wrote from the question alone. When the answer and that
reference disagree, a second reference breaks the tie: the answer FAILs only if both
references agree with each other and not with it.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import time
from typing import Any

from ..config import settings
from ..core.text_utils import content_tokens, light_stem as stem
from ..ps8 import contract as seed_contract
from ..ps8 import methods
from ..schemas import AnswerValidation, Candidate, PremiseValidation, ReliabilityVerification, SeedMetadata
from . import premise as premise_check
from . import reference as refs
from .sandbox import SandboxUnavailable, sandbox

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"^\s*```.*$", re.M)
_SQL_RE = re.compile(r"\bSELECT\b[\s\S]+?\bFROM\b|\bWITH\s+\w+\s+AS\s*\(", re.I)
_OTHER_LANGUAGES = [
    ("Java", re.compile(r"\bpublic\s+(?:static\s+)?(?:class|int|void|boolean|String)\b|System\.out\.")),
    ("C/C++", re.compile(r"#include\s*<|\bint\s+main\s*\(|\bprintf\s*\(|std::")),
    ("JavaScript", re.compile(r"\bfunction\s+\w+\s*\(|\bconst\s+\w+\s*=|=>|console\.log")),
    ("HTML/CSS", re.compile(r"<\s*[a-zA-Z][\w-]*[\s>]|[.#]?[\w-]+\s*\{[^{}]*:[^{}]*\}")),
]
_ORDER_WORDS = re.compile(r"\b(order|ordered|sorted|sort|ascending|descending|sequence|first|last|rank)\b", re.I)


def _result(status: str, method: str, **kw) -> AnswerValidation:
    return AnswerValidation(status=status, method=method, **kw)


# ----------------------------------------------------------------------
# Question / answer consistency
# ----------------------------------------------------------------------
_MIN_ANSWER_TERMS = 6


def question_answer_consistent(candidate: Candidate, seed: SeedMetadata) -> bool | None:
    """Does the answer refer to what the question is about at all?

    True when the answer shares a content term with the question, or refers to one of
    the Seed Contract's required elements (matched as PS8 matches them: stem,
    abbreviation, identifier or synonym). False only when it does neither - an answer
    about something else entirely. None when it cannot be judged: a bare result
    ("P2", "42") or no contract terms.
    """
    answer_terms = {stem(t) for t in content_tokens(candidate.answer_key or "")}
    if len(answer_terms) < _MIN_ANSWER_TERMS:
        return None  # "P2", "42": a bare result says nothing about what it answers
    # Talks about what the question talks about: P1, burst, quantum, process...
    if answer_terms & {stem(t) for t in content_tokens(candidate.question)}:
        return True
    contract = seed_contract.get_contract(seed)
    if not contract.required_elements:
        return None
    probe = contract.model_copy(update={"named_elements": []})
    missing, _ = seed_contract.missing_elements(probe, candidate.answer_key)
    return len(missing) < len(contract.required_elements)


# ----------------------------------------------------------------------
# Python
# ----------------------------------------------------------------------
def extract_python(answer_key: str) -> str | None:
    """The code part of an answer key: from the first definition to the last line
    that still parses. Prose before or after it is left out."""
    text = _FENCE_RE.sub("", answer_key or "")
    lines = methods.solution_code(text).splitlines()
    start = next((i for i, l in enumerate(lines)
                  if re.match(r"(def|class|import|from|@)\b", l)), None)
    if start is None:
        return None
    for end in range(len(lines), start, -1):
        code = "\n".join(lines[start:end]).rstrip()
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        if any(isinstance(n, (ast.FunctionDef, ast.ClassDef)) for n in tree.body):
            return code
    return None


def _is_node_class(node: ast.ClassDef) -> bool:
    return "next" in ast.dump(node) and len([n for n in node.body if isinstance(n, ast.FunctionDef)]) <= 2


def _required(fn: ast.FunctionDef) -> list[str]:
    """The parameters a caller must pass. A defaulted one (`divisor=2` in a recursive
    helper, `memo=None`) is the implementation's business, not the problem's input."""
    args = [a.arg for a in fn.args.args]
    return args[: len(args) - len(fn.args.defaults)]


def _signature(fn: ast.FunctionDef) -> str:
    return f"def {fn.name}({', '.join(_required(fn))}):"


def choose_entry(code: str, question: str) -> tuple[str, str, bool] | None:
    """(entry name, signature to give the reference, class-operations mode)."""
    tree = ast.parse(code)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                 and not n.name.startswith(("test", "main", "_"))]
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and not _is_node_class(n)]
    lowered = question.lower()

    def mentioned(name: str) -> bool:
        return name.lower() in lowered

    for cls in classes:
        if mentioned(cls.name) or (not functions and cls):
            public = [n for n in cls.body if isinstance(n, ast.FunctionDef)
                      and (not n.name.startswith("_") or n.name == "__init__")]
            listed = ", ".join(f"{m.name}({', '.join(a.arg for a in m.args.args[1:])})" for m in public)
            return cls.name, f"class {cls.name}: with methods {listed}", True
    if not functions:
        return None
    named = [f for f in functions if mentioned(f.name)]
    if named:
        fn = named[0]
    else:
        # The function nothing else calls is the entry point; helpers are called.
        called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        roots = [f for f in functions if f.name not in called] or functions
        fn = roots[-1]
    return fn.name, _signature(fn), False


_LIST_HEAD_PARAM = re.compile(r"^(head|node|l\d|list\d|first|second|a|b)(_?\w*)?$", re.I)


def _parameters(code: str, name: str) -> list[str]:
    for node in ast.parse(code).body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return _required(node)
    return []


def fit_arguments(item: Any, params: list[str], linked: bool) -> list:
    """One reference input as an argument list for `params`.

    A model asked for argument arrays often writes the bare value instead ([1, 2, 3]
    for a single list argument), and a linked list as a plain list. Both readings are
    applied identically to the answer and the reference, so a misreading can only
    make an input unusable, never make a wrong answer pass.
    """
    args = item if isinstance(item, list) else [item]
    if len(params) == 1 and isinstance(item, list) and len(item) != 1:
        args = [item]
    # [5] for a list-head parameter is the one-node list, not the number 5.
    if (len(params) == 1 and linked and isinstance(item, list) and _LIST_HEAD_PARAM.match(params[0])
            and all(not isinstance(x, (list, dict)) for x in item)):
        args = [item]
    if params and len(args) > len(params):
        # Never pass values for parameters the caller is not meant to set.
        args = args[: len(params)]
    if linked:
        args = [
            {"linked_list": a} if isinstance(a, list) and i < len(params) and _LIST_HEAD_PARAM.match(params[i])
            and all(not isinstance(x, (list, dict)) for x in a) else a
            for i, a in enumerate(args)
        ]
    return args


def unflatten(inputs: list, arity: int) -> list:
    """Inputs for a multi-argument function written as one flat list of every
    argument of every case ([arr, 3, 0, 4, arr2, 0, 0, 4, ...]) are split back
    into cases. Anything already shaped as one list per case is left alone."""
    if arity < 2 or not inputs or len(inputs) % arity:
        return inputs
    if all(isinstance(i, list) and len(i) == arity for i in inputs):
        return inputs
    first = inputs[:arity]
    if isinstance(first[0], list) and not all(isinstance(i, list) for i in first):
        return [inputs[k:k + arity] for k in range(0, len(inputs), arity)]
    return inputs


def _literal(text: str) -> tuple[bool, Any]:
    try:
        return True, ast.literal_eval(text.strip())
    except Exception:
        return False, None


def _supplied_cases(candidate: Candidate) -> list[tuple[list, Any]]:
    """The generator's own test cases that can be read as Python values."""
    out = []
    for tc in candidate.test_cases:
        ok_in, value = _literal(tc.input)
        ok_out, expected = _literal(tc.expected_output)
        if not (ok_in and ok_out):
            continue
        args = list(value) if isinstance(value, tuple) else [value]
        out.append((args, expected))
    return out


def _norm(value: Any) -> Any:
    """The sandbox's JSON form of a plain Python value (for supplied expectations)."""
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return {"__set__": sorted((_norm(v) for v in value), key=lambda x: json.dumps(x, sort_keys=True))}
    if isinstance(value, dict):
        return {str(k): _norm(v) for k, v in value.items()}
    return value


def _expected_matches(expected: Any, actual: Any, *, unordered: bool) -> bool:
    """Does a listed expected output equal what the code returned?"""
    if isinstance(actual, dict) and "__linked_list__" in actual:
        actual = actual["__linked_list__"]
    want = _norm(list(expected) if isinstance(expected, tuple) else expected)
    if want == actual:
        return True
    if unordered and isinstance(want, list) and isinstance(actual, list) and len(want) == len(actual):
        key = lambda x: json.dumps(x, sort_keys=True)  # noqa: E731
        return sorted(want, key=key) == sorted(actual, key=key)
    return False


def _same(a: dict, b: dict, *, unordered: bool) -> bool:
    if a.get("value") == b.get("value"):
        if a.get("value") is None:
            # Nothing returned: compare what the call did instead - the arguments it
            # changed, and what it printed when both sides print something.
            if a.get("args_after") != b.get("args_after"):
                return False
            out_a, out_b = a.get("stdout", "").strip(), b.get("stdout", "").strip()
            if out_a and out_b and out_a != out_b:
                return False
        return True
    va, vb = a.get("value"), b.get("value")
    if unordered and isinstance(va, list) and isinstance(vb, list) and len(va) == len(vb):
        key = lambda x: json.dumps(x, sort_keys=True)  # noqa: E731
        return sorted(va, key=key) == sorted(vb, key=key)
    # An in-place algorithm returns nothing and changes its argument ("sort arr"); the
    # other side returns the result. Both designs answer the question.
    for none_side, value in ((a, vb), (b, va)):
        if none_side.get("value") is None and value is not None:
            if any(arg == value for arg in (none_side.get("args_after") or [])):
                return True
    return False


def _show(case: dict) -> str:
    if "ops" in case:
        calls = [f"{op}({', '.join(json.dumps(a) for a in args)})" for op, args in zip(case["ops"], case["args"])]
        return "; ".join(calls)[:200]
    return json.dumps(case.get("args", case), default=str)[:160]


def void_methods(cases: list[dict], results: list[dict]) -> set[str]:
    """Methods that return nothing in the answer's interface, on every call.

    Whether pop() also returns the element is an interface choice the question rarely
    fixes. A method the answer made void is a mutator; its effect is still checked
    through the methods that do return values (top, getMin, ...)."""
    returned: dict[str, bool] = {}
    for case, res in zip(cases, results):
        if "ops" not in case or not res.get("ok"):
            continue
        for i, (op, value) in enumerate(zip(case["ops"], res.get("value") or [])):
            if i:
                returned[op] = returned.get(op, False) or value is not None
    return {op for op, any_value in returned.items() if not any_value}


_MUTATING_CALLS = {"append", "appendleft", "extend", "insert", "pop", "popleft", "popitem", "remove",
                   "discard", "add", "clear", "update", "setdefault", "sort", "reverse",
                   "heappush", "heappop", "heapreplace", "heappushpop", "put", "get"}


def pure_getters(code: str, class_name: str) -> list[str]:
    """Zero-argument methods of `class_name` that return a value and change nothing.

    Read from the answer's code: a method is a pure getter when it returns something
    and never assigns to `self`, never calls a mutating method on `self.<attr>`, and
    never calls another method of self. Used to observe an object between operations.
    """
    getters = []
    for node in ast.parse(code).body:
        if not (isinstance(node, ast.ClassDef) and node.name == class_name):
            continue
        for fn in node.body:
            if not isinstance(fn, ast.FunctionDef) or fn.name.startswith("_") or len(fn.args.args) != 1:
                continue
            returns = any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(fn))
            mutates = False
            for n in ast.walk(fn):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, (ast.AugAssign, ast.AnnAssign)) else []
                for t in targets:
                    if isinstance(t, (ast.Attribute, ast.Subscript)) and "self" in ast.dump(t):
                        mutates = True
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                    owner = ast.dump(n.func.value)
                    if "self" in owner and (n.func.attr in _MUTATING_CALLS or isinstance(n.func.value, ast.Name)):
                        mutates = True
                    if n.func.attr in {"heappush", "heappop", "heapreplace", "heappushpop"}:
                        mutates = True
            if returns and not mutates:
                getters.append(fn.name)
    return getters


def observe(case: dict, getters: list[str]) -> dict:
    """The same sequence with every getter called after each change of state."""
    if not getters:
        return case
    ops, args = [case["ops"][0]], [case["args"][0]]
    for op, a in zip(case["ops"][1:], case["args"][1:]):
        ops.append(op)
        args.append(a)
        if op not in getters:
            for g in getters:
                ops.append(g)
                args.append([])
    return {"ops": ops, "args": args}


def _raised_at(res: dict) -> int | None:
    for i, v in enumerate(res.get("value") or []):
        if isinstance(v, dict) and "__raised__" in v:
            return i
    return None


def _ops_view(case: dict, res: dict, void: set[str], cut: int | None = None) -> dict:
    """An operation result with the void methods' returns left out, compared only up
    to the operation where the reference raised (an invalid call for the reference -
    e.g. top() of an empty stack - says nothing about the answer)."""
    if "ops" not in case or not res.get("ok"):
        return res
    values = (res.get("value") or [])
    end = len(case["ops"]) if cut is None else cut
    kept = [v for i, (op, v) in enumerate(zip(case["ops"][:end], values[:end]))
            if i and (op not in void or (isinstance(v, dict) and "__raised__" in v))]
    return {**res, "value": kept, "args_after": None}


def _brief(r: dict) -> str:
    if not r.get("ok"):
        return r.get("error", "error")
    value = r.get("value")
    if value is None and r.get("args_after"):
        return f"None; argument afterwards {json.dumps(r['args_after'][0], default=str)[:140]}"
    return json.dumps(value, default=str)[:160] if value is not None else f"None (stdout {r.get('stdout', '')[:60]!r})"


def validate_python(candidate: Candidate, client=None, *, strict: bool = False) -> AnswerValidation:
    """`strict` compares lists in order: used when a PASS must prove the code exactly
    matches the reference (a premise check), never to relax an answer check."""
    code = extract_python(candidate.answer_key)
    if not code:
        return _result("FAIL", "execution", language="Python",
                       failure_reason="the answer contains no Python code that parses")
    entry = choose_entry(code, candidate.question)
    if entry is None:
        return _result("UNVERIFIABLE", "execution", language="Python",
                       failure_reason="no function or class to call was found in the answer")
    name, signature, ops = entry

    ref = refs.reference("python", candidate.question, signature=signature, ops=ops, client=client)
    if not ref or not isinstance(ref.get("reference_code"), str) or not isinstance(ref.get("inputs"), list):
        return _result("UNVERIFIABLE", "execution", language="Python",
                       failure_reason="no independent reference could be produced for this question")
    params = [] if ops else _parameters(code, name)
    linked = ".next" in code
    getters = pure_getters(code, name) if ops else []
    cases: list[dict] = []
    for item in unflatten(ref["inputs"], len(params))[:12]:
        if ops:
            if isinstance(item, dict) and isinstance(item.get("ops"), list) and isinstance(item.get("args"), list) \
                    and len(item["ops"]) == len(item["args"]) and item["ops"]:
                cases.append(observe(
                    {"ops": item["ops"], "args": [a if isinstance(a, list) else [a] for a in item["args"]]}, getters))
        else:
            cases.append({"args": fit_arguments(item, params, linked)})
    supplied = [] if ops else _supplied_cases(candidate)
    first_supplied = len(cases)
    cases += [{"args": fit_arguments(args, params, linked)} for args, _ in supplied]

    started = time.perf_counter()
    run = sandbox.run({"mode": "python", "entry": name, "candidate": code,
                       "reference": ref["reference_code"], "cases": cases})
    elapsed = (time.perf_counter() - started) * 1000
    if not run.get("ok"):
        return _result("UNVERIFIABLE", "execution", language="Python", execution_time_ms=round(elapsed, 1),
                       failure_reason=f"the sandbox could not run the check: {run.get('error')}")
    cand, refr = run["result"].get("candidate", {}), run["result"].get("reference", {})
    if "load_error" in cand:
        return _result("FAIL", "execution", language="Python", execution_failures=1, execution_time_ms=round(elapsed, 1),
                       failure_reason=f"the answer's code does not run: {cand['load_error']}")
    if "load_error" in refr or "results" not in refr:
        return _result("UNVERIFIABLE", "execution", language="Python", execution_time_ms=round(elapsed, 1),
                       failure_reason="the independent reference did not run, so there is nothing to compare with")
    if "results" not in cand:
        # The reference finished on these inputs and the answer's process did not
        # (killed for time, memory or CPU): the answer does not work on them.
        return _result("FAIL", "execution", language="Python", tests_run=len(cases), tests_failed=len(cases),
                       execution_failures=1, timeouts=len(cases) if cand.get("timeout") else 0,
                       execution_time_ms=round(elapsed, 1),
                       failure_reason=f"the answer's code was stopped before finishing: {cand.get('error', 'no output')}")

    unordered = not strict and not _ORDER_WORDS.search(candidate.question) and not ops
    void = void_methods(cases, cand["results"]) if ops else set()
    cuts = {i: _raised_at(r) for i, r in enumerate(refr["results"]) if r.get("ok")} if ops else {}
    evidence, disputed = [], []
    passed = failed = errors = timeouts = 0
    for i, case in enumerate(cases[:first_supplied]):
        c, r = cand["results"][i], refr["results"][i]
        if not r.get("ok"):
            continue  # the reference itself failed on this input: the input says nothing
        if ops:
            c, r = _ops_view(case, c, void, cuts.get(i)), _ops_view(case, r, void, cuts.get(i))
            if c.get("ok") and not c["value"]:
                continue  # nothing observable left to compare on this sequence
            cand["results"][i], refr["results"][i] = c, r
        if c.get("timeout"):
            timeouts += 1
        if c.get("ok") and _same(c, r, unordered=unordered):
            passed += 1
            evidence.append({"input": _show(case), "expected": _brief(r), "actual": _brief(c), "passed": True})
        else:
            errors += 0 if c.get("ok") else 1
            disputed.append(i)
            evidence.append({"input": _show(case), "expected": _brief(r), "actual": _brief(c), "passed": False})

    agreement = "independent reference"
    if disputed:
        verdict = _tie_break_python(candidate, name, signature, ops, code, cases, disputed, cand, refr, unordered,
                                    client, void, cuts)
        agreement = verdict["note"]
        if verdict["answer_right"]:
            passed += len(disputed)
            for row in evidence:
                if not row["passed"]:
                    row["passed"] = True
                    row["note"] = "the first reference was wrong on this input"
        elif verdict["answer_wrong"]:
            failed = len(disputed)
        else:
            usable = passed + len(disputed)
            return _result("UNVERIFIABLE", "execution", language="Python", tests_run=usable, tests_passed=passed,
                           tests_failed=0, execution_failures=errors, timeouts=timeouts,
                           execution_time_ms=round(elapsed, 1), reference_agreement=agreement,
                           failure_reason=(f"the answer and the independent reference disagree on {len(disputed)} of "
                                           f"{usable} inputs and a second reference did not settle it"),
                           evidence=evidence[:12])

    tests_run = passed + failed
    # The generator's listed test cases: are their expected outputs what the code does?
    checked = wrong = 0
    for k, (_args, expected) in enumerate(supplied):
        c = cand["results"][first_supplied + k]
        r = refr["results"][first_supplied + k]
        if not (c.get("ok") and r.get("ok") and _same(c, r, unordered=unordered)):
            continue
        checked += 1
        actual = c.get("value")
        if actual is None and c.get("args_after"):  # an in-place answer: its result is the argument
            actual = c["args_after"][0]
        if not _expected_matches(expected, actual, unordered=unordered):
            wrong += 1
            evidence.append({"input": _show(cases[first_supplied + k]), "expected": json.dumps(_norm(expected), default=str)[:160],
                             "actual": _brief(c), "passed": False, "note": "a listed test case's expected output is wrong"})

    common = dict(language="Python", tests_run=tests_run, tests_passed=passed, tests_failed=failed,
                  execution_failures=errors, timeouts=timeouts, execution_time_ms=round(elapsed, 1),
                  reference_agreement=agreement, supplied_test_cases_checked=checked,
                  supplied_test_cases_wrong=wrong, evidence=evidence[:12])
    if failed:
        return _result("FAIL", "execution", **common,
                       failure_reason=f"the answer fails {failed} of {tests_run} executed test inputs")
    if tests_run < settings.answer_min_tests:
        return _result("UNVERIFIABLE", "execution", **common,
                       failure_reason=f"only {tests_run} usable test input(s); at least {settings.answer_min_tests} are needed")
    if wrong:
        return _result("FAIL", "execution", **common,
                       failure_reason=f"{wrong} of {checked} listed test cases have a wrong expected output")
    return _result("PASS", "execution", **common)


def _tie_break_python(candidate, name, signature, ops, code, cases, disputed, cand, refr, unordered, client,
                      void=frozenset(), cuts=None) -> dict:
    second = refs.reference("python", candidate.question, signature=signature, ops=ops,
                            second_opinion=True, client=client)
    if not second or not isinstance(second.get("reference_code"), str):
        return {"answer_right": False, "answer_wrong": False, "note": "no second reference"}
    run = sandbox.run({"mode": "python", "entry": name, "candidate": second["reference_code"],
                       "cases": [cases[i] for i in disputed]})
    out = run.get("result", {}).get("candidate", {}) if run.get("ok") else {}
    if "results" not in out:
        return {"answer_right": False, "answer_wrong": False, "note": "the second reference did not run"}
    with_first = with_answer = 0
    for k, i in enumerate(disputed):
        s = _ops_view(cases[i], out["results"][k], void, (cuts or {}).get(i)) if ops else out["results"][k]
        if not s.get("ok"):
            continue
        if _same(s, refr["results"][i], unordered=unordered):
            with_first += 1
        elif cand["results"][i].get("ok") and _same(s, cand["results"][i], unordered=unordered):
            with_answer += 1
    if with_first == len(disputed):
        return {"answer_right": False, "answer_wrong": True,
                "note": "two independent references agree with each other and not with the answer"}
    if with_answer == len(disputed):
        return {"answer_right": True, "answer_wrong": False,
                "note": "a second reference agreed with the answer; the first reference was wrong"}
    return {"answer_right": False, "answer_wrong": False, "note": "the references disagree with each other"}


# ----------------------------------------------------------------------
# SQL
# ----------------------------------------------------------------------
def extract_sql(answer_key: str) -> str | None:
    text = _FENCE_RE.sub("", answer_key or "")
    m = re.search(r"(?is)\b(WITH\s+\w+\s+AS\s*\(|SELECT\b).*?(;|\n\s*\n|$)", text)
    if not m:
        return None
    query = m.group(0).strip().rstrip(";").strip()
    # Stop at the first prose line after the query ("This query groups ...").
    kept = []
    for line in query.splitlines():
        if kept and re.match(r"\s*(This|The|It|We|Here|Explanation|Note)\b", line):
            break
        kept.append(line)
    return "\n".join(kept).strip() or None


def _rows(rows: list, ordered: bool) -> list:
    return rows if ordered else sorted(rows, key=lambda r: json.dumps(r, default=str))


def validate_sql(candidate: Candidate, client=None, *, strict: bool = False) -> AnswerValidation:
    query = extract_sql(candidate.answer_key)
    if not query:
        return _result("FAIL", "sql", language="SQL", failure_reason="the answer contains no SQL query")
    ref = refs.reference("sql", candidate.question, client=client)
    datasets = ref.get("datasets") if ref else None
    if not ref or not isinstance(ref.get("schema"), str) or not isinstance(ref.get("reference_query"), str) \
            or not isinstance(datasets, list) or not datasets:
        return _result("UNVERIFIABLE", "sql", language="SQL",
                       failure_reason="no independent reference schema, data and query could be produced")
    datasets = [d if isinstance(d, str) else "\n".join(map(str, d)) for d in datasets][:5]
    ordered = strict or (bool(re.search(r"\border\s+by\b", candidate.question + " " + ref["reference_query"], re.I))
                         and bool(_ORDER_WORDS.search(candidate.question)))

    started = time.perf_counter()
    run = sandbox.run({"mode": "sql", "schema": ref["schema"], "datasets": datasets,
                       "candidate": query, "reference": ref["reference_query"]})
    elapsed = (time.perf_counter() - started) * 1000
    if not run.get("ok") or "results" not in run.get("result", {}):
        return _result("UNVERIFIABLE", "sql", language="SQL", execution_time_ms=round(elapsed, 1),
                       failure_reason=f"the sandbox could not run the check: {run.get('error') or run.get('result')}")
    evidence, disputed, incompatible = [], [], []
    passed = 0
    results = run["result"]["results"]
    for i, entry in enumerate(results):
        if "setup_error" in entry or not entry.get("reference", {}).get("ok"):
            continue
        c, r = entry["candidate"], entry["reference"]
        if not c.get("ok"):
            if re.search(r"no such (table|column)|syntax error|near \"", c.get("error", ""), re.I):
                incompatible.append(c["error"])
                continue
            disputed.append(i)
            evidence.append({"input": f"dataset {i + 1}", "expected": str(r["rows"])[:160], "actual": c["error"], "passed": False})
            continue
        if _rows(c["rows"], ordered) == _rows(r["rows"], ordered):
            passed += 1
            evidence.append({"input": f"dataset {i + 1}", "expected": str(r["rows"])[:160], "actual": str(c["rows"])[:160], "passed": True})
        else:
            disputed.append(i)
            evidence.append({"input": f"dataset {i + 1}", "expected": str(r["rows"])[:160], "actual": str(c["rows"])[:160], "passed": False})

    common = dict(language="SQL", execution_time_ms=round(elapsed, 1), evidence=evidence)
    if incompatible and not passed and not disputed:
        return _result("UNVERIFIABLE", "sql", **common,
                       failure_reason=f"the answer's query does not run against the question's schema in SQLite: {incompatible[0][:160]}")
    agreement = "independent reference"
    failed = 0
    if disputed:
        second = refs.reference("sql", candidate.question, second_opinion=True, client=client)
        verdict = "unsettled"
        if second and isinstance(second.get("reference_query"), str):
            run2 = sandbox.run({"mode": "sql", "schema": ref["schema"], "datasets": [datasets[i] for i in disputed],
                                "candidate": second["reference_query"], "reference": ref["reference_query"]})
            res2 = run2.get("result", {}).get("results", []) if run2.get("ok") else []
            agree_first = sum(1 for e in res2 if e.get("candidate", {}).get("ok") and e.get("reference", {}).get("ok")
                              and _rows(e["candidate"]["rows"], ordered) == _rows(e["reference"]["rows"], ordered))
            if res2 and agree_first == len(disputed):
                verdict = "wrong"
        if verdict == "wrong":
            failed = len(disputed)
            agreement = "two independent references agree with each other and not with the answer"
        else:
            return _result("UNVERIFIABLE", "sql", tests_run=passed + len(disputed), tests_passed=passed, **common,
                           reference_agreement="the references did not settle the disagreement",
                           failure_reason=f"the answer's query and the reference disagree on {len(disputed)} dataset(s)")
    tests_run = passed + failed
    if failed:
        return _result("FAIL", "sql", tests_run=tests_run, tests_passed=passed, tests_failed=failed, **common,
                       reference_agreement=agreement,
                       failure_reason=f"the answer's query returns the wrong rows on {failed} of {tests_run} datasets")
    if tests_run < 2:
        return _result("UNVERIFIABLE", "sql", tests_run=tests_run, tests_passed=passed, **common,
                       failure_reason="fewer than two usable datasets")
    return _result("PASS", "sql", tests_run=tests_run, tests_passed=passed, **common, reference_agreement=agreement)


# ----------------------------------------------------------------------
# Mathematics
# ----------------------------------------------------------------------
_MATH_PIECE_RE = re.compile(r"^[\s\d\w^*+\-/().,]+$")


_MATH_WORDS = {"sqrt", "pi", "exp", "log", "ln", "sin", "cos", "tan", "oo", "e"}
_UNIT_TAIL_RE = re.compile(r"(?<=[\d)\s])\s*(?:[A-Za-z]{2,}|[A-Za-z]+\^-?\d+|[A-Za-z]+/[A-Za-z]+)(?:\^-?\d+)?\s*$")
_STATED_RE = re.compile(r"\b(?:is|are|equals|gives|=)\s+([^=]+?)\s*$", re.I)


def _first_sentence(text: str) -> str:
    text = (text or "").strip().replace("\\(", "").replace("\\)", "").replace("$", "")
    first = re.split(r"\n|\bWorking\b|\bExplanation\b", text, maxsplit=1)[0]
    # A sentence ends at ". " followed by a capital; a decimal point has no space after it.
    return re.split(r"\.\s+(?=[A-Z])", first, maxsplit=1)[0].strip().rstrip(".")


_REJECTED_RE = re.compile(r"\b(?:instead of|rather than|not|incorrect(?:ly)?|wrong(?:ly)?)\b.*$", re.I)


def _results_in(sentence: str) -> list[str]:
    # "the root x = 2 instead of x = 1 and x = 3": what follows is rejected, not stated.
    # Cut per clause, so "x = 3 is not valid; x = 4" keeps x = 4.
    clauses = [_REJECTED_RE.sub("", c) for c in sentence.split(";")
               if not re.search(r"\b(?:is|are)\s+not\b", c, re.I)]  # "x = 3 is not valid"
    out = []
    for piece in [p for c in clauses for p in re.split(r"\s+(?:or|and|by)\s+", c)]:  # "2 m by 3 m"
        if "=" in piece:
            piece = piece.rsplit("=", 1)[1]
        else:
            m = _STATED_RE.search(piece)
            if m:
                piece = m.group(1)
        piece = piece.strip().rstrip(".")
        for _ in range(3):  # "3.5 square units", "29 mph^-1" - but never "2 pi"
            tail = _UNIT_TAIL_RE.search(piece)
            if not tail or re.sub(r"[^a-z]", "", tail.group(0).lower()) in _MATH_WORDS:
                break
            piece = piece[: tail.start()].strip()
        if not piece or not re.search(r"\d|[a-z]", piece):
            continue
        words = [w for w in re.findall(r"[A-Za-z]{2,}", piece) if w.lower() not in _MATH_WORDS]
        if words or not _MATH_PIECE_RE.match(piece):
            continue
        out.extend(p.strip() for p in piece.split(",") if p.strip())
    return out


def extract_math_answers(answer_key: str) -> list[str]:
    """The result(s) the answer opens with, from its first sentence.

    "x = 3 or x = 4", "f'(x) = 12x^2 - 2", "The coefficient is 6", "19 mph^-1" (units
    are dropped). Anything that still contains words is prose, not a result.
    """
    return _results_in(_first_sentence(answer_key))


def concluding_math_answers(answer_key: str) -> list[str]:
    """The result(s) of the answer's last sentence that states one ("... = 26")."""
    text = (answer_key or "").replace("\\(", "").replace("\\)", "").replace("$", "")
    for sentence in reversed([x for x in re.split(r"\n+|\.\s+(?=[A-Z])", text) if x.strip()]):
        found = _results_in(sentence.strip().rstrip("."))
        if found:
            return found
    return []


def _is_number(values: list[str]) -> bool:
    return bool(values) and all(
        not [w for w in re.findall(r"[A-Za-z]+", v) if w.lower() not in _MATH_WORDS] for v in values)


def validate_math(candidate: Candidate, client=None) -> AnswerValidation:
    opening = extract_math_answers(candidate.answer_key)
    concluding = concluding_math_answers(candidate.answer_key)
    answers = opening or concluding
    if not answers:
        return _result("UNVERIFIABLE", "math", language="SymPy",
                       failure_reason="no stated result could be read from the answer")
    ref = refs.reference("math", candidate.question, client=client)
    if not ref or ref.get("computable") is False or not isinstance(ref.get("program"), str) or not ref["program"].strip():
        return _result("UNVERIFIABLE", "math", language="SymPy",
                       failure_reason="the question could not be turned into an independent calculation")
    started = time.perf_counter()
    run = sandbox.run({"mode": "math", "program": ref["program"], "candidate": answers})
    elapsed = (time.perf_counter() - started) * 1000
    res = run.get("result", {}) if run.get("ok") else {}
    common = dict(language="SymPy", execution_time_ms=round(elapsed, 1))
    if not res or "reference_error" in res:
        return _result("UNVERIFIABLE", "math", **common,
                       failure_reason=f"the independent calculation did not run: {res.get('reference_error') or run.get('error')}")
    if not res.get("candidate"):
        return _result("UNVERIFIABLE", "math", **common, failure_reason="the answer's result could not be parsed as mathematics")
    evidence = [{"input": "computed result", "expected": ", ".join(res.get("reference", [])),
                 "actual": ", ".join(res.get("candidate", [])), "passed": bool(res.get("match"))}]
    # The answer may open with an intermediate result ("C'(x) = 8x + 2") and conclude
    # with the asked-for one ("C'(3) = 26"), or open with a final value its own working
    # contradicts ("19" ... "= 29"). Both stated results are checked.
    other = concluding if opening and concluding and concluding != opening else []
    other_match = None
    if other:
        run2 = sandbox.run({"mode": "math", "program": ref["program"], "candidate": other})
        other_match = bool(run2.get("ok") and run2.get("result", {}).get("match"))
        evidence.append({"input": "concluding result", "expected": ", ".join(res.get("reference", [])),
                         "actual": ", ".join(other), "passed": other_match})
    # Two stated results contradict only when they share no value: "19" vs "29" does,
    # "3" vs "2, 3" is a partial statement, not a contradiction.
    contradictory = (bool(other) and _is_number(opening) and _is_number(other)
                     and not {v.replace(" ", "") for v in opening} & {v.replace(" ", "") for v in other})
    if res.get("match") or other_match:
        if contradictory and not (res.get("match") and other_match):
            return _result("FAIL", "math", tests_run=1, tests_failed=1, **common, evidence=evidence,
                           reference_agreement="independent SymPy calculation",
                           failure_reason=(f"the answer states two different results, {', '.join(opening)} and "
                                           f"{', '.join(other)}; the correct one is {', '.join(res.get('reference', []))}"))
        return _result("PASS", "math", tests_run=1, tests_passed=1, **common, evidence=evidence,
                       reference_agreement="independent SymPy calculation")
    second = refs.reference("math", candidate.question, second_opinion=True, client=client)
    if second and isinstance(second.get("program"), str) and second["program"].strip():
        run2 = sandbox.run({"mode": "math", "program": second["program"], "candidate": res.get("reference", [])})
        res2 = run2.get("result", {}) if run2.get("ok") else {}
        if res2.get("match"):
            return _result("FAIL", "math", tests_run=1, tests_failed=1, **common, evidence=evidence,
                           reference_agreement="two independent calculations agree with each other and not with the answer",
                           failure_reason=(f"the answer gives {', '.join(res['candidate'])} but the correct result is "
                                           f"{', '.join(res.get('reference', []))}"))
        run3 = sandbox.run({"mode": "math", "program": second["program"], "candidate": answers})
        if run3.get("ok") and run3.get("result", {}).get("match"):
            return _result("PASS", "math", tests_run=1, tests_passed=1, **common, evidence=evidence,
                           reference_agreement="a second calculation agreed with the answer; the first was wrong")
    return _result("UNVERIFIABLE", "math", tests_run=1, **common, evidence=evidence,
                   failure_reason="the answer and the independent calculation disagree and a second calculation did not settle it")


# ----------------------------------------------------------------------
# Explanations: the answer's statements, through PS2's evidence
# ----------------------------------------------------------------------
def validate_grounding(candidate: Candidate, reliability: ReliabilityVerification | None) -> AnswerValidation:
    if reliability is None:
        return _result("UNVERIFIABLE", "grounding", failure_reason="PS2 did not run")
    boundary = len(candidate.question)
    status = {e.claim: e.status for e in reliability.evidence}
    claims = [c for c in reliability.claims
              if (c.start or 0) >= boundary and c.claim_type in {"factual", "answer", "citation"}]
    evidence = [{"input": c.text[:160], "expected": "confirmed by the corpus", "actual": status.get(c.text, "-"),
                 "passed": status.get(c.text) == "supported"} for c in claims]
    contradicted = [c for c in claims if status.get(c.text) == "contradicted"] or (
        [c for c in claims if any(x.get("claim_a") == c.text for x in reliability.contradictions)])
    supported = sum(1 for c in claims if status.get(c.text) == "supported")
    common = dict(tests_run=len(claims), tests_passed=supported, evidence=evidence[:12])
    if contradicted:
        return _result("FAIL", "grounding", tests_failed=len(contradicted), **common,
                       failure_reason=f"the answer states something the reference corpus contradicts: \"{contradicted[0].text[:120]}\"")
    if not claims:
        return _result("UNVERIFIABLE", "grounding", **common,
                       failure_reason="the answer makes no statement that can be checked against the reference corpus")
    if supported < len(claims):
        return _result("UNVERIFIABLE", "grounding", **common,
                       failure_reason=f"only {supported} of {len(claims)} statements in the answer are confirmed by the reference corpus")
    return _result("PASS", "grounding", **common, reference_agreement="every statement confirmed by the reference corpus")


# ----------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------
def answer_kind(candidate: Candidate, seed: SeedMetadata) -> str:
    qtype = (candidate.question_type or seed.question_type or "").lower()
    key = candidate.answer_key or ""
    if "coding" in qtype or "program" in qtype:
        if extract_python(key):
            return "python"
        if _SQL_RE.search(key):
            return "sql"
        for language, pattern in _OTHER_LANGUAGES:
            if pattern.search(key):
                return f"other:{language}"
        return "python"
    if candidate.domain == "mathematics" or seed.domain == "mathematics" or "numerical" in qtype:
        return "math"
    return "explanation"


def validate_answer(
    candidate: Candidate, seed: SeedMetadata, reliability: ReliabilityVerification | None, *, client=None
) -> AnswerValidation:
    """The answer-validation result for one candidate. Never raises."""
    started = time.perf_counter()
    kind = answer_kind(candidate, seed)
    premise: PremiseValidation | None = None
    try:
        if kind in {"python", "sql", "math"}:
            ok, detail = sandbox.status()
            if not ok:  # do not spend a model call on a reference nothing can run
                raise SandboxUnavailable(detail)
        # A question that calls its own material wrong is checked first: if the
        # material is in fact correct, the question is defective and its answer is
        # not worth checking (the question is regenerated, not the answer).
        premise = premise_check.check_premise(candidate, kind, client)
        if premise.status == "FALSE":
            result = _result("SKIPPED", "premise",
                             failure_reason=f"the question's premise is false: {premise.reason}")
            result.premise = premise
            return result  # no answer was executed: execution_time_ms stays 0
        if kind == "python":
            result = validate_python(candidate, client)
        elif kind == "sql":
            result = validate_sql(candidate, client)
        elif kind == "math":
            result = validate_math(candidate, client)
        elif kind == "explanation":
            result = validate_grounding(candidate, reliability)
        else:
            result = _result("UNVERIFIABLE", "none", language=kind.split(":", 1)[1],
                             failure_reason=f"answers in {kind.split(':', 1)[1]} cannot be executed in this version")
    except SandboxUnavailable as exc:
        result = _result("UNVERIFIABLE", "execution", failure_reason=f"the execution sandbox is unavailable: {exc}")
        claim = premise_check.premise_claim(candidate.question)
        if premise is None and claim:
            premise = PremiseValidation(status="UNVERIFIABLE", claim=claim,
                                        reason=f"the execution sandbox is unavailable: {exc}")
    except Exception as exc:  # a checker bug must never pass or fail an answer
        logger.exception("answer validation failed")
        result = _result("UNVERIFIABLE", "none", failure_reason=f"answer validation error: {type(exc).__name__}: {exc}"[:200])

    # Recorded only for questions that claim a defect; others carry no premise.
    result.premise = premise if premise is not None and premise.status != "NOT_APPLICABLE" else None
    consistent = question_answer_consistent(candidate, seed)
    result.question_answer_consistent = consistent
    # Executable answers are compared with a reference written from the question, which
    # is the stronger consistency check (an answer to a different problem disagrees with
    # it), and a correct result need not name the concept ("f'(x) = ..." never says
    # "derivative"). For prose and non-executable answers there is no such check, so an
    # answer that never refers to what the question is about does not address it.
    if consistent is False and kind not in {"python", "sql", "math"} and result.status != "PASS":
        contract = seed_contract.get_contract(seed)
        result.status = "FAIL"
        result.failure_reason = (
            "the answer does not address the question: it never refers to "
            + ", ".join(contract.required_elements)
        )
    if result.execution_time_ms == 0.0:
        elapsed = (time.perf_counter() - started) * 1000
        # The premise check is timed separately (premise.execution_time_ms).
        premise_ms = premise.execution_time_ms if premise is not None else 0.0
        result.execution_time_ms = round(max(elapsed - premise_ms, 0.0), 1)
    return result


def skipped(reason: str) -> AnswerValidation:
    return _result("SKIPPED", "none", failure_reason=reason)
