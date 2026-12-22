# GENVA — Judge Preparation Guide

> **What this is:** a complete, source-checked explanation of GENVA for a live hackathon judging session.
> **Built from:** the code on branch `feature/genva-motion-refinement` at commit `79721d5` (frontend `b861bf9`), the backend
> under `backend/app/`, the React app under `frontend/src/`, `docker-compose.yml`, `data/demo/*`, and the team's documents
> in `docs/` and `README.md`.
> **Date prepared:** 2026-12-21.

## How to read the labels in this guide

| Label | Meaning |
|---|---|
| **[Code]** | Read directly in the source code. File paths are given so you can open them if a judge asks. |
| **[Live 2026-12-21]** | Run today against the running backend, which was using an **isolated copy** of the data. Production data was not touched. |
| **[Documented]** | A measured result the team wrote in `docs/` (mainly `docs/DEMO_SCRIPT.md` and `docs/INTEGRATION_COMPLIANCE_REPORT.md`). Not re-measured today. Quote it as "our measurement on an Apple M5 laptop with 16 GB". |
| **[Not verified]** | Could not be checked. Do not present it as fact. |

> **Naming note.** The product is called **GENVA** in the UI. Inside the code, the API title and older documents, it is still
> called **AMYPO** or **"Code Titans — PS8 + PS2 Question Trust Pipeline"**. If a judge opens `/docs` (Swagger) or a report and
> sees "AMYPO", say: *"AMYPO was our internal project name; GENVA is the product name."*

---

# SECTION 1 — PROJECT UNDERSTANDING

## 1.1 What GENVA is

GENVA is a **local, self-hosted web application** that **generates educational questions with an AI model, then checks whether
those questions and their answers can be trusted** before they reach a learner. It joins two problem statements into one pipeline:

- **PS8 — Curriculum-aligned question generation:** turn one "seed" question into many controlled variations, or build a whole
  assessment (topic, subtopics, difficulty mix, question types) with an answer key.
- **PS2 — Hallucination detection and reliability scoring:** break AI text into claims, compare each claim with a trusted local
  reference corpus, detect contradictions and invented facts, and produce a reliability score, a hallucination probability and
  a verdict.

Everything runs on the laptop:
- the language model (Qwen2.5-Coder 7B) runs in **Ollama** on the host;
- the verification models (the MiniLM embedding model and an NLI cross-encoder) run on the CPU inside the backend container;
- code answers run inside a locked-down **Docker sandbox**.

**No paid or cloud AI API is used anywhere.** **[Code]** `backend/app/main.py` (DESCRIPTION), `backend/app/core/ollama_client.py`.

## 1.2 The problem it solves

Teachers and training platforms want **many fresh questions** (so students cannot share answers) and they want them **quickly**.
Large language models can write questions fast, but they:

1. **hallucinate:** they invent facts, statistics and citations ("According to the 2019 Stanford Algorithms Report…");
2. **give wrong answer keys:** the question is fine but the "correct answer" is wrong;
3. **drift:** a "variation" quietly tests a different concept, or is just a copy of an existing question;
4. **write broken questions:** for example "fix the bug in this code" when the code has no bug.

A wrong answer key is worse than no question, because a student who answers correctly is marked wrong. GENVA's job is to
**catch these problems automatically, fix what it can, and send whatever it cannot confirm to a human**, never accepting it silently.

## 1.3 Why hallucination verification matters in educational question generation

| Without verification | With GENVA |
|---|---|
| A generated question says "binary search is O(n)", and students learn a false fact. | PS2 finds the claim contradicts the corpus, so the verdict is **misleading**, the decision is **REJECT**, and the question is regenerated. |
| The answer key for a coding question has a bug. | The answer is **executed in a sandbox** against an independently written reference. It **FAILs**, so the answer is repaired. |
| A "fix the bug" question shows code that actually works. | The **premise check** runs the code. The premise is **FALSE**, so the question itself is regenerated. |
| Nobody can tell which questions were checked. | Every question carries its decision, scores, evidence and verification status, even after export to CSV. |

A simple way to say it: *"In education, a confident wrong answer is the most dangerous thing an AI can produce. GENVA treats
every generated question as untrusted until it has evidence."*

## 1.4 Why PS2 and PS8 are integrated (not two separate demos)

- **A closed loop:** PS8 **produces** content and PS2 **judges** it. A generator with no checker ships hallucinations, and a
  checker with nothing to check is only a demo. Together they form a loop: generate → check → decide → regenerate with the exact
  reasons → check again.
- **PS2 feeds back into PS8:** PS2's findings (flagged spans and reasons) go into PS8's next prompt, so verification actually
  improves generation. **[Code]** `backend/app/pipeline.py` lines 240–357; `backend/app/ps8/prompt_builder.py` (`build_regeneration_prompt`).
- **One PS2 engine, used three ways:**
  - the **standalone verifier** (`POST /verify`);
  - **every generated candidate** (`verify_candidate`);
  - **descriptive assessment answer keys** (`_check_descriptive` in `ps8/assessment.py`).
- **One shared taxonomy:** every page uses the same list of subject areas and difficulties. **[Code]** `backend/app/taxonomy.py`.

## 1.5 Target users

| User | What they do in GENVA |
|---|---|
| **Teachers and faculty** | Build an assessment for a topic, check the answer keys, export it. |
| **Question-bank and content teams** (EdTech, coding platforms, placement-training companies) | Generate many variations of a seed question, review the uncertain ones, export the bank. |
| **Reviewers and subject experts** | Work through the Review Queue and approve or reject, with a note. |
| **Anyone checking AI text** | Paste any AI answer into the PS2 Verifier and see which sentences are risky, and why. |

## 1.6 Main product capabilities (implemented)

1. **Generate** 1–60 variations from one seed question, using five controlled variation strategies and, for coding questions,
   a solution-method axis.
2. **Check every candidate automatically through several gates:** PS8 structure → PS2 grounding → question-premise check →
   answer verification.
3. **Regenerate using the feedback** (at most 2 extra attempts) and **repair answers** (keep the question, fix only the answer).
4. **Decide one of three outcomes:** PASS (goes to the bank), REVIEW (goes to a human), REJECT (regenerate).
5. **Build assessments:**
   - topic, subtopics and subject area;
   - total of 1–60 questions, with Easy/Medium/Hard percentages;
   - four question types;
   - an answer-key check for every question.
6. **Verify any text** in the PS2 Verifier, with flagged spans, an evidence table, signals and recommendations.
7. **Human-in-the-loop Review Queue:** approve to the bank, or reject through a confirmation dialog with an optional reason.
8. **Question Bank** with search, filters, pagination and **CSV / JSON export** that keeps verification provenance.
9. **Reports:** PASS/REVIEW/REJECT statistics, charts, filters by run and time, and a full report per candidate.
10. **Live system health** in the header: backend, Ollama model, MiniLM, corpus size, bank size.
11. **Deterministic Demo scenario:** replays scripted model output through the real pipeline, so it works even when the model is slow.

## 1.7 What makes GENVA different

1. **Execution, not trust, for code answers.**
   - Python answers are run in a container with no network, a read-only filesystem and all capabilities dropped, against a
     **separately generated reference solution**.
   - Maths is recomputed with **SymPy**; SQL runs on **SQLite** datasets.
   - A FAIL needs **two references that agree with each other and disagree with the answer**. **[Code]** `backend/app/answers/validator.py` (docstring).
2. **Honest uncertainty.** "We could not confirm it" means **REVIEW / UNVERIFIABLE**, never PASS and never "false". The code says
   so explicitly: missing evidence must produce REVIEW, never REJECT. **[Code]** `backend/app/decision/decision_engine.py` (docstring).
3. **Explainability everywhere.**
   - Each flagged span has text, a severity and a reason.
   - Every decision has a list of reasons.
   - Every regeneration records the exact reasons that were fed back.
4. **Similarity is never treated as proof.** "O(1) space" and "O(n) space" look almost identical to an embedding model, so PS2 also
   requires keyword grounding and, when the model is available, an **NLI entailment** check. **[Code]** `backend/app/ps2/source_verification.py` (docstring).
5. **Fully local and private.** No questions or student data leave the machine, and no paid API is used.
6. **Human decisions do not erase machine evidence.** An approved question still shows its machine answer status. In the CSV,
   `machine_decision = REVIEW` stays next to `review_decision = approve`. **[Code]** `backend/app/api/routes_storage.py` (`_csv_row`).

---

# SECTION 2 — COMPLETE FRONTEND WALKTHROUGH

## 2.0 The application shell (visible on every page)

**[Code]** `frontend/src/App.jsx`, `frontend/src/components/HealthBar.jsx`, `frontend/src/state/AppData.jsx`

| Element | What it does | Backend |
|---|---|---|
| **Menu / close button** (top left, phone and tablet only) | Opens or collapses the navigation drawer. **Escape** or tapping the dark background closes it. | none |
| **GENVA logo** | Goes to the **Overview** page. | none |
| **Page name** next to the logo | Shows which page you are on. The browser tab title is "*Page* · GENVA". | none |
| **Job indicator** ("Generation running · 2/5", or "Demo running") | Appears only while a generation job runs. A pulsing dot shows decided/requested counts. Clicking it opens **Generate**. | uses the polled job |
| **Health pills** (wide screens): `ok` · `Ollama · qwen2.5-coder:7b` · `MiniLM` · `corpus · 150 entries` · `bank · N` | Live system status. Green means working; amber means degraded (for example "fallback vectoriser"); red means broken ("backend unreachable"). Hovering shows the details. | `GET /api/v1/health`, every **15 s** |
| **Status button** (narrow screens), e.g. "All systems ok" or "1 issue" | Opens a small panel with the same pills. | same |
| **Sidebar navigation**, in 3 groups | **Workspace:** Overview, Generate, Assessment. **Verification:** PS2 Verifier, Review Queue. **Records:** Question Bank, Reports. | none |
| **Counts in the sidebar** | Question Bank shows the number of accepted questions; Review Queue shows the waiting items (amber if more than 0). | from `/health` → `storage` |
| **Live dot on Generate** | Shown while a job is running. | polled job |
| **Sliding green marker** | Animates to the active page. Pages slide forwards or backwards in sidebar order. | none |
| **Footer** "Intelligence. Verified." | Brand tagline. | none |

**What happens in the background:**

- On load, the app calls **`GET /api/v1/taxonomy`** once. It returns the subject areas and difficulties that every dropdown uses.
  If it fails, a red banner says "Could not load the domain / difficulty configuration".
- A running generation job is polled with **`GET /api/v1/jobs/{id}`** every **1.5 s**, whichever page is open.
- The job id is saved in the browser (`localStorage` key `amypo.activeJobId`), so a page reload resumes tracking it.
- When the job ends, a **toast** pops up on any page, for example "Generation finished — 2 PASS · 1 REVIEW · 0 REJECT".
- If the backend restarted and forgot the job (404), the app quietly stops tracking it.

**What to tell judges:** *"The header is our honesty bar. It shows the model, the embedding backend and the corpus that are actually
running. If Ollama is down or MiniLM falls back, the pill turns amber or red, so a demo can never silently degrade."*

---

## 2.1 Overview (`Dashboard.jsx`)

**Purpose:** a one-screen summary of the whole system, built from live stored data. This is the first page the production app
opens on (`main.jsx` → `initialPage="overview"`).

**Header buttons**

| Button | Action |
|---|---|
| **Verify text** | Opens **PS2 Verifier**. |
| **New generation** | Opens **Generate**. |

**KPI cards** (numbers count up when they load)

| Card | Value comes from | Clickable? |
|---|---|---|
| **Question bank** (accepted questions) | `/health` → `storage.accepted_questions` | Yes → **Question Bank** |
| **Awaiting review** (need a human decision) | `/health` → `storage.review_queue`; amber when > 0 | Yes → **Review Queue** |
| **Decisions recorded** (stored validation reports) | `GET /validation-reports/stats` → `total` | Yes → **Reports** |
| **Pass rate** (accepted without review) | PASS count ÷ total reports, computed in the browser | No |

**Panels**

| Panel | Content | Buttons |
|---|---|---|
| **Verification outcomes** | A stacked bar plus a legend: Accepted / Needs review / Rejected, with counts and percentages. | **Reports ›** |
| **System** | Backend status, generation model, model server reachable/unreachable, embeddings (MiniLM/fallback), number of reference corpus entries. | none |
| **Recent generation runs** | Up to 6 recent jobs: the seed (or "Demo scenario"), the status pill, a mini decision bar, and "x pass · y review · z reject · N s". | **Generate ›**; when empty, **Start a run** |
| **Recent assessments** | Up to 5: topic, how long ago, "N questions · 2 MCQ · 1 Coding…". | **Assessment ›**; when empty, **Build one** |

**APIs:**
- `GET /api/v1/validation-reports/stats`;
- `GET /api/v1/jobs?limit=6`;
- `GET /api/v1/assessments`;
- plus `/health` from the shell.

**Failure:** if the stats call fails, the outcomes panel shows "Could not load statistics" with the error. If the other two lists
fail, they show as empty.

**Important:** "Recent generation runs" only lists jobs **since the backend last started**, because jobs live in memory. Reports
and the bank are permanent.

**Tell judges:** *"Everything here is computed from stored records. There is no mock data. Each KPI is a shortcut into the page
that owns that data."*

---

## 2.2 PS2 Verifier (`Verifier.jsx`)

**Header:** "PS2 · Hallucination detection — Verifier — See how each candidate was verified, or check any text."

**Tabs** (a segmented control with a sliding indicator): **Pipeline results** | **Verify custom text**

### Tab A — Pipeline results (an inspector; it does NOT re-run verification)

**Purpose:** show how PS2 judged every candidate that the pipeline has already verified. Results come from the current job plus
the stored validation reports.

| Element | Details |
|---|---|
| Title **"PS2-checked candidates"** with an "x of y" count | y = all items; x = items left after the filters. |
| **Refresh** | Reloads `GET /api/v1/validation-reports?limit=200`. |
| **"Verifying now" banner** (green, only while a job runs) | "Verifying now · *seed…* · variation 2 of 5 · *stage* · N checked". |
| **Domain** dropdown | "All domains", then 21 subject areas grouped as *Computer Science* (Algorithms, Data Structures, Web Development, Database, Operating Systems, Computer Networks, Computer Architecture, OOP, Software Engineering, AI / Machine Learning, Cloud Computing, Cybersecurity, Programming Languages, System Design, Programming (general)) and *Other domains* (Mathematics, Science, Business, Language, Health, General Knowledge). |
| **Difficulty** dropdown | All difficulties, Easy, Medium, Hard, Expert. |
| **Decision** dropdown | All decisions, PASS, REVIEW, REJECT. |
| **PS2 verdict** dropdown | All verdicts, trustworthy, partially reliable, unverifiable, misleading, fabricated. |
| **Left list** | One row per candidate: decision badge, question text, a verdict colour dot, the verdict, the reliability score (2 decimals), domain and difficulty. Clicking a row selects it; a sliding accent marks the selection. |
| **Right detail panel** | See below. |

**Detail panel of the selected candidate**

1. **Decision badge** plus metadata: domain · difficulty · strategy · method · date (or "this session").
2. **Verdict hero:** "PS2 verdict", the verdict in large type and its meaning, for example *"Contains invented sources or figures"*.
   It also shows three animated scores, each with an **ⓘ tooltip**:
   - **Reliability:** the overall 0–1 score; the verdict bands are set on this value;
   - **Hallucination:** a risk index, lower is better;
   - **Confidence:** how much evidence the score rests on;
   - plus a **PS8 gate** passed/failed indicator.
3. **The question**, with flagged parts **highlighted**.
4. **Machine findings:** each flagged span (severity, the quoted text, why), each contradiction ("claim A" vs "claim B" + reason),
   and the reason list. If nothing was flagged: "No claim was flagged."
5. **Supporting evidence** (expandable sections):
   - **Claims** (count): claim types such as "3 factual · 1 instruction", and a table of claim and type;
   - **Reference evidence** (count): claim, status, similarity, source title;
   - **Recommendations** (count);
   - **Signals** (count): each sub-score, for example source grounding 0.000, non hallucination 0.550.
6. **Technical details** (collapsed): the candidate id, the generation-run id and the source (current job / stored report). This is
   the **only** place internal IDs appear in the UI.

**Empty state:** "No PS2-checked candidates match. Change the filters, or run a job on Generate."
**Failure:** a red error box shows the API message.

### Tab B — Verify custom text (the real PS2 contract, `POST /verify`)

| Element | Accepts / does |
|---|---|
| **Response text** (textarea) | Any text. It is **pre-filled** with a deliberately bad example (O(log n) reversal + an invented "2019 Stanford Algorithms Report" + "47.3% faster" + "always uses O(1) space"). |
| **Trusted sources (optional)** (fold-out textarea) | One trusted statement per line. It is sent as `source_context`, a list of strings. PS2 treats these as extra trusted evidence. |
| **Verify** button | Disabled when the text is empty. While running it shows a spinner and "Analysing…". |
| Word count | "N words", next to the button. |
| **Try an example** chips (loaded from `GET /api/v1/demo/problematic-responses`) | Replace the text with a curated case; the expected outcome shows on hover. The 6 chips: **Fabricated citation + invented statistic**, **Directly contradicts the reference corpus**, **Response contradicts itself**, **Topically close, factually wrong specifics**, **Correct, well-grounded control case**, **Outside the corpus entirely**. |
| **ⓘ About this check** | Tooltip: "Runs the standalone POST /api/v1/verify contract. Uses only the local MiniLM and NLI models and the reference corpus." |

**Request sent:** `POST /api/v1/verify` with `{"response_text": "...", "source_context": ["line 1", "line 2"]}`.

**Response received** (from `VerifyResponse` in `schemas.py`):
- `reliability_score`, `hallucination_probability`, `confidence_score`, `verdict`;
- `flagged_spans[]` (text, start, end, reason, severity, claim type), `claims[]`, `evidence[]`, `contradictions[]`;
- `signals{}`, `reasons[]`, `recommendations[]`;
- `embedding_backend`, `analysis_time_ms`, `within_latency_budget`.

**On success** the right side shows:
- the verdict hero;
- a strip with the **time in ms**, **"Within 10 s budget" / "Over 10 s budget"** and **MiniLM**;
- **Machine findings**;
- **Recommendations** (open by default);
- **Evidence trail** (claim · status · Sim. · Keyword · Source);
- **Signals**.

While waiting there is a progress bar, "Checking claims against the reference corpus…" and a skeleton.

**On failure:** a red error, for example "response_text: response_text must contain text, not only whitespace" (422), or "Cannot
reach the backend…".

**Side effect:** every `/verify` call appends a `ps2_verify` event to `data/audit_logs.json`. It does not touch the bank, queue or reports.

**Does it need Ollama? No.** Self-consistency sampling is off by default (`self_consistency_samples = 0`), so `/verify` uses only
MiniLM, the NLI model and the corpus. **[Code]** `config.py`, `hallucination_detector.py`.

**Tell judges:** *"The left tab is an audit view of what PS2 decided for every generated question. The right tab is the raw PS2
engine: paste any AI answer and it tells you which sentences are invented, contradicted or unsupported, and why, in milliseconds."*

---

## 2.3 Generate (`Generate.jsx`, `CandidateCard.jsx`, `PipelineProgress.jsx`)

**Header:** "PS8 · Generation — Generate — Turn one seed question into verified variations."
**Run mode** segmented control: **Normal** | **Demo scenario**. It is disabled while a job runs.

### Normal mode — form

| Field | Accepts | Notes |
|---|---|---|
| **Seed question** (textarea) | Any question of **at least 5 characters** | Below 5, a red message shows: "Enter a seed question of at least 5 characters." The default is "Write a function to reverse a singly linked list." |
| **Examples** chips | The first 5 domains from `GET /api/v1/domains`: **Programming, Mathematics, Science, Business, Language** | A click fills in that domain's example seed **and** sets the domain. For example, Mathematics → "Find the derivative of f(x) = 3x^2 + 5x - 7." |
| **Domain classification** (dropdown) | The 21 subject areas (no "All") | Default: **Data Structures**. Every Computer Science area runs through the `programming` pipeline domain; the subject area is recorded on each result for filtering. **[Code]** `taxonomy.py` |
| **Target difficulty** (dropdown) | **Match the seed (default)**, Easy, Medium, Hard, Expert | Sent as `difficulty_shift`. |
| **Candidate questions (count)** (− / number / +) | Whole number, **1–60** (clamped) | Default **3**. Above 15 a note says "Large runs take several minutes per batch of candidates on a local model." |
| **Gate recovery → Regenerate on failure** (switch) | on/off, default **on** | Sent as `enable_regeneration`. |
| **Generate & Verify** button | — | Disabled while busy, when the seed is shorter than 5 characters, or before the taxonomy has loaded. |
| **Ollama warning** (only if not ready) | — | "Ollama is not ready (*detail*). Generation needs it. Start it with `ollama serve` and pull the model with `ollama pull qwen2.5-coder:7b`." |

**Request:** `POST /api/v1/jobs` (202 Accepted) with
`{seed_question, subject_area, count, difficulty_shift | null, enable_regeneration, persist: true}`.
It returns the job object at once. A toast says "Generation started — 3 candidates".

**Backend limits:**
- `count` must be 1–60 and the seed at least 5 characters (422 otherwise);
- an unknown subject area returns 422;
- a third simultaneous job returns **429** "2 generation jobs are already running…".

### While the job runs

- A **live progress card** shows what the backend is really doing:
  - "Analysing the seed question";
  - "Generating variation 2 of 3 · scenario · iterative";
  - "Validating variation 2 · PS8 structure";
  - "Verifying variation 2 · PS2 grounding";
  - "Checking the answer to variation 2 · premise & answer";
  - "Repairing the answer… / Regenerating variation 2 · attempt 2", with the previous rejection reason;
  - "Variation 2 decided — starting the next".
  
  It also shows a progress bar, "N / total decided · Xs", one badge per decided variation, and the note "A local 7B model takes
  roughly 20–40 s per variation on a laptop; regeneration adds more."
- **"Runs on the server — you can leave this page; the header tracks progress."**
- **Cancel job** button (normal mode only) calls `POST /api/v1/jobs/{id}/cancel`. The job stops **before its next candidate**;
  already decided candidates stay saved. The button then reads "Cancelling…".
- **Skeleton cards** appear for up to 2 candidates still pending.

### Run summary panel (after or during a run)

| Element | Meaning |
|---|---|
| **Status pill** | queued / running / completed / failed / cancelled |
| **Seed** line and metadata | Subject area · "N requested" |
| **Progress bar** | Only while running |
| **Generated / Pass / Review / Reject / Avg reliability / Regenerations** | Live counts from the job |
| **Measured performance** fold (not shown for the demo) | LLM generation, regeneration, PS8 validation, PS2 verification, total job time, average per candidate, PS8 pass rate, pass/review/reject rates, regeneration rate: real wall-clock times recorded by the backend |
| **Seed analysis — what PS8 extracted** fold | Pipeline domain, topic, core concept, question type, difficulty (label + score) and learning objective, parsed from the seed |

**Results:** the heading "Results (N candidates)" and a **Sort by** dropdown: **Generation order**, **Reliability score**, **Decision**.

### Candidate card (one per variation)

| Part | What it shows / does |
|---|---|
| Header | **Decision badge** (icon + word), a "DEMO" tag in demo mode, a retry note ("Answer repaired (attempt 2)", "Question regenerated (attempt 2)" or "Regenerated & repaired"), the subject area and the difficulty dot. |
| Title | "Variation 1 · *Scenario Variation* · *iterative method*" |
| **Reliability** | PS2 score "0.91 / 1.0", coloured by verdict. |
| **Saved to Bank** (PASS only) | **Navigation button only:** the question was already saved automatically. It opens the Question Bank. |
| **Requires Review** (REVIEW only) | Navigation button: opens the Review Queue. |
| "not saved" (demo) | Demo results are never stored. |
| **Attempt timeline** (only if regenerated) | "Attempt 1 REJECT question regenerated › Attempt 2 PASS". Clicking a rejected attempt shows **why it was rejected**. |
| **Question** | The text, with PS2-flagged spans highlighted, and "Target: medium (0.55) · coding". |
| **Decision reason** fold (open unless PASS) | "PS2 verdict … · reliability … · hallucination probability … · N flagged spans", plus the reason list. |
| **Objective & answer** | Strategy/method label, learning objective, **Show answer** (the answer key) and **N test cases** (input / expected output). |
| **PS8 · Structural checks** (6) | **Concept, Difficulty, Duplicate, Meaningful variation, Answer key, Solution method**, each ✓ / ! / – with details on hover, and a tally such as "5/6 passed". |
| **PS2 · Grounding checks** (6) | **Claims, Source grounding** (≥ 0.5), **Contradictions, Hallucination signals** (< 0.5), **Reliability score** (≥ 0.7), **Flagged spans**. |
| **PREMISE · Question premise** | "No defect claimed", "Defect confirmed", "Premise false", "Could not establish" or "Not checked", with an evidence table. |
| **ANSWER · Answer verification** | "Verified" (e.g. "Passed 6/6 executed test inputs"), "Failed", "Could not verify" or "Not checked". Also the method (sandbox / SQLite / SymPy / corpus), test counts and an **Evidence** table (input · expected · actual · match/mismatch). |
| **Evidence and full validation report** fold | Flagged spans with reasons, the evidence table, the full PS8 + PS2 + Decision report, and any parser warnings. |
| **Regeneration history** fold | A **verification timeline** (Generate → PS8 → PS2 → Decision per attempt; reliability "0.412 → 0.903 (+0.491)") and every rejected question with its **exact reasons**. |

**Where results go** (automatic, in `pipeline._persist`):
- **PASS** → `question_bank.json`;
- **REVIEW** → `review_queue.json`;
- **every decision** → `validation_report.json` (keeps the last 200);
- each run also adds a `pipeline_run` audit event.

### Demo scenario mode

- Banner: **"DEMO — scripted candidates, real validation."** The first candidate contains a deliberate error.
- **What is real in the demo** fold: only the model call is replaced by two scripted outputs; parsing, PS8, PS2, the decision and
  regeneration are real. Answer and premise verification are **off** in demo mode, so they show "Not checked". Demo runs are **never saved**.
- Seed: "Write a function to reverse a singly linked list." · Programming (general) · 1 candidate.
- **Run demo scenario** button → `POST /api/v1/jobs/demo`.
- **[Live 2026-12-21]** It completed in about **1 s**. Attempt 1 was **REJECT** ("0 of 1 checkable claims were grounded…"), then the
  question was regenerated, and attempt 2 was **PASS** with reliability **0.99**, verdict **trustworthy**.

**Failures shown on the page:** the start error (red, plus a toast "Could not start: …"), the job's `errors` list (red), its
`warnings` list (amber), or "No candidate was decided" (for example when cancelled before the first candidate finished).

**Tell judges:** *"One seed goes in. The planner assigns each variation a strategy and, for code, a solution method. Each candidate
then passes four gates. If one fails, the exact reasons go back into the next prompt. You can see every attempt and why it failed."*

---

## 2.4 Assessment (`Assessment.jsx`)

**Header:** "PS8 · Assessments — Assessment — Build a tagged assessment with an answer key checked for every question."

### Assessment specification form

| Field | Accepts | Validation (in the browser, same rules as the backend) |
|---|---|---|
| **Topic** (required) | Text, e.g. "Binary search trees" | Required, under 200 characters. **The backend also requires at least 3 characters** (a 1–2 character topic gets a 422 message). |
| **Subtopics** (comma-separated, optional) | "insertion, deletion, traversal" | Trimmed and de-duplicated; a live preview lists them ("No subtopics: questions cover the topic as a whole."). The backend allows at most 50. |
| **Subject area** (dropdown) | The 21 subject areas | Defaults to the taxonomy default (**Programming (general)**). |
| **Total questions** (− / number / +) | **1–60** | Default 10. |
| **Answer keys → Verify answer keys** (switch) | on/off, default **on** | Off → every question is marked "Not checked". |
| **Difficulty distribution (%)**: **Easy %**, **Medium %**, **Hard %** | Whole numbers 0–100 | Must **add up to exactly 100**. The live **Total** box turns green ("adds up to 100%") or red ("must be 100%"). Default 30 / 50 / 20. |
| **Question types** (checkbox chips) | **MCQ**, **Fill in the blank**, **Coding**, **Descriptive** | At least one. Default MCQ + Fill in the blank. |
| **Generate assessment** button | — | The first click with errors shows "Fix the highlighted fields to continue." |

**Request:** `POST /api/v1/assessments/jobs` (202) with
`{topic, subtopics[], domain, total_questions, difficulty_distribution:{easy,medium,hard}, question_types[], verify_answer_keys}`.
Toast: "Assessment started — 10 questions".

**While running:**
- a progress card with the backend's stage, "N / total questions · Xs" and a bar;
- "This job runs on the server. You can leave this page; coming back resumes watching it." (job id in `localStorage` key
  `amypo.assessmentJobId`);
- **Cancel job** (`POST /assessments/jobs/{id}/cancel`): "Cancelling — the job stops at its next checkpoint".

Polling uses `GET /api/v1/assessments/jobs/{id}`, one request at a time.

**When finished:** a toast "Assessment ready — 4 of 4 questions", then the result below.

### Assessment result

| Part | Content |
|---|---|
| **Assessment summary** | Topic, subject area, subtopics. **JSON** and **CSV** export links (`GET /assessments/{id}/export?format=json|csv`, downloaded as `<id>.json/.csv`). |
| Stat strip | **Requested · Generated (x / y) · Verified · Failed check · Unverifiable · Not checked** |
| Breakdown | Easy/Medium/Hard generated vs % requested; count per question type; created time. |
| Notes | "Answer-key verification was switched off…" (if off). **Shortfall:** "Shortfall — 3 of 4 questions were generated", with the reason per missing slot. |
| **Questions (N)** filter (segmented) | **All · Verified · Unverifiable · Failed · Not checked**, each with a count (only non-empty filters show). The list animates when filtered. |

**Question card:**
- **Q1** · difficulty · type, and an answer status pill ("Answer verified / unverifiable / not checked");
- the question text, and for MCQ, options **A–D** with the **"Correct answer"** tag on the keyed option;
- **Metadata tags:** Topic, Subtopic, Difficulty, Type, Domain;
- a check strip: **"Answer check: Verified."** + reason + "(method: independent_solver / execution / ps2)";
- an **Answer key & explanation** fold.

### Previous assessments (table, bottom of the page)

- Columns: **Topic · Created · Questions · Difficulty** ("3 Easy · 5 Medium") **· Types · Actions**.
- Actions: **Open** (`GET /assessments/{id}`), **JSON**, **CSV**.
- **Refresh** (`GET /assessments`).
- Failure: "Could not load previous assessments" + **Try again**.

**How the answer key is checked, per type** **[Code]** `ps8/assessment.py`:

| Type | Method | Verified when | Failed when | Unverifiable when |
|---|---|---|---|---|
| MCQ | `independent_solver` | A **separate model call, without seeing the key**, picks the same option | It picks a different option | No usable answer |
| Fill in the blank | `independent_solver` | The same answer after normalising case, articles and punctuation (or the same number) | Both numeric and different | Any other difference (could be a synonym) |
| Coding | `execution` | The sandbox run against an independent reference passes | A reference contradicts it with no other reference confirming it, or the premise is false | The sandbox or reference could not decide |
| Descriptive | `ps2` | PS2 verdict trustworthy **and** at least one corpus-supported statement | Misleading / fabricated | partially_reliable / unverifiable |

**A "failed" key is never delivered:** the slot is regenerated (max 2 retries) with the failure reason fed back. If it still fails,
it goes into the **shortfall** list. So delivered questions are only Verified, Unverifiable or Not checked.

**Storage:** saved in `data/assessments.json`. Assessments do **not** enter the Question Bank or the Review Queue.

**Tell judges:** *"A teacher states the blueprint: topic, subtopics, the difficulty mix and the question types. GENVA fills every
slot, validates its structure and checks the answer key with a method that suits the type. Anything it cannot confirm is labelled
Unverifiable with the reason, and anything wrong is regenerated, not shipped."*

---

## 2.5 Review Queue (`Review.jsx`)

**Header:** "Human in the loop — Review Queue — Decide what the system could not confirm. Approve adds it to the bank; reject records why."

| Element | Function |
|---|---|
| **Refresh** (header) | Reloads `GET /api/v1/review-queue?limit=1000`. |
| "**Waiting for a decision** N" | Total items in the queue. |
| **Domain** / **Difficulty** filters | Filter in the browser. |
| **Review card** (newest first) | See below. |

**Each review card**
- **Metadata:** domain · difficulty · strategy · method · "N attempts" / "first attempt".
- **Status:** "Answer: Verified / Could not verify / Failed / Not checked" and the PS2 verdict.
- **Attempt timeline**, if it was regenerated (each rejected attempt is clickable to see why).
- **The question** and an **Answer key** fold.
- **Machine decision** column, with a REVIEW badge:
  - the reasons (review reasons + structural reasons);
  - **PS2 reliability score** and **Hallucination probability** bars;
  - the **Answer verification** panel with evidence;
  - expandable **Flagged spans**, **Evidence** and **Rejected attempts in full**.
  - If PS8 failed on the final attempt: "No PS2 score — PS8 structural validation failed on the final attempt."
- **Your decision** column:
  - **Note** textarea: "Note (optional) — recorded with your decision";
  - **Approve → bank** (primary);
  - **Reject** (opens a dialog);
  - "Approving keeps the machine decision and answer status on record."

**Reject confirmation dialog:**
- Title **"Reject this question?"**, the text "It leaves the queue and is recorded as rejected. It will not enter the question bank.",
  a quote of the question and a **Reason (optional)** textarea.
- Buttons **Cancel** / **Reject question**.
- Keyboard friendly: focus moves into the dialog, Tab is trapped, **Escape** closes it and focus returns to the Reject button.

**APIs**

| Action | Request | Backend effect (`storage.resolve_review_item`) |
|---|---|---|
| Approve | `POST /api/v1/review-queue/{id}/approve` `{"note": "..." or null}` | The item is removed from the queue and appended to `question_bank.json`, with `decision = PASS`, `validation_status = "approved by human reviewer"`, `review_decision`, `review_note` and `reviewed_at`. Audit event `review_approve`. |
| Reject | `POST /api/v1/review-queue/{id}/reject` `{"note": ...}` | Removed from `items` and kept under `resolved` in `review_queue.json` with `decision = REJECT`, `validation_status = "rejected by human reviewer"`. Audit event `review_reject`. |

The note is limited to 500 characters.

**After success:**
- the card **slides out**;
- a green notice: "Approved — "…" moved to the Question Bank." or "Rejected — "…" removed from the queue.";
- a toast;
- the list reloads and the sidebar counts refresh.

**Failure:** a red error (for example 404 "No review item with id …" if someone already resolved it).

**Tell judges:** *"The machine never forces a guess. When it can't confirm something, a person decides. The reviewer sees exactly
why the machine hesitated, with scores, spans, evidence and every failed attempt. Approval doesn't erase that history: the bank
and the CSV still say the answer was unverified and that the machine said REVIEW."*

---

## 2.6 Question Bank (`Bank.jsx`)

**Header:** "Records — Question Bank — Every question accepted by verification or a reviewer."

| Element | Function |
|---|---|
| **Refresh** | Reloads `GET /api/v1/questions?limit=1000`. |
| **Export ▾** menu | **JSON — full records** opens `GET /api/v1/export?fmt=json` in a new tab. **CSV — spreadsheet** downloads `question_bank.csv`. Escape or a click outside closes the menu. |
| **Search** box ("Search questions, tags, methods…") | Matches the question, answer key, topic, id, method and strategy. |
| **Domain** / **Difficulty** | Taxonomy filters. |
| **Decision** | "All decisions" plus the values present in the data. |
| **More filters** button (shows a count when used) | Reveals **Strategy**, **Method** and **Validation status** dropdowns, built from the values in the bank. |
| **Active filter chips** | One removable chip per active filter, plus "x of y". |
| **Table** | **# · Question** (with metadata: domain · difficulty · strategy · method · attempts · date) **· Reliability** (score + verdict + bar: green ≥ 0.70, amber ≥ 0.55, red below) **· Status · Details** |
| **Status** column | Decision badge, plus a verification label: **Answer verified** / **Answer not verified** / **Approved by reviewer** / **Not answer-verified (legacy)**. For human-approved rows, the machine's answer status is also shown (for example "answer unverifiable"). |
| **Details ▾** button per row | Expands: question, seed, validation status · topic · type, answer key, "N test case(s) stored — included in the export". |
| **Footer** | "Showing 1–10 of N questions", plus pagination (previous, page numbers, next). 10 rows per page. |

Rows glide into place when the filters change (FLIP animation).

**Empty states:**
- "No accepted questions yet" + **Go to Generate**;
- "No questions match these filters" + **Clear filters**;
- on error: "Could not load the question bank" + **Try again**.

**CSV columns** **[Code]** `routes_storage.py`:
- question data: id, question, answer_key, domain, topic, subtopic, difficulty, difficulty_score, question_type, learning_objective,
  variation_strategy, solution_method;
- verification: reliability_score, verdict, hallucination_probability, decision, validation_status, attempts, seed_question, created_at;
- provenance: **answer_status, answer_method, machine_decision, review_decision, review_note, reviewed_at, job_id, subject_area**.

Cells are escaped against **spreadsheet formula injection** (`csv_safe`).

**Tell judges:** *"The bank only contains questions that passed every gate or were approved by a person. The export keeps the
provenance, so once it leaves GENVA you can still tell a machine-verified question from a human-approved one."*

---

## 2.7 Reports (`Reports.jsx`)

**Header:** "Records — Reports — Every verification decision, by run." · **Refresh**

| Element | Details |
|---|---|
| **3 stat cards**: PASS / REVIEW / REJECT | Count + percentage (animated). "of N stored reports • Passed every recorded check / Needs human inspection / Discarded after retries". From `GET /validation-reports/stats`. |
| **Decisions by run** chart | The 8 most recent runs in view; each bar is one run, split PASS/REVIEW/REJECT. Older reports show as "Before runs were tracked". |
| **PS2 verdicts** chart | Count per verdict (trustworthy … fabricated). |
| **Reliability distribution** histogram | Scores in bins of 0.1, with a line at the **0.70 PASS threshold**, plus "N% of stored decisions needed at least one regeneration." |
| **Decision tabs** | **All (n) · Pass (n) · Review (n) · Reject (n)** |
| **Run** dropdown | "Run: All runs", or one run ("seed… · reports · time ago"). Sends `job_id`. |
| **Time** dropdown | "Time: All time / Last hour / Last 24 hours / Last 7 days". Sends `since_hours`. |
| **Domain / Difficulty** | Filter in the browser. |
| **Search** ("Filter by ID, topic, or seed…") | Filters in the browser. |
| Note | "N older reports were stored before runs and seeds were recorded; they appear only under All runs." |

**Report card (one per decision):**
- the decision badge, how long ago, and **"Seed: …"**;
- the question and its metadata;
- a **Failure reason** / **Review reason** box (for REJECT or REVIEW);
- a **Verification gates** box, with a one-line summary such as "Passed every check" or "Rejected: answer failed verification",
  the PS8 and PS2 grids, and the PREMISE and ANSWER panels;
- a fold, **View evidence & regeneration history** (or "…& verification checks"), with the attempt timeline, the full validation
  report, the evidence table and the regeneration detail. The fold label reads "Recovered in attempt 2" or "Attempt 1".

**APIs:** `GET /api/v1/validation-reports?limit=200&job_id=&since_hours=` and `GET /api/v1/validation-reports/stats?...`.
Both refresh automatically when a job finishes.

**Note:** `validation_report.json` keeps only the **latest 200 reports** (`storage.save_validation_report`, cap = 200).

**Tell judges:** *"Reports are the audit trail: every decision, why it was made, which run produced it, and whether
regeneration rescued it. The numbers are counted from stored reports, never estimated."*

---


# SECTION 3 — COMPLETE USER WORKFLOWS

### A. PS2 custom-text verification

| Step | Click | Screen change |
|---|---|---|
| 1 | Sidebar → **PS2 Verifier** | Opens on the **Pipeline results** tab. |
| 2 | Click the **Verify custom text** tab | The text box (pre-filled) and the example chips appear. |
| 3 | Click the chip **Fabricated citation + invented statistic** | The text is replaced; any old result is cleared. |
| 4 | *(Optional)* Open **Trusted sources (optional)** and type one fact per line | — |
| 5 | Click **Verify** | A spinner shows "Analysing…", then a progress bar and skeleton. |
| 6 | Read the result | The verdict hero, time, findings, recommendations, evidence trail and signals. |

**Backend processing** (`ps2/engine.verify_text`):
1. mask code;
2. extract and type the claims;
3. look up each claim in the 150-entry corpus (MiniLM similarity + keyword grounding + NLI entailment);
4. detect internal and external contradictions;
5. estimate the hallucination probability from weighted signals;
6. compute the weighted reliability score and apply the caps;
7. classify the verdict;
8. write an audit event.

**Expected output [Live 2026-12-21]:**
- verdict **fabricated**, reliability **0.340** (capped), hallucination **0.450**;
- **6 flagged spans**, including a **high**-severity span on "According to the 2019 Stanford Algorithms Report" and a **medium** one on "47.3%";
- analysis in about **90 ms**.

**Say:** *"PS2 found that the response attributes a precise statistic to a report that no trusted source mentions. That is the
fingerprint of a fabricated citation, so the score is capped in the fabricated band and each risky phrase is highlighted with its reason."*

### B. PS8 question generation (requires Ollama)

1. Sidebar → **Generate**. Make sure **Normal** is selected.
2. Keep the seed "Write a function to reverse a singly linked list.", or click an **Examples** chip.
3. **Domain classification:** Data Structures. **Target difficulty:** Match the seed. **Count:** 2. **Regenerate on failure:** on.
4. Click **Generate & Verify**. A toast says "Generation started — 2 candidates"; the progress card appears; the header shows "Generation running · 0/2".
5. Watch the stages move: analysing seed → generating → validating (PS8) → verifying (PS2) → checking the answer → decided.
6. When it finishes: a toast "Generation finished — …", the **Run summary** and the **Results** cards.

**Backend processing:**
`POST /jobs` → `JobManager` thread → `pipeline.run_pipeline`:
1. parse the seed (Ollama, with a heuristic fallback);
2. build the seed contract;
3. plan the variations (strategy and method per slot);
4. for each variation:
   - generate (Ollama, JSON);
   - parse it (a forgiving JSON parser);
   - run the PS8 validators;
   - run PS2 `verify_candidate`;
   - run the answer validator (sandbox), if the question passed;
   - `decide`;
   - regenerate or repair if REJECT;
   - persist.

**Expected output:** 2 candidate cards, each PASS or REVIEW (see C for why a final REJECT is rare).

**Documented timings:** about 1.5–4 min for 2 candidates on the team's laptop **[Documented]** `docs/DEMO_SCRIPT.md`.

**Say:** *"Each variation is committed in advance to one strategy, for example change the scenario or change a parameter, so
the diversity is planned, not random. Then every candidate has to survive four checks before it's allowed into the bank."*

### C. Question regeneration and rejection reasons

**Where to see it:** a candidate card with **"Question regenerated (attempt 2)"** or **"Answer repaired (attempt 2)"**. The quickest
reliable way is **Generate → Demo scenario → Run demo scenario**.

1. In the **attempt timeline**, click **Attempt 1 REJECT**. The rejection reasons appear.
2. Open **Regeneration history**. The verification timeline shows attempt 1 (PS8 → PS2 → REJECT), then "Regeneration → attempt 2:
   the rejection reasons above were written into the next prompt", then attempt 2 (PASS), with the reliability change (for example 0.41 → 0.99).
3. Below it: each rejected question, the action taken ("Question regenerated" / "Answer repaired — question kept" /
   "Question regenerated — its premise was false"), and the exact reason list.

**Backend rules** **[Code]** `pipeline.py`:

| Situation | Action recorded |
|---|---|
| The question passed, only the answer FAILED, and fewer than 2 repairs were used | **repair answer:** the model gets the failure and the evidence and rewrites only the answer (`generation_engine.repair_answer`) |
| The question premise is FALSE | **regenerate question (false premise):** "false premise: …" is put first in the reasons |
| Anything else that was REJECT | **regenerate question:** the PS8 reasons, the PS2 reasons and the flagged spans go into `build_regeneration_prompt` |

- A regeneration runs cooler (temperature **0.6** vs **0.85**) because the goal is to *fix*, not explore.
- There are at most **2** regeneration attempts (`max_regeneration_attempts`), so at most 3 attempts in total.
- **Still REJECT after the cap → the decision becomes REVIEW** ("routed to human review instead of being discarded").
- A final REJECT therefore only appears when regeneration is switched off, or when regeneration was cut short (for example Ollama
  became unavailable mid-run).

**Say:** *"We never say 'try again'. The model is told exactly which check failed and why, and that's what makes the loop
converge. If it still can't fix it after two tries, a human decides; nothing is silently thrown away."*

### D. Assessment creation (requires Ollama)

1. Sidebar → **Assessment**.
2. **Topic:** "Linked lists". **Subtopics:** "reversal, traversal, insertion". **Subject area:** Data Structures.
3. **Total questions:** 4. **Easy/Medium/Hard:** 25 / 50 / 25. The Total box turns green.
4. **Question types:** tick all four. **Verify answer keys:** on.
5. Click **Generate assessment**. A toast appears, then the progress card.
6. When finished: the summary, the stat strip, the question cards and a new row in **Previous assessments**.

**Backend:** `POST /assessments/jobs` → `AssessmentJobs` → `generate_assessment`:
1. **allocate slots** (difficulty × type × subtopic);
2. for each slot, **generate one question** (JSON prompt to Ollama);
3. **validate it deterministically** (MCQ has 4 distinct options and the key names one; fill-in has exactly one blank; coding
   contains code; descriptive has at least 3 words; no near-duplicates);
4. **check the answer key** by type;
5. retry up to 2 times;
6. save to `assessments.json`.

**Expected:** usually 4/4 questions; any missing slot is reported under **Shortfall** with its reason. Documented: 20 questions took 181 s;
a 4-question rehearsal delivered 3/4 when run in parallel with generation **[Documented]**.

**Say:** *"The teacher gives a blueprint, and GENVA allocates slots so the mix matches it exactly. If a slot can't be filled with a
valid, checked question, we report the shortfall instead of padding the paper with bad questions."*

### E. Answer-key verification

**In Generate (coding / SQL / maths / explanations)** **[Code]** `answers/validator.py`:
1. Decide the answer kind: Python code, SQL, maths, explanation, or other.
2. **Python:** a separate model call sees **only the question** (and the function signature) and writes its own reference solution
   and test **inputs**. The expected outputs come from **running the reference**, never from the generator.
3. The candidate answer and the reference run on the **same inputs** in a fresh sandbox container. At least **3** usable tests are
   needed (`answer_min_tests`).
4. If they disagree, a **second reference** breaks the tie. The answer **FAILs only if both references agree with each other and not with the answer**.
5. **SQL:** both queries run on the same in-memory SQLite datasets. **Maths:** an independent SymPy program computes the result.
6. **Explanations:** every checkable statement must be confirmed by PS2's corpus.
7. **Java, C/C++, JavaScript, HTML/CSS:** no executor, so **UNVERIFIABLE** (go to review).

**In Assessment:** see the table in 2.4 (MCQ/fill-in use an independent solver; coding uses execution; descriptive uses PS2).

**Where to see it:** the **ANSWER · Answer verification** panel → **Evidence (N)**: input · expected · actual · match/mismatch.

**Say:** *"We don't ask the model whether its own answer is right; the same model would happily agree with itself. We make it
solve the problem again without seeing the answer, run both in an isolated container, and compare the actual outputs."*

### F. Human review and approval or rejection

1. Sidebar → **Review Queue** (the badge shows how many items wait).
2. Optionally filter by **Domain / Difficulty**.
3. On a card, read **Machine decision**: the reasons, the PS2 bars, the answer panel, flagged spans, evidence and rejected attempts.
4. Type an optional **Note**.
5. **Approve → bank:** the card slides out; "Approved — moved to the Question Bank"; the sidebar counts update (Bank +1, Review −1).
6. Or **Reject** → the dialog **"Reject this question?"** → optional **Reason** → **Reject question**: the card slides out and is recorded under `resolved`.

**⚠ This changes stored data.** See Section 10.

### G. Question Bank management

1. Sidebar → **Question Bank**.
2. Type in **Search**, choose **Domain / Difficulty / Decision**, and open **More filters** for **Strategy / Method / Validation status**.
3. Remove a filter with its chip, or **Clear filters**.
4. Click **▾** on a row to see the answer key, the seed and the validation status.
5. Page through 10 rows at a time.

There is no delete or edit in the UI: the bank is append-only through PASS or approval **[Code]**.

### H. CSV and JSON exports

| Export | Where | Request | Result |
|---|---|---|---|
| Bank JSON | Question Bank → **Export** → **JSON — full records** | `GET /api/v1/export?fmt=json` | Opens a new tab: `{"count": N, "questions": [...full records incl. regeneration_history, answer_validation...]}` |
| Bank CSV | Question Bank → **Export** → **CSV — spreadsheet** | `GET /api/v1/export?fmt=csv` | Downloads `question_bank.csv` (28 columns, formula-safe) |
| Assessment JSON / CSV | Assessment summary, or **Previous assessments** row → **JSON** / **CSV** | `GET /api/v1/assessments/{id}/export?format=json|csv` | Downloads `<assessment_id>.json` / `.csv` |

Exports **read only**; they never change data.

### I. Reports and statistics

1. Sidebar → **Reports**: the stat cards and three charts load.
2. Click the **Review (n)** tab to see only REVIEW reports.
3. **Run** dropdown → pick one generation run; **Time** → Last 24 hours.
4. Open a card's **View evidence & regeneration history**.

**Backend:** both endpoints read `validation_report.json`, then filter by `job_id` and the time window. The stats count
PASS/REVIEW/REJECT and the regeneration rate, and list every run.

**Say:** *"Every number here is counted from stored decisions. You can drill from 'how many failed' straight down to the exact
reason for one question."*

---

# SECTION 4 — TECHNICAL ARCHITECTURE

## 4.1 The components

| Component | Technology | Role | Source |
|---|---|---|---|
| **Frontend** | React 18 + Vite, plain CSS design system (`genva.css`), no UI library | The seven pages, polling, animations | `frontend/src/` |
| **Web server / proxy** | nginx (in the frontend container) | Serves the built app and forwards `/api/` to `backend:8000` (1-hour read timeout, 512 KB body limit) | `frontend/nginx.conf` |
| **Backend** | Python 3.12, **FastAPI**, Pydantic | REST API `/api/v1/*`, background jobs (threads), the PS8 + PS2 engines | `backend/app/` |
| **LLM runtime** | **Ollama** on the host (`host.docker.internal:11434`) | Runs the model; the backend calls its HTTP API | `core/ollama_client.py` |
| **Generation model** | **Qwen2.5-Coder 7B** (`qwen2.5-coder:7b`) | Seed parsing, question generation, regeneration, answer repair, independent references, MCQ/fill-in solver | `config.py` |
| **Embedding model** | `sentence-transformers/all-MiniLM-L6-v2` (CPU, baked into the image) | Similarity for duplicates, concept checks and corpus retrieval | `core/embeddings.py` |
| **Entailment model** | `cross-encoder/nli-MiniLM2-L6-H768` (CPU, baked in) | Does a corpus sentence **entail** or **contradict** a claim? | `core/entailment.py` |
| **Reference corpus** | `data/reference_corpus.json`, **150 entries** (programming 122, mathematics 13, science 5, health 3, business 3, language 2, general knowledge 2) **[Live]** | The trusted knowledge PS2 checks against | `ps2/source_verification.py` |
| **Sandbox** | Docker image `amypo-sandbox:4`, a fresh container per check | Runs untrusted Python / SQL / SymPy | `answers/sandbox.py`, `sandbox/runner.py` |
| **Storage** | Local JSON files in `data/`, atomic writes | Bank, review queue, reports, audit log, assessments | `core/storage.py` |
| **Orchestration** | Docker Compose: `sandbox` (builds and self-tests the image, then exits), `backend`, `frontend` | One-command start | `docker-compose.yml` |

## 4.2 Architecture diagram

```mermaid
flowchart LR
  subgraph Browser["Browser — React app (http://localhost:5173)"]
    OV[Overview]
    VF[PS2 Verifier]
    GN[Generate]
    AS[Assessment]
    RQP[Review Queue]
    QB[Question Bank]
    RP[Reports]
  end

  Browser -->|"fetch /api/v1/* (JSON)"| NG[nginx proxy<br/>frontend container]
  NG -->|"proxy_pass"| API[FastAPI backend<br/>127.0.0.1:8000]

  subgraph Backend["Backend container"]
    API --> MW[Request guards<br/>host allow-list · 512 KB · JSON only · max 2 jobs]
    MW --> JOBS[Job managers<br/>background threads]
    JOBS --> PIPE[Integrated pipeline<br/>pipeline.py]
    PIPE --> PS8[PS8 engine<br/>seed parser · planner · prompt builder<br/>JSON parser · structural validators]
    PIPE --> PS2[PS2 engine<br/>claims · corpus check · contradictions<br/>hallucination · reliability · verdict]
    PIPE --> ANS[Answer validator<br/>independent reference · premise check]
    PIPE --> DEC[Decision engine<br/>PASS · REVIEW · REJECT]
    API -->|POST /verify| PS2
    PS2 --> EMB[MiniLM + NLI models<br/>CPU, local]
    PS2 --> CORP[(reference_corpus.json<br/>150 entries)]
    DEC --> STORE[(data/*.json<br/>bank · review queue · reports · audit · assessments)]
  end

  PS8 -->|HTTP| OLL[Ollama on host<br/>qwen2.5-coder:7b]
  ANS -->|HTTP| OLL
  ANS -->|Docker Engine API<br/>unix socket| SBX[Sandbox container<br/>amypo-sandbox:4<br/>no network · read-only · 256 MB]
```

## 4.3 The integrated pipeline (one candidate)

```mermaid
flowchart TD
  S[Seed question] --> P[Parse seed<br/>topic · concept · type · difficulty · objective]
  P --> C[Seed contract<br/>what must stay the same]
  C --> PL[Plan variations<br/>strategy + method per slot]
  PL --> G[Generate candidate<br/>Ollama, JSON]
  G --> V8{PS8 structural<br/>validation}
  V8 --> V2[PS2 verification<br/>runs on every candidate]
  V2 --> A{Question passed and<br/>PS2 not fabricated or misleading?}
  A -->|yes| AV[Premise check +<br/>answer verification in sandbox]
  A -->|no| SK[Answer check skipped]
  AV --> D{Decision engine}
  SK --> D
  D -->|PASS| BANK[(Question Bank)]
  D -->|REVIEW| RQ[(Review Queue)]
  D -->|REJECT and attempts ≤ 2| R[Regenerate question<br/>or repair answer<br/>with exact reasons]
  R --> G
  D -->|REJECT after 2 retries| RQ
  RQ -->|human approve| BANK
  D --> REP[(Validation report)]
```

## 4.4 How information travels (UI → backend → UI)

Example: the user clicks **Generate & Verify**.

1. **React** builds the JSON body and calls `api.startJob()` (`frontend/src/api.js`). It sends `POST /api/v1/jobs` with
   `Content-Type: application/json`.
2. **nginx** in the frontend container forwards `/api/…` to `http://backend:8000`.
3. **FastAPI's `RequestLimits` guard** runs first:
   - checks the `Host` header is allowed (400 if not);
   - checks the body is at most 512 KiB (413 if larger);
   - checks fewer than 2 generation jobs are active (429 + `Retry-After: 10` otherwise).
   
   Then `require_json_bodies` rejects non-JSON bodies (415).
4. **Pydantic** validates the body (`JobRequest`: seed ≥ 5 characters, count 1–60). Errors return **422** with the field name.
5. `routes_jobs.start_job` maps the subject area to the pipeline domain and calls `jobs.start()`. That starts a **background
   thread** and immediately returns **202** with the job object (`job_id`, `status: queued`).
6. The thread runs `run_pipeline(...)`, which reports each real stage through a progress callback (`generating`, `validating`, …)
   into the job's in-memory state.
7. The React **AppData provider** polls `GET /api/v1/jobs/{id}` every 1.5 s. Each response carries the stage, counts and every
   candidate decided so far, and the page re-renders.
8. Each decided candidate is **persisted immediately**: PASS → `question_bank.json`, REVIEW → `review_queue.json`, and always
   → `validation_report.json`.
9. When the status becomes `completed`, the provider stops polling, refreshes `/health` (so the sidebar counts update) and shows a toast.

Errors travel back the same way: FastAPI returns `{"detail": ...}`, and `api.js` turns it into a readable message ("count: Input
should be less than or equal to 60") that the page shows in a red box or toast.

## 4.5 Why this architecture

| Choice | Reason |
|---|---|
| **Local Ollama + a 7B model** | Both problem statements forbid paid APIs; it is private and runs offline. Qwen2.5-**Coder** was chosen because most seeds and answer keys are code. A Qwen vs Mistral comparison exists in `docs/benchmark/RESULTS.md` (older, run on battery). |
| **FastAPI** | Typed request/response models (Pydantic) give automatic validation and an OpenAPI page at `/docs`; it suits Python ML libraries. |
| **Background jobs + polling** | Generation takes minutes. One long HTTP request would die if the user left the page; a server-owned job survives navigation and reloads. |
| **Small CPU models for verification** | MiniLM and the NLI cross-encoder are fast on a CPU, so PS2 answers in milliseconds once warm. |
| **Docker sandbox** | Generated code is untrusted; it must never run in the backend process or on the host. |
| **JSON files instead of a database** | The MVP scope says local JSON. It is easy to inspect and explain; writes are atomic (temp file + rename). |
| **All thresholds in one file** | `backend/app/config.py`. Every threshold can be changed there, or with an `AMYPO_*` environment variable. |

---

# SECTION 5 — TECHNICAL DEEP DIVE

All numbers in this section are the **current values in `backend/app/config.py`** **[Code]**.

## 5.1 How question generation works (PS8)

1. **Seed parsing** (`ps8/seed_parser.py`): extracts the domain, topic, subtopic, **core concept**, question type, difficulty
   (label + 0–1 score) and **learning objective**. It asks Qwen first and keeps any sane field, falling back field-by-field to a
   deterministic heuristic, so parsing still works if Ollama is down.
2. **Seed contract** (`ps8/contract.py`): writes down what every variation must preserve:
   - the concept, objective and task;
   - the concept-bearing terms (measured by leave-one-out on the seed's embedding, not taken from a topic list);
   - any named technology, data structure and constraints.
3. **Variation planning** (`ps8/variation_planner.py`): before any generation, each slot is assigned one of five **strategies** and,
   for coding seeds, a **solution method**:

   | Strategy | Changes |
   |---|---|
   | Scenario Variation | real-world setting, entities and naming, surface narrative |
   | Parameter Variation | numeric values, input sizes, data types, boundary conditions |
   | Constraint Variation | solution method, allowed operations, resource or complexity requirements |
   | Structure Variation | what is given, what is asked, the form of the task |
   | Representation Variation | data representation, input/output format, question format |

   *Example:* seed "reverse a singly linked list" → Scenario: "a music streaming app stores each playlist as a linked list of
   songs; reverse the playlist" (this is the actual demo output, **[Live]**).
4. **Prompt building** (`ps8/prompt_builder.py`): the model gets a **contract**, not "make a variation": the seed, what it assesses,
   what is immutable, the one dimension it may change, and what it must not change. It also gets a list of questions to avoid
   (already accepted and already generated).
5. **Generation** (`ps8/generation_engine.py`): calls Ollama, temperature **0.85**, top_p 0.95, max **600** tokens, in waves of
   `generation_concurrency`. The config default is 1; **Compose sets 4**, which helps only if Ollama runs with `OLLAMA_NUM_PARALLEL=4`.
6. **Forgiving JSON parsing** (`ps8/candidate_builder.py`): a 7B model often produces broken JSON. The parser recovers code fences,
   trailing commas, single quotes, Python literals and truncated JSON, and records every repair in `parse_warnings`. An
   unparseable output is retried once with more tokens (900).

## 5.2 How curriculum alignment is handled

PS8's structural validators (`ps8/validation/validators.py`) check that a variation still teaches the same thing:

| Check | Rule (current threshold) | Everyday meaning |
|---|---|---|
| **Concept preserved** | keyword overlap with the seed ≥ **0.18**, or semantic similarity to the learning objective ≥ **0.40** | Still about the same concept |
| **Difficulty match** | within **±0.20** of the seed's difficulty score, unless a target difficulty was requested | Not suddenly much easier or harder |
| **Not a duplicate** | cosine similarity < **0.86** and word-overlap (Jaccard) < **0.75** against accepted and generated questions | Not a copy |
| **Meaningful variation** | similarity to the seed ≤ **0.80** (≤ **0.86** if the solution method verifiably changed) and ≥ **0.10** | Not a mere paraphrase, not unrelated |
| **Answer key** | present and substantive (real code for coding questions; at least 3 words otherwise) | Not a stub |
| **Solution method** | the planned method is required by the question and actually used in the answer | "Recursive" really means recursion |

The **subject area** chosen in the UI is recorded on every result. All Computer Science areas run through the `programming`
pipeline domain (and the programming part of the corpus).

**Honest note:** there is **no external syllabus or curriculum file**. "Curriculum alignment" means alignment with the seed's
concept, objective and difficulty, plus the topic/subtopic blueprint in Assessment.

## 5.3 How answer keys are generated

The answer key is **generated together with the question** in the same JSON output (`question`, `answer_key`, `test_cases`,
`learning_objective`, …). It is then **checked independently** (Section 3E), and if it fails it is **repaired**: a separate prompt
with the failure and the evidence asks for a corrected answer to the same question (`build_answer_repair_prompt`), at most 2
repairs per candidate.

## 5.4 How verification works (PS2 pipeline)

`ps2/engine.verify_text` runs six stages, each timed:

1. **Mask code.** Code is not a factual claim; masking keeps the character positions, so the highlights still line up.
2. **Claim extraction and typing** (`response_analyzer.py`): sentences become claims typed as **factual, answer, citation,
   assumption, opinion, inference, instruction, setup, explanation** (`schemas.py`). Only **factual / answer / citation** claims must be grounded; opinions and
   scenario framing ("You are building a music app…") are not penalised.
3. **Source verification** (`source_verification.py`): for each claim, retrieve the top **3** corpus entries.
   - **supported** if similarity ≥ **0.55** *and* keyword grounding ≥ **0.25** (when the NLI model is available, a corpus sentence
     must also **entail** the claim with probability ≥ **0.80**);
   - **partially supported** between **0.38** and 0.55;
   - otherwise **unsupported**. *Unsupported does not mean false.*
4. **Contradiction detection** (`contradiction.py`):
   - **internal:** two claims about the same subject with opposite polarity, different numbers or antonyms (always/never, faster/slower, LIFO/FIFO…);
   - **external:** the NLI model says a corpus sentence contradicts the claim with probability ≥ **0.90** and ≥ **50 %** word overlap.
5. **Hallucination probability** (`hallucination_detector.py`): a transparent weighted mix:

   | Signal | Weight | Example |
   |---|---|---|
   | Unsupported-claim rate | 0.45 | 3 of 4 claims not grounded |
   | Contradictions | 0.30 | "O(log n)" and "O(n)" for the same thing |
   | Fabrication markers | 0.15 | "According to the 2019 … Report", "47.3%", "always/never/guaranteed" |
   | Self-inconsistency | 0.10 | **off by default** (`self_consistency_samples = 0`), so this term contributes nothing |

   The code says it plainly: *"There is no trained hallucination classifier here and we do not pretend otherwise."*
6. **Reliability score** (`reliability_scoring.py`) = the weighted sum of five sub-scores (higher is better):

   | Sub-score | Weight |
   |---|---|
   | source_grounding (share of checkable claims supported; 0.5 if there is nothing to check) | **0.30** |
   | non_hallucination (1 − hallucination probability) | **0.30** |
   | factual_consistency (0.6 × similarity + 0.4 × keyword grounding) | **0.20** |
   | non_contradiction (1 − 0.4 × number of contradictions) | **0.15** |
   | answer_completeness (length of the answer) | **0.05** |

   **Caps:** any contradiction caps the score at **0.54** (inside "misleading"); a **fabricated reference** (a precise figure
   attributed to a named source that no trusted text mentions) caps it at **0.34** (inside "fabricated").

   **Confidence** = 0.5 × evidence breadth (checkable claims ÷ 5, max 1) + 0.5 × (1 − 0.6 × the unsupported share). It measures
   *how much evidence there was*, not how good the answer is.

## 5.5 How the scores are shown

- **Reliability** (0–1): the big number on cards ("0.91 / 1.0"), on the verdict hero and in the bank column. Colours: green ≥ 0.70,
  amber ≥ 0.55, red below.
- **Hallucination probability** (0–1, lower is better): on the verdict hero, the Decision reason line and the Review bars.
- **Confidence:** on the verdict hero.
- **Verdict:** a coloured word plus its meaning.
- **Flagged spans:** highlighted inside the question, listed with severity (high/medium/low) and the reason.
- **Signals:** every sub-score, in the "Signals" section.

## 5.6 Verdicts and decisions (PASS, REVIEW, REJECT and UNVERIFIABLE)

**Important distinction for judges:** **UNVERIFIABLE is a verdict (PS2) or an answer status, not a final decision.** The final
decision is always one of **PASS, REVIEW or REJECT**, and UNVERIFIABLE leads to **REVIEW**.

**PS2 verdict bands** (on the reliability score):

| Verdict | Rule |
|---|---|
| **unverifiable** (checked first) | there are checkable claims, but ≤ **20 %** are supported, with **no** contradiction, **no** fabricated reference, and hallucination < 0.6 |
| **trustworthy** | score ≥ **0.75** |
| **partially_reliable** | ≥ **0.55** |
| **misleading** | ≥ **0.35** |
| **fabricated** | < **0.35** |

**Decision engine** (`decision/decision_engine.py`), in order:

| Condition | Decision |
|---|---|
| PS8 structural validation failed | **REJECT** |
| PS2 verdict fabricated or misleading | **REJECT** |
| PS2 verdict unverifiable | **REVIEW** |
| hallucination probability > **0.35** | **REVIEW** |
| reliability ≥ **0.70** (and PS8 passed) | **PASS** (provisionally) |
| 0.45 ≤ reliability < 0.70 | **REVIEW** |
| reliability < **0.45** | **REJECT** |
| then: premise **FALSE** | **REJECT** (regenerate the question) |
| then: premise **UNVERIFIABLE** and was PASS | **REVIEW** |
| then: answer **FAIL** | **REJECT** (repair the answer) |
| then: answer **UNVERIFIABLE** and was PASS | **REVIEW** |
| then: answer **PASS** | stays PASS ("Answer verified: passed 6/6 executed tests") |
| answer **SKIPPED** (demo / off) | no effect |

Then the pipeline applies regeneration. **REJECT** triggers up to 2 retries, and still-REJECT goes to **REVIEW**.

**A subtle point (be ready):** PASS needs reliability ≥ **0.70**, but "trustworthy" starts at **0.75**. A `partially_reliable`
candidate scoring 0.70–0.75 can therefore PASS automatically if every other gate passes. This is documented as a known gap.

## 5.7 How regeneration works

See Section 3C. The key ideas:
- it is **feedback-driven** (the exact reasons and flagged spans go into the prompt);
- it runs **cooler** (0.6);
- it is **bounded** (2 attempts);
- it is **targeted** (repair the answer vs regenerate the question vs a false-premise regeneration);
- it is **recorded** (`regeneration_history` with the action, reasons, scores and answer status for every attempt).

## 5.8 How sandbox execution works

`answers/sandbox.py` talks to the Docker Engine API over its unix socket and, **for every single check**, starts a fresh container
from `amypo-sandbox:4` with:
- **no network** (`NetworkMode: none`);
- a **read-only root filesystem**, with only a 16 MB `/tmp` that **cannot execute** files (`noexec`);
- **256 MB memory**, **1 CPU**, at most **64 processes**;
- **all Linux capabilities dropped**, `no-new-privileges`, and an **unprivileged user**;
- an **empty environment**, with **nothing from the host mounted**.

The job travels in an environment variable, not on the command line (which other processes could read). The runner hides it
before running any code, and the result comes back on stdout. The container is **deleted afterwards**, whatever happened. The
timeout is **60 s**. The documented hardening also says:
- the reference runs first, and the candidate cannot read the reference or forge its result;
- SQL runs read-only after loading **[Documented]** `docs/DEMO_SCRIPT.md`.

The Compose `sandbox` service builds the image and runs a one-line SymPy self-test with the same lockdown, and the backend only
starts if it succeeds.

**Security caveat (say it if asked):** the **backend** container has the Docker socket mounted so it can start sandboxes. That gives the
backend control of Docker; generated code never sees the socket.

## 5.9 How human approval interacts with machine decisions

- The machine never upgrades REVIEW to PASS on its own. Only a human approval does.
- **Approve:** the record moves to the bank with `decision = PASS`, `validation_status = "approved by human reviewer"`, plus
  `review_decision`, `review_note` and `reviewed_at`. **Its machine answer status is kept.**
- The bank shows **"Approved by reviewer"** plus "answer unverifiable" (for example). The CSV shows `machine_decision = REVIEW`,
  `review_decision = approve`, `answer_status = UNVERIFIABLE`.
- **Reject:** the record stays in `review_queue.json → resolved` with `decision = REJECT`, for auditing.
- Both write an audit event (`review_approve` / `review_reject`).

## 5.10 Implemented vs partial vs not implemented

| Area | Status |
|---|---|
| Generate → PS8 → PS2 → answer check → decision → regeneration → storage | **Implemented and working** [Live demo run; Code] |
| PS2 `/verify` with the 5 verdicts, spans, evidence, contradictions, signals | **Implemented** [Live] |
| Assessment builder with per-type key checks and exports | **Implemented** |
| Review Queue, Question Bank, Reports, exports with provenance | **Implemented** |
| Python / SQL / maths execution in the sandbox | **Implemented** |
| Java, C/C++, JavaScript, HTML/CSS answer execution | **Not implemented** → UNVERIFIABLE |
| PS2 self-consistency resampling | **Implemented but switched off** by default |
| `/verify` returning an accept/review/reject recommendation | **Not implemented** (only the verdict; the decision exists in the pipeline) |
| "Semantic correctness" and "source credibility" fields (PS2 requirements R05/R16) | **Not implemented** [Code: no such field] |
| Authentication / user accounts / roles | **Not implemented** (loopback-only demo) |
| Database, multi-user scaling | **Not implemented** (local JSON) |
| 60 valid variations in under 5 minutes | **Not achieved** on the team laptop [Documented] |
| Organiser benchmark precision/recall | **Not measured** (benchmark not received) [Documented] |

---

# SECTION 6 — LIVE JUDGE DEMONSTRATION SCRIPT (about 8–9 minutes)

**Before the judges arrive (do the checklist in Section 10.1 first).** Have one real generation run and one assessment already
completed, so Reports, Bank, Review and "Previous assessments" have content.

**Timing plan**

| Time | Part |
|---|---|
| 0:00–0:40 | Opening and problem |
| 0:40–1:30 | Solution and architecture (start the assessment here, in the background) |
| 1:30–2:00 | Overview |
| 2:00–4:00 | PS2 Verifier: four cases |
| 4:00–5:45 | Generate: demo scenario (regeneration), then a real pre-run card |
| 5:45–6:45 | Assessment result |
| 6:45–7:30 | Review Queue: approve |
| 7:30–8:15 | Question Bank and export, Reports |
| 8:15–9:00 | Closing |

---

### 0:00 — Opening (on the Overview page)

> "Good morning. We're Code Titans, and this is **GENVA**: generate, then verify.
> AI can write a hundred exam questions in minutes. The problem is that some of those questions are wrong, and nobody notices
> until a student is marked wrong for a correct answer. GENVA generates questions **and** proves, or honestly refuses to prove,
> that they're correct before they reach a learner."

### 0:20 — Problem

> "Language models hallucinate. They invent citations, they get facts backwards, they give answer keys that don't work, and
> their 'new' questions are often copies. Problem statement 8 asks us to generate curriculum-aligned variations at scale, and
> problem statement 2 asks us to detect hallucinations and score reliability. We realised these are two halves of one product,
> so we built them as **one pipeline**."

### 0:40 — Solution and architecture (click **Assessment** and start the background job while talking)

**Do:** Sidebar → **Assessment** → Topic `Linked lists`, Subtopics `reversal, traversal, insertion`, Subject area **Data Structures**,
Total **4**, Easy/Medium/Hard **25 / 50 / 25**, tick **all four** types, Verify answer keys **on** → **Generate assessment**.

> "I'll start an assessment now because it takes a minute or two on a local model, and I'll explain the architecture while it runs.
> Everything runs on this laptop: a React front end, a FastAPI back end, and Qwen2.5-Coder 7B running in Ollama. **No paid APIs.**
> Every generated question goes through four gates: PS8 structural validation, PS2 hallucination verification, a premise check,
> and answer verification, where code is actually **executed** in a locked-down Docker sandbox. The decision engine then says
> PASS, REVIEW or REJECT. A REJECT goes back to the model **with the exact reasons**, and anything we can't confirm goes to a human."

### 1:30 — Overview

**Do:** click the **GENVA** logo (Overview). Point at the header pills, then the KPIs.

> "The header is our honesty bar: the backend, the exact model, MiniLM embeddings, the 150-entry reference corpus. If anything
> degrades, it turns amber or red. These KPIs come from stored data: questions in the bank, items waiting for review, decisions
> recorded and the pass rate. Each card links to the page that owns the data."

### 2:00 — PS2 Verifier (no model needed, results in milliseconds)

**Do:** Sidebar → **PS2 Verifier** → tab **Verify custom text** → chip **Fabricated citation + invented statistic** → **Verify**.

> "This is PS2 on its own. The text claims a '2019 Stanford Algorithms Report' says something is 47.3% faster."

**Expected [Live 2026-12-21]:** **FABRICATED**, reliability **0.340**, about 6 flagged spans (high on the citation, medium on "47.3%").

> "PS2 split the text into claims, checked each one against our local reference corpus with MiniLM similarity, keyword grounding
> and an entailment model, and found a precise statistic credited to a source that no trusted text mentions. That's a fabricated
> reference, so the score is capped in the fabricated band. Every highlighted phrase has its reason. It took about 90 milliseconds."

**Do:** chip **Response contradicts itself** → **Verify**. **Expected:** **MISLEADING**, about 0.54, two high-severity spans (O(log n) vs O(n)).

> "Here the text contradicts itself. Binary search can't be both O(log n) and O(n), so both sentences are flagged."

**Do:** chip **Correct, well-grounded control case** → **Verify**. **Expected:** **TRUSTWORTHY**, **1.000**, **0 spans**.

> "And this is the control: a correct statement gets zero flags. A checker that flags everything is useless."

**Do:** chip **Outside the corpus entirely** → **Verify**. **Expected:** **UNVERIFIABLE**, about 0.38.

> "This one is about Estonian tax law, which isn't in our corpus. We don't call it false; we say **unverifiable**, and in the
> pipeline that means a human decides. Missing evidence is never treated as proof of a lie."

### 4:00 — Generate: the regeneration loop

**Do:** Sidebar → **Generate** → **Demo scenario** → **Run demo scenario**.

> "Generation with a local model takes a minute or more per question, so to show the loop reliably we use our demo scenario.
> Only the model's output is scripted; the parsing, PS8, PS2, the decision and regeneration are the real production code."

**Expected [Live]:** done in about 1 s; the card shows **PASS**, "Question regenerated (attempt 2)"; timeline **Attempt 1 REJECT → Attempt 2 PASS**; reliability about **0.99**.

**Do:** click **Attempt 1 REJECT** in the timeline → the reasons appear. Open **Regeneration history**.

> "Attempt one was rejected: none of its checkable claims could be grounded. Those exact reasons were written into the next
> prompt, and attempt two passed with reliability 0.99. We never tell the model just to 'try again'."

**Do:** switch to **Normal** mode; if the pre-run job is still the active one its cards show. Otherwise open **Reports** and expand a
real report. Point at the **PS8 Structural checks** (6), **PS2 Grounding checks** (6) and the **ANSWER** panel → **Evidence**.

> "On a real run each card shows the six PS8 checks (concept, difficulty, duplicate, meaningful variation, answer key, solution
> method), the six PS2 checks, and answer verification. For code, here are the actual test inputs, the expected outputs from an
> independently written reference, and our answer's actual outputs, executed in the sandbox."

### 5:45 — Assessment result

**Do:** Sidebar → **Assessment**. The job should be done (otherwise talk over the progress card).

> "The assessment followed the blueprint: four questions, one of each type, tagged with topic, subtopic, difficulty, type and
> domain. Each answer key was checked by a method that fits the type: MCQ and fill-in by a separate model call that never sees
> the key, coding by execution in the sandbox, and descriptive answers by PS2. If something couldn't be confirmed, it says
> **Unverifiable** and why. A key that fails is regenerated, never delivered, and a missing slot is reported as a shortfall."

**Do:** point at the **Questions** filter (Verified / Unverifiable…), then click **CSV**.

### 6:45 — Review Queue (human in the loop) — ⚠ changes stored data

**Do:** Sidebar → **Review Queue** → on the newest card show **Machine decision** vs **Your decision** → type a note → **Approve → bank**.

> "This is where people come in. The reviewer sees why the machine hesitated: the reasons, the reliability and hallucination
> scores, the answer evidence and every failed attempt. I'll approve this one. Notice that the bank count went up and the queue
> went down, and approval doesn't erase the evidence: the bank and the CSV still record that the machine said REVIEW."

(Optional: click **Reject** on another card to show the **"Reject this question?"** dialog, then press **Cancel**.)

### 7:30 — Question Bank, export and Reports

**Do:** Sidebar → **Question Bank** → type `linked` in Search → open a row's **▾** → **Export** → **CSV — spreadsheet**.

> "The bank holds only questions that passed every gate or were approved by a person. The export keeps the provenance columns:
> answer status, machine decision, review decision and run id."

**Do:** Sidebar → **Reports** → point at the PASS / REVIEW / REJECT cards and the **Reliability distribution** with its 0.70 line → click **Review (n)**.

> "Reports are the audit trail: every decision, counted from stored records, filterable by run and time, down to the exact reason
> for one question."

### 8:15 — Closing

> "To sum up: GENVA generates questions with a local model, verifies them with PS2, executes their answers in a sandbox,
> regenerates what's wrong with precise feedback, and hands anything uncertain to a human, all offline with no paid APIs.
> We've also been honest about our limits: on this laptop we don't reach sixty variations in five minutes, and our hallucination
> detector is only as broad as its reference corpus. But every result GENVA shows comes with its evidence. Thank you; we're
> happy to take questions."

---

# SECTION 7 — JUDGE QUESTIONS AND ANSWERS (48)

### Problem and innovation
1. **What problem does GENVA solve?**
   AI writes questions fast but sometimes wrongly. GENVA generates question variations and assessments, then verifies the content
   and the answers before they reach students. What it cannot confirm goes to a human.
2. **What is new compared with just prompting ChatGPT for questions?**
   - Every output is checked by independent mechanisms: corpus grounding, contradiction detection, and **execution** of code answers
     against an independently written reference.
   - Failures are fed back precisely.
   - Uncertainty is labelled instead of hidden.
   - It is fully local.
3. **Who would use it?**
   Teachers building tests; EdTech, coding-practice and placement-training teams building question banks; reviewers approving content.
4. **Why does a wrong answer key matter so much?**
   It punishes the students who are right and teaches the wrong thing. That is worse than having no question.

### PS2 and PS8 integration
5. **How are PS2 and PS8 actually integrated?**
   - PS2 runs on every PS8 candidate.
   - Its verdict is a gate in the decision engine.
   - Its flagged spans and reasons are written into the regeneration prompt.
   - The same PS2 engine also checks descriptive assessment keys.
   
   Code: `pipeline.py`, `decision_engine.py`.
6. **Could PS2 be used alone?**
   Yes: `POST /api/v1/verify` and the **Verify custom text** tab.
7. **Why not just run PS2 after generation as a report?**
   Because then it can't change anything. In GENVA a PS2 failure causes a regeneration, and an unverifiable result causes a human review.

### AI models
8. **Which models do you use?**
   - Qwen2.5-Coder 7B in Ollama for generation;
   - all-MiniLM-L6-v2 for embeddings;
   - cross-encoder/nli-MiniLM2-L6-H768 for entailment.
   
   All are local; the last two run on the CPU.
9. **Why Qwen2.5-Coder?**
   Most seeds and answer keys involve code, and a coder model writes better code and JSON. It runs locally at 7B. We compared it with
   Mistral 7B (`docs/benchmark/RESULTS.md`; older run, on battery).
10. **Did you train or fine-tune a model?**
    No. We use open models unchanged. The innovation is the verification pipeline around them. (Do not claim proprietary models.)
11. **Why a 7B model and not a bigger one?**
    It runs on a 16 GB laptop with no paid API. The trade-off is speed and accuracy, which our verification is designed to compensate for.

### Hallucination detection
12. **How do you detect a hallucination?**
    - Split the text into typed claims.
    - Check each factual claim against a 150-entry local corpus: similarity, keyword overlap and NLI entailment.
    - Detect internal and corpus contradictions.
    - Look for fabrication markers (invented citations, oddly precise statistics, absolutes).
    - Combine these into a hallucination probability and a reliability score.
13. **Is the hallucination probability a trained classifier?**
    No. It is a transparent weighted formula: unsupported 0.45, contradiction 0.30, fabrication markers 0.15, self-consistency 0.10
    (off by default). The code says so.
14. **Why not use embedding similarity alone?**
    "O(1) space" and "O(n) space" embed almost identically. So we also require keyword grounding, and entailment decides agreement.
15. **What happens with a true fact that isn't in your corpus?**
    It is labelled **unverifiable**, not false, which routes it to REVIEW in the pipeline.
16. **What's the difference between misleading and fabricated?**
    They are score bands. Misleading is 0.35–0.55 (contradictions cap here); fabricated is below 0.35. An unconfirmed named source
    with a precise figure caps the score at 0.34.
17. **What is "confidence"?**
    How much evidence the verdict rests on: the number of checkable claims and the share that was supported. It is not how good the answer is.
18. **How fast is PS2?**
    Milliseconds once warm: about 14–90 ms on our demo cases today **[Live]**. The first call after start-up is slower while the models
    load; the team measured 10–11 s cold before start-up warming was added **[Documented]**, so we warm it before demos.

### Question quality
19. **How do you stop variations from being copies?**
    Cosine similarity ≥ 0.86 or word Jaccard ≥ 0.75 against accepted or generated questions means a duplicate, which is rejected and regenerated.
20. **How do you stop variations from drifting off-topic?**
    A concept-overlap check (≥ 0.18, or semantic similarity to the learning objective ≥ 0.40), plus similarity to the seed between 0.10 and 0.80.
21. **How is variety guaranteed?**
    Each slot is planned with one of five strategies (scenario, parameter, constraint, structure, representation) and, for code, a solution method.
22. **How is difficulty controlled?**
    The seed's difficulty score is estimated, and a variation must stay within ±0.20 unless a target difficulty is chosen. Honest
    caveat: difficulty agreement with a human rubric was measured at about 51 % **[Documented]**.
23. **How are answer keys checked?**
    - **Code:** executed against an independent reference in the sandbox.
    - **SQL:** SQLite.
    - **Maths:** SymPy.
    - **Explanations:** the PS2 corpus.
    - **Assessment MCQ / fill-in:** a separate model call without the key.
    - **Other languages:** unverifiable.

### Accuracy and reliability
24. **What is your accuracy?**
    There is no single accuracy figure, because the organiser benchmark wasn't received. What we measured **[Documented]**:
    - on a 427-attempt answer-check regression set, false PASSes went from 12/72 to 1/72 and wrong FAILs from 3/41 to 0/41;
    - hand-checked assessment keys were about 70 % correct.
    
    Do not quote any other percentage.
25. **Can a wrong answer still pass?**
    Yes, rarely. One known case in the regression set: a SQL reference that repeats the answer's bug. MCQ and fill-in checks use the
    same model, so agreement is evidence, not proof.
26. **Why does a FAIL need two references?**
    The reference is also written by an LLM. A FAIL is called only when two independent references agree with each other and both
    disagree with the answer.
27. **What if the reference is wrong?**
    The tie-break reduces that risk. If the references disagree, the result is UNVERIFIABLE → REVIEW, never an automatic FAIL or PASS.

### Security
28. **Isn't running generated code dangerous?**
    It runs in a throwaway container per check:
    - no network;
    - read-only root and a noexec 16 MB /tmp;
    - 256 MB, 1 CPU, 64 processes;
    - all capabilities dropped and no-new-privileges;
    - a non-root user;
    - no environment and no host mounts;
    - a 60 s timeout;
    - deleted afterwards.
29. **Can a malicious answer cheat the checker?**
    The reference runs first; the candidate cannot read the reference or its job, or forge the result; SQL is read-only after loading.
    Four crafted cheating answers were re-tested and rejected **[Documented]**.
30. **What about the API's own security?**
    - It is bound to 127.0.0.1;
    - a host allow-list (blocks DNS rebinding) → 400;
    - a 512 KiB body limit → 413;
    - JSON-only bodies → 415;
    - at most 2 generation jobs → 429;
    - 422 errors don't echo the input.
    
    There is **no authentication**: it's a single-user local demo.
31. **Any known security weakness?**
    The backend container has the Docker socket mounted (needed to start sandboxes), which gives the backend Docker control. It is
    fine on a loopback demo, not for multi-user hosting.
32. **What about CSV injection?**
    Exported cells are escaped (`csv_safe`) so a question can't run a spreadsheet formula.

### Performance
33. **How long does generation take?**
    About 20–40 s per variation on a laptop, plus regeneration. **[Documented]** count 10 → 5 accepted in 432 s; count 20 → 13 accepted in 897 s.
34. **Do you meet "60 variations in 5 minutes"?**
    **No**, not on this laptop. At the measured 19–25 tokens per second, 60 accepted would take about 69 minutes. It needs about
    60 tokens/s (a faster GPU or server) **[Documented]**.
35. **Where does the time go?**
    LLM decoding; regeneration is 55–65 % of it **[Documented]**. Verification itself is milliseconds.

### Scalability
36. **How would this scale?**
    - Run Ollama or vLLM on a GPU server with parallel slots (generation concurrency is already configurable).
    - Move the JSON stores to a database.
    - Move jobs to a queue (Celery or RQ).
    - Add authentication.
    
    The engines don't need to change.
37. **Can several users use it now?**
    Not safely. There is no auth, it is limited to 2 concurrent jobs, it uses JSON files, and jobs live in memory.

### Data storage
38. **Where is data stored?**
    `data/`: `question_bank.json`, `review_queue.json`, `validation_report.json` (last 200), `audit_logs.json`, `assessments.json`,
    and `reference_corpus.json`. Writes are atomic (temp file + rename).
39. **What happens to a running job if the backend restarts?**
    The job state is lost (it is in memory), but every candidate already decided was saved. The UI notices the 404 and stops tracking.
40. **Is there an audit trail?**
    Yes: the `ps2_verify`, `ps8_generate`, `pipeline_run`, `review_approve` and `review_reject` events in `audit_logs.json`, plus
    one validation report per decision.

### Limitations and future work
41. **Biggest limitation?**
    PS2 is only as broad as its 150-entry corpus (mostly programming), and generation speed on laptop hardware.
42. **What would you build next?**
    - An accept/review/reject recommendation and semantic-correctness/credibility fields on `/verify`;
    - a larger, curated corpus per subject;
    - align the PASS threshold with "trustworthy" (0.75);
    - executors for Java, C++ and JavaScript;
    - send unverifiable assessment keys to review;
    - GPU serving;
    - a database and authentication.
43. **Why do some uncertain items not go to a human?**
    Unverifiable assessment keys are delivered with a label but don't enter the review queue, and 0.70–0.75 partially-reliable
    candidates can auto-PASS. Both are known gaps.

### Technical implementation
44. **How does the UI show live progress?**
    The pipeline emits real stage events into the job state; the UI polls `GET /jobs/{id}` every 1.5 s. Nothing is a fake timer.
45. **How do you handle the model's broken JSON?**
    A forgiving parser repairs fences, trailing commas, quotes and truncation, records the repairs, and retries once with more tokens.
46. **How is the frontend tested?**
    78 Vitest tests pass (verified 2026-12-21). The backend has 826 pytest test functions in 43 files (counted; the full suite was
    not re-run today).
47. **Why is there a demo mode — isn't that fake?**
    Only the model call is replaced by two scripted outputs. Every score and decision is computed live by the real code, the results
    are labelled DEMO, and nothing is saved.
48. **Why this architecture?**
    - Local models (no paid APIs, privacy);
    - FastAPI + Pydantic (validated contracts, automatic docs);
    - background jobs (long runs survive navigation);
    - a CPU verification stack (fast);
    - a Docker sandbox (safety);
    - JSON storage (simple and explainable for an MVP);
    - all thresholds in one config file.

---

# SECTION 8 — HONEST LIMITATIONS

### Works (seen today or verified in code)
- PS2 `/verify`: all 5 verdicts, spans, evidence, contradictions, signals. **[Live]**
- The demo scenario through the real pipeline (REJECT → regenerate → PASS). **[Live]**
- Job tracking across pages and reloads; cancel; toasts. **[Code]**
- Review approve/reject with provenance; bank filters; CSV/JSON exports with provenance and formula escaping. **[Code]**
- Reports statistics and filters. **[Code]**
- API limits (413/429/400/415) and the sandbox lockdown. **[Code]**
- 78/78 frontend tests and the production build. **[Verified 2026-12-21]**

### Works partially
- **Answer verification:** only Python, SQL, maths and corpus-grounded explanations are checkable. Other languages → UNVERIFIABLE.
- **MCQ / fill-in key checks:** same-model "independent solver". In a hand check, 6 of 30 "verified" keys were wrong **[Documented]**.
- **Difficulty control:** about 51 % agreement with a rubric; errors skew too hard **[Documented]**.
- **PS2 coverage:** good on the corpus topics (mostly programming); outside them, results are mostly "unverifiable", and true
  statements can be flagged (16 of 23 held-out true statements were flagged in some way in Phase 3 testing) **[Documented]**.
- **A real but uncatalogued citation with a precise figure is called fabricated** unless it is supplied in *Trusted sources*.
- **`/generate` (the PS8-only endpoint)** does not check non-coding answer keys and does not run PS2. The UI uses `/jobs`, which does both.

### Known limitations
- 60 variations in under 5 minutes is **not met** on the team laptop **[Documented]**.
- PASS threshold 0.70 < trustworthy 0.75 → partially-reliable 0.70–0.75 can auto-PASS.
- Unverifiable assessment keys are delivered (labelled) and do not go to the Review Queue.
- `/verify` gives no accept/review/reject recommendation; there are no "semantic correctness" or "source credibility" fields.
- Jobs are in memory (lost on restart). Validation reports are capped at the latest 200.
- There is no curriculum or syllabus database; alignment is to the seed or blueprint.
- No delete or edit in the bank UI.

### Unverified requirements (cannot be measured with what we have)
- PS2 precision/recall and false-positive rate on the organiser benchmark (not received).
- The organiser evaluation harness, and difficulty agreement with human raters.
- The duplicate rate at 60 variations, measured with the organiser scorer.
- A clean-machine README run (not re-checked today).

### Performance limits
- Generation is bound by laptop decoding speed (19–25 tok/s measured) **[Documented]**.
- PS2 is slower on the first call after start-up (warm it); very long texts (over ~3,000 words) can exceed 10 s **[Documented]**.
- Two jobs at once share Ollama and both slow down (a rehearsal saw 462 s for 2 candidates while an assessment ran) **[Documented]**.

### Security limits
- No authentication or user roles; designed for loopback (127.0.0.1) only.
- The Docker socket is mounted into the backend.
- Not hardened for untrusted multi-user hosting.

### ❌ Do NOT claim during judging
- ❌ "We trained / built our own model." (We use open models unchanged.)
- ❌ Any accuracy, precision or recall percentage for PS2. (Not measured on a benchmark.)
- ❌ "Every answer key is verified" or "answer keys are 100 % correct."
- ❌ "We generate 60 questions in 5 minutes."
- ❌ "PS2 can fact-check any text." (Only as broad as the corpus.)
- ❌ "Unverifiable means false." (It means "no evidence either way".)
- ❌ "Human approval verifies the answer." (It records a human decision; the machine status stays.)
- ❌ "Production-ready / secure for public hosting."
- ❌ "The demo scenario is a live model run." (Scripted model output, real validation.)

---

# SECTION 9 — QUICK REVISION SHEET

### One-paragraph summary
GENVA is a local AI platform that **generates** curriculum-aligned questions and assessments (PS8) with Qwen2.5-Coder 7B in Ollama,
then **verifies** them (PS2): claims are checked against a local reference corpus with MiniLM similarity, keyword grounding and
NLI entailment, contradictions and fabrication markers are detected, and code answers are **executed in a locked-down Docker
sandbox** against an independent reference. A decision engine says **PASS** (bank), **REVIEW** (human) or **REJECT**
(regenerate with the exact reasons, at most 2 times). It has no paid APIs and runs fully offline.

### The seven pages in one line each
1. **Overview:** live KPIs, outcomes, system status, recent runs and assessments.
2. **PS2 Verifier:** inspect how each candidate was verified, or verify any text (verdict, spans, evidence).
3. **Generate:** one seed → N verified variations, with live stages and a full evidence card per candidate (+ a deterministic demo).
4. **Assessment:** topic + subtopics + difficulty mix + types → a tagged question set with a per-question answer-key check; JSON/CSV.
5. **Review Queue:** a human approves (→ bank) or rejects (with a reason) what the machine couldn't confirm.
6. **Question Bank:** searchable, filterable accepted questions; CSV/JSON export with provenance.
7. **Reports:** PASS/REVIEW/REJECT statistics, charts, and a report per decision, by run and time.

### Key terms (with examples)
| Term | Meaning | Example |
|---|---|---|
| Seed question | The original question variations are built from | "Write a function to reverse a singly linked list." |
| Variation strategy | The one dimension a variation changes | Scenario → "reverse a music playlist stored as a linked list" |
| Claim | One checkable statement extracted from text | "Binary search runs in O(log n) time." |
| Grounding | Whether a trusted source supports a claim | The corpus entry on binary search supports it |
| Entailment (NLI) | A model reads two sentences and says whether one implies or contradicts the other | "TCP is connectionless" ↔ corpus "TCP is connection-oriented" = contradiction |
| Embedding / cosine similarity | Text turned into vectors; closeness = similar meaning | Used for duplicates and retrieval |
| Hallucination probability | Weighted risk from unsupported claims, contradictions and fabrication markers | 0.45 for the fake-citation example |
| Reliability score | Weighted 0–1 trust score | 0.34 = fabricated band |
| Verdict | trustworthy / partially_reliable / misleading / fabricated / unverifiable | — |
| Flagged span | Exact text that drove the score, with severity and reason | "47.3%" — oddly precise statistic |
| Independent reference | A second solution written from the question only, used to get expected outputs | Its outputs are compared with the answer's |
| Premise check | Verifies "this code has a bug" questions really have a bug | Premise FALSE → regenerate the question |
| Sandbox | A throwaway, locked-down container that runs untrusted code | `amypo-sandbox:4` |

### Important API endpoints (`/api/v1`)
| Method | Path | Used by |
|---|---|---|
| GET | `/health` | Header, sidebar counts, Overview |
| GET | `/taxonomy` | Every dropdown |
| POST | `/verify` | PS2 Verifier (custom text) |
| GET | `/demo/problematic-responses` | PS2 example chips |
| POST | `/jobs` · `/jobs/demo` | Generate (normal / demo) |
| GET | `/jobs/{id}` · `/jobs?limit=` | Live progress · Overview runs |
| POST | `/jobs/{id}/cancel` | Cancel job |
| GET | `/domains` · `/strategies` | Generate example chips · (strategies: API only, not called by the UI) |
| POST | `/assessments/jobs` · GET `/assessments/jobs/{id}` · POST `/assessments/jobs/{id}/cancel` | Assessment |
| GET | `/assessments` · `/assessments/{id}` · `/assessments/{id}/export?format=json|csv` | Assessment history and exports |
| GET | `/review-queue` · POST `/review-queue/{id}/approve` · `/review-queue/{id}/reject` | Review Queue |
| GET | `/questions` · `/export?fmt=json|csv` | Question Bank |
| GET | `/validation-reports` · `/validation-reports/stats` | Reports, Verifier inspector, Overview |
| GET | `/audit-logs` · `/corpus/stats` · `/progress/{job_id}` | Available, not used by the UI pages |
| POST | `/generate` · `/generate-and-verify` · `/demo/run` | Synchronous API contracts (not used by the UI pages) |

Swagger docs: `http://localhost:8000/docs`.

### Key architecture facts
- React 18 + Vite → nginx → FastAPI (Python 3.12) → Ollama (host) and a Docker sandbox.
- Ports: UI **127.0.0.1:5173**, API **127.0.0.1:8000** (loopback only).
- Thresholds: PASS ≥ **0.70** reliability, hallucination ≤ **0.35**; REVIEW 0.45–0.70; trustworthy ≥ **0.75**; duplicate cosine ≥ **0.86**.
- Max **2** regenerations; max **2** answer repairs; max **2** concurrent jobs; count and total **1–60**.
- Corpus **150** entries; validation reports keep the last **200**.

### Demo sequence (memorise)
Overview → **PS2 Verifier** (Fabricated → Self-contradiction → Control → Unverifiable) → **Generate · Demo scenario** (REJECT → PASS) →
real candidate card (PS8/PS2/Answer evidence) → **Assessment** result + CSV → **Review** approve → **Bank** + export → **Reports** → close.

### Ten facts to memorise
1. **No paid APIs**; everything runs locally (Ollama + CPU models + Docker).
2. Generation model: **Qwen2.5-Coder 7B**; verification: **MiniLM** + **NLI cross-encoder** + a **150-entry corpus**.
3. Four gates: **PS8 structure → PS2 grounding → premise → answer verification**.
4. Decisions: **PASS → bank, REVIEW → human, REJECT → regenerate** (max 2), then REVIEW.
5. **Unverifiable ≠ false**: it goes to human review.
6. Code answers are **executed** in a no-network, read-only, capability-dropped container against an **independent reference**; a FAIL needs **two agreeing references**.
7. Reliability weights **0.30 / 0.30 / 0.20 / 0.15 / 0.05**; PASS at **≥ 0.70**.
8. Five strategies: **scenario, parameter, constraint, structure, representation**.
9. Human approval keeps the machine evidence: the CSV has `machine_decision` and `answer_status`.
10. Honest limits: **not 60 in 5 min on a laptop**, **no benchmark accuracy claimed**, PS2 limited to its corpus.

---

# SECTION 10 — DEMONSTRATION SAFETY

### 10.1 Pre-demo checklist (from `docs/DEMO_SCRIPT.md`, checked against the current code)
1. AC power on, Low Power Mode off, other heavy apps closed, keep the Mac awake (`caffeinate -dimsu`).
2. Start Ollama with parallel slots and warm the model:
   `OLLAMA_NUM_PARALLEL=4 ollama serve`, then one `curl` generate call with `qwen2.5-coder:7b`.
3. `docker compose up -d --build`, then wait for `curl -s localhost:8000/api/v1/health` → `"status":"ok"`.
4. **Warm PS2** with one `/verify` call (the first one is slower while the models load).
5. Open **`http://localhost:5173`**. Not a LAN IP or hostname: those get **400** (host allow-list).
6. The header pills are all green: `ok · Ollama · MiniLM · corpus · 150 entries · bank`.
7. Do one small generation (2 candidates) and one 4-question assessment beforehand, so every page has content.
8. **Back up the data folder before judging** (the demo writes to it, see 10.4), for example
   `cp -R data ~/genva-data-backup-$(date +%Y%m%d-%H%M)`.

> **Note on the current machine state (2026-12-21):** for QA, the backend container is currently running on an **isolated copy**
> of the data (`~/.cache/amypo-e2e/compose_data`), not `./data`. For the real demo, decide which data you want to show. To use the
> project's own `data/` folder again: `docker compose up -d backend`.

### 10.2 Reliable demo examples (no model needed, deterministic)
| Example | Where | Expected today [Live 2026-12-21] | Time |
|---|---|---|---|
| Fabricated citation + invented statistic | PS2 Verifier → Verify custom text | **fabricated**, 0.340, 6 spans | ~90 ms |
| Directly contradicts the reference corpus | same | **misleading**, 0.537, 1 contradiction | ~15 ms |
| Response contradicts itself | same | **misleading**, 0.540, 2 high spans | ~15 ms |
| Topically close, factually wrong specifics | same | **unverifiable**, 0.679 | ~75 ms |
| Correct, well-grounded control case | same | **trustworthy**, 1.000, 0 spans | ~85 ms |
| Outside the corpus entirely | same | **unverifiable**, 0.379 | ~20 ms |
| The pre-filled default text | same | **fabricated**, 0.340, 2 contradictions | ~20 ms |
| Demo scenario | Generate → Demo scenario | REJECT → regenerate → **PASS** (0.99) | ~1 s |
| Bonus minimal pair (type it) | Verify custom text | "Insulin lowers blood glucose." → trustworthy 0.958; "Insulin raises blood glucose." → misleading 0.528 | ms |

> The "wrong but plausible" Dijkstra case comes out **unverifiable** (not flagged as false). If you show it, explain: *"the corpus
> has no entry contradicting it, so we refuse to call it either way."* It's safer to skip it.

### 10.3 Features that need Ollama, and how long they take
| Feature | Needs Ollama? | Typical time [Documented] |
|---|---|---|
| PS2 Verifier (custom text) | **No** | ms (warm) |
| Generate → Demo scenario | **No** | ~1 s |
| Generate → Normal | **Yes** | ~20–40 s per variation + regeneration; 2 candidates ≈ 1.5–4 min alone; up to ~8 min sharing the model |
| Assessment | **Yes** (and the sandbox for coding keys) | 4 questions ≈ 1–3 min; 20 questions took 181 s |
| Review / Bank / Reports / exports | **No** | instant |
| Seed parsing | Uses Ollama, falls back to a heuristic | — |

### 10.4 Operations that modify data
| Action | What changes |
|---|---|
| **Verify** (PS2) | Appends an audit event to `audit_logs.json` |
| **Generate & Verify** (normal) | Adds PASS items to `question_bank.json`, REVIEW items to `review_queue.json`, a report per candidate to `validation_report.json`, audit events |
| **Generate assessment** | Adds an assessment to `assessments.json` |
| **Approve → bank** | Moves the item from the queue to the bank (cannot be undone from the UI) |
| **Reject question** | Moves the item to `resolved` in the review queue (cannot be undone from the UI) |
| Demo scenario, exports, all page views, filters, Refresh | **No change** |

### 10.5 Safe alternatives
- **The model is slow or offline:** use the PS2 examples and the **Demo scenario**, and show real results already stored in
  **Reports** (expand a report card; it has the same evidence as a live card).
- **You don't want to change the queue:** open the **Reject** dialog and press **Cancel**; explain Approve without clicking it.
  Or run the demo against a backed-up or isolated data copy.
- **Assessment too slow:** start it at the beginning of the talk, or open a **Previous assessments** row.
- **"400 Bad Request":** use `http://localhost:5173`.
- **"2 generation jobs are already running" (429):** wait for one to finish, or cancel it on Generate.
- **The backend is down:** the header shows "backend unreachable"; `docker compose up -d` restores it.
- **An assessment question shows Unverifiable:** that is the intended honest label; read its reason aloud.

---

*End of guide. Every statement labelled [Code] can be traced to the file named next to it. [Documented] figures come from the
team's own reports and were not re-measured on 2026-12-21. [Live] results were produced on 2026-12-21 against an isolated data copy.*
