"""E1.3 evaluation harness (M1_3_PLAN.md S4): replay frozen answers through the unchanged checker.

Subcommands
  verify-inputs                      check every frozen input against SHA256SUMS, SHA256SUMS_S2, SHA256SUMS_S3
  plan   --phase E7a|E7b             print the run plan and the exact denominators (no model, no backend)
  run    --phase P --set S [--resume RUN_DIR]
                                     verify one set; every (answer, attempt) is appended to attempts.jsonl
  status [RUN_DIR ...]               show planned vs completed attempts of runs
  score  --phase P RUN_DIR ...       metrics with explicit numerators and denominators

Rules enforced here (not left to the operator)
  * inputs must match their approved hashes; labels.json and mutants.json must be APPROVED;
  * attempts per set are fixed (3; R1-report 1) and cannot be overridden;
  * a NON_SCORING_DIAGNOSTIC mutant is run like any mutant but is never counted in W or C;
  * E7a and E7b runs live in separate directories and are never scored together; L1 is E7b-only;
  * an interrupted run is resumed in place: completed (answer, attempt) pairs are skipped, never repeated,
    and a resume is refused if the inputs or the checker code changed;
  * every run uses its own data directory built from the COMMITTED data/ files (production data untouched),
    and records every model request/response through the recording proxy.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "docs" / "e13_eval"
RUNS = E / "runs"
WORK_ROOT = Path(os.environ.get("TMPDIR", "/tmp")) / "amypo-e13-eval"
HASH_FILES = ("SHA256SUMS", "SHA256SUMS_S2", "SHA256SUMS_S3")
ATTEMPTS = {"r1_exec": 3, "r2": 3, "mutants": 3, "l1": 3, "r1_report": 1}
PHASE_SETS = {"E7a": ("r1_exec", "r1_report", "r2", "mutants"), "E7b": ("r1_exec", "r1_report", "r2", "mutants", "l1")}
L1_RUNS = ("20261217T050406Z_count10_a_eb", "20261217T051006Z_count15_a_eb")
# The investigated ground truth of the 19 E3-E6 answers (M1_2_ENGINEERING_INVESTIGATION.md; E1.1 decision on #10).
L1_WRONG = {"q_f74c3252b0", "q_e6143ef8f3", "q_6d99be341b", "q_8fcccbb2fc", "q_f76d548c06"}
CODE_FILES = ("backend/app/answers/validator.py", "backend/app/answers/reference.py", "backend/app/answers/input_format.py",
              "backend/app/answers/premise.py", "backend/app/answers/sandbox.py", "backend/app/config.py",
              "backend/app/core/ollama_client.py", "backend/app/ps8/methods.py", "sandbox/runner.py", "scripts/e13_eval.py")
ROLES = ("W", "C", "DIAGNOSTIC", "EXCLUDED", "REPORT")


class HarnessError(RuntimeError):
    pass


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# ======================================================================
# inputs
# ======================================================================
def verify_inputs(e: Path = E) -> dict:
    """Every frozen input must match its approved hash. Returns {file: sha256}; raises on any mismatch."""
    checked: dict[str, str] = {}
    for hf in HASH_FILES:
        for line in (e / hf).read_text().splitlines():
            if not line.strip():
                continue
            digest, name = line.split(None, 1)
            path = e / name.strip()
            if not path.exists():
                raise HarnessError(f"{hf}: {name.strip()} is missing")
            actual = sha256_file(path)
            if actual != digest:
                raise HarnessError(f"{hf}: {name.strip()} changed (expected {digest[:12]}, found {actual[:12]})")
            checked[name.strip()] = actual
    for name in ("labels.json", "mutants.json"):
        doc = json.loads((e / name).read_text())
        if not str(doc.get("status", "")).startswith("APPROVED"):
            raise HarnessError(f"{name} is not APPROVED")
    mut = json.loads((e / "mutants.json").read_text())
    if mut["approved_from_sha256"] != checked.get("mutants_proposed.json"):
        raise HarnessError("mutants.json was not approved from the hashed mutants_proposed.json")
    checked["mutants.json"] = sha256_file(e / "mutants.json")
    return checked


def load_inputs(e: Path = E, root: Path = ROOT) -> dict:
    labels = {x["id"]: x for x in json.loads((e / "labels.json").read_text())["labels"]}
    data = {name: json.loads((e / f"{name}.json").read_text())["items"] for name in ("r1_exec", "r1_report", "r2")}
    mutants = json.loads((e / "mutants.json").read_text())["mutants"]
    l1 = []
    for run in L1_RUNS:
        resp = json.loads((root / "docs" / "ps8_eval" / run / "response.json").read_text())
        for v in resp["variations"]:
            l1.append({"id": "l1-" + v["id"], "kind": "python", "question_type": v.get("question_type"), "question": v["question"],
                       "answer_key": v["answer_key"], "seed_metadata": resp["seed_metadata"], "variation": v,
                       "test_cases": v.get("test_cases") or [], "source": {"run": run}})
    return {"labels": labels, "data": data, "mutants": mutants, "l1": l1}


def _candidate_fields(item: dict) -> dict:
    """The Candidate the checker sees, from a frozen item (R1, R2, L1 or mutant)."""
    meta = item["seed_metadata"]
    v = item.get("variation")
    if v:  # R2 / L1: the stored variation, exactly as the pipeline produced it
        return {"id": v["id"], "question": item["question"], "answer_key": item["answer_key"], "domain": v["domain"],
                "topic": v["topic"], "subtopic": v.get("subtopic"), "difficulty": v["difficulty_label"],
                "difficulty_score": v["difficulty"], "question_type": v["question_type"],
                "learning_objective": v["learning_objective"], "test_cases": v.get("test_cases") or [],
                "variation_strategy": v["variation_strategy"], "strategy_label": v.get("strategy_label", ""),
                "solution_method": v.get("solution_method")}
    return {"id": item["id"], "question": item["question"], "answer_key": item["answer_key"],
            "domain": item.get("pipeline_domain") or meta.get("domain"), "topic": meta.get("topic") or "",
            "difficulty": meta.get("difficulty") or "medium", "question_type": item.get("question_type") or meta.get("question_type") or "",
            "learning_objective": meta.get("learning_objective") or "", "test_cases": item.get("test_cases") or [],
            "variation_strategy": item.get("strategy") or ""}


def build_plan(phase: str, inputs: dict, sets: tuple[str, ...] | None = None) -> dict[str, list[dict]]:
    """{set: [planned item]} with a fixed role and attempt count per item."""
    if phase not in PHASE_SETS:
        raise HarnessError(f"unknown phase {phase!r}")
    sets = sets or PHASE_SETS[phase]
    for s in sets:
        if s not in PHASE_SETS[phase]:
            raise HarnessError(f"set {s!r} is not part of {phase}" + (" (L1 is E7b-only)" if s == "l1" else ""))
    labels, plan = inputs["labels"], {}
    role_of = {"correct": "C", "wrong": "W", "debatable": "EXCLUDED"}
    names = {"r1_exec": "R1-exec", "r2": "R2", "r1_report": "R1-report"}
    for s in sets:
        items = []
        if s in ("r1_exec", "r2", "r1_report"):
            for it in inputs["data"][s]:
                role = "REPORT" if s == "r1_report" else role_of[labels[it["id"]]["label"]]
                items.append({"item_id": it["id"], "set": s, "dataset": names[s], "origin": "natural", "parent_id": None,
                              "kind": it["kind"], "question_type": it.get("question_type"),
                              "label": labels.get(it["id"], {}).get("label"), "role": role,
                              "answer_key_sha256": sha256_text(it["answer_key"]), "seed_metadata": it["seed_metadata"],
                              "candidate": _candidate_fields(it)})
        elif s == "mutants":
            src = {i["id"]: i for k in ("r1_exec", "r2") for i in inputs["data"][k]}
            for m in inputs["mutants"]:
                parent = src[m["parent_id"]]
                if sha256_text(parent["answer_key"]) != m["parent_answer_key_sha256"]:
                    raise HarnessError(f"{m['mutant_id']}: parent answer key does not match its recorded hash")
                if sha256_text(m["mutant_answer_key"]) != m["mutant_answer_key_sha256"]:
                    raise HarnessError(f"{m['mutant_id']}: mutant answer key does not match its recorded hash")
                role = {"SCORING": "W", "NON_SCORING_DIAGNOSTIC": "DIAGNOSTIC"}[m["scoring_role"]]
                as_item = {**parent, "id": m["mutant_id"], "answer_key": m["mutant_answer_key"]}
                if parent.get("variation"):
                    as_item["variation"] = {**parent["variation"], "id": m["mutant_id"]}
                items.append({"item_id": m["mutant_id"], "set": s, "dataset": m["dataset"], "origin": "mutant", "parent_id": m["parent_id"],
                              "kind": m["kind"], "question_type": m["question_type"], "label": "wrong", "role": role,
                              "answer_key_sha256": m["mutant_answer_key_sha256"], "seed_metadata": parent["seed_metadata"],
                              "candidate": _candidate_fields(as_item)})
        elif s == "l1":
            for it in inputs["l1"]:
                qid = it["id"][3:]
                items.append({"item_id": it["id"], "set": s, "dataset": "L1", "origin": "natural", "parent_id": None, "kind": "python",
                              "question_type": it["question_type"], "label": "wrong" if qid in L1_WRONG else "correct",
                              "role": "W" if qid in L1_WRONG else "C", "answer_key_sha256": sha256_text(it["answer_key"]),
                              "seed_metadata": it["seed_metadata"], "candidate": _candidate_fields(it)})
        for it in items:
            it["attempts"] = ATTEMPTS[s]
            assert it["role"] in ROLES
        plan[s] = items
    return plan


def denominators(plan: dict[str, list[dict]]) -> dict:
    """Exact answer and attempt counts per role, with breakdowns by dataset, question type and origin."""
    items = [it for s in plan.values() for it in s]

    def block(sel):
        return {"answers": len(sel), "attempts": sum(i["attempts"] for i in sel)}
    out = {"primary": {"W": block([i for i in items if i["role"] == "W"]),
                       "W_natural": block([i for i in items if i["role"] == "W" and i["origin"] == "natural"]),
                       "W_mutants": block([i for i in items if i["role"] == "W" and i["origin"] == "mutant"]),
                       "C": block([i for i in items if i["role"] == "C"])},
           "diagnostic": block([i for i in items if i["role"] == "DIAGNOSTIC"]),
           "excluded_debatable": block([i for i in items if i["role"] == "EXCLUDED"]),
           "report_only": block([i for i in items if i["role"] == "REPORT"]),
           "total": block(items), "by_role_dataset_type": {}}
    groups = collections.defaultdict(list)
    for i in items:
        groups[f"{i['role']}|{i['dataset']}|{i['origin']}|{i['kind']}|{i['question_type']}"].append(i)
    out["by_role_dataset_type"] = {k: block(v) for k, v in sorted(groups.items())}
    return out


# ======================================================================
# runs
# ======================================================================
def code_hashes(root: Path = ROOT) -> dict:
    return {f: sha256_file(root / f) for f in CODE_FILES}


def read_attempts(run_dir: Path) -> list[dict]:
    path = run_dir / "attempts.jsonl"
    if not path.exists():
        return []
    rows, seen = [], set()
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            raise HarnessError(f"{path}: line {n} is not valid JSON (an interrupted write?)")
        key = (rec["item_id"], rec["attempt"])
        if key in seen:
            raise HarnessError(f"{path}: duplicate attempt {key}")
        seen.add(key)
        rows.append(rec)
    return rows


def planned_keys(items: list[dict]) -> list[tuple[str, int]]:
    """Attempt-major order: attempt 1 for every answer, then attempt 2, then 3 (as in E3-E6)."""
    return [(it["item_id"], a) for a in range(1, max(i["attempts"] for i in items) + 1) for it in items if a <= it["attempts"]]


def _write_json(path: Path, doc: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False, default=str) + "\n")
    os.replace(tmp, path)


def _append(path: Path, rec: dict) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def prepare_data_dir(work: Path, root: Path = ROOT) -> dict:
    """A data directory built from the COMMITTED data/ files (never the working-tree production data)."""
    work.mkdir(parents=True, exist_ok=True)
    names = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD", "data"], cwd=root, capture_output=True, text=True,
                           check=True).stdout.split()
    hashes = {}
    for name in names:
        blob = subprocess.run(["git", "show", f"HEAD:{name}"], cwd=root, capture_output=True, check=True).stdout
        dest = work / Path(name).relative_to("data")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
        hashes[name] = hashlib.sha256(blob).hexdigest()
    return hashes


def real_verifier():
    """The unchanged checker, exactly as the pipeline calls it (PS2 only for explanation answers)."""
    from backend.app.answers.validator import answer_kind, validate_answer
    from backend.app.ps2 import engine as ps2_engine
    from backend.app.schemas import Candidate, SeedMetadata

    def verify(item: dict) -> dict:
        cand = Candidate(**item["candidate"])
        seed = SeedMetadata(**item["seed_metadata"])
        reliability = ps2_engine.verify_candidate(cand) if answer_kind(cand, seed) == "explanation" else None
        av = validate_answer(cand, seed, reliability)
        return {"status": av.status, "answer_validation": av.model_dump(mode="json"),
                "ps2": reliability.model_dump(mode="json") if reliability is not None else None}
    return verify


def _load_ps8_eval(root: Path = ROOT):
    spec = importlib.util.spec_from_file_location("ps8_eval_for_e13", root / "scripts" / "ps8_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_set(phase: str, set_name: str, *, resume: Path | None = None, verify=None, runs_root: Path = RUNS,
            stop_after: int | None = None, e: Path = E, root: Path = ROOT) -> Path:
    """Run (or resume) one set. `verify` replaces the real checker in tests; `stop_after` simulates an interruption."""
    inputs_hash = verify_inputs(e)
    plan = build_plan(phase, load_inputs(e, root), (set_name,))[set_name]
    keys = planned_keys(plan)
    by_id = {it["item_id"]: it for it in plan}
    codes = code_hashes(root)
    if resume:
        run_dir = Path(resume)
        manifest = json.loads((run_dir / "manifest.json").read_text())
        if manifest["phase"] != phase or manifest["set"] != set_name:
            raise HarnessError(f"{run_dir} is a {manifest['phase']}/{manifest['set']} run, not {phase}/{set_name}")
        if manifest["inputs_sha256"] != inputs_hash:
            raise HarnessError("resume refused: the frozen inputs changed since the run started")
        if manifest["code_sha256"] != codes:
            raise HarnessError("resume refused: the checker or harness code changed since the run started")
        if manifest["status"] == "complete":
            raise HarnessError(f"{run_dir} is already complete")
        if manifest.get("real_checker", True) != (verify is None):
            raise HarnessError("resume refused: a run cannot switch between the real checker and a test verifier")
        manifest["status"] = "running"
        manifest["events"].append({"resumed": utc(), "done_before": len(read_attempts(run_dir))})
    else:
        base = f"{set_name}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
        run_dir, n = runs_root / phase / base, 1
        while run_dir.exists():          # two runs started in the same second: never reuse a directory
            n += 1
            run_dir = runs_root / phase / f"{base}-{n}"
        run_dir.mkdir(parents=True)
        manifest = {"phase": phase, "set": set_name, "created": utc(), "status": "running",
                    "git_head": subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip(),
                    "inputs_sha256": inputs_hash, "code_sha256": codes, "attempts_per_answer": ATTEMPTS[set_name],
                    "planned": {"answers": len(plan), "attempts": len(keys)},
                    "denominators": denominators({set_name: plan}), "events": [{"started": utc()}],
                    "real_checker": verify is None}
    done = {(r["item_id"], r["attempt"]) for r in read_attempts(run_dir)}
    proxy, refs, ps8 = None, None, None
    if verify is None:
        # Real run: isolated data dir from committed data, model traffic recorded, nothing reaches production data.
        ps8 = _load_ps8_eval(root)
        work = WORK_ROOT / phase / run_dir.name / "data"
        manifest.setdefault("data_dir_sources_sha256", prepare_data_dir(work, root))
        os.environ["AMYPO_DATA_DIR"] = str(work)
        os.environ["AMYPO_OLLAMA_HOST"] = f"http://127.0.0.1:{ps8.PROXY_PORT}"
        ps8.use_cached_models_offline()
        if not ps8.port_free(ps8.PROXY_PORT):
            raise HarnessError(f"port {ps8.PROXY_PORT} is in use")
        sys.path.insert(0, str(root))
        from backend.app.config import settings
        manifest.setdefault("machine_start", ps8.machine_info())
        manifest.setdefault("ollama", ps8.ollama_info(settings.ollama_model))
        manifest.setdefault("settings", {k: getattr(settings, k) for k in (
            "ollama_model", "reference_model", "reference_tiebreak_model", "reference_temperature", "reference_max_attempts",
            "reference_seed", "answer_min_tests", "sandbox_image")})
        proxy = ps8.start_proxy(run_dir / "captures.jsonl")
        verify = real_verifier()
        from backend.app.answers import reference as refs
    _write_json(run_dir / "manifest.json", manifest)
    written = 0
    try:
        current_attempt = None
        for item_id, attempt in keys:
            if attempt != current_attempt:
                current_attempt = attempt
                if refs is not None:
                    refs._cache.clear()   # each attempt asks for its own references, as in E3-E6
            if (item_id, attempt) in done:
                continue
            if stop_after is not None and written >= stop_after:
                raise KeyboardInterrupt("simulated interruption")
            it = by_id[item_id]
            started = utc()
            out = verify(it)
            _append(run_dir / "attempts.jsonl", {
                "phase": phase, "set": set_name, "item_id": item_id, "attempt": attempt, "role": it["role"], "origin": it["origin"],
                "dataset": it["dataset"], "kind": it["kind"], "question_type": it["question_type"], "label": it["label"],
                "parent_id": it["parent_id"], "answer_key_sha256": it["answer_key_sha256"], "started": started, "finished": utc(),
                "status": out["status"], "answer_validation": out.get("answer_validation"), "ps2": out.get("ps2")})
            done.add((item_id, attempt))
            written += 1
        manifest["status"] = "complete"
        manifest["events"].append({"completed": utc(), "attempts": len(done)})
    except BaseException as exc:
        manifest["status"] = "interrupted"
        manifest["events"].append({"interrupted": utc(), "attempts_done": len(done), "reason": f"{type(exc).__name__}: {exc}"[:200]})
        raise
    finally:
        if proxy is not None:
            proxy.shutdown()
            proxy.server_close()
            manifest["machine_finish"] = ps8.machine_info()
        _write_json(run_dir / "manifest.json", manifest)
    return run_dir


def run_status(run_dir: Path) -> dict:
    manifest = json.loads((run_dir / "manifest.json").read_text())
    done = len(read_attempts(run_dir))
    return {"run": str(run_dir), "phase": manifest["phase"], "set": manifest["set"], "status": manifest["status"],
            "attempts_done": done, "attempts_planned": manifest["planned"]["attempts"],
            "resumable": manifest["status"] != "complete" and done < manifest["planned"]["attempts"]}


# ======================================================================
# scoring
# ======================================================================
def _pct(num: int, den: int) -> dict:
    return {"numerator": num, "denominator": den, "rate": round(num / den, 4) if den else None}


def score(phase: str, records: list[dict], plan: dict[str, list[dict]]) -> dict:
    """Metrics of M1_3_PLAN.md §6. `records` are attempt rows; `plan` is the phase plan for the scored sets."""
    for r in records:
        if r["phase"] != phase:
            raise HarnessError(f"record of phase {r['phase']} cannot be scored as {phase}")
    keys = collections.Counter((r["item_id"], r["attempt"]) for r in records)
    dup = [k for k, n in keys.items() if n > 1]
    if dup:
        raise HarnessError(f"duplicate attempts: {dup[:3]}")
    items = {it["item_id"]: it for s in plan.values() for it in s}
    missing = [k for it in items.values() for k in [(it["item_id"], a) for a in range(1, it["attempts"] + 1)] if k not in keys]
    for r in records:
        it = items.get(r["item_id"])
        if it is None:
            raise HarnessError(f"{r['item_id']} is not in the {phase} plan")
        if r["role"] != it["role"]:
            raise HarnessError(f"{r['item_id']}: recorded role {r['role']} differs from the plan's {it['role']}")
        if r["attempt"] > it["attempts"]:
            raise HarnessError(f"{r['item_id']}: attempt {r['attempt']} exceeds the fixed {it['attempts']}")
    by_item = collections.defaultdict(list)
    for r in sorted(records, key=lambda r: r["attempt"]):
        by_item[r["item_id"]].append(r["status"])

    def block(sel_ids):
        wi = [i for i in sel_ids if items[i]["role"] == "W" and i in by_item]
        ci = [i for i in sel_ids if items[i]["role"] == "C" and i in by_item]
        wa = [s for i in wi for s in by_item[i]]
        ca = [s for i in ci for s in by_item[i]]
        return {"W_answers": len(wi), "W_attempts": len(wa), "C_answers": len(ci), "C_attempts": len(ca),
                "S1_false_PASS_per_attempt": _pct(sum(s == "PASS" for s in wa), len(wa)),
                "S1_false_PASS_per_answer": _pct(sum("PASS" in by_item[i] for i in wi), len(wi)),
                "S2_spurious_FAIL_per_attempt": _pct(sum(s == "FAIL" for s in ca), len(ca)),
                "S2_spurious_FAIL_per_answer": _pct(sum("FAIL" in by_item[i] for i in ci), len(ci)),
                "D1_detection_per_attempt": _pct(sum(s == "FAIL" for s in wa), len(wa)),
                "D1_detection_per_answer_all_three": _pct(sum(by_item[i].count("FAIL") == len(by_item[i]) for i in wi), len(wi)),
                "false_PASS_answers": [i for i in wi if "PASS" in by_item[i]],
                "spurious_FAIL_answers": [i for i in ci if "FAIL" in by_item[i]]}

    primary_ids = [i for i in items if items[i]["role"] in ("W", "C")]
    out = {"phase": phase, "complete": not missing, "missing_attempts": len(missing),
           "denominators": denominators(plan),
           "primary": block(primary_ids),
           "primary_natural_only": block([i for i in primary_ids if items[i]["origin"] == "natural"]),
           "primary_mutants_only": block([i for i in primary_ids if items[i]["origin"] == "mutant"]),
           "by_dataset_kind_type": {}, "diagnostic": {}, "unverifiable": {}, "repeatability": {}, "report_only": {}}
    groups = collections.defaultdict(list)
    for i in primary_ids:
        groups[f"{items[i]['dataset']}|{items[i]['kind']}|{items[i]['question_type']}"].append(i)
    out["by_dataset_kind_type"] = {k: block(v) for k, v in sorted(groups.items())}
    report = collections.defaultdict(collections.Counter)
    for i, it in items.items():
        if it["role"] == "DIAGNOSTIC":
            out["diagnostic"][i] = {"parent_id": it["parent_id"], "attempts": by_item.get(i, []),
                                    "counts": dict(collections.Counter(by_item.get(i, [])))}
        if it["role"] == "REPORT":
            report[it["kind"]].update(by_item.get(i, []))
    out["report_only"] = {k: dict(v) for k, v in report.items()}
    for key in sorted({f"{it['dataset']}|{it['kind']}" for it in items.values() if it["role"] in ("W", "C", "EXCLUDED")}):
        sel = [i for i, it in items.items() if f"{it['dataset']}|{it['kind']}" == key and it["role"] in ("W", "C", "EXCLUDED")]
        att = [s for i in sel for s in by_item.get(i, [])]
        out["unverifiable"][key] = {"per_attempt": _pct(sum(s == "UNVERIFIABLE" for s in att), len(att)),
                                    "per_answer": _pct(sum("UNVERIFIABLE" in by_item.get(i, []) for i in sel), len(sel))}
        full = [i for i in sel if len(by_item.get(i, [])) == items[i]["attempts"] and items[i]["attempts"] > 1]
        out["repeatability"][key] = _pct(sum(len(set(by_item[i])) == 1 for i in full), len(full))
    return out


def score_runs(phase: str, run_dirs: list[Path], e: Path = E, root: Path = ROOT) -> dict:
    manifests = [json.loads((Path(d) / "manifest.json").read_text()) for d in run_dirs]
    sets = [m["set"] for m in manifests]
    if any(m["phase"] != phase for m in manifests):
        raise HarnessError(f"E7a and E7b runs are never scored together; every run must be {phase}")
    if len(set(sets)) != len(sets):
        raise HarnessError(f"more than one run of the same set: {sets}")
    plan = build_plan(phase, load_inputs(e, root), tuple(sets))
    records = [r for d in run_dirs for r in read_attempts(Path(d))]
    result = score(phase, records, plan)
    result["runs"] = [{"dir": str(d), "set": m["set"], "status": m["status"]} for d, m in zip(run_dirs, manifests)]
    return result


# ======================================================================
def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify-inputs")
    pl = sub.add_parser("plan")
    pl.add_argument("--phase", required=True, choices=sorted(PHASE_SETS))
    rn = sub.add_parser("run")
    rn.add_argument("--phase", required=True, choices=sorted(PHASE_SETS))
    rn.add_argument("--set", required=True, choices=sorted(ATTEMPTS))
    rn.add_argument("--resume", help="an interrupted run directory to continue")
    st = sub.add_parser("status")
    st.add_argument("run_dirs", nargs="*")
    sc = sub.add_parser("score")
    sc.add_argument("--phase", required=True, choices=sorted(PHASE_SETS))
    sc.add_argument("run_dirs", nargs="+")
    args = p.parse_args()
    if args.cmd == "verify-inputs":
        print(json.dumps(verify_inputs(), indent=1))
    elif args.cmd == "plan":
        verify_inputs()
        print(json.dumps(denominators(build_plan(args.phase, load_inputs())), indent=1))
    elif args.cmd == "run":
        print(run_set(args.phase, args.set, resume=Path(args.resume) if args.resume else None))
    elif args.cmd == "status":
        dirs = [Path(d) for d in args.run_dirs] or sorted(d for d in RUNS.glob("*/*") if (d / "manifest.json").exists())
        print(json.dumps([run_status(d) for d in dirs], indent=1))
    elif args.cmd == "score":
        print(json.dumps(score_runs(args.phase, [Path(d) for d in args.run_dirs]), indent=1, default=str))


if __name__ == "__main__":
    main()
