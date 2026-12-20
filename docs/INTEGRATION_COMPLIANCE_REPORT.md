# AMYPO — PS2 + PS8 integration compliance report (Phase 3)

**Date:** 2026-12-20 · **Code assessed:** demo candidate = main @ `e362bc9` + 67 uncommitted paths including Tier 1 (nothing committed,
pushed or deployed) · **Sources:** `PS2_Hallucination_Detection.pdf`, `PS8_Question_Generator-2.pdf` (read directly).
**Method:** six independent investigations in isolated worktrees (A1 PS2 requirements, A2 PS8 requirements, A3 PS2 reliability, A4 PS8
assessment quality, A5 security, A6 integration and performance). The lead reviewed every report and **reproduced the key findings on
main's own code** before accepting them. Nothing below is PASS from code inspection alone.

**Bottom line: AMYPO is a working, genuinely integrated PS2 + PS8 application, but it is NOT complete or fully compliant.** Several
official requirements fail or cannot be measured, verification has demonstrated correctness gaps, and two security findings let a crafted
wrong answer pass. None of the fixes below is integrated yet: they await approval (Phase 5).

Path placeholders used in these documents: `<repo>` = the repository root, `<evidence-archive>` = the team's Phase 3 raw-evidence archive (scripts, outputs, replays; kept outside the repository), `<worktree-aN>` / `<integration-worktree>` = temporary investigation checkouts, `<lead-scratchpad>` / `<temp-dir>` = temporary working folders.

Companion documents:
- `docs/PS2_REQUIREMENT_TRACEABILITY.md` — 50 PS2 requirements: PASS 19 · PARTIAL 18 · FAIL 3 · NOT VERIFIED 10
- `docs/PS8_REQUIREMENT_TRACEABILITY.md` — 46 official PS8 requirements: PASS 23 · PARTIAL 10 · FAIL 5 · NOT VERIFIED 8
- `docs/phase3/` — the six full agent reports (security audit, PS2 reliability, PS8 assessment quality, integration & performance, both audits)
- Raw evidence (scripts, outputs, logs, replays): `<evidence-archive>/` (55 MB, outside the repository)

---

## 1. How PS2 and PS8 work together (architecture, real implementation)

PS8 generates content; PS2 verifies it; the decision engine combines PS8 validation, PS2 reliability and execution-based answer
verification into PASS / REVIEW / REJECT; failed candidates are regenerated with the combined feedback; humans resolve REVIEW.

```mermaid
flowchart TD
  subgraph UI["React UI (nginx, 127.0.0.1:5173)"]
    G[Generate page] -->|POST /jobs| J
    A[Assessment page] -->|POST /assessments/jobs| AJ
    V[PS2 Verifier page] -->|POST /verify| VER
    R[Review Queue] -->|approve / reject| RV
    B[Question Bank] -->|GET /questions, /export| EXP
    RP[Reports] -->|GET /validation-reports| REP
  end
  J[JobManager thread] --> P[pipeline.run_pipeline<br/>sequential per variation]
  P --> GEN[PS8 generation_engine.generate_one<br/>Ollama qwen2.5-coder:7b]
  GEN --> S8[PS8 validate_candidate<br/>duplicates, concept, difficulty]
  GEN --> PS2[PS2 verify_candidate<br/>claims → corpus MiniLM + NLI → contradictions → scores]
  PS2 -->|not fabricated / misleading| AV[answer_validator<br/>python / sql / math in Docker sandbox<br/>vs independent LLM reference]
  S8 & PS2 & AV --> DEC[decision_engine.decide]
  DEC -->|REJECT, attempts ≤ 2| REGEN[regenerate / repair with PS8+PS2+answer feedback] --> GEN
  DEC -->|PASS| BANK[(question_bank.json)]
  DEC -->|REVIEW or REJECT at cap| RQ[(review_queue.json)]
  DEC --> REPS[(validation_report.json)]
  RV -->|approve: decision := PASS| BANK
  BANK --> EXP[/export json · csv/]
  REPS --> REP
  PS8ONLY[POST /generate<br/>PS8 contract endpoint] --> S8B[PS8 validate only<br/>no PS2, nothing persisted]
  AJ[Assessment job] --> GA[generate_assessment<br/>thread pool]
  GA --> CK{answer-key check by type}
  CK -->|MCQ / fill-in| SOLVER[same-model solver, key hidden]
  CK -->|coding| AV
  CK -->|descriptive| PS2
  CK -->|verified / unverifiable| AST[(assessments.json)] --> AEXP[/assessment export json · csv/]
  VER --> PS2V[PS2 verify_text<br/>no question/answer split, no domain]
```

`docs/architecture.png/.pdf/.svg` show the earlier pipeline; they do not yet show the assessment path or the `/generate` PS8-only path
(presentation item 6.4 below).

## 2. Integration requirement checklist (from the Phase 3 brief)

| # | Requirement | Status | Evidence (lead-reproduced items marked ✔) |
|---|---|---|---|
| I1 | Every generated answer that needs verification reaches PS2 | **PARTIAL** | Pipeline: PS2 on every candidate, answer check when PS8 passed and PS2 not fabricated/misleading (live job, 3/3). Gaps: assessment MCQ/fill-in/coding *question text* never goes through PS2; MCQ/fill-in keys are checked only by the same model; `/generate` runs no PS2 by contract and persists nothing |
| I2 | Results attached to the correct question/answer | **PASS** | One `candidate.id` across job, report, review item, bank entry and both exports; contract test + live stores (26/26 bank ids, 62/62 review ids have reports) |
| I3 | Failed verification never silently becomes PASS | **PASS** (machine) / **PARTIAL** (human) | `decide()` checked over 2,091 gate combinations; the regeneration cap turns REJECT into REVIEW, never PASS. ✔ But human approval sets `decision = "PASS"` outright (`storage.py:140`) and the bank CSV then shows PASS with no answer status (see I6, I7) |
| I4 | Unverifiable results labelled honestly | **PARTIAL** | Backend honest (UNVERIFIABLE → REVIEW with reason). UI gaps: Review card has no answer panel; approved bank row reads "PASS · 0.75 trustworthy"; coding candidates with no groundable claim are labelled **trustworthy 0.75** (30/30) |
| I5 | Assessment keys checked independently where required | **PARTIAL** | Coding: sandbox vs independent reference; descriptive: PS2. MCQ/fill-in: same-model solver (6 false passes of 30 "verified" keys, A4). Unverifiable keys — including a coding key contradicted on every input — are delivered with no review queue |
| I6 | Review/approval preserves verification history | **PARTIAL** | Full record copied (answer validation, regeneration history, reasons, evidence) ✔ but the machine decision is overwritten and the Reports page never shows the human decision |
| I7 | Exports preserve metadata and verification status | **PARTIAL** | Bank JSON complete. ✔ Bank CSV has **no** answer-verification column (`routes_storage.py` `_CSV_COLUMNS`); assessment CSV lacks check method/reason |
| I8 | PS2 and PS8 share consistent schemas and APIs | **PASS** (with notes) | One `schemas.py`; the assessment path uses its own `AnswerCheck` vocabulary beside `AnswerValidation` |
| I9 | No duplicate or conflicting verification engines | **PARTIAL** | One PS2 engine and one answer validator, but callers apply them differently: `/verify` vs pipeline verdicts differ in **30/30** pasted question+answer samples; assessment "verified" needs `trustworthy` (≥ 0.75) while the pipeline PASSes at 0.70; MCQ checked by grounding in one path and by a solver in the other |
| I10 | Verified answers are actually correct (execution integrity) | **FAIL** (adversarial) | ✔ A5-M6 / A5-M7 reproduced on main + `amypo-sandbox:3`: a wrong answer can read, forge or replace the reference's result, or a SQL answer can empty the table before the reference runs → candidate and reference match → PASS. Generated answers are not adversarial (E7a unaffected), but crafted submissions pass |

**Totals: PASS 3 · PARTIAL 6 · FAIL 1** (I10 added by the lead from the security audit).

## 3. Consolidated requirement gaps (PS2 + PS8 reconciled)

### 3.1 Failed requirements
| ID | Requirement | Why it fails |
|---|---|---|
| PS2-R05 | Semantic correctness estimate | No such output exists anywhere |
| PS2-R16 | Source credibility in the validation report | No credibility field in code, API or UI |
| PS8-R04 / R33 | 60 valid variations | Never delivered; best AC run 13 accepted of 20 |
| PS8-R25 | 60 variations in < 5 min | AC: count 20 = 897 s; 60 ≈ 69 min; needs ≈ 60 tok/s vs 19–21 measured — hardware/model-bound |
| PS8-R08b | Correct answer key for every variation | `/generate` never checks non-coding keys (3/9 wrong live); assessments 33/47 = 70 % correct |
| PS2-R47 / PS8-S8 | 3–5 min demo video | Not in the repository (team task; script exists) |
| I10 | Execution integrity of answer verification | A5-M6, A5-M7 (above) |

### 3.2 Not verified (cannot be measured with what is available)
PS2 detection precision/recall (45 % of the PS2 score) and false-positive rate (15 %) on the fixed benchmark; Stage 2 benchmark subset;
organiser datasets; evaluation-harness report (both PS); "proprietary/self-built models" wording (PS2 uses unmodified open MiniLM/NLI);
explainability panel judgement; PS8 difficulty agreement with human raters; duplicate rate at 60 and with the organiser scorer; README
clean-machine run.

### 3.3 Partially implemented (most important)
- **PS2 detection quality:** false facts with unlisted verbs pass unflagged; true facts can be called misleading (✔ insulin pair); entity
  substitutions not caught (✔ Thames); real-but-uncorpused sources called fabricated (✔ SO-2023); `[3]` / (Author, year) never resolved;
  confidence constant 0.3 (✔); scores uncalibrated; factual consistency is similarity, not agreement.
- **PS2 decision:** `/verify` returns no accept/review/reject; the integrated path auto-accepts `partially_reliable` at 0.70–0.75 (✔
  `decision_engine.py:156`); verdict enum (5 values) vs contract (4 values) needs an organiser ruling.
- **PS2 latency:** warm typical answers 6.5 ms–0.24 s (AC); **cold start 10.3–11.4 s**; > ~3k-word texts exceed 10 s.
- **PS2 dashboard:** custom-text view lacks claim types, in-text highlighting, decision and credibility.
- **PS8 generation:** cross-domain "avoid" list contaminates non-programming prompts (✔ `pipeline.py:170`, `routes_ps8.py:94`);
  `duplicate_rate` ≈ 0 by construction (✔); difficulty is the model's self-label / the requested slot (51 % rubric agreement, all errors too high).
- **PS8 assessments:** fill-in comparator strips signs and decimals (✔ "-4" = "4", "1.5" = "15"; "3" ≠ "3.0"); contradicted coding keys
  shipped as "unverifiable"; uncovered subtopics dropped silently; no duplicate measurement.
- **Submission:** the assessment feature is **untracked in git** (✔) and 67 paths are uncommitted; `SUMMARY.md` latency claim ("≤ 572 ms")
  needs scoping; `/health` reports ok while the sandbox is down.

### 3.4 Critical defects (ranked)
1. **Wrong answers can PASS through the sandbox** (A5-M6, A5-M7) — ✔ reproduced.
2. **False facts can be auto-accepted / true facts rejected by PS2** (claim typing + 0.70 PASS threshold) — ✔ reproduced.
3. **Human approval hides unverified answers** in the bank UI and CSV — ✔ code-confirmed, live-shown by A6.
4. **Fill-in key comparator** marks wrong numeric keys verified and right ones failed — ✔ reproduced.
5. **Backend root + Docker socket** (A5-H3) and **no input size limits** (A5-H2: 10 MB `/verify` held a worker 75 s).
6. **Cross-domain prompt contamination** in `/generate` and `/jobs` — ✔ code-confirmed.
7. **Assessment feature not in git** — ✔ confirmed (submission risk).

## 4. Specialist summaries

**PS2 reliability (A3, `docs/phase3/PS2_RELIABILITY_REPORT.md`).** 142-item labelled probe set (dev 84 / held-out 58, labels independent of
the detector). Seven proposed fixes; the six PS2 fixes cause **0 E7a verdict changes**; held-out refuted recall 6/25 → 9/25, precision
0.86 → 0.90, flagged false-positive rate 20/23 → 16/23; one held-out regression documented, not tuned away. SQL false PASS: same model
with another seed/temperature repeats the bug; a `mistral:7b` second reference makes it UNVERIFIABLE live (S1 1/72 → 0/72 in replay) but
only because mistral is wrong differently — offered as optional.

**PS8 assessment quality (A4, `docs/phase3/PS8_ASSESSMENT_QUALITY_REPORT.md`).** 10 live runs, 5 domains, 47 questions hand-checked: keys
**70 %** correct (hard 6/14), "verified" right 22/30, difficulty agreement 51 %, near-duplicates 4.3 %. Eight fixes make checks and
reporting more honest; a small post-fix sample showed **no measurable rise** in key correctness (the model is the limit).

**Security (A5, `docs/phase3/SECURITY_AUDIT.md`).** High: A5-M6, A5-M7 (✔), A5-H3, A5-H2. Medium: sandbox container leak on a broken
connection (A5-M8 — explains the leftover `crazy_cray` container), unbounded concurrent jobs, no Host allow-list. Sandbox limits
(no network, read-only root, uid 10001, no capabilities, seccomp, 256 MiB, PIDs 64) re-verified. Two fixes: sandbox isolation + image
`amypo-sandbox:4` (two full E7a replays: **0 verdict, 0 failure-reason changes**; ≈ +14 % latency on Python jobs) and API limits.

**Integration & performance (A6, `docs/phase3/INTEGRATION_PERFORMANCE_REPORT.md`).** Valid AC benchmarks only (power log verified by the
lead; two holds discarded for sleep / power switch):

| Measurement | Result (AC, `caffeinate`, lock held) | Target |
|---|---|---|
| `/verify` warm, 32 words | 6.5–51 ms | < 10 s ✔ |
| `/verify` warm, 1,967 words | ≈ 237 ms | < 10 s ✔ |
| `/verify` cold start | 10.3–11.4 s | < 10 s ✘ |
| `/generate` count 5 / 10 / 20 (concurrency 4) | 179 s (2 acc.) / 432 s (5) / 897 s (13) | 60 in < 5 min ✘ |
| Assessment 8 / 20 questions | 66.7 s / 180.8 s (18 delivered) | — |
| Aggregate decode | 18.7–25.5 tok/s | ≈ 60 tok/s needed |

Regeneration is 55–65 % of `/generate` wall time. `/jobs` (Generate page) ignores `AMYPO_GENERATION_CONCURRENCY` (✔ `pipeline.py:201`).

## 5. Test evidence (current demo candidate and proposals)

| Suite | Result |
|---|---|
| Backend, demo candidate (main) | 1224 passed, 1 known frozen failure (`test_e13_harness.py::…touch_neither_frozen_inputs…`, kept unchanged by decision) |
| Frontend, demo candidate | vitest 76/76; production build OK |
| E7a replay, demo candidate | S1 1/72 (3/216), S2 0/41, D1 59/72 (177/216) |
| A3 worktree (7 fixes) | 1293 passed + known failure; replay: 6 PS2 fixes 0 changes; with SQL fix S1 0/72 |
| A4 worktree (8 fixes + audit tests) | 1439 passed, 1 xfailed + known failure |
| A5 worktree (2 fixes) | 1254 passed + known failure; 2 full replays 0 verdict changes |
| A6 worktree (4 fixes) | 1235 passed + known failure; vitest 78/78 |
| Integrity | frozen E7a SHA256SUMS S1–S4 OK; production `data/` unchanged; main matches its snapshot (329/329 files) |

Combined-bundle tests (all approved fixes applied together), Docker, integration and real-browser runs are **Phase 6**, after approval.

## 6. Ranked integration plan (awaiting approval)

Ranking: 1 official requirements · 2 correctness and reliability · 3 security · 4 integration · 5 performance · 6 presentation.
"Ready" = a tested diff exists; "Build" = small new work, not yet written.

| Rank | Item | Source | State | Replay gate | Risk / note |
|---|---|---|---|---|---|
| **1 — Official requirements** |||||
| 1.1 | PS2 claim-typing and grounding fixes (typing, pronoun, entailment guards, citation, internal clause, numbers) | A3 | Ready (6 diffs) | 0 changes ✔ | Changes one existing test expectation (labelled) |
| 1.2 | Add `semantic_correctness`, `source_credibility` and `recommended_action` (accept/review/reject) to `/verify` and the dashboard | A1 | Build (S–M) | not affected | Closes PS2-R05, R16, R17 |
| 1.3 | Track the assessment feature and the demo candidate in git | A2 | Needs your commit approval | — | Submission requirement S1 |
| 1.4 | Demo video | — | Team task | — | Script: `docs/DEMO_SCRIPT.md` |
| 1.5 | Organiser rulings: verdict enum, "self-built models", benchmark/harness | A1, A2 | External | — | Cannot be closed by code |
| **2 — Correctness and reliability** |||||
| 2.1 | Sandbox isolation + image `amypo-sandbox:4` (A5-M6, M7, M8) | A5 | Ready (2 diffs + image) | 0 changes ✔ | ≈ +14 % Python-job latency; must ship with the image tag diff |
| 2.2 | Assessment key fixes: fill-in numeric, contradicted coding keys, fill-in rules, MCQ formats, subtopic coverage, duplicates | A4 | Ready | not affected | `fix_fill_blank_rules` contains an assessment-prompt proposal |
| 2.3 | Align PASS with the trustworthy band (0.70 → 0.75) and cap "no checkable claims" below trustworthy | A1, A6 | Build (S) | must re-run | Affects pipeline decisions |
| 2.4 | Filter the "avoid" list by domain | A2 | Build (S) | must re-run | Touches protected `pipeline.py` |
| 2.5 | `fix_solver_feedback` (+ optional `fix_solver_reasoning`) | A4 | Ready | not affected | Prompt proposals; mixed evidence for the optional one |
| 2.6 | SQL second reference (`mistral:7b`) | A3 | Ready, **not recommended now** | S1 1/72 → 0/72 | Works only because the second model errs differently; new model dependency; protected `reference.py` |
| **3 — Security** |||||
| 3.1 | API limits: 512 KiB body (413), ≤ 2 active jobs (429), Host allow-list (400), non-echoing 422 | A5 | Ready | not affected | LAN hostnames must be added to `AMYPO_ALLOWED_HOSTS` |
| 3.2 | Restricted socket proxy, non-root read-only backend, output byte cap, `pip-audit` | A5 | Post-demo | — | Larger change |
| **4 — Integration** |||||
| 4.1 | Review card answer panel; approved bank rows keep answer status | A6 | Ready | not affected | Browser-verified |
| 4.2 | Bank CSV provenance columns (answer status, machine/review decision, job id) | A6 | Ready | not affected | Appended columns only |
| 4.3 | Failed job reports stage "failed"; 12 integration contract tests | A6 | Ready | not affected | — |
| 4.4 | Reports page shows the human decision; unverifiable assessment keys flagged for review; `/health` reports sandbox state | A6, A5 | Build (S) | not affected | — |
| **5 — Performance** |||||
| 5.1 | Warm PS2 models at start-up (cold start 10–11 s → within budget) | A6 | Build (S) | not affected | Slower container start |
| 5.2 | Parallelise `run_pipeline` behind one shared semaphore | A6 | Proposal | must re-run | Protected `pipeline.py`; cannot reach 60-in-5 on this hardware |
| **6 — Presentation** |||||
| 6.1 | Scope the `SUMMARY.md` latency claim; add found limitations to `MODEL_CARD.md` | A1 | Build (S) | — | — |
| 6.2 | Custom-text dashboard: claim types, in-text highlighting | A1 | Build (M) | — | — |
| 6.3 | Route the duplicate-rate view; presets for Health and General Knowledge | A2 | Build (S) | — | — |
| 6.4 | Refresh the architecture diagram to the §1 flow | lead | Build (S) | — | — |

Known file overlaps to resolve during integration: `config.py` (A5 API limits and A3 SQL fix), `test_ps2_question_claims.py` (A3).
All other diffs touch disjoint files; each A3 diff applies cleanly to main on its own (lead-checked); A4, A5 and A6 report the same for theirs.

## 7. Remaining blockers (after the plan, if fully approved)
1. **60 variations in < 5 min** — hardware/model-bound (≈ 3× the measured decode rate needed).
2. **PS2 accuracy and false-positive rate unmeasured** — organiser benchmark and harness not received.
3. **Answer-key correctness ≈ 70 % in assessments** — limited by the 7B model; fixes improve honesty, not measured accuracy.
4. **Organiser rulings** — verdict enum, "self-built models", source-credibility meaning.
5. **Demo video and commits** — team actions.

## 8. Recommended hackathon demo workflow (honest)
1. Before judges arrive: start the stack, send one `/verify` and one short assessment to warm the models (avoids the 10–11 s cold start).
2. **Generate & Verify** (programming seed): show PS8 variations, the PS2 claims/evidence, the sandbox answer check, a REJECT →
   regeneration → PASS history, and the final decision.
3. **PS2 Verifier**: the fabricated-citation example (FABRICATED with spans and reasons), and a `source_context` contradiction.
4. **Assessment**: topic + subtopics, E/M/H mix, all four types; point out per-question check status, including an "unverifiable" key.
5. **Review Queue → Approve → Question Bank → Reports → Export** (JSON keeps full verification history).
6. Close with the honest limits: 60-in-5 not met on this hardware, PS2 benchmark not yet available, key correctness ≈ 70 %.
Avoid presenting PS2 as a general fact-checker for free text outside its corpus until fix 1.1 is approved.

## 9. Overall readiness assessment
| Area | Readiness |
|---|---|
| Integration (one application, shared engines, consistent IDs, no silent PASS by the machine) | **Good** — demonstrated end to end |
| PS2 mandatory components and API contract | **Good** — all present and live |
| PS2 detection quality | **Weak** — demonstrable false negatives/positives; fixes ready |
| PS8 generation mechanics, domains, exports, review | **Good** |
| PS8 answer-key correctness and difficulty | **Weak** — ≈ 70 % keys, 51 % difficulty |
| Performance targets | **PS2 met when warm; PS8 60-in-5 not met (hardware)** |
| Security for a loopback demo | **Acceptable after 2.1 and 3.1**; not for untrusted multi-user use |
| Submission artefacts | **Incomplete** — demo video, commits, organiser harness report |

**AMYPO is not complete.** Approving the "Ready" items in ranks 1–4 closes the critical defects that code can fix; the blockers in §7 remain.
