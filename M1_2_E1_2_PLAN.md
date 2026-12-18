# E1.2 — Reference reliability

Status: **approved 2026-12-17** (all four recommendations). Follows E1.1 (`8c01e17`).

**Where things stand (2026-12-18).** Section kinds are labelled: *[measured]* = experimental
findings, *[implemented]* = code in the working tree (not committed), *[design]* = approved
design, *[limitation]* = known remaining limitation.

| § | Content | Kind |
|---|---|---|
| 2, 8, 10 | E3 baseline, E4, E5 results (historical, unchanged) | measured |
| 4, 7, 9 | Retry / seed / labels, Fix A, Fix B | implemented |
| 11 | Fix A′: input format from the question | design (approved 2026-12-18) |
| 12 | Fix A′ implementation plan | design (approved 2026-12-18) |
| 13 | Fix A′ implementation results (unit and regression tests) | implemented 2026-12-18 |
| 14 | E6 results: Fix A + B + A′, **all acceptance targets met** | measured |
| 15 | Remaining limitations after E6 | limitation |

## 1. Goal

Fewer UNVERIFIABLE verdicts caused by the reference model, and more repeatable verdicts,
while keeping E1.1's guarantees: **no false PASS, no spurious FAIL**.

## 2. Baseline (E3, 57 verifications, `answers_v2_20261217T16*.json`)

All 9 UNVERIFIABLEs trace to the reference model:

| # | Cause | Count | Where |
|---|---|---|---|
| U1 | Multi-field nodes written as raw pairs (`[["1","Alice"]]`), excluded as malformed (Fix B) | 3 | #3 ×1, #4 ×2 |
| U2 | The reference misreads its own input (`'ListNode' object is not subscriptable`, `KeyError: 'linked_list'`) | 3 | #7 ×3 |
| U3 | The reference did not run | 1 | #4 |
| U4 | No reference produced (unusable reply after 58 s) | 1 | q_b94ac6ccb6 |
| U5 | The second reference did not run, so a wrong answer's FAIL could not be confirmed | 1 | #8 (known wrong) |

Reproducibility: 16/19 answers identical across 3 attempts.

## 3. Decisions

| # | Decision |
|---|---|
| D1 | The reference prompt (`_FUNCTION_INPUTS` in `answers/reference.py`) may be changed. **Only** that prompt; generation prompts are untouched. |
| D2 | `reference_max_attempts = 3` (calls in total per reference, first and second alike). |
| D3 | No persistent reference cache. Repeatability comes from a seeded reference call. |
| D4 | The frontend shows `excluded` and `not_checked` evidence rows as such, not as "mismatch". |

## 4. Changes

1. **Qualify each reference before use; regenerate an unusable one** (`validator.py`,
   `reference.py`).
   - A Python reference is usable when it was produced, loads, and runs without raising on
     at least `answer_min_tests` (3, unchanged) of its own well-formed inputs.
   - Otherwise a new reference is requested (a fresh call with a new seed), up to
     `reference_max_attempts` calls. The tie-break's second reference is qualified the same
     way.
   - **Safety:** qualification reads only the reference's own results. It never looks at
     the answer's outputs, and disagreement with the answer never triggers a new reference,
     so it cannot steer the verdict. Fix C still requires two agreeing references for FAIL.
   - Discarded references and their reasons are recorded in `reference_agreement` and the
     failure reason / notes. No schema change.
2. **Reference prompt clarity** (D1): an example for multi-field nodes,
   `{"linked_list": [[1, "Alice"], [2, "Bob"]]}` (each inner list is one node's fields in
   constructor order), and the statement that a linked-list parameter receives the head
   *node* (with `.next`), never a list or a dict.
3. **Repeatable references** (D3): reference calls carry `options.seed`
   (`reference_seed`); call *n* for the same reference uses `reference_seed + n`.
   `OllamaClient.generate` gains an optional `seed` argument; without it the request is
   identical to today's, so generation is unaffected. A negative `reference_seed` means
   unseeded.
4. **Frontend labels** (D4): `ValidationReport.jsx` evidence rows show *excluded* /
   *not checked* with their reason.

New settings: `reference_max_attempts: int = 3`, `reference_seed: int = 7`.

**Untouched:** thresholds (`answer_min_tests` and the rest), generation prompts,
`pipeline.py`, `amypo-sandbox:1`, production data, the tie-break temperature, the answer
schema. Out of scope: listed tests as a vote, accepting raw pair-lists, a persistent cache,
E2–E4, the 60-question run.

## 5. Verification

- **Unit tests:**
  - a broken, non-running, missing or all-erroring reference is regenerated and the new
    one is used;
  - the retry limit is respected and the result is UNVERIFIABLE once exhausted;
  - disagreement with the answer never causes a new call; changing the answer's outputs
    leaves the number of reference calls unchanged;
  - the second reference is qualified and retried the same way;
  - the seed is passed and differs per call; no seed means an unchanged request;
  - the prompt contains the new rules;
  - frontend labels.
- **Regression:** all existing backend (744) and frontend (51) tests pass; the E1.1
  fixtures keep their verdicts.
- **End to end (E4):** `answers --repeat 3` on count10_a_eb and count15_a_eb, live model.

| | E3 | E4 target |
|---|---|---|
| Known-wrong → FAIL (12) | 11, PASS 0 | ≥ 11, **PASS 0** |
| Spurious FAIL / false PASS | 0 / 0 | **0 / 0** |
| UNVERIFIABLE (57) | 9 | **≤ 4** |
| Identical across 3 attempts | 16/19 | ≥ 17/19 |
| Cost | — | reference calls and time per verification, reported |

## 6. Rollback

| What | How |
|---|---|
| No code change | `AMYPO_REFERENCE_MAX_ATTEMPTS=1` and `AMYPO_REFERENCE_SEED=-1`: today's behaviour except the prompt text |
| Code | `git revert <E1.2 commit>`; no data migration |
| Evidence | E4 writes new timestamped `answers_v2_*` files only |

## 7. Implementation results

- Backend **773 passed** (744 + 29 new in `test_reference_reliability.py`), 0 skipped,
  0 failed; frontend **52 passed**; the build succeeds.
- Mutation checks: with retries off (`AMYPO_REFERENCE_MAX_ATTEMPTS=1`) 18 new tests fail;
  making a replacement depend on the answer's outputs fails the answer-independence tests.
- One E1.1 expectation changed: a second reference that raises on every input is now
  reported as "could not run enough inputs" (it casts no vote), not "disagree with each
  other". A second reference that never qualifies no longer votes on the few inputs it ran.

## 8. End-to-end results (E4, 2026-12-17, `answers_v2_20261217T174440Z` / `T175814Z`)

`answers --repeat 3` on count10_a_eb and count15_a_eb; AC power, Low Power Mode off;
`amypo-sandbox:2`; seeded references. The 77 existing evidence files are unchanged; 4 files
were added. **All results are reported as measured.**

| | E3 | E4 | Target | Met |
|---|---|---|---|---|
| All verdicts (57) | PASS 34 · FAIL 14 · UNVERIFIABLE 9 | PASS 39 · FAIL 12 · UNVERIFIABLE 6 | — | |
| Known-wrong → FAIL (12) | 11, PASS 0 | **9**, PASS 0, UNVERIFIABLE 3 | ≥ 11, PASS 0 | **no** (PASS 0 met) |
| #10 undefined `ListNode` (3) | FAIL 3 | FAIL 3 | — | |
| Correct answers (42) | PASS 34 · UNVERIFIABLE 8 | PASS 39 · UNVERIFIABLE 3 | — | |
| Spurious FAIL / false PASS | 0 / 0 | **0 / 0** | 0 / 0 | yes |
| UNVERIFIABLE (57) | 9 | **6** | ≤ 4 | **no** |
| Identical across 3 attempts | 16/19 | **19/19** | ≥ 17/19 | yes |
| Model calls / model time | 72 / 1354 s | 84 / 1960 s (one 179 s stall) | reported | |
| Wall time | 23 min | 33 min | reported | |

**Per answer, E3 → E4:**
- Resolved: #3 `UPP→PPP`, #4 `UUU→PPP`, #7 `UUU→PPP`, #11 `PPU→PPP`. Every E3
  UNVERIFIABLE on a correct answer is gone.
- **Regressed: #8 (known wrong) `FFU→UUU`.** The seeded second reference has the answer's own
  stack bug on every attempt, so the references are split (Fix C: UNVERIFIABLE, never PASS).
- **Regressed: q_cd241fb308 (correct) `PPP→UUU`.** All three seeded first references
  subscript the head node (`'ListNode' object is not subscriptable`) despite the new prompt
  rule; the replacements (3 tried) fail the same way.
- Replacements happened in 3 of 57 verifications (all q_cd241fb308).

**Finding:** seeding makes every verdict repeatable (19/19), but it also makes a bad draw
systematic: a reference that was wrong one time in three (#8) is now wrong every time.
Unchanged guarantees: no false PASS, no spurious FAIL.

**Root cause of the q_cd241fb308 regression: the D1 prompt example is copied literally.**
- The question defines its "linked list" as a plain Python list of integers. In E3 the
  references used plain integer lists and the answer PASSed 3/3.
- In E4, **33 of 84 reference replies, on 7 of 19 questions, contain `"Alice"`**, copied
  from the new multi-field example, although no question mentions it (E3: 1 of 72). For
  this question the reference wrapped its inputs as `{"linked_list": [[1, "Alice"], …]}`,
  which the runner turns into nodes, while its own code (following the question) treats
  the argument as a list, so it cannot run.
- The other 6 questions still verified (reversal does not depend on node values), but their
  test inputs no longer reflect the question.
- *Status:* the D1 prompt text needs rework before E1.2 can be accepted (§9, pending).

## 9. Fixes A and B (approved 2026-12-18; Fix B with strict safety rules) — *[implemented]*

*Fix B is kept as is. Fix A's prompt text is superseded by the Fix A′ design (§11), once
implemented.*

**Fix A — reference prompt** (`_FUNCTION_INPUTS` only): no concrete example values at all
(no digits, no names); follow the representation the question defines; plain JSON lists for
questions that use ordinary Python lists (even when called a "linked list");
`{"linked_list": [...]}` only when the question requires nodes; values of the question's
own types and constraints, never unrelated values.

**Fix B — a third reference, only when the first two references disagree.**
- Requested only when the second reference is usable and differs from the first on at least
  one disputed input. Not requested when the first two agree (FAIL, as before), when there
  is no usable second reference, or when the second merely could not run some inputs.
- Qualified like the others: from its own results on the first reference's inputs; an
  unusable one is replaced, up to `reference_max_attempts`. Own seed range (+200).
- **FAIL** only if, on every disputed input, the **first** reference and another one (second
  or third) agree with each other and not with the answer. Stricter than "any two": a
  second and third that agree only with each other are a three-way split, never a FAIL.
- **Never PASS:** any reference siding with the answer leaves it UNVERIFIABLE.
- A missing, non-loading, non-running or disagreeing third reference → UNVERIFIABLE.
- Evidence: each disputed row keeps `expected` (first), `second_reference` and
  `third_reference`; the agreement note records every replaced or failed reference.
- The answer is never part of any reference prompt. Whether a third is asked depends only on
  the first two references' outputs on the disputed inputs.
- Residual risk (inherent in "two agreeing references"): a first and third reference that
  share the same bug against a correct answer would FAIL it, exactly as a first and second
  could before.

**Regression tests** (`test_reference_reliability.py`, recorded references in
`fixtures/answer_reliability/e4_regressions.json`):
- q_cd241fb308: the exact E4 "Alice" references reproduce the regression (UNVERIFIABLE,
  never FAIL); E3's plain-list reference PASSes; the rendered prompt has no example values.
- #8: the exact E4 split (no third → UNVERIFIABLE); a recorded correct third → FAIL with all
  three outputs in the evidence; a third with the same bug → UNVERIFIABLE; a recorded third
  that does not run → UNVERIFIABLE.
- Missing / non-loading / raising third references (both directions) → UNVERIFIABLE; no
  false FAIL; no false PASS; second+third agreeing only with each other → UNVERIFIABLE;
  a replaced third; a third asked independently of the answer's output; no third when the
  first two agree or the second is unusable.

**Results:** backend **795 passed** (0 skipped, 0 failed); frontend 52 passed; build OK.
Mutation checks: counting a second+third pair fails 3 tests; never asking a third fails 13;
letting a split upgrade to PASS fails 18.

## 10. E5 results (2026-12-17 18:35–19:24 UTC) — *[measured]*

Fix A and Fix B, same setup as E4: `answers --repeat 3` on count10_a_eb and count15_a_eb;
qwen2.5-coder:7b `dae161e27b0e`; Ollama 0.35.0, `NUM_PARALLEL=4`; seed 7, temperature 0.2;
`amypo-sandbox:2`; AC power, Low Power Mode off. Evidence:
`answers_v2_20261217T183505Z*` and `answers_v2_20261217T190602Z*` (results + every model
request/response). The 81 pre-E5 evidence files are unchanged; code hashes are identical
before and after the run. **All results as measured.**

| | E3 | E4 | E5 | Target | Met |
|---|---|---|---|---|---|
| Verdicts (57) | P 34 · F 14 · U 9 | P 39 · F 12 · U 6 | P 30 · F 15 · U 12 | — | |
| Known-wrong → FAIL (12) | 11 | 9 | **12** | ≥ 11, PASS 0 | yes |
| False PASS | 0 | 0 | **0** | 0 | yes |
| Spurious FAIL | 0 | 0 | **0** | 0 | yes |
| UNVERIFIABLE | 9 | 6 | **12** | ≤ 4 | **no** |
| Identical across 3 attempts | 16/19 | 19/19 | **19/19** | ≥ 17/19 | yes |
| Reference calls | 72 | 84 | 111 | reported | |
| — third-reference calls | — | — | 3 (all #8) | reported | |
| — first-reference replacements | — | 6 | 33 | reported | |
| Replies with "Alice"/"Bob" not in the question | 1/72 | 33/84 (7 q.) | 9/111 (1 q.) | see §11.6 | |
| Model time / wall time | 1354 s / 23 min | 1960 s / 33 min | 2892 s / 49 min | reported | |

**Findings:**
- **Fix B works:** #8 `UUU→FFF`; a third reference agreed with the first on every attempt.
- **Fix A removed the copied example** (q_cd241fb308 `UUU→PPP`), but **regressed four correct
  answers to UNVERIFIABLE 3/3**: #3 q_274ced1ee9 and #4 q_2c09d80967 (multi-field nodes
  written as raw pairs, U1 again); #7 q_b8fc10cab7 (plain-list inputs, code walks `.next`);
  #13 q_92d96ad372 (node inputs, code subscripts). Replacement calls (new seeds) repeat the
  same mistake.
- **Root cause:** Fix A left the model to decide plain list vs nodes; it often decides
  differently for its inputs and its code.
- All 9 "Alice/Bob" replies are on q_274ced1ee9 (student records: ID and name).

String input values generated per question in E5 (for manual review; 5 of 19 questions use
strings):

| Question | Values (first of each kind) |
|---|---|
| q_274ced1ee9 (student ID, name) | Alice, Bob, Charlie, David, Eve, Frank, Grace, Hannah, Ivy, Jack |
| q_2c09d80967 (task name, due date) | Task1…Task7, 2023-10-01…2023-10-07 |
| q_324a5c0c65 (words) | "1"…"11", a, b, apple, … |
| q_b94ac6ccb6 (book titles) | Book1…Book15 |
| q_e6143ef8f3 (title, author) | Book1…, Author1…, 1984 |

## 11. Fix A′ — input format taken from the question — *[design, approved 2026-12-18]*

**Not implemented.** Decisions: architecture approved with refinements A–E; a linked list
with no representation stated defaults to nodes; the unrelated-values target is "zero values
copied from prompt examples", plus per-question string values for manual review.

### 11.1 Mechanism
A new module `answers/input_format.py` with a pure, deterministic function
`resolve(question, contract) -> InputFormat` (no model call). `InputFormat` holds `kind`
(`none` · `plain` · `nodes` · `nodes_multi` · `ambiguous`), `fields` (for `nodes_multi`) and
`because` (the exact question phrases that decided it, recorded in the evidence).

**Step 1 — detect, before any precedence (refinement A):**
- *Linked-list involvement:* the question mentions a linked list or nodes, or the seed
  contract's `structure_anchor` is a linked list. Otherwise → `none` (today's behaviour).
- *Explicit plain statement:* "represented as a (Python) list / array", "as a list of …",
  "Python list".
- *Explicit node statement* (node STRUCTURE, not the bare word): "each node contains / has /
  holds / stores", "represented as a node", "stored in a node", "head" (of the list / node),
  "pointer to the next", "next pointer", `ListNode`, "return(s) the (new) head".
  "Each integer is a node" inside a plain-list definition states no structure: neutral.

**Step 2 — decide:**

| Explicit plain | Explicit node | Result |
|---|---|---|
| yes | yes | `ambiguous` → UNVERIFIABLE before any model call, quoting both phrases |
| yes | no | `plain` |
| no | yes | `nodes` / `nodes_multi` (step 3) |
| no | no | `nodes` by convention (decision 2), `because` = "default: a linked list, no representation stated" |

**Step 3 — fields (refinement B):** `nodes_multi` only when the fields and their order are
clear: one clause "each node contains / holds / stores / has (attributes for) X and Y [and
Z]" where every field is a short noun phrase (≤ 4 words, no verb), pointer phrases ("a
pointer to the next node") removed, and at least two fields remain. Anything less clear →
single-payload `nodes` (the node representation itself is clear, or set by convention).
Noisy extraction is never used.

### 11.2 Instruction to the reference model
The generic input rules are replaced by exactly one instruction, with no example values:
- `plain`: every list argument is an ordinary Python list; write it as a plain JSON list;
  your code receives a Python list.
- `nodes`: `<param>` is the head of a singly linked list of nodes; write it as
  `{"linked_list": [<value>, ...]}`, one value per node, head first; your code receives the
  head node (None when empty) and follows `.next`.
- `nodes_multi`: as `nodes`, plus: each node holds, in this order, `<field 1>, <field 2>`;
  write each node as `[<field 1>, <field 2>]`.
- Always: use values of the types the question states.
The format is part of the reference cache key.

### 11.3 The checker enforces the same format
Today `linked = ".next" in code` (the CANDIDATE's code) decides how arguments are built,
which inputs are malformed, and how listed tests are parsed. Fix A′ derives all three from
the resolved format: under `plain`, a `{"linked_list": ...}` input is malformed; under node
formats, a raw list is malformed (as now). Malformed inputs are excluded and the reference
is replaced, as now.

### 11.4 Candidate independence (refinement C)
- Inputs to the resolver: the question text and the seed contract only. The candidate's code
  never decides the representation and never reaches a reference prompt.
- Permitted contract information: the function's parameter names (already the call contract
  the reference must match), used only to say WHICH argument is the list; never plain vs
  nodes.
- The candidate's code is read afterwards for one thing: a **representation mismatch** (the
  question resolves to `plain` and the answer walks `.next`, or to nodes and the answer
  treats the argument as a list) → **UNVERIFIABLE**, never PASS or FAIL. This also keeps zero
  spurious FAIL if the resolver is ever wrong. Trade-off: an answer that is wrong only
  because it uses the wrong representation is UNVERIFIABLE, not FAIL.

### 11.5 Ambiguous and edge cases
| Case | Handling |
|---|---|
| Contradictory explicit statements | UNVERIFIABLE before any model call, both phrases quoted |
| "Linked list", no representation (q_2ffef1c286, q_31a4d3f3dc, q_5e7d3d217d) | `nodes` by convention |
| "Each integer is a node" in a plain-list definition (q_cd241fb308) | neutral; the explicit plain statement decides |
| Fields unclear (prototype: q_324a5c0c65, q_92d96ad372, q_f74c3252b0) | single-payload `nodes` |
| Seed contract says linked list, the variation redefines it as a list | the question wins; the contract only decides involvement |
| Multi-parameter functions | each argument the question describes as a list or nodes gets the format; if it is unclear which parameter, UNVERIFIABLE |
| Class-based (ops) questions, trees, other structures | out of scope, unchanged |

### 11.6 Unrelated values
Target: **zero values copied from prompt examples** — guaranteed by construction (the prompt
has none) and tested. E6 lists the string values generated per question for manual review
(as in §10). A strict "no name absent from the question" filter was declined: it would also
reject legitimate test data (e.g. student names for "a student's ID and name").

### 11.7 Unchanged (refinement D)
Fix B (third reference; FAIL only when the first and another reference agree against the
answer), Fix C (never upgrade to PASS), reference qualification and replacement, seeds,
thresholds, `answer_min_tests`, the answer schema, `pipeline.py`, `premise.py`, generation
prompts, `amypo-sandbox:1`, production data.

## 12. Fix A′ implementation plan — *[design; implemented in §13]*

### 12.1 Expected classification of the 19 evaluated questions (pinned in tests)
| Question | Kind | Fields | Decided by |
|---|---|---|---|
| q_274ced1ee9 (#3) | nodes_multi | student's ID, name | "each node … contains a student's ID and name" |
| q_2c09d80967 (#4) | nodes_multi | task name, due date | "each node contains the task name and its due date" |
| q_e6143ef8f3 (#5) | nodes_multi | book title, author | "each node has attributes for book title and author" |
| q_2ffef1c286 (#1) | nodes | — | default (silent) |
| q_31a4d3f3dc | nodes | — | default (silent) |
| q_5e7d3d217d (#6) | nodes | — | default (silent) |
| q_324a5c0c65 | nodes | — | "each node contains a string" (fields unclear → single) |
| q_40499f2fd0 | nodes | — | "each node contains a single integer value and a pointer" |
| q_60e86d39b7 | nodes | — | "each node contains an integer" |
| q_6d99be341b (#8) | nodes | — | "stored in a node" |
| q_8fcccbb2fc (#9) | nodes | — | "… the location ID and a pointer to the next node" |
| q_92d96ad372 (#13) | nodes | — | "each node … represents a document" (fields unclear → single) |
| q_b060717e59 | nodes | — | "a user's ID and a pointer to the next node" |
| q_b8fc10cab7 (#7) | nodes | — | "a transaction ID and a pointer to the next node" |
| q_b94ac6ccb6 (#11) | nodes | — | "the book's title and a pointer to the next book" |
| q_ded73d4c90 (#12) | nodes | — | "a grade value and a pointer to the next node" |
| q_f74c3252b0 (#2) | nodes | — | "each node contains an integer" |
| q_f76d548c06 (#10) | nodes | — | "an event ID and a pointer to the next node" |
| q_cd241fb308 | plain | — | "represented as a list of integers" |

A throwaway prototype (not in the repo) already classifies plain vs nodes correctly on 19/19;
its field extraction was noisy on 3, which step 3's stricter rule addresses.

### 12.2 Steps
1. `answers/input_format.py` *(new)*: `InputFormat`, `resolve()`, phrase detection,
   strict field extraction; unit tests first.
2. `answers/reference.py`: the input-rules text is built from the `InputFormat` (§11.2);
   the format joins the cache key. `_FUNCTION_INPUTS` (Fix A) is replaced.
3. `answers/validator.py`:
   - `validate_python(candidate, client, *, strict, contract=None)` resolves the format;
     `ambiguous` → UNVERIFIABLE before any model call;
   - `fit_arguments`, the malformed check and listed-test parsing use the format, not
     `".next" in code`;
   - the representation-mismatch check → UNVERIFIABLE;
   - the format and its `because` are recorded in `reference_agreement` and evidence notes;
   - `validate_answer` passes `seed.contract` (inside `validator.py`; `pipeline.py` untouched).
4. Tests (§12.3), then the full backend and frontend suites, mutation checks, and the diff
   and scope checks for review.

### 12.3 Tests
- **Resolver:** the 19 classifications of §12.1; contradictory (explicit plain + explicit
  node structure → ambiguous); silent (→ nodes, default); multi-parameter (one list argument
  among scalars; two lists; unclear which → ambiguous); non-linked-list (→ none, prompt
  unchanged from today); noisy-field sentences (→ single nodes, never `nodes_multi`).
- **Exact E5 failures (#3, #4, #7, #13):** the recorded E5 references, replayed, reproduce
  today's outcome (UNVERIFIABLE, never FAIL); under the resolved format, inputs that break it
  are excluded as malformed; each question's new prompt carries the explicit instruction with
  the right fields and no example values.
- **Candidate independence:** one question, three candidates (node-walking, plain-list,
  broken) → identical resolved format, byte-identical reference prompts (captured) and
  identical inputs; the wrong-representation candidate → UNVERIFIABLE, never PASS or FAIL.
- **Unrelated values:** the recorded E5 q_274ced1ee9 references; the new prompt has no
  example values and names that question's fields.
- **Preserved:** all E1.1 fixtures, the E1.2 / E4 regression fixtures, Fix B/C tests.
- **Mutation checks:** resolving from candidate code; dropping the mismatch rule;
  accepting noisy fields.

### 12.4 E6 acceptance targets (unchanged, plus the new one)
Known-wrong → FAIL ≥ 11 with PASS 0; false PASS 0; spurious FAIL 0; UNVERIFIABLE ≤ 4;
identical across attempts ≥ 17/19; zero values copied from prompt examples; string values
per question listed; cost and runtime reported.

### 12.5 Rollback
Revert the Fix A′ files (`input_format.py` and its tests are new; `reference.py` /
`validator.py` changes are local). Fix B, the retries and seeds are independent of it.

## 13. Fix A′ implementation results (2026-12-18) — *[implemented; unit and regression tests only]*

**Not an evaluation:** no model was called and E6 has not been run. Nothing here is an
end-to-end measurement; the E5 numbers in §10 are the latest measured results.

### 13.1 What was implemented
- `answers/input_format.py` *(new)*: `InputFormat`, `resolve(question, contract)`,
  `instruction(fmt, heads)`, `NONE_RULES`, exactly as §11. Resolves the 19 evaluated
  questions as pinned in §12.1 (19/19). `because` records the first phrase that decided.
- `answers/reference.py`: `_FUNCTION_INPUTS` (Fix A) removed; the input rules come from
  `input_rules` (default `NONE_RULES`) and are part of the cache key.
- `answers/validator.py`:
  - `validate_python(..., contract=None)` resolves the format from the question and contract;
    `ambiguous` → UNVERIFIABLE before any model call; an unclear list argument →
    UNVERIFIABLE before any model call;
  - `fit_arguments`, the malformed check (`_malformed_input`: `{"linked_list"}` under
    `plain`, invalid encodings under node formats) and listed-test parsing use the format;
    `".next" in code` no longer decides anything;
  - the list arguments come from the call contract (`_list_heads`: a single parameter is the
    list whatever its name; else parameters named like a list head; else unclear);
  - the same rules go to the first, second and third references;
  - representation mismatch → UNVERIFIABLE (§11.4), on positive evidence only:
    `_treats_as_list` (iterates, indexes, measures or mutates the argument) without following
    a link, for node formats; following a link (`.next` …) for `plain`. Checked after the
    references are requested, so the answer cannot change what is requested; a mismatched
    answer whose code does not load is UNVERIFIABLE too, never FAIL;
  - the format is recorded in `reference_agreement` (`; input format: …`);
  - `validate_answer` passes `seed.contract` (`pipeline.py`, `premise.py` untouched).
- Fix B, Fix C, qualification and replacement, seeds and thresholds are unchanged.

### 13.2 Corrections made during implementation
- **Mismatch rule.** First written as "a node question and the answer never follows a link".
  Two E1.1 tests caught it: an answer that ignores its argument (`return head`) is wrong, not
  a plain-list answer, and must stay FAIL. Corrected to the approved design (positive
  evidence that the argument is used as a list).
- A test of mine used a contradictory question without the words "linked list"; the
  resolver rightly returned `none`. The test was fixed, not the code.

### 13.3 Changes to existing tests (all required by new keyword arguments or superseded text)
- `test_answer_validation.py`: the crash-simulation lambda accepts keywords
  (`lambda *a, **k: 1 / 0`); the crash it simulates is unchanged.
- `test_answer_reliability.py` / `test_reference_reliability.py`: the reference fakes accept
  `input_rules` (the scripted one also records it).
- `test_reference_reliability.py`: the two Fix A prompt-text tests are superseded by Fix A′
  equivalents (default rules carry no example values; the plain-list question is asked for
  ordinary Python lists, with no example values).
- All fixtures are unchanged; two were added: `evaluated_questions.json` (the 19 questions
  with pinned formats) and `e5_regressions.json` (the exact E5 references for #3, #4, #7,
  #13).

### 13.4 Tests
- `test_input_format.py` *(new, 52)*: the 19 pinned classifications; contradictory (3),
  silent (3), non-linked-list (3), contract involvement, "each integer is a node"; clear
  multi-field (3) and unclear fields → single nodes (5); multi-parameter list arguments
  (single, one among scalars, two lists, unclear) and unclear / contradictory questions →
  UNVERIFIABLE with no reference requested; instructions per kind with no example values; the
  resolver's interface is the question and contract only.
- `test_reference_reliability.py` *(+16)*:
  - **E5 #3, #4, #7, #13 replayed:** each gets the exact explicit instruction for its own
    list argument, identical for every reference call; #3, #4, #13's recorded references,
    which break the format, are UNVERIFIABLE and never FAIL; **#7's recorded references now
    PASS the correct answer** (the question's format turns their plain integer lists into
    nodes for both sides) and a wrong answer on the same references is never PASSed;
  - **candidate independence:** node-walking, plain-list and crashing answers → byte-
    identical reference prompts and identical inputs; a plain-list answer to a node question
    (also when its code does not load) and a node answer to a plain question →
    UNVERIFIABLE, never PASS or FAIL; an answer that ignores its argument is still judged
    (FAIL);
  - **unrelated values:** the recorded E5 #3 references contain "Alice" and "Bob" (not in
    the question); the new prompt for #3 contains neither and names the question's fields.
- **Mutation checks** (files restored byte-identical after each):
  - format taken from the candidate's code (the old `".next" in code` rule): 3 tests fail;
  - no mismatch rule: 3 tests fail (a plain-list answer to a node question becomes FAIL);
  - noisy fields accepted: 4 tests fail.
- **Suites:** backend **863 passed** (795 + 68), 0 skipped, 0 failed; frontend 52 passed;
  build OK.

### 13.5 Still to be measured (E6, not run)
Whether the model follows the explicit instruction for #3, #4 and #13, the effect on
UNVERIFIABLE (target ≤ 4), the string values per question, and cost.

## 14. E6 results (2026-12-18 05:51–06:31 UTC) — *[measured]*

**What ran:** the code of §4, §9 (Fix A prompt superseded) and §13 — retries and seeds,
Fix B (third reference), Fix C, and Fix A′ (input format from the question). No code changed
during the run (10/10 code-file hashes identical before and after).

**Setup (identical to E3–E5):** `answers --repeat 3` on count10_a_eb and count15_a_eb (19
answers × 3 = 57 verifications); qwen2.5-coder:7b `dae161e27b0e`; Ollama 0.35.0,
`OLLAMA_NUM_PARALLEL=4`; seed 7, temperature 0.2 (tie-break 0.6); `reference_max_attempts=3`;
`answer_min_tests=3`; `amypo-sandbox:2`; same scoring scripts as E3–E5. A first pre-flight
found battery power with Low Power Mode on; E6 was launched only after AC power was restored
and Low Power Mode switched off (both confirmed at start and finish).

**Evidence:** the 85 pre-E6 evidence files are unchanged (85/85 hashes verified). Four new
files, every model request and response included:
- `docs/ps8_eval/20261217T050406Z_count10_a_eb/answers_v2_20261218T055136Z.json`
- `docs/ps8_eval/20261217T050406Z_count10_a_eb/answers_v2_20261218T055136Z_captures.jsonl`
- `docs/ps8_eval/20261217T051006Z_count15_a_eb/answers_v2_20261218T061412Z.json`
- `docs/ps8_eval/20261217T051006Z_count15_a_eb/answers_v2_20261218T061412Z_captures.jsonl`

### 14.1 E3–E6 comparison (57 verifications each; E3–E5 as recorded in §2, §8, §10)

| Metric | E3 | E4 | E5 | **E6** |
|---|---|---|---|---|
| Changes under test | E1.1 | + retries, seeds | + Fix A, Fix B | + Fix A′ |
| Verdicts | P 34 · F 14 · U 9 | P 39 · F 12 · U 6 | P 30 · F 15 · U 12 | **P 39 · F 15 · U 3** |
| Known-wrong → FAIL (12) | 11 | 9 | 12 | **12** |
| Known-wrong → PASS | 0 | 0 | 0 | **0** |
| #10 undefined `ListNode` → FAIL (3) | 3 | 3 | 3 | **3** |
| Correct answers (42) | P 34 · U 8 | P 39 · U 3 | P 30 · U 12 | **P 39 · U 3** |
| False PASS | 0 | 0 | 0 | **0** |
| Spurious FAIL | 0 | 0 | 0 | **0** |
| UNVERIFIABLE | 9 | 6 | 12 | **3** |
| Identical across 3 attempts | 16/19 | 19/19 | 19/19 | **19/19** |
| Reference calls (= model calls) | 72 | 84 | 111 | **87** |
| — first-reference replacements | — | 6 | 33 | **12** |
| — second-reference replacements | — | 3 | 0 | **3** |
| — third-reference calls | — | — | 3 | **0** |
| Prompts with example values in their input rules | 72/72 (format examples `[[3, 1, 2]]`, `[10, 3]`, `[1, 2, 3]`) | 84/84 (plus `[1, "Alice"]`) | 0/111 | **0/87** |
| Replies with "Alice"/"Bob" absent from the question | 1/72 | 33/84 (7 q.) | 9/111 (1 q.) | **3/87 (1 q.)** |
| Model time | 1354 s | 1960 s | 2892 s | **2322 s** |
| Wall time | 23 min | 33 min | 49 min | **39 min** |

Per answer (attempts 1–3; P / F / U):

| Answer | E3 | E4 | E5 | E6 |
|---|---|---|---|---|
| #1 q_2ffef1c286 | PPP | PPP | PPP | PPP |
| #2 q_f74c3252b0 (known wrong) | FFF | FFF | FFF | FFF |
| #3 q_274ced1ee9 | UPP | PPP | UUU | **PPP** |
| #4 q_2c09d80967 | UUU | PPP | UUU | **UUU** |
| #5 q_e6143ef8f3 (known wrong) | FFF | FFF | FFF | FFF |
| #6 q_5e7d3d217d | PPP | PPP | PPP | PPP |
| #7 q_b8fc10cab7 | UUU | PPP | UUU | **PPP** |
| #8 q_6d99be341b (known wrong) | FFU | UUU | FFF | FFF |
| #9 q_8fcccbb2fc (known wrong) | FFF | FFF | FFF | FFF |
| #10 q_f76d548c06 (undefined `ListNode`) | FFF | FFF | FFF | FFF |
| #11 q_b94ac6ccb6 | PPU | PPP | PPP | PPP |
| #12 q_ded73d4c90 | PPP | PPP | PPP | PPP |
| #13 q_92d96ad372 | PPP | PPP | UUU | **PPP** |
| q_31a4d3f3dc | PPP | PPP | PPP | PPP |
| q_324a5c0c65 | PPP | PPP | PPP | PPP |
| q_40499f2fd0 | PPP | PPP | PPP | PPP |
| q_60e86d39b7 | PPP | PPP | PPP | PPP |
| q_b060717e59 | PPP | PPP | PPP | PPP |
| q_cd241fb308 (plain list) | PPP | UUU | PPP | **PPP** |

### 14.2 Acceptance results (targets §5 and §12.4)

| Target | E6 | Met |
|---|---|---|
| Known-wrong → FAIL ≥ 11, with PASS 0 | 12 / 12, PASS 0 | yes |
| False PASS = 0 | 0 | yes |
| Spurious FAIL = 0 | 0 | yes |
| UNVERIFIABLE ≤ 4 | 3 | yes |
| Identical across 3 attempts ≥ 17/19 | 19/19 | yes |
| Zero values copied from prompt examples | 0 / 87 prompts carry example values; nothing to copy | yes |
| String values listed per question | §14.5 | yes |
| Cost and runtime reported | 87 calls, 2322 s model time, 39 min | yes |

**All predefined acceptance targets were met — for the first time in E1.2.**

### 14.3 Findings
- **Input format: 19/19.** The format recorded in each verification's evidence equals the
  classification pinned in §12.1 for all 19 questions (3 `nodes_multi`, 15 `nodes` of which 3
  by the silent default, 1 `plain`), identically on all three attempts.
- **#3, #7 and #13 recovered** (E5 `UUU` → E6 `PPP`): with the explicit instruction the
  references wrote inputs in the question's format and code that walks the nodes.
- **q_cd241fb308 plain-list handling is correct:** resolved as `plain` ("represented as a
  list"); its references used plain lists; PASS 3/3.
- **#8 FAILed 3/3 by the second reference** agreeing with the first, so no third reference
  was needed in E6. Fix B's third-reference path was exercised in E5 (3 calls) and by the unit
  tests (§9), not in this run.
- **Fix C held:** no reference siding with an answer was ever upgraded to PASS (0 false PASS);
  no split occurred in E6.
- **Replacements:** first-reference replacements in 6 verifications (#4 ×3 — all three
  attempts unusable; #5 ×3 — all three unusable, see §15.2), second-reference replacements in
  3 (#9 ×3: the first second reference did not run).
- **Unrelated values:** the input rules of all 87 prompts contain no digits and no example
  values. The three "Alice/Bob" replies are all on q_274ced1ee9, whose fields are "student's
  ID, name": names generated by the model for a name field, not copied from the prompt.

### 14.4 Cost
87 reference calls (E5: 111; E4: 84), 2322 s model time, 39 min wall time — below E5, above
E4, because of the 12 first-reference replacements (#4, #5) and 3 second-reference
replacements (#9).

### 14.5 String values generated per question (for manual review)
| Question | Values |
|---|---|
| q_274ced1ee9 (student's ID, name) | Alice, Bob, Charlie, David, Eve, Frank, Grace |
| q_2c09d80967 (task name, due date) | Task1…Task7, task1…, 2023-10-01…2023-10-07 |
| q_324a5c0c65 (words) | a…j, apple, banana, cherry, hello, four, five, … |
| q_b94ac6ccb6 (book titles) | Book1…Book8 |
| q_e6143ef8f3 (book title, author) | real titles and authors (1984, Emma, Jane Eyre, George Orwell, Jane Austen, …) |
| q_f74c3252b0 | `"linked_list"` — a malformed reply (a key written as a value); excluded or replaced |
| q_f76d548c06 | linked lists written as JSON *strings*, e.g. `"{\"linked_list\": [1, 2]}"` — malformed replies; excluded or replaced |

7 of 19 questions have string inputs. The two malformed replies did not affect their verdicts
(#2 and #10 FAIL 3/3, as expected).

## 15. Remaining limitations after E6 — *[limitation]*

### 15.1 #4 q_2c09d80967 — UNVERIFIABLE 3/3 (all three remaining UNVERIFIABLEs)
- The question defines multi-field nodes ("each node contains the task name and its due
  date"); Fix A′ resolves it correctly (`nodes_multi`: task name, due date) and the prompt
  says "write each node as `[<task name>, <due date>]`" inside `{"linked_list": [...]}`.
- The model still writes most inputs as raw pairs without the `{"linked_list": ...}`
  wrapper (e.g. `[["task1", "2023-10-01"], ["task2", "2023-10-02"]]`), on all three seeds.
- The checker excludes those inputs as malformed (validated before execution, never counted
  against the answer). Each reference runs on only 2 of its 8 inputs, below
  `answer_min_tests` = 3, so the answer — correct (PASS 3/3 in E4) — is UNVERIFIABLE, never
  FAIL.
- This is a reference-model compliance limitation. Possible future work (not approved):
  accepting raw field lists for a `nodes_multi` head argument, or a stronger instruction.

### 15.2 #5 q_e6143ef8f3 — FAIL on two verified inputs
- All three first references failed to qualify on every attempt ("3 reference(s) tried,
  none usable – no reference was produced"); the checker then uses the most usable one, which
  ran on 2 inputs (`tests_run = 2`).
- On those inputs the answer disagreed with the first reference, and the second reference
  agreed with the first: two independent references contradict the answer, which is the
  FAIL rule (E1.1 verdict contract, kept by Fix B/C). The verdict is correct — #5 is a
  known-wrong answer (the stack bug).
- **The three-input threshold applies to PASS only.** `answer_min_tests` = 3 is the minimum
  number of compared inputs for a PASS, because a PASS claims the answer is right in general
  and needs breadth. A FAIL claims only that the answer is demonstrably wrong; one input
  where two independent references agree against it is proof. So a FAIL may rest on fewer
  than three inputs, as here.
- Requiring three inputs for FAIL as well would be a policy change (it would turn this
  correct FAIL into UNVERIFIABLE). Not changed; recorded for review.

### 15.3 Other
- The third-reference path (Fix B) was not needed in E6; its behaviour is covered by the E5
  measurement and the unit tests.
- All measurements use one model (qwen2.5-coder:7b) and the same 19 linked-list answers;
  other question types and structures were not re-measured in E1.2.
