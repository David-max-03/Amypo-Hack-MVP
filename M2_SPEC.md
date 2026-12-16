# Phase 3 M2: honest progress and sensible defaults

**Source:** `PHASE3_AUDIT.md` sections D, F, G, I.2 and K.5. **Baseline:** commit `7c6e581`
(M1.1).

## Problem

- The backend emits only four progress stages: `parsing_seed`, `generating`,
  `regenerating` and `decided`.
- For about 60 s per candidate (PS8, PS2, the premise check, sandbox runs) the UI keeps
  saying "Generating variation n".
- An answer repair is reported as "Regenerating variation n", even though the question is
  kept.
- The Generate form defaults to 10 candidates, which is about a 10-minute wait.

## Requirements

1. **Finer progress stages.** The backend emits a progress event as each real step
   *starts*:

   | Stage | When |
   |---|---|
   | `validating` | PS8 structural validation of an attempt starts |
   | `verifying` | PS2 reliability verification starts (only when PS2 runs) |
   | `checking_answer` | Answer validation starts. This includes the premise check, which runs inside it. Emitted only when the answer is actually checked, never for a SKIPPED answer. |
   | `repairing_answer` | An answer repair starts (question kept) |

   - Every event carries the same `total`, `done`, `variation` and `attempt` fields as
     the existing events.
   - **Progress events only.** Decision logic, gates, thresholds, the history record, the
     persisted data and the order of the work are unchanged.
   - **Deliberate deviation from "additive only":** a repair attempt now emits
     `repairing_answer` *instead of* `regenerating`. Emitting both would put a
     regeneration that never happened into the event stream. Question regenerations
     still emit `regenerating`. No backend consumer branches on the stage name: `jobs.py`
     stores it, and only the UI labels it.
2. **Labels.** `PipelineProgress` gives each new stage a plain label. The comment claiming
   that the UI cannot observe validation is removed, since it now can. An unknown future
   stage falls back to a neutral "Working on variation n", never a wrong claim.
   - `decided` no longer claims "validating & verifying the next" (a guess the UI could
     not observe). It reads "Variation n decided — starting the next", or just
     "Variation n decided" for the last one.
3. **Default count of 3.** A fresh Generate form (no job on screen) defaults to 3, not 10.
   - **Unchanged existing behaviour:** while a job is on the page, running or finished,
     the form restores *all* of that job's settings (seed, subject area, target difficulty,
     count). That way the form matches the results shown beneath it.
   - Resetting only the count would pair the old seed with a different count. Changing
     the restore for every field is outside M2 (Codex M2-1, see `PHASE3-REVIEW-LOG.md`).
   - **The backend API defaults are unchanged** (they are API contracts, and not what the
     audit flagged).
4. **Demo note.** Already delivered in M1.1: the Demo banner says answer and premise
   checks are off, and the Demo card's panels say "not checked". No further change.

## Non-goals

- No change to PS8, PS2, the premise or answer logic, the decision engine, thresholds,
  contracts or the sandbox.
- No per-test sandbox progress. That would need validator changes.
- No poll compaction.

## Verification

- **Backend (new):**
  - An answer-repair run emits exactly `parsing_seed, generating, validating, verifying,
    checking_answer, repairing_answer, validating, verifying, checking_answer, decided`,
    with `attempt` 1 for the first evaluation and 2 for the repair and re-evaluation.
    The answer validator is scripted so the test needs no Docker.
  - The Demo run (question regeneration, answers off) emits `regenerating`, never
    `repairing_answer` or `checking_answer`.
  - A question that fails PS8 (answer SKIPPED) never emits `checking_answer`, and the
    validator is never called.
- **Frontend (new):** each new stage renders its label; a repair says "Question kept"
  and never "Regenerating"; `decided` makes no claim about the next variation; an
  unknown stage is neutral. The existing Generate test now expects `count: 3`.
- **Proof** (`backend/tests/test_progress_stages.py`, `frontend/src/test/progress.test.jsx`):
  - `cd frontend && npx vitest run` → **51 passed**, 0 failed (42 before M2, plus 9 new).
  - `npx vite build` → production build passes.
  - `.venv/bin/python -m pytest backend/tests`:
    - with Ollama and Docker stopped: **605 passed, 68 skipped, 0 failed**. The skips
      need Ollama or the Docker sandbox, so they are skipped, not passed.
    - with both running: **673 passed, 0 skipped, 0 failed**.
  - **Mutation checks:** each of these makes a test fail:
    - a repair reported as `regenerating`;
    - the `checking_answer` emit removed;
    - the repair label removed;
    - the default count set back to 10.
  - **Independent inspection:** Codex (requested model gpt-6-luna), REVISE, with one
    finding (M2-1). Its disposition is in `PHASE3-REVIEW-LOG.md`; the user decided to
    keep the existing restore behaviour.
- **Live verification** (Ollama `qwen2.5-coder:7b`, Docker sandbox):
  - **Demo:** PASS on attempt 2, chip "Question regenerated". The pipeline's event
    stream was exactly `parsing_seed, generating, validating, verifying, regenerating,
    validating, verifying, decided`. The warm run takes about 0.6 s, so the UI (polling
    every 1.5 s) displayed only "Validating variation 1 · PS8 structure".
  - **One real candidate (100 s):** the UI showed seed analysis, generation, two
    question regenerations (with the PS8 duplicate reasons), then "Checking the answer
    to variation 1 · premise & answer · attempt 3" for about 42 s. Final decision
    REVIEW: PS8 and PS2 passed, but the answer was UNVERIFIABLE because the references
    disagreed. Every label matched the backend's stage at the time.
  - **Not seen live:** PS8 and PS2 take 0.1–0.4 s on a warm server, so they fall between
    polls; the backend records a PS2 verdict on every attempt. An answer repair (the job
    had no answer FAIL) and an unknown stage (never emitted) are covered by the tests
    above.
  - **Responsive:** 5 sections at 320, 375, 390, 768, 1024, 1280, 1440, 1920 and 2560 px.
    There is no page or element overflow, no overlap and no target under 24 px. The
    progress card, measured from its exact markup with the longest M2 strings, fits at
    every width.
