# M1.2 engineering investigation: difficulty, answers, duplicates, performance

*An investigation only. No application code, threshold, data or existing evaluation evidence
was changed. The evidence comes from the campaign (`docs/ps8_eval/`), read-only analysis of
its captures, and one re-run of the app's own answer checker on the 13 non-PASS variations
(output in the session scratchpad only).*

**Code:** `22148f6`. The PS8 acceptance checklist (`M1_2_PS8_AUDIT.md`) **remains a DRAFT**
until the official PS8 statement is provided (section 5).

> **Erratum to `docs/ps8_eval/CAMPAIGN_REPORT.md` §5.** That report said "0 of 5 FAILs
> contain a wrong algorithm". **That is wrong.** Execution evidence shows that 2 of the 5
> FAILs (and 2 of the UNVERIFIABLEs) are genuinely incorrect answers; see §2. I have not
> edited the report, because existing evidence is frozen. An erratum can be appended on
> approval.

---

## Summary

| # | Finding | Root cause (one line) | Severity |
|---|---|---|---|
| 1 | Every accepted variation has difficulty 0.55 | The score is the **model's self-reported label**, mapped through a fixed table; the real estimator never runs | High: R5 is not measured |
| 2 | 5 FAIL / 8 UNVERIFIABLE | **4 genuinely wrong answers** (one systematic stack bug), 1 key that is not self-contained, 7 checker limitations, 1 checker non-determinism | High: R10 |
| 3 | 35–67% of candidates are near-duplicates | The model **repeats questions it is told to avoid** (48%); the avoid list is capped at **6** (37%); strategies don't force difference; one template dominates | Medium |
| 4 | Projected 30–35 min for 60 | **Decode throughput** (~18 tok/s aggregate) × ~350 output tokens; 45% of wall time spent on regeneration; wave barriers | Medium (the Stage 3 target is infeasible on this stack) |

---

## 1. Difficulty estimator

### Root cause
1. The generation prompt tells the model the answer: *"The difficulty MUST stay equivalent
   to the seed: 'medium'"* (`ps8/prompt_builder.py:93-98`).
2. The model echoes `"difficulty": "medium"`.
3. **`ps8/candidate_builder.py:289-296` trusts any valid label** and converts it with a fixed
   table: `DIFFICULTY_SCORES = {"easy": 0.25, "medium": 0.55, …}` (`ps8/seed_parser.py:60`,
   `label_to_score`).
4. `estimate_difficulty` (`seed_parser.py:75`) runs **only** when the label is missing or
   invalid. So every variation gets 0.55.
5. `validators.validate_difficulty` compares 0.55 with the seed's 0.51, a delta of 0.04
   within ±0.20, so it always matches. **The check is circular.**

**A second defect: scale mismatch.** The seed's score is a **blend** of half the model's
label and half the heuristic (`seed_parser.py:262-267`): 0.5·0.55 + 0.5·0.47 = 0.51. Each
variation's score is label-only. The two sides are not measured the same way.

**A third defect: length bias in the heuristic itself.**
- `estimate_difficulty` adds +0.06 above 25 content tokens and +0.12 above 45.
- The seed has 4 content tokens; variations have 26–89 (median 50), so **wrapping the same
  task in a scenario raises its score**.
- Applied to the 62 accepted variations, the real estimator gives 0.47–0.92 (median 0.67,
  6 distinct values), and 5 of 62 would fail ±0.20. Much of that spread is narrative
  length, not task difficulty.

### Relevant files and functions
- `ps8/prompt_builder.py` (difficulty clause).
- `ps8/candidate_builder.py` `build_candidate` (lines 288-296).
- `ps8/seed_parser.py`: `DIFFICULTY_SCORES`, `label_to_score`, `estimate_difficulty`, the
  LLM-refinement blend (262-267).
- `ps8/validation/validators.py` `validate_difficulty`.

### Proposed fix (milestone E2)
1. **Score independently of the model:** compute `difficulty_score` with the same function
   for the seed and every variation. Keep the model's label as `claimed_difficulty`, for
   reporting only, and record any disagreement.
2. **Measure the task, not the wrapper:** replace raw token length with task features:
   - count of explicit constraints ("without", "in-place", "O(1) extra", "at most", input
     bounds);
   - required complexity;
   - number of sub-tasks / required outputs;
   - method demands (recursion with a depth limit, no extra memory);
   - edge cases that must be handled.

   Narrative sentences (personas, settings) carry no weight.
3. **Calibrate:** a small human-rated set (≈ 30 items from the campaign outputs, rated
   easy / medium / hard by 2 people). Report agreement (exact-match rate and MAE). The
   ±0.20 tolerance stays unchanged.

### Test plan
- **Unit tests:**
  - the model's label never sets the score;
  - the same task with and without a scenario paragraph scores equal (±0.02);
  - adding a constraint raises the score;
  - the seed and variations use one function.
- **Offline regression (no generation):** re-score the 62 saved variations from
  `docs/ps8_eval/*_eb/response.json`; report the distribution and how many would now fail.
- **Calibration:** agreement on the human set ≥ the current baseline (currently
  "constant 0.55", which by definition cannot distinguish).

### Risks and expected improvement
- **Risk:** acceptance drops when real hard or easy drift is caught. That is expected and
  honest; about 5/62 on the current heuristic.
- **Risk:** feature rules are still heuristic, so they need the calibration set.
- **Improvement:** R5 goes from *unmeasured* to *measured, with a stated agreement rate*.

---

## 2. Answer verification: all 13 non-PASS results

The app's checker was re-run on the 13 with full evidence kept (`expected` / `actual` per
input). Three verdicts changed between runs: UNVERIFIABLE→FAIL twice and UNVERIFIABLE→PASS
once. **The checker is not reproducible**, because its independent reference is regenerated
by the model each time.

| # | Variation | Campaign → re-run | Evidence | Classification |
|---|---|---|---|---|
| 1 | q_2ffef1c286 | FAIL → FAIL | `TypeError: Employee.__init__() missing 2 required` on every non-empty input | **Checker limitation:** the sandbox builds nodes with the answer's own class using one argument |
| 2 | q_f74c3252b0 | UNVERIFIABLE → FAIL | input [1,2,3,4,5] → output **[1,2,3,4,5]**; two references agree [5,4,3,2,1] | **Genuinely wrong** (stack bug) |
| 3 | q_274ced1ee9 | UNVERIFIABLE → **PASS** | the campaign run produced no reference; the re-run did | **Checker non-determinism** (answer correct) |
| 4 | q_2c09d80967 | UNVERIFIABLE → UNVERIFIABLE | only the empty list usable; correct recursive code | **Checker limitation:** multi-field nodes (name, due date) → no usable inputs |
| 5 | q_e6143ef8f3 | UNVERIFIABLE → UNVERIFIABLE | only the empty list usable; code has the stack bug | **Genuinely wrong** (undetected: too few inputs) |
| 6 | q_5e7d3d217d | FAIL → FAIL | all executed inputs pass; FAIL from a listed test written as `"1\n2\n3\n4\n5"` | **Checker limitation:** listed-test parsing (answer correct) |
| 7 | q_b8fc10cab7 | UNVERIFIABLE → FAIL | 1 input; reference output `{"linked_list": null}` vs `None` | **Checker limitation:** the reference wrote its output in *input* format, a spurious FAIL |
| 8 | q_6d99be341b | FAIL → FAIL | [1,2] → **[1,2]**; references agree [2,1] | **Genuinely wrong** (stack bug) |
| 9 | q_8fcccbb2fc | FAIL → FAIL | [1,2] → **[1,2]**; references agree [2,1] | **Genuinely wrong** (stack bug) |
| 10 | q_f76d548c06 | FAIL → FAIL | `NameError: name 'ListNode' is not defined` (empty list passes) | **Execution failure:** the key is not self-contained (correct "rebuild" algorithm that assumes a provided `ListNode`) |
| 11 | q_b94ac6ccb6 | UNVERIFIABLE → UNVERIFIABLE | reference output `"<candidate.Node object at 0x…>"`; answer [Mockingbird, 1984] | **Checker limitation:** custom node fields are not normalised (answer correct) |
| 12 | q_ded73d4c90 | UNVERIFIABLE → UNVERIFIABLE | reference `"<candidate.ListNode object …>"`; answer [92, 85] | **Checker limitation** (same) |
| 13 | q_92d96ad372 | UNVERIFIABLE → UNVERIFIABLE | reference `"DocumentNode(1001, None)"`; answer [1003, 1002, 1001] | **Checker limitation** (same) |

**Totals:**

| Classification | Count |
|---|---|
| Genuinely wrong | **4** |
| Not self-contained | 1 |
| Checker limitation | 7 |
| Checker non-determinism | 1 |
| **Total** | **13** |

Missing evidence: the campaign's `answers.json` kept no per-input evidence (a harness gap).
The re-run supplied it.

### Root causes
- **G-A: a systematic generator bug, "auxiliary stack" reversal.**
  - The model pushes every node, then **pops and prepends** (`n.next = head; head = n`),
    which rebuilds the list in its **original** order.
  - A static scan of all 68 accepted answer keys finds this in **6 of 19 auxiliary-method
    keys (32%)**, a lower bound.
  - **Nothing in `/generate` executes code:** `validate_method` checks only that a stack is
    *used*, and `validate_answer_key` checks only that the key *is code*
    (`ps8/validation/validators.py`; `api/routes_ps8.py` has no answer validation).
- **G-B: answer keys are not self-contained.** They rely on an implied `ListNode`/`Node`,
  embed module-level example calls and asserts, or mix prose into code. The prompt asks for
  "real code" but not for a runnable, self-contained function.
- **C-A: node construction** (`sandbox/runner.py` `node_class`, lines 127-154). The answer's
  own class is used if it has `next`, and is called with **one** value. This fails for
  multi-argument constructors (`Employee(name, id)`) and multi-field nodes.
- **C-B: output normalisation** (`runner.py` `norm`, lines 100-106). It reads values only
  from `.val`, `.data` or `.value`. Custom fields (`title`, `score`, `doc_id`) fall through
  to `repr`, so reference and answer outputs can't be compared. That causes the "references
  disagree" results (#11-13).
- **C-C: reference output format** (`answers/reference.py`, instruction at line 58). The
  reference may return `{"linked_list": …}`, the *input* encoding, as its output, and it is
  compared literally (#7).
- **C-D: listed-test parsing** (`answers/validator.py` ~474-502). Newline-separated or
  arrow-notation strings are compared as literal strings (#6).
- **C-E: the minimum-input rule hides wrong answers.** When only the empty list is usable,
  the result is UNVERIFIABLE (`answer_min_tests`) even if the code is wrong (#5). That is
  correct behaviour, but the input generation upstream (C-A/C-B) is the real failure.
- **C-F: non-determinism.** References are regenerated each run (`reference_temperature`
  0.2, no caching), so verdicts flip (#2, #3, #7).
- **H-A: harness gap.** `scripts/ps8_eval.py answers` drops `evidence`, `reference_agreement`
  and supplied-test details.

### Relevant files and functions
- `sandbox/runner.py`: `node_class`, linked-list argument building, `norm`.
- `answers/validator.py`: `fit_arguments`, `choose_entry`, the execution branch (≈380-502:
  no-reference, disagreement, listed tests, minimum tests).
- `answers/reference.py`: the reference prompt and output contract.
- `ps8/prompt_builder.py`: answer-key instructions.
- `ps8/validation/validators.py`: `validate_answer_key`, `validate_method`.
- `api/routes_ps8.py`: `/generate` never executes answers.
- `scripts/ps8_eval.py`: `cmd_answers`.

### Proposed fixes (milestone E1)
Answer correctness and generation quality stay separate measurements.

1. **Harness (no app change):** save the full `AnswerValidation` (evidence, reference
   agreement, supplied-test checks) in `answers.json`. Run each check **3×** and report the
   agreement between runs.
2. **Checker C-A/C-B:** build linked lists with the **sandbox's own node class** and pass
   them to the answer.
   - For answers that define their own class, adapt by attribute discovery: construct via
     keyword or positional fields, and read values through the first scalar field when
     `val/data/value` are absent.
   - Normalise any node-like object by walking `.next` and collecting its payload fields.
3. **Checker C-C:** state the output contract in the reference prompt explicitly, and
   normalise `{"linked_list": …}` outputs to the same canonical form as answer outputs.
4. **Checker C-D:** parse listed tests written as arrow (`1 -> 2`) or newline-separated
   notation into lists before comparing. Report an unparseable listed test as
   *not checked*, never *wrong*.
5. **Checker C-F:** cache the reference per (question, entry signature) for the run; use
   temperature 0 for the tie-break reference.
6. **Generator G-B:** the prompt asks for a **self-contained, runnable** answer key:
   - define any node class used;
   - no module-level calls, asserts or prints;
   - no prose inside the code block.

   The explanation goes in a separate field.
7. **Generator G-A (detection, not prompt-only):**
   - In the integrated pipeline, the existing answer gate catches these once C-A/C-B are
     fixed.
   - For `/generate`, offer an opt-in answer execution flag. It is not on by default,
     because it changes the PS8 contract's latency.
   - Add a fast static check for the pop-and-prepend pattern **only as a warning** (rules
     are brittle; execution is the real check).

### Test plan
- **Fixtures:** the 13 saved variations (their questions and keys) become regression
  fixtures with expected classes:
  - #2, #5, #8 and #9 must be **FAIL**;
  - #1, #4, #6, #7 and #11-13 must be **PASS** (correct answers);
  - #10 is **FAIL** with the reason "not self-contained" (or PASS if `ListNode` is provided
    by convention; decide explicitly).
- **Unit tests:**
  - node construction for 1-argument, 2-argument and keyword node classes;
  - normalisation of custom-field nodes;
  - `{"linked_list": …}` reference output;
  - arrow and newline listed tests;
  - cached reference reuse.
- **Determinism:** 3 runs of each fixture give identical verdicts.
- **End to end:** re-run `answers` on count10_a_eb and count15_a_eb. Expect PASS + FAIL to
  cover ≥ 17/19, with exactly the 4 known-wrong answers as FAIL.

### Risks and expected improvement
- **Risk:** node adaptation that is too permissive could make a wrong answer PASS. The
  known-wrong fixtures guard against this.
- **Risk:** a stricter self-contained prompt may lengthen answer keys a little, which is
  also a performance concern (see §4).
- **Improvement:** of 19, verified-correct or verified-wrong goes from 11 (6 PASS + 5 FAIL,
  3 of the FAILs spurious) to an expected ~18. Spurious FAILs go from 3 of 5 to 0.
  **Known-wrong answers get caught.**

---

## 3. Duplicate generation (no threshold changes)

### Root cause
All 65 within-run duplicates in the five empty-bank runs, classified from the captured
prompts:

| Cause | Count | Share |
|---|---|---|
| The earlier question was **listed in the prompt to avoid and repeated anyway** | 31 | **48%** |
| The earlier question had **dropped out of the avoid list**, which is capped at the **last 6** (`ps8/prompt_builder.py:105-111`) | 24 | **37%** |
| A regeneration still resembles the candidate it replaces | 6 | 9% |
| Same wave: generated in parallel, so not yet visible (`ps8/generation_engine.py:174-187`) | 4 | 6% |

- **Strategies don't force difference:** 47/65 duplicate pairs come from **different**
  strategies.
- **Template collapse** in 144 candidates: "You are a software…" ×32, "Given a singly
  linked…" ×21, "You are given a…" ×19.
- **Regeneration prompts don't show what was duplicated.** 15 of count30's 20
  regenerations were duplicate-triggered. Their prompts give only the similarity score and
  a generic "too close to an existing question", never the matched question
  (`prompt_builder.py` regeneration block; `StructuralValidation.nearest_match` exists but
  is unused).

**Mechanism:** a 7B model follows *negative* instructions ("be different from these")
weakly. Diversity is requested, not designed.

### Relevant files and functions
- `ps8/prompt_builder.py`: `build_generation_prompt` (the avoid block, `[-6:]`) and
  `build_regeneration_prompt`.
- `ps8/generation_engine.py`: `generate_plan`, wave snapshots.
- `ps8/variation_planner.py` and `ps8/strategies.py`: plan items, strategy contracts.
- `api/routes_ps8.py`: `regenerate`, `avoid = accepted + kept_texts`.

### Proposed fixes (milestone E3; thresholds untouched)
1. **Design diversity in:**
   - the planner assigns every plan item a **distinct concrete context** (data domain /
     persona / data type, from a curated list) and an **opening style**;
   - the prompt states them *positively* ("Set the question in: a train's carriage list;
     open with the input data").
   - This addresses same-wave collisions and most "visible but repeated" cases.
2. **Smarter avoid list:**
   - Replace "the last 6 questions verbatim" with (a) a one-line **summary of every
     context already used** in the run (compact, covers all candidates) and (b) the **k
     most similar** earlier questions to the planned item (by embedding), not the most
     recent.
   - This addresses the 37% lost to the window.
3. **Targeted regeneration:** a duplicate-triggered regeneration prompt includes the
   **matched question's text** (`nearest_match`) and a newly assigned context.
4. **Template control:** discourage the top openers explicitly, and rotate opening styles
   per plan item.
5. **Strategy contracts:** require each strategy's distinguishing element to be visible
   (for example, *representation* must change the input or output format) and validate it
   (`strategy_followed` already exists).

### Test plan
- **Unit tests:**
  - contexts are distinct across a plan;
  - the avoid summary includes every earlier context;
  - a regeneration prompt contains `nearest_match` when the reason is duplication;
  - the prompt size stays within budget.
- **A/B with the existing harness (same seed, empty bank, same thresholds):** count15 ×2
  before and after. Primary metrics:
  - first-attempt duplicate rate (currently 0.20–0.25 at 15);
  - all-candidates rate (0.35–0.43);
  - acceptance (10–11/15);
  - regenerations (11–12).
- **Guards:** concept preservation, method verification and PS2 verdicts must not regress
  (from metrics.json).

### Risks and expected improvement
- **Risk:** concept drift from exotic contexts (the concept validator still gates); more
  PS2 "unverifiable" on scenario details; longer prompts.
- **Expected:**
  - the first-attempt duplicate rate roughly halves;
  - regenerations fall by about a third;
  - acceptance at 15 rises from about 70% toward 85%+;
  - this also cuts wall time (§4).

  These are estimates, to be measured.

---

## 4. Performance

### Root cause (count30_eb, 973 s wall)

| Component | Measured |
|---|---|
| Seed parsing | 5 s (one call) |
| First attempts | 30 calls, median **40.6 s** each; phase ends at 538 s |
| Regeneration | 20 calls, median **71.2 s** each (longer prompts: 2,292 tokens); **433 s = 45% of wall** for 10 recovered |
| Structural validation | 1.8 s in total |
| Model busy | 100% of wall; 3.18 calls in flight on average; slots partly idle **36%** of the time (wave/round barriers wait for the slowest call, up to 121 s) |
| Where model time goes | **output decoding ≈ 90%** (2,584 of 2,866 s); prompt processing ≈ 10% |
| Output per call | median 332 tokens (first) / 382 (regeneration): code + embedded tests + prints + explanations |
| Throughput | 9.9 tok/s per call (first) and 5.8 (regeneration) with 4 in parallel; **aggregate ≈ 18 tok/s** (17,700 tokens / 973 s); a single short call ran at 28 tok/s |

**Main bottleneck: decode throughput of a 7B Q4 model on this machine.** Four parallel slots
do **not** raise aggregate throughput meaningfully; it may even be lower than one stream
with long prompts, which needs a direct test.

**Stage 3 arithmetic:** 300 s × ~20–28 tok/s ≈ 6,000–8,400 output tokens for 60 variations,
which is **≤ 100–140 tokens per variation including retries**, against ~350 + 45%
regeneration today. **The Stage 3 target is not reachable with this model and runtime**,
whatever the scheduling.

### Relevant files and functions
- `ps8/generation_engine.py`: waves (`generate_plan`), per-wave snapshot barrier.
- `api/routes_ps8.py`: regeneration rounds, also waves.
- `config.py`: `generation_concurrency`, `num_predict` 600, temperatures.
- `ps8/prompt_builder.py`: answer-key verbosity.
- Ollama `OLLAMA_NUM_PARALLEL`.

### Proposed fixes (milestone E4)

| Fix | Kind | Expected effect |
|---|---|---|
| P1 Fewer regenerations (via E3) | quality | −25–35% wall |
| P2 Concise, self-contained answer keys (no embedded tests, prints or prose; also fixes G-B) | prompt | output 332 → ~180–220 tokens, −30–40% decode |
| P3 Continuous work queue instead of waves and rounds (start the next item, or its regeneration, as soon as a slot frees) | scheduling | idle slots 36% → < 10%; −5–15% wall |
| P4 Benchmark parallelism 1 / 2 / 4 (aggregate tok/s, same prompts) and pick the fastest | configuration (needs approval) | unknown; may favour 2 |
| P5 A smaller or faster generation model or runtime (e.g. qwen2.5-coder 3B, MLX, speculative decoding) | model change (needs approval + a full quality re-evaluation) | the only route to Stage 3 |

**Expected with P1–P3:** a 60 run goes from about 32 min to roughly 14–18 min. Stage 3
(5 min) still needs P5.

### Test plan
- **P4 microbenchmark:** the same 10 saved prompts replayed at concurrency 1, 2 and 4;
  record aggregate output tok/s and wall time (the harness proxy captures timing).
- **P2:** the same harness count15 ×2; compare median output tokens, s/accepted, and answer
  self-containment (compile + `exec` with no module-level side effects), with no drop in
  acceptance.
- **P3:** unit-test the scheduler (no barrier; bounded in-flight); harness count15 ×2;
  compare idle share and wall.
- **Throughout:** use the existing harness metrics (`time.*`, captures) so every claim is
  reproducible.

### Risks
- **P2:** shorter keys might drop edge-case handling. The answer checker (E1) measures this.
- **P3:** concurrency bugs; per-item ordering in reports.
- **P5:** quality regression across PS8 and PS2; needs its own campaign.

---

## 5. Official requirements
- **`M1_2_PS8_AUDIT.md` remains a DRAFT.** Only R1–R3 are quoted; R4–R20 are reconstructed.
- **Findings to fold into the checklist** once the official statement arrives (not edited
  now):
  - **R3:** the backend contacts the Hugging Face Hub at startup to check for model updates
    (a network dependency, not an inference API). Fix: `HF_HUB_OFFLINE=1` in deployment
    after the models are cached.
  - **R5:** difficulty is currently self-reported by the model (§1).
  - **R10:** 4 of 19 checked answers are wrong, and 6 of 19 auxiliary-method keys contain
    a systematic bug (§2).

---

## Proposed milestones (each needs separate approval)

| Order | Milestone | Scope | Why first |
|---|---|---|---|
| 1 | **E1-harness** | Save the full answer evidence; 3× determinism runs (script only) | cheap; makes E1 measurable |
| 2 | **E2 Difficulty** | Independent scoring, task features, calibration set | small, isolated, makes R5 honest |
| 3 | **E1 Answer checker + answer-key prompt** | C-A…C-F, G-B (+ G-A detection) | biggest Dec 21 credibility risk |
| 4 | **E3 Diversity** | Contexts, avoid summary + similarity retrieval, targeted regeneration | fewer duplicates and regenerations |
| 5 | **E4 Performance** | P2/P3 (+ P4 benchmark); P5 only with separate approval | builds on E3 |
| 6 | **60-question run** | Same harness and rules | after E1–E4, so it measures the improved system |
