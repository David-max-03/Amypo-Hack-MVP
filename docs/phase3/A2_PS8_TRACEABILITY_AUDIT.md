# PS8 traceability audit (P3-A2)

Auditor: P3-A2, the PS8 official requirement auditor. Dates: 2026-12-19/20.
Code audited: worktree `<worktree-a2>`, which equals the demo candidate (HEAD `e362bc9` plus the uncommitted Tier 1 working tree).
Data: the worktree's own `data/` copy.

The only source for requirements is the official statement `PS8_Question_Generator-2.pdf`.
- All 5 pages were read. PDFKit extracted the text (`ps8_pdf_text.txt`), and each page was also rendered to PNG and inspected (`ps8_page1..5.png`).
- The worktree copy is byte-identical to the main checkout's copy (`cmp` → same).
- The reference-architecture figure on p.5 shows a linear pipeline of six boxes: Domain Selector & Parser → Variation Generation Engine → Difficulty Validator → Duplicate Detector → Answer Key Generator → Bulk Export.

**Status rule.** A requirement is PASS only if I reproduced the evidence myself: a pytest run, a live API call, a live browser observation, or for document deliverables, direct inspection of the delivered file. Code inspection alone is at most NOT VERIFIED.

**Power.** The Mac was on **battery** for all live work: `pmset` reported 54%, discharging, at 14:04 UTC (`power_at_live.txt`). Every timing below is **battery, indicative only**. I did **not** run a dedicated performance measurement.

**Status totals:** 52 rows (46 official PS8 rows plus 6 brief audit items) → **PASS 28 · PARTIAL 10 · FAIL 5 · NOT VERIFIED 9**.
- Official rows only: PASS 22 · PARTIAL 10 · FAIL 5 · NOT VERIFIED 9.
- FAIL: R04 (60 valid variations), R08b (correct answer keys on `/generate`), R25 (< 5 min for 60), R33 (60 distinct variations shown), S8 (demo video).

Artefacts are in `<evidence-archive>/A2/`, where `S = <lead-scratchpad>`.

---

## 0. Evidence runs (what I executed)

| # | Run | Command (abridged) | Observed |
|---|---|---|---|
| E-T1 | Full backend suite | `cd <worktree-a2> && .venv/bin/python -m pytest backend/tests -q -p no:cacheprovider -x --deselect test_e13_harness.py::test_harness_runs_in_tests_touch_neither_frozen_inputs_nor_the_repo_runs_dir` | **1224 passed** (1224 dots, no F/E), 1 deselected (the known frozen failure); 6 min 04 s wall (`pytest_full.txt`, `pytest_full_time.txt`). Matches the stated baseline. |
| E-T2 | PS8-focused tests with names | `pytest test_ps8_validation.py test_assessment.py test_ps8_parsing.py test_jobs_and_taxonomy.py test_integration.py test_tier1_hardening.py -o addopts="" -rA` | **264 passed** in 19.7 s; the per-test list is in `pytest_ps8_targeted.txt` |
| E-T3 | Vitest | `vitest run --config <evidence-archive>/A2/vitest.a2.config.mjs` (cacheDir moved to scratch) | **76/76 passed**, 4 files (`vitest_run.txt`) |
| E-A1 | API contract probes, deterministic | `probe_deterministic.py … contract` against my backend on :8802 | `out_contract.txt/json` |
| E-A2 | Model-down probes | backend started with `AMYPO_OLLAMA_HOST=http://127.0.0.1:1` (PID 68241), `probe_deterministic.py … modeldown` | `out_modeldown.txt/json` |
| E-A3 | Storage and export probes | `probe_deterministic.py … storage` | `out_storage.txt/json` |
| E-A4 | Review queue approve and reject (API) | `probe_deterministic.py … review` | `out_review.txt/json` |
| E-L1 | **Live** `/generate`, one request per domain (count 2, `regenerate:false`), plus one `difficulty_shift:"hard"` request | `live_generate.py`; backend PID 83823 with `AMYPO_GENERATION_CONCURRENCY=4`, Ollama reached through the recording proxy :11802 (PID 83763) | `live_generate.txt`, `live_generate_out.json` |
| E-L2 | **Live** assessment in the browser: topic "Sorting algorithms", subtopics "Bubble sort, Merge sort", subject Algorithms, 4 questions, 50/25/25, all 4 types, verify on | Chrome (DevTools MCP, isolated context), Assessment page | `live_assessment_asmt_799a90a2a3de.json`, `live_assessment_export.csv/json` |
| E-L3 | **Live** generate-and-verify job in the browser: Data Structures, default seed, count 2, regeneration off | Generate page | `live_ui_job_job_5f2659feccc2.json` |
| E-B | Browser walk-through, no model | Chrome against vite :5802 → :8802 | quoted in §3 |
| E-D | Deliverables check | `deliverables_check.txt`, `openapi_diff.txt` | §1 rows S1–S9 |
| E-P | Prompt capture analysis | `ollama_calls.jsonl` → `prompt_contamination_check.txt` | finding F-1 |

**Live model calls:** **34** `POST /api/generate` calls to `qwen2.5-coder:7b`, all HTTP 200, all between 14:04:09 and 14:09:38 UTC. They are counted from the recording proxy log, which also holds 409 `GET /api/tags` health polls; those are not model calls.
- The Ollama mutex was acquired at 14:04:02Z.
- It was **released only at 2026-12-19T19:29:46Z** because a usage-limit stop interrupted me. It sat idle and held, with no model calls after 14:09:38. This exceeded the 20-minute rule, and I am disclosing it here.

---

## 1. Traceability table

Legend for effort: S < ½ day · M ≈ 1–2 days · L > 2 days.

### 1a. Functional statement and mandatory components

| Requirement ID | Exact requirement (quote) | Implementation location | Test or demonstration evidence (command + observed result) | Status | Missing work | Recommended fix (effort) |
|---|---|---|---|---|---|---|
| PS8-R01 | "accepts one seed question plus a user-selected domain" | `schemas.GenerateRequest` (`seed_question` min 5, `domain`); `routes_ps8.generate`; UI `Generate.jsx` seed textarea + "Domain classification" select | E-L1: 8 live `POST /generate` calls, all 200, each parsed into domain/topic/subtopic/difficulty/type/objective (for example mathematics → Calculus/Differentiation/easy/numerical). E-A1: missing seed → 422 "Field required"; "abc" → 422 "at least 5 characters". E-B: the UI shows the seed box and a 21-option domain select. | **PASS** | An unknown domain on `/generate` (for example "astrology") is accepted with a warning instead of a 422 (code `routes_ps8.py:80`). Not probed live. | Return 422 for unsupported domains, or document the inference behaviour (S) |
| PS8-R02 | "the domain is selected by the user from a supported list (e.g., mathematics, programming, science, business, language)" | `ps8/domains.py` (7 domains); `taxonomy.py` (15 CS subject areas → `programming`, plus 6 others) | E-A1 `GET /domains` → 200 with 7 ids: programming, mathematics, science, business, language, health, general_knowledge. All 5 examples named in the statement are present. E-B: UI dropdown with 21 subject areas; quick presets for 5 domains. | **PASS** | The two extra domains (health, general_knowledge) have no quick preset in the UI; they are only in the select | Add presets (S) |
| PS8-R03 | "Must support at least 5 selectable domains" (NFR: Domain Coverage) | as R02 | E-A1: 7 domains. E-T2 `test_domains_meets_the_ps8_minimum_of_five` PASSED. **E-L1, live, per domain: accepted / requested, regenerate off:** programming 2/2, mathematics 1/2, science 1/2, business 2/2, **language 0/2**, health 2/2, general_knowledge 1/2. | **PARTIAL** | All 7 domains are selectable and run end to end. But **language produced 0 valid variations**, and **the 1 accepted mathematics variation is a linked-list question** (see F-1), so not every domain produces in-domain output. See also R08b. | Fix F-1, the cross-domain avoid list (S). Add a per-domain live smoke test (M) |
| PS8-R04 | "produces up to 60 variations" / NFR "Up to 60 valid, non-duplicate variations per seed question" | `GenerateRequest.count` le=60; `config.max_variations_per_request=60`; UI `MAX_COUNT=60` | E-A1: count=61 → 422 "less than or equal to 60"; count=0 → 422. E-B: UI spinbutton valuemax=60. **I did not run count=60**: it would take more than 30 min and exceed the 20-minute mutex. Live first-pass acceptance was 9/15 candidates (60%, regenerate off). [PRIOR, not reproduced] README: 46/60 accepted in 30.3 min. | **FAIL** (60 valid not demonstrated; the cap is enforced) | No evidence of 60 *valid, non-duplicate* variations in one run. Prior best is 46/60. | Over-generate (plan ≈ 1.4×count) and stop at `count` accepted; make the count mean "accepted" (M). A count-60 acceptance run on AC (owner A6) |
| PS8-R05 | "each variation must change the surface context (scenario/use case) and, where applicable, the underlying numbers or method" / "spanning different scenarios, use cases, and solution methodologies" | `ps8/strategies.py` (scenario, constraint, parameter, representation, structure), `ps8/methods.py` (iterative, recursive, stack, rebuild), `variation_planner.py`, `validators.validate_variation` (paraphrase ≤0.80 semantic), `validate_method` | E-L1: programming variations use strategy scenario/iterative and constraint/recursive (different scenario and method; keys use the matching method). Business variations change the numbers ($3/$1.50; $3/$50/$2). Science "constraint" changes the framing. Live paraphrase rejection: science candidate at 0.85 similarity → "not a meaningful variation … (max 0.80)". E-T2: `test_planner_rotates_methods_across_strategies`, `test_method_must_be_asked_for_in_the_question`, `test_same_text_without_a_verified_method_is_still_a_paraphrase` PASSED. | **PARTIAL** | The mechanism works and is visible. But the "constraint" strategy often keeps the same scenario. Health variation 1 just re-frames the seed ("You are a researcher… describe how insulin regulates…"). The organiser scorer has not been run. | Strengthen the "constraint" strategy to also require a new context (S). Score with the organiser harness when available |
| PS8-R06 | "difficulty must remain equivalent to the seed question" / "each with a matching difficulty level" | `validators.validate_difficulty` (\|Δ\| ≤ 0.20); `candidate_builder.py:288-296` | E-L1: every accepted variation carries the seed's label (programming medium/medium, health medium/medium, business easy/easy, and so on). E-L3 UI: "Difficulty passed: medium vs seed medium · Δ 0.04". E-T2: `test_equivalent_difficulty_passes`, `test_difficulty_label_matches_score_band` PASSED. | **PARTIAL** | **Circular check:** the candidate's difficulty is **the model's own self-reported label** (`parsed["difficulty"]`, `candidate_builder.py:289-292`). It is only re-estimated when the label is missing. The validator mostly checks that the model *claims* the seed's level. Agreement with human raters (30% of the rubric) is not measured. In assessments, the difficulty is the slot's label and is never checked against the content (the live "Write a Python `bubble_sort`" is labelled *medium*). | Always score the generated text with the heuristic or an LLM-free rubric and compare it to the seed's score from the same estimator (M). Run a human-rater sample (M) |
| PS8-R07 | "unless a shift is explicitly requested" | `GenerateRequest.difficulty_shift` (easy/medium/hard/expert); prompt `difficulty_clause`; UI "Target difficulty" select | E-L1: mathematics seed (easy) with `difficulty_shift:"hard"` → 0/1 accepted. Rejected: "difficulty mismatch: candidate is 'easy' (0.25) but target is 'hard' (0.85)". E-T2: `test_difficulty_shift_removes_difficulty_from_preserve` PASSED. E-B: UI offers Easy/Medium/Hard/Expert. | **PARTIAL** | The shift can be requested and is enforced (non-matching output is rejected), but in 1/1 live attempts the model did not produce the requested level | Bias the prompt with a concrete exemplar of the target level; allow regeneration (S–M) |
| PS8-R08a | "every variation must ship with its own … answer key" / NFR "Answer Key: Mandatory for every variation" | `validators.validate_answer_key` (missing key → fail); `candidate_builder` warns on a missing key | E-L1: all 9 accepted variations have a non-empty `answer_key`. A language candidate with no key was **rejected**: "missing answer key: PS8 requires an answer key for every variation". E-A3: the bank has 22 (later 24) items and 0 without `answer_key`. E-T2: `test_missing_answer_key_fails` PASSED. | **PASS** | — | — |
| PS8-R08b | "every variation must ship with its own **correct** answer key" | PS8-only `/generate`: **no correctness check** for non-coding keys (only "substantive" / has-code). Integrated `/jobs`: sandbox execution for coding, SymPy for maths, PS2 | E-L1, live `/generate`: **3 of 9 accepted keys are wrong or nonsensical.** (1) Business: "break-even = $0 / ($3 - $1.50) = 3 loaves" is arithmetically wrong. (2) Business: fixed $50, margin $1 → 50 cupcakes, but the key says "35". (3) Mathematics: "derivative of the number of posts in a linked list" → key "3" for an ill-posed question. Programming keys (iterative/recursive reversal) were correct by inspection. E-L3, integrated job: coding key **verified 8/8 sandbox tests against an independent reference**. [PRIOR] the regression set shows S1 1/72 (lead's E7a baseline, not re-run by me). | **FAIL** | The official `/generate` endpoint returns unverified keys. For numeric business and maths questions, wrong keys pass. | Run the existing answer validator (`answers/validator.py`: SymPy and arithmetic re-computation) inside `/generate` for numerical types, and reject or flag on mismatch (M). Report `answer_key_status` per variation in the `/generate` response (S) |
| PS8-R09 | "delivered as an integration-ready module" | FastAPI `/api/v1`, `openapi.yaml`, Docker | E-A1/E-D: live OpenAPI has 29 paths, `openapi.yaml` has the same 29 (`openapi_diff.txt`: no difference). JSON contract is stable. | **PASS** | — | — |
| PS8-R10 | Assessment: "specifying the topic, relevant subtopics, desired difficulty distribution (Easy, Medium, and Hard), total number of questions" | `ps8/assessment.py` `AssessmentRequest` (topic 3–200, subtopics ≤10, distribution must sum to 100, total 1–60); `routes_assessment.py`; UI `Assessment.jsx` | E-L2, live browser: topic + 2 subtopics + 50/25/25 + total 4 → "Assessment ready — 4 of 4 questions". Summary: Easy 2, Medium 1, Hard 1, matching the request. Subtopics were used (Bubble sort ×2, Merge sort ×2). E-A1: sum 110 → 422; total 61 → 422; unknown domain → 422. E-T2: `test_counts_always_sum_to_total`, `test_types_and_subtopics_are_spread` PASSED. E-T3: Vitest "checks the difficulty percentages add up to 100…" PASSED. | **PASS** | [PRIOR A3] requested subtopics without a slot are dropped silently when subtopics > total (not reproduced) | Warn when subtopics exceed the total (S) |
| PS8-R11 | "question types such as … MCQs, Fill in the Blanks, Coding, Descriptive, or other supported formats" | `QUESTION_TYPES = (mcq, fill_in_blank, coding, descriptive)` | E-L2: one of each type was generated and rendered (MCQ with 4 options; fill-in with a `_____` blank; coding; descriptive). E-A1: `true_false` → 422 literal_error; `[]` → 422. E-T2: `test_invalid_mcq`, `test_fill_in_blank_needs_a_blank`, `test_coding_needs_code`, `test_descriptive_needs_a_real_answer` PASSED. | **PASS** | No "other formats" (true/false, numerical, short answer) are offered for assessments, although `/generate` supports numerical/short_answer types. This is an organiser ruling (A-3). | Add true_false and numerical (M) |
| PS8-R12 | "metadata tags for each question, including topic, subtopic, difficulty level, and question type" | `QuestionTags` (topic, subtopic, difficulty, question_type, domain) | E-L2: every one of 4 questions has `tags` with all 5 fields (for example `{'topic':'Sorting algorithms','subtopic':'Bubble sort','difficulty':'easy','question_type':'mcq','domain':'algorithms'}`). The UI shows Topic/Subtopic/Difficulty/Type/Domain per question. The CSV export has columns topic, subtopic, difficulty, question_type and domain. | **PASS** | `/generate` variations carry topic/subtopic/difficulty_label/question_type too (E-L1), but their `subtopic` is the seed's | — |
| PS8-R13 | "generate the corresponding answer key for every question to support automated evaluation" (assessment) | `assessment.check_answer`: MCQ independent solver, fill-in solver, coding sandbox, descriptive PS2; a failed key → regenerate → shortfall | E-L2: 4/4 keys present. Checks: **2 verified** (MCQ independent solver; coding 8/8 sandbox), **2 unverifiable** (fill-in "comparison" vs solver "comparison-based"; descriptive PS2 0/3 claims grounded), 0 failed. All 4 keys were correct by my reading. E-T2: `test_key_failing_on_every_attempt_is_excluded_with_a_shortfall_entry`, `test_failed_check_is_regenerated_and_the_verified_retry_delivered`, `test_mcq_solver_never_sees_the_key` PASSED. | **PASS** (presence and honest labelling); correctness is PARTIAL at scale | [PRIOR A3] 24/30 delivered keys were correct on hand review, about 80% (not reproduced at that scale). Unverifiable keys are delivered and not queued for review (R20b). | Route `unverifiable` assessment items to the review queue (S–M) |
| PS8-R14 | Mandatory component: "Domain Selector & Question Parser" | `seed_parser.py`, `domains.py`, UI select | E-L1: all 8 seeds parsed live (seed-parse call 3.2–13.5 s each). E-T2: `test_infers_domain_from_text`, `test_explicit_domain_hint_wins` PASSED. | **PASS** | — | — |
| PS8-R15 | "Variation Generation Engine (new scenario, use case, and/or methodology per variation)" | `generation_engine.py`, `prompt_builder.py`, `candidate_builder.py` | E-L1: 15 candidates generated across 7 domains. E-L3: 2 candidates. The strategy and method are recorded per variation. | **PASS** (component works); see R05 and F-1 for quality | Contamination F-1 | see F-1 |
| PS8-R16 | "Difficulty & Equivalence Validator" | `validators.validate_difficulty`, `validate_concept` (learning-objective preservation) | E-L1: live rejections "difficulty mismatch …" (shift run) and "learning objective changed: the seed is about derivative …" (×3 across mathematics, language and general knowledge). E-T2 tests PASSED. | **PARTIAL** | Runs live, but the difficulty input is the model's self-label (see R06). Accuracy is unmeasured. | see R06 (M) |
| PS8-R17 | "Duplicate / Near-Duplicate Detector" | `validators.validate_duplicate` (MiniLM cosine ≥0.86 or Jaccard ≥0.75; against this run and the bank); assessments: Jaccard ≥0.8 within the set | **E-L3, live UI:** variation 2 had "semantic similarity too high: 0.93 against the earlier variation in this run (threshold 0.86)" → **REJECT** (the near-duplicate was caught). E-T2: `test_verbatim_seed_copy_is_duplicate`, `test_detects_duplicate_of_earlier_variation`, `test_detects_duplicate_of_accepted_question`, `test_near_duplicates_are_rejected` (assessment) PASSED. | **PASS** | The assessment detector is lexical only (no embedding) | Use the same MiniLM check for assessments (S) |
| PS8-R18 | "Automated Answer Key Generator" | the generation prompt requires `answer_key`; `assessment.build_prompt` | E-L1/E-L2: keys were generated for all 9 + 4 delivered items | **PASS** (generation); correctness → R08b | — | — |
| PS8-R19 | "Bulk Export Module (CSV/JSON question-bank format)" | `routes_storage.export_bank` (`/export?fmt=json\|csv`); `routes_assessment.export_assessment`; UI Bank "Export" menu; Assessment "JSON"/"CSV" links | E-A3: `/export?fmt=json` 200 (count 22); `fmt=csv` 200, 22 rows, 20 columns; `fmt=xml` → 422. E-B: Bank Export menu → JSON 200 application/json (24 records); CSV 200 `text/csv`, `attachment; filename="question_bank.csv"`. E-L2: assessment export JSON 200 (`attachment; filename="asmt_799a90a2a3de.json"`); CSV 200, 4 rows, 11 columns including options and answer_check_status. E-T2: `test_bank_csv_export_neutralises_formulas`, `test_csv_export_neutralises_spreadsheet_formulas` PASSED. | **PASS** | The bank JSON export has no `Content-Disposition`, so it opens in a tab instead of downloading. The bank CSV has no `options` column, which is harmless now because the bank has no MCQs. There is no export of a `/generate` run or of the review queue. | Add a Content-Disposition to the JSON export (S) |
| PS8-R20a | "Low-Confidence Review Queue" (queue exists; approve/reject) | `routes_storage` `/review-queue`, `/approve`, `/reject`; `storage.resolve_review_item`; UI `Review.jsx` | E-A4, API: approve `q_c29757b94d` → in the bank (22→23), removed from the queue; reject `q_35faf690a7` → not in the bank, removed; unknown id → 404. E-B, UI: "Approve → bank" on `q_d26eb18a0b` → toast "Approved — … moved to the Question Bank", queue 59→58, nav badge Bank 23→24. "Reject" on `q_524a755fe9` → "Rejected — … removed from the queue", queue 58→57. No dialogs. E-T2: `test_review_items_are_queued`, `test_unverifiable_routes_to_review_never_reject` PASSED. | **PASS** | — | — |
| PS8-R20b | Low-confidence items from **every** PS8 flow reach the queue | Only `/jobs` and `/generate-and-verify` write REVIEW items | Code: `routes_ps8.generate` never calls the review queue; `assessment.py` never writes to `review_queue` (grep: only `assessments.json`). E-L2: 2 `unverifiable` assessment items, queue size unchanged (57 → 57). | **PARTIAL** | The official `/generate` and the assessment flow bypass the queue | Queue `unverifiable` assessment items and low-confidence `/generate` items (S–M) |

### 1b. API contract and non-functional requirements

| Requirement ID | Exact requirement (quote) | Implementation location | Test or demonstration evidence (command + observed result) | Status | Missing work | Recommended fix (effort) |
|---|---|---|---|---|---|---|
| PS8-R21 | `POST /api/v1/generate` Request `{ "seed_question", "domain", "count": 60 }` Response `{ "variations": [ { "question", "answer_key", "difficulty": 0.0 } ], "duplicate_rate": 0.0 }` | `routes_ps8.generate`, `schemas.GenerateResponse` / `GenerateVariation` | E-L1: 8 live 200 responses. Each has `variations[].question` (str), `.answer_key` (str), `.difficulty` (float, for example 0.55/0.25), and top-level `duplicate_rate` (float 0.0), plus additive fields. Count bounds enforced (E-A1). | **PASS** | The default `count` is 10 (the statement's example uses 60, which is only an example). Model down → 503 (R-F1). | — |
| PS8-R22 | `GET /api/v1/domains` | `routes_ps8.get_domains` | E-A1: 200, 7 domains with id, label, description and example_seed | **PASS** | — | — |
| PS8-R23 | `GET /api/v1/health` | `routes_health` | E-A1 (Ollama down): 200 `"status":"degraded"`, `ollama.reachable:false`, with detail. Live backend: 200 `"status":"ok"`, model_available true, embeddings MiniLM, corpus 150 entries. | **PASS** | — | — |
| PS8-R24 | "Third-Party Paid LLM APIs: Not allowed — local/open-weight generation only"; "the only hard restriction is no paid third-party APIs" | `config.ollama_model="qwen2.5-coder:7b"`, local MiniLM and NLI cross-encoder | E-P: all 34 live model calls went to local Ollama (`qwen2.5-coder:7b`) through my proxy. E-D: grep for openai/anthropic/groq/cohere/gemini/together in `backend/app`, `requirements.txt` and `frontend/src` → no hits. | **PASS** | — | — |
| PS8-R25 | "Generation Time Budget: < 5 minutes to generate 60 variations for one seed question" | `generation_concurrency` (default 1; README and compose use 4), regeneration rounds | **Not reproduced by me at 60** (the lock limit and battery rule this out). Indicative, battery: E-L1, 7 per-domain runs (count 2, regenerate off, concurrency 4) took **37–56 s each**: 14 candidates, 9 accepted, 307 s of wall time. **Owner A6 / [PRIOR A4, on AC, not reproduced]:** count 10 → 438 s, 6 accepted; count 20 → 876 s, 10 accepted; 60 estimated at 30–45 min. | **FAIL** (by cited measurement; my numbers are consistent) | About 6–9× over budget | See A4 §: over-generation, no-regeneration first pass, larger concurrency; the decode rate limits the gain (L) |
| PS8-R26 | "Duplicate Rate: Near-duplicate variations must be < 10% of output" | `compute_duplicate_rate` over **accepted** variations only | E-L1: `duplicate_rate` 0.0 in all 8 runs (n ≤ 2). **E-L3: 1 of 2 generated candidates was a 0.93 near-duplicate of the other; the job summary still reports `duplicate_rate: 0.0`**, because the metric is computed after the detector removed the duplicate. | **NOT VERIFIED** | Not measured at 60. The self-reported metric is ≈0 by construction (duplicates are filtered first), so it says nothing about generation diversity. The organiser scorer has not been run. | Also report `raw_near_duplicate_rate` over all generated candidates; measure at 60 with the organiser scorer (S + run) |
| PS8-R27 | Stage 3: "using only proprietary/self-built models" | Uses open-weight Qwen2.5-Coder 7B (not self-built) | E-P: model = `qwen2.5-coder:7b` | **NOT VERIFIED** (organiser ruling needed, A-1) | Conflicts with the "any model" wording on p.2 | Ask the organisers; document the rationale in the model card (S) |
| PS8-R28 | Stage 2 MVP: "at least 10–15 valid variations for one domain from a single seed question, with a basic /generate endpoint" | `/generate` | Not reproduced (count ≥ 15 is above my lock budget). [PRIOR A4, AC] count 20 → 10 accepted; count 10 → 6. | **NOT VERIFIED** (prior evidence: 10 accepted at count 20 meets the low end, not reproduced) | — | — |

### 1c. Judging rubric (how the requirements will be scored)

| Requirement ID | Exact requirement (quote) | Implementation location | Evidence | Status | Missing work | Recommended fix (effort) |
|---|---|---|---|---|---|---|
| PS8-R29 | "Distinctness / Duplicate Rate 30% — Automated near-duplicate scorer across the 60 variations" | duplicate validator | see R17, R26 | **NOT VERIFIED** | No 60-variation set; no organiser scorer | as R26 |
| PS8-R30 | "Difficulty-Equivalence Accuracy 30% — Agreement with human raters" | difficulty validator | see R06 | **NOT VERIFIED** | No rater study; the self-label is circular | as R06 |
| PS8-R31 | "Domain Coverage & Answer Key Correctness 25%" | domains + answer validation | 7 domains (R03); keys wrong 3/9 live on `/generate` (R08b) | **PARTIAL** | Answer correctness on non-coding domains | as R08b |
| PS8-R32 | "Engineering Quality 15% — Code quality, docs, API correctness, generation-time compliance" | — | 1224 + 76 tests pass; OpenAPI matches; generation time fails (R25) | **PARTIAL** | Generation time | as R25 |
| PS8-R33 | Expected outcome: "60 syntactically and semantically distinct variations from a single seed question" | — | see R04 | **FAIL** (not demonstrated) | — | as R04 |
| PS8-R34 | Expected outcome: "consistent preservation of learning objective and difficulty" | `validate_concept`, `validate_difficulty` | E-L1: 3 learning-objective drifts caught live and rejected. Accepted mathematics item drifted anyway (F-1: "derivative" survives as a keyword in a linked-list question). | **PARTIAL** | The keyword-based concept check lets a keyword-stuffed off-topic question through | Add a semantic check against the seed's *task*, not only the objective keywords (M) |

### 1d. Submission deliverables (p.4–5)

| Requirement ID | Exact requirement (quote) | Location | Evidence | Status | Missing work | Recommended fix (effort) |
|---|---|---|---|---|---|---|
| PS8-S1 | "Source code repository (Git) with a readable commit history" | git | `git log --oneline \| wc -l` → 11 readable commits. **But `git status` shows `backend/app/ps8/assessment.py`, `backend/app/api/routes_assessment.py` and `frontend/src/pages/Assessment.jsx` as untracked (`??`), along with about 35 modified tracked files.** `git ls-files` of these three files → 0. | **PARTIAL** | **The whole assessment-generation feature (and Tier 1) is not committed.** A submission from git as it stands would lack the assessment requirement. | Commit the integrated tree (S, lead only) |
| PS8-S2 | "README with exact setup and run instructions" | `README.md` | My backend start matches README l.82 (`AMYPO_GENERATION_CONCURRENCY=4 … uvicorn backend.app.main:app`), and it worked. I did not follow the full README from scratch. | **NOT VERIFIED** (partially followed) | A clean-machine walk-through | Owner A6/A5 |
| PS8-S3 | "Dockerfile / docker-compose.yml enabling one-command startup" | `Dockerfile`, `docker-compose.yml` | The files exist. A GET to A6's compose stack: `:8000/api/v1/health` → `"status":"ok"` (Ollama through host.docker.internal); `:5173` → 200. I did not run `docker compose up` (A6 owns it). | **NOT VERIFIED** by me | — | A6 |
| PS8-S4 | "OpenAPI spec (openapi.yaml) … documenting every endpoint" | `openapi.yaml` | `openapi_diff.txt`: live paths 29, yaml paths 29, no difference in either direction | **PASS** | — | — |
| PS8-S5 | "Architecture diagram (PNG or PDF)" | `docs/architecture.png`, `.pdf` | Opened the PNG. It shows the PS8 engine, structural validation, PS2, answer verification, the decision engine with PASS/REVIEW/REJECT, and the assessment generator. | **PASS** | — | — |
| PS8-S6 | "Model / technique card: approach used, training or configuration data, known limitations, resource footprint" | `docs/MODEL_CARD.md` | Sections present: §1 Approach, §3 Models and configuration, "Configuration data (no training data)", §5 Known limitations, §6 Resource footprint | **PASS** | It should cite F-1 and R08b once fixed or known | Update the limitations (S) |
| PS8-S7 | "Evaluation report generated by the provided evaluation harness" | — | README l.630: "harness not yet received". In-house reports exist (`docs/ps8_eval`, `docs/answer_eval`). | **NOT VERIFIED** (blocked on the organiser) | The organiser harness is needed | Run it on receipt (M) |
| PS8-S8 | "3–5 minute demo video showing the system working end-to-end" | — | `find` for mp4/mov/webm → none. README l.631: "❌ not recorded". `docs/DEMO_SCRIPT.md` exists. | **FAIL** | No video | Record it (S–M) |
| PS8-S9 | "One-page final summary of the approach" | `docs/SUMMARY.md` | 641 words, which fits one page | **PASS** | — | — |

### 1e. Data and resources the organiser provides (p.3), plus curriculum alignment

| Requirement ID | Exact requirement (quote) | Status | Note |
|---|---|---|---|
| PS8-D1 | "AMYPO will provide: seed questions across multiple domains, domain taxonomies and difficulty rubrics, a benchmark set … and an automated scorer for duplication rate and difficulty-equivalence" | **NOT VERIFIED** (not received per README) | The current difficulty model (labels and a heuristic) and the taxonomy are self-defined. When the organiser rubrics arrive, R06/R16 must be re-mapped to them. This is "curriculum alignment": there is no other curriculum requirement in the statement. |

### 1f. Audit items requested by the brief (not separate official clauses)

| ID | Item | Evidence | Status | Missing work / fix |
|---|---|---|---|---|
| A2-F1 | Failure: model down, on `/generate` | E-A2: `POST /generate` → **503** "No candidate could be generated. … Could not reach Ollama at http://127.0.0.1:1 … Start it with: ollama serve" in 0.14 s | **PASS** | — |
| A2-F2 | Failure: model down, on an assessment job | E-A2: job → `status:"failed"`, `error:"Local model unavailable: …"`, `shortfall` lists both slots, `assessment_id:null`, not saved (`GET /assessments` → `[]`) | **PASS** | — |
| A2-F3 | Failure: model down, on a generate-and-verify job and in the UI | E-A2: job → `status:"failed"`. E-B: the Generate page shows "Ollama is not ready (ConnectError …). Start it with `ollama serve` …", and the header says "2 issues" | **PASS** | — |
| A2-F4 | Failure: a slot that can't be filled (assessment) | E-T2: `test_slot_still_invalid_after_two_retries_is_a_shortfall`, `test_key_failing_on_every_attempt_is_excluded_with_a_shortfall_entry` PASSED. The UI renders `shortfall` (Vitest assessment suite PASSED). Not triggered live: the live run gave 4/4. | **PASS** (deterministic test) | — |
| A2-G1 | Regeneration (feedback-driven) | E-T2: `test_paraphrase_is_regenerated_into_an_accepted_variation`, `test_regeneration_is_capped_and_the_history_is_reported`, `test_rejected_variations_regenerate_together_in_one_round`, `test_regeneration_prompt_carries_ps8_and_ps2_feedback`, `test_invalid_slot_is_regenerated` PASSED. Not exercised live (I turned it off to bound the lock time). | **PASS** (deterministic) | Live regeneration costs 50–72% of model time [PRIOR A4] |
| A2-V1 | Input validation | E-A1: 10 invalid bodies → 422 with field-level messages | **PASS** | — |

---

## 2. Key findings (new or different from the earlier reports)

**F-1: cross-domain contamination through the bank-wide "avoid" list (new, high).**
- What happens:
  - `routes_ps8.generate` passes `storage.accepted_question_texts()`, which is **every** bank question in every domain, as `known_questions`.
  - `prompt_builder.py:103-111` puts the last 6 of them in an "ALREADY-GENERATED QUESTIONS" block.
  - The bank holds 24 questions, all variations of the linked-list seed.
- Evidence (E-P): every captured non-programming prompt contained linked-list questions in that block (`prompt_contamination_check.txt`). 3 of 13 non-programming responses became linked-list questions:
  - mathematics: 1 response, which **was accepted** with key "3";
  - language: both responses.
- Fix (S): filter the avoid list by domain/topic, or by embedding similarity to the seed.
- Impact: domain coverage, the correctness of answer keys, and the integrity of the live demo whenever the bank is single-domain.

**F-2: `/generate` answer keys are not checked for correctness (confirms and sharpens MVP §8.5).**
- 3 of 9 accepted live keys are wrong or nonsensical (two business arithmetic errors, plus the F-1 maths item). This is the official endpoint judges will call.
- The integrated `/jobs` path does verify coding keys (8/8 sandbox, live).

**F-3: the difficulty equivalence check is circular (new).**
- The candidate's difficulty is the model's own label. See R06.

**F-4: the reported `duplicate_rate` is computed after filtering (new nuance).**
- The live job reported 0.0 although 1 of 2 generations was a 0.93 near-duplicate. See R26.

**F-5: the assessment feature is untracked in git (new, deliverable risk).** See S1.

**Disagreements with the earlier sources:**
- MVP §2 8.7 "≥5 domains PASS": I rate R03 **PARTIAL**. All 7 domains are selectable and answer, but language gave 0/2 valid variations and mathematics gave an off-domain item live.
- MVP 8.13 "Answer-key generator PASS": this agrees for *generation*. But 8.5 should be **FAIL**, not PARTIAL, for the `/generate` path, given 3/9 wrong keys live.
- MVP 8.15 "review queue PASS": this agrees for the queue itself. But assessments and `/generate` never feed it (R20b PARTIAL).
- MVP 8.12 "duplicates PARTIAL": I rate it **NOT VERIFIED**. The metric cannot show a failure by construction (F-4).

---

## 3. Frontend capability check (live browser, Chrome through DevTools MCP, isolated context, vite :5802 → backend :8802)

| Capability | Page | Observed | Result |
|---|---|---|---|
| Seed + domain + count (1–60) + target difficulty + regeneration toggle | Generate | Seed textarea; 5 quick presets; "Domain classification" with 21 options; "Target difficulty" (Match seed / Easy / Medium / Hard / Expert); count spinbutton min 1 max 60; "Gate recovery" switch | present |
| Run results with PS8 checks, PS2 checks, answer verification, decision | Generate | E-L3: "PASS 1 · REVIEW 0 · REJECT 1 · AVG RELIABILITY 0.72"; per candidate "PS8 Structural checks 6/6 passed", "PS2 Grounding checks 6/6 passed", "Answer verification ✓ Verified · Passed 8/8 executed test inputs"; REJECT reason "semantic similarity too high: 0.93 …"; "Measured performance 179.9 s total · 0.67 candidates/min" (battery, indicative) | present |
| Model down is surfaced | Generate | Yellow banner "Ollama is not ready …"; header "2 issues" | present |
| Assessment: topic, subtopics, subject area, total, E/M/H %, 4 types, verify toggle | Assessment | All fields present. The "adds up to 100%" live total; "Generating 0 / 4 questions · 1 s" progress with "Cancel job" | present |
| Assessment results: summary, tags, answer check per question | Assessment | REQUESTED 4 / GENERATED 4 / VERIFIED 2 / FAILED CHECK 0 / UNVERIFIABLE 2; per-difficulty and per-type counts; per question Topic/Subtopic/Difficulty/Type/Domain and "Answer check: Verified/Unverifiable" with method and reason; the key in a collapsible section | present |
| Assessment export JSON/CSV | Assessment | "JSON" and "CSV" links in the summary and in "Previous assessments". Both return 200 with attachment headers (E-L2) | present |
| Question Bank with filters + export | Question Bank | Filters for domain, difficulty, strategy, method, validation status and decision; paged table; Export menu → "JSON — full records" (200) and "CSV — spreadsheet" (200, attachment) | present |
| Review Queue approve/reject | Review Queue | "Approve → bank" / "Reject" per item, with the PS2 reliability and review reason; both actions worked with toasts, no dialogs (E-B) | present |
| Reports | Reports | PASS 21 / REVIEW 63 / REJECT 0 of 84 stored reports; run/time/domain/difficulty filters; search | present |

**Frontend capability gaps (as a judge would see them):**
1. **`duplicate_rate` is not shown anywhere in the navigable UI.** The Generate run summary has no duplicate rate. `Dashboard.jsx` references it but is **not routed** (it is not imported in `App.jsx`). This is the top-weighted rubric metric (30%).
2. The official PS8 `/generate` contract (variations + `duplicate_rate`) is not exposed in the UI. The UI always runs `/jobs` (generate-and-verify), so a judge cannot see the "raw PS8 module" output.
3. There is no export of a generation run's variations. Only the accepted bank, or a saved assessment, can be exported. REVIEW items can't be exported.
4. Quick presets cover 5 of the 7 domains (Health and General Knowledge are only in the select).
5. Assessments have no duplicate or diversity indicator, and their difficulty labels are not validated against the content (R06).
6. Generating 60 variations from the UI is allowed. Above 15, the UI warns that the run is long, but the run takes 30–45 min (R25).
7. Unverifiable assessment answer keys are labelled honestly but cannot be sent to the Review Queue from the UI.

---

## 4. Quantity and performance requirements: measured versus required

| Requirement | Required | Measured by me (battery, indicative only) | Cited (not reproduced by me) | Verdict |
|---|---|---|---|---|
| Variations per seed | up to 60 valid, non-duplicate | Cap enforced: 61 → 422, UI max 60. Per-domain count 2 runs: 9 accepted of 14 requested (64%), regenerate off | README [PRIOR]: 46/60 accepted in 30.3 min; A4 (AC): 6/10, 10/20 | FAIL (60 never reached) |
| Time for 60 | < 5 min | Count 2 per request: 37–56 s wall, concurrency 4. 8 requests: 15 candidates, 9 accepted in 328.5 s total. A naive linear extrapolation to 60 accepted is ≈ 36 min **(battery, indicative only; not a valid benchmark)** | A4 on AC: count 10 = 438 s; count 20 = 876 s; 60 ≈ 30–45 min [ESTIMATE]. A6 owns the current benchmark. | FAIL |
| Near-duplicate rate | < 10% | Product metric 0.0 (n ≤ 2, post-filter). Raw within-run near-duplicates in the UI job: 1/2 | A3 [PRIOR]: assessments 3/30 = 10% judged near-duplicate | NOT VERIFIED |
| Domains | ≥ 5 | 7 listed; 6 of 7 produced ≥1 accepted live; language 0/2 | — | PASS on count; quality PARTIAL |
| Answer key | every variation | 9/9 present; 3/9 wrong (`/generate`); assessment 4/4 present, 2 verified, 2 unverifiable | A3 [PRIOR]: about 80% correct | presence PASS / correctness FAIL |
| Assessment size | "total number of questions" (no number given) | total 1–60 enforced; 4/4 delivered in 81.9 s total (battery; `timings_ms.total_ms`), 4 model calls for generation, 0 regenerations | A4 (AC): 8 questions in 85 s | PASS (functional) |
| Stage 2 baseline | 10–15 valid from one seed | not run | A4: 10 accepted from count 20 | NOT VERIFIED |

---

## 5. How PS2 shows up inside the PS8 flows, and the dependencies

- **Generate page (`/jobs`):** every candidate shows a PS2 "Grounding checks" panel (claims, source grounding, contradictions, hallucination signals, reliability score, flagged spans).
  - The decision (PASS/REVIEW/REJECT) combines the PS8 structural pass, PS2 reliability ≥ 0.70 and answer verification. Live: PASS at 0.75 "trustworthy"; REJECT at 0.69 "unverifiable", plus a structural duplicate failure.
  - The answer-key status is shown separately ("Answer verification ✓ Verified, 8/8").
- **Review Queue:** each item shows the "PS2 reliability score" and a review reason. For example: "REVIEW: reliability 0.68 sits between the review floor 0.45 and the pass threshold 0.70".
- **Assessment:** PS2 is the answer checker for *descriptive* items. Live: "PS2 verdict unverifiable (reliability 0.67): 0 of 3 checkable claims were grounded in the local reference corpus".
- **Official `/generate`:** no PS2 at all, by design (docstring: "It does NOT run PS2 verification").

**Dependencies of PS8 requirements on PS2 behaving correctly:**
- R20 (review queue):
  - REVIEW routing in the integrated flow is driven by the PS2 reliability band (0.45–0.70) and by "unverifiable" verdicts.
  - A miscalibrated PS2 sends too much to review (stored reports: 63/84 = 75% REVIEW) or lets wrong items PASS.
- R13 (assessment answer keys, descriptive):
  - Correctness labelling depends entirely on PS2 corpus grounding.
  - The local corpus has 150 entries, so "unverifiable" dominates.
- R08b (correct answer keys) in the integrated path:
  - PASS requires answer OK. Coding uses the sandbox, which is independent of PS2.
  - For prose answers, PS2 "trustworthy" with no grounded claims would not prove correctness. The assessment code explicitly downgrades that case to unverifiable, which is good.
- PS8 R04–R07, R17, R19, R21–R25 do **not** depend on PS2.

---

## 6. Ambiguous requirements that need an organiser ruling

- **A-1. "using only proprietary/self-built models" (Stage 3, p.4) versus "Any programming language / any model — the only hard restriction is no paid third-party APIs" (p.2) and "local/open-weight generation only" (p.3).** Does an off-the-shelf open-weight Qwen2.5-Coder 7B qualify?
- **A-2. "up to 60 variations"** with `count: 60`. Must `count` mean *accepted* variations (60 valid delivered), or *attempted* candidates? The product treats it as attempted, so it delivers fewer than `count`.
- **A-3. "or other supported formats"** (assessment question types). Are the four implemented types sufficient, or are true/false and numerical expected?
- **A-4. "difficulty": 0.0 (a float)** versus the Easy/Medium/Hard labels used for assessments. What scale does the organiser's difficulty-equivalence scorer expect (0–1)? How should "Expert" (offered by the product) map?
- **A-5. "Near-duplicate variations must be < 10% of output".** Is this measured on the delivered set only (post-filter, as the product reports) or on everything generated? And which similarity measure and threshold does the organiser scorer use?
- **A-6. "Low-Confidence Review Queue".** Must assessment questions with an unverifiable key also be queued?
- **A-7. Organiser data (seed set, taxonomies, difficulty rubrics, scorer, harness) has not been received.** S7 (evaluation report) and the rubric items R29/R30 cannot be satisfied until it is.

---

## 7. Top 10 gaps, ranked by official-requirement importance

1. **R25 generation time:** 60 in < 5 min is FAIL (about 6–9× over; A4, AC). Hard NFR, plus engineering-quality marks.
2. **R04/R33 60 valid variations not demonstrated** (prior best 46/60; count means attempts).
3. **R08b answer-key correctness on `/generate`:** 3/9 wrong live (business arithmetic, off-domain maths). A hard requirement and 25% of the rubric.
4. **F-1 cross-domain contamination:** the bank-wide avoid list injects linked-list questions into maths and language prompts, producing an accepted off-domain item. An S fix with high demo risk.
5. **R26/R29 duplicate rate unmeasurable as reported:** the metric is computed after filtering, never at 60, never with the organiser scorer. 30% of the rubric.
6. **R06/R16/R30 circular difficulty check:** it uses the model's self-label, with no rater agreement. 30% of the rubric.
7. **S1 assessment feature untracked in git:** `assessment.py`, `routes_assessment.py` and `Assessment.jsx` are `??`. Submission completeness.
8. **S8 no demo video;** S7 has no organiser-harness report (blocked).
9. **R03 per-domain quality:** language 0/2 valid live; R07 difficulty shift not honoured (0/1).
10. **R20b and UI gaps:** low-confidence assessment and `/generate` items bypass the review queue; `duplicate_rate` is not visible in any routed page (the Dashboard is orphaned).

---

## 8. Process and side-effect log

| Process | PID | Started | Stopped (verified) |
|---|---|---|---|
| uvicorn :8802, Ollama → :1 (model-down phase) | 68241 | yes | killed after checking the command line contained `port 8802` → "stopped 68241" |
| vite :5802 (first attempt; config resolution error) | 73887 | yes | killed (command line contained `vite.a2`) |
| vite :5802 (temp config `<evidence-archive>/A2/vite.a2.config.mjs`, cacheDir in scratch, `node_modules` symlink in scratch, removed afterwards) | 78485 | yes | stopped (Appendix C) |
| recording proxy :11802 → :11434 | 83763 | yes | stopped (Appendix C) |
| uvicorn :8802 live (`AMYPO_GENERATION_CONCURRENCY=4`, `AMYPO_OLLAMA_HOST=http://127.0.0.1:11802`) | 83823 | yes | stopped (Appendix C) |
| live_generate.py | 93950 | yes | exited normally |
| pytest full suite | 65784 | yes | exited normally |

- **Browser:** I used the Chrome DevTools MCP with my own isolated context `a2audit` (page 8).
- **Claude-in-Chrome failure:** I first tried Claude-in-Chrome, but it could not reach 127.0.0.1 (error page). I closed the tab I had created (1457371905) and left the pre-existing tab 1457371904 untouched.
- **Data writes:** only to `<worktree-a2>/data`:
  - 2 approvals and 2 rejections, through the API and through the UI;
  - 1 assessment saved;
  - 1 failed and 1 completed `/jobs` run with `persist:true`, which added 1 PASS to the bank and reports;
  - audit events.

  The checksums before (`data_sha_before.txt`) and after (Appendix C) differ as expected.

---

## Appendix A: scripts (in `<evidence-archive>/A2/`)

- `pdftext.swift`, `pdfrender.swift`: extract the PDF text and render the pages (no poppler on the machine).
- `probe_deterministic.py <base> {contract|modeldown|storage|review} <out.json>`: the deterministic API probes.
- `live_generate.py <out.json>`: the live per-domain `/generate` probe. **Run only under the lock.**
- `ollama_proxy.py` (a copy of A4's recording proxy): logs every Ollama request and response to `ollama_calls.jsonl`.
- `vite.a2.config.mjs`, `vitest.a2.config.mjs`: temporary configs. `frontend/vite.config.js` was not edited.

## Appendix B: raw outputs (in `<evidence-archive>/A2/`)

- **PDF:** `ps8_pdf_text.txt`, `ps8_page1..5.png`.
- **Tests:** `pytest_full.txt`, `pytest_full_time.txt`, `pytest_ps8_targeted.txt`, `vitest_run.txt`.
- **API probes:** `out_contract.{txt,json}`, `out_modeldown.{txt,json}`, `out_storage.{txt,json}`, `out_review.{txt,json}`.
- **Live outputs:**
  - `live_generate.{txt}`, `live_generate_out.json`;
  - `live_assessment_asmt_799a90a2a3de.json`, `live_assessment_export.{csv,json}`;
  - `live_ui_job_job_5f2659feccc2.json`;
  - `ollama_calls.jsonl`, `prompt_contamination_check.txt`.
- **Deliverables and power:** `deliverables_check.txt`, `openapi_diff.txt`, `power_at_live.txt`.
- **Lock and server logs:** `lock_acquired.txt`, `lock_released.txt`, `uvicorn_*.log`, `vite.log`, `proxy.log`.

**Live `/generate` summary (`live_generate.txt`, battery, indicative only):**
```
programming        st=200 56.0s accepted=2/2 dup=0.0 seed_diff=medium labels=[medium, medium]
mathematics        st=200 45.4s accepted=1/2 dup=0.0 seed_diff=easy   rejected: learning objective changed (derivative)
science            st=200 41.4s accepted=1/2 dup=0.0 seed_diff=medium rejected: 0.85 similarity = paraphrase (max 0.80)
business           st=200 43.1s accepted=2/2 dup=0.0 seed_diff=easy
language           st=200 41.6s accepted=0/2 dup=0.0 seed_diff=easy   rejected: missing answer key; learning objective changed (predicate)
health             st=200 42.6s accepted=2/2 dup=0.0 seed_diff=medium
general_knowledge  st=200 37.3s accepted=1/2 dup=0.0 seed_diff=easy   rejected: learning objective changed (river, paris)
mathematics shift=hard st=200 21.1s accepted=0/1 rejected: difficulty mismatch easy(0.25) vs hard(0.85)
```

## Appendix C: shutdown verification

Command: for each of my PID files, check that the command line matches (`port 8802`, `ollama_proxy.py`, `vite.a2.config`), then `kill`. Then:

```
killed uvicorn_live 83823 / killed proxy 83763 / killed vite 78485
uvicorn_live 83823 stopped
proxy 83763 stopped
vite 78485 stopped
uvicorn_deadollama 68241 stopped
live_generate 93950 stopped
ports 8802/5802/11802 free      (lsof -sTCP:LISTEN found no listener)
no pytest/vitest left
```

- **Ollama lock:** released at 2026-12-19T19:29:46Z (`lock_released.txt`). The lock directory now exists again, but its owner is A6 ("A6 2026-12-19T19:30:37Z E2E browser …"), not mine.
- **Browser:** my DevTools page 8 (context `a2audit`) was closed. A6's page 10 (context `a6`) and the default about:blank page 7 were left untouched.
- **Data:** checksums after are in `data_sha_after.txt`; before are in `data_sha_before.txt`. Bank 22 → 25 (2 approvals + 1 live PASS), review queue 61 → 57 (2 approvals + 2 rejections), and 1 assessment was saved (`assessments.json`).
- **Scratch files:** the scratch `node_modules` symlink was removed.
- **Repository:** no git command that changes refs or the index was run. No product code was changed. Nothing was written outside `<worktree-a2>/data` and `<evidence-archive>/A2/`.
- **Shell incident (harmless):** while I was finalising this appendix, an unquoted heredoc made the shell try to execute backtick-quoted words. Every attempt failed with "command not found", "not enough arguments" for a bare `kill`, or "permission denied" on a directory. Nothing was executed, and the only effect was blank text here, which has been repaired.
