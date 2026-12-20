"""E1.3 S1: extract and freeze R1-exec, R1-report and R2 (read-only on every source).

Usage: python extract_s1.py <repo root>. Writes docs/e13_eval/{r1_exec,r1_report,r2,inventory}.json.
No model is called; sources are only read (hashed before and after).
"""
import collections
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(sys.argv[1])
sys.path.insert(0, str(ROOT))
from backend.app.answers.validator import answer_kind  # noqa: E402  (routing only; no model)
from backend.app.schemas import Candidate, SeedMetadata  # noqa: E402

OUT = ROOT / "docs" / "e13_eval"
R1_SOURCES = [("main", "docs/answer_eval/main_answers_on_20261004T175712Z.json"),
              ("heldout", "docs/answer_eval/heldout_answers_on_20261004T185510Z.json")]
R2_RUNS = ["20261217T051833Z_count10_b_eb", "20261217T052833Z_count15_b_eb", "20261217T061017Z_count30_eb"]
E6_RUNS = ["20261217T050406Z_count10_a_eb", "20261217T051006Z_count15_a_eb"]
KIND = {"execution": "python", "sql": "sql", "math": "math", "grounding": "explanation"}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def tokens(text: str) -> set:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


sources = [ROOT / f for _, f in R1_SOURCES] + [ROOT / "docs/ps8_eval" / r / n for r in R2_RUNS + E6_RUNS
                                                for n in ("response.json", "manifest.json")]
before = {str(p.relative_to(ROOT)): sha(p) for p in sources}

# ---------------------------------------------------------------- R1
r1 = {"exec": [], "report": [], "skipped": []}
for label, rel in R1_SOURCES:
    data = json.loads((ROOT / rel).read_text())
    for si, s in enumerate(data["seeds"]):
        for ci, c in enumerate(s["candidates"]):
            a = c.get("answer") or {}
            kind = KIND.get(a.get("method"))
            if kind is None:
                kind = "html_css" if "HTML/CSS" in (a.get("failure_reason") or "") else "skipped"
            meta = s["seed_metadata"]
            cand = Candidate(id="x", question=c["question"], answer_key=c["answer_key"], domain=s["pipeline_domain"],
                             topic=meta.get("topic") or "", difficulty=meta.get("difficulty") or "medium",
                             question_type=meta.get("question_type") or "", learning_objective="",
                             variation_strategy=c.get("strategy") or "")
            route = answer_kind(cand, SeedMetadata(**meta))
            item = {
                "id": f"r1-{label}-{s['key']}-{ci}",
                "source": {"file": rel, "path": f"seeds[{si}].candidates[{ci}]", "set": label},
                "kind": kind, "current_route": route,
                "seed_key": s["key"], "subject_area": s["subject_area"], "pipeline_domain": s["pipeline_domain"],
                "seed": s["seed"], "seed_metadata": meta,
                "question": c["question"], "answer_key": c["answer_key"],
                "question_type": meta.get("question_type"), "strategy": c.get("strategy"), "method": c.get("method"),
                "test_cases": [], "test_cases_available": False,
                "phase21_listed_tests_checked": a.get("supplied_test_cases_checked") or 0,
                "test_cases_note": ("Phase 2.1 did not store the candidates' listed test cases, and its evidence "
                                    "rows carry no marker that would identify them; they cannot be recovered."),
                "phase21": {"decision": c.get("decision"), "attempts": c.get("attempts"),
                            "ps8_passed": c.get("ps8_passed"), "ps8_reasons": c.get("ps8_reasons"),
                            "ps2_score": c.get("ps2_score"), "ps2_verdict": c.get("ps2_verdict"),
                            "decision_reasons": c.get("decision_reasons"), "answer_validation": a},
            }
            group = "exec" if kind in ("python", "sql", "math") else "report" if kind in ("explanation", "html_css") \
                else "skipped"
            r1[group].append(item)

# ---------------------------------------------------------------- R2 and the 19
e6 = []
for run in E6_RUNS:
    e6 += json.loads((ROOT / "docs/ps8_eval" / run / "response.json").read_text())["variations"]
r2 = []
for run in R2_RUNS:
    resp = json.loads((ROOT / "docs/ps8_eval" / run / "response.json").read_text())
    for vi, v in enumerate(resp["variations"]):
        r2.append({"id": f"r2-{v['id']}", "source": {"file": f"docs/ps8_eval/{run}/response.json",
                                                    "path": f"variations[{vi}]", "run": run},
                   "kind": "python", "seed": resp["seed_metadata"].get("raw_seed"),
                   "seed_metadata": resp["seed_metadata"], "variation": v,
                   "question": v["question"], "answer_key": v["answer_key"],
                   "question_type": v.get("question_type"), "test_cases": v.get("test_cases") or [],
                   "test_cases_available": True})

e6_exact = {v["question"].strip() for v in e6}
e6_norm = {norm(v["question"]) for v in e6}
dup = {"r2_vs_19_exact": [x["id"] for x in r2 if x["question"].strip() in e6_exact],
       "r2_vs_19_normalised": [x["id"] for x in r2 if norm(x["question"]) in e6_norm],
       "r2_within_exact": [k for k, n in collections.Counter(x["question"].strip() for x in r2).items() if n > 1],
       "r2_within_normalised": [k for k, n in collections.Counter(norm(x["question"]) for x in r2).items() if n > 1],
       "r2_answer_keys_identical_to_19": [x["id"] for x in r2 if x["answer_key"].strip() in
                                          {v["answer_key"].strip() for v in e6}]}


def jac(a, b):
    return len(a & b) / len(a | b) if a | b else 0.0


e6_tok = [tokens(v["question"]) for v in e6]
r2_tok = [tokens(x["question"]) for x in r2]
dup["max_token_jaccard_r2_vs_19"] = round(max(jac(a, b) for a in r2_tok for b in e6_tok), 3)
dup["max_token_jaccard_within_r2"] = round(max(jac(r2_tok[i], r2_tok[j]) for i in range(len(r2))
                                               for j in range(i + 1, len(r2))), 3)
dup["note"] = ("exact and whitespace/case-normalised text comparison; token Jaccard is reported as a lexical "
               "indicator only (no embedding model was run)")

# ---------------------------------------------------------------- write
OUT.mkdir(parents=True, exist_ok=True)
created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def dump(name, items, description, src):
    doc = {"dataset": name, "created_utc": created, "description": description, "count": len(items),
           "sources": {k: before[k] for k in src}, "items": items}
    (OUT / f"{name}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False, sort_keys=False) + "\n")


r1_src = [f for _, f in R1_SOURCES]
dump("r1_exec", r1["exec"], "E1.3 R1-exec: Phase 2.1 candidates whose answers are executable (Python, SQL, maths). "
     "Answers are the stored final answer keys; nothing regenerated.", r1_src)
dump("r1_report", r1["report"], "E1.3 R1-report: Phase 2.1 explanation and HTML/CSS candidates (report only).", r1_src)
dump("r2", r2, "E1.3 R2: the 43 linked-list variations of count10_b_eb, count15_b_eb and count30_eb, never "
     "answer-verified before.", [f"docs/ps8_eval/{r}/response.json" for r in R2_RUNS])

after = {str(p.relative_to(ROOT)): sha(p) for p in sources}


def counts(items, key):
    return dict(sorted(collections.Counter(i[key] for i in items).items()))


inv = {
    "created_utc": created, "step": "E1.3 S1 (M1_3_PLAN.md)",
    "datasets": {
        "r1_exec": {"answers": len(r1["exec"]), "by_kind": counts(r1["exec"], "kind"),
                    "by_question_type": counts(r1["exec"], "question_type"), "by_seed": counts(r1["exec"], "seed_key"),
                    "by_current_route": counts(r1["exec"], "current_route"),
                    "by_set": dict(collections.Counter(i["source"]["set"] for i in r1["exec"])),
                    "listed_test_cases_stored": 0,
                    "phase21_listed_tests_checked_not_recoverable": sum(i["phase21_listed_tests_checked"]
                                                                        for i in r1["exec"])},
        "r1_report": {"answers": len(r1["report"]), "by_kind": counts(r1["report"], "kind"),
                      "by_question_type": counts(r1["report"], "question_type"),
                      "by_seed": counts(r1["report"], "seed_key"), "by_current_route": counts(r1["report"], "current_route")},
        "r1_skipped": {"answers": len(r1["skipped"]), "not_extracted_as_dataset": True,
                       "items": [{"id": i["id"], "seed_key": i["seed_key"], "question_type": i["question_type"],
                                  "phase21_status": i["phase21"]["answer_validation"].get("status"),
                                  "reason": (i["phase21"]["answer_validation"].get("failure_reason") or "")[:160]}
                                 for i in r1["skipped"]]},
        "r2": {"answers": len(r2), "by_run": dict(collections.Counter(i["source"]["run"] for i in r2)),
               "by_question_type": counts(r2, "question_type"),
               "listed_test_cases": sum(len(i["test_cases"]) for i in r2)},
    },
    "verification_attempts_planned": {"r1_exec": 3 * len(r1["exec"]), "r1_report": len(r1["report"]),
                                      "r2": 3 * len(r2)},
    "duplicates": dup,
    "route_mismatches_r1": [{"id": i["id"], "kind": i["kind"], "current_route": i["current_route"]}
                            for i in r1["exec"] + r1["report"]
                            if {"python": "python", "sql": "sql", "math": "math", "explanation": "explanation",
                                "html_css": "other:HTML/CSS"}[i["kind"]] != i["current_route"]],
    "sources_sha256_before": before, "sources_sha256_after": after,
    "sources_unchanged": before == after,
}
(OUT / "inventory.json").write_text(json.dumps(inv, indent=1, ensure_ascii=False) + "\n")
print(json.dumps({k: v for k, v in inv.items() if k not in ("sources_sha256_before", "sources_sha256_after")},
                 indent=1, ensure_ascii=False)[:7000])
