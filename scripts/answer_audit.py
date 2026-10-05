"""Audit: how many answers that a run PASSED are actually verified correct?

Takes a drift_eval report (normally one run WITHOUT answer verification), re-runs PS2
and the answer validator on every PASSed candidate, and reports what answer
verification says about them. Nothing is persisted.

    .venv/bin/python scripts/answer_audit.py docs/answer_eval/main_answers_off_*.json
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.answers import validator  # noqa: E402
from app.ps2 import engine as ps2_engine  # noqa: E402
from app.ps8 import seed_parser  # noqa: E402
from app.ps8.contract import build_contract  # noqa: E402
from app.schemas import Candidate  # noqa: E402


def main() -> int:
    out = {}
    for path in sys.argv[1:]:
        report = json.loads(Path(path).read_text())
        rows = []
        for s in report["seeds"]:
            seed = seed_parser.heuristic_parse(s["seed"], s["pipeline_domain"])
            seed = seed.model_copy(update={"contract": build_contract(seed)})
            qtype = s["seed_metadata"].get("question_type") or seed.question_type
            for c in s["candidates"]:
                if c["decision"] != "PASS":
                    continue
                cand = Candidate(id="audit", question=c["question"], answer_key=c["answer_key"],
                                 domain=s["pipeline_domain"], topic="t", difficulty="medium",
                                 question_type=qtype, learning_objective="o",
                                 variation_strategy=c["strategy"])
                rv = ps2_engine.verify_candidate(cand)
                a = validator.validate_answer(cand, seed, rv)
                rows.append({"seed": s["key"], "status": a.status, "method": a.method,
                             "tests": f"{a.tests_passed}/{a.tests_run}", "reason": a.failure_reason,
                             "question": c["question"][:160]})
                print(f"{s['key']:20} {a.status:12} {a.method:9} {a.tests_passed}/{a.tests_run}  {a.failure_reason or ''}"[:200], flush=True)
        out[Path(path).name] = {"passed_candidates": len(rows),
                                "answer_status": dict(Counter(r["status"] for r in rows)),
                                "by_method": {m: dict(Counter(r["status"] for r in rows if r["method"] == m))
                                              for m in sorted({r["method"] for r in rows})},
                                "rows": rows}
        print(json.dumps({k: v for k, v in out[Path(path).name].items() if k != "rows"}, indent=1), flush=True)
    dest = ROOT / "docs" / "answer_eval" / "audit_of_unverified_passes.json"
    dest.write_text(json.dumps(out, indent=2))
    print(f"wrote {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
