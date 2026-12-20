"""Model-free replay of the E7a evaluation (E1.3): re-run the answer verifier of a working tree on every E7a
attempt, answering every model call from the responses E7a recorded in captures.jsonl.

    python scripts/e13_replay.py [--code-root DIR] [--evidence DIR] [--sets r2,mutants] [--items ID,ID] [--limit N]
                                 [--sandbox-image IMAGE] [--out DIR]
    python scripts/e13_replay.py --rescore OUT_DIR     (rebuild compare.json of an existing replay, no re-run)

What it does
  * Loads the FROZEN harness (scripts/e13_eval.py of the main checkout, read-only, via importlib) to verify the
    frozen inputs and rebuild the exact E7a plan (items, roles, candidates, attempt-major order); the verifier
    is the harness's own `real_verifier()` wiring, but it imports `backend.app` from --code-root, so the
    verifier code under test is that tree's.
  * Each set runs in its own worker process (as each E7a set did), with an isolated temporary data directory
    built from the committed data/ of the E7a commit (hashes checked against the E7a manifest), the reference
    cache cleared at each attempt boundary exactly as the harness did, and cleared again where E7a's process
    was restarted (manifest "resumed" events), because a restart empties that in-process cache.
  * The worker serves the Ollama API from a local server; the app's Ollama host points at it. /api/generate
    is matched on the EXACT request body (model, prompt, system, options incl. seed/temperature/num_predict/
    top_p, format, stream) against the recorded requests of the same set:
        1. a recording made during the same (item, attempt) of E7a (assigned by time window), in recorded
           order; if this attempt's identical recordings are used up, the last one is served again;
        2. otherwise any recording of the set with the identical body (same attempt number first);
        3. otherwise a MISS: HTTP 404, so the client raises OllamaUnavailable (a miss can only make the
           verifier under-decide), logged to misses.jsonl with the prompt's first 200 characters.
    Nothing is ever sent to a real Ollama.
  * Output (default <code-root>/replay_out/<UTC timestamp>/): attempts.jsonl (E7a schema), misses.jsonl,
    served.jsonl (how each model request was answered) and compare.json (per (item, attempt) E7a vs replay
    status, every verdict change, the harness `score` of the replay and of the matching E7a records).

Exit status: 0 when every replayed verdict equals E7a and there are no misses, 1 otherwise, 2 on a setup error.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT_ROOT = Path(__file__).resolve().parents[1]
MAIN_CHECKOUT = Path(__file__).resolve().parents[1]  # the checkout this script lives in
DEFAULT_EVIDENCE = MAIN_CHECKOUT / "docs" / "e13_eval"
DEFAULT_HARNESS = MAIN_CHECKOUT / "scripts" / "e13_eval.py"
DEFAULT_IMAGE = os.environ.get("AMYPO_SANDBOX_IMAGE", "amypo-sandbox:2")
PHASE = "E7a"
SETS = ("r1_exec", "r1_report", "r2", "mutants")
# Fields that measure time, not behaviour: ignored (at any depth) when the details of a verdict are compared.
VOLATILE = {"execution_time_ms", "timings_ms"}
# A CPython object address in a repr ("<Foo object at 0x7f...>") differs between processes (ASLR): normalised.
ADDRESS = re.compile(r" at 0x[0-9a-f]+")


class ReplayError(RuntimeError):
    pass


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(stamp: str) -> float:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def canonical(body) -> str:
    """The identity of a request: every field, exactly, independent of key order."""
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def load_harness(path: Path):
    """The frozen harness, imported read-only from its own file (never copied or modified)."""
    spec = importlib.util.spec_from_file_location("e13_eval_frozen", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def e7a_run_dir(evidence: Path, set_name: str) -> Path:
    dirs = [d for d in sorted((evidence / "runs" / PHASE).glob(f"{set_name}_*")) if (d / "manifest.json").exists()]
    if len(dirs) != 1:
        raise ReplayError(f"expected exactly one E7a run of {set_name}, found {[d.name for d in dirs]}")
    manifest = json.loads((dirs[0] / "manifest.json").read_text())
    if manifest["status"] != "complete" or manifest["set"] != set_name or manifest["phase"] != PHASE:
        raise ReplayError(f"{dirs[0]} is not a complete E7a {set_name} run")
    return dirs[0]


# ======================================================================
# recorded responses
# ======================================================================
class ReplayStore:
    """The recorded /api/generate exchanges of one set, and the rule that answers a request from them."""

    def __init__(self, captures: list[dict], attempts: list[dict]):
        self.lock = threading.Lock()
        self.current: tuple[str, int] | None = None
        windows = [((a["item_id"], a["attempt"]), _epoch(a["started"]), _epoch(a["finished"]) + 1.0) for a in attempts]
        self.by_attempt: dict[tuple, dict[str, list[dict]]] = collections.defaultdict(lambda: collections.defaultdict(list))
        self.by_body: dict[str, list[dict]] = collections.defaultdict(list)
        self.recorded_per_attempt = collections.Counter()
        self.unassigned: list[int] = []
        self.ambiguous: list[int] = []
        for c in captures:
            if not str(c.get("path", "")).startswith("/api/generate") or c.get("request") is None:
                continue
            # started/finished are truncated to the second: a call of attempt A starts at or after A.started and
            # ends before A.finished + 1 s. A model call lasts seconds, so at most one window holds it.
            hits = [k for k, s, f in windows if c["t_start"] >= s and c["t_end"] < f]
            if len(hits) > 1:
                self.ambiguous.append(c.get("seq"))
                hits = [max(hits, key=lambda k: next(s for kk, s, _ in windows if kk == k))]
            entry = {"seq": c.get("seq"), "attempt_key": hits[0] if hits else None, "status": c.get("status", 200),
                     "response": c.get("response"), "t_start": c["t_start"]}
            body = canonical(c["request"])
            self.by_body[body].append(entry)
            if hits:
                self.by_attempt[hits[0]][body].append(entry)
                self.recorded_per_attempt[hits[0]] += 1
            else:
                self.unassigned.append(c.get("seq"))
        self.used: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)
        self.served: list[dict] = []
        self.misses: list[dict] = []

    def begin(self, key: tuple[str, int]) -> None:
        with self.lock:
            self.current = key

    def lookup(self, request: dict) -> dict | None:
        """The recorded exchange that answers `request`, or None (a miss). Records what was served."""
        body = canonical(request)
        with self.lock:
            key = self.current
            mine = self.by_attempt.get(key, {}).get(body, [])
            n = self.used[key][body]
            if mine:
                entry, source = mine[min(n, len(mine) - 1)], ("attempt" if n < len(mine) else "attempt-repeat")
            else:
                pool = self.by_body.get(body, [])
                same_no = [e for e in pool if e["attempt_key"] and key and e["attempt_key"][1] == key[1]]
                entry = (same_no or pool or [None])[0]
                source = "set-fallback" if entry else "miss"
            self.used[key][body] += 1
            rec = {"item_id": key[0] if key else None, "attempt": key[1] if key else None, "source": source,
                   "seq": entry["seq"] if entry else None, "prompt_sha256": hashlib.sha256(body.encode()).hexdigest()}
            self.served.append(rec)
            if entry is None:
                self.misses.append({**rec, "model": request.get("model"), "options": request.get("options"),
                                    "prompt_head": str(request.get("prompt", ""))[:200]})
            return entry

    def unused_for(self, key: tuple[str, int]) -> int:
        """Recorded calls of this attempt that the replay did not make."""
        used = self.used.get(key, collections.Counter())
        return sum(max(0, len(v) - used.get(b, 0)) for b, v in self.by_attempt.get(key, {}).items())


def start_server(store: ReplayStore, model: str, port: int = 0) -> ThreadingHTTPServer:
    """A local stand-in for the Ollama API that answers only from `store`."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, status: int, payload) -> None:
            raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/tags":
                self._send(200, {"models": [{"name": model, "model": model}]})
            elif path == "/api/version":
                self._send(200, {"version": "replay"})
            elif path == "/api/ps":
                self._send(200, {"models": []})
            else:
                self._send(404, {"error": f"replay: no GET {path}"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            path = self.path.split("?")[0]
            if path == "/api/show":
                self._send(200, {"details": {}, "model_info": {}})
                return
            if path != "/api/generate":
                self._send(404, {"error": f"replay: no POST {path}"})
                return
            try:
                request = json.loads(raw or b"null")
            except ValueError:
                self._send(400, {"error": "replay: request body is not JSON"})
                return
            entry = store.lookup(request)
            if entry is None:
                # 4xx, not 5xx: the client does not retry, it raises OllamaUnavailable at once.
                self._send(404, {"error": "replay: no recorded response for this exact request"})
                return
            resp = entry["response"]
            if isinstance(resp, dict) and set(resp) == {"_raw"}:
                self._send(entry["status"], resp["_raw"].encode())
            else:
                self._send(entry["status"], resp)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ======================================================================
# worker: one set, in its own process (as each E7a set ran)
# ======================================================================
def build_data_dir(work: Path, code_root: Path, git_head: str, expected: dict) -> dict:
    """The committed data/ of the E7a commit, written to `work` (never any checkout's data/)."""
    work.mkdir(parents=True, exist_ok=True)
    names = subprocess.run(["git", "ls-tree", "-r", "--name-only", git_head, "data"], cwd=code_root,
                           capture_output=True, text=True, check=True).stdout.split()
    hashes = {}
    for name in names:
        blob = subprocess.run(["git", "show", f"{git_head}:{name}"], cwd=code_root, capture_output=True, check=True).stdout
        dest = work / Path(name).relative_to("data")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
        hashes[name] = hashlib.sha256(blob).hexdigest()
    if expected and hashes != expected:
        raise ReplayError(f"data/ at {git_head[:12]} does not match the E7a manifest's data_dir_sources_sha256")
    return hashes


def worker(args) -> int:
    code_root, evidence, out = Path(args.code_root).resolve(), Path(args.evidence), Path(args.out)
    H = load_harness(Path(args.harness))
    run_dir = e7a_run_dir(evidence, args.set)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    e7a_rows = read_jsonl(run_dir / "attempts.jsonl")
    plan = H.build_plan(PHASE, H.load_inputs(evidence, H.ROOT), (args.set,))[args.set]
    keys = H.planned_keys(plan)
    selected = set(args.items.split(",")) if args.items else None
    keys = [k for k in keys if selected is None or k[0] in selected]
    if args.limit:
        keys = keys[: args.limit]
    by_id = {it["item_id"]: it for it in plan}
    # Where E7a's process restarted (resume), its in-process reference cache started empty again.
    order = [(r["item_id"], r["attempt"]) for r in e7a_rows]
    restart_before = {order[ev["done_before"]] for ev in manifest["events"] if "resumed" in ev and ev["done_before"] < len(order)}

    store = ReplayStore(read_jsonl(run_dir / "captures.jsonl"), e7a_rows)
    server = start_server(store, manifest["settings"]["ollama_model"])
    host = f"http://127.0.0.1:{server.server_address[1]}"
    tmp = tempfile.TemporaryDirectory(prefix=f"e13-replay-{args.set}-")
    data_dir = Path(tmp.name) / "data"
    data_hashes = build_data_dir(data_dir, code_root, manifest["git_head"], manifest.get("data_dir_sources_sha256") or {})
    os.environ.update({"AMYPO_DATA_DIR": str(data_dir), "AMYPO_OLLAMA_HOST": host, "AMYPO_SANDBOX_IMAGE": args.sandbox_image,
                       "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"})
    sys.path.insert(0, str(code_root))
    import backend.app as app_pkg  # noqa: E402  (after the environment is set: settings read it at import)
    from backend.app.config import settings
    from backend.app.core import ollama_client
    from backend.app.answers import reference as refs

    if not Path(app_pkg.__file__).resolve().is_relative_to(code_root):
        raise ReplayError(f"backend.app was imported from {app_pkg.__file__}, not from {code_root}")
    if settings.ollama_host != host or ollama_client.ollama.host != host:
        raise ReplayError("the app is not pointed at the replay server")
    effective = {k: getattr(settings, k) for k in manifest["settings"]}
    settings_diff = {k: {"e7a": v, "replay": effective[k]} for k, v in manifest["settings"].items() if effective[k] != v}
    verify = H.real_verifier()

    out.mkdir(parents=True, exist_ok=True)
    attempts_path = out / "attempts.jsonl"
    attempts_path.write_text("")
    per_attempt = []
    current_attempt = None
    t0 = time.time()
    try:
        for n, (item_id, attempt) in enumerate(keys, 1):
            if attempt != current_attempt:
                current_attempt = attempt
                refs._cache.clear()   # each attempt asks for its own references, as the harness did
            if (item_id, attempt) in restart_before:
                refs._cache.clear()   # E7a's process was restarted here
            it = by_id[item_id]
            store.begin((item_id, attempt))
            misses_before = len(store.misses)
            started = utc()
            out_v = verify(it)
            rec = {"phase": PHASE, "set": args.set, "item_id": item_id, "attempt": attempt, "role": it["role"],
                   "origin": it["origin"], "dataset": it["dataset"], "kind": it["kind"], "question_type": it["question_type"],
                   "label": it["label"], "parent_id": it["parent_id"], "answer_key_sha256": it["answer_key_sha256"],
                   "started": started, "finished": utc(), "status": out_v["status"],
                   "answer_validation": out_v.get("answer_validation"), "ps2": out_v.get("ps2")}
            with attempts_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            per_attempt.append({"item_id": item_id, "attempt": attempt,
                                "recorded_calls": store.recorded_per_attempt.get((item_id, attempt), 0),
                                "unused_recorded_calls": store.unused_for((item_id, attempt)),
                                "misses": len(store.misses) - misses_before})
            print(f"[{args.set}] {n}/{len(keys)} {item_id} #{attempt} {out_v['status']}", flush=True)
    finally:
        server.shutdown()
        server.server_close()
        tmp.cleanup()
    (out / "misses.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in store.misses))
    (out / "served.jsonl").write_text("".join(json.dumps(s) + "\n" for s in store.served))
    (out / "worker.json").write_text(json.dumps({
        "set": args.set, "e7a_run": str(run_dir), "code_root": str(code_root), "backend_imported_from": app_pkg.__file__,
        "sandbox_image": settings.sandbox_image, "data_dir_sources_sha256": data_hashes, "settings": effective,
        "settings_differ_from_e7a": settings_diff, "attempts": len(keys), "wall_s": round(time.time() - t0, 1),
        "captures_generate": sum(len(v) for v in store.by_body.values()), "captures_unassigned_seq": store.unassigned,
        "captures_ambiguous_seq": store.ambiguous, "restart_cache_clears_before": sorted(map(list, restart_before)),
        "served_by_source": dict(collections.Counter(s["source"] for s in store.served)),
        "per_attempt": per_attempt}, indent=1, default=str))
    return 0


# ======================================================================
# driver
# ======================================================================
def _detail(obj):
    if isinstance(obj, dict):
        return {k: _detail(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_detail(v) for v in obj]
    if isinstance(obj, str):
        return ADDRESS.sub(" at 0x?", obj)
    return obj


def compare(H, evidence: Path, sets: list[str], out: Path, selected: set | None, limit: int | None) -> dict:
    replay = [r for s in sets for r in read_jsonl(out / s / "attempts.jsonl")]
    e7a = {(r["item_id"], r["attempt"]): r for s in sets for r in read_jsonl(e7a_run_dir(evidence, s) / "attempts.jsonl")}
    rows, changes, detail_diff = [], [], []
    for r in replay:
        k = (r["item_id"], r["attempt"])
        old = e7a.get(k)
        same = old is not None and old["status"] == r["status"]
        rows.append({"set": r["set"], "item_id": k[0], "attempt": k[1], "role": r["role"],
                     "e7a_status": old["status"] if old else None, "replay_status": r["status"], "same": same})
        if not same:
            changes.append({"set": r["set"], "item_id": k[0], "attempt": k[1], "role": r["role"],
                            "e7a": old["status"] if old else None, "replay": r["status"],
                            "e7a_failure_reason": (old or {}).get("answer_validation", {}).get("failure_reason"),
                            "replay_failure_reason": (r.get("answer_validation") or {}).get("failure_reason")})
        elif _detail(old.get("answer_validation")) != _detail(r.get("answer_validation")) or _detail(old.get("ps2")) != _detail(r.get("ps2")):
            a, b = _detail(old.get("answer_validation")) or {}, _detail(r.get("answer_validation")) or {}
            detail_diff.append({"set": r["set"], "item_id": k[0], "attempt": k[1],
                                "fields": sorted(f for f in set(a) | set(b) if a.get(f) != b.get(f))
                                + (["ps2"] if _detail(old.get("ps2")) != _detail(r.get("ps2")) else [])})
    plan = H.build_plan(PHASE, H.load_inputs(evidence, H.ROOT), tuple(sets))
    full = selected is None and not limit
    if not full:   # score only what was replayed
        keys = {(r["item_id"], r["attempt"]) for r in replay}
        plan = {s: [it for it in items if any((it["item_id"], a) in keys for a in range(1, it["attempts"] + 1))]
                for s, items in plan.items()}
    e7a_same_keys = [e7a[(r["item_id"], r["attempt"])] for r in replay if (r["item_id"], r["attempt"]) in e7a]
    workers = {s: json.loads((out / s / "worker.json").read_text()) for s in sets}
    set_misses = {s: read_jsonl(out / s / "misses.jsonl") for s in sets}
    misses = [m for s in sets for m in set_misses[s]]
    by_set = {s: {"attempts": sum(1 for x in rows if x["set"] == s), "same": sum(1 for x in rows if x["set"] == s and x["same"]),
                  "misses": len(set_misses[s]),
                  "served_by_source": workers[s]["served_by_source"], "wall_s": workers[s]["wall_s"],
                  "unused_recorded_calls": sum(p["unused_recorded_calls"] for p in workers[s]["per_attempt"]),
                  "captures_unassigned_seq": workers[s]["captures_unassigned_seq"],
                  "settings_differ_from_e7a": workers[s]["settings_differ_from_e7a"]} for s in sets}
    return {"phase": PHASE, "created": utc(), "full_replay": full,
            "summary": {"attempts": len(rows), "verdicts_reproduced": sum(x["same"] for x in rows),
                        "verdicts_changed": len(changes), "misses": len(misses),
                        "same_verdict_but_detail_differs": len(detail_diff), "by_set": by_set},
            "verdict_changes": changes, "detail_differences": detail_diff,
            "score_replay": H.score(PHASE, replay, plan), "score_e7a_same_attempts": H.score(PHASE, e7a_same_keys, plan),
            "attempts": rows}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--code-root", default=str(SCRIPT_ROOT), help="tree whose backend/ verifier is replayed (default: this script's repo)")
    p.add_argument("--evidence", default=str(DEFAULT_EVIDENCE), help="the frozen docs/e13_eval directory (read-only)")
    p.add_argument("--harness", default=str(DEFAULT_HARNESS), help="the frozen e13_eval.py (read-only)")
    p.add_argument("--sets", default=",".join(SETS), help=f"comma-separated subset of {','.join(SETS)}")
    p.add_argument("--items", default="", help="comma-separated item ids (default: all)")
    p.add_argument("--limit", type=int, default=0, help="at most N planned (item, attempt) pairs per set")
    p.add_argument("--sandbox-image", default=DEFAULT_IMAGE, help="docker image of the execution sandbox")
    p.add_argument("--out", default="", help="output directory (default: <code-root>/replay_out/<UTC timestamp>)")
    p.add_argument("--rescore", default="", help="rebuild compare.json of an existing output directory (no replay)")
    p.add_argument("--worker-set", dest="set", default="", help=argparse.SUPPRESS)
    args = p.parse_args()
    try:
        if args.set:
            return worker(args)
        evidence = Path(args.evidence).resolve()
        sets = [s for s in args.sets.split(",") if s]
        if any(s not in SETS for s in sets):
            raise ReplayError(f"--sets must be drawn from {SETS}")
        out = Path(args.out or Path(args.code_root).resolve() / "replay_out" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        if out.resolve().is_relative_to(evidence):
            raise ReplayError("the output directory must be outside the evidence directory")
        H = load_harness(Path(args.harness))
        H.verify_inputs(evidence)
        if args.rescore:
            out = Path(args.rescore)
            sets = [s for s in sets if (out / s / "worker.json").exists()]
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        for s in ([] if args.rescore else sets):
            cmd = [sys.executable, str(Path(__file__).resolve()), "--worker-set", s, "--out", str(out / s),
                   "--code-root", args.code_root, "--evidence", str(evidence), "--harness", args.harness,
                   "--items", args.items, "--limit", str(args.limit), "--sandbox-image", args.sandbox_image]
            if subprocess.run(cmd, cwd=Path(args.code_root).resolve()).returncode != 0:
                raise ReplayError(f"the {s} worker failed")
        result = compare(H, evidence, sets, out, set(args.items.split(",")) if args.items else None, args.limit)
        result["summary"]["wall_s"] = round(sum(w["wall_s"] for w in result["summary"]["by_set"].values()), 1) \
            if args.rescore else round(time.time() - t0, 1)
        result["code_root"] = str(Path(args.code_root).resolve())
        result["sandbox_image"] = args.sandbox_image
        (out / "attempts.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n"
                                                    for s in sets for r in read_jsonl(out / s / "attempts.jsonl")))
        (out / "misses.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n"
                                                  for s in sets for m in read_jsonl(out / s / "misses.jsonl")))
        (out / "compare.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n")
        sm = result["summary"]
        print(json.dumps({k: v for k, v in sm.items() if k != "by_set"}, indent=1))
        for c in result["verdict_changes"]:
            print(f"CHANGED {c['set']} {c['item_id']} #{c['attempt']} ({c['role']}): {c['e7a']} -> {c['replay']}")
        print(f"output: {out}")
        return 0 if sm["verdicts_changed"] == 0 and sm["misses"] == 0 else 1
    except ReplayError as exc:
        print(f"e13_replay: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
