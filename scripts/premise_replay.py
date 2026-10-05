"""Replay: what does premise validation decide on the SAME candidates as an earlier run?

A fresh evaluation run samples new questions, so whether it contains any "find the
error" questions is down to chance. This replays the exact candidates of earlier reports
through the current premise check and decision rule, so before/after can be compared on
identical questions:

    .venv/bin/python scripts/premise_replay.py docs/answer_eval/superseded/phase2_1/*_on_*.json

For each candidate whose question claims its material is wrong, it runs the real premise
check (live reference model, real sandbox) and recomputes the decision from the recorded
PS8 outcome: premise FALSE => REJECT (the question is regenerated); UNVERIFIABLE => a PASS
becomes REVIEW; otherwise unchanged. Candidates with no claim are unchanged by
construction (no premise work is done for them). Nothing is persisted except the report.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.answers import premise as premise_check  # noqa: E402
from app.answers import validator  # noqa: E402
from app.ps8 import seed_parser  # noqa: E402
from app.schemas import Candidate  # noqa: E402


def main() -> int:
    rows = []
    for path in sys.argv[1:]:
        report = json.loads(Path(path).read_text())
        tag = "M" if "main" in Path(path).name else "H"
        index = 0
        for s in report["seeds"]:
            seed = seed_parser.heuristic_parse(s["seed"], s["pipeline_domain"])
            qtype = s["seed_metadata"].get("question_type") or seed.question_type
            for c in s["candidates"]:
                index += 1
                claim = premise_check.premise_claim(c["question"])
                if claim is None:
                    continue
                cand = Candidate(id=f"{tag}{index:02}", question=c["question"], answer_key=c["answer_key"],
                                 domain=s["pipeline_domain"], topic="t", difficulty="medium", question_type=qtype,
                                 learning_objective="o", variation_strategy=c["strategy"])
                kind = validator.answer_kind(cand, seed)
                started = time.perf_counter()
                p = premise_check.check_premise(cand, kind)
                elapsed = round((time.perf_counter() - started) * 1000, 1)
                before = c["decision"]
                if not c["ps8_passed"]:
                    after = before  # the question already failed PS8; its premise is never checked
                elif p.status == "FALSE":
                    after = "REJECT (regenerate question)"
                elif p.status == "UNVERIFIABLE" and before == "PASS":
                    after = "REVIEW"
                else:
                    after = before
                rows.append({"id": cand.id, "seed": s["key"], "strategy": c["strategy"], "kind": kind,
                             "claim": claim, "premise": p.status, "reason": p.reason, "before": before,
                             "after": after, "premise_ms": elapsed, "question": c["question"][:300]})
                print(f"{cand.id} {s['key']:20} {kind:12} premise={p.status:12} {before:6} -> {after:28} "
                      f"{elapsed:7.0f} ms  claim={claim!r}", flush=True)
    summary = {
        "claims_detected": len(rows),
        "premise": dict(Counter(r["premise"] for r in rows)),
        "pass_before": sum(r["before"] == "PASS" for r in rows),
        "pass_after": sum(r["after"] == "PASS" for r in rows),
        "changed": [f"{r['id']}: {r['before']} -> {r['after']} ({r['premise']})"
                    for r in rows if r["before"] != r["after"]],
        "premise_ms_mean": round(sum(r["premise_ms"] for r in rows) / len(rows), 1) if rows else None,
    }
    print(json.dumps(summary, indent=1))
    dest = ROOT / "docs" / "answer_eval" / "premise_replay.json"
    dest.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2))
    print(f"wrote {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
