# Phase 3 M1.2: PS8 evaluation plan and harness

**Status:** prepared and dry-run verified. **No generation job has been run.** The campaign
waits for approval.

**Companion:** `M1_2_PS8_AUDIT.md` (the requirements checklist, a DRAFT until the official
PS8 statement is provided). **Code under test:** `22148f6`.

**Harness:** `scripts/ps8_eval.py`, a new file. It changes no application code, threshold
or data.

---

## 1. Evaluation script design

`scripts/ps8_eval.py` has five subcommands:

| Subcommand | What it does |
|---|---|
| `snapshot` | Freezes `data/` from **git HEAD** (`git archive`) into `$TMPDIR/amypo-ps8-eval/snapshot/<sha>/` and records a SHA-256 per file. It uses the *committed* data, not the working tree, which holds uncommitted app data. |
| `run --label L --count N` | One isolated `/generate` run (sequence below). `--dry-run` does everything except generate. **Count 60 is refused** without `--allow-60`. |
| `analyze RUN_DIR` | Computes every metric **from the saved files only**, so results can be re-derived at any time. It uses the application's own similarity functions and the run's recorded thresholds. |
| `report RUN_DIR…` | One table across runs. |
| `answers RUN_DIR` | **A separate measurement:** answer correctness of the accepted variations, using the app's answer validator (sandbox + reference model). It writes to its own file and never enters the generation metrics. It needs its own approval. |

**The `run` sequence:**
1. **Refuse to start** if:
   - the backend code differs from HEAD;
   - port 8001 or 11435 is busy;
   - Ollama is unreachable;
   - a job is running in the main app on :8000 (it would share Ollama and distort timings).
2. Copy the snapshot to a **fresh** `$TMPDIR/amypo-ps8-eval/runs/<run_id>/data`.
3. Hash the production `data/`.
4. Resolve and save the backend's **effective configuration** with the same environment
   the backend gets (`settings.json`: model, temperatures, top_p, concurrency, every
   threshold).
5. Start the **recording proxy** on :11435, in front of Ollama on :11434.
6. Start a **separate backend** on :8001 (`uvicorn backend.app.main:app`), with
   `AMYPO_DATA_DIR` set to the fresh copy, `AMYPO_OLLAMA_HOST` set to the proxy and
   `AMYPO_GENERATION_CONCURRENCY=4`.
7. Wait for `/health`, then save it. **Abort** if the backend is not using the proxy.
8. Send one `POST /api/v1/generate`; time it on the client; save the **raw response
   byte-for-byte**.
9. Stop the backend and the proxy. Re-hash the production `data/` and **abort loudly if it
   changed**. Record which files in the run's own copy changed (only `audit_logs.json` is
   expected).
10. Write `manifest.json`, then run `analyze`.

**Why a recording proxy:** `/generate`'s response does **not** contain every candidate.

- When a rejected variation is regenerated into an accepted one, its earlier text is
  dropped (`routes_ps8.py`, `keep()` stores no history).
- Unparseable model output never appears at all.

The proxy records every model request and response exactly as exchanged, so it is the
only source that covers *all* candidates. It needs no code change: the backend already
reads `AMYPO_OLLAMA_HOST`. Each regeneration prompt carries `REJECTED QUESTION: …`, so every
regenerated candidate is linked to the exact parent it replaced.

**Verified without generating:**
- **Dry run:** the 8001 backend came up behind the proxy (model available, corpus 150);
  production `data/` was byte-identical before and after; the run's own copy was
  unchanged; both ports were freed; the main app on :8000 stayed up.
- **Synthetic analysis check:** with a deliberate near-duplicate, a regeneration, a
  seed-parsing call and an unparseable output, every expected value matched: primary
  0.25, symmetric 0.5, first attempts 0.3333; correct parent linkage; the code-fenced
  output parsed.

---

## 2. Duplicate-rate methodology

### Formula (primary: all candidates)

Let **C = (c₁ … cₙ)** be **every candidate question the model produced in the run**:
first attempts, regenerations, and parse retries that yielded a question, **whether
accepted or rejected**. They are taken from the proxy capture and ordered by model
completion time.

```
dup(i) = 1  if there is some j < i with  cos(e_i, e_j) ≥ τs  or  J(c_i, c_j) ≥ τl
         0  otherwise

D_all  = Σ dup(i) / n
```

- **e:** L2-normalised `all-MiniLM-L6-v2` embeddings, from the app's own
  `embeddings.similarity_matrix`.
- **J:** Jaccard over content-token sets, from the app's own `text_utils.jaccard`.
- **τs = 0.86, τl = 0.75:** read from the run's recorded `settings.json`
  (`duplicate_semantic_max`, `duplicate_lexical_max`).

This is exactly the formula of the app's `compute_duplicate_rate`, applied to the *full*
candidate set instead of the accepted set.

### Reported alongside the primary rate

| Measure | Definition | Why |
|---|---|---|
| `all_candidates_symmetric` | share of candidates that have a near-duplicate **anywhere** in C | order-free upper bound; D_all ≤ D_sym |
| `first_attempts_only` | D over first attempts only | the generator's diversity before any regeneration |
| lineage split | of D_all's duplicates, how many match **their own regeneration ancestor** vs another candidate | separates "a rewrite still resembles what it replaced" from true repetition |
| `returned_by_api` and `accepted_recomputed` | the API's number, and the same formula over the accepted set | a consistency check (they must agree); the API number is circular (see the audit, G2) |
| `accepted_strict_margin` | the accepted set at τs = 0.80 | how close accepted variations come to the threshold |
| `accepted_nearest_neighbour_similarity` | min, median and max of each accepted variation's closest other variation | the distribution, not just a pass/fail count |
| near-duplicates of the **seed** / of the **stored bank** | candidates over threshold against the seed / the 22 stored questions | reported separately, never mixed into D_all |

### Limitations

1. **It uses the app's own definition of "duplicate":** its similarity model, token
   measure and thresholds. It shows what the app would count, not human judgement.
   MiniLM can miss the same task worded differently, or flag different tasks that share a
   template. Human spot-checks cover this.
2. **The official scorer's formula is unknown** (audit G1). It may use another embedding
   model, threshold or counting rule. This number is ours, and it is labelled that way.
3. **It depends on order:** the first of a pair is never counted, and with parallel waves
   the completion order is partly arbitrary. D_sym bounds the effect.
4. **Regenerations are included, as required.** A rewrite that still resembles the
   candidate it replaced counts as a duplicate. That reflects the regeneration process, not
   the shipped output, which is why the lineage split is reported.
5. **Unparseable model outputs have no question,** so they are excluded from n and counted
   separately.
6. **Extraction can differ from the app's cleaned text.** Raw output is parsed leniently
   (code fences, extra prose). An integrity check requires every question the API returned
   to be found in the capture; any run with misses is flagged.
7. **n is small at 10 and 15** (about 12–25 candidates), so one duplicate moves the rate
   by 4–8 points. Counts are always shown with rates, and the repeats show the variance.
8. **One seed and one domain** for comparability with earlier evidence. This is not a
   claim about other seeds.

---

## 3. Data isolation strategy

| Concern | Measure |
|---|---|
| Production data is never written | The evaluation backend's `AMYPO_DATA_DIR` points at a fresh copy, and every data path derives from it (`config.py`; no hard-coded `data/` paths elsewhere; no `.env`). `data/` is hashed before and after each run, and the run aborts if anything changed. |
| Runs don't contaminate each other | Each run gets a **new** copy of one frozen snapshot, so every run de-duplicates against the same 22-question bank and nothing a run writes reaches the next. |
| Reproducible starting point | The snapshot comes from **git HEAD**, with each file hashed in every manifest. Your uncommitted app data (the 2026-12-16 job's review item) is not part of it. |
| The running app is untouched | A separate process on :8001; the app on :8000 keeps running. A preflight refuses to start while :8000 has a job running. |
| Code is what the SHA says | A preflight refuses if `backend/` differs from HEAD. |
| Analysis can't touch production | `analyze` and `report` set `AMYPO_DATA_DIR` to a scratch directory before importing app modules. |
| Outputs are separate | Evidence goes to `docs/ps8_eval/<run_id>/`. It is untracked, and nothing is committed without approval. Working data copies live under `$TMPDIR`, outside the repo. |

---

## 4. Expected output format

```
docs/ps8_eval/20261217T093000Z_count10_a/
  manifest.json          git SHA, clean flag, seed/domain, snapshot path + per-file hashes,
                         env overrides, machine (model, CPU, memory, power, Low Power Mode),
                         Ollama (version, model digest, OLLAMA_* env), wall_s, HTTP status,
                         production_data_unchanged, work_data_changed_files
  settings.json          the backend's effective configuration (every threshold, temperatures)
  health.json            /health of the evaluation backend at start
  request.json           the exact request
  response.json          the raw /generate response, byte-for-byte
  ollama_captures.jsonl  every raw model request and response (prompt, options, output, timings)
  backend.log            the evaluation backend's log
  candidates.json        every extracted candidate: kind, parent, rejection reasons, duplicate match
  metrics.json           all metrics (sections below)
  summary.md             a one-page table of the run
  answers.json           (only if the separate `answers` step is approved and run)
```

`metrics.json` sections map to the requested metrics:

| Requested metric | Section |
|---|---|
| Generation time | `time`: wall_s, timings_ms, s_per_accepted, model call count, model time, tokens, Stage 3 target flag (60 runs only) |
| Accepted and rejected counts | `counts`: requested, accepted, rejected_final, captured candidates (first / regenerated), unparseable |
| Independent duplicate rate | `duplicates` (section 2) |
| Difficulty equivalence | `difficulty`: matched, |delta| stats, score stats, **distinct scores** (flatness indicator), difficulty rejections |
| Concept preservation | `concept`: preserved, keyword-overlap and objective-similarity stats, concept rejections |
| Answer-key availability | `answer_key_availability`: present, is code, substantive, with test cases. **Availability only.** |
| Regeneration attempts | `counts.regeneration_attempts`, `regenerated_accepted`, captured regenerations, lineage |
| Validation results | `validation`: per-check passes on the accepted set; rejection-reason categories over **all** rejections, including ones later regenerated |
| Model configuration | `model` and `thresholds` (from `settings.json` and `manifest.json`) |
| *(separate)* Answer correctness | `answers.json` only |

Example `summary.md` row layout (from the synthetic check, not real results):

```
| Duplicate rate, all candidates (primary) | 0.25 (1 of 4; 0 match their own lineage) |
| Duplicate rate, all candidates, symmetric | 0.5 |
| Duplicate rate, first attempts only | 0.3333 |
| Duplicate rate returned by the API (accepted only) | 0.0 (recomputed 0.0) |
```

---

## 5. Exact commands

Run from the repo root. Nothing below has been run except the snapshot and the dry run.

```bash
# --- Pre-flight (once) -----------------------------------------------------
# a. Ollama with 4 parallel slots, matching the README and all earlier evidence.
#    The running instance has NO OLLAMA_NUM_PARALLEL set; this restart needs approval.
pkill -f "ollama serve"; OLLAMA_NUM_PARALLEL=4 ollama serve &
# b. AC power, Low Power Mode off (recorded automatically), no job running on :8000.
.venv/bin/python -m pytest backend/tests -q                 # expect 673 passed with services up
.venv/bin/python scripts/ps8_eval.py snapshot               # done: 22148f6, 7 files
.venv/bin/python scripts/ps8_eval.py run --label preflight --count 10 --dry-run \
    --out-root "$TMPDIR/ps8_preflight"                      # done once; repeat after the Ollama restart

# --- Campaign (one at a time; stop rules below) ------------------------------
.venv/bin/python scripts/ps8_eval.py run --label count10_a --count 10
.venv/bin/python scripts/ps8_eval.py run --label count15_a --count 15
.venv/bin/python scripts/ps8_eval.py run --label count10_b --count 10   # repeat
.venv/bin/python scripts/ps8_eval.py run --label count15_b --count 15   # repeat
.venv/bin/python scripts/ps8_eval.py run --label count30   --count 30

# --- LOCKED until separately approved ----------------------------------------
.venv/bin/python scripts/ps8_eval.py run --label count60 --count 60 --allow-60

# --- Cross-run table ---------------------------------------------------------
.venv/bin/python scripts/ps8_eval.py report docs/ps8_eval/*_count*

# --- Separate measurement, separate approval: answer correctness ----------------
.venv/bin/python scripts/ps8_eval.py answers docs/ps8_eval/<run_id>_count10_a
.venv/bin/python scripts/ps8_eval.py answers docs/ps8_eval/<run_id>_count15_a
```

**Estimated machine time** (from earlier measurements at concurrency 4, on AC):
10 ≈ 4–6 min · 15 ≈ 6–8 min · 30 ≈ 13–16 min. **The five approved runs come to about
35–45 min.** The 60 run (≈ 30–35 min) comes later.

**Pre-registered targets** (reported pass or fail, never adjusted):
- **10:** ≥ 10 accepted.
- **15:** ≥ 15 accepted.
- **30:** ≥ 24 accepted (80%).
- **Duplicate rate:** independent D_all < 10% on every run.
- **Answer keys:** every accepted coding variation has a code answer key.
- **Contract:** 0 contract errors.

**Stop rules:** stop and report, **without fixing**, on any of these:
- a crash or HTTP error;
- a contract error;
- a capture integrity miss;
- production data changed;
- D_all ≥ 10%;
- an accepted coding variation without a code answer key.

No threshold, prompt or model setting changes during the campaign.

---

## 6. Decisions needed before executing
1. **Restart Ollama with `OLLAMA_NUM_PARALLEL=4`?** (Recommended.) The current instance
   has no setting, and every earlier result used 4, so timings would not be comparable.
   The restart takes a few seconds; the main app stays up.
2. **Approve the five runs** (count10_a, count15_a, count10_b, count15_b, count30).
3. **The separate `answers` measurement** on count10_a and count15_a: yes or no.
4. **The official PS8 statement.** The checklist in `M1_2_PS8_AUDIT.md` stays a DRAFT
   until then.
