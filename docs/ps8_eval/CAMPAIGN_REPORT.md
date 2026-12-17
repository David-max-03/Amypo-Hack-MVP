# PS8 evaluation campaign: consolidated report (M1.2)

- **Code:** `22148f6`. **Model:** qwen2.5-coder:7b (`dae161e27b0e`, Q4_K_M), Ollama 0.35.0,
  `OLLAMA_NUM_PARALLEL=4`. **Backend:** `AMYPO_GENERATION_CONCURRENCY=4`, temperature 0.85,
  top_p 0.95, num_predict 600, max 2 regenerations. Thresholds unchanged.
- **Machine:** Apple M5, 16 GB, AC power, Low Power Mode off (recorded per run).
- **Seed:** "Write a function to reverse a singly linked list." / programming.
- **Condition:** empty bank (approved), plus one earlier run against the 22-question bank
  (`count10_a`).
- **Isolation:** every run used a fresh data copy and a separate backend on :8001 behind a
  recording proxy. Production `data/` was byte-identical before and after every run; the
  bank is still 22 questions and identical to HEAD.
- **Integrity:** 0 contract errors and 0 capture misses in all 6 runs.
- **Methodology:** `M1_2_PS8_EVAL_PLAN.md`. **Raw evidence:** one folder per run.

---

## 1. Results per run

| Run | Bank | Requested | Accepted | Rejected | Wall (s) | s / accepted | Regenerations / recovered |
|---|---|---|---|---|---|---|---|
| count10_a | 22 (same seed) | 10 | **6** | 4 | 359 | 59.8 | 13 / 4 |
| count10_a_eb | empty | 10 | **8** | 2 | 335 | 41.9 | 8 / 3 |
| count10_b_eb | empty | 10 | **7** | 3 | 583 | 83.2 | 11 / 3 |
| count15_a_eb | empty | 15 | **11** | 4 | 490 | 44.5 | 11 / 2 |
| count15_b_eb | empty | 15 | **10** | 5 | 453 | 45.3 | 12 / 1 |
| count30_eb | empty | 30 | **26** | 4 | 973 | 37.4 | 20 / 10 |

**Pre-registered targets:**

| Target | Result |
|---|---|
| 10 runs: ≥ 10 accepted | **missed** (8, 7) |
| 15 runs: ≥ 15 accepted | **missed** (11, 10) |
| 30 run: ≥ 24 accepted | **met** (26) |
| Accepted-set duplicate rate < 10% | **met in every run** (0.0) |
| Every accepted coding variation has a code answer key | **met** (62/62) |
| 0 contract errors | **met** |

Across the empty-bank runs, **62 of 80 requested variations were accepted (77.5%)**.

**Strategy and method coverage at 30:** strategies 6 / 6 / 3 / 6 / 5 (representation is
under-represented); methods 7 / 7 / 5 / 7 (rebuild is under-represented).

**Rejection reasons, all five empty-bank runs combined** (including candidates later
regenerated):

| Reason | Count |
|---|---|
| Near-duplicate | 61 |
| Paraphrase of the seed | 33 |
| Solution method not verified in the answer | 27 |
| Answer key not code | 7 |
| Concept | 2 |

## 2. Reproducibility comparison (same conditions, two runs each)

| Pair | Accepted | Wall | Duplicate rate, all candidates | Duplicate rate, first attempts |
|---|---|---|---|---|
| 10a vs 10b | 8 vs 7 | 335 vs 583 s | 0.53 vs 0.67 | 0.27 vs 0.40 |
| 15a vs 15b | 11 vs 10 | 490 vs 453 s | 0.35 vs 0.43 | 0.20 vs 0.25 |

- **Acceptance is stable** within ±1.
- **Wall time is not stable:** it varies up to 1.7× at count 10, driven by how many
  regenerations a run needs (8 vs 11).
- Generation is stochastic (no sampler seed, by design), so single-run numbers should be
  quoted as ranges.

## 3. Independent duplicate analysis

| Run | Accepted-only (API = recomputed) | All candidates (primary) | Symmetric | First attempts | Own-lineage matches | Accepted at 0.80 | Nearest-neighbour similarity, median / max |
|---|---|---|---|---|---|---|---|
| count10_a (bank 22) | 0.0 | 0.565 (13/23) | 0.78 | 0.50 | 3 | 0.17 | 0.74 / 0.83 |
| count10_a_eb | 0.0 | 0.526 (10/19) | 0.79 | 0.27 | 2 | 0.38 | 0.81 / 0.83 |
| count10_b_eb | 0.0 | 0.667 (14/21) | 0.76 | 0.40 | 2 | 0.29 | 0.80 / 0.85 |
| count15_a_eb | 0.0 | 0.346 (9/26) | 0.54 | 0.20 | 3 | 0.09 | 0.78 / 0.85 |
| count15_b_eb | 0.0 | 0.429 (12/28) | 0.68 | 0.25 | 1 | 0.20 | 0.79 / 0.84 |
| count30_eb | 0.0 | 0.400 (20/50) | 0.56 | 0.33 | 0 | 0.31 | 0.82 / 0.86 |

- **The output set meets the < 10% target in every run.** The API's own figure is
  circular, since it is measured over accepted variations after the duplicate validator
  has run. My independent recomputation agrees with it every time.
- **The generator itself repeats heavily:** 35–67% of all candidates near-duplicate an
  earlier one. Only 0–3 per run resemble the very candidate they were regenerated from, so
  this is **repetition across candidates**, not a regeneration artifact. One template
  dominates: "You are a … managing … each item is a node in a singly linked list".
- **Accepted variations sit just under the threshold.** The median nearest-neighbour
  similarity is 0.78–0.82, against the 0.86 threshold, and 9–38% of the accepted set would
  count as duplicates at 0.80. The < 10% result depends on the 0.86 threshold.
- **The stored bank matters.** Against 22 variations of the same seed, acceptance fell to
  6/10, and 16 of the 19 duplicate rejections were against the bank. One candidate was a
  verbatim copy of a bank question that the prompt listed as one to avoid.
- 0–4 candidates per run near-duplicated the seed itself.

## 4. Difficulty equivalence

**Not demonstrated.** All 78 accepted variations across the 6 runs scored exactly **0.55**,
against a seed score of 0.51 (|delta| 0.04), so "matched" is 100%. But the estimator gave
**one value to every variation** of this seed, so the check cannot distinguish easier
variations from harder ones. This confirms gap G6: difficulty equivalence needs a human
rating or a better estimator before it can be claimed.

## 5. Answer verification (a separate measurement; not part of the generation metrics)

The app's own answer validator was run on the accepted variations of count10_a_eb and
count15_a_eb (sandbox plus an independent reference; `reliability=None`).

| Run | n | PASS | FAIL | UNVERIFIABLE |
|---|---|---|---|---|
| count10_a_eb | 8 | 3 | 1 | 4 |
| count15_a_eb | 11 | 3 | 4 | 4 |
| **Total** | **19** | **6 (32%)** | **5 (26%)** | **8 (42%)** |

**The FAILs must not be read as "wrong answers."** Reading all five answer keys by hand
(not re-executed):

- **0 of 5** contain a wrong algorithm. Each is a correct reversal.
- **2** cannot run as shipped: a module-level call to an undefined `Node(...)`, and an
  undefined `ListNode` with a prose line inside the code. PS8's "answer key is code" check
  passes both.
- **2** look like **checker limitations:** a custom 2-argument node class, and a listed
  test written as newline-separated text.
- **1** is unclear without the checker's per-input evidence, which the harness did not
  save (a harness gap, now known).

**UNVERIFIABLE (8):**
- 3 had only 1 usable test input where 3 are needed;
- 4 had references that disagreed with each other;
- 1 had no reference.

**Conclusion:** only **6/19 (32%)** of accepted `/generate` answer keys are verified correct,
and the checker's FAIL is not yet reliable for PS8 output. Answer correctness cannot be
claimed for `/generate` at the Dec 21 review beyond "6/19 verified".

## 6. Performance comparison

| Run | Wall (s) | s / accepted | Model calls | Model time (s) | Effective parallelism (model time ÷ wall) | Output tokens |
|---|---|---|---|---|---|---|
| count10_a_eb | 335 | 41.9 | 20 | 726 | 2.2 | 7,709 |
| count10_b_eb | 583 | 83.2 | 22 | 1,072 | 1.8 | 7,263 |
| count15_a_eb | 490 | 44.5 | 27 | 1,389 | 2.8 | 8,661 |
| count15_b_eb | 453 | 45.3 | 29 | 1,334 | 2.9 | 10,333 |
| count30_eb | 973 | 37.4 | 51 | 2,866 | 2.9 | 17,700 |

- **The cost per accepted variation falls with scale** (37 s at 30), because parallelism
  approaches about 3 of the 4 slots.
- **A 60 run is projected at about 30–35 min.** The Stage 3 target of 60 in under 5 min
  (300 s) is **about 6–7× away** on this hardware.

## 7. Known limitations

1. **The official PS8 statement has not been provided.** The duplicate-rate formula, the
   meaning of "valid" and the Stage 3 criteria are the team's restatements (audit G1).
2. **The duplicate metric uses the app's own definition** (MiniLM ≥ 0.86 or Jaccard ≥ 0.75).
   It is template-sensitive and is not human-judged.
3. **One seed, one domain;** n of 10–30 per run; stochastic generation.
4. **The difficulty estimator is flat for this seed** (section 4).
5. **Answer checking:** run with `reliability=None`; the per-input evidence was not saved;
   FAILs are classified by manual reading only.
6. **Incidents in the run** (none changed results):
   - **First attempt stopped after count10_a.** My original stop rule was wrong: it stopped
     on the all-candidates rate. The amended rule (accepted set) and the empty bank were
     approved.
   - **Hung analysis step.** count15_b_eb's analysis hung for about 30 min on a Hugging Face
     Hub update check with no timeout. It was fixed by using the cached models offline in
     the harness only. The re-analysis gave identical metrics.
   - **Proxy port not released.** The recording proxy didn't release its port in-process.
     This is fixed; it didn't affect runs.
7. **Audit finding for R3** ("built without external APIs"): the app's backend contacts the
   Hugging Face Hub at startup to check for model updates. This is not an inference API,
   but it is a network dependency.

## 8. Recommendation on the 60-question test

**Proceed with one 60 run at count 60, empty bank, with the same rules.**

- The harness was stable over 6 runs: 0 integrity misses, 0 contract errors, and
  production data unchanged every time.
- Acceptance improved with scale (87% at 30), and R17 ("count up to 60") and the Stage 3
  timing need direct evidence.
- **Expected:** about 50/60 accepted; an accepted-set duplicate rate of 0.0 (a stop rule
  protects it); about 30–35 min; and the Stage 3 speed target **FAILED**, to be reported
  as measured.

**More important for Dec 21 than the 60 run:**

1. **Answer-key quality.** Decide how to present 6/19 verified. Fix the harness to save the
   checker's evidence. Review the checker's node-class and test-format handling. Note that
   PS8 accepts keys that can't run.
2. **Difficulty.** A human rating on a sample.
3. **Diversity margin.** Accepted variations sit close to the 0.86 threshold.

---

## ERRATUM (added 2026-12-17; the text above is unchanged)

**This corrects §5 "Answer verification".** The historical numbers above (6 PASS, 5 FAIL,
8 UNVERIFIABLE out of 19) are what the checker reported at the time, and they stand as the
record of that run. **The interpretation of the FAILs in §5 was wrong.**

- §5 said "**0 of 5** contain a wrong algorithm. Each is a correct reversal."
  **Incorrect.** Re-running the checker with full evidence
  (`M1_2_ENGINEERING_INVESTIGATION.md` §2) shows:
  - **2 of the 5 FAILs are genuinely wrong answers** (#8 `q_6d99be341b`, #9 `q_8fcccbb2fc`).
    The "auxiliary stack" code pops nodes and prepends them, which rebuilds the list in its
    original order. My manual reading missed it.
  - **2 of the 8 UNVERIFIABLEs are also genuinely wrong**, with the same bug (#2
    `q_f74c3252b0`, #5 `q_e6143ef8f3`). They escaped as UNVERIFIABLE because the checker
    dropped every input on which its reference failed.
  - The other 3 FAILs were checker limitations or an answer key that is not self-contained,
    not wrong algorithms.
  - A static scan found the same bug in **6 of the 19 auxiliary-method answer keys** across
    the campaign.
- §5's conclusion, "answer correctness cannot be claimed beyond 6/19 verified", still
  stands. These checker defects were then fixed in E1.1 (`M1_2_E1_1_PLAN.md` §7–§8).
