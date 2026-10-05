# Plan review log — Phase 2.2 false-premise validation

- Host / planner / builder: Claude Code (current session)
- Plan reviewer / final inspector: Codex CLI 0.160.0 (fresh sessions), model = Codex CLI default (not pinned)
- Plan: PLAN.md · rounds ≤ 5 · fix rounds ≤ 2 · inspections ≤ 2 · inspection on
- Authorization: implement yes; commit NO
- Codex MCP: none configured (~/.codex has no config.toml)

## Round 1 — Codex — REVISE
- result: /private/tmp/.../codex-plan-r1/claudex-jz79xl1f/result.json · session 01a107f6-ed2e-7bf3-8231-047d948fbe46 · plan sha 0548d2b7… · observed model: not reported
- PV-1 (medium): bare "what is … error" grammar would flag error-handling questions with code → false FALSE premise, breaks criterion 4.
  - Disposition: ACCEPTED. Grammar narrowed (DNP must stand alone; no "what is" except "what is wrong"; compound modifiers excluded); NOT_APPLICABLE regression cases added.
- Host addition: claim without extractable material ⇒ UNVERIFIABLE (resolves §1/test-7 inconsistency; real cases H04/H09).

## Round 2 — Codex (resumed session 01a107f6…) — APPROVED
- result: /private/tmp/claude-501/-Volumes-Pro-Amypo-MVP/a1fac2e3-bc47-4c7b-85a9-d19bf842e24b/scratchpad/codex-plan-r2/claudex-lh2rd_y_/result.json · plan sha d982f349… · no findings
- Limitations stated: plan review only; proofs are implementation obligations.
- Pre-build commit: 306a644c7f09e8a8cd405bd08dc6c74a850c56da (working tree has prior uncommitted Phase 2 changes; diff baseline for inspection = current working tree snapshot)
- Inspection base: HEAD 306a644 (covers all uncommitted Phase 2 + 2.2 work). Phase-2.2-only baseline snapshot: /private/tmp/claude-501/-Volumes-Pro-Amypo-MVP/a1fac2e3-bc47-4c7b-85a9-d19bf842e24b/scratchpad/phase22-baseline

## Build (host = Claude) — complete
- Files: backend/app/answers/premise.py (new), answers/validator.py, schemas.py, decision/decision_engine.py, pipeline.py, ps8/prompt_builder.py, jobs.py, scripts/drift_eval.py, tests/test_premise_validation.py (new)
- Deviation from plan: no entry-name aliasing between question material and answer (separate reference when names differ) — simpler, documented.
- Proof: targeted 46/46; backend 655 passed; frontend 18/18.
- Security review skill: no findings ≥ confidence 8. Below-bar: result forgery via /proc/1/fd/1 (pre-existing, integrity only).

## Inspection 1 — Codex (fresh session 01a10804…) — REVISE
- P2-SQL-INVALID-01 (medium): syntax-error SQL material ⇒ UNVERIFIABLE instead of TRUE. ACCEPTED, scoped to the premise check (answer validation unchanged): syntax error with a working reference ⇒ TRUE; "no such table/column" stays UNVERIFIABLE (reference naming may differ).
- P2-API-SCHEMA-01 (low): openapi.yaml missing PremiseValidation. ACCEPTED: re-exported (additive, 179/0).

## code-review skill (Claude, medium) — 7 findings, all ACCEPTED
- CR1 high: _same() `and`→side effects; both-None compared equal when changed args differ (also lets wrong in-place ANSWERS pass). Fixed in shared comparator (deliberate, bug fix).
- CR2: unordered list compare could prove buggy material "correct" ⇒ premise uses strict (ordered) comparison; answer path unchanged.
- CR3: "Explain why … does not return" treated as claim ⇒ why/how/whether before the predicate ⇒ description.
- CR4: non-functional claims (performance/style/security…) ⇒ passing material is UNVERIFIABLE, not FALSE.
- CR5: prose "select …" extracted as SQL ⇒ fenced code block preferred (SQL and Python).
- CR6: "standard/truncation/absolute error", "margin of error" ⇒ neutralised before detection.
- CR7: premise time double-counted in answer.execution ⇒ FALSE path records 0; fallback subtracts premise time.
- Proof after fixes: backend 667 (local and container), frontend 18/18.

## Inspection 2 — Codex (fresh session 01a1080d…) — REVISE
- PV-01 (medium): SQL material failing with no such table/column ⇒ UNVERIFIABLE. ACCEPTED: any non-running SQL material with a working reference ⇒ TRUE (safe: answer still validated against the same schema). Test added.
- PV-02 (medium): evaluation rerun not yet evidenced. ACCEPTED — scheduled after code freeze (in progress next).
- Inspection budget (2) exhausted: the PV-01 edit (premise.py SQL branch + 1 test) is NOT independently inspected by Codex; host-reviewed only.

## Post-inspection host edit (NOT Codex-inspected; budget exhausted)
- Evaluation showed a FALSE premise backed by a degenerate oracle (all 3 SQL datasets expected NULL). Added: FALSE requires ≥2 distinct expected results, else UNVERIFIABLE (premise.py; 1 test).

## Final focused Codex review (read-only, ephemeral) of the two post-inspection edits
- SQL "does not run" ⇒ TRUE: FAIL — dialect/schema-name incompatibility (e.g. SQL Server TOP) could become TRUE and, with a SQLite-compatible answer, PASS.
- Distinct-results guard: PASS.
- Applied (user-authorized targeted fix): SQL branch removed ⇒ non-running SQL material is UNVERIFIABLE (REVIEW). Tests: dialect regression (premise UNVERIFIABLE, answer PASS, decision REVIEW) + conservative syntax-error/unknown-column cases. RESULTS.md §7 corrected.
- Proof: premise tests 60/60; backend 670 (local and container); frontend 18/18; openapi unchanged.
