# GENVA — Intelligence. Verified.

GENVA is an integrated question-generation and verification platform: PS8 generates questions and
assessments, PS2 checks them for hallucinations and fabricated sources, and every answer key is verified
before it reaches a learner.

**HackWithAMYPO 2026 · Stage 2 MVP · Team Code Titans (Ashadavid S J, Dinesh A)**

One seed question in, many **distinct, verified** question variations out. Each variation ships
with an answer key and a trust verdict. Two problem statements work together as two gates:

- **PS8 — Question Variation Generation.** Parses the seed, plans variations across 5 framing
  strategies × 4 solution methods, generates them with a local LLM, and validates each one
  structurally.
- **PS2 — Hallucination Detection & Reliability Scoring.** Splits each response into claims,
  grounds them against a local reference corpus, detects contradictions and fabrication
  markers, and returns a reliability score, a verdict and flagged spans with reasons.
- **Answer verification.** Python and SQL answer keys are executed in a locked-down Docker
  sandbox (`amypo-sandbox:4`) against an independent reference; maths results are checked with
  SymPy (see [Is the answer right?](#is-the-answer-right)).
- **PS8 — Assessment generator.** Topic + subtopics + Easy/Medium/Hard split + 1–60 questions of
  MCQ, fill-in-blank, coding and descriptive types, each tagged and with a checked answer key
  (see [Assessment generator](#assessment-generator)).

Everything runs locally: **Ollama + Qwen2.5-Coder 7B** for generation,
**all-MiniLM-L6-v2** for embeddings and a local entailment cross-encoder
(`cross-encoder/nli-MiniLM2-L6-H768`) for PS2. No paid third-party APIs are used anywhere.

![Architecture](docs/architecture.png)

---

## Measured results

All numbers below come from real runs on an Apple M5 laptop (16 GB) with Qwen2.5-Coder 7B, not
from estimates. Seed for the earlier rows: *"Write a function to reverse a singly linked list."*
The "current integrated code" rows come from the live end-to-end run recorded in
[`docs/MVP_COMPLIANCE_REPORT.md`](docs/MVP_COMPLIANCE_REPORT.md).

| Run | Accepted | Duplicate rate | Time |
|---|---|---|---|
| `/generate` count=15, AC power, 4 parallel slots | **14 / 15** | 0.0 | 370 s |
| `/generate` count=60, AC power, 4 parallel slots | **46 / 60** | 0.0 | 1818 s (30.3 min) |
| **Stage 2 acceptance:** `/generate` count=10, Docker stack, battery + Low Power Mode | **10 / 10** | 0.0 | 318.8 s |
| `/verify` on 10 correct generated questions (acceptance) | 0 `misleading`, 0 `fabricated` | — | 37–514 ms |
| `/verify` on 5 deliberately problematic responses | all 5 flagged (1–4 spans each); grounded control 0 spans | — | 13–76 ms |
| **Current integrated code** (with answer execution): `/generate` count=10, AC power, 4 parallel slots | **7 / 10** | 0.0 | 526–582 s |
| Assessment, 4 questions of 4 types, answer keys checked | 4 / 4, 0 failed keys | — | 53–63 s |
| `/verify` on 6 demo fixtures (current code) | all fields, every span with a reason | — | 8–572 ms |

The **current** integrated PS2 + PS8 status (requirement traceability, security, reliability,
measured performance and test evidence) is in
[`docs/INTEGRATION_COMPLIANCE_REPORT.md`](docs/INTEGRATION_COMPLIANCE_REPORT.md), with every
requirement in [`docs/PS2_REQUIREMENT_TRACEABILITY.md`](docs/PS2_REQUIREMENT_TRACEABILITY.md) and
[`docs/PS8_REQUIREMENT_TRACEABILITY.md`](docs/PS8_REQUIREMENT_TRACEABILITY.md). The earlier
pre-integration status is in [`docs/MVP_COMPLIANCE_REPORT.md`](docs/MVP_COMPLIANCE_REPORT.md). The earlier Stage 2
acceptance report (PASS / PARTIAL / FAIL, with the exact command and raw output for each line)
is in [`BUILD_STATUS.md`](BUILD_STATUS.md), and its evidence is in
[`docs/acceptance/`](docs/acceptance/).

- Accepted variations use **four verified solution methods**: iterative, recursive,
  auxiliary stack, and non-destructive rebuild. Each method is checked in the answer-key code,
  not taken on the model's word.
- Every accepted coding variation has a **real code answer key**. Prose descriptions of a
  solution are rejected.
- **PS8 Stage 3 target not met yet:** 60 variations in under 5 minutes. See
  [Known limitations](#known-limitations).
- **PS2 accuracy has not been measured against a labelled benchmark yet**, so no
  precision or recall figure is claimed.

---

## Quick start (local — recommended)

**Requirements:** Python **3.12** (3.14 has no `pydantic-core` wheels yet), Node 20+,
[Ollama](https://ollama.com).

```bash
# 1. Model runtime - 4 parallel slots roughly doubles generation throughput
ollama pull qwen2.5-coder:7b
OLLAMA_NUM_PARALLEL=4 ollama serve          # leave this running

# 2. Answer-execution sandbox (Docker; once). Without it, code answers are UNVERIFIABLE -> REVIEW
docker build -t amypo-sandbox:4 sandbox

# 3. Backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
AMYPO_GENERATION_CONCURRENCY=4 .venv/bin/python -m uvicorn backend.app.main:app --port 8000
#   API docs:  http://localhost:8000/docs
#   Health:    http://localhost:8000/api/v1/health   -> "status": "ok"

# 4. Frontend
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Keep `AMYPO_GENERATION_CONCURRENCY` at or below Ollama's `OLLAMA_NUM_PARALLEL`. If Ollama runs
without it, leave concurrency at the default of 1. Otherwise Ollama just queues the requests
and there is no speed-up.

Long generations take minutes. On a laptop, stay on AC power, turn Low Power Mode off, and
keep the machine awake (`caffeinate -i` on macOS). A sleeping Mac pauses Ollama mid-request.

## Docker

```bash
OLLAMA_NUM_PARALLEL=4 ollama serve          # on the host, model pulled as above
AMYPO_GENERATION_CONCURRENCY=4 docker compose up --build
#   UI:  http://localhost:5173     API: http://localhost:8000/docs
```

Compose also builds `amypo-sandbox:4`, the image answers are executed in (see
[Is the answer right?](#is-the-answer-right)), runs one self-test job in it, and gives the
backend the Docker socket so it can start a throwaway sandbox container per answer. The
socket gives the **backend** control of Docker; generated code never sees it. Set
`AMYPO_SANDBOX_ENABLED=false` (or remove the socket mount) to run without executing answers:
executable answers are then UNVERIFIABLE and go to REVIEW, never to PASS.

Ollama deliberately runs **on the host**, not in a container. Running a 7B model under Docker on
macOS loses GPU (Metal) acceleration. The backend reaches it at `host.docker.internal:11434`.

**Verified** on macOS (Apple M5) with Colima + Docker Engine 29.5 + Compose 5.5:

- Both images build: backend 2.72 GB (CPU-only PyTorch, with MiniLM and the entailment model
  baked in) and frontend 76 MB (nginx).
- `/api/v1/health` reports `"status": "ok"`, with the corpus loaded (150 entries), MiniLM and the
  entailment model active,
  and host Ollama reachable.
- The UI is served on `:5173`, and nginx proxies `/api` to the backend.
- `POST /api/v1/verify` through the proxy returns `misleading` for a false O(1)-space claim,
  citing the contradicting corpus entry.
- `POST /api/v1/generate` with count=3 accepted 3 of 3 (iterative, recursive, auxiliary) in
  45 s, generated by the host's Qwen through the container.

Docker Desktop works as-is. To use the free CLI-only engine on macOS instead:

```bash
brew install colima docker docker-compose docker-buildx
mkdir -p ~/.docker && echo '{"cliPluginsExtraDirs":["/opt/homebrew/lib/docker/cli-plugins"]}' > ~/.docker/config.json
colima start --cpu 4 --memory 4 --vm-type vz --mount-type virtiofs \
  --mount "$HOME:w" --mount "/Volumes/<your-drive>:w"   # the drive holding this repo
```

> **Colima only shares your home folder by default.** If the repo lives elsewhere (for example
> on an external drive under `/Volumes`), add a `--mount` for it as shown above. Otherwise the
> `./data` bind mount appears empty inside the container: the reference corpus goes missing,
> and `/health` reports `degraded` with `corpus.entry_count: 0`.

---

## Demo Mode

A local LLM will not produce a rejection followed by a successful regeneration on cue, so the
UI has a clearly labelled **DEMO scenario** mode. It is deterministic and uses the **real
pipeline**:

- **Only the model call is replaced.** Two scripted candidate outputs come from
  [`data/demo/demo_scenario.json`](data/demo/demo_scenario.json). Attempt 1 contains a
  deliberate factual error ("a recursive reversal … also uses O(1) space").
- **Everything else is production code:** parsing, PS8 validation, PS2 verification, the
  decision engine and the regeneration loop. **No score, verdict or decision is stored or
  hard-coded.** A test enforces that the scenario file contains only candidate text, and
  another fails if Demo Mode ever calls the real model.
- **Demo runs are never saved** (bank, review queue, reports, duplicate memory) and are
  labelled **DEMO** throughout the UI and in the API response (`demo: true`). They are not a
  measured benchmark result.

What the real validators compute for it (identical on every run):

```
GENERATING (attempt 1) → STRUCTURAL VALIDATION: passed → PS2: reliability 0.54, verdict misleading
→ REJECT — "contradicts the reference corpus entry 'Recursive linked list reversal space cost'
  (CLRS …): complexity O(1) versus O(n)"
→ REGENERATION (attempt 2, rejection reasons written into the prompt)
→ STRUCTURAL VALIDATION: passed → PS2: reliability 0.99, verdict trustworthy → PASS
```

### Demo steps (3–5 min)
1. **Start:** `OLLAMA_NUM_PARALLEL=4 ollama serve`, then
   `AMYPO_GENERATION_CONCURRENCY=4 docker compose up -d --build`. Open
   **http://localhost:5173** and check the header pills (ok · Ollama · MiniLM · corpus 150).
2. **Generate → Demo scenario → Run demo scenario.** Point out the DEMO
   banner. The job runs on the backend: you can switch to another section and come back.
3. **Walk the stage trace** on the card: attempt 1 passes PS8, PS2 flags the O(1)-space
   claim with the corpus source → REJECT → regeneration → attempt 2 passes PS8 and PS2
   (0.54 → 0.99) → PASS.
4. **Scroll through the validation report:** 6 PS8 checks, 6 PS2 checks, decision.
5. **Normal mode** (optional, live model): a small real run (1–3 variations) shows real
   generation. Expect about 1–2 min per variation on a laptop, and real outcomes will often be
   REVIEW rather than PASS.
6. **PS2 Verifier:** pick any verified candidate to inspect its score, verdict, flagged spans,
   claims and evidence. **Question Bank:** shared area/difficulty filters and CSV export.
   **Review Queue:** approve one item and show it arriving in the bank.
7. **Assessment** (live model): topic and subtopics, Easy/Medium/Hard 25/50/25, all four
   question types, total 4, **Verify answer keys** on. Show the metadata tags, each question's
   answer-check status (verified / unverifiable / not checked, with its method) and any
   shortfall, then export CSV or JSON. Measured: 53–63 s for 4 questions.

---

## API

The full spec is in [`openapi.yaml`](openapi.yaml), generated from the code with
`.venv/bin/python scripts/export_openapi.py`. It is also served live at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/generate` | **PS8 contract.** Seed + domain + count (≤ 60) → variations with answer keys |
| POST | `/api/v1/verify` | **PS2 contract.** Any response text → reliability score, verdict, flagged spans |
| POST | `/api/v1/generate-and-verify` | Integrated pipeline: both gates, a decision, and regeneration |
| GET | `/api/v1/domains` | 7 supported domains |
| GET | `/api/v1/health` | Ollama, embedding model, corpus and config status |
| GET | `/api/v1/questions` · `/review-queue` · `/validation-reports` · `/audit-logs` | Stored results |
| GET | `/api/v1/export?fmt=json\|csv` | Question-bank export |
| POST | `/api/v1/demo/run` | **DEMO** — deterministic reject → regenerate → pass run of the real pipeline (see *Demo Mode*) |
| GET | `/api/v1/progress/{job_id}` | Live progress of a `generate-and-verify` run that sent a `job_id` |
| POST | `/api/v1/jobs` | **Background job** (202): runs the integrated pipeline in a backend thread. Takes `subject_area` and target difficulty; the UI uses this |
| POST | `/api/v1/jobs/demo` | Demo Mode as a background job (same scripted candidates, never persisted) |
| GET | `/api/v1/jobs` · `/jobs/{job_id}` | Recent jobs; one job's status, stage, counts, live results, errors, timings and measured metrics |
| POST | `/api/v1/jobs/{job_id}/cancel` | Stop a job before its next candidate (decided candidates are kept) |
| GET | `/api/v1/validation-reports/stats` | PASS / REVIEW / REJECT counts and percentages, and the runs on record; accepts `job_id`, `since_hours` |
| GET | `/api/v1/taxonomy` | The one shared config: 15 CS subject areas (14 specific + Programming general, plus other domains) and Easy/Medium/Hard/Expert |
| POST | `/api/v1/review-queue/{id}/approve` · `/reject` | Reviewer decision: approve moves the item into the bank; reject records it as resolved |
| GET | `/api/v1/strategies` · `/demo/problematic-responses` · `/corpus/stats` | Variation strategies; PS2 demo fixtures; reference-corpus statistics |
| POST | `/api/v1/assessments/jobs` | **PS8 assessment generation** (202): topic, subtopics, Easy/Medium/Hard percentages (sum 100), total (1–60), question types (`mcq`, `fill_in_blank`, `coding`, `descriptive`), `verify_answer_keys` |
| GET | `/api/v1/assessments/jobs/{job_id}` · POST `/assessments/jobs/{job_id}/cancel` | Assessment job progress and result; cancel |
| GET | `/api/v1/assessments` · `/assessments/{id}` · `/assessments/{id}/export?format=json\|csv` | Saved assessments (tagged questions + answer keys + answer-check status) and export |

```bash
curl -X POST localhost:8000/api/v1/generate -H 'Content-Type: application/json' \
  -d '{"seed_question": "Write a function to reverse a singly linked list.",
       "domain": "programming", "count": 15}'

curl -X POST localhost:8000/api/v1/verify -H 'Content-Type: application/json' \
  -d '{"response_text": "Recursive linked list reversal always uses O(1) space."}'
```

The response fields required by the PS8 and PS2 contracts are returned exactly as specified.
Extra fields, such as `solution_method`, `structural_validation`, `rejected`, `timings_ms` and
`warnings`, are additive.

---

## How it works

1. **Seed parser.** Extracts domain, topic, core concept, question type, difficulty (a 0–1
   score) and learning objective. It works heuristically, and Qwen optionally refines it one
   field at a time.
2. **Variation planner.** Rotates **5 strategies** (scenario, parameter, constraint, structure,
   representation) and, for coding seeds, **4 solution methods**. Because 5 and 4 are coprime,
   20 variations cover every strategy × method pair once.
3. **Generation.** Qwen via Ollama in JSON mode, sent in parallel waves. Later waves are told
   what earlier waves produced, so they don't repeat it.
4. **Candidate builder.** Recovers JSON from malformed or truncated output, retries once when
   output cannot be parsed, strips code fences, and records every repair as a warning.
5. **PS8 structural validation.**
   - **Concept preserved:** checked with keyword overlap or MiniLM similarity, plus a
     data-structure anchor, so a linked-list seed cannot drift to arrays.
   - **Difficulty:** within ±0.20 of the seed.
   - **Not a duplicate:** of the seed, of this run, or of the stored bank.
   - **Not a paraphrase:** similarity to the seed ≤ 0.80, or ≤ 0.86 when the solution method
     verifiably changes.
   - **Answer key:** a coding question's key must be real code.
   - **Method:** the planned method is verified in the answer-key code.
6. **PS2 verification.** Claims are labelled factual, answer, citation, assumption, opinion or
   inference, and only the first three must be grounded. Grounding uses MiniLM similarity *and*
   keyword overlap. Contradiction detection covers Big-O mismatches, negation and numeric
   conflicts. Fabrication markers cover invented citations and suspiciously precise
   statistics. The output is a weighted reliability score, one of 5 verdicts, and flagged spans.
7. **Decision and regeneration.** A variation passes only if both gates pass. A rejected one is
   regenerated with its **exact rejection reasons** in the prompt, up to 2 times, in parallel
   rounds. A claim that cannot be verified routes to REVIEW, never to REJECT.

Every threshold lives in [`backend/app/config.py`](backend/app/config.py), and any of them can
be overridden with an `AMYPO_*` environment variable. See [`.env.example`](.env.example).

---

## Tests

```bash
docker build -t amypo-sandbox:4 sandbox   # once, for the answer-execution tests (they skip without it)
.venv/bin/python -m pytest -m "not integration"   # 1205 backend tests, no generation model needed (generation is faked)
cd frontend && npm test           # 76 UI tests (vitest + Testing Library, backend mocked)
# Known baseline failure: test_e13_harness.py::test_harness_runs_in_tests_touch_neither_frozen_inputs_nor_the_repo_runs_dir
# (frozen E1.3 test; its "runs dir does not exist" assertion is false since the E7a evaluation ran -
#  see docs/e13_eval/LABEL_CORRECTIONS.md; test_e13_harness_post_e7a.py checks the post-E7a property)
# Model-free regression gate against the E7a baseline (~5-10 min):
#   .venv/bin/python scripts/e13_replay.py --code-root . --out /tmp/replay --sandbox-image amypo-sandbox:4
```

Validation tests use the real MiniLM model. Several regression tests are built from real Qwen
outputs that exposed bugs: prose answer keys, "rebuild" answers that actually rewired the input
in place, a linked-list seed that drifted to arrays, and correct questions that PS2 wrongly
called `misleading`. Other tests prove genuine contradictions are still caught after the PS2
rules were narrowed.

---

## Keeping variations on the seed's objective

A variation may change the dimension its strategy names and nothing else. Three pieces
enforce that, none of them specific to a topic:

- **Seed Contract** (`backend/app/ps8/contract.py`): built locally for every seed. It
  records the learning objective, the task, the terms measured to carry the seed's
  concept, any technology the seed names, and its stated constraints.
- **Strategy contracts** (`backend/app/ps8/strategies.py`): each strategy states the one
  dimension it varies, what it may change, and what no strategy may change. A solution
  method is only planned for seeds it applies to.
- **PS8 checks** (`backend/app/ps8/validation/validators.py`): a candidate that no longer
  contains the contract's required elements fails as "learning objective changed" and is
  regenerated with that reason. It can end in REVIEW, never in PASS.

Measured on 10 seeds across 10 domains with the real model: questions about a different
task went from 8 of 50 to 0 of 50. Details, costs and what is still wrong are in
[`docs/drift_eval/RESULTS.md`](docs/drift_eval/RESULTS.md).

---

## How PS2 decides a generated question

PS2 used to hold every sentence of a generated question to source grounding, which sent
almost every candidate to REVIEW. It now separates what a question says into:

- **instructions, premises, examples and descriptions of the candidate's own solution**,
  which assert nothing about the world and are not fact-checked (a stated complexity is
  still compared with the corpus wherever it appears);
- **general factual statements**, which are checked against the reference corpus by a local
  entailment model: a corpus sentence about the same subject must entail the claim for it
  to count as supported, and a contradicting one makes it contradicted.

Measured on real generations, PASS went from 1 of 50 to 22 of 50 on the main seeds and from
5 of 50 to 19 of 50 on held-out seeds. On a labelled set, 1 of 22 wrong statements passes.
Details and limits: [`docs/drift_eval/REVIEW_FIX_RESULTS.md`](docs/drift_eval/REVIEW_FIX_RESULTS.md).

---

## Is the answer right?

PS8 checks the question and PS2 checks its statements against the corpus. Neither runs the
answer. A question can pass both while its answer key is wrong, for example an `is_prime`
that returns `True` for 1. The answer validator (`backend/app/answers/`) runs after PS8
has passed the question and PS2 has found nothing actively wrong:

| Answer | How it is checked | Result |
|---|---|---|
| Python code | run, with an independent reference, on the same inputs in the sandbox; class answers are driven operation by operation | PASS / FAIL / UNVERIFIABLE |
| SQL | the answer's query and a reference query run on the same in-memory SQLite datasets | PASS / FAIL / UNVERIFIABLE |
| Mathematics | the stated result is compared with an independent SymPy calculation (`simplify(a - b) == 0`) | PASS / FAIL / UNVERIFIABLE |
| Explanation | every statement in the answer must be confirmed by PS2's corpus evidence; any contradiction fails | PASS / FAIL / UNVERIFIABLE |
| Java, C/C++, JavaScript, HTML/CSS | not executed in this version | UNVERIFIABLE |

**Where expected outputs come from.** Not from the generator. A separate model call sees
only the question (and, for code, the signature to match) and writes its own solution plus
test inputs, never outputs. Expected outputs are what that reference returns when executed.
If the answer and the reference disagree, a second reference decides, and a third is asked
when the first two disagree with each other. The answer FAILs only when the first reference
and another one agree with each other and not with it. A reference that sides with the answer
does not upgrade it to PASS (references and answers can share a bug): those inputs stay
UNVERIFIABLE. The generator's own listed test cases are also checked, and a wrong expected
output is a FAIL. As of this README, the checker also tests explicit requirements in the
question ("the input must stay unchanged", "return the result") and uses the question's own
linked-list node class on both sides; current figures are in
[`docs/INTEGRATION_COMPLIANCE_REPORT.md`](docs/INTEGRATION_COMPLIANCE_REPORT.md).

**Premise.** A "find the error" question is only valid if its material really is wrong.
The material the question gives (code, a query, or a result it attributes to someone) is
checked against the same reference as the answer. If the material is correct, the premise
is false: the question is rejected and regenerated, and it never PASSes. If the claim
cannot be checked, the question goes to REVIEW. See `backend/app/answers/premise.py`.

**Decision.** Answer FAIL → REJECT. If the question itself passed, only the answer is
repaired: the question is kept word for word, and the repair prompt carries the executed
evidence ("fails 2 of 10 inputs; input [0]: expected false, the answer produced true").
UNVERIFIABLE turns a would-be PASS into REVIEW. Demo Mode records answers as SKIPPED, so
its REJECT → regeneration → PASS story does not depend on Docker.

**Isolation.** Generated code never runs on the host or in the backend container. Each check
gets a new container from `amypo-sandbox:4` (`:3` is the image before candidate/reference isolation; `:2` is kept only to reproduce the E7a evaluation) with:

- no network, no mounts and an empty environment;
- all capabilities dropped, `no-new-privileges`, and user 10001;
- a read-only root and a 16 MB `noexec` `/tmp`;
- 256 MB of memory, 1 CPU and at most 64 processes.

Inside it, each run is a separate `python -I` process with CPU, memory, file-size and
open-file limits, plus a 4 s per-input timeout. The container is deleted afterwards. SQL
runs in in-memory SQLite inside the same sandbox and never touches any other database.

**Measured** on 10 seeds × 5 candidates per set, with the real model, before and after
(details: [`docs/answer_eval/RESULTS.md`](docs/answer_eval/RESULTS.md)):

- Of the 50 candidates the pipeline PASSed **without** answer checking, 26 answers are
  verified correct, 18 cannot be verified (HTML, explanations the corpus cannot
  confirm), and 6 fail. Of those 6, 2 are real defects, 3 are debatable and 1 was a
  checker bug, since fixed.
- **With** answer checking, every PASS carries a verified answer. That is 30 PASS in
  100 candidates (main 13, held-out 17), compared with 50 in 100 without checking. The
  difference is mostly explanations the corpus cannot fully confirm, which now go to
  REVIEW.
- Execution: 195 of 206 test inputs passed and 3 failed; the other 8 were unsettled
  disagreements, left UNVERIFIABLE. There were 0 timeouts. 9 answers were repaired with
  the question kept.
- Cost: 9–11 s per candidate, almost all of it the independent reference's model call;
  sandbox execution is under 2 s. Throughput fell from 1.31–1.62 to 0.92–1.04
  candidates per minute.

---

## Assessment generator

The **Assessment** page (and `POST /api/v1/assessments/jobs`) builds a whole question set
rather than variations of one seed. Code: `backend/app/ps8/assessment.py`,
`backend/app/api/routes_assessment.py`, `frontend/src/pages/Assessment.jsx`.

- **Input:** topic, optional subtopics, subject area, Easy / Medium / Hard percentages (must
  sum to 100), total 1–60, question types `mcq`, `fill_in_blank`, `coding`, `descriptive`,
  and `verify_answer_keys`.
- **Generation:** the total is split into slots (difficulty × type × subtopic); each slot is
  one JSON call to the local model, run with `AMYPO_GENERATION_CONCURRENCY` in parallel.
  Every question is tagged with topic, subtopic, difficulty and type.
- **Deterministic validation:** an MCQ needs 4 distinct options and a key naming exactly one;
  a fill-in needs a blank; a coding key must contain code; a descriptive key must not be a
  stub; no near-duplicates within the set.
- **Answer-key check:** MCQ and fill-in by an independent model call that answers **without**
  the key; coding by execution in `amypo-sandbox:4` against an independent reference;
  descriptive by PS2 against the corpus. Status: verified / unverifiable / not checked.
- **A key that fails its check is regenerated** with the reason (max 2 retries). If it keeps
  failing, the slot is excluded and listed in `summary.shortfall`; the set is never padded.
- **Storage and export:** `data/assessments.json` keeps the last 50;
  `GET /api/v1/assessments/{id}/export?format=json|csv` (CSV cells are guarded against
  spreadsheet formula injection).

Measured live (compliance report): 4 questions of 4 types with key checks in 53–63 s,
distribution 1/2/1 for 25/50/25, an invalid distribution rejected with 422, 0 failed keys
delivered.

---

## Model benchmark

`scripts/benchmark_models.py` runs two or more Ollama models through the identical pipeline
(same seed, count, temperature, PS8 and PS2) and records timings and quality. The measured
Qwen2.5-Coder 7B vs Mistral 7B comparison, with its conditions and limits, is in
[`docs/benchmark/RESULTS.md`](docs/benchmark/RESULTS.md). Qwen remains the default.

---

## Known limitations

- **Speed: 60 variations in under 5 minutes is not met on this hardware.** An earlier 60-variation
  run took 30 minutes on an M5 laptop (15 minutes of first attempts, 15 of retries). Measured on
  an Apple M5 (16 GB) with qwen2.5-coder:7b: ~24 tokens/s for one request, ~33 tokens/s
  aggregate with 4 parallel slots. 60 accepted variations need ~20,000 (ideal) to ~41,000
  (measured) output tokens, i.e. ≥ 10 min of pure decoding at best; mistral:7b is not faster.
  Set `AMYPO_GENERATION_CONCURRENCY` to Ollama's `OLLAMA_NUM_PARALLEL` (both 4) and run demos
  on AC power with nothing else using Ollama.
- **Diversity runs out at scale.** At 60 variations of one seed, most rejections are
  near-duplicates of other variations (11 of 14 final rejects had that reason), so 46 of 60
  were accepted.
- **Solution methods exist for coding questions only.** Other domains vary by framing strategy
  alone.
- **Answer verification is not perfect.** Python, SQL and maths answer keys are checked by
  execution against independent references (see *Is the answer right?*); explanations only
  through PS2 grounding. On the E7a regression set (72 known-wrong, 41 known-correct answers,
  replayed model-free), the current checker gives 1/72 false PASS, 0/41 spurious FAILs and
  59/72 wrong answers detected. The remaining false PASS is a SQL reference that repeats the
  answer's bug; three input-coverage cases are now caught by answer-blind added inputs. Unsupported
  inputs stay UNVERIFIABLE (→ REVIEW), never PASS.
- **Explanation-type questions still mostly end in REVIEW.** Their answer keys are paragraphs
  of factual prose, and a paragraph passes only if the 150-entry corpus confirms every
  checkable sentence in it. A topic the corpus does not cover always goes to REVIEW.
- **The entailment model is small.** It does not see attributes swapped between two concepts
  ("classification predicts a continuous value…"), which is 1 of the 22 wrong statements in
  the test set that still passes.
- **Hallucination detection is heuristic**, an explainable signals-based proxy rather than a
  trained classifier. It has not been measured against a labelled benchmark yet.
- **Difficulty** is estimated from linguistic and structural cues, not learned from human
  ratings.
- **Cold start.** The first MiniLM load takes up to about 20 s. The server warms it in the
  background at startup.
- **Assessment answer checks are evidence, not proof.** The MCQ / fill-in "independent solver"
  is the same 7B model called without the key. Coding keys in languages other than Python are
  not executed (unverifiable).
- **Complexity checking is rule-based.** Big-O terms are compared per dimension (time vs
  space) between statements about the same subject and the same approach (recursive vs
  iterative), so "O(log n) time" is now caught against "O(n) time" even when both mention
  O(1) space. Complexities stated in words ("linear time") or in unusual phrasing are not
  parsed.
- **Demo Mode is scripted at the model call.** It demonstrates the real validation and
  regeneration logic, not the model's own ability to produce and correct an error.
- **A detected contradiction caps the reliability score at 0.54**, inside the `misleading`
  band, so verdict and score always agree (`unverifiable`, which is evidence-based, is the one
  documented exception). As a result, contradicted responses score lower than they did
  before this rule.
- **PS2 can miss a logically impossible question.** For example, it did not flag "no local
  variables *and* constant recursion depth" for recursive reversal.
- **A few variations of short seeds are still rejected as too similar.** The prompt now
  says how each strategy's question must open, which took final PS8 passes from 38 to 44
  of 50 and halved regenerations (41 to 21). Six finals still score above the similarity
  limit against the seed even though they are not copies of it.
- **A concept described but never named is sent back for regeneration.** "Email addresses
  that appear more than once" is flagged for a seed about "duplicate" addresses.
- **Jobs are held in memory.** A backend restart loses job and assessment-job records (the last
  50 are kept); saved assessments persist in `data/assessments.json`.
  Candidates themselves are persisted as before. Records created before the shared
  taxonomy have no `subject_area`, so they only appear under the "All" filter.
- **Subject areas are labels.** All 15 CS areas run through the `programming` PS8/PS2 rules;
  the area is recorded and filtered on, but PS2's corpus is not area-specific.
- **Browser UI validation is partial.** The full workflow was exercised in Chrome (see the
  development log). A regeneration ending in **PASS** was not observed in the browser runs:
  the ones seen ended in REVIEW. The Assessment page is covered by UI tests with a mocked API
  only; it has not been checked in a live browser.

---

## Development log — what has been done

Work since the first Stage 2 build, in order. Every result was measured on real model output;
details and raw evidence are in [`BUILD_STATUS.md`](BUILD_STATUS.md) and
[`docs/MODEL_CARD.md`](docs/MODEL_CARD.md).

**1. First real generation run.** The first run of `/generate` against Qwen2.5-Coder 7B
produced 9/15 accepted, with 5 variations lost without any warning and most answer keys
describing a solution rather than giving one.

**2. PS8 reliability fixes.**
- **Unparseable output** is retried once, and every dropped variation is now reported in
  `warnings` instead of disappearing.
- **Answer keys:** the prompt requires real code for coding questions, and a new validator
  rejects answer keys that only describe a solution.
- **`/generate` now regenerates** rejected variations from their exact rejection reasons (up
  to 2 retries), like `/generate-and-verify` already did. This took the count=15 run from 6 to
  15 accepted.
- **Transient Ollama 5xx errors** are retried instead of aborting the batch, and Ollama's own
  error text is included in the message.
- **A JSON parser bug was fixed.** A ```` ```python ```` block inside a valid JSON answer was
  mistaken for a fenced response. It affected about 1 in 7 model calls, each costing a retry.

**3. Speed.**
- The model no longer echoes metadata back (−27% output tokens per variation).
- Variations and retries run in parallel waves (`AMYPO_GENERATION_CONCURRENCY`, matched to
  Ollama's `OLLAMA_NUM_PARALLEL=4`).
- 15 variations went from 890 s (Low Power Mode, one request at a time) to 370 s (AC power, 4
  parallel requests).
- Measured causes of slow or hung runs, both environmental rather than code: macOS Low Power
  Mode and the Mac sleeping mid-run.

**4. Solution-method variation.**
- A second axis alongside the 5 strategies: iterative, recursive, auxiliary stack/array, and
  non-destructive rebuild.
- Each method is **verified in the answer-key code**, ignoring test scaffolding. For example,
  "recursive" must call itself inside its own body, and "rebuild" must copy values into new
  nodes without rewiring the input.
- A verified method change may be up to 0.86 similar to the seed.
- Fixes that came from reading real output:
  - two "rebuild" answers were really in-place, so the check was tightened;
  - Qwen could not write a rebuild until the prompt showed the exact pattern;
  - a linked-list seed drifted to an array question, so a data-structure anchor was added.

**5. Submission deliverables.**
- README
- [`openapi.yaml`](openapi.yaml), generated from code by `scripts/export_openapi.py`
- architecture diagram (SVG / PNG / PDF)
- model card and one-page summary
- `.env.example`
- Dockerfiles, nginx config and `docker-compose.yml`

**6. Docker, verified end to end.**
- Installed Colima + Docker Engine; built both images.
- Two bugs fixed:
  - a missing `frontend/.dockerignore` would have copied macOS `node_modules` into the Linux
    build;
  - Colima did not share `/Volumes`, so the container had no reference corpus (`/health`
    showed `degraded`).
- Health `ok`; generation and verification confirmed through the containers.

**7. Stage 2 acceptance test.** A full requirement-by-requirement run against the Docker stack.
It exposed a real defect: PS2 labelled 6 of 10 correct generated questions `misleading`.

**8. PS2 false-positive fix** (PS2 layer only, no architecture change):
- Code lines are masked before claim extraction.
- A negation only counts as a contradiction if both statements say the same thing.
- The polarity check is done clause by clause.
- "without" is no longer treated as a negation.
- Scenario framing ("You are developing…") is classified as an assumption.
- **Result:** the same 10 questions went to **0 `misleading`**, and all problematic fixtures
  are still caught. 10 regression tests were added.

**9. Acceptance re-run on the rebuilt stack.** The container code was confirmed identical to
the repo (SHA-256). The results in [`BUILD_STATUS.md`](BUILD_STATUS.md) come only from this
run: 10/10 generated and accepted, duplicate rate 0.0, 0/10 `misleading` on the original
questions, 1/10 on new questions (the remaining false positive listed above), 183 tests
passing.

**10. Browser UI, question bank, review queue, validation reports.**
- **Real generation progress.** `/generate-and-verify` accepts a `job_id`, and the UI polls
  `/progress/{job_id}`. It shows the variation being generated or regenerated, the reason the
  previous attempt was rejected, and each decision as it happens.
- **Candidate cards** show the question, strategy, solution method, difficulty, answer key, a
  full PS8 + PS2 validation report, similarity to the seed and to the nearest duplicate,
  reliability, hallucination probability, verdict, flagged spans, evidence, the exact reason
  for a REJECT or REVIEW, and an attempt timeline (Attempt 1 REJECT → … → final decision).
- **Question Bank:** search plus domain, difficulty, strategy and method filters; reliability,
  verdict and validation status; JSON and CSV export (CSV now includes method, status and
  attempts).
- **Review Queue:** each item shows its reason, reliability, flagged spans, evidence, attempt
  count and regeneration history, with **Approve** (moves it to the bank) and **Reject**.
- **Validation Reports tab:** every stored decision as a ✓/✗ checklist (6 PS8 checks,
  6 PS2 checks, decision).
- **The last code false positive in PS2 was fixed.** Every `#` / `//` comment line is now
  masked, including numbered ones such as `# 1. …`.
- **Verified in Chrome against the Docker stack:**
  - seed → 10 variations with live progress → 10 cards (2 PASS, 8 REVIEW, 8 regenerations)
    with reports, timelines and reasons;
  - both PASS questions appear in the bank;
  - filters and exports work;
  - one REVIEW item approved (it appeared in the bank as "approved by human reviewer") and
    one rejected;
  - the reports tab lists all 10.
- **Tests:** 193 passing (7 new, covering progress, persistence, review actions and the
  comment fix).

---

## Submission checklist

| # | Item | Where | Status |
|---|---|---|---|
| 1 | Git repository with commit history | this repo | ✅ |
| 2 | README with setup and run instructions | this file | ✅ |
| 3 | Dockerfile / docker-compose.yml | [`Dockerfile`](Dockerfile), [`frontend/Dockerfile`](frontend/Dockerfile), [`sandbox/Dockerfile`](sandbox/Dockerfile), [`docker-compose.yml`](docker-compose.yml) | ✅ verified end to end on an earlier build; current code: `docker compose build` exit 0, startup not re-run |
| 4 | OpenAPI spec | [`openapi.yaml`](openapi.yaml) | ✅ generated from code |
| 5 | Architecture diagram (PNG / PDF) | [`docs/architecture.png`](docs/architecture.png), [`.pdf`](docs/architecture.pdf) (source [`.svg`](docs/architecture.svg)) | ✅ includes answer verification and the assessment generator |
| 6 | Model / technique card | [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md) | ✅ |
| 7 | Evaluation report from the provided harness | — | ❌ harness not yet received |
| 8 | 3–5 minute demo video | — | ❌ not recorded |
| 9 | One-page summary | [`docs/SUMMARY.md`](docs/SUMMARY.md) | ✅ |

---

## Project layout

```
backend/app/
  api/          FastAPI routes (PS8, PS2, pipeline, storage, health, jobs, assessments)
  ps8/          seed parser, strategies, methods, planner, prompt builder,
                generation engine, candidate builder, validation/,
                assessment.py (assessment generator)
  ps2/          response analyzer, source verification, contradiction,
                hallucination detector, reliability scoring
  answers/      answer validation: sandbox driver, independent references, validators,
                premise check, input format, requirement checks
  decision/     PASS / REVIEW / REJECT engine
  core/         Ollama client, embeddings, storage, timing
  config.py     every threshold and setting (AMYPO_* env overrides)
backend/tests/  pytest suite
sandbox/        the answer-execution image (Dockerfile + runner.py)
frontend/       React + Vite GENVA UI (Overview, Generate, Assessment, PS2 Verifier,
                Review Queue, Question Bank, Reports)
data/           reference corpus, demo fixtures, JSON stores
docs/           architecture diagram, model card, one-page summary,
                INTEGRATION_COMPLIANCE_REPORT.md (current status), PS2/PS8 traceability,
                phase3/ (specialist reports), MVP_COMPLIANCE_REPORT.md (earlier), evaluation evidence
docs/acceptance/  raw evidence for the Stage 2 acceptance test
BUILD_STATUS.md requirement-by-requirement acceptance report
openapi.yaml    generated API spec
```
