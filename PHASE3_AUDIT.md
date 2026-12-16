# Phase 3 audit: MVP productization

*Read-only audit. No application code was changed.*

**Baseline:** commit `9852b6c`. Backend 670 tests and frontend 18 tests pass.

**Method:**

- Read every frontend page and component, plus the API client and shared state.
- Inspected live API data: the bank, review queue, reports and jobs.
- Ran the deterministic Demo job in a real browser and switched sections while it ran.
- Measured every section at 320, 375, 390, 768, 1024, 1280, 1440, 1920 and 2560 px with
  scripted overflow and layout probes (Chrome DevTools viewport emulation).
- Compared the app with the design reference (`stitch_amypo_trust_verification_studio`:
  Generate, Question Bank, Reports and `DESIGN.md`), and checked UX rules against the
  ui-ux-pro-max guideline set.

Severity: **P0** blocks the demo or shows incorrect information · **P1** major MVP
problem · **P2** polish · **P3** optional or future.

---

## A. Current MVP flow

```
Generate (seed, domain, target difficulty, count 1–15, regenerate toggle; Normal | Demo)
  └─ POST /jobs → backend thread: PS8 → PS2 → [premise] → [answer, sandbox] → decide → regenerate / repair
       └─ AppDataProvider polls GET /jobs/{id} every 1.5 s (survives section switches and reloads)
            ├─ header "Generation running · n/N" on every page
            ├─ Generate: progress bar → run summary → candidate cards (as they finish)
            ├─ PASS → saved to the Question Bank      REVIEW → Review Queue
            └─ every decision → validation report → Reports / PS2 Verifier
Question Bank:  table, search, 6 filters, expandable rows, JSON/CSV export
Reports:        PASS/REVIEW/REJECT stat cards, run/time/decision/search filters, report cards
PS2 Verifier:   automatic list of current-job results + stored reports; optional custom text
Review Queue:   approve → bank, or reject, one item at a time, with an optional note
```

## B. What already works (verified)

- **Jobs run on the backend and survive navigation.** Switching sections mid-run kept
  polling; the header indicator showed "Demo running · 0/1", then the result appeared.
  The job id is in `localStorage`, so a reload resumes it, and a 404 after a backend
  restart clears it cleanly.
- **The Demo job is deterministic and fast:** REJECT → regeneration → PASS in about 5 s.
  It is never persisted.
- **The PS2 Verifier is backend-driven.** It lists the current job's results and stored
  reports automatically. Custom paste is optional and collapsed. No copy/paste is needed.
- **The data shown is real.** Stat cards come from `/validation-reports/stats`, cards from
  the job and the reports, and the bank from `/questions`. Nothing is hard-coded except
  the Demo seed label.
- **Empty, loading and error states** exist on Bank, Reports and Generate (`StateBlock`,
  `Skeleton`, retry buttons).
- **Responsive layout.** There is **no horizontal page overflow on any section at any of
  the 9 widths.** Reports goes to 2 columns at 1920 px and 3 at 2560 px. The bank table
  fits at 1024 px or wider and turns into cards on small screens. The rail becomes a
  drawer under 768 px.
- **The design tokens match the reference `DESIGN.md`:** the PASS/REVIEW/REJECT colours,
  the text and border tokens, and Plus Jakarta Sans with Inter.
- **Storage writes are atomic** (lock + temp file + `os.replace`).

## C. What is broken (incorrect information shown)

| # | Sev | Issue | Evidence |
|---|---|---|---|
| C1 | **P0** | **Phase 2/2.2 verification is invisible.** No frontend file reads `answer_validation` or `premise`. There is no answer panel (tests run and passed, expected vs actual) and no premise panel. Cards show only PS8 and PS2 grids. | `grep answer_validation\|premise frontend/src` returns nothing |
| C2 | **P0** | **Reports gate label can contradict the decision.** `gateSummary()` is computed in the browser from PS8/PS2 only. A REVIEW caused by an unverifiable answer or premise, with clean PS8/PS2 grids, shows a green **"All gates satisfied"** next to a REVIEW badge. | `Reports.jsx` `gateSummary` |
| C3 | P1 | **Answer repairs are mislabelled.** The regeneration history renders every attempt as "Rejected question: …" with PS8/PS2 reasons only. For an answer repair the question was *kept*, and `action`, `answer_status`, `answer_failure` and `premise_status` are in the data but never shown. | `RegenerationDetail`; job history keys |
| C4 | P1 | **The bank labels every row "Verified".** All 22 stored questions predate answer verification (`answer_validation` is absent on 22 of 22), yet each shows "Verified". | `/questions`; `Bank.jsx` |
| C5 | P2 | **Demo PASS doesn't say answers weren't checked.** Answer verification is off by design in Demo (`answer_validation` is null), but the card gives no indication. | Live demo card |

## D. What is confusing

- **Outdated copy:** "Each candidate is checked by PS8 and PS2 before it is shown here"
  (Generate empty state), "Passed PS8 structural validation and PS2 reliability
  verification" (card fallback), "PS8 & PS2 gate validation" (Reports). All of these
  leave out the premise and answer checks. (P1)
- **Coarse progress.** The backend emits only `parsing_seed / generating /
  regenerating / decided`. For about 60 s per candidate, including PS8, PS2, the premise
  check and sandbox runs, the UI says "Generating variation n". (P1)
- **A REVIEW doesn't say *why*** in a scannable way: unverifiable answer, PS2 found no
  evidence, unverifiable premise, or regeneration cap. Each is a free-text reason
  string. (P1)
- **The "Claims" check fails when PS2 extracts zero claims,** which is normal for pure
  code answers, so a red mark has no defect behind it. (P2)
- **Legacy data dominates.** 59 of 83 stored reports predate run and seed tracking, and
  all 22 bank items predate answer verification, but they look identical to current
  records. (P1)

## E. What is missing

- Answer and premise evidence on cards, reports and the Review Queue (C1).
- **Review triage.** There are 60 items waiting, and 75% of stored decisions are REVIEW,
  but no grouping or filter by reason and no answer evidence for the reviewer. (P1)
  Bulk approve/reject would be an improvement. (P2)
- Job history across restarts: `/jobs` lives in memory, so it was empty after the last
  restart. Reports cover history through stored reports. (P2)
- Answer and premise metrics: the run summary and Reports don't show the numbers the
  backend already returns (`answer_status`, `answer_tests_*`, `premise_status`,
  `answer_validation_ms`, `premise_validation_ms`). (P2)
- Bank actions beyond view and export, such as archive or remove. (P3)

## F. UI/UX issues by severity

| Sev | Issue |
|---|---|
| P0 | C1: verification results invisible. C2: "All gates satisfied" on REVIEW. |
| P1 | C3: answer repair shown as a rejected question. C4: "Verified" on unverified legacy items. Outdated PS8/PS2-only copy. Coarse progress. Review reasons not categorised. Legacy records indistinguishable. Default count of 10, which is about a 10-minute wait at the measured ~60 s per candidate. |
| P2 | C5: Demo with no note that answers weren't checked. Zero claims shown as a failure. Answer/premise metrics missing from summaries. Unbounded page-number list in the bank pager. |
| P3 | Dead code: `pages/Dashboard.jsx` (unimported) and unused API client functions (`generateAndVerify`, `generate`, `progress`, `strategies`, `runDemo`, `jobs`). |

## G. Backend and integration issues by severity

| Sev | Issue | Is backend work needed? |
|---|---|---|
| P1 | Progress stages too coarse for 60-s candidates. | **Yes, small and additive:** `_emit` calls for `verifying` / `checking_answer` / `repairing_answer`. It touches progress events only; no decision logic. |
| P2 | Each 1.5-s poll returns the full job, with all results and evidence. A 1-candidate job is 10.8 KB per poll and grows with the count. | Optional (`?compact=1`). Not needed for the MVP on localhost. |
| P2 | No server-side guard against concurrent jobs: each start spawns a thread, and the UI disables the button only per tab. Storage stays safe (atomic writes). | Optional: 409 when a job is running. |
| P2 | `/validation-reports/stats` has no answer or premise counts. | Optional; the client can count from the reports it loads (limit 200). |
| P2 | Jobs live in memory (lost on restart). | Defer: reports persist. |
| P2 | Eval JSON reports cited by `docs/answer_eval/RESULTS.md` are **untracked**, so they were not in `9852b6c`. | Repo hygiene: commit or link. |

## H. Responsive issues by severity

Measured with scripts on every section at all 9 widths: page overflow, element overflow
outside scroll containers, grid columns and target sizes.

| Sev | Issue |
|---|---|
| — | No horizontal overflow at any width. No clipped content. Grids are correct: Reports 1 / 2 / 3 columns at ≤1440 / 1920 / 2560 px. |
| P2 | Touch tablets at exactly 768 px get desktop-sized controls. The 44-px rule applies only below 768 px, and the Review Queue has about 184 targets under 44 px. These are still above the WCAG 2.2 AA minimum of 24 px, so this is polish, not a failure. |
| P3 | Hint paragraphs have no width cap at large widths: Reports "59 older reports…" is 2,397 px wide at 2560, and the Verifier contract note is 2,351 px. |
| P3 | Count-stepper buttons are 40×44 at phone widths. |
| Not measured | Candidate cards with answer/premise panels don't exist yet. They must be measured once built. Screenshots timed out in the DevTools browser, so the measurements are script-based. |

## I. Recommended Phase 3 scope

**Make the verification the product already does visible, honest and actionable.** The
pipeline is correct; the UI hides most of it and, in two places, misstates it. Scope:

1. **M1 (P0, frontend only): show verification honestly.**
   - Answer and premise panels in the same gate-grid language.
   - Correct summary labels, derived from the backend's decision and statuses.
   - Regeneration history that distinguishes answer repair from question regeneration.
   - "Not answer-verified (legacy)" labelling.
   - Updated copy.
2. **M2 (P1, small backend + frontend): honest progress and sensible defaults.**
   - Finer progress stages (additive `_emit` only).
   - Default count of 3.
   - A Demo note that answer checking is off in demos.
3. **M3 (P1, frontend first): review triage.**
   - Reason categories and filters, and answer evidence in the Review Queue.
   - Bulk actions only if time allows.

## J. Out of scope

- Any change to PS8, PS2, the premise or answer decision logic, thresholds, contracts or
  the sandbox.
- A redesign or new visual system. The existing tokens already match `DESIGN.md`.
- Auth or multi-user features; persistent job store or database migration.
- Poll-payload compaction, a concurrent-job guard, and stats-endpoint extensions (P2,
  later).
- Deleting legacy data. Label it; don't delete it.
- New pages. The dead `Dashboard.jsx` is removed only if M4 is done.

## K. Implementation order

1. **M1.1** A shared `verificationChecks(item)` derivation, next to `gateChecks`, plus
   **answer and premise gate grids on `CandidateCard`**, and fixtures and tests. This is
   display-only.
2. **M1.2** Fix the Reports `gateSummary` (C2) to read decision, answer and premise. Add
   the same grids to Reports cards.
3. **M1.3** Make `RegenerationDetail` render `action`, `answer_failure` and
   `premise_status` (C3).
4. **M1.4** Add legacy labelling in Bank and Reports (C4); update the copy (D).
5. **M2** Progress stages (backend `_emit` plus a label map), default count, Demo note.
6. **M3** Review triage.
7. **M4 (optional polish)** Tablet targets, hint width caps, dead code, untracked eval
   artifacts.

## L. Test strategy

- **Frontend (vitest + Testing Library):** add fixtures built from **real job JSON**
  covering:
  - answer PASS, FAIL, UNVERIFIABLE and SKIPPED, and null (Demo);
  - premise TRUE, FALSE and UNVERIFIABLE, plus NOT_APPLICABLE (allowed by the
    schema, though the validator currently stores `premise: null` in its place). It must
    read "no defect claimed — not applicable", never as a failure (Codex P3-001);
  - an answer-repair history and a false-premise history;
  - a legacy record without `answer_validation`.

  Assert on visible text and labels. Two regression tests are required: C2 (a REVIEW
  card never says "All gates satisfied") and C4 (a legacy record never says "Verified").
  Keep the existing 18 tests green.
- **Backend:** for M2 only, a test that the new progress stages are emitted in order. All
  670 existing tests stay green, and M1 touches no backend code.
- **Manual and live:**
  - Run the Demo job and one real 1-candidate job, and inspect the card.
  - Re-run the 9-width overflow script. The new panels are the main layout risk.

## M. Risk assessment

| Risk | Likelihood | Mitigation |
|---|---|---|
| UI work breaks the working pipeline | Low | M1 and M3 are frontend-only. M2's backend change is limited to additive progress events, with backend tests. |
| New panels misstate verification | Medium | Derive only from backend fields. Unknown or absent means "not checked", never "passed". Use fixtures from real JSON and add the C2 and C4 regression tests. |
| Fixtures drift from the backend schema | Medium | Build fixtures from captured `GET /jobs/{id}` output. The OpenAPI `AnswerValidation`/`PremiseValidation` schemas are the contract. |
| Layout regressions from denser cards | Medium | Re-run the 9-width script. Keep panels collapsible, like the existing evidence folds. |
| Scope creep into a redesign | Medium | Stop after M1–M3. Treat M4 as optional. |

---

## Proposed milestones

1. **M1: verification made visible and honest (P0/P1, frontend only).** *Recommended
   Phase 3 milestone.*
2. M2: honest progress and defaults (P1, small additive backend).
3. M3: review triage (P1).
4. M4: polish (P2/P3, optional).

## First implementation task (not started)

**M1.1:** add `verificationChecks(item)` and answer and premise gate grids to
`CandidateCard`, derived only from `answer_validation` and `answer_validation.premise`.

- **Absent means "not checked", never "passed".** That covers absent data, `SKIPPED`,
  and null in Demo.
- **Premise null or `NOT_APPLICABLE`** means "no defect claimed". Show it as neutral,
  neither failed nor verified.
- **Tests:** fixtures from real job JSON, covering every answer status, premise status,
  Demo null and legacy. Existing tests stay green.
- **Backend:** no changes.

---

## Review focus (for the independent reviewer)

Please check specifically:

1. Is the proposed Phase 3 scope (M1–M3) too broad?
2. Was any important MVP blocker missed? Verify against the frontend (`frontend/src`) and
   the backend job, report and storage APIs (`backend/app`).
3. Does any proposed UI work risk breaking the working pipeline?
4. Is the backend work actually necessary (M2's progress-stage emits), or could it be
   avoided?
5. Is the test strategy (section L) sufficient?
6. Is the implementation order (section K) sensible? Is M1.1 the right first task?
