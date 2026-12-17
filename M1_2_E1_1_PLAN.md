# E1.1: Answer verification reliability (APPROVED plan)

**Status:** approved 2026-12-17, with the D3 modification below. **Base:** `22148f6`.

**Source:** `M1_2_ENGINEERING_INVESTIGATION.md` §2, plus a re-run of the checker on the 13
non-PASS variations with full evidence.

**Scope:** the answer checker (sandbox runner + validator) and the evaluation harness only.
The PS8 application pipeline is not changed.

| ID | Decision |
|---|---|
| D1 | An undefined `ListNode` stays **FAIL**, with a precise explanation. No node implementation is assumed. |
| D2 | Build a **new** image `amypo-sandbox:2`. `:1` is not rebuilt. |
| D3 | Complete evidence for **every harness verification attempt**, in `answers_v2.json`. **`backend/app/pipeline.py` and `regeneration_history` are not modified**; per-attempt evidence inside the pipeline is a possible future milestone. |
| D4 | Reference caching is deferred to E1.2. |

---

## 0. Correcting the premise

**None of the four incorrect answers passed answer verification.**
- #8 and #9 were **FAIL**, which is correct.
- #2 was **UNVERIFIABLE** in the campaign and **FAIL** on the re-run.
- #5 was **UNVERIFIABLE** both times.

They passed **PS8 generation validation**, which never executes code. The real failures
are:
1. Wrong answers **escape as UNVERIFIABLE**, because inputs the reference cannot run on are
   silently dropped.
2. Correct answers are **marked FAIL or UNVERIFIABLE**.
3. Verdicts **flip between runs**. This is deferred to E1.2; the tests here use recorded
   references.

## 1. The bugs fixed in E1.1

| ID | Where | Bug | Cases |
|---|---|---|---|
| B1 | `sandbox/runner.py` `node_class()` | Recognises a node class only if `__init__` mentions `next`; a `next_node` pointer is missed | refs using `next_node` |
| B2 | `runner.py` `build()` | Builds with `cls(value)`, falling back to `cls()` + `val/data/value`; multi-argument constructors (`Employee(name, id)`, `Task(task_name, due_date)`) fail | #1, #4, #5 |
| B3 | `runner.py` `norm()` | Reads node values only from `val/data/value`; custom fields (`title`, `document_id`, `grade`, …) fall to `repr()`, so they are uncomparable | #11, #12, #13 |
| B4 | `runner.py` case loop | A failure **building the arguments** is reported as the code failing, and the tie-break blames the answer | #1 |
| B5 | `backend/app/answers/validator.py` `validate_python` | An input the reference errored on is **dropped silently**: no evidence row, no count | #4, #5 |
| B6 | `validator.py` `_same`, `_expected_matches` | `{"linked_list": X}` (input encoding) returned as *output* is compared literally | #7 |
| B7 | `validator.py` listed tests | The input `"10"` → `[10]` is coerced but the expected `10` is not; arrow and newline notations are not parsed | #6 |
| B8 | `validator.py` | `evidence[:12]` can truncate rows | general |
| B9 | `scripts/ps8_eval.py` `answers` | Saves no evidence; one attempt only | harness |
| B10 | `validator.py` reason text | A runtime error in the answer's own code (e.g. `NameError: ListNode`) is reported only as "fails 7 of 8 executed test inputs" (D1) | #10 |

## 2. Verdict definitions (the contract this change enforces)

| Verdict | Exactly when | Never |
|---|---|---|
| **PASS** | The answer's code loads, **and** ≥ `answer_min_tests` (3, unchanged) inputs were **compared**, **and** on every compared input the answer agrees with the reference (or with a second reference that overruled the first), **and** no checked listed test is wrong | awarded when too few inputs were compared |
| **FAIL** | The answer is **demonstrably wrong**, for any one of these reasons: (a) no parseable Python, or the code does not load; (b) its process is killed while the reference finished; (c) on compared inputs it disagrees with **two agreeing references**, by wrong output **or a runtime error in its own code**; (d) a **parsed and checked** listed test's expected output contradicts what the reference-agreeing code returns | caused by an input the harness could not build; caused by an unparseable listed test |
| **UNVERIFIABLE** | It cannot be decided: no entry point; no reference; the sandbox is unavailable or the reference does not load; the references disagree with each other; **fewer than 3 compared inputs remain after exclusions** | PASS or FAIL |

**Evidence statuses (not verdicts):**
- **`excluded`:** an input on which the reference errored, or which either side's harness
  could not build.
- **`not_checked`:** a listed test that cannot be parsed.

**Precedence (unchanged):** a confirmed FAIL (c) beats "too few inputs".

### No input can silently disappear (enforced and tested)

Every reference input and every listed test produces **exactly one** evidence row, whose
`status` is one of `passed`, `failed`, `excluded` or `not_checked`. Every `excluded` and
`not_checked` row has a `reason`.

**Invariant (asserted in tests):** `rows == reference inputs fed + listed tests`, so
nothing is dropped and nothing is truncated.

The UNVERIFIABLE reason names the excluded count and the first cause.

## 3. Exact implementation scope

### Changed

| File | Change | Bugs |
|---|---|---|
| `sandbox/runner.py` | Node classes recognised by structure (pointer `next`/`next_node`/`nxt`/`link`); signature-driven construction with a recorded payload attribute; structural normalisation of node objects to `{"__linked_list__": […]}` (fallback: a sorted dict of all fields, stricter); argument building in its own `try` → `{"ok": false, "build_error": …}` | B1–B4 |
| `backend/app/answers/validator.py` | Build errors → `excluded`; one evidence row per input with a `status`; exclusions counted in the reason; canonical output form; symmetric listed-test coercion plus arrow/newline parsing for linked-list questions (unparseable → `not_checked`); no evidence truncation; precise reason for runtime errors in the answer | B4–B8, B10 |
| `backend/app/config.py` | `sandbox_image` default `"amypo-sandbox:1"` → `"amypo-sandbox:2"` (not a threshold) | D2 |
| `docker-compose.yml` | The sandbox service builds and tags `amypo-sandbox:2` | D2 |
| `README.md` | The 3 references to `amypo-sandbox:1` → `:2` | D2 |
| `scripts/ps8_eval.py` | `answers --repeat N`: each **harness** attempt's complete `AnswerValidation` saved to a **new** `answers_v2.json`; agreement across attempts reported | B9, D3 |

### New

| File | Purpose |
|---|---|
| `backend/tests/test_answer_reliability.py` | the regression tests in §4 |
| `backend/tests/fixtures/answer_reliability/cases.json` | the investigated answer keys (with their questions and listed tests), each with a **recorded** independent reference (code + inputs) and its expected verdict |

### Image

`docker build -t amypo-sandbox:2 sandbox/`. The `Dockerfile` is unchanged.
**`amypo-sandbox:1` is left as is.**

### Untouched (checked with `git diff --stat` at review)

- `backend/app/pipeline.py`, including `regeneration_history`.
- **PS8 generation:** everything under `backend/app/ps8/`, and `backend/app/api/routes_ps8.py`.
- **Every prompt:** the generation prompts and the reference prompt (`answers/reference.py`).
- `backend/app/answers/premise.py` (it inherits the fix through `validate_python`; its tests
  are re-run).
- `backend/app/decision/*`, `backend/app/schemas.py`, `frontend/`.
- **Every threshold** (`answer_min_tests` stays 3).
- `data/` (production data).
- **All existing campaign evidence** under `docs/ps8_eval/`.

## 4. Regression tests (one or more per bug)

Every execution test uses recorded or hand-written references (no model calls), is marked
`sandbox` and `answer_verification`, and runs against `amypo-sandbox:2`.

| Test | Asserts | Bug |
|---|---|---|
| A `next_node` pointer class | builds and normalises; correct answer → PASS | B1 |
| `Employee(name, id)`, `Task(task_name, due_date)`, keyword-only and dataclass nodes | all build; fixtures #1 and #4 → **PASS** | B2 |
| Custom payload fields | normalised to values; #11, #12, #13 → **PASS** | B3 |
| A node class whose constructor always raises | input **excluded** with a reason; never a failed test; all excluded → **UNVERIFIABLE** | B4 |
| The reference errors on some inputs | an `excluded` row each; the reason counts them; **#5 → FAIL** | B5 |
| The reference returns `{"linked_list": null}` / `[…]` | canonical equality; **#7 → PASS**; a wrong answer is still **FAIL** | B6 |
| Listed tests `"10"→"10"`, arrow, newline, wrong, unparseable | correct counted; wrong → **FAIL** (d); unparseable → `not_checked`; **#6 → PASS** | B7 |
| 12 inputs + 2 listed tests | 14 evidence rows | B8 |
| `answers --repeat 2` on a fixture run directory | `answers_v2.json` holds 2 complete attempts; `answers.json` byte-identical | B9 |
| #10 (`ListNode` undefined) | **FAIL**; the reason names `ListNode` and says it is not defined | B10, D1 |
| The known-wrong answers (#2, #5, #8, #9) | **FAIL**, with multi-node inputs whose output equals the input order | core |
| The correct answers (#1, #3, #4, #6, #7, #11, #12, #13) | **PASS** | no false FAILs |
| 7 node shapes × {correct reversal, pop-and-prepend bug, return unchanged} | PASS / FAIL / FAIL for every shape | leniency guard |
| The invariant in every case | rows == inputs + listed tests; every non-compared row has a `reason` | no silent drops |

**No regressions:** the full existing suite, including `test_answer_validation.py` and
`test_premise_validation.py`.

## 5. Risks

| Risk | Mitigation |
|---|---|
| More lenient handling makes a **wrong answer PASS** | identical normalisation on both sides; the known-wrong cases across every node shape; the fallback comparison is stricter |
| The payload heuristic misreads a class | the all-fields fallback → more UNVERIFIABLE, never a false PASS |
| The image and the backend drift apart | a new tag `:2`; tests run against `:2` |
| Premise verdicts shift (shared `validate_python`) | the premise suite re-run; changes reviewed |
| Listed-test coercion changes other verdicts | linked-list questions only; tested |

## 6. Acceptance criteria

1. The known-wrong answers → **FAIL**, deterministically, with multi-node evidence.
2. The 8 correct answers → **PASS**. **#10 → FAIL** with the `ListNode` explanation.
3. The verdicts follow §2. An unbuildable input never causes FAIL; too few compared inputs
   never yields PASS.
4. **No input disappears:** the invariant holds in every test; every excluded or
   not-checked row has a reason.
5. **Every harness verification attempt** is saved complete in `answers_v2.json`. The
   existing campaign evidence is unchanged.
6. The full existing suite passes. **Nothing in the "untouched" list changes.**
7. `amypo-sandbox:2` is built; `:1` is unchanged.
8. Review by the user (and an independent Codex inspection) before any commit. No commit,
   push or deploy without approval.

## 7. Implementation results (2026-12-17)

**Regression fixtures (15 answer keys, recorded or hand-written references, `amypo-sandbox:2`):**

| Group | Cases | Result |
|---|---|---|
| Known-wrong answers (pop-and-prepend stack bug) | #2, #5, #8, #9 | **FAIL**, all four; the evidence shows multi-node inputs returned in their original order |
| Same bug, found by the static scan (never answer-checked in the campaign) | count10_b_eb `q_1f496cdb43`, `q_21bd461d88` | **FAIL** |
| Undefined `ListNode` (D1) | #10 | **FAIL**: "the answer uses `ListNode`, which it never defines (NameError on 7 of 8 executed test inputs)". No node implementation is assumed |
| Correct answers | #1, #3, #4, #6, #11, #12, #13 | **PASS**: seven correct answers |
| Correct answer, broken reference | #7 | **UNVERIFIABLE**, deliberately not PASS. Its **recorded reference is itself defective**: it reads its argument as the `{"linked_list": …}` JSON encoding and raises `KeyError` on real nodes. Only the empty list is usable (below the minimum of 3), and every excluded input is recorded with its reason. Before E1.1 this case was a spurious FAIL |

**Deviation from §6 criterion 2:** 7 of the 8 correct answers PASS, not 8. #7 is UNVERIFIABLE
for the reason above. The verdict is the correct one under §2 and was **not** forced to PASS.

**Two additional validator defects** were found by the new tests and fixed within B7:
1. Listed linked-list outputs were compared as an unordered collection, so a listed test
   with the wrong order was accepted. A linked list is now always compared in order.
2. A listed or reference input `[None]` was read as a one-node list holding `None`. It is
   now the empty list, as intended.

**Tests:**
- `test_answer_reliability.py`: **47 passed**. Against the old `amypo-sandbox:1`, 12 of them
  fail (every runner bug, including the hidden wrong answer #5), so the tests detect the
  original defects.
- One existing assertion in `test_answer_validation.py` now includes the new `status` field
  (stricter).
- **Full backend suite 720 passed, 0 skipped, 0 failed** (Ollama and Docker up); frontend
  51 passed.

**Independent inspection:** Codex (gpt-6-luna), REVISE.
- No defect was found in the validator, runner or harness.
- The single finding (E11-1: `data/*.json` differ from the base) concerns the user's
  pre-existing 2026-12-16 job data, not E1.1. It was rejected, and those files are excluded
  from every commit (`PHASE3-REVIEW-LOG.md`).

**Known limitation (out of scope):** the frontend's evidence table shows `excluded` rows as
"mismatch" (with the reason in the note). That is a small follow-up.

**End-to-end** (`answers --repeat 3` on count10_a_eb and count15_a_eb): see §8.

## 8. End-to-end results (`answers --repeat 3`, `amypo-sandbox:2`, 2026-12-17)

Live model references (not recorded), 3 independent attempts each (the reference cache is
cleared between attempts). Results are in `docs/ps8_eval/*_count10_a_eb/answers_v2.json` and
`*_count15_a_eb/answers_v2.json`, with complete evidence for every attempt. The existing
campaign evidence was verified unchanged (65 of 65 files); 4 files were added. **All
results are reported as measured.**

| Run | Accepted variations | Attempt 1 | Attempt 2 | Attempt 3 | Identical across 3 attempts |
|---|---|---|---|---|---|
| count10_a_eb | 8 | PASS 6 · FAIL 2 | PASS 3 · FAIL 3 · UNVERIFIABLE 2 | PASS 4 · FAIL 2 · UNVERIFIABLE 2 | **4 / 8** |
| count15_a_eb | 11 | PASS 6 · FAIL 3 · UNVERIFIABLE 2 | PASS 6 · FAIL 4 · UNVERIFIABLE 1 | PASS 6 · FAIL 4 · UNVERIFIABLE 1 | **10 / 11** |

**Against the known ground truth** (57 verifications = 19 answers × 3):

| Answers | Verifications | Outcome |
|---|---|---|
| The 4 known-wrong answers (#2, #5, #8, #9) | 12 | **FAIL 12 / 12** |
| #10 (undefined `ListNode`) | 3 | FAIL 2; UNVERIFIABLE 1 (the tie-break reference did not run) |
| The 14 correct answers | 42 | PASS 31 · UNVERIFIABLE 7 · **spurious FAIL 4** |

Compared with the campaign (old checker, one attempt): the spurious FAILs on #1 and #6 are
gone, and #3, #11, #12 and #13 now PASS 3/3. The wrong answer #5, hidden as UNVERIFIABLE
before, now FAILs 3/3.

**Remaining defects found (not hidden):**

1. **Introduced by E1.1: a scalar listed expectation against a multi-node output.**
   - q_40499f2fd0 (a correct recursive reversal) lists `1 -> 2 -> 3 -> None` → `3`, meaning
     the head's value, as its own `print(...val)` shows.
   - The new arrow parsing now reads it, and the one-node coercion (`10` → `[10]`) turns `3`
     into `[3]`, so it is "wrong" against `[3, 2, 1]`. That is a spurious FAIL in attempts 1
     and 2.
   - *Fix proposed:* coerce only when the output has exactly one node; otherwise the listed
     test is `not_checked` (ambiguous), never wrong.
2. **Existing checker limitation: a malformed reference input.**
   - The reference model sometimes generates an input `{}` instead of the
     `{"linked_list": …}` encoding.
   - The answer rejects it (`'dict' object has no attribute 'next'`), the references accept
     it, and the tie-break blames the answer: a spurious FAIL on #1 (attempt 2) and
     q_40499f2fd0 (attempt 3).
   - *Fix proposed:* an argument for a list-head parameter that is a dict but not a valid
     linked-list encoding is **excluded** with a reason.
3. **Reference availability and quality (E1.2 scope):** "no independent reference could be
   produced" (q_324a5c0c65 ×2), "the reference did not run" (q_31a4d3f3dc ×1), references
   that treat the input as a Python list (#4 attempt 2) or as the JSON encoding (#7 ×3),
   and "the second reference did not run" (#10 attempt 1). These cause the 7 UNVERIFIABLEs
   and the one missed policy FAIL. **Reproducibility is 14/19 (74%)** across attempts.

*Status:* defects 1 and 2 are proposed for E1.1 before commit (they need approval). Defect 3
belongs to E1.2.

### 8.1 Repeat run after fixes A and B (2026-12-17, `answers_v2_20261217T08*.json`)

**Fixes, approved and implemented:**
- **A:** the scalar→one-node coercion applies only to a one-node output; otherwise the
  listed test is `not_checked` (ambiguous).
- **B:** list-head arguments must be `None` or `{"linked_list": …}` (any node values); a bare
  `{}`, hand-built node dicts or raw lists are excluded before execution.

Previous evidence files are unchanged (69/69); 4 files added.

| | Previous run | Repeat run |
|---|---|---|
| Known-wrong answers → FAIL | 12 / 12 | **10 / 12** (1 **false PASS**, 1 UNVERIFIABLE) |
| #10 (undefined `ListNode`) → FAIL | 2 / 3 | **3 / 3** |
| Correct answers (42 verifications) | PASS 31 · UNVERIFIABLE 7 · spurious FAIL 4 | PASS 34 · UNVERIFIABLE 8 · **spurious FAIL 0** |
| Identical across 3 attempts | 14 / 19 (74%) | **16 / 19 (84%)** |
| All verdicts | PASS 31 · FAIL 18 · UNVERIFIABLE 8 | PASS 35 · FAIL 13 · UNVERIFIABLE 9 |

**New finding: a false PASS (pre-existing tie-break weakness, exposed now that inputs are
usable).** In attempt 1, the wrong answer #5 (pop-and-prepend) was **PASSed**:
1. The first reference was correct, so every multi-node input was disputed.
2. The tie-break's second reference, written by the **same 7B model**, contained the
   **identical bug**. It "agreed with the answer", so the checker concluded "the first
   reference was wrong" and flipped all the rows to passed.
3. The answer's listed tests (`1..5 → 5..1`) would have exposed it, but listed tests are only
   judged when the answer agrees with the **first** reference.

Across all 114 verifications in both runs, this "second reference sided with the answer"
flip occurred **once, and it was the false PASS**. It never rescued a correct answer.

**Remaining UNVERIFIABLEs (references, E1.2 scope):**
- #7 ×3: the reference treats its input as a Python list.
- #4 ×3: live references wrote multi-field nodes as raw lists of pairs (`[[1, "Alice"], …]`)
  instead of `{"linked_list": …}`; these are now excluded as malformed.
- #3 ×1: same as #4.
- #13 ×1 and #5 ×1: the reference did not run.

*Status:* Fix C was approved and implemented (§8.2).

### 8.2 Fix C and the third evaluation (2026-12-17, `answers_v2_20261217T16*.json`)

**Fix C (approved):** a second reference can only **confirm** a FAIL.
- If it sides with the answer against the first reference, the result is UNVERIFIABLE
  ("references are split"). It is **never** upgraded to PASS.
- If the references disagree, or a reference is missing, does not load or cannot run, the
  result is UNVERIFIABLE. Such a reference casts no vote.
- Every disputed evidence row keeps the second reference's own output (`second_reference`).
- Thresholds are unchanged. Using listed tests as an extra vote is deferred.

**Tests:**
- The exact recorded references from the #5 false PASS are now a fixture, and the result is
  UNVERIFIABLE, never PASS.
- Both disagreement directions, two agreeing references (FAIL), a three-way disagreement,
  and missing / non-loading / non-running first and second references (UNVERIFIABLE) are
  covered.
- The one existing test that asserted the old PASS upgrade now asserts the new rule.
- Restoring the old upgrade fails 5 tests.
- Backend **744 passed**, 0 skipped, 0 failed; frontend 51 passed.

**The third evaluation:** AC power, Low Power Mode off, on `amypo-sandbox:2`. The existing
73 evidence files are unchanged; 4 files were added.

| | E1 (before A/B) | E2 (after A/B) | **E3 (after Fix C)** |
|---|---|---|---|
| All verdicts (57) | PASS 31 · FAIL 18 · UNVERIFIABLE 8 | PASS 35 · FAIL 13 · UNVERIFIABLE 9 | **PASS 34 · FAIL 14 · UNVERIFIABLE 9** |
| Known-wrong answers (12) | FAIL 12 | FAIL 10 · **PASS 1** · UNVERIFIABLE 1 | **FAIL 11 · PASS 0** · UNVERIFIABLE 1 |
| #10 undefined `ListNode` (3) | FAIL 2 · UNVERIFIABLE 1 | FAIL 3 | **FAIL 3** |
| Correct answers (42) | PASS 31 · UNVERIFIABLE 7 · spurious FAIL 4 | PASS 34 · UNVERIFIABLE 8 · spurious FAIL 0 | **PASS 34 · UNVERIFIABLE 8 · spurious FAIL 0** |
| Identical across 3 attempts | 14/19 (74%) | 16/19 (84%) | **16/19 (84%)** |

- **E3 has no false PASS and no spurious FAIL.** The #5 false PASS is not repeated (FAIL 3/3).
- The one known-wrong UNVERIFIABLE (#8, attempt 3) happened because its tie-break reference
  did not run, so nothing could confirm the FAIL. That is Fix C working as designed: no
  vote, no upgrade.
- **Every remaining UNVERIFIABLE traces to the reference model (E1.2 scope):**
  - no reference produced;
  - a reference that did not run;
  - #7's references reading the input as the JSON encoding or a Python list;
  - multi-field nodes written as raw lists (#3, #4), excluded as malformed.

## 9. Rollback

| What | How |
|---|---|
| Immediate, no code change | `AMYPO_SANDBOX_IMAGE=amypo-sandbox:1` (the validator treats a missing `build_error` as before) |
| Code | `git revert <E1.1 commit>`: a single commit; no data migration |
| Image | `:1` is never touched; `docker rmi amypo-sandbox:2` |
| Harness output | `answers_v2.json` is a new file per run directory; delete it |
