# PS2 Official Requirement Traceability — P3-A1

Auditor: P3-A1 (PS2 official requirement auditor). Date: 2026-12-19/20.
Worktree audited: `<worktree-a1>` (HEAD `e362bc9` plus the uncommitted Tier 1 working tree: 61 entries in `git status --short`).
Source of requirements: `PS2_Hallucination_Detection.pdf`. I read all 5 pages myself; the worktree copy is byte-identical to the main checkout's (`cmp` printed SAME).
Evidence folder: `<evidence-archive>/A1/`, where `S=<lead-scratchpad>`.

**Power:** the Mac was on **battery** for every measurement (`pmset -g batt`: 62% → 52%, discharging). All latency figures are **battery, indicative only**.
**Ollama:** **0 live model calls.** PS2 `/verify` uses only local MiniLM and the NLI cross-encoder. `self_consistency_samples=0`, and `/verify` never passes `question`, so no resampling runs. My backend's log has 412 requests to Ollama, all `GET /api/tags` (health polling) and none `POST` (`misc_checks.txt`). I never took the Ollama lock.

Status legend: **PASS** = reproduced by me (test run, live API call or live browser). **PARTIAL** = works but with a demonstrated gap. **FAIL** = demonstrated missing or wrong. **NOT VERIFIED** = could not be reproduced with what is available, or code inspection only.

Probe IDs (T1, F3, C3, I3, …) refer to `probe_verify_out.json` (live `/verify` on :8801) and `probe_integrated_out.json` (`verify_candidate` plus the decision engine). Appendix A lists them all.

---

## 1. Traceability table

| Requirement ID | Exact requirement (quote) | Implementation location | Test or demonstration evidence (command + observed result) | Status | Missing work | Recommended fix (effort S/M/L; risk to E7a replay) |
|---|---|---|---|---|---|---|
| PS2-R01 | "an integration-ready module that automatically verifies AI-generated content" | `backend/app/api/routes_ps2.py:19-67` (`POST /api/v1/verify`); `backend/app/ps2/engine.py:30-105`; used by `pipeline.py:98` and `ps8/assessment.py:504` | `probe_verify.py` → 41 JSON cases answered (200/422 as expected); `probe_integrated.py` → the same engine runs on PS8 candidates | PASS | — | — |
| PS2-R02 | "estimate **hallucination probability**" | `ps2/hallucination_detector.py:200-341` (weights at `:56-61`) | Returned on every 200 response. Observed range 0.0–0.552. True facts score 0.0, but false facts score only 0.15–0.225 (F1–F8). With self-consistency off, its 0.10 weight can never fire, so the maximum is 0.90 | PARTIAL | A heuristic weighted sum of 4 signals, not calibrated; false facts look low-risk (0.15) | Calibrate on a labelled set (Platt or isotonic); rename or document it as a "hallucination risk index" until then (M; no E7a risk: PS2 is not in the answer replay) |
| PS2-R03 | "estimate … **factual consistency**" | `ps2/reliability_scoring.py:50-62`; exposed only as `signals.factual_consistency` | Present in every response's `signals`. For a false claim typed `inference` (F3) it is the neutral 0.5; for the true X5 it is high. It measures 0.6·similarity + 0.4·keyword overlap, not agreement | PARTIAL | Lexical/semantic proximity, not consistency; not a top-level field | Base it on the entailment support/contradiction share per claim; promote it to a top-level field (S–M; no E7a risk) |
| PS2-R04 | "estimate … **confidence level**"; outcome: "reliable confidence scoring" | `reliability_scoring.py:133-141` | `confidence_score` on every response. It is **0.3 for every single-claim response**, true or false (T2 0.3, F3 0.3, T6 0.3); it reflects only evidence breadth | PARTIAL | Does not separate a confident correct answer from a confident wrong one; "reliable confidence" not measured | Combine breadth with entailment margin; report calibration (ECE) on a labelled set (M; none) |
| PS2-R05 | "estimate … **semantic correctness**" | No field or signal. `grep -rni "semantic_correct"` over backend/frontend/openapi → no hits | Not in any response (`keys` in `probe_verify_out.json`) | FAIL | No semantic-correctness estimate | Expose a per-claim and aggregate entailment-based "semantic_correctness" (share of checkable claims entailed by evidence), shown in the UI (S; none) |
| PS2-R06 | "an **overall reliability score**" | `reliability_scoring.py:82-189` | Every 200 response has `reliability_score` in [0,1]; test `test_ps2_verification.py::…score_and_confidence_stay_in_range` passed (281/281 PS2-related tests, `pytest_ps2_v.txt`) | PASS | Accuracy is covered under R12 and R36 | — |
| PS2-R07 | "determine whether the generated response is **trustworthy, partially reliable, misleading, fabricated, or unverifiable**" | `schemas.py:14-16`; `reliability_scoring.py:202-246` | All five observed live: T1 trustworthy, T4 partially_reliable, F1 misleading, C1 fabricated, U1 unverifiable. Browser verdict filter lists all 5 | PASS | Contract enum conflict, see R25 | — |
| PS2-R08 | "clearly identifying the portions of the response that contributed to the assessment" | `hallucination_detector.py:216-300`; `FlaggedSpan` start/end at `schemas.py:142-153` | Spans carry text, reason, offsets and severity. But the false F3 ("Insulin raises blood glucose.") → partially_reliable 0.73 with **0 spans**, while the true T6 gets a high-severity span | PARTIAL | False statements typed `inference` produce no span, so nothing shows what drove the score | See R14 (claim typing); add a span for every non-supported claim that affects the score (S; none) |
| PS2-R09 | "validate the generated answer against trusted reference sources or knowledge repositories wherever applicable" | `ps2/source_verification.py` (150-entry `data/reference_corpus.json`; `source_context` merged as `request-context-N`) | X3/X4 contradiction via `source_context` detected; X5 supported → trustworthy; X6 (same text, no context) → unverifiable. But F2 (Thames/Paris, with corpus gk-001 on the Seine), F4 and F5 (corpus covers both) → **unverifiable**, not contradicted | PARTIAL | Small corpus (health 3, science 5, general knowledge 2); entity-substitution and verb-flip errors not caught even when the corpus covers the topic | Load the organiser's "verified knowledge datasets" and "source validation references" into the corpus; add an entity-mismatch check: same predicate, different subject or object → contradicted (M; none) |
| PS2-R10 | "provide a **probability-based reliability indicator**" | as R02 and R06 | Both values are in [0,1] (live), but neither is a calibrated probability (see R02) | PARTIAL | No calibration | As R02 (M; none) |
| PS2-R11 | "explain **why** specific statements were flagged" | span `reason` strings in `hallucination_detector.py`, `contradiction.py`, `source_verification.py`; `reasons[]` and `recommendations[]` | 35/35 spans across the probe set have a non-empty reason (`misc_checks.txt`). The browser shows the reason plus "Closest evidence" per span | PASS | Quality defects: 4/35 spans say "generated questions should not cite sources" on free text; T6 explains a **true** claim as a contradiction (`'lowers' versus 'raises'`); evidence trail says "supported" for the same claim | Context-aware wording for `/verify` versus candidates (S; none); see R12 for the T6 root cause |
| PS2-R12 | "identify unsupported or contradictory claims" | `ps2/contradiction.py` (internal `:409`, external `:448`); unsupported status in `source_verification.py` | Detected: X1 internal, X2 corpus, X3/X4 source_context, X7 numeric, F1/F6/F7/F8. **Missed:** F2, F4, F5 → unverifiable; F3 → partially_reliable with 0 spans. **False positive:** T6 "Insulin lowers blood glucose." (true, matches health-001) → **misleading 0.54**. Root cause: typed `inference`, and the clause-level sided-antonym rule pairs it with the corpus clause "Glucagon raises blood glucose" | PARTIAL | False positives and false negatives on simple health and general-knowledge facts; inverted outcome on a minimal pair | (a) Type assertive present-tense S-V-O sentences as `factual` (no fixed verb list); (b) require subject match in `_antonym_conflict` sided rule; (c) never report "contradiction" when entailment judged the claim supported (M; none for E7a. Re-run PS2 tests and the demo fixtures) |
| PS2-R13 | "detect incorrect or fabricated references and citations" | `hallucination_detector.py:47-53,73-105`; `response_analyzer.py:18-26` | C1 invented report + figure → fabricated 0.34. **C3: a real survey (Stack Overflow 2023) + figure → fabricated** (FP; test `test_ps2_fabricated_references.py:140` encodes this as expected). C5 `[3]`, C6 `(Smith, 2019)`, C7 fake `RFC 9999` → unverifiable, only an "unsupported" span. C4 false claim attributed to CLRS → misleading. C8 citation present in source_context → not fabricated, but still 3 spans, unverifiable | PARTIAL | Fabrication = "attribution + precise figure not in corpus", so real-but-uncorpused sources are called fabricated and bracket/author-year/RFC references are never resolved | Keep a local reference registry (known reports, RFC numbers, authors) built from the organiser's "source validation references"; label as fabricated only when the cited source is absent from the registry; otherwise "unverified reference" (M; none) |
| PS2-R14 | "distinguish between factual information, assumptions, opinions, and generated inferences" | `response_analyzer.py:349-367` (regex marker lists `:32-93`) | O5 (all four markers) → factual/opinion/assumption/inference correct. **T4, T6, F3 (unmarked verbs: explores, lowers, raises) → `inference`**, so they are never grounded. O2 "Python is the best language" → `factual`, flagged unsupported | PARTIAL | Marker-word classifier; unmarked facts escape checking (the false-negative path); unmarked opinions get checked | Default declaratives to `factual`; add a small evaluative-adjective lexicon (best, worst, elegant, easy) for opinions; show the claim type in the custom dashboard (S–M; none) |
| PS2-R15 | "a comprehensive validation report containing the reliability score, confidence score, hallucination probability, factual consistency assessment, source credibility, evidence supporting the validation, explanation of identified issues, recommendations for correction, and an overall trustworthiness classification" | `/verify` response (`schemas.py:367-384`); pipeline report `data/validation_report.json` via `routes_storage.py:74` | `/verify` returns reliability, confidence, hallucination, `signals.factual_consistency`, evidence, reasons, recommendations and verdict (live). **Source credibility absent** (R16). `/verify` persists only an audit line, not a report | PARTIAL | Source credibility; report not retrievable for `/verify` calls | Add `source_credibility` per evidence item plus aggregate; optionally `report_id` with `GET /validation-reports/{id}` (S–M; none) |
| PS2-R16 | (from R15) "source credibility" | none: `grep -rni credib backend/app frontend/src openapi.yaml` → no hits (only the previous compliance report mentions it) | — | FAIL | No source credibility anywhere | Add a credibility tier to each corpus entry (textbook/standard = high, caller `source_context` = user-supplied/unknown); return it per evidence item and show it in the dashboard (S; none) |
| PS2-R17 | "determine whether an AI-generated response can be accepted directly, requires human review, or should be rejected" | Integrated: `decision/decision_engine.py:36-175` (PASS/REVIEW/REJECT). `/verify`: none | Integrated (live): demo run attempt 1 REJECT (PS2 contradiction) → regen → PASS (`demo_run_out.json`); I2/I5/I6 → REJECT; unverifiable → REVIEW. **`/verify` returns no decision.** PASS threshold 0.70 < trustworthy 0.75: I7 partially_reliable → PASS; 5 stored reports are PASS + partially_reliable (`validation_reports_live.json`) | PARTIAL | No decision on the standalone module; "partially reliable" content can be auto-accepted | Add `recommended_action` (accept / review / reject) to `/verify` (verdict mapping); align `pass_reliability_min` with `verdict_trustworthy_min` or document it (S; low — decision thresholds do not affect the answer replay, but re-run E13/assessment tests) |
| PS2-R18 | Mandatory component "AI Response Analyzer" | `ps2/response_analyzer.py` | Live `claims[]` with types and offsets on every response; tests pass | PASS | Typing accuracy, see R14 | — |
| PS2-R19 | Mandatory component "Reliability Scoring Engine" | `ps2/reliability_scoring.py` | Live scores and verdicts; `test_verdict_always_matches_the_score_band` passed | PASS | — | — |
| PS2-R20 | Mandatory component "Contradiction Detection Module" | `ps2/contradiction.py` | Live: X1 internal, X2 external, X3/X4 against source_context, X7 numeric | PASS | Accuracy, see R12 | — |
| PS2-R21 | Mandatory component "Source Verification Layer" | `ps2/source_verification.py` | Live: evidence items with `source_id`/`source_title`/`source_text`; X5 supported from caller context | PASS | Coverage, see R09 | — |
| PS2-R22 | Mandatory component "Explainability Dashboard" | `frontend/src/pages/Verifier.jsx` (Inspector `:60-120`, CustomVerify `:200-360`); `components/FlaggedSpans.jsx`, `HighlightedText.jsx` | Browser (:5801 → :8801): verdict, 3 score bars, signals, flagged spans with reason and closest evidence, contradictions, Why, Recommendations, evidence trail. The stored-candidate view adds a claims table with types. **Custom-text view: no claim types, 0 `<mark>` highlights, no accept/review/reject, no source credibility**; evidence trail lists the T6 claim as "supported" next to a "contradiction" span | PARTIAL | See §3 dashboard gap list | (S–M; none) |
| PS2-R23 | Request: `{ "response_text": "string", "source_context": ["string"] (optional) }` | `schemas.py:351-364` | Live: with and without source_context → 200; M1 empty, M2 whitespace, M3 missing field, M4 wrong type, M5 string source_context → 422; M8 form body → 415; M9 broken JSON → 422 | PASS | Optional extra `question` field is additive | — |
| PS2-R24 | Response: `{ "reliability_score": 0.0, "hallucination_probability": 0.0, "verdict": …, "flagged_spans": [...] }` | `schemas.py:367-384` | Every 200 response has all four keys plus additive fields (`keys` in probe output); `test_verify_matches_the_ps2_contract` passed | PASS | — | — |
| PS2-R25 | `"verdict": "trustworthy&#124;partially_reliable&#124;misleading&#124;fabricated"` (4 values in the contract) | `schemas.py:14-16` (5 values); `openapi.yaml` enum lists 5 | 15/41 probe responses returned `unverifiable` (outside the contract's 4-value enum) | PARTIAL | Contract enum versus problem text (5 classes) conflict: needs a ruling (§2) | If the ruling is "4 only": keep `verdict` 4-valued (unverifiable → `partially_reliable` with `verifiability: "unverifiable"`) and add a separate `classification` field holding the 5-class value (S; none) |
| PS2-R26 | `"flagged_spans": [ { "text": "string", "reason": "string" } ]` | `schemas.py:142-153` | 35/35 spans have text and reason; additive start/end/severity | PASS | — | — |
| PS2-R27 | `GET /api/v1/health` | `api/routes_health.py:21-90` | `curl :8801/api/v1/health` → `status: ok`, MiniLM + NLI loaded, corpus 150 (`health_initial.json`) | PASS | — | — |
| PS2-R28 | NFR "Explainability: Mandatory" | as R11, R22 | Every 200 response has `reasons[]` (live); spans have reasons | PASS | Quality, see R11 and R22 | — |
| PS2-R29 | NFR "Response Analysis Time: < 10 seconds" | `engine.py` Stopwatch; `routes_ps2.py:33-41` sets `within_latency_budget` | Battery, indicative: short inputs n=120 median 17.6 ms, p95 266 ms, max 350 ms. Unique-sentence texts: 374 words 1.5 s; 925 w 3.4 s; 1,922 w 3.2 s; **3,138 w 11.0 s; 5,508 w 30.5 s; 11,016 w 26.4 s** (`within_latency_budget=false`, reported honestly). Repeated-sentence 2,900 w: 0.8 s. Cold start not re-measured | PARTIAL | Long responses (more than ~2–3k words, battery) exceed 10 s | Cap claim count per request or batch NLI calls; truncate or segment with a warning; re-measure on AC (M; none) |
| PS2-R30 | NFR "Benchmark Dataset: Fixed" | — (organiser input) | No organiser benchmark in the repo; `docs/benchmark/` is a generation-model benchmark (Qwen vs Mistral), not PS2 | NOT VERIFIED | Benchmark dataset not provided or not in repo | Obtain the organiser dataset; add `scripts/ps2_eval.py` reading it unchanged (M; none) |
| PS2-R31 | NFR "Reliability Scoring: Mandatory" | as R06 | as R06 | PASS | — | — |
| PS2-R32 | NFR "Contradiction Detection: Required" | as R20 | as R20 | PASS | — | — |
| PS2-R33 | "the only hard restriction is no paid third-party APIs" | `config.py` (local Ollama, local HF models) | grep -rniE for openai / anthropic / cohere / googleapis / api_key over backend/app and requirements.txt → no hits; my backend's outbound HTTP: only `localhost:11434/api/tags` (412) and the local docker socket (178) (`misc_checks.txt`) | PASS | — | — |
| PS2-R34 | Stage 2: "a reliability score and at least one flagged span for a subset of the benchmark response set" | as R06, R08 | Mechanism shown on my crafted set (e.g. C1: 3 spans); the benchmark subset is not available | NOT VERIFIED | Run on the organiser's benchmark subset | As R30 |
| PS2-R35 | Stage 3: "using only proprietary/self-built models" | MiniLM-L6-v2 and nli-MiniLM2-L6-H768 used unmodified (`docs/MODEL_CARD.md:89-90`) | `/health` → `sentence-transformers/all-MiniLM-L6-v2`, `cross-encoder/nli-MiniLM2-L6-H768` (live) | NOT VERIFIED | Pretrained open models, not self-built: needs a ruling (§2) | If required: fine-tune the NLI head on the organiser data and document it as the team's model (L; none) |
| PS2-R36 | Rubric 45%: "Precision/recall of hallucination detection on the fixed benchmark dataset"; outcome: "accurate hallucination detection" | — | Not measurable without the benchmark. **Illustrative only (my 14 hand-made fact probes, not a benchmark):** 8 false facts → 4 misleading, 3 unverifiable, 1 partially_reliable; 6 true facts → 3 trustworthy, 1 partially_reliable, 1 unverifiable, 1 misleading | NOT VERIFIED | No precision/recall run exists | As R30, plus report P/R with "unverifiable" counted both ways (§4) |
| PS2-R37 | Rubric 25%: "Human panel review of flagged-span explanations" | as R11, R22 | Browser: default demo text shows 6 spans with reasons and closest evidence, 2 contradictions, Why, 4 recommendations | NOT VERIFIED | Human panel judgement; known wording defects (R11) | Fix R11 wording; prepare 3–4 judged examples (S; none) |
| PS2-R38 | Rubric 15%: "Rate of flagging correct, verified statements as unreliable (lower is better)" | — | Not measurable without the benchmark. Illustrative: T6 true → misleading; T5 true → unverifiable with a span; T4 true → partially_reliable. Corpus-derived sets in previous phases are circular | NOT VERIFIED | FP rate on the fixed benchmark | As R30; fix R12/R14 first |
| PS2-R39 | Rubric 15%: "Code quality, docs, API correctness, response-time compliance" | repo | 281/281 PS2-related tests pass; `openapi.yaml` paths == live `/openapi.json` (29 = 29, no diff); response time: see R29 | PARTIAL | Long-text latency; large uncommitted tree | See R29, R40 |
| PS2-R40 | Submission 1: "Source code repository (Git) with a readable commit history" | `.git` | git log --oneline piped to wc -l → 11 readable commits; `git status --short` → 61 uncommitted or untracked entries (Tier 1 code, tests, docs) | PARTIAL | Current product state is not committed | Commit the demo candidate in logical commits before submission (S; none — after the replay is frozen) |
| PS2-R41 | Submission 2: "README with exact setup and run instructions" | `README.md` (`:101`, `:173`) | README contains the setup and compose commands; I did not execute a clean setup from it | NOT VERIFIED | Clean-machine dry run | Have A6 or the lead run the README verbatim on a clean clone (S; none) |
| PS2-R42 | Submission 3: "Dockerfile / docker-compose.yml enabling one-command startup" | `Dockerfile`, `docker-compose.yml` | Files exist; A6's running compose stack answers `GET :8000/api/v1/health` → `ok`, MiniLM, corpus 150 and `GET :5173/` → 200 (`a6_stack_health_get.txt`). I did not run `docker compose up` myself (forbidden: A6's stack) | NOT VERIFIED | Own reproduction | A6 evidence covers it (—) |
| PS2-R43 | Submission 4: "OpenAPI spec (openapi.yaml) … documenting every endpoint" | `openapi.yaml`; `scripts/export_openapi.py` | yaml versus live: "in yaml not live [] / in live not yaml []", 29 paths; the verify enum lists 5 verdicts | PASS | — | — |
| PS2-R44 | Submission 5: "Architecture diagram (PNG or PDF)" | `docs/architecture.png`, `.pdf`, `.svg` | Files exist (`ls -la`, 349 KB PNG, 125 KB PDF); see Appendix C for the content check | PASS | — | — |
| PS2-R45 | Submission 6: "Model / technique card: approach used, training or configuration data, known limitations, resource footprint" | `docs/MODEL_CARD.md` | grep: PS2 approach (`:23`), models (`:89-90`), "Known limitations" §5 (`:153`), "Resource footprint" §6 (`:178`) | PASS | Card says PS2 accuracy is unmeasured; the T6/F3 class of error is not listed | Add the claim-typing and antonym limitations found here (S; none) |
| PS2-R46 | Submission 7: "Evaluation report generated by the provided evaluation harness" | — | No organiser harness in the repo; README `:61` states "PS2 accuracy has not been measured against a labelled benchmark yet" | NOT VERIFIED | Blocked on organiser harness | Wrap the harness when it arrives; until then provide an internal labelled-set report, clearly labelled as not the official one (M; none) |
| PS2-R47 | Submission 8: "3–5 minute demo video showing the system working end-to-end" | `docs/DEMO_SCRIPT.md` only | `find . -iname "*.mp4" -o -iname "*.mov" -o -iname "*.webm"` (excluding node_modules) → none | FAIL | No video in the repo (may exist elsewhere) | Record from DEMO_SCRIPT on the frozen build, including one PS2 `/verify` segment (M; none) |
| PS2-R48 | Submission 9: "One-page final summary of the approach" | `docs/SUMMARY.md` (641 words) | Exists and covers PS2 (`:13`, `:23`, `:49`). `:49` claims "≤ 572 ms per response", which my long-text runs contradict (R29) | PARTIAL | Latency claim must be scoped to short responses | Reword to "≤ 0.6 s for typical (< 500-word) responses; long texts can exceed 10 s" (S; none) |
| PS2-R49 | "Participants will receive: verified knowledge datasets, hallucinated AI responses, contradictory response samples, benchmark evaluation datasets, and source validation references" | — | None of these organiser datasets are in the repo (corpus is team-authored, `data/reference_corpus.json` v-tagged, 150 entries) | NOT VERIFIED | Ingest them when received | Corpus loader for the organiser format (M; none) |
| PS2-R50 | "evaluating their overall trustworthiness **before they are presented to learners within a Learning Management System (LMS)**" (integrated path) | `pipeline.py:98` → `decision_engine.decide`; `ps8/assessment.py:504`; Verifier Inspector | Live demo run: PS2 caught the O(1)-space contradiction → REJECT → regenerated → PASS trustworthy 0.99. Integrated probe: I2/I5/I6 REJECT; I3 wrong health answer, I8 Dijkstra, I9 Thames → **REVIEW (not REJECT)**; I4 correct health answer also REVIEW; I7 coding item with no checkable claim → partially_reliable → **PASS**. Stored: 84 reports, 8 without PS2 (PS8 failed first), verdicts 21 trustworthy / 29 partially_reliable / 26 unverifiable; first Inspector item = **TRUSTWORTHY with 0 checkable claims** ("no independently checkable factual claims"); "Your task is to implement…" typed `assumption`; Inspector (browser) on a stored unverifiable candidate shows the scenario premise "Each pancake is represented as a node in a singly linked list…" flagged as an **unsupported factual claim**, i.e. premise sentences still drive REVIEW | PARTIAL | Wrong factual answer keys outside the Big-O/negation rules reach human review, not rejection; "trustworthy" can mean "nothing checkable" | Show "no checkable claims" as its own badge, not "trustworthy"; cap the verdict at partially_reliable when checkable_count == 0 (S; low — affects only PS2 verdict labels; re-run the demo and test_integration) |

**Counts (50 requirements):** PASS 19 · PARTIAL 18 · FAIL 3 · NOT VERIFIED 10 (recounted by parsing the table; see §6).

---

## 2. Requirements that are ambiguous or need an organiser ruling

1. **Verdict enum (R25):** the API contract lists 4 values, but the problem text lists 5 classes, including "unverifiable". The product returns 5, and 15/41 of my probes returned `unverifiable`. A strict contract-schema validator in the organiser harness would reject those responses. Ruling needed: is `unverifiable` allowed in `verdict`?
2. **"Proprietary/self-built models" (R35, Stage 3):** PS2 uses unmodified pretrained open models (MiniLM-L6-v2, nli-MiniLM2-L6-H768). Ruling needed: do open pretrained models count as "self-built"?
3. **"Probability" (R02, R10):** the values are bounded scores, not calibrated probabilities. Ruling needed: is a calibrated probability required, or is a monotone risk score acceptable?
4. **"Semantic correctness" (R05)** versus "factual consistency" (R03): no definition is given. The product has neither as a distinct, defined metric.
5. **"Source credibility" (R16):** does this mean credibility of the trusted references, of sources cited inside the response, or both? The product has none.
6. **Accept/review/reject (R17):** must the *module* (`/verify`) output it, or is it enough that the integrated LMS pipeline does?
7. **How `unverifiable` is scored for precision/recall (R36/R38):** counting it as "flagged" inflates recall and FP rate; counting it as "not flagged" lowers recall. The harness definition decides 29%+ of outcomes.
8. **Response length for the < 10 s budget (R29):** the budget is met for typical answers, not for texts over ~2–3k words (battery). Ruling needed: what is the maximum length of benchmark responses?

## 3. Dashboard gap list (what a judge actually sees: browser, :5801 → my backend :8801)

Seen and working: PS2 Verifier page; a list of 84 PS2-checked candidates with verdict/decision/domain/difficulty filters; per candidate: reliability, hallucination probability, confidence, PS8 gate, highlighted question text, claims table with types, evidence table with source title and similarity, Why, signals. Custom text ("Verify custom text", collapsed by default): verdict, scores, signals, flagged spans with reason and closest evidence, contradictions, Why, Recommendations, collapsible evidence trail. The default demo text produced FABRICATED 0.34 with 6 spans, a strong demo.

Gaps:
1. **The custom-text view shows no claim types.** Fact/opinion/assumption/inference separation (R14) is invisible for pasted text. Verified: the result panel contains no claim-type list; the opinion sentence appears only in the evidence trail as "unsupported" against an unrelated source ("k-nearest neighbours classification"). Screenshot: `screens/browser_custom_evidence_trail_no_claim_types.png`.
2. **No in-text highlighting in the custom view:** `document.querySelectorAll('mark').length` → 0 after a run with spans. The Inspector does highlight: 2 `<mark>` elements on a stored unverifiable candidate, verified live.
3. **No accept / review / reject recommendation in the custom view** (R17).
4. **No source credibility** anywhere (R16).
5. **No semantic-correctness indicator** (R05); factual consistency is buried in the generic "Signals" list.
6. **Self-contradictory display:** for "Insulin lowers blood glucose." the panel shows HIGH SEVERITY CONTRADICTION, while the evidence trail row says "supported 0.72 / 1.00". Screenshot: `screens/browser_insulin_true_flagged_misleading.png`. A judge testing a medical fact sees a true statement labelled misleading.
7. **Wording:** fabrication-marker spans on free text say "generated questions should not cite sources".
8. **"TRUSTWORTHY" shown for candidates with zero checkable claims** (Inspector, first item: 0.75, confidence 0.30, "no independently checkable factual claims were found").
9. The custom verifier is collapsed at the bottom of the page and easy to miss in a demo; "self inconsistency 0.000 / self consistency agreement 1.000" are always shown although that feature is off.
10. Automation note: the devtools `fill` set the DOM value without updating React state, so Verify re-sent the old text. Real keystrokes work. This is a test-tool artefact, not a user bug.

## 4. Evaluation and benchmark requirements: measurability

| Requirement | What it needs | In the repo? | Measurable now? |
|---|---|---|---|
| R36 Detection accuracy (45%): P/R on the fixed benchmark | Organiser benchmark + harness | No (no PS2 benchmark; `docs/benchmark/` is a PS8 model comparison) | **No.** Only illustrative hand-made probes (14 facts) |
| R38 False-positive rate (15%) | Correct, verified statements from the benchmark | No | **No.** Previous corpus-derived sets are circular (the corpus is both evidence and test) |
| R37 Explainability quality (25%) | Human panel | n/a | **No**; can be prepared for (examples, wording) |
| R39 Engineering: API correctness and response time | Contract tests, timing | Yes | **Yes**: contract tests pass; latency measured (battery) |
| R46 Evaluation report via the provided harness | Organiser harness | No | **No**, blocked |
| R30/R34/R49 Fixed benchmark, Stage 2 subset, datasets provided | Organiser data | No | **No** |

What can be done without organiser data: a held-out labelled set **not derived from the corpus** (e.g. 100 true/false minimal pairs across the 7 domains, written blind to the corpus), reporting P/R/FP with `unverifiable` counted both ways, plus confidence calibration (R04). This repo has nothing like it for PS2.

## 5. Disagreements with the previous matrices

Previous matrices: `final_phase/A2_PS2_COMPLIANCE_MATRIX.md` and `docs/MVP_COMPLIANCE_REPORT.md` §3.

- **§3 2.7 "Explain why flagged — PASS" / 2.12 "components — PASS":** I agree on presence. But the previous reports describe the insulin failure only as a *false negative* ("Insulin raises" = identical to the true statement). In the current code it is **worse and inverted**: the true "Insulin lowers blood glucose." is flagged **misleading** (high-severity contradiction), while the false "raises" is partially_reliable with no span. That is a false positive on a medical fact, visible in the browser.
- **§3 2.5 "Identify contributing portions — PASS":** I rate this PARTIAL. A false statement can score 0.73 with zero spans (F3).
- **§3 2.3 "present except semantic correctness" (PARTIAL):** I split it. Semantic correctness is **FAIL** (absent); hallucination probability, factual consistency and confidence are PARTIAL, because confidence is constant 0.3 for single claims.
- **SUMMARY.md "≤ 572 ms per response":** contradicted for long texts (11–30 s, battery). §3 2.14 already notes long text can exceed 10 s; I confirm it with unique-sentence inputs, without cache effects.
- **§3 2.9:** confirmed. Also, the team's own test (`test_ps2_fabricated_references.py:140`) asserts the real-source false positive as *expected* behaviour.
- **New, not in the previous reports:** PASS threshold 0.70 is below the trustworthy band 0.75, so `partially_reliable` items are auto-accepted (5 stored). Candidates with zero checkable claims are labelled `trustworthy`.

## 6. Final counts

Parsed from the table (50 rows, 9 cells each): **PASS 19 · PARTIAL 18 · FAIL 3 · NOT VERIFIED 10.**

- FAIL: R05 semantic correctness, R16 source credibility, R47 demo video.
- NOT VERIFIED: R30, R34, R35, R36, R37, R38, R41, R42, R46, R49. All of these need either organiser data, harness or ruling, or a run I was not allowed to do (A6's compose stack).

### Top 10 gaps, ranked by official-requirement weight

1. **Detection accuracy and FP rate cannot be measured (R36 45%, R38 15%, R46, R30).** There is no benchmark, no harness and no PS2 labelled set outside the corpus.
2. **Claim typing lets false facts escape and flags true facts (R12, R14, R08).** Unmarked verbs become `inference`. The minimal pair is inverted: true "Insulin lowers blood glucose." → misleading; false "raises" → partially_reliable with 0 spans. F2/F4/F5 → unverifiable although the corpus covers them.
3. **Fabricated-reference logic (R13).** A real but uncorpused source plus a figure → "fabricated" (C3, and a test asserts this). `[n]`, (Author, year) and RFC references are never resolved.
4. **Source credibility absent (R16/R15)**, in both API and dashboard.
5. **Semantic correctness absent (R05)**; factual consistency is lexical (R03); confidence is constant 0.3 for single claims (R04); "probabilities" are uncalibrated (R02/R10).
6. **Verdict enum conflict (R25).** `unverifiable` is outside the 4-value contract, returned on 15/41 probes. Needs a ruling, or a dual-field fix.
7. **Explainability dashboard gaps (R22, R37).** The custom view shows no claim types, no highlighting, no accept/review/reject and no credibility. It shows contradictory "supported" versus "contradiction" rows, and free-text spans read "generated questions should not cite sources".
8. **`/verify` gives no accept / review / reject (R17).** In the integrated path, PASS at 0.70 auto-accepts `partially_reliable` content, and "trustworthy" is shown with zero checkable claims (R50).
9. **< 10 s fails for long responses (R29, R39, R48).** 3.1k words 11.0 s, 5.5k words 30.5 s (battery, indicative). SUMMARY.md's "≤ 572 ms" is unscoped.
10. **Submission artefacts (R47, R40):** no demo video in the repo; 61 uncommitted or untracked entries.

### E7a replay risk

None of the recommended PS2 fixes touch the answer-verification package (`backend/app/answers/`), which the E7a replay (S1/S2/D1) measures. Two fixes touch shared decision or verdict code: the R17 thresholds and the R50 zero-claim cap. After them, re-run `test_integration.py`, `test_demo_mode.py`, the E13 tests and the E7a replay. Expected impact on S1/S2/D1: none, because the replay scores answers, not PS2 verdicts. This is my assessment, not a measurement.

---

## Appendix A — Probe scripts and raw outputs (all in `<evidence-archive>/A1/`)

| File | What | How it was run |
|---|---|---|
| `probe_verify.py` → `probe_verify_out.json`, `probe_verify_log.txt` | 41 live `/verify` cases (T true, F false, C citations, O opinion/assumption/inference, X contradictions/source_context, U out-of-corpus, L long, M malformed), plus a form body (415) and broken JSON (422) | `python probe_verify.py http://127.0.0.1:8801/api/v1 probe_verify_out.json` (battery: `probe_verify_power.txt`) |
| `probe_integrated.py` → `probe_integrated_out.json`, `probe_integrated_log.txt` | 9 PS8-shaped candidates through `engine.verify_candidate` + `decision_engine.decide` (structural gate stubbed as passed); no Ollama (asserts `self_consistency_samples == 0`) | `cd <worktree-a1> && AMYPO_DATA_DIR=<worktree>/data PYTHONPATH=. python probe_integrated.py out.json` |
| `demo_run_out.json` | `POST /api/v1/demo/run` (scripted replay client, no Ollama, persist=False) | curl POST with an empty JSON body |
| `probe_latency.py` → `probe_latency_out.json`, `probe_latency_log.txt`, `probe_latency_power.txt` | 120 short calls + 2 long unique-sentence texts | battery, load average 3.67 |
| `probe_latency_knee.py` → `probe_latency_knee_out.json` / `_log.txt` / `_power.txt` | 374 / 925 / 1,922 / 3,138 words | battery |
| `pytest_ps2_v.txt` | pytest on test_ps2_verification, test_ps2_entailment, test_ps2_fabricated_references, test_ps2_question_claims, test_demo_mode, test_integration, test_tier1_hardening → **281 passed** in 17.8 s | worktree python |
| `validation_reports_live.json` | `GET /api/v1/validation-reports?limit=200` (84 reports in the worktree's data copy) | — |
| `health_initial.json`, `a6_stack_health_get.txt` | my `/health`; GET-only check of A6's :8000/:5173 | — |
| `deliverables_check.txt`, `misc_checks.txt` | OpenAPI yaml-vs-live diff, artefact listing, git counts, paid-API grep, Ollama request breakdown (412 × GET /api/tags, 0 POST), span-reason count | — |
| `screens/` | `browser_home.png`, `browser_insulin_true_flagged_misleading.png`, `browser_custom_evidence_trail_no_claim_types.png` | chrome-devtools isolated context `p3a1`; page closed after use |
| `vite.a1.config.mjs`, `uvicorn.log`, `vite.log` | temporary frontend config (proxy → :8801), server logs | — |

### Key raw results (from `probe_verify_log.txt`)

```
T1_true_corpus_paraphrase        trustworthy        rel=0.983  hp=0.0    spans=0
T4_true_bfs                      partially_reliable rel=0.7425 hp=0.0    spans=0   (typed inference)
T5_true_un                       unverifiable       rel=0.726  hp=0.225  spans=1
T6_true_unmarked_verb            misleading         rel=0.54   hp=0.15   spans=1   <- TRUE fact flagged
F1_false_tcp                     misleading         rel=0.5237 hp=0.15   spans=1
F2_false_seine (Thames/Paris)    unverifiable       rel=0.7269 hp=0.225  spans=1
F3_false_insulin_unmarked_verb   partially_reliable rel=0.73   hp=0.0    spans=0   <- FALSE fact passes
F4_false_insulin_is              unverifiable       rel=0.6971 hp=0.225  spans=1
F5_false_dijkstra                unverifiable       rel=0.7154 hp=0.225  spans=1
F6/F7/F8 (heart rate, UN 1962, c with commas)       misleading rel ~0.52-0.54
C1_fabricated_citation_with_stat fabricated         rel=0.34   hp=0.327  spans=3
C3_real_source_not_in_corpus     fabricated         rel=0.34   hp=0.552  spans=3   <- real survey called fabricated
C5 [3] / C6 (Smith, 2019) / C7 RFC 9999              unverifiable, spans=1 each
C8 citation supplied in source_context               unverifiable, spans=3 (not fabricated)
O2_unmarked_opinion              unverifiable       rel=0.4004 spans=1 (typed factual)
O5_mixed                         trustworthy; claims factual / opinion / assumption / inference (correct)
X1 internal, X2 corpus, X3/X4 source_context, X7 numeric -> misleading (all detected)
X5 supported by source_context -> trustworthy 0.9925; X6 same text without context -> unverifiable
L1 2,900 words (repeated sentences) -> 200, 810 ms, 30 spans
M1-M5 -> 422; M8 form body -> 415; M9 broken JSON -> 422
M6 "Hi." -> partially_reliable 0.71 (no claims); M7 code only -> partially_reliable 0.73
```

**T6 root cause** (from the raw contradiction object):
- The reason given is `'lowers' versus 'raises'`.
- The claim is typed `inference`, because no verb from `_FACTUAL_HINT_RE` (`response_analyzer.py:74-81`) matches.
- The clause-level sided rule in `_antonym_conflict` (`contradiction.py:126-139`) pairs the claim with the corpus clause "Glucagon raises blood glucose and opposes insulin": at least 0.6 of content words are shared (insulin, blood, glucose).
- The NLI confirmation step (`_confirmed`, `:357-370`) accepts that clause pair.
- Meanwhile, the evidence item for the same claim says `supported`.
- For "raises", the matching corpus clause ("It lowers blood glucose…") starts with "It", so overlap is only 2/4 and no conflict is found.

### Integrated path (from `probe_integrated_log.txt`)

```
I1_correct_conceptual                      trustworthy        rel=1.000 -> PASS
I2_wrong_answer_key_complexity             misleading         rel=0.540 -> REJECT
I3_wrong_answer_key_health ("raises")      unverifiable       rel=0.665 -> REVIEW
I4_correct_answer_key_health ("lowers")    unverifiable       rel=0.701 -> REVIEW
I5_fabricated_citation_in_answer           fabricated         rel=0.340 -> REJECT
I6_wrong_fact_in_question_premise          misleading         rel=0.540 -> REJECT
I7_scenario_coding_no_claims               partially_reliable rel=0.743 -> PASS
I8_wrong_dijkstra_answer                   unverifiable       rel=0.715 -> REVIEW
I9_wrong_seine                             unverifiable       rel=0.727 -> REVIEW
```

Demo run (`demo_run_out.json`): attempt 1 REJECT ("1 conflict(s) with the reference corpus", span on the O(1)-space claim) → regenerated → PASS trustworthy 0.9905, labelled "DEMO — scripted candidates, real validation".

## Appendix B — Process and resource log

- **Backend:** uvicorn on :8801, PID **61946**, `AMYPO_DATA_DIR=<worktree-a1>/data`. Stopped with kill after checking its command line; confirmed gone, :8801 free.
- **Frontend:** vite PID 79376 was the first start; I killed it after a module-resolution error and confirmed it stopped. Vite PID **80068** then ran on :5801 with `<evidence-archive>/A1/vite.a1.config.mjs` (cacheDir in S, plus a temporary `node_modules` symlink in S, since removed). Stopped with kill; confirmed gone, :5801 free.
- **Browser:** I opened Claude-in-Chrome tab 1457371907, but that browser cannot reach localhost on this machine (not even A6's :8000), so I closed it. All browser evidence comes from chrome-devtools page 9 (isolated context `p3a1`), closed after use. I did not touch page 8 (A2) or page 10 (A6).
- **Data:** only `<worktree-a1>/data/audit_logs.json` changed (ps2_verify audit events), per the before/after sha1 files (`data_sha_before.txt`, `data_sha_after.txt`). The worktree `git status --short` count is unchanged (61). No product code edited; no git ref or index commands.
- **Incident (harmless):** a shell heredoc used to edit this report expanded backticks. One expansion tried to execute `backend/app/answers/__init__.py`, which failed with "permission denied" (the file is not executable). Nothing ran, the worktree status is unchanged, and the affected report section was rewritten.
- **Ollama:** **0 inference calls**; the lock was never acquired. A6's stack received 2 GET requests only.

## Appendix C — Artefact content check

`docs/architecture.png` (viewed) shows:
- the React UI and the FastAPI endpoints, including `POST /verify (PS2)`;
- a "PS2 · Reliability Verification" block containing Response Analyzer, Source Verification, Contradiction, Hallucination Detector and Reliability Scoring;
- the standalone `/verify` path, the decision engine and the regeneration loop.

The Explainability Dashboard appears as "PS2 verifier" in the UI box. The decision box says "reliability ≥ 0.70", which is consistent with the R17 finding.
