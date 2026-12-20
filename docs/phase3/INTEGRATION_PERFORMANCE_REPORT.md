# P3-A6: PS2 + PS8 integration and performance

Agent P3-A6. Worktree `<worktree-a6>` (the demo candidate plus Tier 1). Evidence is in `<evidence-archive>/A6/raw/`, where
`S` is the session scratchpad. Line numbers refer to the worktree. **Status: written incrementally; sections marked
PENDING are not yet measured.**

---

## 1. Architecture assessment

### 1.1 The three entry points that generate content

| Path | Endpoint / UI | Generation | PS8 structural | PS2 | Answer verification | Decision | Persisted to |
|---|---|---|---|---|---|---|---|
| **Integrated pipeline** | `POST /jobs` (the Generate page), `POST /generate-and-verify` | `pipeline.run_pipeline`, **sequential, one variation at a time** (`pipeline.py:176-406`) | `_evaluate` → `validate_candidate` (`pipeline.py:85-92`) | `ps2_engine.verify_candidate` on **every** candidate (`pipeline.py:95-98`) | `answer_validator.validate_answer` when PS8 passed and PS2 is not fabricated/misleading (`pipeline.py:101-111`) | `decision_engine.decide` (`pipeline.py:113`), with REJECT→REVIEW at the regeneration cap (`pipeline.py:362-372`) | bank (PASS), review queue (REVIEW), validation report (all) (`pipeline.py:427-519`) |
| **PS8-only contract** | `POST /generate` | `generation_engine.generate_batch`, waves of `generation_concurrency` (`routes_ps8.py:96-103`) | yes (`routes_ps8.py:124-132`) | **no** (by design, docstring `routes_ps8.py:72-75`) | **no** | none (kept / rejected only) | **nothing** except one audit event (`routes_ps8.py:236-247`) |
| **Assessment** | `POST /assessments/jobs` (Assessment page) | `assessment.generate_assessment`, `ThreadPoolExecutor(generation_concurrency)` (`assessment.py:672-674`) | its own deterministic `validate_item` (`assessment.py:371`), not PS8 `validate_candidate` | **only for descriptive** answer keys (`assessment.py:503-517`) | per type: MCQ/FIB independent solver call (`assessment.py:433-481`), coding sandbox + independent reference via `validate_answer(..., reliability=None)` (`assessment.py:486-500`), descriptive PS2 verdict | none: a `failed` key is regenerated, then dropped to `shortfall`; `unverifiable` is delivered labelled (`assessment.py:614-623`) | `assessments.json` only (not bank, not review queue, not validation reports) (`assessment.py:724-725`) |
| **PS2 standalone** | `POST /verify` (PS2 Verifier page) | n/a | n/a | `ps2_engine.verify_text(response_text, question=…, answer_text=response_text)` (`routes_ps2.py:26-31`) | n/a | n/a | audit event only |

Human review: `POST /review-queue/{id}/approve|reject` → `storage.resolve_review_item` (`core/storage.py:118-151`). Approve
copies the whole queued record into the bank and **overwrites `decision` with `PASS`** and `validation_status` with
"approved by human reviewer" (`storage.py:139-144`); the validation report keeps the machine decision (REVIEW).

### 1.2 Data-flow diagram (real implementation)

```mermaid
flowchart TD
  subgraph UI["React UI (nginx :5173)"]
    G[Generate page] -->|POST /jobs| J
    A[Assessment page] -->|POST /assessments/jobs| AJ
    V[PS2 Verifier page] -->|POST /verify| VER
    R[Review Queue page] -->|approve / reject| RV
    B[Question Bank page] -->|GET /questions, /export| EXP
    RP[Reports page] -->|GET /validation-reports| REP
  end

  J[jobs.JobManager thread<br/>jobs.py:208-228] --> P
  GAV[POST /generate-and-verify<br/>routes_pipeline.py:57] --> P
  P[pipeline.run_pipeline<br/>sequential per variation] --> SP[seed_parser.parse_seed<br/>LLM, heuristic fallback]
  SP --> PLAN[variation_planner]
  PLAN --> GEN[generation_engine.generate_one<br/>Ollama qwen2.5-coder:7b]
  GEN --> EV{{_evaluate pipeline.py:55}}
  EV --> S8[PS8 validate_candidate<br/>MiniLM duplicate / concept / difficulty]
  EV --> PS2[ps2_engine.verify_candidate<br/>claims → corpus MiniLM+NLI → contradictions → score]
  EV -->|PS8 passed and PS2 not fabricated/misleading| AV[answer_validator.validate_answer<br/>premise check → python/sql/math in Docker sandbox amypo-sandbox:3<br/>with independent LLM reference; explanations → PS2 evidence]
  S8 & PS2 & AV --> DEC[decision_engine.decide]
  DEC -->|REJECT and attempts ≤ 2| REGEN[regenerate_one / repair_answer<br/>with PS8+PS2+answer feedback] --> EV
  DEC -->|REJECT at cap| REVIEWQ
  DEC -->|PASS| BANK[(question_bank.json)]
  DEC -->|REVIEW| REVIEWQ[(review_queue.json)]
  DEC --> REPORTS[(validation_report.json<br/>cap 200)]
  RV -->|approve: decision:=PASS| BANK
  RV -->|reject| RESOLVED[(review_queue.resolved)]
  BANK --> EXP[/export json|csv/]
  REPORTS --> REP

  PS8ONLY[POST /generate<br/>routes_ps8.py:71] --> GENB[generate_batch waves] --> S8B[PS8 validate_candidate] --> RESP[response only, nothing persisted]

  AJ[AssessmentJobs thread] --> GA[generate_assessment<br/>thread pool]
  GA --> VI[validate_item: format, MCQ key, dedupe]
  VI --> CK{check_answer by type}
  CK -->|mcq / fill_in_blank| SOLVER[independent LLM solver call]
  CK -->|coding| AV2[answer_validator.validate_answer<br/>reliability=None]
  CK -->|descriptive| PS2B[ps2_engine.verify_candidate]
  CK -->|failed| GA
  CK -->|verified / unverifiable| ASTORE[(assessments.json)]
  ASTORE --> AEXP[/assessments/id/export json|csv/]

  VER --> PS2C[ps2_engine.verify_text<br/>no domain, no question/answer split]
```

---

## 2. Integration requirement checklist

Totals: **PASS 3 · PARTIAL 6 · FAIL 0 · NOT VERIFIED 0** (on the current main code; with the proposed fixes in §7, rows 2.6
and 2.7 move to PASS for the bank path, while their assessment-path halves stay PARTIAL and belong to A4).

New contract tests: `backend/tests/test_ps2_ps8_integration_contract.py` (12 tests; before the fixes 10 pass and 2 fail,
see `raw/contract_tests_prefix.txt`; after the fixes 12/12 pass, see `raw/related_tests_postfix.txt`).

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 2.1 | Every generated answer that needs verification reaches the verification engines | **PARTIAL** | Pipeline (`/jobs`, `/generate-and-verify`): PS2 runs on **every** candidate (`pipeline.py:95-98`); answer verification runs whenever PS8 passed and PS2 is not fabricated or misleading (`pipeline.py:101-111`), otherwise the candidate is REJECT anyway. Live: job `job_c49f5f934969`, 3/3 candidates carry `reliability_verification` and `answer_validation` (`raw/e2e_lead_job.json`). **Gaps:** (a) the **assessment path** sends only *descriptive* keys to PS2; MCQ, fill-in-the-blank and coding question text never pass through PS2 hallucination or contradiction detection (`assessment.py:530-551`); MCQ/FIB keys are checked only by the same local model answering independently. (b) `POST /generate` runs no PS2 and no answer check, **by design** (PS8 contract, `routes_ps8.py:72-75`), and it persists nothing, so it cannot leak into the bank (test `test_ps8_only_generate_never_writes_bank_or_review`). (c) `AMYPO_ANSWER_VERIFICATION_ENABLED=false` makes `verify_answers` False, and a PASS then carries no answer check (`decide` treats `None`/`SKIPPED` as no effect, `decision_engine.py:56-57`; pinned by `test_answer_status_skipped_does_not_block_a_pass_documented_gap`). It is a configuration switch, off by default. Human approval adds no verification (it is not supposed to). |
| 2.2 | Results attached to the right question/answer with consistent IDs | **PASS** | One `candidate.id` (`q_<uuid10>`, `candidate_builder.py:304`) is used for the job result, the report `candidate_id`, the review item, the bank entry and both exports; `job_id` is stamped on the report, review item and bank entry (`pipeline.py:446,499`). Test `test_ids_are_consistent_across_job_report_review_bank_and_export`. Live on the lead stack after the E2E run: bank 26/26 ids unique, 26/26 bank ids and 62/62 review ids have a report (`raw/lead_stores_after_e2e.txt`); `q_c882d59f33` has the same id in the job, review item, report (`job_id=job_c49f5f934969`), bank entry and CSV export. Assessment questions are `q1..qN` inside their `assessment_id` and carry their check inline, so there is nothing to mis-join. |
| 2.3 | A failed verification never silently becomes PASS | **PASS** | Exhaustive check of `decide()` over 3 structural × 41 PS2 × 17 answer/premise states = 2,091 combinations: every PASS has PS8 passed, PS2 not fabricated/misleading/unverifiable, score ≥ 0.70, hallucination ≤ 0.35, answer not FAIL/UNVERIFIABLE, premise not FALSE/UNVERIFIABLE (`test_decide_never_passes_a_failed_or_unconfirmed_gate`). Through the real loop, an answer that keeps failing ends as REVIEW at the cap, or REJECT with regeneration off, and never in the bank (`test_persistently_failing_answer_is_never_passed[*]`); a false premise is regenerated and never passed. The cap rule turns REJECT into REVIEW, never PASS (`pipeline.py:362-372`). Assessments never deliver a `failed` key (`assessment.py:617-623`). The only way a non-verified item reaches the bank is **human approval**, which is labelled (see 2.6/2.7). |
| 2.4 | Unverifiable results labelled honestly end to end and in the UI | **PARTIAL** | Backend: UNVERIFIABLE → REVIEW with the reason (`decision_engine.py:63-69`); sandbox down → warning + UNVERIFIABLE (§4). UI: the Generate page shows the answer gate and reason; the Assessment page shows "Answer unverifiable" plus the reason per question (live DOM, §3). **Gaps (main code):** (a) the Review Queue card had **no answer-verification panel**; the UNVERIFIABLE reason appeared only as the 2nd bullet under a first bullet that begins "PASS: structural validation passed…" (live DOM on `q_c29757b94d`, §3). (b) After approval the Bank row shows **PASS · 0.75 trustworthy · Approved By Reviewer**, with no trace that the answer disagreed with the independent reference on 7 of 8 inputs. (c) PS2 labels coding candidates **trustworthy 0.75** when no groundable claim exists (30/30 sampled records, `raw/pipeline_trustworthy_support.txt`), and the UI shows "Source grounding passed: 0 of 5 checked claims grounded". Fixed in my worktree for (a) and (b) (§7, `fix_review_bank_answer_status_ui.diff`, verified in a real browser on :5806); (c) is A3's area. |
| 2.5 | Assessment answer keys checked independently where required | **PARTIAL** | MCQ and FIB: a separate model call that is **not shown the key** (`assessment.py:433-481`): independent of the key, but the same model and weights. Coding: sandbox execution against an independently written reference (`assessment.py:486-500`). Descriptive: PS2 verdict, `trustworthy` and ≥ 1 corpus-supported statement → verified (`assessment.py:503-517`). Live: `asmt_2b38bae3de1e` → verified 1 (MCQ), unverifiable 3 (FIB synonym; coding "disagree on 4 of 4 inputs"; descriptive "0 of 3 claims grounded"), failed 0 (`raw/e2e_lead_assessment.json`). **Gap:** an *unverifiable* key (including a coding key that disagreed with the reference on every input) is **delivered in the set** with no review queue, while the same result in the pipeline goes to human review. |
| 2.6 | Review and approval keep the verification history | **PARTIAL** | Approval copies the whole queued record: `answer_validation`, `regeneration_history`, `review_reasons`, `flagged_spans`, `evidence`, `verdict`, scores, `job_id` (`test_approval_keeps_the_verification_history`; live `q_c882d59f33`: answer UNVERIFIABLE, history `['repair answer','repair answer']`, 2 reasons, note kept). **But** `decision` is overwritten with `PASS` (`storage.py:140`), so the machine decision survives only implicitly (via `review_decision`); and the validation report, which the Reports page reads, still says REVIEW with no human decision (live Reports DOM, §3). |
| 2.7 | Exports keep metadata and verification status | **PARTIAL** | Bank JSON export: the full record (answer status, history, reasons). **Bank CSV (main): no answer-verification column at all**; a human-approved UNVERIFIABLE answer exports as `decision=PASS, verdict=trustworthy` (`raw/lead_bank_export.csv`, row `q_c29757b94d`). Fixed in my worktree: appended `answer_status, answer_method, machine_decision, review_decision, review_note, reviewed_at, job_id, subject_area` (`fix_bank_export_provenance.diff`; live on the data copy: `q_c29757b94d → decision PASS, machine_decision REVIEW, answer_status UNVERIFIABLE`, `raw/fixed_bank_export.csv`). Assessment CSV carries `answer_check_status` but not its `method` or `reason` (A4's area); the JSON export has all of it. |
| 2.8 | PS2 and PS8 use consistent schemas and APIs | **PASS** (with notes) | One shared schema module (`schemas.py`): `ReliabilityVerification` is returned unchanged by the pipeline and embedded in reports; `/verify`'s `VerifyResponse` is a superset of the PS2 contract. Notes: the assessment path has its own `AnswerCheck` vocabulary (`verified/failed/unverifiable/not_checked`) beside the pipeline's `AnswerValidation` (`PASS/FAIL/UNVERIFIABLE/SKIPPED`); `/generate` returns `GenerateVariation` without PS2 fields (by contract). |
| 2.9 | No duplicate or conflicting verification engines or thresholds | **PARTIAL** | One PS2 engine and one answer validator are shared by all paths, with no second implementation. **But the callers apply them differently:** (a) `/verify` vs the pipeline: the same 30 generated question+answer pairs scored through `verify_candidate` (pipeline) and through `/verify` with the text pasted (as the PS2 Verifier page sends it) gave **different verdicts in 30/30** (pipeline `trustworthy 0.75`, /verify `unverifiable 0.51-0.70`); with the question passed separately they differed in 3/30 (`raw/verify_vs_pipeline.txt`). The cause is that `verify_candidate` passes `question_end`, `domain` and `code_answer`, while `/verify` passes none of them. (b) Thresholds: an explanation answer PASSes in the pipeline when PS2 is ≥ 0.70 and not unverifiable, and every answer claim is corpus-supported (`validator.py:1453-1478`); the assessment calls the same answer "verified" only at PS2 verdict `trustworthy` (≥ 0.75) with ≥ 1 supported statement. (c) A question type such as MCQ is checked by answer grounding in the pipeline and by an LLM solver in the assessment. |

---

## 3. End-to-end results (real browser, lead Compose stack :5173/:8000, data copy)

Browser: a Chrome DevTools page in an isolated context (`a6`). The Claude-in-Chrome extension could not reach 127.0.0.1 or
localhost from its browser ("ended without loading a page"), so its tab was closed and the DevTools browser was used.
Screenshots could not be saved outside the workspace roots, so the evidence is DOM text read back from the page plus API
reads. Power during the E2E: **battery**, so the timings in this section are functional observations, **not benchmarks**.
Ollama lock held from 19:30:37Z to 19:36:32Z.

| Step | What I did (UI) | Observed | Result |
|---|---|---|---|
| Generate → Verify | Generate page, seed "Write a function that checks whether a string of brackets is balanced using a stack.", Data Structures, count 3, regeneration on | `job_c49f5f934969` completed in 288.5 s: 0 PASS / 3 REVIEW / 0 REJECT, 6 regenerations. Each card shows PS8 checks, PS2 verdict, the premise panel and the answer panel. `q_c882d59f33`: PS8 passed, PS2 trustworthy 0.75, answer UNVERIFIABLE ("only 1 usable test input(s)…") → REVIEW; the other two failed PS8 on every attempt → REVIEW at the cap, answer "Not checked: the question failed validation" | PASS (honest; no PASS without an answer check) |
| Review (main code) | Review Queue, item `q_c29757b94d` (answer disagreed with the independent reference on 7 of 8 inputs) | Card shows the PS2 score bar "0.750", "PS2 verdict: TRUSTWORTHY" and reasons `["PASS: structural validation passed…", "REVIEW: … answer could not be verified (… disagree on 7 of 8 inputs …)"]`; `hasAnswerPanel: false` | PARTIAL (defect D1) |
| Approve → Bank | Approved `q_c29757b94d`, and `q_c882d59f33` with a note | Toast "Approved — … moved to the Question Bank". Bank row: `0.75 trustworthy · PASS · Approved By Reviewer`, with no answer status | PARTIAL (defect D1) |
| Bank exports | `/export?fmt=csv` and `fmt=json` via :5173 | CSV row `q_c29757b94d`: `decision=PASS, validation_status=approved by human reviewer, verdict=trustworthy`, with no answer column. JSON: `answer_validation.status=UNVERIFIABLE` and the failure reason, 2 history entries | CSV PARTIAL (defect D2); JSON PASS |
| Reports | Reports page | 89 stored reports (22 PASS / 67 REVIEW). `q_c882d59f33` is listed with `job_c49f5f934969`, as REVIEW, with full gates and history; no indication that a human approved it | PARTIAL (defect D3) |
| Assessment | Assessment page: "Hash tables", subtopics "collisions, load factor", 4 questions, MCQ + FIB + coding + descriptive, verify on | `asmt_2b38bae3de1e`: 4/4 generated, tags correct (topic/subtopic/difficulty/type/domain); checks: MCQ verified (independent solver), FIB unverifiable (synonym), coding unverifiable ("disagree on 4 of 4 inputs"), descriptive unverifiable (PS2 0 of 3 claims grounded). The UI labels each one with its reason and method. CSV has `answer_check_status` per row | PASS for labelling; PARTIAL for routing (D4) |
| Fixed UI (my worktree, :5806 → :8806 on a copy of the lead data) | Bank and Review Queue | Bank rows `q_c882d59f33` and `q_c29757b94d`: "Approved By Reviewer · **answer unverifiable**"; `q_3b1706c495`: "answer skipped". The Review Queue shows an ANSWER panel on all 62 cards (`SKIPPED` 2, `not_checked` 60 legacy). The CSV export carries `machine_decision=REVIEW, answer_status=UNVERIFIABLE` | fixes verified |

Lead-stack state after the E2E (API): bank 26 (2 approved-UNVERIFIABLE), review 62, reports 89; all ids consistent
(`raw/lead_stores_after_e2e.txt`).

## 4. Failure-path results

All failure tests ran on my own backend (:8806, worktree code, worktree `data/`) so the lead stack was never degraded. Model
down and timeout made **no** Ollama calls.

| Failure | How simulated | Endpoint | Observed | Verdict |
|---|---|---|---|---|
| Model down | `AMYPO_OLLAMA_HOST=http://127.0.0.1:59999` (closed port) | `/generate` | HTTP 503 in 0.07 s: "No candidate could be generated. … Could not reach Ollama … Start it with: ollama serve" | PASS |
| | | `/generate-and-verify` | HTTP 503 in 0.02 s, same message | PASS |
| | | `/jobs` | `status=failed`, error recorded, 0 results, **but `current_stage="complete"`** (`raw/md_job.json`) | PARTIAL → fixed (D5) |
| | | `/assessments/jobs` (MCQ+coding, 4) | `status=failed`, `error="Local model unavailable…"`, all 4 slots in `shortfall` with the reason; partial result kept | PASS |
| | | `/verify` | HTTP 200 in 2.9 s, verdict computed (PS2 needs no LLM); health says `degraded` | PASS |
| Model timeout | hanging TCP server on :59998 (accepts, never answers), `AMYPO_OLLAMA_TIMEOUT_S=5` | `/generate-and-verify` | HTTP 503 after 11.9 s ("ReadTimeout: timed out"); bounded | PASS (message says "Could not reach" for a timeout; cosmetic) |
| | | `/generate` | HTTP 503 after 10.0 s | PASS |
| | | `/assessments/jobs` (4) | `failed` after 17 s; each slot retried within its budget; 0 questions; reason recorded | PASS |
| Sandbox unavailable | `AMYPO_SANDBOX_IMAGE=amypo-sandbox:a6-missing` (missing tag; nothing built or retagged). The socket override alone was not enough: `_socket_path` falls back to the default sockets | health | `answer_verification.sandbox_available=false, "image … is not built"`, **but top-level `status="ok"`** (A5 area, D6) | PARTIAL |
| | | `/generate-and-verify` count 1 (live) | warning "the execution sandbox is unavailable…; executable answers will be UNVERIFIABLE and routed to review"; `q_29ba0a691c` → REVIEW, answer UNVERIFIABLE with the reason; no model call spent on a reference (`validator.py:1508-1511`) | PASS |
| | | assessment, 2 coding (live) | both `unverifiable`, reason "the execution sandbox is unavailable…", delivered (not shortfall) | PASS (labelled) |
| Unverifiable answers | live (above) and `test_unverifiable_answer_goes_to_review_not_bank` | pipeline | → REVIEW, never the bank | PASS |
| Rejected keys | `test_persistently_failing_answer_is_never_passed`; assessment `failed` → regenerate → shortfall (`assessment.py:617-623`, A4's tests) | both | never PASS / never delivered | PASS |

## 5. Performance

**Valid AC benchmarks are in §9** (hold B, 2026-12-20). The paragraph below was written while the Mac was on battery. The brief makes timings valid only on AC power while holding the Ollama lock. Every
`pmset -g batt` check since the coordinator's notice has read "Battery Power" (19:29Z, 19:36Z, 19:4xZ). No battery numbers
are reported as benchmarks. The driver `bench.py` refuses to run unless `pmset` shows AC and the A6 lock is held; it records
power before/after, the lock owner, the wall time, and the exact live-call count from a recording proxy (`count_proxy.py`,
:11806 → :11434).

Functional observations on battery (NOT benchmarks, for orientation only):
- `/jobs` count 3 (lead stack, concurrent with an assessment): 288.5 s total, 96 s per decided candidate. Stage sums:
  generation 84.5 s, regeneration 115.7 s, answer repair 46.9 s, answer validation 30.6 s (of which sandbox execution
  1.2 s), PS8 3.8 s, PS2 2.8 s.
- Assessment of 4 (lead stack, concurrent): 148 s; generation 110 s and answer checks 129 s (thread-summed).
- `/verify` short text on a fresh backend: 2.9 s (first call).

### 5.1 Structural finding (from code, independent of power)

**The integrated pipeline is sequential.** `run_pipeline` handles one variation at a time (`pipeline.py:176-406`) and never
reads `settings.generation_concurrency`; only `/generate` (`routes_ps8.py:96-103,192`) and assessments
(`assessment.py:672-674`) use the thread pool. So `AMYPO_GENERATION_CONCURRENCY=4` in Compose does **not** speed up the
Generate page (`/jobs`) at all. With Ollama's `NUM_PARALLEL=4`, three of the four decode slots sit idle during a job unless
another request is running.

### 5.2 Hold A (19:44:46Z): INVALID, discarded

I took the lock on AC at 19:44:46Z and ran `/verify` (cold and warm) and `/generate` count 5 at concurrency 4 on :8806. The
Mac entered **idle sleep at 19:45:41Z** and stayed down, apart from maintenance dark-wakes, until about 20:14:38Z
(`pmset -g log`, reported by the coordinator). The `/generate` run (start 19:54:47Z, wall 1,263.6 s, 4 accepted of 5,
7 regenerations, 14 live calls) lies wholly inside the sleep window. The `/verify` samples (19:44:59 to 19:45:33Z) ended
before the logged sleep onset, but they fall inside the 19:45 minute and were taken minutes before it, so they are **all
treated as INVALID** and not used as results. They are kept only as raw data, in `raw/bench_holdA_raw_INVALID.jsonl` and
`raw/bench_holdA_INVALID.jsonl`, each row marked. What they suggest, to be re-measured: the first `/verify` right after
process start can approach or exceed the 10 s budget (8.8 s short, 10.9 s for the ~2,000-word text, while the startup
warm-up thread is still loading MiniLM + NLI), and warm calls are tens to hundreds of milliseconds. The lock was released
late (23:41:59Z) because the session hit a usage limit during the sleep; no further calls were made under it after the
`/generate` run. Future runs are wrapped in `caffeinate -i`.

### 5.3 Leftover sandbox container `crazy_cray` (stability finding)

`crazy_cray`: amypo-sandbox:3, created 20:13:13Z, ran 20:13:13 → 20:13:16Z, exit 0, `AutoRemove=false`, network none. Its
log is a `reverse_list` candidate run (`node_source: own`), i.e. an E7a replay-style job (`raw/crazy_cray_inspect.txt`).
**It was not created by me.** At 20:13Z my :8806 was serving only `/generate`, which never calls the sandbox (the
`routes_ps8.py` path is generation + PS8 validation only; the :8806 log has only `/verify` and `/generate` requests), and the
lead stack logged **nothing** between 20:05 and 20:20Z. An `e13_replay.py` run from another agent's worktree (A3) was
active, and replays create containers from the same image; it is the probable creator. I therefore did **not** remove it.
It is for the lead or its owner.

Probable cause (A5 area, `answers/sandbox.py:122-143`): the backend deletes each container in a `finally` after
`/wait` + `/logs`, with `AutoRemove` off so that logs can still be read. If the client process is suspended or killed
between the container's exit and the `DELETE` (the system slept from 19:45:41Z with maintenance dark-wakes; a dark-wake at
~20:13Z fits a job that started and finished, followed by suspension before cleanup), or if the `DELETE` fails transiently
after wake (only a warning is logged), the exited container is left behind. **Proposed (for A5):** label sandbox containers
(e.g. `amypo.sandbox=1`, `amypo.owner=<pid/host>`), and on backend start-up and in `sandbox.status(refresh=True)` remove
exited containers with that label that are older than `sandbox_timeout_s`. A6 does not own this file, so no diff is
offered.

Leftover check after my own runs: `docker ps -a --filter ancestor=amypo-sandbox:3` showed only containers that were
running (other agents' jobs) plus `crazy_cray`. My sandbox-down runs created no containers (the image was missing), and
the lead-stack E2E left none behind. Lead backend memory: 420.8 MiB / 3.8 GiB after the E2E (`docker stats`).

### 5.4 Where the time goes, and the realistic path to the targets

My own valid timings are pending (§5.5). The breakdown below combines the stage timers of my functional battery runs (§5)
with A4's AC-power measurements (`final_phase/A4_PERFORMANCE_REPORT.md`, labelled **[PRIOR]**, used as leads only).

| Stage | Share of wall time | Source |
|---|---|---|
| LLM decoding (first attempts + regeneration + answer repair + answer references) | **> 95%** | [PRIOR] decode 84% of Ollama time, prefill ~10%; 99.7% of wall time has a model call in flight. My job `job_c49f5f934969`: generation 84.5 s + regeneration 115.7 s + repair 46.9 s of 288.5 s, and answer validation 30.6 s, most of it reference generation (sandbox execution only 1.2 s) |
| Regeneration | **50-72% of model slot time**; in my count-3 job, 6 regenerations for 3 candidates | [PRIOR] + `raw/e2e_lead_job.json` |
| PS8 structural validation (MiniLM) | 0.1-1.3% | [PRIOR] 0.8-2.6 s per run; mine 3.8 s / 288 s |
| PS2 verification | ~1% (2.8 s for 3 candidates incl. regenerations) | `raw/e2e_lead_job.json` |
| Sandbox execution | < 0.5% | 1.2 s in the job |
| NLI / embeddings | inside PS8/PS2 above | — |

**PS8 target (60 variations < 5 min): hardware-bound on this machine.** One accepted variation costs ~300 output tokens
even with zero regeneration ([PRIOR] median 292-308). 60 × 300 = 18,000 tokens in 300 s needs **60 tok/s aggregate
decode**; the best aggregate measured on this M5 / qwen2.5-coder:7b Q4_K_M with 4 parallel slots was ~35-40 tok/s
[PRIOR]. So even a perfect pipeline (no regeneration, no answer references, all four slots busy) needs ~8-9 min. With
answer verification (an independent reference per coding answer, plus tie-breaks) and today's regeneration rates, it is
30-45 min [PRIOR estimate]. What is achievable in software:
1. **Parallelise the integrated pipeline** (§5.1): today `/jobs` uses one decode slot. Running variations through a
   `ThreadPoolExecutor(generation_concurrency)` with the duplicate check and acceptance done under a lock (the pattern
   `assessment.py:580-600` already uses) should give roughly the `/generate` concurrency gain, which is ~1.5-1.7× in
   aggregate decode rate at 4 slots [PRIOR: 1 in flight ≈ 24 tok/s; 4 in flight ≈ 35-40 tok/s aggregate]. To be measured
   (§5.5).
2. **Cut regeneration**: most rejections are near-duplicates of the demo bank's 22 linked-list questions [PRIOR]. Pass the
   accepted texts to the first prompt as well (already done via `avoid_questions`), and stop regenerating when the nearest
   match is the *bank* rather than the run (route to REVIEW or skip), since that saves the 2 × ~70 s retries.
3. Reference-call reuse: one reference per seed method, instead of one per variation, where the variation keeps the
   signature.
Even with 1-3, 60 variations in 5 min needs faster hardware (a GPU with ≥ 4× the decode throughput, or a smaller model).

**PS2 target (< 10 s per response): met when warm, at risk cold.** Warm `/verify` costs tens to hundreds of ms for up to
~2,000 words [PRIOR median 2.2 ms, p95 15.6 ms; my invalid hold-A samples were 8-293 ms]. The risk is the first request
after a process start, while the warm-up thread is still loading MiniLM and NLI (the invalid hold-A samples were 8.8 s and
10.9 s). **Proposed (A5, `main.py`):** report `status: "warming"` in `/health` until `embeddings.warm_up()` and
`entailment.warm_up()` finish, and have the UI or compose healthcheck wait for it; or block `/verify` on a warm-up event
with a timeout.

### 5.5 Benchmarks still owed (run only on AC, under the lock, inside `caffeinate -i`)

| Benchmark | Status |
|---|---|
| `/generate` count 5 at concurrency 4 | **done, §9.2** |
| `/generate` count 10 / 20 at concurrency 4 | see §9.3 |
| Assessment 8 | **done, §9.2** |
| Assessment 20 | see §9.3 |
| `/verify` short and ~2,000 words, cold and warm | **done, §9.1** (the hold-A values stay invalid) |
| Throughput at concurrency 1 / 2 / 4 (`/generate` count 5 on :8806) | **done, §9.2** (single runs) |
| Long-run stability (memory, containers) | partially done: §5.3 |

## 6. Concurrency recommendation

- **Keep `AMYPO_GENERATION_CONCURRENCY=4`** to match `OLLAMA_NUM_PARALLEL=4`. Never exceed `NUM_PARALLEL`: extra
  requests just queue inside Ollama, and each request's timeout clock (`ollama_timeout_s=180`) keeps running while it
  waits. Never go below 2 when assessments and generation can run together.
- **Know what it affects:** it applies to `/generate` and assessments only. The Generate page (`/jobs`) is sequential, so
  the setting does nothing there (§5.1). Simultaneous jobs from several users each add one in-flight request; an
  assessment adds up to 4. Two concurrent users (one job plus one assessment of 4 workers) already oversubscribe the 4
  slots (observed in the E2E: the job and the assessment overlapped).
- **Proposal (labelled, `pipeline.py` is protected):** parallelise `run_pipeline` across variations with a process-wide
  semaphore shared by `/jobs`, `/generate` and assessments, sized to `generation_concurrency`, so that total in-flight
  model calls never exceed `NUM_PARALLEL`, whatever mix of users is active.
- **Measured (§9.2):** concurrency 4 delivers 1.9× the aggregate decode rate of concurrency 1 (25.5 against 13.5 tok/s)
  and finished the same `/generate` count 5 in 179 s instead of 307 s. Concurrency 2 showed no gain in its single run.
  So 4 (= `NUM_PARALLEL`) is the right setting, and the sequential pipeline leaves this 1.7-1.9× on the table for the
  Generate page.

## 7. Defects and proposed fixes

### 7.1 Fixes proposed for approval (my ownership area, with tests, diffs against main)

| ID | Defect | Severity | Fix | Diff | Tests |
|---|---|---|---|---|---|
| **D1** | Review Queue card has no answer-verification panel, so a reviewer can approve an answer that disagreed with the independent reference without seeing it as a status. After approval, the Bank row shows "PASS · trustworthy · Approved By Reviewer" with no answer status (live, §3) | High (honesty of the human gate) | Review card renders the existing `VerificationPanel` + `answerView` for `item.answer_validation`. A human-approved Bank row adds "answer verified / unverifiable / skipped / fail" under the status pill | `fix_review_bank_answer_status_ui.diff` (Review.jsx, Bank.jsx, app.test.jsx) | +2 vitest (78/78 pass, `raw/vitest_postfix.txt`); verified in a real browser on :5806 (§3) |
| **D2** | Bank CSV export has no answer-verification status; a human-approved UNVERIFIABLE answer exports as `decision=PASS, verdict=trustworthy` (live, `raw/lead_bank_export.csv`) | High (exports leave the app) | Columns appended (existing positions unchanged): `answer_status, answer_method, machine_decision, review_decision, review_note, reviewed_at, job_id, subject_area`. `machine_decision` = REVIEW for human-resolved records (storage overwrites `decision`) | `fix_bank_export_provenance.diff` (routes_storage.py) | `test_bank_csv_export_carries_answer_status_and_review_provenance` (fails on main, passes with the fix); live on a data copy: `raw/fixed_bank_export.csv` |
| **D5** | A failed job reports `current_stage: "complete"` (model down, `raw/md_job.json`) | Low | `current_stage = "failed"` when `status == "failed"` | `fix_job_failed_stage.diff` (jobs.py) | `test_failed_job_reports_failed_stage` (fails on main, passes with the fix) |
| — | Integration contract had no cross-module tests | — | 12 contract tests (gate combinations, failing-answer loop, IDs across stores, approval history, export provenance, `/generate` isolation, failed-job stage) | `fix_integration_contract_tests.diff` (new `backend/tests/test_ps2_ps8_integration_contract.py`) | 12/12 pass with the fixes; 10/12 on main |

None of these touches verification logic (PS2, the answer validator, the decision engine or the pipeline), so the E7a
replay is not required for them. Full backend suite with the fixes: see §8.

### 7.2 Defects reported to the lead (outside my ownership: no diff)

| ID | Defect | Owner | Evidence | Proposed direction |
|---|---|---|---|---|
| **D3** | Approval overwrites `decision` with PASS (`storage.py:140`); the validation report, which the Reports page reads, keeps REVIEW and never records the human decision | lead (`core/storage.py`) | §3 Reports DOM; `q_c882d59f33` | Store `machine_decision` on the record before overwriting; append a `review_decision`/`reviewed_at` to the matching report (or a `review` event joined by `candidate_id`); have Reports show "REVIEW → approved by reviewer" |
| **D4** | Assessments: only descriptive keys go through PS2; MCQ/FIB/coding question text is never hallucination-checked; MCQ/FIB keys are checked only by the same model; an *unverifiable* key (including a coding key that disagreed with the reference on 4/4 inputs) is delivered with no review queue; the assessment CSV lacks the check `method`/`reason` | A4 (`ps8/assessment.py`) | `asmt_2b38bae3de1e` (`raw/e2e_lead_assessment.json`) | Run `ps2_engine.verify_candidate` on every assessment item (it is ~1 s and needs no LLM); push unverifiable items into the review queue (or mark the assessment "needs review"); add `answer_check_method, answer_check_reason` to the CSV; count answer-check model calls in `timings_ms.model_calls` |
| **D6** | `/health` returns `status: "ok"` while the sandbox is unavailable (the UI badge then says "All systems ok") | A5 (`routes_health.py`/`main.py`) | §4 sandbox row | `status: "degraded"` when answer verification is enabled but the sandbox is down |
| **D7** | `/verify` and the pipeline score the same content differently: 30/30 verdicts differ when the question+answer is pasted into `/verify` (as the PS2 Verifier page sends it), 3/30 with `question` passed separately. PS2 also labels claim-free coding candidates `trustworthy 0.75` (30/30 sampled), and the UI says "Source grounding passed: 0 of 5 checked claims grounded" | A3 (PS2) + `routes_ps2.py` (mine, but the change is PS2 scoring, so it is proposal only) | `raw/verify_vs_pipeline.txt`, `raw/pipeline_trustworthy_support.txt` | When `/verify` gets `question`, verify `question + answer` with `question_end`, as `verify_candidate` does; when no claim is groundable, return `unverifiable` (as the assessment's descriptive check already does) or label it "no checkable claims". **Must pass the E7a replay before adoption.** |
| **D8** | The integrated pipeline is sequential, so `generation_concurrency` is unused on the Generate page | lead (`pipeline.py`, protected) | §5.1 | Labelled proposal in §6: variation-level thread pool + shared semaphore. Requires the E7a replay, because answer verification ordering and dedupe memory change |
| **D9** | Cold-start `/verify` can reach the 10 s budget while the warm-up thread is loading the models (invalid hold-A hints: 8.8 s / 10.9 s) | A5 (`main.py`) | §5.2 (to re-measure) | `/health` "warming" state; block until warm |
| **D10** | Sandbox containers can be left behind (`crazy_cray`) | A5 (`answers/sandbox.py`) | §5.3 | Label + reap exited containers at start-up/status refresh |
| D11 | Review reasons for a REVIEW item begin with "PASS: structural validation passed…" (confusing on the Review card) | lead (`decision_engine.py`) | §3 | Word the gate reasons as "PS8+PS2 gates passed (…)", reserving "PASS:" for the final decision |
| D12 | Timeout error says "Could not reach Ollama" for a `ReadTimeout` | `core/ollama_client.py` | §4 | Say "timed out after N s" |
| D13 | Assessment `timings_ms.generation_ms` is thread-summed (60 s > total 15 s in `raw/to_assess_job.json`); `model_calls` excludes answer-check calls (5 reported for a run that made more) | A4 | §4, §3 | Rename to `generation_thread_ms`, or report wall-clock and model-call counts that include the checks |

## 8. Test results with the proposed fixes

| Suite | Result | Evidence |
|---|---|---|
| Backend, `-m "not integration"` (worktree with all A6 fixes) | **1235 passed, 1 failed**. The failure is the known frozen `test_e13_harness.py::test_harness_runs_in_tests_touch_neither_frozen_inputs_nor_the_repo_runs_dir`. 1235 = the 1224 baseline + 12 new contract tests − the 1 known failure, counted separately | `raw/pytest_full_postfix.txt` (run under `caffeinate -i`, 226 s) |
| Contract tests on main code (before fixes) | 10 passed, 2 failed (`test_bank_csv_export_carries_answer_status_and_review_provenance`, `test_failed_job_reports_failed_stage`) | `raw/contract_tests_prefix.txt` |
| Related suites after fixes (contract + test_integration + jobs/taxonomy + tier1) | 91 passed | `raw/related_tests_postfix.txt` |
| Frontend vitest | **78/78** (76 baseline + 2 new) | `raw/vitest_postfix.txt` |
| E7a replay | **Not required**: no A6 change touches verification logic (PS2, the answer validator, the decision engine, the pipeline). D7 and D8, which would, are proposals without diffs and carry the replay requirement | — |

## 9. Valid benchmarks (AC power, A6 lock held, `caffeinate -i`)

**Conditions, hold B (08:45:47Z → 09:02:26Z, 2026-12-20).** `pmset -g batt` read "AC Power" before and after **every** run
(recorded per row in `raw/bench.jsonl`); no sleep or wake entries in `pmset -g log` during the hold, and caffeinate
assertions were active. Backend: my :8806 (worktree code with the A6 fixes, which do not touch generation), `data/` = the
worktree copy (22 linked-list questions in the bank, as in the demo), seed "Write a function to reverse a singly linked
list." (programming), all defaults except `AMYPO_GENERATION_CONCURRENCY`. Every Ollama call went through the recording
proxy (:11806 → :11434, `raw/proxy_bench.jsonl`), so the call counts are exact. **Confounder:** another agent's E13 replay
and the A5 stack were running sandbox jobs (CPU): the load average rose from 4 to 14 during the c4 runs and fell to 2 by
the c2 run. Ollama decodes on the GPU, so the effect is indirect, but it is real. Each configuration is a **single run**,
and the counts are small.

### 9.1 PS2 `/verify` latency

| Text | Cold (first request after process start) | Warm (3 runs) | 10 s budget |
|---|---|---|---|
| short (32 words) | **10,286 ms** (10.46 s wall) | 50.7, 6.5, 6.6 ms | **cold FAILS**, warm met |
| ~2,000 words (1,967) | **11,365 ms** (11.39 s wall) | 239.2, 237.1, 235.9 ms | **cold FAILS**, warm met |

0 model calls (PS2 never calls the LLM). The cold cost is MiniLM + NLI loading while the warm-up thread is still running.
This confirms **D9**: the PS2 "< 10 s per response" requirement fails for the first request after a (re)start, and is met
with a 40× margin afterwards.

### 9.2 Generation throughput

| Run | Concurrency | Wall | Generated / accepted / rejected | Regen. attempts | Live calls | Mean in flight | Output tokens | Aggregate decode | Per-request decode | Candidates/min | Accepted/min |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `/generate` count 5 | 4 | **179.3 s** | 5 / 2 / 3 | 9 | 15 | 3.09 | 4,571 | **25.5 tok/s** | 10.0 tok/s | 1.67 | 0.67 |
| `/generate` count 5 | 2 | 308.8 s | 5 / 2 / 3 | 7 | 13 | 1.76 | 4,342 | 14.1 tok/s | 8.9 tok/s | 0.97 | 0.39 |
| `/generate` count 5 | 1 | 306.9 s | 5 / 3 / 2 | 7 | 13 | 0.99 | 4,153 | 13.5 tok/s | 15.1 tok/s | 0.98 | 0.59 |
| Assessment 8 (2 MCQ / 2 FIB / 2 coding / 2 descriptive by allocation, verify on) | 4 | **66.7 s** | 8 delivered; verified 5, unverifiable 3, failed 0; shortfall 0 | 0 | **14** (the assessment reports `model_calls: 8`, see D13) | 2.93 | 1,438 | 21.6 tok/s | 8.0 tok/s | 7.2 questions/min | — |

`/generate` stage timers (c4 / c2 / c1): seed parse 6.3 / 5.3 / 4.7 s; first attempts 55.6 / 117.3 / 117.1 s;
**regeneration 116.5 / 185.1 / 183.6 s (65% / 60% / 60% of wall)**; PS8 validation 0.86 / 0.67 / 1.44 s.

Reading: concurrency 4 gives **1.9× the aggregate decode rate of concurrency 1** (25.5 against 13.5 tok/s) and 1.7× the
wall-clock speed on the same request. Concurrency 2 gave **no gain** in this single sample: per-request decode fell to
8.9 tok/s with 2 in flight, against 15.1 at 1 in flight. That is consistent with Ollama sharing a fixed decode budget,
plus noise from the background load, and I would not draw a conclusion from one run. Regeneration remains the dominant
controllable cost (60-65% of the wall time).

### 9.3 Hold C (09:10:37Z → 09:13:22Z): assessment 20 INVALID; `/generate` 10 and 20 still PENDING

- Assessment of 20 (5 per type, verify on, concurrency 4): it completed in 165.6 s with 20/20 delivered (verified 15,
  unverifiable 5, failed 0, shortfall 0), **41 live calls** (the assessment itself reports `model_calls: 26`). **INVALID as
  a benchmark:** the Mac switched from AC to battery at 09:11:54Z (`pmset -g log`: "Using Batt(Charge: 88)"), during the
  run; `power_after` = Battery in `raw/bench.jsonl`. It is reported here only as a functional result.
- `/generate` count 10: **refused** by `bench.py` (battery). `/generate` count 20: not attempted. Both remain **PENDING
  (needs AC)**. The [PRIOR] AC figures from A4 are 438 s for count 10 (6 accepted) and 876 s for count 20 (10 accepted),
  at concurrency 4; they are leads, not my measurements.

### 9.4 Benchmark summary for the requirements

| Target | Measured (valid, hold B) | Verdict |
|---|---|---|
| PS2: analysis < 10 s per response | warm 6.5-50.7 ms (32 words), 236-239 ms (1,967 words); **cold 10.3 s / 11.4 s** | met warm; **fails on the first request after a start** (D9) |
| PS8: 60 variations < 5 min | `/generate` count 5 at c4: 179 s for 2 accepted (5 generated). Linear: ≈ 36 min for 60 generated, longer for 60 accepted | **not met; hardware-bound** (§5.4): needs ~60 tok/s aggregate, measured 25.5 tok/s |
| Assessment throughput | 8 questions in 66.7 s (7.2/min) at c4 | ~36 questions in 5 min (linear estimate) |
| Concurrency | c4 = 1.9× the aggregate decode of c1 | keep 4; parallelise the pipeline (D8) |

---

## 10. Bookkeeping

**Live Ollama calls: 138 in total**, all made while I held the lock:

| Hold | Window (UTC) | Calls | How counted |
|---|---|---|---|
| E2E hold 1 | 2026-12-19 19:30:37 → 19:36:32 | 23 on the lead stack + 5 on :8806 | lead: httpx log lines `POST …/api/generate` (`raw/lead_backend_log_e2e_hold1.txt`); :8806: proxy (`raw/proxy_sandboxdown.jsonl`) |
| Bench hold A (INVALID) | 19:44:46 → released 23:41:59 (the system slept 19:45:41 → ~20:14:38, then a usage limit) | 14 | proxy (`raw/proxy_bench.jsonl` lines 1-14) |
| Bench hold B | 2026-12-20 08:45:47 → 09:02:26 | 55 | proxy |
| Bench hold C | 09:10:37 → 09:13:22 | 41 | proxy |

The model-down and timeout tests made 0 calls (closed port, or the hanging local server). `/verify` makes 0 calls.

**Power:** E2E and failure paths on battery (functional only). Hold A: AC, but invalidated by sleep. Hold B: **AC before
and after every run, no sleep**: the only valid benchmarks. Hold C: AC at the start, then battery from 09:11:54Z
(invalid). At the end: battery.

**Processes and containers I started, all stopped** (checked with `lsof` on 8806, 11806 and 5806, and `pgrep`, at the
end):
- uvicorn :8806 (several restarts, PIDs 69362, 71912, 37019, 37830, 50113, 54049, 61367, 66481, with their `caffeinate`
  wrappers);
- recording proxy :11806 (PIDs 37018, 53478);
- the hanging server :59998 (PID 71891);
- vite :5806 (PID 50488);
- the hold-C runner (PID 66293, exited);
- 2 background pytest runs (finished).

The DevTools page I opened (isolated context `a6`) is closed; the Claude-in-Chrome tab I opened (1457371909) was closed
earlier. **Containers: I created none of my own.** The sandbox-down runs used a missing image tag, so nothing started; the
lead stack's own sandbox containers were auto-deleted. The lead stack `amypomvp-*` is **left running**, as the lead's
stack. `crazy_cray` was not created by me (§5.3) and was **not removed**. The Ollama lock is not held by me (A4 holds it
since 09:13:23Z). Temporary files in my worktree: the copied vite config was moved out to `<evidence-archive>/A6/`; my worktree
`data/` received one review item and some reports from the sandbox-down run and the benchmarks (it is the worktree copy,
not production data).

**Writes to the lead stack's data copy (through the UI/API):** approved `q_c29757b94d` and `q_c882d59f33` into the bank;
one generation job (3 REVIEW items) and one assessment (`asmt_2b38bae3de1e`).

## 11. Follow-up benchmarks: holds D and E (2026-12-20, AC)

**Conditions.** Method as in hold B: A6 lock held, every run inside `caffeinate -i`, `pmset -g batt` = "AC Power" before
and after **every** run (recorded per row in `raw/bench2.jsonl`), and **no sleep, wake or battery entries** in `pmset -g log`
during 10:52 to 11:19Z (0 matches). Fresh :8806 at concurrency 4 with the same worktree `data/` and seed as hold B. Exact
call counts come from the proxy (`raw/proxy_bench2.jsonl`). Hold D ran 10:52:58 → 11:03:11Z and hold E 11:04:16 →
11:19:13Z, both under 20 minutes. Background load was light (load average 1.8 to 3.7). **All three runs are VALID.**
Analysis: `raw/bench_holdDE_analysis.json`.

| Run | Wall | Result | Regen. attempts | Live calls | Mean in flight | Output tokens | Aggregate decode | Per-request decode |
|---|---|---|---|---|---|---|---|---|
| `/generate` count 10 (c4) | **432.2 s** | 10 generated, **5 accepted**, 5 rejected | 12 | 23 | 3.24 | 8,263 | 19.1 tok/s | 6.8 tok/s |
| `/generate` count 20 (c4) | **896.9 s** | 20 generated, **13 accepted**, 7 rejected | 27 | 49 | 3.64 | 16,745 | 18.7 tok/s | 6.1 tok/s |
| Assessment 20 (5 per type, verify on, c4) | **180.8 s** | **18 delivered**, 2 shortfall; verified 13, unverifiable 5, failed 0 | 6 | 39 (the assessment reports 26) | 3.67 | 3,822 | 21.1 tok/s | 6.2 tok/s |

Stage timers: count 10: first attempts 154.6 s, **regeneration 273.3 s (63%)**, PS8 1.1 s. Count 20: first attempts
397.7 s, **regeneration 492.8 s (55%)**, PS8 2.1 s.

**Throughput:** count 10 gave 0.69 accepted/min, count 20 gave 0.87 accepted/min, and the assessment 6.0 delivered
questions/min. Extrapolated linearly at the count-20 rate, **60 accepted variations take ≈ 69 min** (≈ 45 min for 60
*generated*). That is 9 to 14 times over the PS8 5-minute budget, consistent with §5.4 (hardware-bound: aggregate decode
was 18.7 to 21.1 tok/s against the ~60 tok/s needed). An assessment of 60 questions would take ≈ 10 min at the measured
rate. These agree with A4's [PRIOR] 438 s / 876 s for counts 10 and 20.

The §5.5 / §9.3 pending items are now done: `/generate` 10 and 20 and the assessment of 20 are measured validly. The hold-C
assessment run stays INVALID. Live calls in holds D and E: 62 + 49 = 111, which brings **the total to 249**. My proxy
(PID 3169) and uvicorn (PID 3170 plus its `caffeinate` wrapper) are stopped (checked with `lsof` on 8806 and 11806), the
runner has exited, and the lock is released.
