# GENVA — hackathon demo script

Every step below is checked against the integrated build running under Docker Compose (Apple M5, 16 GB, AC power,
qwen2.5-coder:7b, sandbox image `amypo-sandbox:4`). Times are measured values; a busy machine is slower.

## Before the demo (10 min)

1. Plug in AC power, turn Low Power Mode off, close other apps that use the GPU/CPU, and keep the Mac awake
   (`caffeinate -dimsu` in a terminal).
2. Start Ollama with four slots and warm the generation model:
   ```bash
   OLLAMA_NUM_PARALLEL=4 ollama serve
   curl -s localhost:11434/api/generate -d '{"model":"qwen2.5-coder:7b","prompt":"ok","stream":false}' >/dev/null
   ```
3. Start the stack: `docker compose up -d --build` (generation concurrency defaults to 4) and wait until
   `curl -s localhost:8000/api/v1/health` reports `"status":"ok"`.
4. **Warm PS2 as well** — the first PS2 analysis after start-up takes about 10–11 s while its models load, which is
   over the 10 s requirement; every later call takes milliseconds:
   ```bash
   curl -s -X POST localhost:8000/api/v1/verify -H 'Content-Type: application/json' \
        -d '{"response_text":"Binary search runs in O(log n) time on a sorted array."}' >/dev/null
   ```
5. Open **`http://localhost:5173`** (or `http://127.0.0.1:5173`). The backend only accepts the hosts in
   `AMYPO_ALLOWED_HOSTS` (default: `localhost`, `127.0.0.1`, `::1`). Opening the UI through a LAN address or a
   machine name returns **400** unless that host is added, e.g. `AMYPO_ALLOWED_HOSTS='["localhost","127.0.0.1","192.168.1.30"]'`
   — and the ports are published on 127.0.0.1 only, so for a demo on another screen, mirror this laptop.
6. The header chips must all be green: **ok · Ollama · MiniLM · corpus 150 entries · bank**. Note: `/health` does not
   check the sandbox; the sandbox is checked by the Compose self-test (`docker compose ps -a` → `sandbox exited (0)`).
7. Optional safety net: run one 2-candidate generation and one 4-question assessment before the audience arrives,
   so the Bank, Review Queue, Reports and "Previous assessments" already have content. At most **two** generation
   jobs may run at once; a third gets a polite "try again" (HTTP 429).

## The demo (4–5 min)

| # | Show | Do | What the audience sees (measured) | Time |
|---|---|---|---|---|
| 1 | Overview | Open GENVA (it starts on Overview); point at the KPIs and the header chips | Bank, review queue, decisions and pass rate from live data; local model, embeddings and corpus ready — no paid APIs | 15 s |
| 2 | **PS2 — hallucination detection** | PS2 Verifier → **Verify custom text** tab → example **Fabricated citation + invented statistic** → Verify | Verdict **FABRICATED** (reliability capped at 0.34); a **HIGH-severity span** on "According to the 2019 Stanford Algorithms Report" and a **MEDIUM** one on "47.3%", each with a reason; recommendation to remove invented specifics; analysis in milliseconds (PS2 already warm). Contrast with demo case **Outside the corpus entirely** → UNVERIFIABLE ("the corpus is incomplete, so this is unverifiable rather than false") | 40 s |
| 3 | PS2 — contradiction | Demo case **Response contradicts itself**, then **Correct, well-grounded control case** | Contradiction → MISLEADING with the conflicting statements; this grounded control case → TRUSTWORTHY with **0** spans | 40 s |
| 4 | **PS8 — assessment generation** | Assessment → topic "Linked lists", subtopics "reversal, traversal, insertion", total 4, Easy/Medium/Hard 25/50/25, all four types, Verify answer keys on → Generate assessment | ≈ 1–3 min on its own (20 questions took 181 s). Usually 4/4 — in the 2026-12-20 rehearsal, run alongside step 6, it delivered 3/4 (1 verified, 2 UNVERIFIABLE) and reported the shortfall honestly; one MCQ, fill-in, coding, descriptive; tags on every question; per-question answer check: MCQ/fill-in re-answered by a **separate call to the same local model** that is not shown the key, **coding executed in the sandbox** against an independently written reference, descriptive checked by PS2; anything not confirmed is shown as UNVERIFIABLE with its reason. Then click **CSV** | 2–3 min (start it first, talk over it) |
| 5 | Input validation | **Before** pressing Generate in step 4 (the form is locked while an assessment runs): change Easy to 60, show the warning, then set it back to 25 | The total panel turns red and the request cannot be sent until the percentages add up to 100% | 15 s |
| 6 | **PS8 + PS2 — Generate & Verify** | Generate → seed "Write a function to reverse a singly linked list." → count 2 → Generate & Verify | ≈ 1.5–4 min on its own; **up to ~8 min when it shares the model with step 4** (rehearsal: 462 s, 2/2 → REVIEW). Show the pre-run if time is short. Run summary with PASS / REVIEW; a candidate's regeneration history (REJECT → … → REVIEW/PASS) with the PS8, PS2 and answer reasons fed back | run alongside step 4, or show the pre-run |
| 7 | Human review | Review Queue → on the newest item, show the **Machine decision** column (reasons, scores, answer verification) next to **Your decision** → **Approve → bank** | Toast; Bank count +1, queue −1; the bank row and the CSV export keep the answer status and the original machine decision (e.g. `answer_status UNVERIFIABLE`, `machine_decision REVIEW`) | 20 s |
| 8 | Reports & export | Reports (PASS/REVIEW/REJECT percentages per run); Question Bank → export | Aggregates and CSV/JSON with verification provenance | 20 s |

**Strongest points to say out loud**
- **Code answer keys are executed, not trusted:** each runs in a locked-down container (no network, read-only, no
  capabilities, memory and process limits) against an independently written reference; maths is recomputed with SymPy,
  and a FAIL needs two agreeing references.
- **The sandbox is isolated against cheating answers:** the reference runs first, the candidate cannot read the
  reference or its job, cannot forge its result or leave processes behind, and SQL runs read-only after loading. Four
  crafted wrong answers that used to pass are now rejected (re-checked on `amypo-sandbox:4`).
- **Honest uncertainty in the generation pipeline:** a candidate whose answer cannot be confirmed is UNVERIFIABLE and
  goes to human review, and a failed check never turns into PASS automatically. Human approval is recorded, and the
  answer status stays visible after approval.
- Measured on a 427-attempt regression set: false PASSes cut from 12/72 to 1/72 and wrong FAILs from 3/41 to 0/41.
- PS2 flags fabricated citations and invented statistics span by span, with reasons, in milliseconds once warm.

## Fallbacks

- **Model slow or busy:** use **Generate → Demo scenario** (deterministic reject → regenerate → pass) and the PS2
  demo cases, which need no model.
- **Backend stopped:** the header shows "backend unreachable" within ~5 s; `docker compose up -d` restores it.
- **"400 Bad Request" in the browser:** the page was opened through a host that is not in `AMYPO_ALLOWED_HOSTS`;
  use `http://localhost:5173`.
- **"Too many jobs" (429):** two generation jobs are already running; wait for one to finish.
- **An assessment question ends UNVERIFIABLE:** that is the intended honest label — explain it from its reason.

## Known limitations (say them before the judges ask)

1. **60 variations in under 5 minutes is NOT achieved** on this laptop. Valid AC measurements: `/generate` count 10 →
   5 accepted in 432 s; count 20 → 13 accepted in 897 s; aggregate decoding 19–25 tokens/s. At that rate 60 accepted
   variations take about 69 minutes; the target needs roughly 60 tokens/s. Regeneration is 55–65 % of the time.
2. **PS2 needs warming:** the first analysis after start-up takes 10–11 s (over the 10 s target); warm analyses take
   milliseconds, and texts beyond ~3,000 words can exceed 10 s.
3. **MCQ and fill-in answer checks use the same local model** without the key — agreement is evidence, not proof
   (6 of 30 "verified" keys were wrong in a hand check). Hand-checked assessment keys were ≈ 70 % correct overall.
   `/generate` (the PS8 contract endpoint) does not check non-coding answer keys at all.
4. **Not every uncertain result goes to a human:** unverifiable assessment keys are delivered in the set, labelled,
   without a review queue; the pipeline still auto-accepts PS2 `partially_reliable` results scoring 0.70–0.75; and a
   coding candidate with no checkable factual claim is labelled PS2 TRUSTWORTHY.
5. **PS2 beyond the demo cases:** the grounded control case gets zero flags, but on a held-out test set most true
   statements outside the small local corpus were still flagged in some way (16 of 23). A response that cites a
   named source with a precise figure is classified FABRICATED unless a trusted text names that source — a real
   report missing from the local corpus is therefore also called FABRICATED unless it is supplied as `source_context`.
6. 1 of 72 known-wrong answers still PASSes on the model-free regression replay (a SQL reference that repeats the
   answer's own bug).
7. The organiser benchmark and harness were not received, so PS2 precision/recall are not claimed.

See `docs/INTEGRATION_COMPLIANCE_REPORT.md` for the integrated PS2 + PS8 compliance status, and
`docs/PS2_REQUIREMENT_TRACEABILITY.md` / `docs/PS8_REQUIREMENT_TRACEABILITY.md` for every requirement.
