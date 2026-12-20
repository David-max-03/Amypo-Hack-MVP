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

The answer under test must not be able to see, forge or disturb the reference it is
compared with (A5-M6), although both run in this one container as the same user:
  * the job arrives in the environment (AMYPO_JOB), not on the command line, and this
    process makes itself non-dumpable first - so /proc/1/{environ,fd,mem} are closed to
    the programs it starts, which therefore cannot read the other side's code or write
    into this process's output;
  * it ignores the signals a program could send it (PID 1 then cannot be interrupted);
  * each side runs in its own process, the reference BEFORE the answer, and only the
    side's own process can report that side's results;
  * after every program, every process it left behind is killed and /tmp is emptied;
  * SQL runs read-only after the schema and data are loaded.
"""

import base64
import json
import math
import os
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time

CASE_TIMEOUT_S = 4
CHILD_MEMORY = 200 * 1024 * 1024


def _limits():  # runs in the child before exec
    resource.setrlimit(resource.RLIMIT_AS, (CHILD_MEMORY, CHILD_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CASE_TIMEOUT_S * 3, CASE_TIMEOUT_S * 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    os.setsid()


IN_CONTAINER = os.getpid() == 1  # only the sandbox's PID 1 may sweep processes and /tmp
REAPED = [0]


def _harden_self() -> None:
    """Close this process to the programs it runs: non-dumpable (its /proc entries other
    than cmdline become root-owned and unreadable), and deaf to signals: the kernel drops
    a signal sent from inside the namespace to its PID 1 when the action is the default,
    so the one handler Python installs (SIGINT) goes back to the default. Children inherit
    default dispositions, exactly as before."""
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(4, 0, 0, 0, 0) != 0:  # PR_SET_DUMPABLE, 0
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_DUMPABLE) failed")
    signal.signal(signal.SIGINT, signal.SIG_DFL)


def _reap_strays() -> None:
    """Kill every process except this one, reap the orphans, and empty /tmp: nothing a
    program started may outlive it and meet the next program. Inside the sandbox only."""
    if not IN_CONTAINER:
        return
    for _ in range(200):
        others = [int(p) for p in os.listdir("/proc") if p.isdigit() and int(p) != 1]
        for pid in others:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        while True:  # PID 1 inherits every orphan: reap them, or they hold PIDs as zombies
            try:
                pid, _status = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                break
            if pid == 0:
                break
            REAPED[0] += 1
        if not others:
            break
        time.sleep(0.002)
    for name in os.listdir("/tmp"):
        path = os.path.join("/tmp", name)
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                os.unlink(path)
        except OSError:
            pass


def _child(script: str, payload: dict, timeout: float) -> dict:
    """Run `script` in a fresh interpreter with `payload` on stdin; parse its JSON reply."""
    try:
        return _child_run(script, payload, timeout)
    finally:
        _reap_strays()


def _child_run(script: str, payload: dict, timeout: float) -> dict:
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

# The node class the QUESTION defines (the backend's input_format.node_contract), as names
# and literal defaults only. Its source is written here from those names - no question text
# is ever executed - and put into the code's namespace before the code, so code relying on
# the question's class loads; code redefining the class (same name) overrides it.
CONTRACT = job.get("contract") or None
CONTRACT_TYPES = set()  # the classes that are the question's node type on this side

def _ident(s):
    import keyword
    return isinstance(s, str) and s.isidentifier() and not keyword.iskeyword(s)

def _contract_source(c):
    params = c.get("params") or []
    fields = c.get("payload_fields") or []
    if not (_ident(c.get("class_name")) and _ident(c.get("pointer")) and params and fields
            and all(isinstance(p, dict) and _ident(p.get("name")) and _ident(p.get("attr")) for p in params)
            and all(_ident(f) for f in fields)
            and c["pointer"] in [p["attr"] for p in params]):
        return None
    sig, body = [], []
    for p in params:
        if "default" in p:
            d = p["default"]
            if not (d is None or isinstance(d, (bool, int, float, str))):
                return None
            sig.append(f"{p['name']}={d!r}")
        else:
            sig.append(p["name"])
        body.append(f"        self.{p['attr']} = {p['name']}")
    return (f"class {c['class_name']}:\n    def __init__(self, {', '.join(sig)}):\n" + "\n".join(body) + "\n")

CONTRACT_SOURCE = _contract_source(CONTRACT) if CONTRACT else None
if CONTRACT_SOURCE is None:
    CONTRACT = None
elif CONTRACT["pointer"] not in POINTERS:
    POINTERS = POINTERS + (CONTRACT["pointer"],)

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
    if type(node) in CONTRACT_TYPES:
        # The question's node: its payload fields, by name (one field: its value).
        fields = CONTRACT["payload_fields"]
        if len(fields) == 1:
            return getattr(node, fields[0], None)
        return {f: getattr(node, f, None) for f in fields}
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
CONTRACT_CLASS = None
if CONTRACT:
    try:
        exec(compile(CONTRACT_SOURCE, "<question node class>", "exec"), ns)
        CONTRACT_CLASS = ns[CONTRACT["class_name"]]
    except Exception:
        CONTRACT, CONTRACT_CLASS = None, None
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

def _class_names(cls):
    names = set(getattr(cls, "__dataclass_fields__", None) or ())
    names |= set(getattr(cls, "__slots__", ()) or ())
    try:
        code = cls.__init__.__code__
        names |= set(code.co_names) | set(code.co_varnames)
    except AttributeError:
        pass
    return names

def _class_pointer(cls):
    """The link attribute a node class sets up (next, next_node, ...), or None."""
    names = _class_names(cls)
    return next((p for p in POINTERS if p in names), None)

# The node type this side's inputs are built with when the question defines one: the
# question's class, or this side's own same-name redefinition if it links by the same
# attribute. A redefinition with another link is a different representation: reported,
# never run (the backend treats it as unverifiable, not as a failure).
NODE_TYPE = None
if CONTRACT:
    own = ns.get(CONTRACT["class_name"])
    if own is CONTRACT_CLASS:
        NODE_TYPE = CONTRACT_CLASS
    elif isinstance(own, type) and CONTRACT["pointer"] in _class_names(own):
        NODE_TYPE = own
    else:
        link = _class_pointer(own) if isinstance(own, type) else None
        print(json.dumps({"contract_conflict": (
            f"the code redefines {CONTRACT['class_name']} "
            + (f"with the link {link!r} instead of {CONTRACT['pointer']!r}" if link
               else f"without the link {CONTRACT['pointer']!r}"))}))
        sys.exit(0)
    CONTRACT_TYPES.update({CONTRACT_CLASS, NODE_TYPE})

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

def make_contract_node(cls, value):
    """One node of the question's type holding `value`: a dict by field name, a list or tuple
    positionally when it has one entry per payload field, anything else in the first field."""
    fields = CONTRACT["payload_fields"]
    by_param = {p["name"]: p["attr"] for p in CONTRACT["params"]}
    values = {f: None for f in fields}
    if isinstance(value, dict):
        unknown = [k for k in value if k not in fields and by_param.get(k) not in fields]
        if unknown:
            raise TypeError(f"the input names fields {unknown} that {CONTRACT['class_name']} does not define")
        for k, x in value.items():
            values[k if k in fields else by_param[k]] = x
    elif isinstance(value, (list, tuple)) and len(fields) > 1 and len(value) == len(fields):
        values.update(zip(fields, value))
    else:
        values[fields[0]] = value
    kwargs = {p["name"]: (None if p["attr"] == CONTRACT["pointer"] else values.get(p["attr"]))
              for p in CONTRACT["params"]}
    try:
        node = cls(**kwargs)
    except Timeout:
        raise
    except Exception:
        node = cls.__new__(cls)
    for f in fields:
        setattr(node, f, values[f])
    setattr(node, CONTRACT["pointer"], None)
    return node

BUILT = []  # where this case's nodes came from: "contract", "own" or "harness"

def build(arg):
    if isinstance(arg, dict) and "linked_list" in arg and len(arg) == 1:
        if NODE_TYPE is not None:
            cls, ptr, make, source = NODE_TYPE, CONTRACT["pointer"], make_contract_node, "contract"
        else:
            cls = node_class()
            ptr, make = _class_pointer(cls) or "next", make_node
            source = "harness" if cls is ListNode else "own"
        BUILT.append(source)
        head = None
        for value in reversed(arg["linked_list"] or []):
            node = make(cls, value)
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
    before = None
    del BUILT[:]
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
                # The arguments as built, before the call: whether the code changed its input
                # is then read from its own behaviour.
                before = norm(args)
                value = norm(fn(*args))
                after = norm(args)
        signal.alarm(0)
        row = {"ok": True, "value": value, "args_after": after, "stdout": out.getvalue()[-500:]}
        if before is not None:
            row["args_before"] = before
    except Timeout:
        timeouts += 1
        row = {"ok": False, "error": "timeout", "timeout": True}
    except _BuildError as exc:
        signal.alarm(0)
        # The input could not be built for this implementation: it says nothing about the code.
        row = {"ok": False, "build_error": str(exc), "error": f"input could not be built: {exc}"}
    except BaseException as exc:
        signal.alarm(0)
        row = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    if BUILT:
        row["node_source"] = BUILT[0]
    results.append(row)
print(json.dumps({"results": results}))
'''


def run_python(job: dict) -> dict:
    out = {}
    # The reference first: by the time the answer's code runs, the reference's process,
    # its files and its output are gone, and nothing the answer leaves behind survives it.
    for side in ("reference", "candidate"):
        code = job.get(side)
        if code is None:
            continue
        payload = {"code": code, "entry": job["entry"], "cases": job["cases"], "case_timeout": CASE_TIMEOUT_S,
                   "contract": job.get("contract")}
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
    # Read-only from here: a query that writes (e.g. "WITH a AS (SELECT 1) DELETE FROM t")
    # fails instead of changing the data the other query reads.
    db.execute("PRAGMA query_only = ON")
    entry = {}
    for side in ("reference", "candidate"):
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


def _read_job() -> dict:
    raw = os.environ.pop("AMYPO_JOB", None)
    if raw is None and len(sys.argv) > 1:
        raw = sys.argv[1]  # older backends pass the job as the argument
    if raw is None:
        raise ValueError("no job given")
    return json.loads(base64.b64decode(raw).decode())


def main() -> None:
    try:
        if IN_CONTAINER:
            _harden_self()
        job = _read_job()
        handler = {"python": run_python, "sql": run_sql, "math": run_math}[job["mode"]]
        result = handler(job)
        print(json.dumps({"ok": True, "result": result, "reaped": REAPED[0]}))
    except Exception as exc:  # the runner itself failed - reported, never hidden
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}))


if __name__ == "__main__":
    main()
