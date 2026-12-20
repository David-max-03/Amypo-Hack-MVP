# AMYPO MVP — requirement-by-requirement compliance report

**Date:** 2026-12-19 (final-phase review) · **Code:** main @ `e362bc9` + uncommitted integrated changes (nothing committed or pushed)
**Requirements source:** official PS8 (`PS8_Question_Generator-2.pdf`) and official PS2 (`PS2_Hallucination_Detection.pdf`), repository root.
**Status key:** **PASS** = verified by a working test, a live API run or a live browser run · **PARTIAL** = works, but part of the
requirement is unmet or unverified · **FAIL** = not met · **NOT VERIFIED** = insufficient evidence. Nothing is PASS from code inspection alone.

This revision incorporates five independent investigations (A1 PS2 reliability, A2 PS2 compliance, A3 PS8 assessment quality,
A4 performance, A5 QA & security). The lead reproduced their key findings before changing any status. Afterwards only the approved Tier 1 safe bundle
was integrated (2026-12-19; §6); every other finding below is **open** unless stated.

## 1. Evidence

| Evidence | Result |
|---|---|
| Backend suite (no live model) | 1224 passed, 1 failed of 1225 (after Tier 1, incl. 20 new Tier 1 tests) — the failure is the frozen E1.3 S4 test (asserts `docs/e13_eval/runs` does not exist; false since E7a). Post-E7a property covered by `test_e13_harness_post_e7a.py` (passes) |
| Frontend | vitest 76/76; production build OK |
| E7a regression replay (model-free, `amypo-sandbox:3`, lead-run) | S1 false PASS 12/72 → **1/72**; S2 spurious FAIL 3/41 → **0/41**; D1 detection 44/72 → **59/72**; 0 correct → FAIL, 0 wrong → PASS; re-run after Tier 1: zero verdict differences |
| Docker Compose + live browser (Chromium) | stack healthy; all workflows exercised (§4) |
| A2 — PS2 probes | ~60 `/verify` probes + 150 corpus entries + 289 corpus sentences; latency under load; malformed inputs |
| A3 — assessment audit | 102 deterministic tests (85 pass, 17 strict-xfail = defects); 5 live runs, 30 delivered questions judged by hand |
| A4 — performance (AC power verified against the system power log) | `/generate` count 10 = 438 s (6 accepted), count 20 = 876 s (10 accepted); assessment 8 questions = 86 s |
| A5 — QA & security | 90 probes/tests (19 strict-xfail = findings); sandbox isolation probes; all 29 API paths |
| Integrity | frozen SHA256SUMS S1–S4 OK; E7a evidence unchanged; `data/` unchanged; protected files unchanged |

## 2. PS8 — Assignment Question Iteration & Variation Generation

| # | Requirement (official) | Status | Evidence / gap |
|---|---|---|---|
| 8.1 | Seed question + user-selected domain | **PASS** | live API + browser |
| 8.2 | Up to 60 variations per seed | **PARTIAL** | enforced (API 61 → 422; UI max 60); largest run measured: count 20 (10 accepted, 876 s) |
| 8.3 | Variation changes scenario / use case / numbers / method | **PARTIAL** | distinct scenarios and methods observed; not measured by the organiser scorer (not received) |
| 8.4 | Difficulty equivalent to the seed | **NOT VERIFIED** | no human-rater agreement measured; in assessments A3 judged 9/30 labels one level too high |
| 8.5 | Every variation ships with its own **correct** answer key | **PARTIAL** | keys always present; correctness checker S1 1/72 on the regression set (§5) |
| 8.6 | Assessment generation: topic, subtopics, E/M/H distribution, total, MCQ / fill-in / coding / descriptive, tags, answer key for every question | **PARTIAL** | mechanics PASS (browser + 174 tests); **answer-key correctness ≈ 80 %** (A3: 24/30 delivered keys correct by hand review); fill-in slots undelivered 4/12 (no blank after 3 attempts); requested subtopics without a slot dropped silently |
| 8.6a | A key that fails its own check is not delivered | **PASS (with caveat)** | regenerate → shortfall (tests); caveat: a coding key the checker saw contradicted can still be delivered as "unverifiable" (A3-D8) |
| 8.7 | ≥ 5 domains | **PASS** | 7 |
| 8.8 | API contract `/generate`, `/domains`, `/health` | **PASS** | live |
| 8.9–8.10 | Parser; generation engine | **PASS** | live |
| 8.11 | Difficulty & Equivalence Validator | **PARTIAL** | runs; accuracy not measured; assessment difficulty labels never checked against content |
| 8.12 | Near-duplicates < 10 % | **PARTIAL** | `/generate`: duplicate_rate 0.0 at n ≤ 10; **assessments: not measured by the product** (lexical, within-run only); A3 judged 3/30 = 10 % near-duplicates |
| 8.13 | Answer-key generator | **PASS** | keys on every item |
| 8.14 | Bulk export CSV/JSON | **PASS** | works (live); both the assessment CSV and the question-bank CSV neutralise spreadsheet formulas (Tier 1 fix, tests) |
| 8.15 | Low-confidence review queue | **PASS** | browser: approve → bank |
| 8.16 | < 5 min for 60 variations | **FAIL** | measured: ~3–4 accepted variations per 5 min; 60 ≈ 30–45 min (estimate from measured runs); regeneration = 49–70 % of run time; would need ~280 tok/s vs 35–40 measured |
| 8.17 | No paid third-party APIs | **PASS** | local Ollama only |

## 3. PS2 — AI Hallucination Detection & Reliability Scoring

| # | Requirement (official) | Status | Evidence / gap |
|---|---|---|---|
| 2.1 | `/verify` contract | **PARTIAL** | fields and reasons present; verdict `unverifiable` (29 % of A2 probes) is outside the contract's 4-value enum — needs organiser ruling; whitespace-only input now rejected (422, Tier 1) |
| 2.2 | `GET /health` | **PASS** | live |
| 2.3 | Hallucination probability, factual consistency, confidence, semantic correctness, reliability | **PARTIAL** | present except an explicit semantic-correctness output |
| 2.4 | Five verdict classes | **PASS** | all observed (browser) |
| 2.5 | Identify contributing portions | **PASS** | flagged spans with severity |
| 2.6 | Validate against trusted references | **PARTIAL** | corpus + `source_context` change grounding (A2); a `source_context` contradicting a date was not detected |
| 2.7 | Explain why flagged | **PASS** | every span has a reason (A2: all probes); some wording inappropriate for free text |
| 2.8 | Unsupported / contradictory claims | **PARTIAL** | contradictions caught (browser); **false facts phrased with an unlisted verb are typed `inference`, never checked, 0 spans** — lead reproduced ("Insulin raises blood glucose" = identical result to the true statement); 4/150 correct corpus entries → misleading; comma numbers missed |
| 2.9 | Fabricated references and citations | **PARTIAL** | invented report + figure → FABRICATED (browser); a **real** report + % can also be called fabricated (phrasing-dependent); false claims attributed to real sources not flagged; `[3]` / (Author, year) citations not checked |
| 2.10 | Facts vs assumptions vs opinions vs inferences | **PARTIAL** | correct when marker words are present; unmarked facts become `inference`, unmarked opinions `factual` |
| 2.11 | Validation report incl. source credibility, recommendations, accept/review/reject | **PARTIAL** | recommendations present; **no source-credibility output**; `/verify` returns no accept/review/reject decision (the pipeline does) |
| 2.12 | Analyzer, scoring, contradiction, source verification components | **PASS** | present and exercised |
| 2.13 | Explainability dashboard | **PARTIAL** | browser: scores, claims, evidence, spans; custom-text view lacks claim types and in-text highlighting |
| 2.14 | Response analysis < 10 s | **PARTIAL** | short inputs: median 2.2 ms, p95 15.6 ms, max 420 ms (A4, 99 texts); **long new text can exceed 10 s** (A2: ~2,000 words 3.4–28.3 s first run under heavy machine load); first request during model warm-up ~10–20 s |
| 2.15 | Detection accuracy / FP rate on the fixed benchmark | **NOT VERIFIED** | organiser benchmark, datasets and harness absent; internal development sets only (circular, single sentences; not the benchmark) |
| — | Stage 3: "proprietary/self-built models" | **NOT VERIFIED** | PS2 uses unmodified pretrained open models (MiniLM, NLI cross-encoder); wording needs organiser interpretation |

## 4. Integration and workflows (browser, Compose stack)

All PASS as recorded on 2026-12-19: Generate & Verify (with regeneration history), assessment creation and export, review approval,
bank, reports, demo scenario, client validation, empty states, backend outage (504 in 5 s after the nginx fix). A single transient model
error no longer discards an assessment (A3-D1, Tier 1 fix). Open: no global cap on concurrent jobs or LLM calls (A5-M2, A3).

## 5. Answer-verification reliability (model-free replay vs E7a)

| Metric | E7a | Now |
|---|---|---|
| S1 false PASS — answers / attempts | 12/72 · 36/216 | **1/72 · 3/216** (`r1-heldout-database-1`) |
| S2 spurious FAIL | 3/41 | **0/41** |
| D1 detection | 44/72 | **59/72** (177/216 attempts) |

Remaining false PASS: the reference was written by the same model with the same seed and repeats the answer's SQL bug; no SQL PASS has an
independent second source (A1). A prototype (second reference from `mistral:7b` for SQL questions with an explicit condition) removes it
in replay only via unrecorded requests — **not integrated; needs live validation on AC power and approval**.
**Integrity gap (A5-M6, reproduced):** candidate code shares a container with the reference and can read it (`/proc/1/cmdline`), forge its
result line, or leave processes running — a deliberately crafted wrong answer moved from FAIL to PASS. Generated answers are not
adversarial today, but this must be fixed before verifying untrusted submissions.

## 6. Security (A5; sandbox host/network isolation verified)

Verified: no network, read-only root, non-root uid, no capabilities, no-new-privileges, seccomp, memory 256 MiB, PIDs 64, clean
timeouts, no secrets, no Docker socket inside the sandbox, no host mounts.
Fixed by the approved Tier 1 bundle (2026-12-19, tests + replay + Compose/browser smoke): oversized subtopic list rejected by size
(A5-H1); whitespace-only `/verify` → 422; `since_hours` bounded (A5-M3); corrupt or non-UTF-8 store preserved aside instead of being
overwritten (A5-M4, A5-L1); bank CSV formula guard (A5-M5); request bodies must be JSON (415) and Compose publishes on 127.0.0.1 only (A5-M1, partly).
Open: **High** — no input size limits on `/verify` and generation (A5-H2); backend runs as root with `docker.sock` mounted while colima
mounts the user's home and `<data-volume>` writable (A5-H3). **Medium** — no authentication and no Host allow-list (rest of A5-M1);
unbounded concurrent jobs (A5-M2); verification integrity (A5-M6). Dev-only npm advisories; production dependencies 0.

## 7. Submission artefacts

README, docker-compose one-command startup, OpenAPI (29 paths), architecture diagram, model card, one-page summary: **PASS**.
Evaluation report by the organiser harness: **NOT VERIFIED** (not received). Demo video: **NOT DONE** (team task; script in
`docs/DEMO_SCRIPT.md`). Integration changes are uncommitted pending approval.

## 8. Remaining blockers

1. **FAIL** — 60 variations in < 5 min (hardware/model bound).
2. **Safety target unmet** — 1/72 false PASS (SQL); verification integrity gap for adversarial answers (A5-M6).
3. **PS2 accuracy gaps** — false facts with unlisted verbs pass unflagged; citation false positives/negatives; long-text latency.
4. **Assessment quality** — ≈ 80 % key correctness; fill-in shortfall 33 %; near-duplicates not measured.
5. **Organiser benchmark / harness not received** — PS2 detection accuracy and FP rate unmeasured.
6. **Security** — 2 High findings open (input size limits, Docker socket exposure); the event-loop freeze (A5-H1) is fixed.
