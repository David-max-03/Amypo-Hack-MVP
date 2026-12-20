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
from . import input_format
from . import premise as premise_check
from . import reference as refs
from . import requirements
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


def fit_arguments(item: Any, params: list[str], linked: bool, heads: list[int] | None = None) -> list:
    """One reference input as an argument list for `params`.

    A model asked for argument arrays often writes the bare value instead ([1, 2, 3]
    for a single list argument), and a linked list as a plain list. Both readings are
    applied identically to the answer and the reference, so a misreading can only
    make an input unusable, never make a wrong answer pass. `heads` are the positions of
    the linked-list arguments (default: parameters named like a list head).
    """
    def head(i: int) -> bool:
        return i in heads if heads is not None else i < len(params) and bool(_LIST_HEAD_PARAM.match(params[i]))

    args = item if isinstance(item, list) else [item]
    if len(params) == 1 and isinstance(item, list) and len(item) != 1:
        args = [item]
    # [5] for a list-head parameter is the one-node list, not the number 5.
    # [None] stays one argument None - the empty list - never a node holding None.
    if (len(params) == 1 and linked and isinstance(item, list) and head(0)
            and all(not isinstance(x, (list, dict)) for x in item) and item != [None]):
        args = [item]
    if params and len(args) > len(params):
        # Never pass values for parameters the caller is not meant to set.
        args = args[: len(params)]
    if linked:
        args = [
            {"linked_list": a} if isinstance(a, list) and i < len(params) and head(i)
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


_ARROW = re.compile(r"\s*(?:->|→)\s*")


def _listed_value(text: str, linked: bool) -> tuple[bool, Any]:
    """A listed test's input or output as a Python value. For a linked-list question the
    common notations are read too: "1 -> 2 -> 3 -> None" and one value per line."""
    ok, value = _literal(text)
    if ok or not linked:
        return ok, value
    raw = (text or "").strip()
    if "->" in raw or "→" in raw:
        parts = [p for p in _ARROW.split(raw) if p.strip()]
    elif "\n" in raw:
        parts = [p.strip() for p in raw.splitlines() if p.strip()]
    else:
        return False, None
    if parts and parts[-1].strip().lower() in {"none", "null", "nil"}:
        parts = parts[:-1]
    if not parts:
        return False, None
    return True, [v if ok_v else p.strip() for p in parts for ok_v, v in [_literal(p)]]


def _supplied_cases(candidate: Candidate, linked: bool = False) -> tuple[list[tuple[list, Any]], list[str]]:
    """The generator's own test cases: those readable as Python values, and - so that none
    disappears without a trace - a description of each one that is not."""
    out, unreadable = [], []
    for tc in candidate.test_cases:
        ok_in, value = _listed_value(tc.input, linked)
        ok_out, expected = _listed_value(tc.expected_output, linked)
        if not (ok_in and ok_out):
            unreadable.append(f"input {tc.input[:60]!r} -> expected {tc.expected_output[:60]!r}")
            continue
        args = list(value) if isinstance(value, tuple) else [value]
        out.append((args, expected))
    return out, unreadable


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


def _canon(value: Any) -> Any:
    """One form for a linked list, however a side wrote it: a node chain
    ({"__linked_list__": [...]}) or the input encoding ({"linked_list": [...]}) - which a
    reference sometimes returns as its output - with an empty list written as None."""
    if isinstance(value, dict) and len(value) == 1 and "linked_list" in value:
        items = value["linked_list"]
        return {"__linked_list__": items} if items else None
    return value


def _expected_matches(expected: Any, actual: Any, *, unordered: bool) -> bool:
    """Does a listed expected output equal what the code returned?"""
    actual, expected = _canon(actual), _canon(expected)
    if isinstance(expected, dict) and "__linked_list__" in expected:
        expected = expected["__linked_list__"]
    linked_out = isinstance(actual, dict) and "__linked_list__" in actual
    if linked_out:
        actual = actual["__linked_list__"]
        # A one-node list listed as its bare value ("10" for the list 10): the input
        # side reads it the same way (fit_arguments), so the output side must too. Only
        # for a one-node output - a bare value against a longer list is ambiguous and is
        # never judged here (see _ambiguous_listed).
        if expected is not None and not isinstance(expected, (list, tuple, dict)) and len(actual) == 1:
            expected = [expected]
        # A linked list's order IS its content: never compare it as an unordered collection.
        unordered = False
    want = _norm(list(expected) if isinstance(expected, tuple) else expected)
    if want == actual or (actual is None and want == []):
        return True
    if unordered and isinstance(want, list) and isinstance(actual, list) and len(want) == len(actual):
        key = lambda x: json.dumps(x, sort_keys=True)  # noqa: E731
        return sorted(want, key=key) == sorted(actual, key=key)
    return False


def _ambiguous_listed(expected: Any, actual: Any) -> str | None:
    """Why a listed expected output cannot be judged against what the code returned, or
    None. A bare value listed for a linked list of several nodes ("1 -> 2 -> 3" -> "3")
    may mean the head's value or something else entirely: it is neither right nor wrong."""
    actual, expected = _canon(actual), _canon(expected)
    if (isinstance(actual, dict) and "__linked_list__" in actual and len(actual["__linked_list__"]) != 1
            and expected is not None and not isinstance(expected, (list, tuple, dict))):
        return (f"the listed output is a single value ({json.dumps(expected, default=str)[:40]}) but the code "
                f"returns a linked list of {len(actual['__linked_list__'])} nodes, so what it describes is ambiguous")
    return None


def _malformed_linked(args: list, params: list[str], heads: list[int] | None = None) -> str | None:
    """Why an input is not a valid linked list for a list-head parameter, or None. Valid:
    None or {"linked_list": None / [] / [values...]} - the empty list in every spelling,
    and any node values, including multi-field ones (["Task1", "2023-10-01"]). Anything
    else - a bare {}, a hand-built {"val": ..., "next": ...}, or a raw list the reader
    could not turn into nodes - is a malformed reference input: it says nothing about
    the answer."""
    for i, a in enumerate(args):
        is_head = i in heads if heads is not None else i < len(params) and _LIST_HEAD_PARAM.match(params[i])
        if i >= len(params) or not is_head or a is None:
            continue
        if isinstance(a, dict) and set(a) == {"linked_list"} and (a["linked_list"] is None
                                                                   or isinstance(a["linked_list"], list)):
            continue
        return f"argument {params[i]!r} is not a valid linked list: {json.dumps(a, default=str)[:80]}"
    return None


def _malformed_input(args: list, params: list[str], fmt: input_format.InputFormat, heads: list[int]) -> str | None:
    """Why an input breaks the format the QUESTION defines, or None."""
    if fmt.linked:
        return _malformed_linked(args, params, heads)
    if fmt.kind == "plain":
        for i, a in enumerate(args):
            if isinstance(a, dict) and "linked_list" in a:
                return (f"argument {params[i] if i < len(params) else i!r} is written as a linked list, but the "
                        f"question's lists are plain Python lists")
    return None


# Following a node's link: how an answer shows it works on nodes, not on a Python list.
_POINTER_USE = re.compile(r"\.(?:next|next_node|nxt|link)\b")


def _treats_as_list(code: str, param: str) -> bool:
    """Positive evidence that the answer uses the argument `param` as a Python list
    (iterates, indexes, measures or mutates it like one). Silence is not evidence."""
    p = re.escape(param)
    return bool(re.search(
        rf"\bfor\s+\w+(?:\s*,\s*\w+)?\s+in\s+(?:enumerate\(\s*)?{p}\b|\b{p}\s*\[|\blen\(\s*{p}\s*\)"
        rf"|\b{p}\.(?:append|pop|insert|extend|reverse|sort|index|count|copy)\("
        rf"|\b(?:reversed|sorted|list|sum|max|min|enumerate)\(\s*{p}\s*[,)]", code))


def _list_heads(fmt: input_format.InputFormat, params: list[str]) -> list[int] | None:
    """The positions of the linked-list arguments, from the function's parameter names (the
    call contract); None when it is unclear which argument the question's list is."""
    if not fmt.linked:
        return []
    if len(params) == 1:
        return [0]
    named = [i for i, p in enumerate(params) if _LIST_HEAD_PARAM.match(p)]
    return named or None


def _same(a: dict, b: dict, *, unordered: bool) -> bool:
    a, b = {**a, "value": _canon(a.get("value"))}, {**b, "value": _canon(b.get("value"))}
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


def validate_python(candidate: Candidate, client=None, *, strict: bool = False, contract=None) -> AnswerValidation:
    """`strict` compares lists in order: used when a PASS must prove the code exactly
    matches the reference (a premise check), never to relax an answer check. `contract` is
    the seed contract: with the question, it decides the input representation."""
    code = extract_python(candidate.answer_key)
    if not code:
        return _result("FAIL", "execution", language="Python",
                       failure_reason="the answer contains no Python code that parses")
    entry = choose_entry(code, candidate.question)
    if entry is None:
        return _result("UNVERIFIABLE", "execution", language="Python",
                       failure_reason="no function or class to call was found in the answer")
    name, signature, ops = entry

    params = [] if ops else _parameters(code, name)
    # The input representation comes from the QUESTION (and the seed contract), never from
    # the answer's code: the answer cannot choose the format it is checked against.
    fmt = input_format.InputFormat("none") if ops else input_format.resolve(candidate.question, contract)
    if fmt.kind == "ambiguous":
        return _result("UNVERIFIABLE", "execution", language="Python",
                       failure_reason=f"the question states contradictory input representations ({fmt.because}), "
                                      f"so the answer was not checked")
    heads = _list_heads(fmt, params)
    if heads is None:
        return _result("UNVERIFIABLE", "execution", language="Python",
                       failure_reason=f"it is unclear which of the arguments {params} is the question's linked list")
    linked = fmt.linked
    rules = None if ops else input_format.instruction(fmt, [params[i] for i in heads])
    shown_format = f"; input format: {fmt.describe()}" if fmt.kind != "none" else ""
    # Read from the answer only to compare with the question's format, never to set it -
    # and only on positive evidence: an answer that ignores its argument is not a mismatch.
    # The node class the question defines (if any) reaches both sides' execution.
    contract = input_format.node_contract(candidate.question)
    walks = bool(_POINTER_USE.search(code)) or bool(contract and re.search(rf"\.{contract.pointer}\b", code))
    as_list = any(_treats_as_list(code, params[i]) for i in heads)
    mismatch = (fmt.linked and as_list and not walks) or (fmt.kind == "plain" and walks)
    getters = pure_getters(code, name) if ops else []
    supplied, unreadable = ([], []) if ops else _supplied_cases(candidate, linked)
    unusable: list[str] = []
    kept = []
    for args, expected in supplied:
        fitted = fit_arguments(args, params, linked, heads)
        why = _malformed_input(fitted, params, fmt, heads)
        if why:
            unusable.append(f"the listed test's input does not match the question's input format ({why})")
        else:
            kept.append((args, expected))
    supplied = kept
    listed = [{"args": fit_arguments(args, params, linked, heads)} for args, _ in supplied]

    # A reference that is missing, does not load or cannot run its own inputs says nothing
    # about the answer, so a fresh one replaces it. Only the reference's OWN results decide
    # this - never the answer's outputs, never whether the two agree - so a replacement
    # cannot steer the verdict.
    discarded: list[str] = []
    chosen, qualified, added = None, False, ""
    for attempt in range(max(1, settings.reference_max_attempts)):
        ref = refs.reference("python", candidate.question, signature=signature, ops=ops, attempt=attempt,
                             input_rules=rules, client=client)
        if not ref or not isinstance(ref.get("reference_code"), str) or not isinstance(ref.get("inputs"), list):
            discarded.append("no reference was produced")
            continue
        own, malformed = _reference_cases(ref, params, linked, ops, getters, fmt, heads)
        # Added after the reference's own inputs (which alone qualify the reference) and
        # before the listed tests; derived from the question and those inputs only.
        extra, extra_why = augmented_cases(ref, candidate.question, params, ops, getters, fmt, own)
        started = time.perf_counter()
        job = {"mode": "python", "entry": name, "candidate": code,
               "reference": ref["reference_code"], "cases": own + extra + listed}
        if contract is not None:
            job["contract"] = contract.job()
        run = sandbox.run(job)
        elapsed = (time.perf_counter() - started) * 1000
        if not run.get("ok"):
            return _result("UNVERIFIABLE", "execution", language="Python", execution_time_ms=round(elapsed, 1),
                           failure_reason=f"the sandbox could not run the check: {run.get('error')}")
        cand, refr = run["result"].get("candidate", {}), run["result"].get("reference", {})
        if "contract_conflict" in cand:
            # A different node representation from the question's class: never a FAIL, nor a PASS.
            return _result("UNVERIFIABLE", "execution", language="Python", execution_time_ms=round(elapsed, 1),
                           failure_reason=(f"the answer {cand['contract_conflict']} the question defines; with the "
                                           f"representations differing, the answer is neither passed nor failed"))
        if "load_error" in cand and not mismatch:
            undefined = _UNDEFINED.search(cand["load_error"])
            if undefined and contract is None and _question_class(candidate.question, undefined.group(1)):
                # A class only the question defines, which could not be read from it: the
                # answer may rely on it legitimately, so its absence is not the answer's error.
                return _result("UNVERIFIABLE", "execution", language="Python", execution_time_ms=round(elapsed, 1),
                               failure_reason=(f"the answer uses `{undefined.group(1)}`, a class the question defines "
                                               f"but whose definition could not be read from the question"))
            return _result("FAIL", "execution", language="Python", execution_failures=1,
                           execution_time_ms=round(elapsed, 1),
                           failure_reason=f"the answer's code does not run: {cand['load_error']}")
        ran, why = _reference_problem(refr, len(own), len(malformed))
        if chosen is None or ran > chosen[0] or why is None:
            chosen = (ran, own + extra, malformed, cand, refr, elapsed)
            added = (f"; {len(extra)} input(s) added - {extra_why}" if extra else "")
        if why is None:
            qualified = True
            break
        discarded.append(why)
    tried = _tried_note(discarded, qualified)
    shown_format += added
    if mismatch:
        # The answer works on a different representation from the one the question defines.
        # The question's format may itself be misread, so this is never a FAIL - nor a PASS.
        uses = "plain Python lists" if fmt.linked else "linked-list nodes"
        return _result("UNVERIFIABLE", "execution", language="Python",
                       reference_agreement=(("independent reference" if chosen else "no reference") + tried
                                            + shown_format),
                       failure_reason=f"the answer works on {uses}, but the question defines {fmt.describe()}; "
                                      f"with the representations differing, the answer is neither passed nor failed")
    if chosen is None:
        return _result("UNVERIFIABLE", "execution", language="Python",
                       failure_reason="no independent reference could be produced for this question" + tried)
    _ran, cases, malformed, cand, refr, elapsed = chosen
    first_supplied = len(cases)
    cases = cases + listed
    if "load_error" in refr or "results" not in refr:
        return _result("UNVERIFIABLE", "execution", language="Python", execution_time_ms=round(elapsed, 1),
                       failure_reason="the independent reference did not run, so there is nothing to compare with"
                       + tried)
    if "results" not in cand:
        # The reference finished on these inputs and the answer's process did not
        # (killed for time, memory or CPU): the answer does not work on them.
        return _result("FAIL", "execution", language="Python", tests_run=len(cases), tests_failed=len(cases),
                       execution_failures=1, timeouts=len(cases) if cand.get("timeout") else 0,
                       execution_time_ms=round(elapsed, 1),
                       failure_reason=f"the answer's code was stopped before finishing: {cand.get('error', 'no output')}")
    if not ops and qualified:
        # Requirements the question states explicitly are checked on the answer's own
        # behaviour - no reference can confirm or overrule what the answer itself did. Only
        # on the inputs of a qualified reference: an unusable one proposes nothing.
        broken = _requirement_failure(requirements.read(candidate.question), cases[:first_supplied],
                                      cand["results"], refr["results"], elapsed, tried + shown_format)
        if broken is not None:
            result, judged = broken
            # Every input still leaves one evidence row (none disappears without a trace).
            rows = []
            for case, why in malformed:
                reason = f"malformed reference input, not run: {why}"
                rows.append({"input": _show(case), "expected": None, "actual": None, "passed": False,
                             "status": "excluded", "reason": reason, "note": f"not compared: {reason}"})
            for i in range(first_supplied):
                if i not in judged:
                    reason = (_exclusion(cand["results"][i], refr["results"][i])
                              or f"the answer did not run on this input: {cand['results'][i].get('error', 'no result')}")
                    rows.append(_row(cases[i], refr["results"][i], cand["results"][i], "excluded", reason))
            _listed_not_judged(rows, supplied, unreadable + unusable, cases, first_supplied, cand,
                               "the answer breaks an explicit requirement, so its listed tests were not judged")
            result.evidence = result.evidence + rows
            return result

    unordered = not strict and not _ORDER_WORDS.search(candidate.question) and not ops
    void = void_methods(cases, cand["results"]) if ops else set()
    cuts = {i: _raised_at(r) for i, r in enumerate(refr["results"]) if r.get("ok")} if ops else {}
    # Every reference input and every listed test leaves exactly one evidence row - passed,
    # failed, excluded or not_checked - so no input can disappear without a trace.
    evidence, disputed, excluded = [], [], []
    rows: dict[int, dict] = {}
    for case, why in malformed:
        reason = f"malformed reference input, not run: {why}"
        excluded.append(reason)
        evidence.append({"input": _show(case), "expected": None, "actual": None, "passed": False,
                         "status": "excluded", "reason": reason, "note": f"not compared: {reason}"})
    passed = failed = errors = timeouts = 0
    for i, case in enumerate(cases[:first_supplied]):
        c, r = cand["results"][i], refr["results"][i]
        reason = _exclusion(c, r)
        if reason is None and ops:
            c, r = _ops_view(case, c, void, cuts.get(i)), _ops_view(case, r, void, cuts.get(i))
            if c.get("ok") and not c["value"]:
                reason = "nothing observable left to compare on this sequence"
            else:
                cand["results"][i], refr["results"][i] = c, r
        if reason is not None:
            excluded.append(reason)
            evidence.append(_row(case, r, c, "excluded", reason))
            continue
        if c.get("timeout"):
            timeouts += 1
        if c.get("ok") and _same(c, r, unordered=unordered):
            passed += 1
            evidence.append(_row(case, r, c, "passed"))
        else:
            errors += 0 if c.get("ok") else 1
            disputed.append(i)
            rows[i] = _row(case, r, c, "failed")
            evidence.append(rows[i])

    agreement = "independent reference" + tried + shown_format
    if disputed:
        verdict = _tie_break_python(candidate, name, signature, ops, cases[:first_supplied], disputed, cand, refr,
                                    unordered, client, void, cuts, rules=rules)
        agreement = verdict["note"] + tried + shown_format
        for i, shown in verdict.get("second", {}).items():
            rows[i]["second_reference"] = shown      # the disagreement is kept, output by output
        for i, shown in verdict.get("third", {}).items():
            rows[i]["third_reference"] = shown
        if verdict["answer_wrong"]:
            failed = len(disputed)
        else:
            # Another reference (second or third) can only CONFIRM a FAIL, never upgrade an
            # answer to PASS. The references and the answer often come from the same model and
            # can share a bug (a second reference with the answer's own stack bug once PASSed a
            # wrong answer), so a reference that sides with the answer settles nothing.
            split = verdict["answer_right"]
            voted = "second" in verdict
            for i in disputed:
                why = ("the references are split on this input: the first contradicts the answer, another "
                       "agrees with it" if split else
                       f"the two references disagree with each other on this input ({agreement})" if voted else
                       f"no usable second reference could settle this input ({agreement})")
                rows[i].update(passed=False, status="excluded", reason=why, note=f"not compared: {why}")
            usable = passed + len(disputed)
            _listed_not_judged(evidence, supplied, unreadable + unusable, cases, first_supplied, cand,
                               "the answer could not be verified, so its listed tests were not judged")
            reason = (f"the first reference contradicts the answer on {len(disputed)} of {usable} inputs and another "
                      f"reference agrees with the answer; with the references split, the answer is not passed"
                      if split else
                      f"the answer and the independent reference disagree on {len(disputed)} of {usable} inputs "
                      f"and the other references did not settle it")
            return _result("UNVERIFIABLE", "execution", language="Python", tests_run=usable, tests_passed=passed,
                           tests_failed=0, execution_failures=errors, timeouts=timeouts,
                           execution_time_ms=round(elapsed, 1), reference_agreement=agreement,
                           failure_reason=reason + _excluded_note(excluded) + tried, evidence=evidence)

    tests_run = passed + failed
    # The generator's listed test cases: are their expected outputs what the code does?
    checked = wrong = 0
    for k, (_args, expected) in enumerate(supplied):
        case = cases[first_supplied + k]
        c = cand["results"][first_supplied + k]
        r = refr["results"][first_supplied + k]
        shown = json.dumps(_norm(expected), default=str)[:160]
        why = _exclusion(c, r)
        if why is None and not (c.get("ok") and _same(c, r, unordered=unordered)):
            why = ("the answer and the reference disagree on this input, so its listed output was not judged"
                   if c.get("ok") else f"the answer did not run on this input: {c.get('error', 'no result')}")
        if why is not None:
            evidence.append({"input": _show(case), "expected": shown, "actual": _brief(c), "passed": False,
                             "status": "not_checked", "reason": why, "note": f"listed test not checked: {why}"})
            continue
        actual = c.get("value")
        if actual is None and c.get("args_after"):  # an in-place answer: its result is the argument
            actual = c["args_after"][0]
        ambiguous = _ambiguous_listed(expected, actual)
        if ambiguous:
            evidence.append({"input": _show(case), "expected": shown, "actual": _brief(c), "passed": False,
                             "status": "not_checked", "reason": ambiguous, "note": f"listed test not checked: {ambiguous}"})
            continue
        checked += 1
        if _expected_matches(expected, actual, unordered=unordered):
            evidence.append({"input": _show(case), "expected": shown, "actual": _brief(c), "passed": True,
                             "status": "passed", "note": "a listed test case: its expected output is right"})
        else:
            wrong += 1
            evidence.append({"input": _show(case), "expected": shown, "actual": _brief(c), "passed": False,
                             "status": "failed", "note": "a listed test case's expected output is wrong"})
    for text in unreadable:
        why = f"the listed test could not be read as values ({text})"
        evidence.append({"input": text, "expected": None, "actual": None, "passed": False,
                         "status": "not_checked", "reason": why, "note": f"listed test not checked: {why}"})
    for why in unusable:
        evidence.append({"input": None, "expected": None, "actual": None, "passed": False,
                         "status": "not_checked", "reason": why, "note": f"listed test not checked: {why}"})

    common = dict(language="Python", tests_run=tests_run, tests_passed=passed, tests_failed=failed,
                  execution_failures=errors, timeouts=timeouts, execution_time_ms=round(elapsed, 1),
                  reference_agreement=agreement, supplied_test_cases_checked=checked,
                  supplied_test_cases_wrong=wrong, evidence=evidence)
    if failed:
        return _result("FAIL", "execution", **common, failure_reason=_fail_reason(failed, tests_run, cand, disputed))
    if tests_run < settings.answer_min_tests:
        return _result("UNVERIFIABLE", "execution", **common,
                       failure_reason=(f"only {tests_run} usable test input(s); at least {settings.answer_min_tests} "
                                       f"are needed" + _excluded_note(excluded) + tried))
    if wrong:
        return _result("FAIL", "execution", **common,
                       failure_reason=f"{wrong} of {checked} listed test cases have a wrong expected output")
    return _result("PASS", "execution", **common)


def _requirement_failure(req: requirements.Requirements, cases: list[dict], cand_results: list[dict],
                         ref_results: list[dict], elapsed: float,
                         note: str) -> tuple[AnswerValidation, set[int]] | None:
    """A FAIL when the answer's own behaviour breaks a requirement the question states
    explicitly (see requirements.py), with the inputs it was judged on; or None. Judged only
    on inputs the reference ran on and the answer ran on; with none, nothing is checked."""
    if not (req.preserve_inputs or req.must_return):
        return None
    qualified = [i for i, case in enumerate(cases)
                 if i < len(cand_results) and i < len(ref_results)
                 and ref_results[i].get("ok") and not ref_results[i].get("build_error")
                 and cand_results[i].get("ok") and not cand_results[i].get("build_error")]
    if not qualified:
        return None
    common = dict(language="Python", execution_time_ms=round(elapsed, 1),
                  reference_agreement="checked on the answer's own behaviour" + note)

    if req.preserve_inputs:
        seen = [i for i in qualified if "args_before" in cand_results[i]]
        changed = [i for i in seen if cand_results[i]["args_before"] != cand_results[i].get("args_after")]
        if changed:
            evidence = []
            for i in seen:
                c = cand_results[i]
                kept = i not in changed
                evidence.append({
                    "input": _show(cases[i]),
                    "expected": "argument unchanged: " + json.dumps(c["args_before"], default=str)[:140],
                    "actual": "argument afterwards: " + json.dumps(c.get("args_after"), default=str)[:140],
                    "passed": kept, "status": "passed" if kept else "failed",
                    "note": ("the answer left its input unchanged" if kept
                             else "the answer modified its input, which the question forbids")})
            return _result("FAIL", "execution", tests_run=len(seen), tests_passed=len(seen) - len(changed),
                           tests_failed=len(changed), evidence=evidence, **common,
                           failure_reason=(f"the question requires the input to stay unchanged; the answer modified "
                                           f"it on {len(changed)} of {len(seen)} inputs (question: {req.evidence})")
                           ), set(seen)

    if req.must_return:
        returned_nothing = all(_canon(cand_results[i].get("value")) is None for i in qualified)
        expected_value = any(_canon(ref_results[i].get("value")) is not None for i in qualified)
        if returned_nothing and expected_value:
            evidence = [_row(cases[i], ref_results[i], cand_results[i],
                             "failed" if _canon(ref_results[i].get("value")) is not None else "passed")
                        for i in qualified]
            failed = sum(1 for e in evidence if e["status"] == "failed")
            return _result("FAIL", "execution", tests_run=len(qualified), tests_passed=len(qualified) - failed,
                           tests_failed=failed, evidence=evidence, **common,
                           failure_reason=(f"the question requires the result to be returned; the answer returns "
                                           f"nothing (question: {req.evidence})")), set(qualified)
    return None


_HARNESS_NODE_ERROR = re.compile(r"^AttributeError: 'ListNode' object has no attribute ")


def _exclusion(c: dict, r: dict) -> str | None:
    """Why an input cannot be used to judge the answer, or None if it can. A reference
    that cannot run, or an input the harness cannot build, says nothing about the answer."""
    if r.get("build_error"):
        return f"the input could not be built for the reference: {r['build_error']}"
    if not r.get("ok"):
        return f"the reference could not run on this input: {r.get('error', 'no result')}"
    if c.get("build_error"):
        return f"the input could not be built for the answer: {c['build_error']}"
    if not c.get("ok") and c.get("node_source") == "harness" and _HARNESS_NODE_ERROR.match(c.get("error") or ""):
        # The answer got the harness's stand-in ListNode (the question defines no node class
        # and the answer none of its own) and looks for another field: an input-construction
        # mismatch, not the answer's failure.
        return (f"the answer expects node fields the question does not define "
                f"({c['error'][:120]})")
    return None


def _question_class(question: str, name: str) -> bool:
    """Does the question present `name` as a class?"""
    n = re.escape(name)
    return bool(re.search(rf"\bclass\s+`?{n}\b|`?\b{n}`?\s+class\b", question or ""))


def _reference_cases(ref: dict, params: list[str], linked: bool, ops: bool, getters: list[str],
                     fmt: input_format.InputFormat | None = None,
                     heads: list[int] | None = None) -> tuple[list[dict], list[tuple[dict, str]]]:
    """The reference's own inputs as sandbox cases, and those that are malformed (validated
    BEFORE execution: never run, never counted against the answer)."""
    cases: list[dict] = []
    malformed: list[tuple[dict, str]] = []
    for item in unflatten(ref["inputs"], len(params))[:12]:
        if ops:
            if isinstance(item, dict) and isinstance(item.get("ops"), list) and isinstance(item.get("args"), list) \
                    and len(item["ops"]) == len(item["args"]) and item["ops"]:
                cases.append(observe(
                    {"ops": item["ops"], "args": [a if isinstance(a, list) else [a] for a in item["args"]]}, getters))
        else:
            fitted = fit_arguments(item, params, linked, heads)
            why = (_malformed_input(fitted, params, fmt, heads or []) if fmt is not None
                   else _malformed_linked(fitted, params) if linked else None)
            if why:
                malformed.append(({"args": fitted}, why))
            else:
                cases.append({"args": fitted})
    return cases, malformed


# ----------------------------------------------------------------------
# Augmented inputs (E1.3 S6 P1-1: input coverage)
# ----------------------------------------------------------------------
# A reference model chooses few, non-adversarial inputs: a prime test checked on 29, 30, 2,
# 1, 97, 100, 23, 24 never meets a prime square, and a min-stack checked on sequences that
# never push the current minimum twice never meets a duplicate minimum. A few more inputs
# are therefore derived DETERMINISTICALLY from the question and from the reference's own
# inputs - never from the answer. They are qualified exactly like the reference's inputs:
# an input the reference cannot run is excluded, never counted against the answer; they do
# not count towards qualifying the reference; and a disagreement on one is settled by the
# usual tie-break (a FAIL still needs two references that agree with each other and not
# with the answer). They can only add inputs to compare on, never relax a comparison.
_NUM = r"[-−]?\d+"
_RANGE_RES = (
    # "between 2 and 100, inclusive" (bounds included only when the question says so)
    (re.compile(rf"\bbetween\s+({_NUM})\s+and\s+({_NUM})\b(?P<inc>\s*,?\s*\(?\s*(?:both\s+)?inclusive\b)?", re.I),
     None),
    # "from 1 to 50 (inclusive)"
    (re.compile(rf"\bfrom\s+({_NUM})\s+to\s+({_NUM})\b(?P<inc>\s*,?\s*\(?\s*(?:both\s+)?inclusive\b)?", re.I), None),
    # "1 <= n <= 100", "1 ≤ n ≤ 100"
    (re.compile(rf"({_NUM})\s*(?:<=|≤)\s*[A-Za-z_]\w*\s*(?:<=|≤)\s*({_NUM})"), True),
    # "in the range [1, 100]"
    (re.compile(rf"\brange\s*(?:of\s*)?\[\s*({_NUM})\s*,\s*({_NUM})\s*\]", re.I), True),
)
_MAX_RANGE_SPAN = 10_000
_MAX_AUGMENTED_VALUES = 16
_MAX_AUGMENTED_SEQUENCES = 6
# Stack / queue insertions: a duplicate is always a valid element of a stack or a queue.
_INSERT_OPS = {"push", "pushback", "pushfront", "enqueue", "append", "appendleft", "offer"}
_CONTAINER_WORDS = re.compile(r"\b(?:stack|stacks|queue|queues|deque)\b", re.I)
_NO_DUPLICATES = re.compile(r"\b(?:unique|distinct)\b|\bno\s+duplicates?\b|\bwithout\s+duplicates?\b"
                            r"|\bduplicates?\s+(?:are|is|will)\s+(?:not|never)\b|\bnever\s+(?:contain|have)s?\s+duplicates?",
                            re.I)


def _int(text: str) -> int:
    return int(text.replace("−", "-"))


def stated_int_range(question: str) -> tuple[int, int, bool] | None:
    """The one integer range the question states for its input - (low, high, bounds
    included) - or None when it states none, several different ones, or one too wide to be
    a small domain. Bounds count as allowed inputs only when the question says so
    ("inclusive", "<=", "[a, b]"); otherwise only values strictly inside are used."""
    found: dict[tuple[int, int], bool] = {}
    for pattern, inclusive in _RANGE_RES:
        for m in pattern.finditer(question or ""):
            lo, hi = _int(m.group(1)), _int(m.group(2))
            inc = inclusive if inclusive is not None else bool(m.group("inc"))
            found[(lo, hi)] = found.get((lo, hi), False) or inc
    if len(found) != 1:
        return None
    (lo, hi), inc = next(iter(found.items()))
    if not 0 < hi - lo <= _MAX_RANGE_SPAN:
        return None
    return lo, hi, inc


def _plain_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _range_values(question: str, params: list[str], own: list[dict]) -> tuple[list[int], str]:
    """Boundary values and perfect squares of the question's stated integer range, for an
    entry point taking one integer, when every input the reference chose is one integer and
    at least one lies inside the range (so the range is the input's domain)."""
    stated = stated_int_range(question)
    if stated is None or len(params) != 1 or not own:
        return [], ""
    args = [c.get("args") for c in own]
    if not all(isinstance(a, list) and len(a) == 1 and _plain_int(a[0]) for a in args):
        return [], ""
    lo, hi, inc = stated
    first, last = (lo, hi) if inc else (lo + 1, hi - 1)
    if first > last or not any(first <= a[0] <= last for a in args):
        return [], ""
    values = [first, first + 1, last - 1, last]
    k = 2
    while k * k <= last and len(values) < 4 + 10:
        if k * k >= first:
            values.append(k * k)  # the edge of every square-root bound (prime tests, isqrt ...)
        k += 1
    used = {a[0] for a in args}
    out = sorted({v for v in values if first <= v <= last and v not in used})[:_MAX_AUGMENTED_VALUES]
    span = f"{lo}..{hi}" + (" inclusive" if inc else " (bounds excluded)")
    return out, f"boundaries and perfect squares of the question's stated range {span}"


def _duplicate_extremes(item: dict) -> dict | None:
    """The reference's own operation sequence with every insertion of a new running minimum
    or maximum value done twice (push(3); push(1) -> push(3); push(3); push(1); push(1)).
    Every later call stays valid: the object only holds more elements. None when nothing
    changes."""
    ops, args = [item["ops"][0]], [item["args"][0]]
    low = high = None
    changed = False
    for op, a in zip(item["ops"][1:], item["args"][1:]):
        ops.append(op)
        args.append(a)
        if not (isinstance(op, str) and op.lower().replace("_", "") in _INSERT_OPS and len(a) == 1):
            continue
        v = a[0]
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            continue
        if low is None or v <= low or v >= high:
            ops.append(op)
            args.append(list(a))
            changed = True
        low = v if low is None else min(low, v)
        high = v if high is None else max(high, v)
    return {"ops": ops, "args": args} if changed else None


def augmented_cases(ref: dict, question: str, params: list[str], ops: bool, getters: list[str],
                    fmt: input_format.InputFormat | None, own: list[dict]) -> tuple[list[dict], str]:
    """Extra sandbox cases derived from the question and the reference's OWN inputs (the
    answer plays no part), and a description of where they come from ("" when none)."""
    if ops:
        if not _CONTAINER_WORDS.search(question or "") or _NO_DUPLICATES.search(question or ""):
            return [], ""
        seen = {json.dumps(c, sort_keys=True) for c in own}
        extra = []
        for item in ref.get("inputs") or []:
            if not (isinstance(item, dict) and isinstance(item.get("ops"), list) and isinstance(item.get("args"), list)
                    and len(item["ops"]) == len(item["args"]) and item["ops"]):
                continue
            variant = _duplicate_extremes(
                {"ops": item["ops"], "args": [a if isinstance(a, list) else [a] for a in item["args"]]})
            if variant is None:
                continue
            case = observe(variant, getters)
            key = json.dumps(case, sort_keys=True)
            if key not in seen:
                seen.add(key)
                extra.append(case)
            if len(extra) >= _MAX_AUGMENTED_SEQUENCES:
                break
        return extra, ("the reference's own sequences with each new minimum or maximum pushed twice" if extra else "")
    if fmt is None or fmt.linked:
        return [], ""
    values, why = _range_values(question, params, own)
    return [{"args": [v]} for v in values], why


def _reference_problem(refr: dict, own: int, malformed: int) -> tuple[int, str | None]:
    """How many of its own inputs the reference ran on, and why it cannot be used (None if
    it can). Reads the reference's results ONLY: the answer plays no part."""
    if "load_error" in refr:
        return 0, f"the reference does not load ({str(refr['load_error'])[:120]})"
    if "contract_conflict" in refr:
        return 0, f"the reference {str(refr['contract_conflict'])[:120]} the question defines"
    if "results" not in refr:
        return 0, f"the reference did not run ({str(refr.get('error', 'no output'))[:120]})"
    results = refr["results"][:own]
    ran = sum(1 for r in results if r.get("ok") and not r.get("build_error"))
    if ran >= settings.answer_min_tests:
        return ran, None
    errors = [r.get("build_error") or r.get("error") for r in results if not r.get("ok") or r.get("build_error")]
    detail = f": {str(errors[0])[:120]}" if errors else (" (its other inputs are malformed)" if malformed else "")
    return ran, f"the reference runs on only {ran} of its {own + malformed} input(s){detail}"


def _tried_note(discarded: list[str], qualified: bool, what: str = "reference") -> str:
    """Records the references thrown away, so a replacement is never silent."""
    if not discarded:
        return ""
    if qualified:
        return f"; {len(discarded)} unusable {what}(s) replaced first - {discarded[0]}"
    return f"; {len(discarded)} {what}(s) tried, none usable - {discarded[-1]}"


def _row(case: dict, r: dict, c: dict, status: str, reason: str | None = None) -> dict:
    row = {"input": _show(case), "expected": _brief(r), "actual": _brief(c), "passed": status == "passed",
           "status": status}
    if reason:
        row.update(reason=reason, note=f"not compared: {reason}")
    return row


def _excluded_note(excluded: list[str]) -> str:
    return f"; {len(excluded)} input(s) excluded - {excluded[0]}" if excluded else ""


def _listed_not_judged(evidence: list, supplied: list, unreadable: list, cases: list, first: int, cand: dict,
                       why: str) -> None:
    for k, (_args, expected) in enumerate(supplied):
        evidence.append({"input": _show(cases[first + k]), "expected": json.dumps(_norm(expected), default=str)[:160],
                         "actual": _brief(cand["results"][first + k]), "passed": False, "status": "not_checked",
                         "reason": why, "note": f"listed test not checked: {why}"})
    for text in unreadable:
        reason = f"the listed test could not be read as values ({text})"
        evidence.append({"input": text, "expected": None, "actual": None, "passed": False,
                         "status": "not_checked", "reason": reason, "note": f"listed test not checked: {reason}"})


_UNDEFINED = re.compile(r"NameError: name '(\w+)' is not defined")


def _fail_reason(failed: int, tests_run: int, cand: dict, disputed: list[int]) -> str:
    """Why the answer failed, naming a runtime error in its own code when that is the cause
    (for example a ListNode it uses but never defines)."""
    errors = [cand["results"][i].get("error", "") for i in disputed if not cand["results"][i].get("ok")]
    if errors and len(errors) == len(disputed):
        names = sorted({m.group(1) for e in errors for m in [_UNDEFINED.search(e)] if m})
        if names and all(_UNDEFINED.search(e) for e in errors):
            used = ", ".join(f"`{n}`" for n in names)
            return (f"the answer uses {used}, which it never defines "
                    f"(NameError on {failed} of {tests_run} executed test inputs)")
        return f"the answer raises an error on {failed} of {tests_run} executed test inputs: {errors[0][:160]}"
    return f"the answer fails {failed} of {tests_run} executed test inputs"


def _another_reference(candidate, name, signature, ops, cases, ran_first, client, label, rules=None) -> tuple:
    """The second or third reference, run on every input the first reference ran on and
    qualified like the first - from its OWN results alone (the answer plays no part); an
    unusable one is replaced, up to `reference_max_attempts`. Returns (results, note,
    discarded); results is None when none qualifies, and such a reference casts no vote."""
    need = min(settings.answer_min_tests, len(ran_first))
    note, discarded = f"no {label} reference", []
    for attempt in range(max(1, settings.reference_max_attempts)):
        ref = refs.reference("python", candidate.question, signature=signature, ops=ops, second_opinion=True,
                             third_opinion=label == "third", attempt=attempt, input_rules=rules, client=client)
        if not ref or not isinstance(ref.get("reference_code"), str):
            discarded.append("no reference was produced")
            continue
        job = {"mode": "python", "entry": name, "candidate": ref["reference_code"],
               "cases": [cases[i] for i in ran_first]}
        contract = input_format.node_contract(candidate.question)
        if contract is not None:
            job["contract"] = contract.job()
        run = sandbox.run(job)
        got = run.get("result", {}).get("candidate", {}) if run.get("ok") else {}
        if "results" not in got:
            note = f"the {label} reference did not run"
            discarded.append(note)
            continue
        ran = sum(1 for r in got["results"] if r.get("ok") and not r.get("build_error"))
        if ran < need:
            note = f"the {label} reference could not run enough inputs (only {ran} of {len(ran_first)})"
            discarded.append(note)
            continue
        return got["results"], note, discarded
    return None, note + (f" ({len(discarded)} tried)" if len(discarded) > 1 else ""), discarded


def _tie_break_python(candidate, name, signature, ops, cases, disputed, cand, refr, unordered, client,
                      void=frozenset(), cuts=None, rules=None) -> dict:
    """Settles the inputs where the answer and the first reference disagree - or leaves them
    unsettled. A FAIL needs two independent references - the first and one other - that agree
    with each other and not with the answer; nothing here can make a PASS. A third reference
    is asked only when the first two references disagree with each other."""
    ran_first = sorted({i for i, r in enumerate(refr["results"][:len(cases)]) if r.get("ok") and not r.get("build_error")}
                       | set(disputed))
    position = {i: k for k, i in enumerate(ran_first)}

    def view(results: list, i: int) -> dict:
        res = results[position[i]]
        return _ops_view(cases[i], res, void, (cuts or {}).get(i)) if ops else res

    def agree(a: dict, b: dict) -> bool:
        return bool(a.get("ok") and b.get("ok") and _same(a, b, unordered=unordered))

    second, note, discarded = _another_reference(candidate, name, signature, ops, cases, ran_first, client, "second",
                                                 rules)
    if second is None:
        return {"answer_right": False, "answer_wrong": False, "note": note}
    tried = _tried_note(discarded, True, "second reference")
    refs_on = {i: [refr["results"][i], view(second, i)] for i in disputed}
    shown = {i: _brief(refs_on[i][1]) for i in disputed}
    if all(agree(first, sec) for first, sec in refs_on.values()):
        return {"answer_right": False, "answer_wrong": True, "second": shown,
                "note": "two independent references agree with each other and not with the answer" + tried}
    if not any(sec.get("ok") and not agree(first, sec) for first, sec in refs_on.values()):
        # No disagreement between the references - the second just could not run some inputs.
        return {"answer_right": False, "answer_wrong": False, "second": shown,
                "note": "the second reference could not run every disputed input" + tried}

    # The first two references disagree with each other: ask a third, independently.
    third, note3, discarded3 = _another_reference(candidate, name, signature, ops, cases, ran_first, client, "third",
                                                  rules)
    split2 = all(agree(sec, cand["results"][i]) for i, (_first, sec) in refs_on.items())
    if third is None:
        return {"answer_right": split2, "answer_wrong": False, "second": shown,
                "note": (("the references are split: a second reference agrees with the answer, the first does not"
                          if split2 else "the references disagree with each other")
                         + f"; {note3}" + tried)}
    tried += _tried_note(discarded3, True, "third reference")
    for i in disputed:
        refs_on[i].append(view(third, i))
    shown3 = {i: _brief(refs_on[i][2]) for i in disputed}

    def confirmed(i: int) -> bool:
        # The first reference and another one agree with each other, and not with the answer.
        # (Second and third agreeing only with each other is a three-way split: not counted.)
        c, outs = cand["results"][i], refs_on[i]
        return any(agree(outs[0], outs[k]) and not agree(outs[0], c) for k in (1, 2))

    if all(confirmed(i) for i in disputed):
        return {"answer_right": False, "answer_wrong": True, "second": shown, "third": shown3,
                "note": ("two independent references agree with each other and not with the answer on every "
                         "disputed input (the first, with the second or the third)" + tried)}
    split = any(all(agree(refs_on[i][k], cand["results"][i]) for i in disputed) for k in (1, 2))
    return {"answer_right": split, "answer_wrong": False, "second": shown, "third": shown3,
            "note": ("the references are split: another reference agrees with the answer, the first does not"
                     if split else "the three references disagree with each other") + tried}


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

# "decrease by 2", "rose by 5%", "multiplied by 3": the quantity after "by" is the size of a
# change or an operand, not a stated result. "increased by 5 to 30" states 30.
_CHANGE_VERB = (r"(?:increas|decreas|reduc|declin|chang)(?:e|es|ed|ing)"
                r"|(?:rise|rises|rose|risen|rising)|(?:fall|falls|fell|fallen|falling)"
                r"|(?:drop|drops|dropped|dropping)|(?:grow|grows|grew|grown|growing)"
                r"|(?:go|goes|went|gone|going)\s+(?:up|down)"
                r"|(?:multipl|divid)(?:y|ies|ied|ying|e|es|ed|ing)")
_CHANGE_BY_RE = re.compile(
    rf"\b(?:{_CHANGE_VERB})\s+by\s+(?:a\s+factor\s+of\s+)?[-+−]?\$?\s*\d+(?:[.,]\d+)*"
    r"(?:\s*(?:%|percent\b|per\s+cent\b))?(?P<to>\s+to\b)?", re.I)


def _drop_changes(clause: str) -> str:
    return _CHANGE_BY_RE.sub(lambda m: " is" if m.group("to") else " ", clause)


def _results_in(sentence: str) -> list[str]:
    # "the root x = 2 instead of x = 1 and x = 3": what follows is rejected, not stated.
    # Cut per clause, so "x = 3 is not valid; x = 4" keeps x = 4.
    clauses = [_drop_changes(_REJECTED_RE.sub("", c)) for c in sentence.split(";")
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
    other_match, res_other = None, {}
    if other:
        run2 = sandbox.run({"mode": "math", "program": ref["program"], "candidate": other})
        res_other = run2.get("result", {}) if run2.get("ok") else {}
        other_match = bool(res_other.get("match"))
        evidence.append({"input": "concluding result", "expected": ", ".join(res.get("reference", [])),
                         "actual": ", ".join(other), "passed": other_match})
    # A stated value that matches no value of the calculation (the sandbox's `extra`) is a
    # wrong value, whether it is a number or an expression. A statement that leaves values
    # out ("4" of "1, 4") states nothing wrong. An expression in the variable followed by a
    # number ("C'(x) = 8x + 2" ... "= 26") is a working step, not a second result.
    opening_extra = res.get("extra") or []
    other_extra = res_other.get("extra") or []
    opening_symbolic = not _is_number(res.get("candidate") or [])
    other_symbolic = bool(res_other.get("candidate")) and not _is_number(res_other["candidate"])
    if res.get("match"):
        # The opening is right; a wrong conclusion contradicts it - unless the conclusion is
        # an expression after a numeric opening (a working step, as above, mirrored).
        two_results = bool(other_extra) and not (other_symbolic and not opening_symbolic)
    else:
        # The conclusion is right; a wrong opening contradicts it - unless it is an
        # intermediate expression before a numeric conclusion.
        two_results = bool(other_match and opening_extra) and not (opening_symbolic and not other_symbolic)
    if two_results:
        return _result("FAIL", "math", tests_run=1, tests_failed=1, **common, evidence=evidence,
                       reference_agreement="independent SymPy calculation",
                       failure_reason=(f"the answer states two different results, {', '.join(opening)} and "
                                       f"{', '.join(other)}; the correct one is {', '.join(res.get('reference', []))}"))
    if res.get("match") or other_match:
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
            result = validate_python(candidate, client, contract=seed.contract)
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
