# P3-A4: PS8 Assessment Quality Report

Status: **FINAL**. Paths are relative to `<evidence-archive>/A4/`.

**Summary:**
- Over 10 live runs (47 delivered questions, 5 domains, all 4 types), **70 % of delivered keys are correct**. Hard items are worst: 6/14.
- **"Verified" is right 73 % of the time:** 22 of 30 verified keys are correct, and 6 are false PASSes, all from the same-model solver.
- **Difficulty labels agree with my rubric 51 % of the time**, and are always too high when they disagree. Labels are the requested slot difficulty and are never checked.
- **Strict near-duplicates are 4.3 %** (6.4 % counting same-fact pairs), under the PS8 10 % limit in this sample. Until my fix, the product did not measure this for assessments.
- 8 fixes are proposed, with diffs and 114 deterministic tests. They make the checks and reports more honest; they did **not** measurably raise key correctness in the small post-fix sample.

## 0. Setup, rules and live budget
- **Requirements source:** the official PS8 PDF, read directly. The parts that matter here:
  - "a comprehensive question set with appropriate metadata tags (topic, subtopic, difficulty level, question type)";
  - "the corresponding answer key for every question";
  - "every variation must ship with its own correct answer key";
  - "difficulty must remain equivalent";
  - "near-duplicate variations must be < 10 % of output";
  - judging: Distinctness/Duplicate 30 %, Difficulty-equivalence agreement with human raters 30 %, Domain coverage and answer-key correctness 25 %.
- **Worktree:** `<worktree-a4>`. Its `backend/app/ps8/assessment.py` was byte-identical to main (`cmp` → SAME_AS_MAIN), and main already holds Tier 1. `backend` resolves to `<worktree-a4>/backend/__init__.py`. I wrote only in the worktree and in `<evidence-archive>/A4/`.
- **Backend:** `tools/serve.py` starts uvicorn on 127.0.0.1:8804 with:
  - `AMYPO_DATA_DIR=<worktree-a4>/data` and `AMYPO_GENERATION_CONCURRENCY=4` (as in Compose);
  - qwen2.5-coder:7b, sandbox `amypo-sandbox:3`, MiniLM loaded;
  - `OllamaClient.generate` wrapped so that **every LLM call is logged** (prompt, response, error, duration) in `runs/llm_calls_*.jsonl`. No product code is changed by this.
  - **Baseline server:** PID 68847, running the unfixed code. Stopped once baseline B1-B6 were done.
  - **Post-fix server:** PID 51959 (children 51962 caffeinate and 52232), running the worktree with all fixes.
- **Live runs:** each run is driven by `tools/live_run.py`:
  1. It takes `phase3/ollama.lock.d` and writes `A4 <ts> <purpose>` to its owner file.
  2. It POSTs `/assessments/jobs` and polls every 1 s.
  3. It saves the job, the saved record, and the JSON and CSV exports (`runs/<run>.json`, `runs/<run>_export.*`).
  4. It releases the lock.

  There is one lock per run (each held between 21 s and 6.7 min), a 30 s gap between runs, and a self-cancel at 18 min. Runs after the overnight sleep are wrapped in `caffeinate -i`.
- **Power:** BATTERY for every run (`pmset -g batt`, recorded in each run file). **All timings are battery, indicative only, and are not performance figures.**
- **Live LLM calls (counted from the logs):**
  - Baseline B1-B6: 13 + 14 + 13 + 18 + 11 + 12 = **81**.
  - Solver replay v1: **1** (it crashed on a pydantic forward reference before the first verdict; log kept as `runs/llm_calls_solver_replay_attempt1_crashed.jsonl`) + **27**.
  - Solver replay v2: **27**.
  - Post-fix P1-P3: 17 + 14 + 13 = **44**.
  - Final-code P4: **18**.
  - **Total: 198 live LLM calls**, over **10 generation runs** (B1-B6, P1-P4) and 3 replay passes (1 + 27 + 27).
  - Every call was made while I held the lock. The longest hold was 6.7 min (B6).
- **Process events:**
  - The first baseline driver was killed at its time limit while B5 waited for the lock (A2 held it). B5 and B6 were re-run by `tools/run_baseline_b56.sh`. No run was lost or duplicated: B1-B4 completed before the kill.
  - One replay attempt was killed while waiting for the lock and made 0 calls.

## 1. Method and rubric
### 1.1 Key correctness
- I worked out every delivered key independently: arithmetic and chemistry by hand, and code by reading and tracing it.
- Each key gets one verdict:
  - **correct**;
  - **wrong**: wrong, flawed in substance, or attached to an ill-posed or malformed question with no determinable answer;
  - **disputable**: defensible but imprecise.
- The verdicts and a reasoning note for every question are in `judgments_baseline.py` and `judgments_after.py`.
- **Rejected attempts** (keys the product's check FAILED and regenerated) are never shown by the API. I audited them from the LLM log, which records every generated item: `REJECTED` in `judgments_baseline.py`.
- Product check vs my verdict:
  - **false PASS:** "verified" but the key is wrong.
  - **false FAIL:** the product rejected a correct key.
  - **wrong-but-unverifiable:** "unverifiable" and the key is wrong.

### 1.2 Difficulty rubric (applied identically to every question)
| Level | Criterion |
|---|---|
| easy | Single-step recall of a definition, fact or formula, or a direct one-step application where the question names the method ("factor x²+5x+6", "molar mass × moles", "BFS for unweighted shortest paths"). |
| medium | Apply a concept to a concrete case in about 2 steps, choose between methods, compare two concepts with justification, or implement a standard routine fully specified in the question. |
| hard | 3 or more dependent steps, an edge case or misconception that must be reasoned through, combining concepts, or code with non-trivial invariants. |
| not rated | Ill-posed or malformed (no determinable answer). Excluded from the agreement denominator and counted separately. |

- **Agreement** means my level equals the product's label.

### 1.3 Subtopic alignment, near-duplicates
- **Subtopic:**
  - **ok:** the content fits the requested subtopic, or the topic when none was requested;
  - **partial:** related but not the subtopic;
  - **off:** off-topic.
  - Plus: requested subtopics with no delivered question.
- **Near-duplicates (judge view), counted against an earlier question in the same run:**
  - **strict:** the same question reworded or on the same template, which an automated near-duplicate scorer targets;
  - **same_fact:** one item states the fact another asks for.
- **Measured:** MiniLM cosine and token Jaccard for every pair within each run, across runs, and against the 22-question bank (`tools/metrics.py`), plus the PS8 scorer function `ps8.validation.engine.compute_duplicate_rate`.

## 2. Baseline (unfixed code): runs and measured results
### 2.1 Runs (5 PS8 domains, all 4 types, 6 difficulty mixes)
| Run | Domain / request | Mix | Types | Delivered | Checks V/U/F | Shortfall | Regen | LLM calls | Wall (battery) |
|---|---|---|---|---|---|---|---|---|---|
| B1 | data_structures "Hash tables", 3 subtopics | 34/33/33 | all 4 | 6/6 | 3/3/0 | 0 | 0 | 13 | 110 s |
| B2 | mathematics "Quadratic equations", 3 subtopics | 50/50/0 | all 4 | 6/6 | 5/1/0 | 0 | 1 | 14 | 59 s |
| B3 | science "Stoichiometry", none | 0/50/50 | MCQ, fill-in, descriptive | 6/6 | 4/2/0 | 0 | 2 | 13 | 53 s |
| B4 | business "Break-even analysis", 2 subtopics | 34/33/33 | all 4 | 5/6 | 2/3/0 | 1 hard MCQ (key failed ×3) | 3 | 18 | 98 s |
| B5 | language "English verb tenses", 3 subtopics | 60/40/0 | MCQ, fill-in, descriptive | 4/5 | 2/2/0 | 1 easy MCQ (near-duplicate ×2 after a false FAIL) | 2 | 11 | 21 s |
| B6 | algorithms "Graph traversal", **5 subtopics for 4 questions** | 0/25/75 | MCQ, coding, fill-in | 4/4 | 3/1/0 | 0 | 1 | 12 | 399 s |
| **Total** | | | | **31/33** | **19/12/0** | 2 | 9 | **81** | |

- Readable dumps: `runs/dump_B*.txt`.
- Metrics output: `metrics_baseline.txt`, from `tools/metrics.py judgments_baseline.py B1..B6`.

### 2.2 Answer-key correctness (n = 31 delivered; 95 % Wilson intervals)
**Overall: 23/31 = 74 % correct [57-86 %], 1 disputable, 7 wrong.**

| Type | Correct | Disputable | Wrong |
|---|---|---|---|
| MCQ | 8/10 | 0 | 2 |
| Fill-in | 8/11 | 1 | 2 |
| Coding | 3/4 | 0 | 1 |
| Descriptive | 4/6 | 0 | 2 |

| Label | Correct | Disputable | Wrong |
|---|---|---|---|
| easy | 7/9 | 0 | 2 |
| medium | 11/13 | 0 | 2 |
| **hard** | **5/9 (56 %)** | 1 | 3 |

- **Hard is the weak spot:** the model writes ill-posed or malformed "hard" items.
- **The wrong keys:**
  - B1 q3: coding; load factor counts non-empty buckets.
  - B1 q4: descriptive; "power of two" is called good for modulo hashing.
  - B1 q5: MCQ; ill-posed, no capacity given.
  - B3 q4: MCQ; weak acid + strong base, key pH 7.0 (it is basic).
  - B3 q5: fill-in; CH4 coefficient 2, should be 1.
  - B5 q1: fill-in; "future continuous" for an unspecified future time.
  - B5 q2: descriptive; irregular verbs "take -ed/-d".
- **Caveat:** these are small per-type samples. The intervals overlap heavily, so no per-type ranking is claimed.

### 2.3 The product's own checks vs my verdict
| Type / status | n | Correct / disputable / wrong | Notes |
|---|---|---|---|
| MCQ verified (solver) | 10 | 8/0/2 | **false PASS: B1 q5 (ill-posed), B3 q4 (shared misconception)** |
| Fill-in verified (solver) | 8 | 6/1/1 | **false PASS: B3 q5 (malformed)** |
| Fill-in unverifiable | 3 | 2/0/1 | wrong-but-unverifiable: B5 q1 |
| Coding verified (sandbox) | 1 | 1/0/0 | |
| Coding unverifiable | 3 | 2/0/1 | wrong-but-unverifiable: B1 q3 (no usable reference) |
| Descriptive unverifiable (PS2) | 6 | 4/0/2 | wrong-but-unverifiable: B1 q4, B5 q2. No descriptive key reached "verified" (neutral grounding is not counted) |

- **P(correct | verified) = 15/19 = 79 % [57-91 %].** That is 3 false PASSes out of 19 "verified", all from the same-model independent solver.
- **P(correct | unverifiable) = 8/12 = 67 %.**
- **Contradicted coding key delivered as "unverifiable" (A3-D8), reproduced live in B4 q3.** The check reported "the answer and the independent reference disagree on 2 of 8 inputs and the other references did not settle it".
  - Here the key was actually right (FC/(P−V)), and the first reference was the weak one: `int()` floor, and None when P ≤ V (`runs/llm_calls_baseline.jsonl`).
  - A3's R1 q7 was the opposite case: a wrong key delivered the same way. So the outcome "seen contradicted" is a coin-flip signal (1 right, 1 wrong in the two observed cases). The contract still forbids shipping it as merely "unverifiable".
- **Rejected keys (FAIL → regenerated), audited from the LLM log: 7 key FAILs.**
  - **4 true FAILs:** B4 hard MCQ ×3, all keys wrong; B6 ill-posed "which scenario requires a stack".
  - **1 false FAIL:** B5 "unspecified time before now" → "Present perfect" is correct; the solver chose "Past simple".
  - **2 disputable:** B2 factorize, an ambiguous pair-order spec where the references kept only a ≤ b; B3 Ca(NO3)2, where the key 0.62 was the nearest option to the true 0.609.
- **No delivered question carried "failed"** (0/31), as specified.

### 2.4 Difficulty equivalence (n = 29 rated, 2 ill-posed not rated)
- **Agreement: 16/29 = 55 % [38-72 %].** 13 labels are too **high** and **0 too low**.

| Product label | n | Agreement | My levels |
|---|---|---|---|
| easy | 9 | 9/9 | |
| medium | 13 | 5/13 | 8 are easy |
| hard | 7 | 2/7 | 2 easy, 3 medium |

- **Where labels come from:** the label is always the *requested slot difficulty*.
  - `plan_slots` allocates the difficulties by largest remainder, and generation copies `slot.difficulty` into `difficulty` and `tags.difficulty` (`assessment.py` `generate_assessment`).
  - The prompt carries only a one-line gloss (`_LEVEL`).
  - **No content-based difficulty check exists for assessments.** The PS8 Difficulty & Equivalence Validator (`ps8/validation/validators.validate_difficulty`) is used only by the variation pipeline, and even there it compares the model's self-reported score.
- So "the distribution requested equals the distribution delivered" is true **by construction**, and it says nothing about the content.

### 2.5 Curriculum and subtopic alignment
- **28 ok, 3 partial, 0 off-topic** out of 31. The partial ones:
  - B2 q3: integer factor pairs under "Factoring" of quadratics;
  - B3 q4: acid-base pH under "Stoichiometry";
  - B5 q4: tagged "Present perfect" but tests the past simple.
- **Silent drop (A3-D9, live):** B6 requested 5 subtopics for 4 slots. "Connected components" got no question, and nothing in the result says so.
- **Not detectable by the product:** in B5, "Present perfect" was covered only by a mis-tagged question. Its own MCQ slot was lost to a false FAIL followed by duplicate rejections. The requested subtopic overrides the model's own label unchecked (A3 characterisation).

### 2.6 Duplicates and near-duplicates
| Measure | Result |
|---|---|
| Judge view | **strict 1/31 = 3.2 %** (B3 q5 restates B3 q2's CH4 template); **strict + same_fact 2/31 = 6.5 %** (B4 q2 "fixed cost" is stated by B4 q1's key) |
| Product's own measurement | **None for assessments.** There is no `duplicate_rate` field; only a lexical reject at Jaccard ≥ 0.8 on raw question text, within the run |
| Lexical pairs ≥ 0.8 | 0 of 67 within-run pairs |
| MiniLM ≥ 0.86 within runs | 1 (0.878, exactly the strict duplicate). The next pair is 0.737; the same_fact pair scores 0.61 (semantic models do not see "one key answers another question") |
| PS8 scorer `compute_duplicate_rate` (fill-in filled) | B3 0.167, all other runs 0 |
| Across runs (398 pairs) | 0 at ≥ 0.86; max 0.416 |
| Against the 22-question bank | max 0.383 |

- **Against the PS8 target (< 10 %):** met in this sample (3.2 % strict, 6.5 % including same_fact). A3 measured 10 % (3/30) on other topics. Both samples are small (about 30), so **the honest statement is "around the limit, and not measured by the product"**.
- **Duplicate loop (new):** B5's correct MCQ was rejected by the solver (a false FAIL). Both regenerations repeated the same question, and each was rejected as a near-duplicate *of the rejected attempt* (the rejected text stays in `accepted`), so the slot was lost.
- **Cross-domain avoid-list contamination: NOT present in the assessment path** (asked by the lead, after A2's `/generate` finding at pipeline.py:170 and routes_ps8.py:94).
  - In `assessment.py`, the avoid list is `run.by_type[slot.question_type]`: only the current run's accepted questions. Storage is read only to save and load assessments; the bank is never read.
  - Measured on the logged prompts: 42 baseline generation prompts, 22 avoid lines, **0 not from the same run, 0 from the question bank**.
  - The proposed `fix_duplicates` keeps it run-local (it widens the list to all types *within* the run). That is pinned by `test_avoid_list_is_run_local_never_the_bank_or_other_domains`, which puts a bank question and an earlier saved assessment from another domain in storage and asserts that neither appears in any prompt.

## 3. Defects (reproduction · severity)
Unit reproductions:
- `tests on main` means my test file run against unmodified main code: `pytest/new_tests_against_main.txt`, 73 of 106 failing. Final set: 77/110 failing on main (`pytest/new_tests_against_main.txt`); the 4 refinement tests fail on the earlier fix versions (`pytest/refine_test_on_v1.txt`, `pytest/refine2_test_on_r1.txt`).
- The A3 audit tests are in `backend/tests/test_assessment_audit.py`, copied from A3. Baseline on main: 1 failed (A3-D1 XPASS, fixed by Tier 1), 174 passed, 16 xfailed (`pytest/baseline_audit.txt`).

| ID | Severity | Defect | Reproduction |
|---|---|---|---|
| **A4-N1** (new) | **high** | Fill-in numeric false **VERIFIED**: `_blank_canon` strips signs and decimal points, so "-4" = "4", "1.5" = "15", "0.25" = "25" | `test_a4_fix_fill_numeric.py::test_different_values_still_fail[1.5-15]` etc. fail on main |
| A3-D2 | high | Numerically equal fill-in answers ("3"/"3.0", ".5"/"0.5", "1e3"/"1000") → **failed**, so a correct key is regenerated or excluded | audit xfail (4 cases); `test_same_value_is_verified` |
| A3-D8 | high | A coding key the checker saw contradicted is delivered as "unverifiable" | live B4 q3 (this run) and A3 R1 q7; `test_contradicted_key_is_never_delivered_as_unverifiable` (4 variants: Python split, Python unsettled, SQL, math) |
| **A4-N2** (new, measured) | high | Same-model solver false PASS: 3/19 "verified" keys are wrong at baseline (ill-posed B1 q5, shared misconception B3 q4, malformed B3 q5), and 3/11 post-fix (P2 q1, q4, q5; in q4 the solver's working says 3 g, then it picks 7 g). **Not solved by any fix here** | live, §2.3 and §5 |
| A4-N3 (new) | medium | A false FAIL plus the duplicate rule makes a correct-key slot unrecoverable: B5, P3 ×2 (lexical), P1 (semantic, my v1) | live + LLM log; fixed by the §4.0 refinements (tests) |
| **A4-N4** (new, systematic) | medium | The solver confuses present perfect with past simple, so every "present perfect" key was falsely failed in B5, P3 and P4 (3/3 runs of the request). That subtopic never got a correct question; `uncovered_subtopics` now at least reports it | live, `judgments_*.py` REJECTED |
| W-IND | medium | The solver's choice is fed back to the generator. **Live twice:** B4 attempt 3 adopted the solver's "1,750 units" as its key; B6's next question took the leaked option as its topic | live, LLM log; A3 characterisation test |
| A3-D7 | medium | Key given away in the sentence. **Live twice:** B3 q2 "we need to add 2O2"; B6 q3 ends "(answer_key: cannot be performed)" | audit xfail; `test_key_given_away_in_the_sentence_is_rejected` |
| A3-D6 | medium | Several blanks accepted | audit xfail |
| A3-D3 | medium | A false-premise coding question is delivered as "unverifiable" | audit xfail |
| DIFF | medium | 13/29 labels too high; the label is the requested slot difficulty, never checked against content | §2.4 |
| DUP-M | medium | The product does not measure near-duplicates for assessments (no metric, lexical-only reject) | §2.6 |
| A3-D9 | low | Uncovered subtopics are dropped silently | live B6; audit xfail |
| A3-D4 / D5 / D11 | low-medium | Positional options shuffled; unspaced letters not stripped; "Answer: B" rejected | audit xfails |
| A3-D10 | low | The type × difficulty cross-table is not controlled | audit xfail. **Not fixed** (left as is) |
| OUT-OF-SCOPE | medium | B6 q2: `answers/input_format` read a dict adjacency list as "linked-list nodes", so a correct DFS cycle detector ended "unverifiable" | `runs/dump_B6.txt`. Belongs to the answers/validator owner |

## 4. Proposed fixes
- **Diffs:** each fix has one unified diff against main, in `fix_<name>.diff`.
  - `fix_00_audit_tests.diff` imports the A3 audit tests, with the A3-D1 xfail removed (Tier 1 fixed it). The other diffs edit that file, so **apply fix_00 first**. For `assessment.py` and `test_assessment.py`, every diff is literally against main.
  - `fix_ALL_combined.diff` is all fixes together. It equals the worktree, checked file by file with `cmp`.
  - Every per-fix diff applies cleanly to a fresh main copy (`patch --dry-run`: all OK).
- **Edit sources:** each fix is a replayable edit script `tools/fixes/<name>.py`, applied by `tools/apply_fixes.py`.
- **Scope:** only `backend/app/ps8/assessment.py` and assessment tests are touched. Changes to the assessment's own prompts are marked **PROMPT PROPOSAL** in the code and below. `prompt_builder.py` and `generation_engine.py` are untouched.
- **Isolation check:** each fix alone (main + fix_00 + that fix), run with its tests and the existing `test_assessment.py`, the audit tests and `test_tier1_hardening.py` (`pytest/per_fix_isolation.txt`):

| Fix | Result alone |
|---|---|
| coding_contradicted | 208 passed / 15 xfailed |
| fill_numeric | 220 / 12 |
| fill_blank_rules | 210 / 14 |
| mcq_formats | 236 / 9 |
| duplicates | 205 / 16 |
| subtopic_coverage | 199 / 15 |
| solver_feedback | 199 / 16 |
| solver_reasoning | 204 / 16 |

  The remaining xfails are other fixes' defects.
- **All together:** assessment tests (A4 files, existing `test_assessment.py`, audit, tier-1): 322 passed, 1 xfailed (A3-D10).
- **Full backend suite** `-m "not integration"`, before the fix_duplicates refinement: **1 failed (the known frozen `test_e13_harness::…_repo_runs_dir`), 1435 passed, 1 xfailed** (`pytest/full_suite_final.txt`). That is 1224 baseline + 110 new A4 tests + 101 passing audit tests; the xfail is A3-D10.
- **FINAL full suite** (final worktree, both refinements, `cd <worktree-a4> && pytest backend/tests -m "not integration"`): **1 failed (the same known frozen e13 test), 1439 passed, 1 xfailed** (`pytest/full_suite_final_v2.txt`). That is 1224 + 114 new A4 tests + 101 audit tests. Assessment-focused subset: 324 passed, 1 xfailed.
- **Before/after on the tests themselves:**
  - New A4 tests on unmodified main: **77 of 110 fail**, 33 pass (`pytest/new_tests_against_main.txt`). Some failures are missing attributes such as `A._CONTRADICTED_RE` rather than behaviour; the behavioural reproductions are listed in §3. All pass after the fixes.
  - Audit tests on main: 86 passed, 16 xfailed (`pytest/audit_against_main.txt`). After the fixes: **101 passed, 1 xfailed** (`pytest/audit_after_fixes.txt`). That clears 15 of the 16 remaining A3 defects; A3-D1 was already fixed by Tier 1.

### 4.0 A regression in my own fix, found live and fixed
- **What P1 showed (fix set v1):**
  1. The coding slot's first key failed its check (8 of 8 inputs).
  2. Each corrected rewrite of the same task was then rejected as a **semantic near-duplicate of the rejected attempt**, because rejected questions stay in the duplicate pool.
  3. The slot was lost (shortfall "near-duplicate of … `resize_hash_table`").
- **Refinement in `fix_duplicates`:** the semantic check compares only against questions whose key was not rejected (`run.semantic_pool`).
  - In-flight questions stay in the pool, so parallel slots still cannot both pass.
  - The lexical check against rejected attempts is unchanged, so a verbatim repeat is still refused.
- **Tests:** `test_rewrite_of_a_key_rejected_question_is_not_blocked_semantically` and `test_semantic_pool_still_blocks_kept_questions` fail on v1 (`pytest/refine_test_on_v1.txt`, 2 failed) and pass now.
- **Scope of the live numbers:** P1-P3 ran with **v1**. The refinement is validated by tests only (see §5).

| Fix (diff) | Defects | What it does | Acceptance impact | New tests |
|---|---|---|---|---|
| `fix_coding_contradicted` | A3-D8, A3-D3 | A coding check whose UNVERIFIABLE reason says the first independent reference contradicted the key and nothing confirmed it (Python split or unsettled, SQL, math), or SKIPPED/premise-false, becomes "failed". The slot is regenerated and, if it never clears, excluded with the reason. The regex is tied to the validator's own phrases by a drift-guard test | **stricter only**. Cost: a correct key that a weak first reference contradicts is regenerated (B4 q3) | 12 |
| `fix_fill_numeric` | A3-D2, **A4-N1** | Numbers are compared by value (decimal, exponent, fraction, thousands separator) **before** the text comparison. Equal → verified; different → failed. Words ("nan", "inf") are not numbers | removes false "failed" **and** false "verified"; different values never verify | 21 |
| `fix_fill_blank_rules` | A3-D6, A3-D7, fill-in shortfall | Exactly one blank; reject a key (3+ characters) that appears as a whole word or phrase in the sentence. **PROMPT PROPOSAL:** "one statement (not a question)…", plus an example | stricter | 13 |
| `fix_mcq_formats` | A3-D4, D5, D11 | Keep the order when an option is positional ("All of the above", "Both A and B"); strip unspaced letters; accept "Answer: B" and "The answer is B". Letter and text must still agree | format only | 34 |
| `fix_duplicates` | DUP-M, A3 DUP | MiniLM cosine ≥ `settings.duplicate_semantic_max` (0.86, the PS8 pipeline's threshold) is also a near-duplicate. Fill-in is compared with its blank filled. **PROMPT PROPOSAL:** the avoid list is the last 6 accepted questions of any type (still run-local). Adds **`summary.duplicate_rate`** (the PS8 scorer metric) | stricter; adds reporting | 11 |
| `fix_subtopic_coverage` | A3-D9 | `summary.uncovered_subtopics` | reporting | 3 |
| `fix_solver_feedback` | W-IND | After an independent-solver FAIL, the generator is told only that "an independent check disagreed". The shortfall reason still names the solver's choice. Execution and validation feedback are unchanged. **PROMPT PROPOSAL** | independence only | 4 |
| `fix_solver_reasoning` | **A4-N2**, A4-N3 | **PROMPT PROPOSAL** for the MCQ and fill-in solver: work it out briefly (at most 4 short sentences, 500 tokens), and NONE is allowed. NONE, or several letters, counts as a disagreement → failed → regenerated | stricter for NONE; see the replay for the verdict shifts | 12 |

- **Not proposed (outside my files, or would need review):**
  - A second model (mistral:7b) as the solver. It would evict qwen in the shared Ollama.
  - Calling descriptive "verified" only with ≥ 2 supported claims (no descriptive key reached "verified" in this sample anyway).
  - A content-based difficulty check (A3 item 8: flag only).
  - The input-format misread, which belongs to the answers/ owner.

### 4.1 Solver-prompt replay (fix_solver_reasoning), bounded live experiment
- **Set:** the 21 delivered MCQ and fill-in keys plus the 6 rejected MCQ attempts with known verdicts, with the same option order.
- **Run:** under the lock, every call logged (`runs/solver_replay_items.json`; `runs/solver_replay_v1*`, `runs/solver_replay_v2*`).
- **v1 (step by step, 350 tokens), 27 calls:**
  - False PASSes 3 → 1: B3 q5 → failed; B1 q5 → unverifiable, because the working was cut off at 350 tokens.
  - B3 q4 is still verified: the solver shares the misconception ("strong base neutralises → pH 7").
  - Rejected keys: the B5 false FAIL → verified (fixed); B4 ×3 still failed (2 via NONE).
  - **Regression:** B6's wrong key → unverifiable, because the solver answered "A, B, C, D".
  - Correct keys: B1 q2 unverifiable → verified; B2 q6 verified → unverifiable ("one real solution", a synonym).
- **v2 (brief working, 500 tokens, multi-letter = disagreement), 27 calls.** This is the proposed version; `runs/solver_replay_v2.log`.

| Set | Baseline solver | Proposed solver (v2) |
|---|---|---|
| 21 delivered keys: wrong keys "verified" (false PASS) | **3** (B1 q5, B3 q4, B3 q5) | **0** (all three → failed, i.e. regenerated) |
| 21 delivered keys: correct keys "verified" | 14 | 14 (B2 q6 lost to a synonym, "one real solution"; B1 q2 gained) |
| 21 delivered keys: wrong-but-unverifiable | 1 (B5 q1) | 1 (B5 q1, unchanged) |
| 6 rejected attempts: wrong keys still rejected | 4/4 | 4/4 (3 via NONE or multi-letter) |
| 6 rejected attempts: correct key falsely rejected (B5) | failed | failed (**not fixed**) |
| 6 rejected attempts: disputable B3 Ca(NO3)2 | failed | verified |

- **Caveats:**
  - Each item had a single call at T = 0, and the 27 items include the very items the prompt was tuned on (B1 q5 and B6 motivated v2), so this is **in-sample**. The out-of-sample check is the post-fix live runs (§5).
  - The solver is still the generator's model; a shared misconception can survive.
- **Cost:** one longer call per MCQ or fill-in check. Median solver call 3.7 s, max 13.7 s (v1 log; battery, indicative).

## 5. Post-fix live re-measurement (small, honest)
- **Requests:** the same as B1, B3 and B5 (P1, P2, P3), on the server running **fix set v1** (all fixes, before the fix_duplicates refinements of §4.0).
- **Power:** P1 on AC, P2 and P3 on battery. Timings are indicative only.
- **Outputs:** `runs/P*.json`, `runs/dump_P1.txt`, `runs/dump_P2_P3.txt`, `metrics_after_P1-P3.txt`, `judgments_after.py`.

| Run | Request | Delivered | V/U/F | Shortfall (reason) | Regen | LLM calls | `duplicate_rate` | `uncovered_subtopics` |
|---|---|---|---|---|---|---|---|---|
| P1 | = B1 (hash tables) | 5/6 | 4/1/0 | coding: key FAIL, then the rewrites were refused as *semantic* near-duplicates of the rejected attempt (the v1 regression, §4.0) | 4 | 17 | 0.0 | [] |
| P2 | = B3 (stoichiometry) | 6/6 | 4/2/0 | 0 | 3 | 14 | 0.0 | [] |
| P3 | = B5 (verb tenses) | 3/5 | 2/1/0 | MCQ + fill-in: correct keys falsely FAILED, then near-duplicates of the rejected text (lexical; fixed by refinement 2, §4.0) | 4 | 13 | 0.0 | **["Present perfect"]**, reported by the new field |

| Metric (n) | Baseline B1-B6 (31) | Post-fix P1-P3 (14) |
|---|---|---|
| Key correct | 23/31 = **74 %** [57-86] | 8/14 = **57 %** [33-79] |
| P(correct \| verified) | 15/19 = 79 % [57-91] | 6/10 = 60 % [31-83] |
| False PASS | 3 | **3** (P2 q1: no balanced option; P2 q4: the solver's working says 3 g but it picked 7 g; P2 q5: limiting reactant H₂, key N₂) |
| Wrong-but-unverifiable | 4 | 2 (descriptive P1 q3, P2 q6) |
| Difficulty agreement | 16/29 = 55 % | 6/14 = 43 % (8 too high, 0 too low) |
| Strict near-duplicates (judge) | 1/31 = 3.2 % | 1/14 = 7.1 % (P2 q6 ≈ q5, cosine 0.806, below 0.86) |
| Shortfall | 2/33 | 3/17 |

- **Reading these numbers honestly:**
  - The post-fix sample is 14 questions and **shows no improvement in key correctness**. The intervals overlap; P2 alone has 4 wrong keys.
  - The fixes make the product's statements more honest: no numeric false verify, contradicted keys not shipped, uncovered subtopics reported, duplicate rate reported, solver choice not leaked. They **do not make the 7B generator write correct hard items**, and the step-by-step solver **did not stop false PASSes out of sample** (3 of 10 verified in P2), although it removed all 3 in the in-sample replay (§4.1).
- **Fixes seen working live:**
  - numeric fill-in comparison (P2 q2 "filled the same value (1)");
  - `summary.uncovered_subtopics` (P3);
  - `summary.duplicate_rate` reported in every run;
  - W-IND feedback ("an independent check disagreed …") in the regeneration prompts;
  - the brief-working solver (its "working" appears in the logs).
- **Regressions seen live:** P1's semantic loop, and P3's lexical loop (that one pre-dates my fixes and occurred at baseline in B5). Both are addressed by the §4.0 refinements, which are validated by deterministic tests (each fails on the previous version) and by P4 below.
- **Repeating the same request repeats questions:**

| Pair of runs | MiniLM ≥ 0.86 | Near-repeats by my reading |
|---|---|---|
| P1 vs B1 | 0 of 30 pairs | 2 (P1 q1 ≈ B1 q1 "what is a collision", 0.80; P1 q3 ≈ B1 q4 "compare modulo vs bitwise/multiplicative hashing", 0.80) |
| P3 vs B5 | 1 of 12 pairs (P3 q2 ≈ B5 q2, 0.875) | 1 |
| P2 vs B3 | 0 | 0 |

  So 3 of 14 post-fix questions repeat a question from the earlier run of the same request. The product never compares against saved assessments (A3 characterisation), so a teacher re-generating the same request gets repeats. `metrics_cross_same_request.txt`.
- **Against the bank:** max cosine 0.424; none at 0.86 or above.

### 5.1 P4: the final code (refinements included), the B5/P3 request
- **Server:** PID 5152, AC power, lock 11:03:16Z-11:04:11Z, 18 LLM calls (`runs/P4.json`, `runs/dump_P4.txt`, `runs/llm_calls_final.jsonl`).
- **Result:** delivered 2/5, both keys correct (V/U = 1/1). `uncovered_subtopics` = ["Present perfect", "Future forms"], reported.
- **Shortfall, audited from the log:**
  1. **easy MCQ:** "unspecified time before now" → Present perfect is correct, but it was **falsely FAILED** (the solver chose past simple). Attempt 2 was an *exact* repeat, refused by design. Attempt 3 ("an action that has just happened" → present perfect; disputable, since American English accepts past simple) was failed the same way.
  2. **easy fill-in:** "I will finish my homework by ____" has no determinable answer. The new solver said **NONE**: a correct rejection.
  3. **medium fill-in:** "I have just eaten breakfast. The last time I ate breakfast was at ____" is incoherent. NONE: a correct rejection. The last attempt was an exact repeat.
- **What P4 shows:** the refinements did not trigger, because there were no near-rewrites, only exact repeats. NONE caught 2 ill-posed items live. **The solver's present-perfect confusion is systematic**: across B5, P3 and P4 (three runs of the same request), every slot whose key was "present perfect" was falsely failed, and that subtopic got no correct question each time.

**All post-fix runs P1-P4** (`metrics_after.txt`, n = 16 delivered of 22 requested):

| Metric | Value |
|---|---|
| Key correct | **10/16 = 62 % [39-82]** (baseline 74 % [57-86]) |
| P(correct \| verified) | 7/11 = 64 % (baseline 79 %) |
| False PASS | 3 (all P2) |
| Wrong-but-unverifiable | 2 |
| Difficulty agreement | 7/16 = 44 % (baseline 55 %; 9 too high, 0 too low) |
| Strict near-duplicates | 1/16 = 6.3 % (baseline 3.2 %) |
| Shortfall | 6/22 (baseline 2/33) |

- **Shortfall is worse:** of the 6 slots lost, 2 were correctly-rejected ill-posed items (P4), 3 were the duplicate loop (P1 and P3, on v1 code; addressed by the refinements), and 1 was a present-perfect false FAIL.
- **Combined over all 10 runs (47 delivered):**
  - key correctness **33/47 = 70 %**;
  - by type: MCQ 11/16, fill-in 12/16, coding 3/4, descriptive 7/11;
  - by label: easy 12/14, medium 15/19, **hard 6/14**;
  - difficulty agreement **23/45 = 51 %**;
  - strict near-duplicates **2/47 = 4.3 %** (with same_fact: 3/47 = 6.4 %).
- **Confidence:** these are small samples on one 7B model. Treat every percentage as ±15-25 points.

## 6. Recommendation (fixes for approval)
| Fix | Recommend | Why |
|---|---|---|
| `fix_fill_numeric` | **approve** | Removes a false VERIFY class (A4-N1: "-4" = "4") and a false FAIL class (A3-D2). Exact value comparison; seen working live (P2 q2) |
| `fix_coding_contradicted` | **approve** | The contract: a key the checker saw contradicted is never shipped as "unverifiable" (A3-D8, A3-D3). Stricter only. Cost: a correct key with a weak first reference is regenerated (B4 q3) |
| `fix_fill_blank_rules` | **approve** (the prompt line is a proposal) | One blank; no key in the sentence. Two live giveaways (B3 q2, B6 q3). Stricter. The prompt line did not visibly cut the "no blank" retries (P1: 2 of 4 fill-in attempts) |
| `fix_subtopic_coverage` | **approve** | Reporting only. Worked live (P3) |
| `fix_mcq_formats` | **approve** | Format robustness (A3-D4/D5/D11); no verdict change |
| `fix_duplicates` (with both §4.0 refinements) | **approve** | Adds the semantic check at the pipeline's own threshold and `duplicate_rate` reporting. Exact repeats of rejected attempts are still refused, but corrected rewrites are no longer blocked (the loop lost 4 slots live: B5, P1, P3 ×2). Limit: 0.86 misses same-template items with new numbers (P2 q6 at 0.806) and same-fact pairs (0.61) |
| `fix_solver_feedback` | **approve** (prompt proposal) | Independence: the solver's answer was copied into the next key live (B4) |
| `fix_solver_reasoning` | **optional; evidence mixed** (prompt proposal) | In-sample replay: false PASS 3 → 0 on 21 delivered keys. Out of sample (P2): 3 false PASSes among 10 verified, including one where the solver's working contradicted its own answer. Stricter (NONE → regenerate), costs one longer call per check, and does not fix the core limit: the solver is the generator's model |

- **Not fixed, recommended as follow-ups:**
  1. An independent solver model, or a deterministic SymPy or arithmetic check for numeric MCQ and fill-in items. Most wrong keys here are arithmetic: B3 q4, P2 q4, P2 q5, P2 q6, the B4 attempts.
  2. A content-based difficulty flag: labels are never checked, and agreement is 51 % overall (22/43), always too high.
  3. Cross-assessment de-duplication for repeated requests (3/14 repeats).
  4. A3-D10, the type × difficulty table.
  5. The input-format misread in B6 q2 (owner: answers/).

## 7. Files
- **Report and diffs:** `PS8_ASSESSMENT_QUALITY.md` (this file), `fix_*.diff`.
- **Judgments and metrics:** `judgments_baseline.py`, `metrics_baseline.txt`, `metrics_baseline_B1-B5.txt` (interim).
- **Runs:** `runs/` holds the requests, run records, exports, dumps, LLM call logs, uvicorn logs and replay files.
- **Tools:** `tools/` holds `serve.py`, `live_run.py`, `run_*.sh`, `dump.py`, `calls.py`, `metrics.py`, `solver_replay.py`, `apply_fixes.py`, `rebuild_worktree.sh` and `fixes/*.py`.
- **Test outputs:** `pytest/`.

## 8. Processes
| Process | PID(s) | Started | Stopped |
|---|---|---|---|
| Baseline backend (unfixed code) | 68847 | 2026-12-19 | stopped after B6 |
| Post-fix backend v1 | 51959, plus children 51962 (caffeinate) and 52232 | | stopped after P3 |
| Final backend | 5152 + caffeinate 5153 | | stopped after P4 |

- All drivers, replays and pytest runs have exited. `ps` shows no A4 processes.
- Port 8804 is free, and no Ollama lock of mine is held.
- No containers were created. Ollama was not touched.
- The worktree's `data/` changed by adding `assessments.json` only (10 saved runs).
