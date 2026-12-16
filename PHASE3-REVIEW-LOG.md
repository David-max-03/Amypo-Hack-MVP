# Phase 3 plan review log
- Host: Claude Code (planner). Reviewer: Codex CLI 0.160.0 (default model, not pinned). Mode: claudex-loop review, rounds = 1 (user: stop after findings).
- Plan: PHASE3_AUDIT.md. Authorization: review only — no implementation, no commits.

## Round 1 — Codex (session 01a10cbb…) — REVISE
- result: codex-phase3/claudex-qd2y1hw1/result.json (session-local scratchpad, outside the checkout; not committed)
- P3-001 (medium): fixtures omit premise NOT_APPLICABLE (schemas.py 203–225).
  - Disposition: ACCEPTED. Verified the validator stores premise=null instead of NOT_APPLICABLE today, but the schema allows it. Section L and the first task now require a NOT_APPLICABLE / null fixture, shown as neutral "no defect claimed".
- No other findings. Codex coverage: frontend candidate/report/review/bank/verifier/state code; backend schemas, pipeline history, job metrics, persistence, report/review APIs.
- Codex limitations: did not run tests or check live API/browser measurements.
- Stopped after one round (user instruction). Revised plan NOT re-reviewed.

# M1.1 build inspection (claudex-loop, inspect phase)
- Host/builder: Claude Code (Opus 5.5). Inspector: Codex CLI 0.160.0, CLI default model (unresolved, not pinned). Spec: M1_1_SPEC.md (sha256 bc4186a6…). Base: 9852b6c. Authorization: build fixes allowed, no commits. MAX_INSPECTION_ROUNDS = 2.
- Codex MCP audit: no ~/.codex/config.toml and no MCP servers in plugins, so the read-only sandbox has no write-capable integrations.
- Host proof before inspection: vitest 39/39; vite build OK; pytest 602 passed, 68 skipped, 0 failed (the spec's "670 passed" counts the skips); no backend diff.

## Inspection round 1 — Codex (session 01a27dc0…) — REVISE
- result: scratchpad/codex-m1-1-inspect-r1/claudex-ow8_2mfi/result.json (session-local, outside checkout)
- M11-001 (medium) Verifier.jsx labels PS2-scored items (including REJECTs) as "Verified candidates" / "N verified so far". This breaks requirement 3 ("No 'Verified' just because PS8 + PS2 passed").
  - Disposition: ACCEPTED. Copy-only fix in Verifier.jsx: "PS2-checked candidates" (heading, aria-label, empty state), "checked so far", title "checked at". "Verifying now" was kept because it describes job activity, not a status claim. A regression assertion was added to the existing Verifier test in app.test.jsx; a mutation check (old heading restored) makes it fail. vitest 39/39 and the build pass after the fix.
- Host observation H-1 (low, NOT fixed): decisionSummary checks premise/answer UNVERIFIABLE before PS2. When PS2 alone caused the REVIEW (sub-threshold score) and the answer was also UNVERIFIABLE, the summary names the answer. The backend's PASS/REVIEW boundary for PS2 depends on thresholds (pass_reliability_min, the hallucination ceiling), so an exact frontend attribution would duplicate decision logic, which the spec forbids. The full backend reasons stay visible on the card. Left for the user's decision.

## Inspection round 2 — fresh Codex (session 01a27dc2…) — REVISE
- result: scratchpad/codex-m1-1-inspect-r2/claudex-zqymyx7h/result.json. Snapshot includes the round-1 Verifier fix (11 frontend files); no new finding on it.
- M1 (medium) CandidateCard.jsx chip: any card with attempts > 1 and decision PASS showed "Auto-repaired", so question regenerations were called repairs (requirement 4). The code predates M1.1 but is in scope.
  - Disposition: ACCEPTED. Added attemptsLabel(history) in verification.js, built on historyView: "Answer repaired" / "Question regenerated" / "Regenerated & repaired" / "Retried" (no history). The chip uses the recorded actions, never the decision. Tests 13 and 14 now assert the chip text, and a new unit test covers all four labels. The mutation check (old chip restored) fails tests 13 and 14. vitest 40/40 and the build pass; no backend diff.
- Inspection budget (2) is exhausted. The round-2 fix (verification.js attemptsLabel, the CandidateCard chip, the verification.test.jsx additions) has NOT been independently inspected. H-1 remains open (low, user's decision).
- Note: M1_1_SPEC.md's proof line ("39 passed", "670 passed") is stale. Now: vitest 40 passed; pytest 602 passed + 68 skipped.

## Inspection round 3 (scoped to the retry-chip fix) — fresh Codex — REVISE
- Requested at the user's instruction, after the 2-round budget. Scope file: scratchpad/M1_1_FIX2_SCOPE.md (sha256 b91b021e…), covering verification.js attemptsLabel, the CandidateCard chip and the new tests only.
- First attempt FAILED (process error, not a verdict): Codex auth token expired and its cached default model `gpt-6.1-sol` is not in this account's catalog (artifacts codex-m1-1-inspect-r3/claudex-9p_k75x0). Retried once with an explicit accessible model.
- result: scratchpad/codex-m1-1-inspect-r3b/claudex-aifv6veq/result.json. Session 01a27dd1…, requested model gpt-6-luna (rounds 1-2 used the unresolved CLI default, so the inspecting model differs between rounds). Observed model: not reported by the provider.
- R1 (medium) attemptsLabel inherited historyView's default, so ANY unrecognised action read as "Question regenerated". regeneration_history is list[dict[str, Any]], so stored records are not constrained to the three actions pipeline.py writes today.
  - Disposition: ACCEPTED. attemptsLabel now classifies raw actions against a KNOWN_ACTIONS map; any unrecognised action yields a neutral "Retried" with a title saying the actions were not recognised. historyView is deliberately UNCHANGED, so the already-inspected timeline and regeneration detail keep their tested behaviour. attemptsLabel(null/undefined) is also safe now.
- R2 (low) no test for an unrecognised action, and none rendering attempts > 1 with absent/empty history.
  - Disposition: ACCEPTED. Added "an action this build does not recognise is never guessed at" (unknown, mixed-with-unknown, null, undefined) and "retries with no recorded history say only Retried, never repaired" (renders attempts = 3 with an empty history). The false-premise action is now asserted too. Mutation check: removing the unknown-action guard fails the new test.
- Proof after the round-3 fixes: vitest 42 passed / 0 failed; vite build passes; pytest 602 passed, 68 skipped, 0 failed; no backend diff.
- NOT INDEPENDENTLY INSPECTED: the round-3 fixes themselves (the KNOWN_ACTIONS guard and the two new tests). H-1 remains open (low, user's decision).

# M2 build inspection (claudex-loop, inspect phase)
- Host/builder: Claude Code (Opus 5.5). Inspector: Codex CLI 0.160.0, requested model gpt-6-luna (the CLI default `gpt-6.1-sol` is not in this account's catalog); the provider reported no observed model. Spec: M2_SPEC.md. Base: 7c6e581 (M1.1). Authorization: implement M2, no commits.
- Host proof before inspection: pytest 605 passed (602 + 3 new), 68 skipped, 0 failed; vitest 51 passed (42 + 9 new); vite build passes. Mutation checks: reporting a repair as `regenerating`, dropping the `checking_answer` emit, removing the repair label and restoring a default of 10 each fail a test.
- Deliberate deviation from the audit's "additive only": a repair emits `repairing_answer` instead of `regenerating` (rationale in M2_SPEC.md requirement 1).

## Inspection round 1 — Codex (session 01a27ddf…) — REVISE
- result: codex-m2-inspect-r1/claudex-4o3ivhgs/result.json (session-local scratchpad, outside the checkout; not committed)
- Codex found no issue with the progress stages and confirmed that gate and decision flow are preserved.
- M2-1 (medium): after a finished 10-candidate job, the form still shows 10, because Generate restores `requested_count` from any non-demo job on screen, not only a running one.
  - Disposition: REJECTED as a code change; ACCEPTED as a spec defect. Restoring settings from the job on screen predates M2 (see the comment above `mine` in Generate.jsx) and covers all four fields: seed, subject area, target difficulty and count. Resetting only the count would pair the old seed with a mismatched count, and changing the restore for every field is outside M2's scope. A fresh form defaults to 3, which is what the audit flagged. The M2_SPEC.md requirement 3 wording ("running or resumed") was inaccurate and now describes the actual behaviour. No code changed after the inspection. This is a product call left open for the user.
  - User decision: KEEP the existing behaviour. Restoring all four settings is intentional; Generate.jsx is unchanged.
- Live verification (user-approved): the Demo, one real candidate and the 9-width layout probe all passed with no M2 defect. With Ollama and Docker running, pytest gives 673 passed, 0 skipped, 0 failed. Details are in M2_SPEC.md "Live verification".
