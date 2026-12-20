# E1.3 — approved label corrections

Historical labels and evaluation results are **not rewritten**. `labels.json`, `LABELS_REVIEW.md`, the E7a run
evidence, the L1 sources (`docs/ps8_eval/*/response.json`) and the frozen harness `scripts/e13_eval.py`
(including its `L1_WRONG` set) are unchanged. Each correction below is recorded here and applied on top of
the original record where it is used.

## LC-1 — L1 `q_2c09d80967`: PASS → FAIL (correct → wrong)

| Field | Value |
|---|---|
| Item | L1 `q_2c09d80967` (run `20261217T050406Z_count10_a_eb`); test fixture case `investigation_04_q_2c09d80967` |
| Original label / expectation | correct / PASS |
| Corrected label / expectation | wrong / FAIL |
| Requirement (verbatim from the question) | "The original list must not be modified. Instead, create a new list to build the reversed one." |
| Answer behaviour | `reverse_task_list` reverses recursively in place: `head.next.next = head; head.next = None` — it re-links the caller's nodes, so the original list is modified |
| Reasoning | Violates an explicit, observable requirement. Under the E1.3 S2 labelling standard (decision D1, explicit observable requirements) the answer is wrong. The E1.3 Stage A requirement check (A1) detects this deterministically from the answer's own behaviour (input snapshot before vs after the call) |
| Approved by | project owner — explicit decision during E1.3 Stage A integration |
| Approved on | 2026-12-19 |

**Where it is applied**
- Unit tests: `backend/tests/fixtures/answer_reliability/label_corrections.json`, applied by
  `backend/tests/test_answer_reliability.py`; the original `cases.json` is unchanged, and
  `test_every_label_correction_is_recorded_against_the_original_fixture` checks the correction against it.
- **E7b (not yet run):** the frozen harness still counts `q_2c09d80967` as correct (it is not in `L1_WRONG`).
  Before E7b, the L1 correct/wrong sets must take this correction into account by an approved mechanism that
  leaves `scripts/e13_eval.py` and its `SHA256SUMS_S4` entry unchanged (for example a separate, hashed
  corrections input read by an amended harness). Until then, E7b L1 scoring would count a correct
  requirement-based FAIL of this item as a spurious FAIL.

## Not a label correction — frozen S4 harness test (decision recorded)

`backend/tests/test_e13_harness.py::test_harness_runs_in_tests_touch_neither_frozen_inputs_nor_the_repo_runs_dir`
fails since E7a because it asserts `not (docs/e13_eval/runs).exists()`, and E7a legitimately created that
directory. Its frozen-inputs assertion passes. Decision: the frozen test stays unchanged (hash matches
`SHA256SUMS_S4`) and is documented as a known baseline issue; the post-E7a property (harness test runs leave
`docs/e13_eval/runs` untouched) is checked by a separate test, `backend/tests/test_e13_harness_post_e7a.py`.
