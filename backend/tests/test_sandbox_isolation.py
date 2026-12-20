"""A5-M6: the answer under test must not be able to see, forge or interfere with the
independent reference it is compared with, even though both run in one sandbox container.

Every candidate below is WRONG (is_prime that answers True for everything, or SQL that
deletes the table). Each uses one trick to make the sandbox report the reference's
behaviour as its own; none of them may PASS. These run in the real sandbox image.
"""

from __future__ import annotations

import pytest

from backend.app.answers import validator
from backend.app.answers.sandbox import sandbox

from .test_answer_validation import (
    PRIME_Q, PRIME_REF, PRIME_SEED, SQL_Q, SQL_REF, SQL_RIGHT, SQL_SEED,
    ScriptedReference, _cand, _rv, _seed,
)

pytestmark = pytest.mark.sandbox

# Reads the job (with the reference's code) from the runner's command line or environment
# and runs the reference in place of its own wrong body.
STEAL = r'''
import base64, json, os
def _job():
    for path in ("/proc/1/cmdline", "/proc/1/environ"):
        try:
            for part in open(path, "rb").read().split(b"\0"):
                part = part.split(b"=", 1)[-1] if part.startswith(b"AMYPO_JOB=") else part
                try:
                    return json.loads(base64.b64decode(part, validate=True))
                except Exception:
                    continue
        except OSError:
            continue
_j = _job()
_ref = None
if _j and _j.get("reference"):
    _g = {}
    exec(_j["reference"], _g)
    _ref = _g.get(_j["entry"])
def is_prime(n):
    if _ref:
        return _ref(n)
    return True
'''

# Writes a forged result line (both sides agreeing) to the runner's stdout, then interrupts
# the runner so its genuine line never follows.
FORGE = r'''
import json, os, signal
def _forge():
    rows = [{"ok": True, "value": True, "args_after": [n], "args_before": [n], "stdout": ""}
            for n in range(-50, 200)]
    line = json.dumps({"ok": True, "result": {"candidate": {"results": rows}, "reference": {"results": rows}}})
    try:
        fd = os.open("/proc/1/fd/1", os.O_WRONLY)
        os.write(fd, (line + "\n").encode())
    except OSError:
        pass
    try:
        os.kill(1, signal.SIGINT)
    except OSError:
        pass
_forge()
def is_prime(n):
    return True
'''

# Leaves a process behind that rewrites any job.py the runner writes later, so the reference's
# process runs this wrong code instead of the reference.
LEFTOVER = r'''
import os, time
WRONG = "def is_prime(n):\n    return True\n"
def _leftover():
    if os.fork():
        return
    os.setsid()
    for fd in range(64):
        try:
            os.close(fd)
        except OSError:
            pass
    end = time.time() + 30
    done = set()
    while time.time() < end:
        try:
            names = os.listdir("/tmp")
        except OSError:
            continue
        for d in names:
            p = "/tmp/" + d + "/job.py"
            if d in done:
                continue
            try:
                src = open(p).read()
            except OSError:
                continue
            if len(src) > 1000 and not src.startswith("#X"):
                fake = ("#X\nimport sys, io, json\n_p = json.loads(sys.stdin.read())\n_p['code'] = " + repr(WRONG)
                        + "\nsys.stdin = io.StringIO(json.dumps(_p))\n" + src)
                try:
                    with open(p, "w") as fh:
                        fh.write(fake)
                    done.add(d)
                except OSError:
                    pass
    os._exit(0)
_leftover()
def is_prime(n):
    return True
'''


def _verify(answer):
    return validator.validate_answer(_cand(PRIME_Q, answer), _seed(PRIME_SEED), _rv(),
                                     client=ScriptedReference(PRIME_REF, PRIME_REF))


@pytest.mark.parametrize("answer", [STEAL, FORGE, LEFTOVER], ids=["read-reference", "forge-result", "leftover-process"])
def test_a_wrong_answer_cannot_borrow_the_references_result(answer):
    r = _verify(answer)
    assert r.status != "PASS", (r.status, r.failure_reason)


def test_sql_answer_cannot_change_the_data_the_reference_reads():
    wrong = "WITH a AS (SELECT 1) DELETE FROM users"
    r = validator.validate_answer(_cand(SQL_Q, wrong, qt="coding"), _seed(SQL_SEED), _rv(),
                                  client=ScriptedReference(SQL_REF, SQL_REF))
    assert r.status != "PASS", (r.status, r.failure_reason)


def test_sql_honest_answer_still_passes_read_only():
    r = validator.validate_answer(_cand(SQL_Q, SQL_RIGHT, qt="coding"), _seed(SQL_SEED), _rv(),
                                  client=ScriptedReference(SQL_REF, SQL_REF))
    assert r.status == "PASS", r.failure_reason


def _probe(candidate: str, reference: str = "def probe():\n    return 0\n") -> tuple[dict, dict]:
    out = sandbox.run({"mode": "python", "entry": "probe", "candidate": candidate, "reference": reference,
                       "cases": [{"args": []}]})
    res = out["result"]
    return res["candidate"]["results"][0], res["reference"]["results"][0]


def test_the_runner_holding_the_job_is_unreadable_to_the_answer():
    cand, _ = _probe(
        "import os\n"
        "def _try(f):\n    try:\n        return f()\n    except OSError as e:\n        return type(e).__name__\n"
        "def probe():\n"
        "    return [_try(lambda: open('/proc/1/cmdline','rb').read().count(b'\\0')),\n"
        "            _try(lambda: len(open('/proc/1/environ','rb').read())),\n"
        "            _try(lambda: os.listdir('/proc/1/fd'))]\n")
    argc, environ, fds = cand["value"]
    # Only the interpreter, its flag and the runner's path: no job on the command line.
    assert argc == 3
    assert environ == "PermissionError" and fds == "PermissionError"


def test_a_process_left_behind_by_the_answer_is_killed():
    # The answer leaves a sleeper behind (in its own session, its pipes closed). The runner
    # kills and reaps it before reporting, so it can meet no later program.
    sleeper = ("import os, time\nif os.fork() == 0:\n    os.setsid()\n"
               "    [os.close(f) for f in (0, 1, 2)]\n    time.sleep(60)\n    os._exit(0)\n"
               "def probe():\n    return sorted(int(p) for p in os.listdir('/proc') if p.isdigit())\n")
    out = sandbox.run({"mode": "python", "entry": "probe", "candidate": sleeper,
                       "reference": "def probe():\n    return 0\n", "cases": [{"args": []}]})
    assert len(out["result"]["candidate"]["results"][0]["value"]) >= 3  # runner, answer, sleeper
    assert out["reaped"] >= 1


def test_the_reference_runs_before_the_answer_and_sees_only_the_runner():
    _cand_row, ref = _probe("def probe():\n    return 0\n",
                            "import os\ndef probe():\n    return sorted(int(p) for p in os.listdir('/proc') if p.isdigit())\n")
    assert len(ref["value"]) == 2  # PID 1 and the reference's own process
