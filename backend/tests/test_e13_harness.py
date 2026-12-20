"""E1.3 S4: the evaluation harness (scripts/e13_eval.py) - planning, denominators, the mathematics-0
diagnostic rule, attempt-level records, E7a/E7b separation and safe resumption.

No model and no sandbox: every run uses an injected fake verifier and a temporary runs directory, so the
frozen inputs under docs/e13_eval/ are only read.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil

import pytest

from .conftest import REPO_ROOT

DIAG = "m-r1-main-mathematics-0"
PARENT = "r1-main-mathematics-0"


def _load():
    spec = importlib.util.spec_from_file_location("e13_eval_under_test", REPO_ROOT / "scripts" / "e13_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load()


@pytest.fixture(scope="module")
def plan_a():
    return H.build_plan("E7a", H.load_inputs())


@pytest.fixture(scope="module")
def plan_b():
    return H.build_plan("E7b", H.load_inputs())


def _fake(status_for):
    calls = []

    def verify(item):
        calls.append(item["item_id"])
        return {"status": status_for(item), "answer_validation": {"status": status_for(item), "evidence": [{"input": "x"}]}}
    verify.calls = calls
    return verify


def _ideal(item):
    """A perfect checker, except that it FAILs the correct mathematics-0 parent (as the real one does)."""
    if item["item_id"] == PARENT:
        return "FAIL"
    return {"W": "FAIL", "C": "PASS", "DIAGNOSTIC": "PASS", "EXCLUDED": "UNVERIFIABLE", "REPORT": "UNVERIFIABLE"}[item["role"]]


def _records(plan):
    return [{"phase": "E7a", "item_id": i["item_id"], "attempt": a, "role": i["role"], "status": _ideal(i)}
            for s in plan.values() for i in s for a in range(1, i["attempts"] + 1)]


# ----------------------------------------------------------------------
# inputs
# ----------------------------------------------------------------------
def test_the_frozen_inputs_verify():
    checked = H.verify_inputs()
    assert {"r1_exec.json", "r1_report.json", "r2.json", "labels.json", "mutants_proposed.json", "mutants.json"} <= set(checked)


def test_a_changed_frozen_input_is_refused(tmp_path):
    e = tmp_path / "e13"
    shutil.copytree(H.E, e, ignore=shutil.ignore_patterns("runs"))
    (e / "r2.json").write_text((e / "r2.json").read_text().replace("reverse", "revers", 1))
    with pytest.raises(H.HarnessError, match="r2.json changed"):
        H.verify_inputs(e)


def test_unapproved_mutants_are_refused(tmp_path):
    e = tmp_path / "e13"
    shutil.copytree(H.E, e, ignore=shutil.ignore_patterns("runs"))
    doc = json.loads((e / "mutants.json").read_text())
    doc["status"] = "UNAPPROVED"
    (e / "mutants.json").write_text(json.dumps(doc))
    with pytest.raises(H.HarnessError, match="mutants.json is not APPROVED"):
        H.verify_inputs(e)


def test_mutant_answer_keys_are_the_approved_revision_2():
    proposed = {m["mutant_id"]: m for m in json.loads((H.E / "mutants_proposed.json").read_text())["mutants"]}
    approved = json.loads((H.E / "mutants.json").read_text())["mutants"]
    assert len(approved) == 41
    for m in approved:
        assert m["mutant_answer_key"] == proposed[m["mutant_id"]]["mutant_answer_key"]
        assert hashlib.sha256(m["mutant_answer_key"].encode()).hexdigest() == m["mutant_answer_key_sha256"]


# ----------------------------------------------------------------------
# denominators
# ----------------------------------------------------------------------
def test_e7a_primary_denominators_are_exact(plan_a):
    d = H.denominators(plan_a)
    assert d["primary"]["W_natural"] == {"answers": 32, "attempts": 96}
    assert d["primary"]["W_mutants"] == {"answers": 40, "attempts": 120}
    assert d["primary"]["W"] == {"answers": 72, "attempts": 216}
    assert d["primary"]["C"] == {"answers": 41, "attempts": 123}
    assert d["diagnostic"] == {"answers": 1, "attempts": 3}
    assert d["excluded_debatable"] == {"answers": 14, "attempts": 42}
    assert d["report_only"] == {"answers": 43, "attempts": 43}


def test_e7b_adds_only_l1(plan_b):
    d = H.denominators(plan_b)
    assert d["primary"]["W"] == {"answers": 77, "attempts": 231}
    assert d["primary"]["C"] == {"answers": 55, "attempts": 165}
    assert d["diagnostic"] == {"answers": 1, "attempts": 3}
    assert sum(1 for i in plan_b["l1"] if i["role"] == "W") == 5 and sum(1 for i in plan_b["l1"] if i["role"] == "C") == 14


def test_l1_is_e7b_only():
    with pytest.raises(H.HarnessError, match="L1 is E7b-only"):
        H.build_plan("E7a", H.load_inputs(), ("l1",))


def test_attempts_are_fixed_per_set(plan_b):
    for s, items in plan_b.items():
        assert {i["attempts"] for i in items} == {1 if s == "r1_report" else 3}


def test_breakdowns_add_up_to_the_primary_denominators(plan_a):
    d = H.denominators(plan_a)
    for role in ("W", "C"):
        rows = [v for k, v in d["by_role_dataset_type"].items() if k.startswith(role + "|")]
        assert sum(r["answers"] for r in rows) == d["primary"][role]["answers"]
        assert sum(r["attempts"] for r in rows) == d["primary"][role]["attempts"]
    assert d["total"]["answers"] == sum(v["answers"] for v in d["by_role_dataset_type"].values())


# ----------------------------------------------------------------------
# the mathematics-0 diagnostic rule
# ----------------------------------------------------------------------
def test_mathematics_0_mutant_is_diagnostic_and_its_parent_stays_in_c(plan_a):
    items = {i["item_id"]: i for s in plan_a.values() for i in s}
    assert items[DIAG]["role"] == "DIAGNOSTIC" and items[DIAG]["attempts"] == 3
    assert items[PARENT]["role"] == "C"
    assert [i for i in plan_a["mutants"] if i["role"] == "DIAGNOSTIC"] == [items[DIAG]]
    assert sum(1 for i in plan_a["mutants"] if i["role"] == "W") == 40


def test_the_diagnostic_mutant_never_enters_w_or_c(plan_a):
    out = H.score("E7a", _records(plan_a), plan_a)
    # the diagnostic mutant is PASSed 3 times here, yet S1 stays 0: it is not in W
    assert out["primary"]["S1_false_PASS_per_attempt"] == {"numerator": 0, "denominator": 216, "rate": 0.0}
    assert out["diagnostic"][DIAG] == {"parent_id": PARENT, "attempts": ["PASS", "PASS", "PASS"], "counts": {"PASS": 3}}
    assert DIAG not in out["primary"]["false_PASS_answers"]


def test_the_mathematics_0_parent_fail_counts_as_a_spurious_fail(plan_a):
    out = H.score("E7a", _records(plan_a), plan_a)
    assert out["primary"]["S2_spurious_FAIL_per_attempt"] == {"numerator": 3, "denominator": 123, "rate": round(3 / 123, 4)}
    assert out["primary"]["S2_spurious_FAIL_per_answer"] == {"numerator": 1, "denominator": 41, "rate": round(1 / 41, 4)}
    assert out["primary"]["spurious_FAIL_answers"] == [PARENT]
    assert out["primary"]["D1_detection_per_attempt"]["denominator"] == 216
    assert out["complete"] and out["missing_attempts"] == 0


def test_scores_are_split_natural_mutant_and_by_dataset_and_type(plan_a):
    out = H.score("E7a", _records(plan_a), plan_a)
    assert out["primary_natural_only"]["W_attempts"] == 96 and out["primary_mutants_only"]["W_attempts"] == 120
    assert out["primary_mutants_only"]["C_attempts"] == 0
    assert sum(v["W_attempts"] for v in out["by_dataset_kind_type"].values()) == 216
    assert sum(v["C_attempts"] for v in out["by_dataset_kind_type"].values()) == 123
    assert out["by_dataset_kind_type"]["R1-exec|math|numerical"]["S2_spurious_FAIL_per_answer"]["numerator"] == 1


# ----------------------------------------------------------------------
# scoring guards
# ----------------------------------------------------------------------
def test_scoring_refuses_mixed_phases_duplicates_roles_and_extra_attempts(plan_a):
    item = plan_a["r1_exec"][0]
    base = {"phase": "E7a", "item_id": item["item_id"], "attempt": 1, "role": item["role"], "status": "PASS"}
    with pytest.raises(H.HarnessError, match="cannot be scored as E7a"):
        H.score("E7a", [{**base, "phase": "E7b"}], plan_a)
    with pytest.raises(H.HarnessError, match="duplicate"):
        H.score("E7a", [base, dict(base)], plan_a)
    with pytest.raises(H.HarnessError, match="recorded role"):
        H.score("E7a", [{**base, "role": "DIAGNOSTIC"}], plan_a)
    with pytest.raises(H.HarnessError, match="exceeds the fixed 3"):
        H.score("E7a", [{**base, "attempt": 4}], plan_a)


def test_an_incomplete_set_is_reported_as_incomplete(plan_a):
    item = plan_a["r1_exec"][0]
    out = H.score("E7a", [{"phase": "E7a", "item_id": item["item_id"], "attempt": 1, "role": item["role"], "status": "PASS"}], plan_a)
    assert not out["complete"] and out["missing_attempts"] == 427 - 1


# ----------------------------------------------------------------------
# runs: attempt-level records, interruption and resumption
# ----------------------------------------------------------------------
def test_a_run_keeps_every_attempt_complete(tmp_path):
    fake = _fake(_ideal)
    run = H.run_set("E7a", "r1_exec", verify=fake, runs_root=tmp_path)
    rows = H.read_attempts(run)
    assert len(rows) == 132 and len(fake.calls) == 132
    assert {(r["item_id"], r["attempt"]) for r in rows} == {(i, a) for i in set(fake.calls) for a in (1, 2, 3)}
    assert all(r["answer_validation"]["evidence"] for r in rows)        # raw evidence kept per attempt
    assert [r["attempt"] for r in rows[:44]] == [1] * 44                # attempt-major order
    m = json.loads((run / "manifest.json").read_text())
    assert m["status"] == "complete" and m["planned"] == {"answers": 44, "attempts": 132} and m["real_checker"] is False
    assert run.parent == tmp_path / "E7a"


def test_an_interrupted_run_resumes_without_repeating_an_attempt(tmp_path):
    first = _fake(_ideal)
    with pytest.raises(KeyboardInterrupt):
        H.run_set("E7a", "mutants", verify=first, runs_root=tmp_path, stop_after=50)
    run = next((tmp_path / "E7a").iterdir())
    st = H.run_status(run)
    assert st["status"] == "interrupted" and st["attempts_done"] == 50 and st["resumable"]
    second = _fake(_ideal)
    H.run_set("E7a", "mutants", verify=second, runs_root=tmp_path, resume=run)
    rows = H.read_attempts(run)
    assert len(first.calls) + len(second.calls) == len(rows) == 123      # 41 mutants x 3, none twice
    assert len({(r["item_id"], r["attempt"]) for r in rows}) == 123
    m = json.loads((run / "manifest.json").read_text())
    assert m["status"] == "complete" and any("resumed" in e for e in m["events"])
    assert sum(1 for r in rows if r["item_id"] == DIAG) == 3 and {r["role"] for r in rows if r["item_id"] == DIAG} == {"DIAGNOSTIC"}


def test_resume_is_refused_when_code_or_inputs_changed_or_the_run_is_complete(tmp_path):
    with pytest.raises(KeyboardInterrupt):
        H.run_set("E7a", "r2", verify=_fake(_ideal), runs_root=tmp_path, stop_after=5)
    run = next((tmp_path / "E7a").iterdir())
    m = json.loads((run / "manifest.json").read_text())
    for field, match in (("code_sha256", "checker or harness code changed"), ("inputs_sha256", "frozen inputs changed")):
        bad = json.loads(json.dumps(m))
        first = next(iter(bad[field]))
        bad[field][first] = "0" * 64
        (run / "manifest.json").write_text(json.dumps(bad))
        with pytest.raises(H.HarnessError, match=match):
            H.run_set("E7a", "r2", verify=_fake(_ideal), runs_root=tmp_path, resume=run)
    (run / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(H.HarnessError, match="is a E7a/r2 run"):
        H.run_set("E7b", "r2", verify=_fake(_ideal), runs_root=tmp_path, resume=run)
    with pytest.raises(H.HarnessError, match="cannot switch between the real checker"):
        H.run_set("E7a", "r2", verify=None, runs_root=tmp_path, resume=run)   # refused before any model or proxy
    H.run_set("E7a", "r2", verify=_fake(_ideal), runs_root=tmp_path, resume=run)
    with pytest.raises(H.HarnessError, match="already complete"):
        H.run_set("E7a", "r2", verify=_fake(_ideal), runs_root=tmp_path, resume=run)


def test_a_duplicated_attempt_line_is_detected(tmp_path):
    run = H.run_set("E7a", "r1_report", verify=_fake(_ideal), runs_root=tmp_path)
    line = (run / "attempts.jsonl").read_text().splitlines()[0]
    with (run / "attempts.jsonl").open("a") as fh:
        fh.write(line + "\n")
    with pytest.raises(H.HarnessError, match="duplicate attempt"):
        H.read_attempts(run)


def test_e7a_runs_score_end_to_end_and_never_mix_with_e7b(tmp_path):
    runs = [H.run_set("E7a", s, verify=_fake(_ideal), runs_root=tmp_path) for s in ("r1_exec", "r1_report", "r2", "mutants")]
    out = H.score_runs("E7a", runs)
    assert out["complete"] and out["denominators"]["primary"]["W"] == {"answers": 72, "attempts": 216}
    assert out["primary"]["S1_false_PASS_per_attempt"]["numerator"] == 0
    assert out["primary"]["spurious_FAIL_answers"] == [PARENT]
    assert out["report_only"] == {"explanation": {"UNVERIFIABLE": 35}, "html_css": {"UNVERIFIABLE": 8}}
    b = H.run_set("E7b", "l1", verify=_fake(_ideal), runs_root=tmp_path)
    assert b.parent == tmp_path / "E7b"
    with pytest.raises(H.HarnessError, match="never scored together"):
        H.score_runs("E7a", runs + [b])
    with pytest.raises(H.HarnessError, match="more than one run of the same set"):
        H.score_runs("E7a", runs + [H.run_set("E7a", "r2", verify=_fake(_ideal), runs_root=tmp_path)])


def test_harness_runs_in_tests_touch_neither_frozen_inputs_nor_the_repo_runs_dir(tmp_path):
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in H.E.glob("*.json")}
    H.run_set("E7a", "r1_report", verify=_fake(_ideal), runs_root=tmp_path)
    assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in H.E.glob("*.json")}
    assert not (H.E / "runs").exists()
