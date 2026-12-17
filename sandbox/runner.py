"""AmyPO answer sandbox - runs ONLY inside the isolated sandbox container.

The backend starts a fresh container for every verification: no network, read-only
filesystem except a small /tmp, memory / CPU / process limits, an unprivileged user,
no environment, nothing from the host mounted. This program receives one job as a
base64-encoded JSON argument, executes the untrusted code in child processes with
further resource limits and a timeout, and prints exactly one JSON line of results.

Modes:
  python  - call a function (or a sequence of methods on a class) from two
            implementations - the candidate's and an independent reference - on the
            same inputs, and report each output.
  sql     - run two queries against the same in-memory SQLite datasets.
  math    - run a reference sympy program, and parse the candidate's stated results.

It never decides PASS or FAIL. It reports what each program produced; the backend
compares.
"""

import base64
import json
import math
import os
import resource
import subprocess
import sys
import tempfile

CASE_TIMEOUT_S = 4
CHILD_MEMORY = 200 * 1024 * 1024


def _limits():  # runs in the child before exec
    resource.setrlimit(resource.RLIMIT_AS, (CHILD_MEMORY, CHILD_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CASE_TIMEOUT_S * 3, CASE_TIMEOUT_S * 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    os.setsid()


def _child(script: str, payload: dict, timeout: float) -> dict:
    """Run `script` in a fresh interpreter with `payload` on stdin; parse its JSON reply."""
    with tempfile.TemporaryDirectory(dir="/tmp") as work:
        path = os.path.join(work, "job.py")
        with open(path, "w") as fh:
            fh.write(script)
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-S", path] if payload.get("isolated") else [sys.executable, "-I", path],
                input=json.dumps(payload), capture_output=True, text=True, timeout=timeout,
                cwd=work, env={}, preexec_fn=_limits,
            )
        except subprocess.TimeoutExpired:
            return {"error": "timeout", "timeout": True}
        out = proc.stdout.strip().splitlines()
        if not out:
            return {"error": (proc.stderr.strip().splitlines() or ["no output"])[-1][:300]}
        try:
            return json.loads(out[-1])
        except ValueError:
            return {"error": "unreadable output: " + out[-1][:200]}


# ---------------------------------------------------------------------------
# Python
# ---------------------------------------------------------------------------
PY_HARNESS = r'''
import io, json, math, signal, sys, contextlib, hashlib, inspect
job = json.loads(sys.stdin.read())
TIMEOUT = job["case_timeout"]

def norm(v, depth=0):
    """Plain JSON form of a value, so two implementations can be compared."""
    if depth > 50:
        return "<too deep>"
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, int):
        if v.bit_length() > 2000:
            # Beyond Python's int-to-str limit: compare by digest, not by digits.
            raw = v.to_bytes((v.bit_length() + 8) // 8, "big", signed=True)
            return {"__bigint__": hashlib.sha256(raw).hexdigest(), "bits": v.bit_length()}
        return v
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return round(v, 6)
    if isinstance(v, (list, tuple)):
        return [norm(x, depth + 1) for x in v]
    if isinstance(v, (set, frozenset)):
        items = [norm(x, depth + 1) for x in v]
        try:
            return {"__set__": sorted(items, key=lambda x: json.dumps(x, sort_keys=True))}
        except Exception:
            return {"__set__": items}
    if isinstance(v, dict):
        return {str(k): norm(x, depth + 1) for k, x in v.items()}
    ptr = _pointer_attr(v)
    if ptr is not None:
        out, seen, node = [], set(), v
        while node is not None and id(node) not in seen and len(out) < 10000:
            seen.add(id(node))
            out.append(norm(_payload(node, ptr), depth + 1))
            node = getattr(node, ptr, None)
        return {"__linked_list__": out}
    return repr(v)[:200]

# Linked-list nodes are recognised by STRUCTURE, whatever the class and field names: an
# object of a user-defined class whose link attribute (one of POINTERS) holds None or an
# object of the same class. Both implementations are normalised by the same rules.
POINTERS = ("next", "next_node", "nxt", "link")
_PAYLOAD = {}  # node class -> the attribute that holds the value (recorded when inputs are built)

def _pointer_attr(v):
    if v is None or isinstance(v, (type, bool, int, float, str, bytes, list, tuple, dict, set, frozenset)):
        return None
    fields = getattr(v, "__dict__", None) or {}
    slots = getattr(type(v), "__slots__", ()) or ()
    for p in POINTERS:
        if p in fields or p in slots:
            try:
                nxt = getattr(v, p)
            except AttributeError:
                continue
            if nxt is None or type(nxt) is type(v):
                return p
    return None

def _payload(node, ptr):
    name = _PAYLOAD.get(type(node))
    if name is not None and hasattr(node, name):
        return getattr(node, name)
    for name in ("val", "data", "value"):
        if hasattr(node, name):
            return getattr(node, name)
    fields = {k: x for k, x in (getattr(node, "__dict__", None) or {}).items() if k != ptr}
    if len(fields) == 1:
        return next(iter(fields.values()))
    # Several fields and no way to tell which one is the value: compare all of them.
    # Stricter than comparing one field, so it can only make an input harder to match.
    return {k: fields[k] for k in sorted(fields)}

class Timeout(Exception):
    pass

def _alarm(signum, frame):
    raise Timeout()

signal.signal(signal.SIGALRM, _alarm)
ns = {"__name__": "candidate"}
try:
    with contextlib.redirect_stdout(io.StringIO()):
        signal.alarm(TIMEOUT)
        exec(compile(job["code"], "answer.py", "exec"), ns)
        signal.alarm(0)
except BaseException as exc:
    signal.alarm(0)
    print(json.dumps({"load_error": f"{type(exc).__name__}: {str(exc)[:200]}"}))
    sys.exit(0)

class ListNode:
    """Used to build inputs when the code defines no node class of its own. It is NOT put
    into the code's namespace: code that uses a ListNode it never defines fails to run."""
    def __init__(self, val=0, next=None):
        self.val, self.next = val, next

class _BuildError(Exception):
    """The harness could not build an input - never the code's failure."""

def _class_pointer(cls):
    """The link attribute a node class sets up (next, next_node, ...), or None."""
    names = set(getattr(cls, "__dataclass_fields__", None) or ())
    names |= set(getattr(cls, "__slots__", ()) or ())
    try:
        code = cls.__init__.__code__
        names |= set(code.co_names) | set(code.co_varnames)
    except AttributeError:
        pass
    return next((p for p in POINTERS if p in names), None)

def node_class():
    """The code's own node class (a class it defines whose constructor sets up a link to
    the next node), else ListNode."""
    for obj in list(ns.values()):
        if isinstance(obj, type) and getattr(obj, "__module__", None) == "candidate" and _class_pointer(obj):
            return obj
    return ListNode

def make_node(cls, value):
    """One node of `cls` holding `value`, whatever the constructor's signature: the value
    goes to the first payload parameter, other required fields get None."""
    ptr = _class_pointer(cls) or "next"
    attempts = []
    try:
        params = [p for p in inspect.signature(cls).parameters.values()
                  if p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
    except (TypeError, ValueError):
        params = []
    payload = [p for p in params if p.name not in POINTERS]
    if payload:
        kwargs = {payload[0].name: value}
        kwargs.update({p.name: None for p in params[1:] if p.default is p.empty and p.name not in kwargs})
        attempts.append(lambda: cls(**kwargs))
    attempts += [lambda: cls(value), lambda: cls()]
    node, last = None, None
    for make in attempts:
        try:
            node = make()
            break
        except Exception as exc:
            last = exc
    if node is None:
        raise last
    name = _PAYLOAD.get(cls)
    if name is None:
        fields = getattr(node, "__dict__", None) or {}
        held = [k for k, x in fields.items() if k != ptr and x is value]
        if held:
            name = held[0]
        else:
            name = next((n for n in ("val", "data", "value") if hasattr(node, n)), None)
            if name is None:
                raise TypeError(f"could not store a value in a {cls.__name__} node")
            setattr(node, name, value)
        _PAYLOAD[cls] = name
    elif getattr(node, name, None) is not value:
        setattr(node, name, value)
    setattr(node, ptr, None)
    return node

def build(arg):
    if isinstance(arg, dict) and "linked_list" in arg and len(arg) == 1:
        cls = node_class()
        ptr = _class_pointer(cls) or "next"
        head = None
        for value in reversed(arg["linked_list"] or []):
            node = make_node(cls, value)
            setattr(node, ptr, head)
            head = node
        return head
    if isinstance(arg, list):
        return [build(a) for a in arg]
    return arg

results = []
timeouts = 0
for case in job["cases"]:
    if timeouts >= 2:
        # Code that loops on two inputs is not given the CPU budget for the rest.
        results.append({"ok": False, "error": "not run: timed out on two earlier inputs", "timeout": True})
        continue
    out = io.StringIO()
    try:
        signal.alarm(TIMEOUT)
        with contextlib.redirect_stdout(out):
            if "ops" in case:
                cls = ns.get(job["entry"])
                if not isinstance(cls, type):
                    raise NameError(f"class {job['entry']!r} is not defined")
                obj = None
                returns = []
                for i, (op, args) in enumerate(zip(case["ops"], case["args"])):
                    if i == 0:
                        obj = cls(*build(args))
                        returns.append(None)
                        continue
                    try:
                        returns.append(norm(getattr(obj, op)(*build(args))))
                    except Timeout:
                        raise
                    except Exception as exc:
                        # Recorded where it happened; the sequence stops there.
                        returns.append({"__raised__": type(exc).__name__})
                        break
                value = returns
                after = None
            else:
                fn = ns.get(job["entry"])
                if not callable(fn):
                    raise NameError(f"function {job['entry']!r} is not defined")
                try:
                    args = build(case["args"])
                except Timeout:
                    raise
                except Exception as exc:
                    raise _BuildError(f"{type(exc).__name__}: {str(exc)[:200]}")
                value = norm(fn(*args))
                after = norm(args)
        signal.alarm(0)
        results.append({"ok": True, "value": value, "args_after": after, "stdout": out.getvalue()[-500:]})
    except Timeout:
        timeouts += 1
        results.append({"ok": False, "error": "timeout", "timeout": True})
    except _BuildError as exc:
        signal.alarm(0)
        # The input could not be built for this implementation: it says nothing about the code.
        results.append({"ok": False, "build_error": str(exc), "error": f"input could not be built: {exc}"})
    except BaseException as exc:
        signal.alarm(0)
        results.append({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
print(json.dumps({"results": results}))
'''


def run_python(job: dict) -> dict:
    out = {}
    for side in ("candidate", "reference"):
        code = job.get(side)
        if code is None:
            continue
        payload = {"code": code, "entry": job["entry"], "cases": job["cases"], "case_timeout": CASE_TIMEOUT_S}
        out[side] = _child(PY_HARNESS, payload, timeout=CASE_TIMEOUT_S * (len(job["cases"]) + 2))
    return out


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------
SQL_HARNESS = r'''
import json, sqlite3, sys
job = json.loads(sys.stdin.read())
results = []
for dataset in job["datasets"]:
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(job["schema"])
        db.executescript(dataset)
    except Exception as exc:
        results.append({"setup_error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        db.close()
        continue
    entry = {}
    for side in ("candidate", "reference"):
        try:
            cur = db.execute(job[side])
            rows = [[(round(c, 6) if isinstance(c, float) else c) for c in row] for row in cur.fetchmany(1000)]
            entry[side] = {"ok": True, "rows": rows, "columns": [d[0] for d in cur.description or []]}
        except Exception as exc:
            entry[side] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    results.append(entry)
    db.close()
print(json.dumps({"results": results}))
'''


def run_sql(job: dict) -> dict:
    return _child(SQL_HARNESS, job, timeout=20)


# ---------------------------------------------------------------------------
# Mathematics
# ---------------------------------------------------------------------------
MATH_HARNESS = r'''
import json, sys
job = json.loads(sys.stdin.read())
import sympy
from sympy.parsing.sympy_parser import (parse_expr, standard_transformations,
    implicit_multiplication_application, convert_xor)

TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)

def as_list(v):
    if isinstance(v, (list, tuple, set, frozenset)):
        return [sympy.sympify(x) for x in v]
    if isinstance(v, dict):
        return [sympy.sympify(x) for x in v.values()]
    return [sympy.sympify(v)]

reply = {}
ns = {}
try:
    # The usual single-letter symbols are predeclared: a reference that forgets
    # symbols('x') is a slip, not a different calculation.
    exec("from sympy import *\nx, y, z, t, n, k, a, b, c = symbols('x y z t n k a b c')\n" + job["program"], ns)
    reference = as_list(ns["ANSWER"])
    reply["reference"] = [str(x) for x in reference]
except Exception as exc:
    print(json.dumps({"reference_error": f"{type(exc).__name__}: {str(exc)[:200]}"}))
    sys.exit(0)

symbols = {str(s): s for x in reference for s in getattr(x, "free_symbols", set())}
parsed = []
for text in job["candidate"]:
    try:
        parsed.append(parse_expr(text, local_dict=symbols, transformations=TRANSFORMS))
    except Exception as exc:
        reply.setdefault("parse_errors", []).append(f"{text[:60]}: {type(exc).__name__}")
reply["candidate"] = [str(x) for x in parsed]

def same(a, b):
    try:
        d = sympy.simplify(a - b)
        if d == 0:
            return True
        if not d.free_symbols:
            return abs(complex(sympy.N(d))) < 1e-9
        return False
    except Exception:
        return False

unmatched_ref = [r for r in reference if not any(same(r, c) for c in parsed)]
unmatched_cand = [c for c in parsed if not any(same(c, r) for r in reference)]
reply["missing"] = [str(x) for x in unmatched_ref]
reply["extra"] = [str(x) for x in unmatched_cand]
reply["match"] = bool(parsed) and not unmatched_ref and not unmatched_cand
print(json.dumps(reply))
'''


def run_math(job: dict) -> dict:
    return _child(MATH_HARNESS, job, timeout=30)


def main() -> None:
    try:
        job = json.loads(base64.b64decode(sys.argv[1]).decode())
        handler = {"python": run_python, "sql": run_sql, "math": run_math}[job["mode"]]
        print(json.dumps({"ok": True, "result": handler(job)}))
    except Exception as exc:  # the runner itself failed - reported, never hidden
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}))


if __name__ == "__main__":
    main()
