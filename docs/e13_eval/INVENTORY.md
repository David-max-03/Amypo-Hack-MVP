# E1.3 S1 — dataset inventory

Created 2026-12-18T07:25:06Z by `extract_s1.py` (read-only on every source; no model was run).
Machine-readable: `inventory.json`. Hashes: `SHA256SUMS`. Plan: `M1_3_PLAN.md` §4.

## Datasets

| Dataset | File | Unique answers | Attempts each (plan) | Verification attempts (plan) |
|---|---|---|---|---|
| R1-exec | `r1_exec.json` | 44 | 3 | 132 |
| R1-report | `r1_report.json` | 43 | 1 | 43 |
| R2 | `r2.json` | 43 | 3 | 129 |
| R1-skipped | listed below (no dataset file) | 13 | — | — |

## R1-exec (44) — Phase 2.1 main (24) and held-out (20) "on" runs

| By kind | Answers |
|---|---|
| math | 9 |
| python | 29 |
| sql | 6 |

| By question type | Answers |
|---|---|
| coding | 35 |
| numerical | 9 |

| By seed group | Answers | Seeds |
|---|---|---|
| algorithms | 10 | binary search (main), merge sort (held-out) |
| data_structures | 9 | min-stack (main), queue from two stacks (held-out) |
| database | 6 | duplicate emails (main), second-highest salary (held-out) |
| mathematics | 9 | derivative (main), quadratic (held-out) |
| programming | 10 | prime (main), factorial (held-out) |

Current routing (`validator.answer_kind`) matches the Phase 2.1 method for all 87 R1-exec and
R1-report answers (route mismatches: 0).

**Listed test cases:** none stored. Phase 2.1 did not save the candidates' listed test cases,
and its evidence rows carry no marker that would identify them, so they cannot be recovered.
Phase 2.1 checked 35 listed test cases on these final answers; each item records its
own count (`phase21_listed_tests_checked`). R1-exec will therefore be verified against
independent references only, without listed-test checks.

## R1-report (43) — report only

| By kind | Answers |
|---|---|
| explanation | 35 |
| html_css | 8 |

| By question type | Answers |
|---|---|
| coding | 8 |
| descriptive | 31 |
| short_answer | 4 |

| By seed group | Answers | Seeds |
|---|---|---|
| ai_ml | 10 | k-NN (main), overfitting (held-out) |
| computer_networks | 8 | TCP congestion (main), DNS (held-out) |
| operating_systems | 9 | round robin (main), deadlock (held-out) |
| software_engineering | 8 | unit vs integration testing (main), merge vs rebase (held-out) |
| web_development | 8 | HTML form (main), CSS centring (held-out) |

## R2 (43) — linked-list variations never answer-verified before

| By run | Answers |
|---|---|
| 20261217T051833Z_count10_b_eb | 7 |
| 20261217T052833Z_count15_b_eb | 10 |
| 20261217T061017Z_count30_eb | 26 |

All 43 are question type `coding`; 86 listed test cases (2 per answer), stored with each
variation.

**Duplicates (verified):**
- R2 vs the 19 E3–E6 questions: exact 0, case/whitespace-normalised 0; identical answer keys 0.
- Within R2: exact 0, normalised 0.
- Lexical indicator only (token Jaccard, no embedding model run): max 0.667 vs the 19,
  max 0.793 within R2 — similar wording from one seed, no duplicate texts.

## R1-skipped (13) — listed only, not extracted as a dataset

| Id | Question type | Phase 2.1 reason |
|---|---|---|
| r1-main-data_structures-4 | coding | the question failed validation, so its answer was not checked |
| r1-main-operating_systems-1 | descriptive | the question failed validation, so its answer was not checked |
| r1-main-computer_networks-0 | descriptive | the question failed validation, so its answer was not checked |
| r1-main-software_engineering-0 | short_answer | the question failed validation, so its answer was not checked |
| r1-heldout-database-0 | coding | the question failed validation, so its answer was not checked |
| r1-heldout-database-2 | coding | the question failed validation, so its answer was not checked |
| r1-heldout-database-3 | coding | the question's premise is false: the query the question calls wrong passes all 3 checks against an independent reference - it contains no error |
| r1-heldout-database-4 | coding | the question failed validation, so its answer was not checked |
| r1-heldout-computer_networks-2 | descriptive | the question failed validation, so its answer was not checked |
| r1-heldout-web_development-2 | coding | the question failed validation, so its answer was not checked |
| r1-heldout-web_development-4 | coding | the question failed validation, so its answer was not checked |
| r1-heldout-software_engineering-2 | descriptive | the question failed validation, so its answer was not checked |
| r1-heldout-mathematics-0 | numerical | the question failed validation, so its answer was not checked |

## Source integrity

All 12 source files (2 Phase 2.1 reports; `response.json` and `manifest.json` of
the 3 R2 runs and the 2 E3–E6 runs) have identical SHA256 before and after extraction
(`sources_unchanged: true`); the hashes are in `inventory.json`.
