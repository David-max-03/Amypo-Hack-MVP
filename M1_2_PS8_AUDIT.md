# Phase 3 M1.2: PS8 functional audit

*Read-only audit. No code was changed, and no generation job was run for it.*

> **DRAFT — not the final acceptance checklist.** It stays a draft until the official PS8
> problem statement is provided. Only R1–R3 are quoted from official text. R4–R20 are
> **reconstructed** from the team's own documents and are **not** claimed to be official.
> No requirement here was invented. Each one cites the document it comes from.
> The evaluation harness and campaign are in `M1_2_PS8_EVAL_PLAN.md`.

**Code audited:** `22148f6` (M2). **Prepared:** 2026-12-16, for the 2026-12-21 review.

**Naming:** `PHASE3_AUDIT.md` used "M1.2" for the Reports summary-label fix, which shipped
in M1.1. This document is the user's redefined M1.2, the PS8 functional audit.

---

## 0. Read this first: the source of the requirements

**The official PS8 problem statement is not in the repository.** I searched every
Markdown, text and JSON file and the Stage 2 build report (`.docx`). The repo holds:

- **One verbatim quote** of the official Stage 2 bar (`BUILD_STATUS.md`):
  > *"A working variation engine that generates at least 10–15 valid variations for one
  > domain from a single seed question, with a basic /generate endpoint … built without
  > external APIs."*
- **Requirements the team restated** from the official text, without quoting it, in
  `BUILD_STATUS.md`, `README.md`, `docs/MODEL_CARD.md` and the `.docx`:
  - the `/generate` contract;
  - a near-duplicate rate under 10% ("the metric PS8's automated scorer targets");
  - difficulty equivalence;
  - controlled strategies and solution methods;
  - an answer key for every variation;
  - at least 5 domains;
  - the Stage 3 target of "60 variations in under 5 minutes".
- **The submission checklist** (`README.md`), which includes "evaluation report from the
  provided harness" and "3–5 minute demo video".

So the checklist below has two parts. **R1–R3** come from the verbatim quote. **R4–R20** are
reconstructed from the team's restatements and are marked as such. **Before December 21,
please provide the official PS8 document** so the reconstructed rows can be confirmed or
corrected, especially Stage 3 and how "valid" and "duplicate rate" are scored (see gaps G1
and G9).

---

## 1. Requirements checklist

Paths are relative to `backend/app/` unless shown otherwise. For each requirement: what it
means, where it is implemented, how to test it, the evidence needed for December 21, and
any gaps.

### R1. At least 10–15 valid variations from one seed, in one domain *(verbatim)*
- **Meaning:** one seed question and one domain produce 10 to 15 variations that are each
  valid. "Valid" isn't defined in the quote; we read it as passing PS8 structural
  validation, which is the team's reading too.
- **Implemented in:** `api/routes_ps8.py` `generate()` (`/generate`): plan → generate in
  parallel waves → `validate_candidate` → regenerate rejected candidates (up to 2) →
  return the accepted ones. `pipeline.run_pipeline` is the integrated route.
- **How to test:** `POST /api/v1/generate` with count 10 and with count 15, recording
  `accepted_count`. Automated tests: `test_ps8_validation.py` (43), `test_integration.py`
  (40).
- **Evidence for Dec 21:** a fresh run on the current code. The Stage 2 run
  (`docs/acceptance/05_generate_count10.json`, 10/10) dates from 2026-09-29, before the
  Seed Contract, strategy contracts, answer verification, M1.1 and M2.
- **Gaps:** G3 (all evidence predates the current code), G4 (validity is judged only by
  our own validator), G9 (does "10 valid" mean 10 accepted out of 10 requested?).

### R2. A basic `/generate` endpoint with the PS8 contract *(verbatim, plus restated fields)*
- **Meaning:** `POST /generate` takes a seed, domain and count, and returns variations,
  each with `question`, `answer_key` and a numeric `difficulty`, plus a top-level
  `duplicate_rate`.
- **Implemented in:** `schemas.py` `GenerateRequest` (`count` 1–60, default 10),
  `GenerateVariation` (`difficulty: float`, documented as "PS8 contract: numeric 0..1"),
  `GenerateResponse`; route in `api/routes_ps8.py`; `openapi.yaml`.
- **How to test:** schema-validate every saved response (all fields present and typed);
  check that `openapi.yaml` matches the code (`scripts/export_openapi.py`).
- **Evidence for Dec 21:** saved request/response pairs for every test run; a fresh
  `openapi.yaml` diff showing no drift.
- **Gaps:** the official field names can only be confirmed against the official text (G1).
  Extra fields are additive.

### R3. Built without external APIs *(verbatim)*
- **Meaning:** no paid or remote LLM or API; everything runs locally.
- **Implemented in:** `core/ollama_client.py` (local Ollama, `qwen2.5-coder:7b`);
  `core/embeddings.py` (local MiniLM and an NLI cross-encoder); `config.py`.
- **How to test:** `GET /health` shows the local Ollama host and local models; grep for
  remote API clients; optionally, a run with networking off after the models are cached.
- **Evidence for Dec 21:** the health snapshot from each run; a short dependency
  statement.
- **Gaps:** none known. An offline run would be the strongest proof (optional).

### R4. Near-duplicate rate under 10% *(restated: "the metric PS8's automated scorer targets")*
- **Meaning:** few output variations are near-duplicates of one another.
- **Implemented in:** `ps8/validation/engine.py` `compute_duplicate_rate` (pairwise:
  MiniLM ≥ 0.86 or Jaccard ≥ 0.75); `validators.validate_duplicate` (against the seed,
  this run and the stored bank). Thresholds are in `config.py`.
- **How to test:** the returned `duplicate_rate`, **plus an independent measurement** (see
  the plan).
- **Evidence for Dec 21:** both numbers for every run, and the distribution of each
  variation's nearest-neighbour similarity.
- **Gaps:** **G2 (important).** `/generate` computes `duplicate_rate` over the
  **accepted** variations only (`routes_ps8.py:234`). Those already passed the duplicate
  validator *with the same thresholds*, so **0.0 is close to guaranteed by construction**
  and does not show the generator avoids duplicates. A reviewer may notice this.
  `pipeline.py:549` measures over PASS + REVIEW, which is less circular.

### R5. Difficulty equivalent to the seed *(restated)*
- **Meaning:** each variation sits at the seed's difficulty, or at the requested
  difficulty shift.
- **Implemented in:** `ps8/seed_parser.py` `estimate_difficulty` (a heuristic over signal
  words, length and Big-O mentions); `validators.validate_difficulty` (within ±0.20,
  `config.difficulty_tolerance`); `difficulty_shift` on the request.
- **How to test:** the distribution of difficulty scores and deltas per run, and a
  difficulty-shift run (easy or hard). Automated tests are in `test_ps8_validation.py`.
- **Evidence for Dec 21:** score histograms; a shift demonstration.
- **Gaps:** **G6.** The estimator is a heuristic that has given whole runs the same score
  (all 0.55 in the Stage 2 run, noted in `BUILD_STATUS.md`), so "matched" is weak
  evidence. A small human-rated sample would make it credible.

### R6. Concept and learning objective preserved, with no drift *(restated)*
- **Meaning:** a variation tests the same concept as the seed. A linked-list seed must not
  become an array question.
- **Implemented in:** `validators.validate_concept` (keyword overlap or MiniLM similarity,
  plus a data-structure anchor); `ps8/contract.py` (the Seed Contract's required elements);
  `validators.validate_strategy`.
- **How to test:** per-run concept-check counts and rejection reasons;
  `test_semantic_drift.py` (45); `scripts/drift_eval.py` (10 seeds × 10 domains).
- **Evidence for Dec 21:** concept results per run; the drift evaluation re-run or cited
  with its date (`docs/drift_eval/RESULTS.md`, 2026-10-01).
- **Gaps:** drift was measured at 5 variations per seed. It is untested at 30 and 60, where
  `README.md` says "diversity runs out at scale".

### R7. Controlled variation strategies *(restated)*
- **Meaning:** variations come from named, controlled strategies, not random rewording.
- **Implemented in:** `ps8/strategies.py` (5: scenario, constraint, parameter, structure,
  representation); `ps8/variation_planner.py` (round-robin, every strategy used before any
  repeats); `GET /strategies`.
- **How to test:** the strategy distribution per run; strategy-contract checks.
- **Evidence for Dec 21:** distribution tables (expected 2 × 5 at count 10).
- **Gaps:** none known.

### R8. Different solution methods *(restated; coding only)*
- **Meaning:** variations require different solution approaches.
- **Implemented in:** `ps8/methods.py` (4 for coding: iterative, recursive, auxiliary
  stack, rebuild); `validators.validate_method` (the method is verified in the answer-key
  code); planner rotation (5 × 4 covers 20 pairs).
- **How to test:** the method distribution, and the "verified in answer" count.
- **Evidence for Dec 21:** distribution tables for each run.
- **Gaps:** methods exist only for coding seeds. Other domains vary by strategy alone, as
  `README.md` states.

### R9. A meaningful variation, not a paraphrase *(restated)*
- **Meaning:** a variation differs from the seed in substance, not just in wording.
- **Implemented in:** `validators.validate_variation` (similarity to the seed ≤ 0.80, or
  ≤ 0.86 when the method verifiably changes).
- **How to test:** the similarity-to-seed distribution; paraphrase rejection counts.
- **Evidence for Dec 21:** the distribution per run; a few examples side by side.
- **Gaps:** none known beyond G4.

### R10. An answer key for every variation *(restated)*
- **Meaning:** every variation ships an answer key. A reviewer will also expect it to be
  **correct**.
- **Implemented in:** `validators.validate_answer_key` (coding keys must be real code);
  `answers/` (Phase 2: sandbox execution against independent references, SQL, SymPy,
  grounding).
- **How to test:** presence and form for every variation; correctness through the answer
  validator.
- **Evidence for Dec 21:** a code-form count per run; **answer-correctness results** for
  the 10 and 15 runs.
- **Gaps:** **G5.** `/generate` does **not** execute answer keys (0 references to the
  answer validator in `routes_ps8.py`). Only `/generate-and-verify` and the jobs API do.
  `BUILD_STATUS.md` still lists "answer keys are not executed" as a limitation, so that
  wording is now stale for the integrated path but still true for `/generate`.

### R11. Regeneration from rejection feedback *(restated)*
- **Meaning:** rejected variations are regenerated with their exact rejection reasons, and
  the replacements are re-validated.
- **Implemented in:** `routes_ps8.py` (`regenerate`, `regeneration_attempts`,
  `regenerated_accepted`); `pipeline.py` (the regeneration and repair loop,
  `max_regeneration_attempts = 2`); `generation_engine.regenerate_one` and
  `repair_answer`.
- **How to test:** regeneration counts and recovery per run; the M2 stage tests;
  `test_integration.py` regeneration tests.
- **Evidence for Dec 21:** regeneration and recovery numbers per run; one before/after
  example.
- **Gaps:** none known.

### R12. At least 5 domains, and `GET /domains` *(restated)*
- **Meaning:** the engine supports at least 5 subject domains.
- **Implemented in:** `ps8/domains.py` (7: programming, mathematics, science, business,
  language, health, general knowledge); `GET /domains`; `GET /taxonomy` (14 CS subject
  areas).
- **How to test:** `test_domains_meets_the_ps8_minimum_of_five`; a live `GET /domains`.
- **Evidence for Dec 21:** the endpoint output; one small generation in a non-programming
  domain.
- **Gaps:** generation quality outside programming is lightly evidenced (drift evaluation,
  5 per seed).

### R13. `GET /health` *(restated)*
- **Implemented in:** `api/routes_health.py`.
- **How to test:** a live call before every run.
- **Evidence for Dec 21:** a snapshot per run.
- **Gaps:** none known.

### R14. Low-confidence candidates go to human review *(restated; integrated track)*
- **Implemented in:** `decision/decision_engine.py`; `pipeline.py` (retry cap → REVIEW);
  the review-queue API and UI.
- **How to test:** `test_integration.py`; live REVIEW items (one was produced on
  2026-12-16).
- **Evidence for Dec 21:** an integrated-run summary.
- **Gaps:** not a `/generate` behaviour.

### R15. One-command Docker startup *(restated)*
- **Implemented in:** `Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`.
- **How to test:** `docker compose up -d` on the current code, then health.
- **Evidence for Dec 21:** a fresh container code check like `01_container_code_check.txt`.
- **Gaps:** last verified on 2026-09-29, before the sandbox, answer verification and
  M1.1/M2.

### R16. Seed parsing *(restated, `.docx`)*
- **Meaning:** extract the domain, topic, concept, question type, difficulty and learning
  objective from the seed.
- **Implemented in:** `ps8/seed_parser.py` (heuristic, with optional field-by-field
  refinement by the model).
- **How to test:** `test_ps8_parsing.py` (34); `seed_metadata` in every response.
- **Evidence for Dec 21:** `seed_metadata` from the runs.
- **Gaps:** none known.

### R17. Count up to 60 *(restated)*
- **Implemented in:** `GenerateRequest.count` (`le=60`).
- **How to test:** the 60 run.
- **Evidence for Dec 21:** the 60-run output.
- **Gaps:** **G9.** The last 60 run (pre-contract) accepted 46/60. Whether 60 *requested*
  or 60 *accepted* is required is unknown.

### R18. Generation time: Stage 3 target of 60 variations in under 5 minutes *(restated)*
- **Implemented in:** parallel waves (`generation_concurrency`); Ollama
  `OLLAMA_NUM_PARALLEL`.
- **How to test:** the wall time of each run, under recorded hardware and settings.
- **Evidence for Dec 21:** a timing table, honestly reported.
- **Gaps:** **G7.** Not met: the last measurement was 1,818 s (30.3 min). The default
  `generation_concurrency` is **1** (`config.py:58`), while the README's commands use 4, so
  every run must state it.

### R19. Evaluation report from the organisers' harness *(restated, submission checklist)*
- **Gaps:** **G11.** The harness was never received. Ask the organisers, or state it
  plainly.

### R20. 3–5 minute demo video *(restated, submission checklist)*
- **Gaps:** **G12.** Not recorded.

---

## 2. Gaps and uncertainties, by priority

| # | Priority | Gap | Proposed handling |
|---|---|---|---|
| G1 | **P0** | The official PS8 text is not in the repo, so R4–R20 are reconstructed | The user provides the official document; we reconcile the checklist before testing at 30 and 60 |
| G2 | **P0** | `/generate`'s `duplicate_rate` is circular (accepted only, same thresholds) | Report it, and add an independent duplicate measure over *all* candidates (offline, from the saved JSON, no code change) |
| G3 | **P0** | All PS8 evidence predates the current code (Sep 29 – Oct 1) | Re-run everything at `22148f6` |
| G4 | P1 | "Valid" is judged only by our own validator | A human spot-check of a fixed sample, plus answer execution on the 10 and 15 runs |
| G5 | P1 | `/generate` doesn't execute answer keys | Run 10 and 15 through `/generate-and-verify` (persist off) as well |
| G6 | P1 | The difficulty estimator is flat or heuristic | Report the distribution; a human difficulty rating on the sample; one shift run |
| G7 | P1 | The Stage 3 speed target is not met | Measure honestly under fixed settings; don't claim it |
| G8 | P1 | Runs read the stored bank (22 items), so results depend on its state and earlier runs | Run against a fresh copy of the data directory each time (`AMYPO_DATA_DIR`) |
| G9 | P1 | "N valid": N accepted, or N requested? | Report requested, accepted and rejected; confirm against the official text |
| G10 | P2 | Non-coding domains are thinly evidenced | One count-10 run in mathematics |
| G11 | P2 | No organiser harness | Request it, or state it |
| G12 | P2 | No demo video | Separate task |
| G13 | P2 | `BUILD_STATUS.md` is stale (Sep 29 numbers, "answer keys not executed") | Refresh it from the new runs after the plan is approved |

---

## 3. Controlled test plan: 10, 15, 30 and 60

### 3.1 Fixed conditions for every run
- **Code:** `22148f6`, with the SHA recorded in every evidence file. No code changes during
  the campaign.
- **Data isolation (G8):** each run uses a **fresh copy** of `data/` from one snapshot
  (bank = the current 22 items, hash recorded), through `AMYPO_DATA_DIR`. A second backend
  instance on **port 8001** keeps the running app and its real data untouched.
- **Model and runtime:** Ollama `qwen2.5-coder:7b` (digest recorded),
  `OLLAMA_NUM_PARALLEL=4`, `AMYPO_GENERATION_CONCURRENCY=4`, the default temperatures, and
  no sampler seed. Runs are stochastic, and the report says so.
- **Machine:** Apple M5, 16 GB, **AC power, Low Power Mode off** (the Stage 2 run was on
  battery); recorded with `pmset -g batt`.
- **Seed and domain:** "Write a function to reverse a singly linked list." / programming,
  the same as all earlier evidence, so results are comparable.
- **Endpoint:** `POST /api/v1/generate` (the PS8 contract), regeneration on. The 10 and 15
  runs also go through `/generate-and-verify` with `persist:false` to test answer
  correctness (G5).
- **Captured per run:** the request, the full response JSON, wall time, `timings_ms`, a
  health snapshot, an environment file (SHA, model digest, concurrency, power state,
  data-snapshot hash), and the Ollama log excerpt.
- **Output location:** `docs/ps8_eval/<timestamp>_count<N>/`. It is not committed until you
  approve.

### 3.2 Metrics per run (all from the saved JSON)

| Metric | Source |
|---|---|
| requested / generated / accepted / rejected; regeneration attempts and recovered | response |
| `duplicate_rate` as returned | response |
| **Independent duplicate rate** over **every** candidate (accepted + rejected + earlier attempts), same thresholds; and over accepted at a **stricter** threshold (MiniLM ≥ 0.80) to show the margin | offline analysis (G2) |
| Each variation's nearest-neighbour similarity (min, median, max) | offline analysis |
| Strategy distribution; method distribution; methods verified in the answer key | `structural_validation` |
| Difficulty score distribution and delta to the seed; matched count | `structural_validation` |
| Concept preserved; answer key is code; paraphrase rejections | `structural_validation` |
| Histogram of rejection reasons | `rejected[].reasons` |
| Wall time; seconds per accepted variation; vs the Stage 3 target | wall clock, `timings_ms` |
| **10 and 15 only:** answer status (PASS / FAIL / UNVERIFIABLE) through the integrated path | `/generate-and-verify` |
| **Human spot-check:** 10 accepted variations per run (all of them for count 10), rated valid / invalid with a reason, plus a difficulty rating (easy / medium / hard) | a reviewer's sheet (G4, G6) |

### 3.3 Runs, targets and estimated time

Pre-registered targets. Results are reported as they come, pass or fail.

| Run | Purpose | Target (pre-registered) | Est. time* |
|---|---|---|---|
| **10** `/generate` | Stage 2 bar | ≥ 10 accepted; returned and independent duplicate rate < 10%; 5 strategies × 2; code answer keys 10/10 | ~4–6 min |
| **10** `/generate-and-verify` | Answer correctness | report answer PASS / FAIL / UNVERIFIABLE; no target until the first measurement | ~12–18 min |
| **15** `/generate` | Stage 2 upper bar | ≥ 15 accepted; duplicate rate < 10% (both) | ~6–8 min |
| **15** `/generate-and-verify` | Answer correctness | as for 10 | ~18–25 min |
| **30** `/generate` | Scale | acceptance rate ≥ 80% (≥ 24); independent duplicate rate < 10% | ~13–16 min |
| **60** `/generate` | Stage 3 scale and speed | acceptance rate reported; independent duplicate rate < 10%; **time < 5 min is expected to FAIL** (last 30.3 min) | ~30–35 min |
| *optional* **10** in mathematics | Breadth (G10) | ≥ 8 accepted | ~5 min |

\* Based on earlier measurements: 15 in 370 s and 60 in 1,818 s with concurrency 4 on AC;
~60–100 s per candidate on the integrated path with answer verification. **Total: about
1.5–2 hours of machine time.**

### 3.4 Order and stop rules
1. **Pre-flight (no generation):** health; the full test suite (673 passed with services
   up); start the 8001 instance on a fresh data copy; record the environment.
2. **10 → 15 → 30 → 60**, one at a time.
3. **Stop and report, without fixing,** if a run:
   - crashes or returns an invalid contract;
   - shows an independent duplicate rate ≥ 10%;
   - shows any accepted coding variation without a code answer key.

   No threshold or code is tuned mid-campaign. Any change would invalidate the earlier
   runs.
4. **After the runs:** human spot-check sheets; one summary table across all four counts;
   a refreshed `BUILD_STATUS.md` PS8 section, for your approval.

### 3.5 What this plan needs from you
- **The official PS8 document (G1).**
- **Approval for two non-application additions:**
  1. a second backend instance on port 8001 with an isolated data copy;
  2. an evaluation script for the independent duplicate metric and the tables. I propose
     `scripts/ps8_eval.py`, a new file that changes no application code.
- **A human reviewer** for the spot-check sample (about 45 variations at 10 + 15 + 10 + 10,
  roughly 30–45 minutes).
- **Your choices:** whether to include the optional mathematics run, and whether to run
  10 and 15 twice to show variance (about 15 extra minutes).
