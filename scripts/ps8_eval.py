#!/usr/bin/env python
"""PS8 evaluation harness (Phase 3 M1.2) - independent measurements of /generate.

Nothing here changes the application. Every run:

  * copies a frozen snapshot of `data/` (taken from git HEAD) into a fresh work directory,
  * starts a SEPARATE backend on port 8001 with AMYPO_DATA_DIR pointing at that copy,
  * points that backend at a recording proxy in front of Ollama (AMYPO_OLLAMA_HOST), so
    every raw model request and response is preserved - including candidates that were
    rejected and regenerated, which /generate's response does not return,
  * calls POST /api/v1/generate once and saves the raw response byte-for-byte,
  * stops the backend and checks that the production `data/` files are byte-identical
    before and after.

`analyze` then computes the metrics from the saved files only, using the application's
own similarity functions and thresholds, so every number can be re-derived later.

Subcommands
  snapshot             freeze data/ from git HEAD (once per campaign)
  run                  one /generate run (--dry-run checks the setup without generating)
  analyze RUN_DIR      (re)compute metrics.json, candidates.json and summary.md
  report RUN_DIR...    one table across runs
  answers RUN_DIR      SEPARATE measurement: answer correctness of the accepted variations
                       (sandbox + reference model). Never mixed into the generation metrics.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import re
import shutil
import socket
import statistics
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROD_DATA = ROOT / "data"
OUT_ROOT = ROOT / "docs" / "ps8_eval"
WORK_ROOT = Path(os.environ.get("TMPDIR", "/tmp")) / "amypo-ps8-eval"
EVAL_PORT = 8001
PROXY_PORT = 11435
OLLAMA = os.environ.get("PS8_EVAL_OLLAMA", "http://127.0.0.1:11434")
MAIN_APP = "http://127.0.0.1:8000"
SEED = "Write a function to reverse a singly linked list."
DOMAIN = "programming"
# Marker and fields of the regeneration prompt (backend/app/ps8/prompt_builder.py).
REGEN_MARK = "REGENERATION - PREVIOUS ATTEMPT WAS REJECTED"
REJECTED_Q = re.compile(r"REJECTED QUESTION:\n(.*?)\n\nWHY IT WAS REJECTED:\n(.*?)\n\nWHAT YOU MUST DO DIFFERENTLY:", re.S)
# A stricter semantic threshold, applied to the accepted set only, to show the margin.
STRICT_SEMANTIC = 0.80


# ======================================================================
# small helpers
# ======================================================================
def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_hashes(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): sha256(p) for p in sorted(root.rglob("*")) if p.is_file()}


def sh(*cmd: str, cwd: Path = ROOT) -> str:
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as exc:  # recorded, never fatal
        return f"<unavailable: {exc}>"


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def http_json(url: str, body: dict | None = None, timeout: float = 10) -> tuple[int, bytes]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception:
        return 0, b""


def norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().strip("`").strip()).lower()


def stats(values: list[float]) -> dict:
    values = [v for v in values if isinstance(v, (int, float))]
    if not values:
        return {"n": 0}
    return {"n": len(values), "min": round(min(values), 4), "median": round(statistics.median(values), 4),
            "max": round(max(values), 4), "mean": round(statistics.fmean(values), 4)}


def die(msg: str) -> None:
    print(f"ps8_eval: {msg}", file=sys.stderr)
    sys.exit(2)


def load_bank_questions(raw: str) -> list[str]:
    data = json.loads(raw)
    items = data if isinstance(data, list) else (data.get("questions") or data.get("items") or [])
    return [q.get("question", "") for q in items if isinstance(q, dict) and q.get("question")]


# ======================================================================
# snapshot: data/ frozen from git HEAD
# ======================================================================
def head_sha() -> str:
    return sh("git", "rev-parse", "HEAD")


def snapshot_dir(sha: str) -> Path:
    return WORK_ROOT / "snapshot" / sha


def cmd_snapshot(_args) -> Path:
    sha = head_sha()
    dest = snapshot_dir(sha)
    if (dest / "data").is_dir():
        print(f"snapshot exists: {dest}")
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    # The COMMITTED data, not the working tree (which may hold uncommitted app data).
    tar_bytes = subprocess.run(["git", "archive", "--format=tar", sha, "data"], cwd=ROOT,
                               capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        tar.extractall(dest, filter="data")
    manifest = {"git_sha": sha, "created": utc(), "source": f"git archive {sha} data",
                "files": tree_hashes(dest / "data")}
    (dest / "snapshot_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"snapshot created: {dest} ({len(manifest['files'])} files)")
    return dest


# ======================================================================
# recording proxy in front of Ollama
# ======================================================================
class _Recorder:
    def __init__(self, path: Path):
        self.path, self.lock, self.seq = path, threading.Lock(), 0

    def write(self, record: dict) -> None:
        with self.lock:
            self.seq += 1
            record["seq"] = self.seq
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _try_json(raw: bytes | None):
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return {"_raw": raw.decode("utf-8", "replace")}


def start_proxy(captures: Path, port: int = PROXY_PORT) -> ThreadingHTTPServer:
    recorder = _Recorder(captures)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):  # quiet
            pass

        def _forward(self, method: str):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            t0 = time.time()
            req = urllib.request.Request(OLLAMA + self.path, data=body, method=method,
                                         headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
            try:
                with urllib.request.urlopen(req, timeout=1800) as resp:
                    status, payload, ctype = resp.status, resp.read(), resp.headers.get("Content-Type", "application/json")
            except urllib.error.HTTPError as exc:
                status, payload, ctype = exc.code, exc.read(), "application/json"
            except Exception as exc:
                status, payload, ctype = 502, json.dumps({"error": f"proxy: {exc}"}).encode(), "application/json"
            record = {"method": method, "path": self.path, "status": status, "t_start": t0, "t_end": time.time()}
            if self.path.startswith("/api/generate"):
                # The raw model I/O, exactly as exchanged.
                record["request"] = _try_json(body)
                record["response"] = _try_json(payload)
            recorder.write(record)
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            self._forward("GET")

        def do_POST(self):
            self._forward("POST")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ======================================================================
# run: one isolated /generate call
# ======================================================================
def machine_info() -> dict:
    return {
        "platform": platform.platform(),
        "hw_model": sh("sysctl", "-n", "hw.model"),
        "cpu": sh("sysctl", "-n", "machdep.cpu.brand_string"),
        "memory_bytes": sh("sysctl", "-n", "hw.memsize"),
        "power": sh("pmset", "-g", "batt"),
        "low_power_mode": next((l.strip() for l in sh("pmset", "-g").splitlines() if "lowpowermode" in l), "<unknown>"),
        "python": sys.version.split()[0],
    }


def ollama_info(model: str | None) -> dict:
    info: dict = {"host": OLLAMA}
    st, body = http_json(f"{OLLAMA}/api/version")
    info["version"] = json.loads(body).get("version") if st == 200 else f"<HTTP {st}>"
    st, body = http_json(f"{OLLAMA}/api/tags")
    if st == 200:
        for m in json.loads(body).get("models", []):
            if m.get("name") == model:
                info.update({"model": model, "digest": m.get("digest"), "details": m.get("details")})
    # Every matching process: a launching shell can match "ollama serve" before the server does.
    found: dict[str, str] = {}
    for pid in sh("pgrep", "-f", "ollama serve").split():
        found.update(re.findall(r"\b(OLLAMA_[A-Z_]+)=(\S+)", sh("ps", "eww", "-o", "command=", "-p", pid)))
    info["process_env"] = found or "no OLLAMA_* set (Ollama defaults)"
    return info


def cmd_run(args) -> Path | None:
    if args.count == 60 and not args.allow_60:
        die("count 60 is locked until it is explicitly approved (--allow-60)")
    dirty = sh("git", "status", "--porcelain", "--", "backend", "requirements.txt")
    if dirty and not args.allow_dirty:
        die(f"backend code differs from HEAD, so the run would not match its recorded SHA:\n{dirty}")
    for port in (EVAL_PORT, PROXY_PORT):
        if not port_free(port):
            die(f"port {port} is in use")
    st, _ = http_json(f"{OLLAMA}/api/tags")
    if st != 200:
        die(f"Ollama is not reachable at {OLLAMA}")
    st, body = http_json(f"{MAIN_APP}/api/v1/jobs", timeout=3)
    if st == 200 and any(j.get("status") in {"queued", "running"} for j in json.loads(body).get("jobs", [])):
        die("a generation job is running in the main app on :8000 - it would share Ollama and distort timings")

    sha = head_sha()
    snap = snapshot_dir(sha)
    if not (snap / "data").is_dir():
        die("no snapshot for this commit - run `ps8_eval.py snapshot` first")
    run_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{args.label}"
    run_dir = (Path(args.out_root) if args.out_root else OUT_ROOT) / run_id
    work = WORK_ROOT / "runs" / run_id
    run_dir.mkdir(parents=True)
    shutil.copytree(snap / "data", work / "data")          # a fresh copy, for this run only
    bank_file = work / "data" / "question_bank.json"
    if args.bank == "empty":
        # The test condition, not app data: start from no stored questions (same file shape).
        shape = json.loads(bank_file.read_text())
        bank_file.write_text(json.dumps({**shape, "questions": []} if isinstance(shape, dict) else [], indent=2))
    bank_size = len(load_bank_questions(bank_file.read_text()))
    prod_before = tree_hashes(PROD_DATA)

    env = {**os.environ, "AMYPO_DATA_DIR": str(work / "data"),
           "AMYPO_OLLAMA_HOST": f"http://127.0.0.1:{PROXY_PORT}",
           "AMYPO_GENERATION_CONCURRENCY": str(args.concurrency), "PYTHONUNBUFFERED": "1"}
    overrides = {k: env[k] for k in ("AMYPO_DATA_DIR", "AMYPO_OLLAMA_HOST", "AMYPO_GENERATION_CONCURRENCY")}
    # The backend's effective configuration, resolved exactly as the backend resolves it.
    settings_json = subprocess.run(
        [sys.executable, "-c", "from backend.app.config import settings; print(settings.model_dump_json(indent=2))"],
        cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout
    (run_dir / "settings.json").write_text(settings_json)
    model = json.loads(settings_json).get("ollama_model")

    proxy = start_proxy(run_dir / "ollama_captures.jsonl")
    log = (run_dir / "backend.log").open("w")
    backend = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app",
                                "--host", "127.0.0.1", "--port", str(EVAL_PORT)],
                               cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    manifest: dict = {"label": args.label, "run_id": run_id, "started": utc(), "git_sha": sha,
                      "backend_code_clean": not dirty, "seed": args.seed, "domain": args.domain,
                      "bank": args.bank, "bank_size": bank_size,
                      "snapshot": str(snap),
                      "snapshot_files": json.loads((snap / "snapshot_manifest.json").read_text())["files"],
                      "work_data_dir": str(work / "data"), "eval_backend": f"http://127.0.0.1:{EVAL_PORT}",
                      "proxy": f"http://127.0.0.1:{PROXY_PORT} -> {OLLAMA}", "env_overrides": overrides,
                      "machine": machine_info(), "ollama": ollama_info(model), "dry_run": args.dry_run}
    try:
        deadline, health = time.time() + 240, None
        while time.time() < deadline:
            st, body = http_json(f"http://127.0.0.1:{EVAL_PORT}/api/v1/health", timeout=5)
            if st == 200:
                health = json.loads(body)
                break
            if backend.poll() is not None:
                raise RuntimeError("the evaluation backend exited during startup - see backend.log")
            time.sleep(2)
        if health is None:
            raise RuntimeError("the evaluation backend did not become healthy in 240 s")
        (run_dir / "health.json").write_text(json.dumps(health, indent=2))
        if health.get("ollama", {}).get("host") != overrides["AMYPO_OLLAMA_HOST"]:
            raise RuntimeError("the evaluation backend is not using the recording proxy")

        request = {"seed_question": args.seed, "domain": args.domain, "count": args.count}
        (run_dir / "request.json").write_text(json.dumps(request, indent=2))
        if args.dry_run:
            print("dry run: setup verified, no generation requested")
        else:
            t0 = time.time()
            st, raw = http_json(f"http://127.0.0.1:{EVAL_PORT}/api/v1/generate", request, timeout=args.timeout)
            manifest.update({"http_status": st, "wall_s": round(time.time() - t0, 2)})
            (run_dir / "response.json").write_bytes(raw)          # byte-for-byte
    except Exception as exc:
        manifest["error"] = str(exc)
        print(f"ps8_eval: {exc}", file=sys.stderr)
    finally:
        backend.terminate()
        try:
            backend.wait(timeout=20)
        except subprocess.TimeoutExpired:
            backend.kill()
        log.close()
        proxy.shutdown()
        proxy.server_close()      # release the port, not just stop serving
        work_after = tree_hashes(work / "data")
        manifest.update({
            "finished": utc(),
            "production_data_unchanged": tree_hashes(PROD_DATA) == prod_before,
            "work_data_changed_files": sorted(k for k, v in work_after.items() if manifest["snapshot_files"].get(k) != v),
        })
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    if not manifest["production_data_unchanged"]:
        die("PRODUCTION data/ CHANGED during the run - stop and investigate")
    print(f"run dir: {run_dir}")
    if not args.dry_run and "error" not in manifest and manifest.get("http_status") == 200:
        cmd_analyze(argparse.Namespace(run_dir=str(run_dir)))
    return run_dir


# ======================================================================
# analyze: metrics from the saved files only
# ======================================================================
def parse_model_output(text: str) -> dict | None:
    """The candidate JSON in a raw model response, leniently (code fences, extra prose)."""
    if not text:
        return None
    for chunk in (text, re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)):
        try:
            obj = json.loads(chunk)
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    m = re.search(r'"question"\s*:\s*"((?:[^"\\]|\\.)*)"', text, re.S)
    if m:
        try:
            return {"question": json.loads(f'"{m.group(1)}"'), "_partial": True}
        except Exception:
            return None
    return None


def extract_candidates(captures: list[dict]) -> tuple[list[dict], dict]:
    """Every question the model produced, in completion order, with regeneration lineage.

    A candidate-generation call is one whose prompt asks for an `answer_key` (generation,
    regeneration and parse-retry prompts all do; seed-parsing prompts do not)."""
    cands: list[dict] = []
    calls = {"generate_calls": 0, "unparseable_outputs": 0, "other_model_calls": 0,
             "model_total_duration_s": 0.0, "model_eval_tokens": 0}
    for rec in sorted((c for c in captures if c.get("path", "").startswith("/api/generate")), key=lambda c: c["t_end"]):
        calls["generate_calls"] += 1
        resp = rec.get("response") if isinstance(rec.get("response"), dict) else {}
        calls["model_total_duration_s"] += (resp.get("total_duration") or 0) / 1e9
        calls["model_eval_tokens"] += resp.get("eval_count") or 0
        prompt = (rec.get("request") or {}).get("prompt") or ""
        if "answer_key" not in prompt:
            calls["other_model_calls"] += 1
            continue
        out = parse_model_output(resp.get("response") or "")
        if not (out and isinstance(out.get("question"), str) and out["question"].strip()):
            calls["unparseable_outputs"] += 1
            continue
        m = REJECTED_Q.search(prompt) if REGEN_MARK in prompt else None
        cands.append({"idx": len(cands), "seq": rec["seq"], "t_end": rec["t_end"],
                      "kind": "regeneration" if REGEN_MARK in prompt else "first_attempt",
                      "question": out["question"].strip(), "partial_parse": bool(out.get("_partial")),
                      "parent_question": m.group(1).strip() if m else None,
                      "rejection_reasons": [l.strip(" -") for l in m.group(2).splitlines() if l.strip()] if m else []})
    first_seen: dict[str, int] = {}
    for c in cands:
        first_seen.setdefault(norm(c["question"]), c["idx"])
    for c in cands:
        c["parent_idx"] = first_seen.get(norm(c["parent_question"])) if c["parent_question"] else None
    calls["model_total_duration_s"] = round(calls["model_total_duration_s"], 1)
    return cands, calls


def duplicate_detail(texts: list[str], sem_max: float, lex_max: float, sim) -> list[dict]:
    """The application's formula (compute_duplicate_rate), per item: item i is a duplicate
    if ANY earlier item j has MiniLM similarity >= sem_max OR Jaccard >= lex_max."""
    from backend.app.core.text_utils import jaccard

    detail = []
    for i in range(len(texts)):
        hit = None
        for j in range(i):
            s, l = float(sim[i][j]), jaccard(texts[i], texts[j])
            if s >= sem_max or l >= lex_max:
                hit = {"dup": True, "match": j, "semantic": round(s, 4), "lexical": round(l, 4)}
                break
        detail.append(hit or {"dup": False, "match": None})
    return detail


def rate(detail: list[dict]) -> float:
    return round(sum(d["dup"] for d in detail) / len(detail), 4) if len(detail) >= 2 else 0.0


def ancestors(cands: list[dict], i: int) -> set[int]:
    seen, cur = set(), cands[i].get("parent_idx")
    while cur is not None and cur not in seen:
        seen.add(cur)
        cur = cands[cur].get("parent_idx")
    return seen


REASON_CATEGORIES = [
    ("duplicate", r"similarity too high|duplicate"),
    ("paraphrase_of_seed", r"paraphrase|meaningful|too similar to the seed"),
    ("concept_or_objective", r"concept|objective|drift|anchor|required element|contract"),
    ("difficulty", r"difficulty"),
    ("solution_method", r"method"),
    ("answer_key", r"answer key|answer_key|not code|prose"),
    ("strategy", r"strategy"),
]


def categorise(reason: str) -> str:
    for name, pat in REASON_CATEGORIES:
        if re.search(pat, reason, re.I):
            return name
    return "other"


def use_cached_models_offline() -> None:
    """This process's own analysis must never wait on the network: load the already-cached
    models without asking the Hugging Face Hub for updates (a stalled Hub request has no
    timeout). Set only in this process - never in the evaluation backend's environment."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"


def cmd_analyze(args) -> dict:
    use_cached_models_offline()
    from backend.app.core.embeddings import embeddings
    from backend.app.core.text_utils import jaccard

    run_dir = Path(args.run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    settings = json.loads((run_dir / "settings.json").read_text())
    try:
        resp = json.loads((run_dir / "response.json").read_bytes())
    except Exception:
        die("response.json is not JSON - see the raw file")
    cap_path = run_dir / "ollama_captures.jsonl"
    captures = [json.loads(l) for l in cap_path.read_text().splitlines() if l.strip()] if cap_path.exists() else []
    sem_max, lex_max = settings["duplicate_semantic_max"], settings["duplicate_lexical_max"]
    accepted, rejected = resp.get("variations", []), resp.get("rejected", [])

    # ---- PS8 contract ----
    contract_errors = [f"variation {i}: {f}" for i, v in enumerate(accepted)
                       for f, ok in (("question", isinstance(v.get("question"), str) and bool(v["question"].strip())),
                                     ("answer_key", isinstance(v.get("answer_key"), str)),
                                     ("difficulty", isinstance(v.get("difficulty"), (int, float)) and 0 <= v["difficulty"] <= 1))
                       if not ok]
    if not isinstance(resp.get("duplicate_rate"), (int, float)):
        contract_errors.append("duplicate_rate missing")

    # ---- the independent duplicate rate, over ALL candidates ----
    cands, calls = extract_candidates(captures)
    texts = [c["question"] for c in cands]
    dup: dict = {"thresholds": {"semantic_ge": sem_max, "lexical_jaccard_ge": lex_max}, "order": "model completion time"}
    if len(texts) >= 2:
        sim = embeddings.similarity_matrix(texts, texts)
        detail = duplicate_detail(texts, sem_max, lex_max, sim)
        lineage = sum(1 for i, d in enumerate(detail) if d["dup"] and d["match"] in ancestors(cands, i))
        dups = sum(d["dup"] for d in detail)
        sym = sum(1 for i in range(len(texts)) if any(
            j != i and (float(sim[i][j]) >= sem_max or jaccard(texts[i], texts[j]) >= lex_max) for j in range(len(texts))))
        first_idx = [i for i, c in enumerate(cands) if c["kind"] == "first_attempt"]
        first_detail = duplicate_detail([texts[i] for i in first_idx], sem_max, lex_max,
                                        [[sim[i][j] for j in first_idx] for i in first_idx])
        dup.update({
            "all_candidates": {"n": len(texts), "duplicates": dups, "rate": rate(detail),
                               "of_which_match_own_lineage": lineage, "of_which_match_another_candidate": dups - lineage},
            "all_candidates_symmetric": {"n": len(texts), "in_any_duplicate_pair": sym, "rate": round(sym / len(texts), 4)},
            "first_attempts_only": {"n": len(first_idx), "rate": rate(first_detail)},
        })
        for c, d in zip(cands, detail):
            c["duplicate_of_earlier"] = d
    acc_texts = [v["question"] for v in accepted]
    acc_rate = strict_rate = 0.0
    nn: list[float] = []
    if len(acc_texts) >= 2:
        acc_sim = embeddings.similarity_matrix(acc_texts, acc_texts)
        acc_rate = rate(duplicate_detail(acc_texts, sem_max, lex_max, acc_sim))
        strict_rate = rate(duplicate_detail(acc_texts, STRICT_SEMANTIC, lex_max, acc_sim))
        nn = [max(float(acc_sim[i][j]) for j in range(len(acc_texts)) if j != i) for i in range(len(acc_texts))]
    # The bank the run actually de-duplicated against: none for an empty-bank run.
    if manifest.get("bank") == "empty":
        bank = []
    else:
        snap_bank = Path(manifest["snapshot"]) / "data" / "question_bank.json"
        bank_raw = snap_bank.read_text() if snap_bank.exists() else sh("git", "show", f"{manifest['git_sha']}:data/question_bank.json")
        bank = load_bank_questions(bank_raw) if bank_raw.startswith(("[", "{")) else []

    def near(refs: list[str]) -> int:
        if not texts or not refs:
            return 0
        m = embeddings.similarity_matrix(texts, refs)
        return sum(1 for i, t in enumerate(texts)
                   if any(float(m[i][j]) >= sem_max or jaccard(t, r) >= lex_max for j, r in enumerate(refs)))

    dup.update({
        "returned_by_api": resp.get("duplicate_rate"),
        "accepted_recomputed": {"n": len(acc_texts), "rate": acc_rate, "matches_api": acc_rate == resp.get("duplicate_rate")},
        "accepted_strict_margin": {"semantic_ge": STRICT_SEMANTIC, "lexical_jaccard_ge": lex_max, "rate": strict_rate},
        "accepted_nearest_neighbour_similarity": stats(nn),
        "candidates_near_duplicate_of_seed": near([manifest.get("seed") or SEED]),
        "candidates_near_duplicate_of_stored_bank": near(bank),
        "stored_bank_size": len(bank),
    })

    # ---- capture integrity: every question the API returned must be in the capture ----
    captured = {norm(t) for t in texts}
    returned = [v["question"] for v in accepted] + [r.get("question", "") for r in rejected] + \
               [e.get("question", "") for r in rejected for e in r.get("earlier_attempts", [])]
    returned = [t for t in returned if t]
    missing = [t for t in returned if norm(t) not in captured]

    # ---- per-check results ----
    sv = [v.get("structural_validation") or {} for v in accepted]
    checks = [s.get("checks") or {} for s in sv]
    count = lambda pred: sum(1 for c in checks if pred(c))
    diff_scores = [v.get("difficulty") for v in accepted]
    reasons = [r for c in cands for r in c["rejection_reasons"]] + [r for x in rejected for r in x.get("reasons", [])]
    hist: dict[str, int] = {}
    for r in reasons:
        hist[categorise(r)] = hist.get(categorise(r), 0) + 1
    dist = lambda key: {k: sum(1 for v in accepted if (v.get(key) or "none") == k)
                        for k in sorted({v.get(key) or "none" for v in accepted})}
    wall = manifest.get("wall_s")

    metrics = {
        "run_id": manifest["run_id"], "label": manifest["label"], "git_sha": manifest["git_sha"],
        "condition": {"bank": manifest.get("bank", "snapshot"), "bank_size": manifest.get("bank_size", len(bank)),
                      "seed": manifest.get("seed"), "domain": manifest.get("domain")},
        "model": {"name": settings.get("ollama_model"), "digest": manifest["ollama"].get("digest"),
                  "ollama_version": manifest["ollama"].get("version"), "ollama_env": manifest["ollama"].get("process_env"),
                  **{k: settings.get(k) for k in ("generation_temperature", "generation_top_p", "regeneration_temperature",
                                                  "generation_concurrency", "max_regeneration_attempts")}},
        "thresholds": {k: settings.get(k) for k in ("duplicate_semantic_max", "duplicate_lexical_max", "concept_min_overlap",
                                                    "concept_min_semantic", "difficulty_tolerance")},
        "time": {"wall_s": wall, "timings_ms": resp.get("timings_ms"),
                 "s_per_accepted": round(wall / len(accepted), 2) if accepted and wall else None,
                 "stage3_target_60_in_300s_met": (len(accepted) >= 60 and wall < 300) if resp.get("requested_count") == 60 and wall else None,
                 **{k: calls[k] for k in ("generate_calls", "model_total_duration_s", "model_eval_tokens")}},
        "counts": {"requested": resp.get("requested_count"), "generated_count_api": resp.get("generated_count"),
                   "accepted": len(accepted), "rejected_final": len(rejected),
                   "regeneration_attempts": resp.get("regeneration_attempts"),
                   "regenerated_accepted": resp.get("regenerated_accepted"),
                   "captured_candidates": len(cands),
                   "captured_first_attempts": sum(c["kind"] == "first_attempt" for c in cands),
                   "captured_regenerations": sum(c["kind"] == "regeneration" for c in cands),
                   "unparseable_model_outputs": calls["unparseable_outputs"],
                   "other_model_calls": calls["other_model_calls"]},
        "duplicates": dup,
        "difficulty": {"seed_score": (resp.get("seed_metadata") or {}).get("difficulty_score"),
                       "matched": count(lambda c: (c.get("difficulty") or {}).get("matched")),
                       "abs_delta": stats([abs(s.get("difficulty_delta") or 0) for s in sv]),
                       "variation_scores": stats(diff_scores), "distinct_scores": len(set(diff_scores)),
                       "rejection_reasons_difficulty": hist.get("difficulty", 0)},
        "concept": {"preserved": count(lambda c: (c.get("concept") or {}).get("preserved")),
                    "keyword_overlap": stats([(c.get("concept") or {}).get("keyword_overlap") for c in checks]),
                    "semantic_to_objective": stats([(c.get("concept") or {}).get("semantic_similarity_to_objective") for c in checks]),
                    "rejection_reasons_concept": hist.get("concept_or_objective", 0)},
        "answer_key_availability": {"present_nonempty": sum(1 for v in accepted if (v.get("answer_key") or "").strip()),
                                    "is_code": count(lambda c: (c.get("answer_key") or {}).get("has_code")),
                                    "substantive": count(lambda c: (c.get("answer_key") or {}).get("substantive")),
                                    "with_test_cases": sum(1 for v in accepted if v.get("test_cases")),
                                    "note": "availability and form only; correctness is the separate `answers` measurement"},
        "validation": {"accepted_checks_passed": {
                           "concept": count(lambda c: (c.get("concept") or {}).get("preserved")),
                           "difficulty": count(lambda c: (c.get("difficulty") or {}).get("matched")),
                           "not_duplicate": count(lambda c: (c.get("duplicate") or {}).get("is_duplicate") is False),
                           "meaningful_variation": count(lambda c: (c.get("variation") or {}).get("meaningful")),
                           "method_in_answer": count(lambda c: (c.get("method") or {}).get("used_in_answer")),
                           "strategy_followed": sum(1 for s in sv if s.get("strategy_followed"))},
                       "rejection_reason_categories": dict(sorted(hist.items(), key=lambda kv: -kv[1])),
                       "rejection_reasons_total": len(reasons)},
        "distribution": {"strategy": dist("variation_strategy"), "method": dist("solution_method")},
        "contract_errors": contract_errors,
        "integrity": {"returned_questions": len(returned), "missing_from_capture": len(missing),
                      "missing_examples": missing[:3], "production_data_unchanged": manifest.get("production_data_unchanged"),
                      "work_data_changed_files": manifest.get("work_data_changed_files")},
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))
    (run_dir / "candidates.json").write_text(json.dumps(cands, indent=2, ensure_ascii=False))
    (run_dir / "summary.md").write_text(summary_md(metrics))
    print(summary_md(metrics))
    return metrics


def summary_md(m: dict) -> str:
    d, c = m["duplicates"], m["counts"]
    ac = d.get("all_candidates", {})
    return "\n".join([
        f"# PS8 run {m['label']} ({m['run_id']})", "",
        f"Code `{m['git_sha'][:7]}` · model {m['model']['name']} ({(m['model']['digest'] or '')[:12]}) · "
        f"concurrency {m['model']['generation_concurrency']} · Ollama env: {m['model']['ollama_env']} · "
        f"bank: {m.get('condition', {}).get('bank', 'snapshot')} ({m.get('condition', {}).get('bank_size')} questions)", "",
        "| Metric | Value |", "|---|---|",
        f"| Wall time | {m['time']['wall_s']} s ({m['time']['s_per_accepted']} s per accepted) |",
        f"| Requested / accepted / rejected | {c['requested']} / {c['accepted']} / {c['rejected_final']} |",
        f"| Regeneration attempts / recovered | {c['regeneration_attempts']} / {c['regenerated_accepted']} |",
        f"| Captured candidates (first / regenerated) · unparseable | {c['captured_candidates']} "
        f"({c['captured_first_attempts']} / {c['captured_regenerations']}) · {c['unparseable_model_outputs']} |",
        f"| **Duplicate rate, all candidates (primary)** | **{ac.get('rate')}** ({ac.get('duplicates')} of {ac.get('n')}; "
        f"{ac.get('of_which_match_own_lineage')} match their own lineage) |",
        f"| Duplicate rate, all candidates, symmetric | {d.get('all_candidates_symmetric', {}).get('rate')} |",
        f"| Duplicate rate, first attempts only | {d.get('first_attempts_only', {}).get('rate')} |",
        f"| Duplicate rate returned by the API (accepted only) | {d['returned_by_api']} (recomputed {d['accepted_recomputed']['rate']}) |",
        f"| Accepted at the strict margin (semantic ≥ {STRICT_SEMANTIC}) | {d['accepted_strict_margin']['rate']} |",
        f"| Candidates near-duplicating the seed / the stored bank | {d['candidates_near_duplicate_of_seed']} / {d['candidates_near_duplicate_of_stored_bank']} |",
        f"| Difficulty matched / distinct scores | {m['difficulty']['matched']} / {m['difficulty']['distinct_scores']} |",
        f"| Concept preserved | {m['concept']['preserved']} |",
        f"| Answer key present / code | {m['answer_key_availability']['present_nonempty']} / {m['answer_key_availability']['is_code']} |",
        f"| Strategies | {m['distribution']['strategy']} |",
        f"| Methods | {m['distribution']['method']} |",
        f"| Rejection reasons | {m['validation']['rejection_reason_categories']} |",
        f"| Contract errors | {len(m['contract_errors'])} |",
        f"| Capture integrity (returned questions missing from the capture) | {m['integrity']['missing_from_capture']} |",
        f"| Production data unchanged | {m['integrity']['production_data_unchanged']} |",
        "",
    ])


# ======================================================================
# report: one table across runs
# ======================================================================
def cmd_report(args) -> None:
    rows = ["| Run | Bank | Requested | Accepted | Rejected | Wall (s) | Dup all (primary) | Dup symmetric | Dup API | "
            "Difficulty | Concept | Key is code | Regen / recovered |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for rd in args.run_dirs:
        p = Path(rd) / "metrics.json"
        if not p.exists():
            continue
        m = json.loads(p.read_text())
        c, d = m["counts"], m["duplicates"]
        cond = m.get("condition", {"bank": "snapshot", "bank_size": 22})
        rows.append(f"| {m['label']} | {cond['bank']} ({cond['bank_size']}) | {c['requested']} | {c['accepted']} | {c['rejected_final']} | {m['time']['wall_s']} | "
                    f"{d.get('all_candidates', {}).get('rate')} | {d.get('all_candidates_symmetric', {}).get('rate')} | "
                    f"{d['returned_by_api']} | {m['difficulty']['matched']}/{c['accepted']} | {m['concept']['preserved']}/{c['accepted']} | "
                    f"{m['answer_key_availability']['is_code']}/{c['accepted']} | {c['regeneration_attempts']} / {c['regenerated_accepted']} |")
    print("\n".join(rows))


# ======================================================================
# answers: the SEPARATE answer-correctness measurement
# ======================================================================
def cmd_answers(args) -> None:
    run_dir = Path(args.run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    if not port_free(PROXY_PORT):
        die(f"port {PROXY_PORT} is in use")
    work = WORK_ROOT / "answers" / manifest["run_id"]
    shutil.copytree(Path(manifest["snapshot"]) / "data", work / "data", dirs_exist_ok=True)
    os.environ["AMYPO_DATA_DIR"] = str(work / "data")      # before any backend import
    os.environ["AMYPO_OLLAMA_HOST"] = f"http://127.0.0.1:{PROXY_PORT}"
    use_cached_models_offline()
    # New files only: the campaign's answers.json / answers_captures.jsonl stay untouched,
    # and an earlier answers_v2.json is never overwritten.
    stamp = "" if not (run_dir / "answers_v2.json").exists() else "_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = run_dir / f"answers_v2{stamp}.json"
    proxy = start_proxy(run_dir / f"answers_v2{stamp}_captures.jsonl")
    attempts = []
    try:
        from backend.app.answers import reference as refs
        from backend.app.answers.validator import validate_answer
        from backend.app.config import settings
        from backend.app.schemas import Candidate, SeedMetadata

        resp = json.loads((run_dir / "response.json").read_text())
        seed = SeedMetadata(**resp["seed_metadata"])
        for attempt in range(1, args.repeat + 1):
            # Each attempt is independent: drop the in-process reference cache, so every
            # attempt asks for its own references (cross-run variation is what is measured).
            refs._cache.clear()
            results = []
            for v in resp.get("variations", []):
                cand = Candidate(id=v["id"], question=v["question"], answer_key=v["answer_key"], domain=v["domain"],
                                 topic=v["topic"], subtopic=v.get("subtopic"), difficulty=v["difficulty_label"],
                                 difficulty_score=v["difficulty"], question_type=v["question_type"],
                                 learning_objective=v["learning_objective"], test_cases=v.get("test_cases", []),
                                 variation_strategy=v["variation_strategy"], strategy_label=v.get("strategy_label", ""),
                                 solution_method=v.get("solution_method"))
                av = validate_answer(cand, seed, None)   # reliability=None: no PS2 input, by design
                # The COMPLETE result of this verification attempt, evidence included.
                results.append({"id": v["id"], "status": av.status, "answer_validation": av.model_dump(mode="json")})
            attempts.append({"attempt": attempt, "finished": utc(), "results": results})
            print(f"attempt {attempt}/{args.repeat}: "
                  f"{ {s: sum(r['status'] == s for r in results) for s in sorted({r['status'] for r in results})} }", flush=True)
    finally:
        proxy.shutdown()
        proxy.server_close()      # release the port, not just stop serving
    per_id = {r["id"]: [a["results"][k]["status"] for a in attempts] for k, r in enumerate(attempts[0]["results"])} \
        if attempts else {}
    out = {"run_id": manifest["run_id"], "measured": utc(), "repeat": args.repeat,
           "checker": {"sandbox_image": settings.sandbox_image},
           "summary": {"per_attempt_status_counts": [
                           {s: sum(r["status"] == s for r in a["results"]) for s in sorted({r["status"] for r in a["results"]})}
                           for a in attempts],
                       "per_id_statuses": per_id,
                       "identical_across_attempts": sum(len(set(s)) == 1 for s in per_id.values()),
                       "n": len(per_id)},
           "attempts": attempts,
           "note": ("Separate from the generation metrics. reliability=None, so grounding-type checks get no PS2 "
                    "input. Every attempt's complete AnswerValidation is kept, evidence included.")}
    out_path.write_text(json.dumps(out, indent=2))
    print(json.dumps({"file": str(out_path), **out["summary"]}, indent=2))


# ======================================================================
def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("snapshot")
    r = sub.add_parser("run")
    r.add_argument("--label", required=True)
    r.add_argument("--count", type=int, required=True, choices=[10, 15, 30, 60])
    r.add_argument("--seed", default=SEED)
    r.add_argument("--domain", default=DOMAIN)
    r.add_argument("--concurrency", type=int, default=4)
    r.add_argument("--bank", choices=["snapshot", "empty"], default="snapshot",
                   help="de-duplicate against the snapshot's stored questions, or start from an empty bank")
    r.add_argument("--timeout", type=int, default=5400)
    r.add_argument("--out-root", help="write the run directory here instead of docs/ps8_eval/")
    r.add_argument("--dry-run", action="store_true", help="start and check everything, but do not generate")
    r.add_argument("--allow-60", action="store_true", help="unlock count 60 (requires explicit approval)")
    r.add_argument("--allow-dirty", action="store_true")
    a = sub.add_parser("analyze")
    a.add_argument("run_dir")
    rp = sub.add_parser("report")
    rp.add_argument("run_dirs", nargs="+")
    an = sub.add_parser("answers")
    an.add_argument("run_dir")
    an.add_argument("--repeat", type=int, default=1,
                    help="independent verification attempts; each one is saved complete in answers_v2.json")
    args = p.parse_args()
    if args.cmd != "answers":
        # Analysis imports app modules in this process: keep every data path off production.
        os.environ.setdefault("AMYPO_DATA_DIR", str(WORK_ROOT / "analysis_data"))
        Path(os.environ["AMYPO_DATA_DIR"]).mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    {"snapshot": cmd_snapshot, "run": cmd_run, "analyze": cmd_analyze, "report": cmd_report, "answers": cmd_answers}[args.cmd](args)


if __name__ == "__main__":
    main()
