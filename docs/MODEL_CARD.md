# Model / Technique Card — GENVA (PS8 + PS2)

HackWithAMYPO 2026 · Stage 2 · Team Code Titans

Current measured results and the requirement-by-requirement status are in
[`INTEGRATION_COMPLIANCE_REPORT.md`](INTEGRATION_COMPLIANCE_REPORT.md), the source of truth if anything here
disagrees with it. Answer-verification details below are as of that report; that part of the
code is still being improved.

## 1. Approach

The system is a pipeline of gates. Nothing is trained or fine-tuned: the behaviour comes from
off-the-shelf local models, controlled prompting, transparent rule-based validation and
**execution** of generated answers in an isolated sandbox. Every rule and threshold is
inspectable in `backend/app/config.py`.

| Stage | Technique |
|---|---|
| Seed parsing | Heuristic extraction (domain keywords, difficulty cues), optionally refined per field by the LLM |
| Variation planning | Round-robin over 5 framing strategies × 4 solution methods (coding). Coprime cycles, so all 20 pairs appear before any pair repeats. A seed contract records what no variation may change |
| Generation | Qwen2.5-Coder 7B via Ollama, JSON mode, temperature 0.85. Parallel waves, each told what earlier waves produced |
| Structural validation (PS8) | Concept (keyword overlap OR MiniLM similarity, plus a data-structure anchor), difficulty (±0.20), duplicates (Jaccard + MiniLM vs seed, run and bank), paraphrase ceiling (0.80, or 0.86 for a verified method change), answer key (must be code for coding questions), method (verified in the answer-key code), learning objective kept |
| Reliability verification (PS2) | Claim segmentation and typing; grounding by MiniLM similarity **and** keyword overlap against a local corpus, decided by a local entailment model; contradiction rules (Big-O, antonyms, negation, numbers, polarity); fabrication markers (invented citations, over-precise statistics, absolutes); weighted reliability score → 5 verdicts + flagged spans with reasons |
| Answer verification | Python and SQL answers run in a throwaway `amypo-sandbox:4` container against an **independent reference** written by a separate model call that never sees the answer; maths results compared with an independent SymPy calculation; explanations through PS2 evidence (§2.3) |
| Decision | PASS only if every gate passes. Answer FAIL → REJECT; unverifiable claim or answer → REVIEW. Failures are regenerated with their exact reasons, ≤ 2 retries |
| Assessment generation (PS8) | Topic → slots (difficulty × type × subtopic) → one JSON model call per slot → deterministic validation → answer-key check → regenerate (≤ 2 retries) or report as shortfall (§2.4) |

## 2. Components

### 2.1 Variation generator (PS8)
`backend/app/ps8/` — seed parser, strategies, methods, planner, prompt builder, generation
engine, candidate builder, `validation/`. Endpoints `POST /api/v1/generate`,
`/generate-and-verify` and background `/jobs`; up to 60 variations per seed.

### 2.2 Reliability verifier (PS2)
`backend/app/ps2/` — response analyzer, source verification, contradiction detection,
hallucination detector, reliability scoring. Endpoint `POST /api/v1/verify`: reliability
score, hallucination probability, verdict (trustworthy / partially reliable / misleading /
fabricated / unverifiable), flagged spans with reasons, evidence and recommendations.

### 2.3 Answer verification
`backend/app/answers/` — validator, independent references, premise check, input format,
requirement checks, sandbox driver; `sandbox/` holds the image.

- **Independent references.** A separate model call sees only the question (and the signature
  to match) and writes its own solution plus test inputs, never outputs. Expected outputs are
  what that reference returns when executed. A FAIL needs two independent references that
  agree with each other and not with the answer (a third is asked when the first two
  disagree); a reference that sides with the answer does not by itself upgrade it to PASS.
- **Explicit requirement checks** (E1.3 Stage A): when the question says the input must stay
  unchanged or a result must be returned, that is checked directly.
- **Question-defined node classes:** linked-list questions use the question's own node class
  (custom field and pointer names) on both the answer and the reference side.
- **Maths extraction and decision fixes:** "decrease by 2" is not read as a result, and a wrong
  opening result is not rescued by a correct conclusion.
- **Sandbox:** every check gets a new container from `amypo-sandbox:4` with no network, no
  mounts, an empty environment, all capabilities dropped, a read-only root, a non-root user,
  256 MB memory, 1 CPU and ≤ 64 processes. `amypo-sandbox:2` is kept only to reproduce the
  E7a evaluation.

### 2.4 Assessment generator (PS8)
`backend/app/ps8/assessment.py`, `backend/app/api/routes_assessment.py`, UI page
`frontend/src/pages/Assessment.jsx`. Endpoints: `POST /api/v1/assessments/jobs`,
`GET /api/v1/assessments/jobs/{id}`, `POST /api/v1/assessments/jobs/{id}/cancel`,
`GET /api/v1/assessments`, `GET /api/v1/assessments/{id}`,
`GET /api/v1/assessments/{id}/export?format=json|csv`.

- **Inputs:** topic, subtopics, Easy / Medium / Hard percentages (must sum to 100), total
  1–60, question types `mcq`, `fill_in_blank`, `coding`, `descriptive`, `verify_answer_keys`.
- **Output:** questions tagged with topic, subtopic, difficulty and type, each with an answer key
  and an answer-check status (`verified`, `unverifiable`, `not_checked`).
- **Deterministic validation:** MCQ has 4 distinct options and the key names exactly one;
  fill-in has a blank; a coding key contains code; a descriptive key is not a stub; no
  near-duplicate within the set.
- **Answer-key checks:** MCQ and fill-in by an independent model call that answers **without**
  the key; coding by sandbox execution against an independent reference (§2.3); descriptive
  by PS2 against the corpus.
- **Failure handling:** a key that fails its check is regenerated with the reason (max 2
  retries); if it keeps failing, the slot is excluded and listed in `summary.shortfall`. The set
  is never padded, so a delivered question never carries a failed key.
- **Storage:** `data/assessments.json` (last 50 assessments); jobs are held in memory.

## 3. Models and configuration

| Model | Role | Details |
|---|---|---|
| **Qwen2.5-Coder 7B Instruct** (`qwen2.5-coder:7b`, default) | Question, answer-key and assessment generation; independent references; MCQ / fill-in solver; optional seed-field refinement | Via Ollama; Q4_K_M quantisation, 4.7 GB on disk (`ollama list`), 7.6 B parameters. Open weights; no paid API |
| **Mistral 7B** (`mistral:7b`, benchmarked alternative) | Not used by default | 4.4 GB on disk. Not faster than Qwen in our benchmark (more tokens for the same output; one truncated JSON) |
| **all-MiniLM-L6-v2** (sentence-transformers) | Embeddings for similarity, duplicates and PS2 grounding | 22 M parameters, 384-dim vectors, CPU. Baked into the Docker image |
| **cross-encoder/nli-MiniLM2-L6-H768** | PS2 entailment: does a corpus sentence support or contradict a claim | Local, CPU. Baked into the Docker image |

A deterministic lexical vectoriser is the fallback if MiniLM cannot load, and
`/api/v1/health` reports which backend is actually active.

| Setting | Default | Meaning |
|---|---|---|
| `AMYPO_OLLAMA_MODEL` | `qwen2.5-coder:7b` | Generation model |
| `AMYPO_OLLAMA_HOST` | `http://localhost:11434` | Ollama endpoint (`host.docker.internal:11434` in Compose) |
| `AMYPO_GENERATION_CONCURRENCY` | `1` | Parallel generation requests (variations and assessment slots). Set to 4 together with `OLLAMA_NUM_PARALLEL=4` on the Ollama server; above Ollama's slots it only queues |
| `AMYPO_SANDBOX_IMAGE` | `amypo-sandbox:4` | Answer-execution image (reference runs first; the candidate cannot read or forge it) |
| `AMYPO_SANDBOX_ENABLED` | `true` | `false` → executable answers become UNVERIFIABLE (→ REVIEW), never PASS |
| `AMYPO_REFERENCE_MODEL`, `AMYPO_REFERENCE_TIEBREAK_MODEL` | empty (= generation model) | Models for the independent references |

Every other threshold is a field of `backend/app/config.py` and can be overridden the same
way (`AMYPO_` + field name).

### Configuration data (no training data)

- **Prompts:** `backend/app/ps8/prompt_builder.py` (variations: system prompt, per-strategy and
  per-method instructions, a regeneration prompt quoting the exact rejection reasons) and
  `backend/app/ps8/assessment.py` (assessment slots).
- **Strategies and methods:** `ps8/strategies.py`, `ps8/methods.py`. Each method has
  code-evidence checks; for example, "recursive" requires a function that calls itself within
  its own body, with test code excluded.
- **Domains:** 7 PS8 domains in `ps8/domains.py`; the shared taxonomy (`backend/app/taxonomy.py`)
  adds 15 computer-science subject areas.
- **Reference corpus:** `data/reference_corpus.json`, **150 hand-written entries** with named
  sources. This is our own corpus, **not** the organiser-provided verified datasets, which
  have not been received.

## 4. Evaluation — what has actually been measured

Hardware: Apple M5, 16 GB unified memory, AC power, Ollama with `OLLAMA_NUM_PARALLEL=4`,
`AMYPO_GENERATION_CONCURRENCY=4`, model `qwen2.5-coder:7b`.

### 4.0 Current (Phase 3 integrated build, AC power; from `INTEGRATION_COMPLIANCE_REPORT.md`)

| Measurement | Result |
|---|---|
| `/generate`, concurrency 4 | count 10 → 5 accepted in 432 s; count 20 → 13 accepted in 897 s; 19–25 tok/s aggregate |
| 60 variations in < 5 min (PS8 target) | **Not met** (≈ 69 min at the measured rate; needs ≈ 60 tok/s) |
| Assessment | 20 questions in 181 s (18 delivered); hand-checked keys ≈ 70 % correct |
| `/verify` (PS2) | warm 6.5–51 ms (32 words), ≈ 237 ms (1,967 words); first call after start-up 10.3–11.4 s |
| Answer verification, E7a regression replay on `amypo-sandbox:4` | false PASS 1/72, spurious FAIL 0/41, detection 59/72 (unchanged from `:3`) |
| Tests | backend 1509 pass + 1 xfail + 1 frozen-baseline failure (documented); frontend 78 pass |

### 4.1 Before the Phase 3 integration (from `MVP_COMPLIANCE_REPORT.md`, kept for history)

| Measurement | Result |
|---|---|
| Model throughput | ~24 tok/s single request; ~33 tok/s aggregate at 4 parallel; time to first token 2.3–2.6 s |
| `/generate`, 10 requested | 7 accepted in 526–582 s, duplicate rate 0.0 |
| 60 variations in < 5 min (PS8 target) | **Not met.** 60 accepted variations need ~20,400 (ideal) to ~40,900 (measured) output tokens → ≥ 10.3 min of pure decoding at best |
| Assessment, 4 questions of 4 types, answer keys checked | 53–63 s; distribution 1/2/1 for 25/50/25; invalid distribution → 422; JSON/CSV export; 0 failed keys delivered |
| Integrated job, 2 candidates (PS8 + PS2 + answer execution) | 150–245 s |
| `/verify` (PS2) | 8–572 ms per response (limit < 10 s) |
| Answer verification on the E7a regression set (model-free replay of recorded responses, `amypo-sandbox:3`; 72 known-wrong, 41 known-correct answers) | false PASS **12/72 → 1/72**; spurious FAIL **3/41 → 0/41**; wrong answers detected **44/72 → 59/72** |
| Tests | backend 1205 (1204 pass; 1 frozen-baseline failure, documented); frontend 76 pass |

### 4.2 Earlier runs (kept for history)

Seed *"Write a function to reverse a singly linked list."*, same hardware, earlier code:

| Measurement | Result |
|---|---|
| `/generate` count=15 | 14 / 15 accepted, duplicate rate 0.0, 370 s |
| `/generate` count=60 | 46 / 60 accepted, duplicate rate 0.0, 1818 s (30.3 min); 11 of 14 final rejects were near-duplicates of other variations |
| Throughput in macOS Low Power Mode | 11.7 tok/s single request; 20.3 tok/s total with 4 slots |

**Not measured:** PS2 precision, recall and false-positive rate on a labelled benchmark (the
organiser benchmark and evaluation harness have not been received); difficulty agreement
with human raters; duplicate rate at 60 variations in the current code.

## 5. Known limitations

- **Speed.** 60 variations in under 5 minutes is not met on this hardware with the installed
  models; `mistral:7b` is not faster. It needs a smaller/faster model or a GPU server.
- **Answer verification is not perfect.** 1/72 false PASS remains on the regression replay: a SQL
  reference that repeats the answer's bug. Three input-coverage cases are now caught by answer-blind
  added inputs (UNVERIFIABLE in the model-free replay, FAIL live once a second reference agrees).
  The "zero false PASS" target is not met.
- **The MCQ / fill-in "independent solver" is the same 7B model** called without the key:
  agreement is evidence, not proof.
- **Fabricated citations:** a named source cited with a precise figure that no trusted text mentions
  is classified `fabricated`. A real report missing from the local corpus is therefore also called
  `fabricated` unless it is supplied as `source_context`.
- **Java, C/C++, JavaScript and HTML/CSS answers are not executed** (UNVERIFIABLE → REVIEW).
- **The corpus is thin outside its 150 entries**, so correct claims on uncovered topics come back
  `unverifiable` and go to REVIEW (by design: a gap in the corpus is not evidence of falsehood).
- **Hallucination detection is heuristic** and can be fooled by fluent fabrications that avoid
  the rule patterns.
- **Difficulty** comes from text cues rather than human-calibrated ratings.
- **Solution-method variation exists for coding questions only.**
- **Jobs and assessment jobs live in memory** (lost on restart); saved assessments and
  candidates persist.
- **UI verified with mocked APIs** in this round; no live browser pass recorded in the
  compliance report.

## 6. Resource footprint

| Resource | Usage |
|---|---|
| Disk | Qwen 7B Q4_K_M 4.7 GB (Mistral 7B 4.4 GB if pulled) · MiniLM + entailment model, a few hundred MB · Python env (CPU PyTorch) ~1–2 GB · backend image 2.72 GB · `amypo-sandbox:4` (Python 3.12 slim + SymPy) |
| Memory (measured, loaded in Ollama) | qwen2.5-coder:7b **5.45 GB**; mistral:7b **6.62 GB** — on a 16 GB Apple M5 · backend with MiniLM loaded, a few hundred MB · each sandbox container ≤ 256 MB |
| Compute | Apple GPU via Metal for the LLM; CPU for MiniLM, the entailment model and the sandbox. No discrete GPU required |
| Network | None at runtime once the models are pulled |
| Cost | Zero. No paid API calls anywhere |
