# GENVA — One-Page Summary (Team Code Titans)

**HackWithAMYPO 2026 · Integrated track: PS8 (Question Variation Generation) + PS2 (Hallucination
Detection & Reliability Scoring) · Ashadavid S J & Dinesh A, VSB College of Engineering Technical Campus**

## Problem
Instructors need many genuinely different versions of an assessment question, and whole
assessments, so answers cannot simply be copied between cohorts. LLM-generated questions bring
their own problems: paraphrased duplicates, drifted difficulty, wrong answer keys and fabricated
facts that reach students before anyone notices.

## Solution
A local pipeline of gates. **PS8 generates, PS2 verifies, and answers are executed.** A question
is released only if every gate passes.

1. **Plan before generating.** The seed is parsed into domain, concept, difficulty and learning
   objective. Each variation gets one of 5 framing strategies and, for coding, one of 4 solution
   methods, so variations differ in how they are *solved*, not only in how they read.
2. **Generate locally.** Qwen2.5-Coder 7B runs via Ollama in JSON mode, in parallel waves. No
   paid API is used anywhere.
3. **PS8 structural gate.** The variation must keep the seed's concept and objective, match its
   difficulty, and be neither a duplicate nor a paraphrase. A "recursive" answer must call itself.
4. **PS2 trust gate.** Claims are grounded against a 150-entry local corpus (MiniLM + a local
   entailment model), checked for contradictions and fabrication markers, and scored. Every
   flagged span has a reason.
5. **Answer verification.** Python and SQL answers run in a locked-down `amypo-sandbox:4`
   container against an independent reference that never saw the answer; maths is checked with
   SymPy. Explicit requirements ("input unchanged", "result returned") are checked directly.
6. **Feedback, not blind retries.** A rejected item is regenerated with its exact reasons (≤ 2
   retries). Anything unverifiable goes to human review, never to automatic PASS.
7. **Assessment generator.** Topic, subtopics, an Easy/Medium/Hard split and 1–60 questions
   across MCQ, fill-in-blank, coding and descriptive. Every question is tagged and has an answer
   key. Keys are checked: MCQ and fill-in by an independent model call without the key, coding
   in the sandbox, descriptive by PS2. A failing key is regenerated or excluded and reported as
   shortfall, never shipped. JSON/CSV export; Assessment page in the UI.

## What makes it different
- **Every label is checked.** Methods are confirmed in code, answer keys are executed, and a
  failed assessment key is never delivered.
- **Explainable end to end.** Every rejection, flagged span and answer verdict carries a
  human-readable reason, and every threshold lives in one config file.
- **Honest about uncertainty.** A thin corpus or an unsupported language leads to REVIEW, not
  a false PASS or REJECT. No accuracy figure is claimed until it has been measured.

## Measured results (Apple M5 laptop, 16 GB, qwen2.5-coder:7b)
- `/generate` 10 requested → 7 accepted in 526–582 s, 0 % duplicates (earlier code: 46 of
  60 accepted in 30 min).
- Assessment of 4 questions of 4 types, keys checked: 53–63 s, correct 25/50/25 split.
- PS2 `/verify`: ≤ 572 ms per response (limit < 10 s).
- Answer checker on a fixed regression set: false PASS 12/72 → **1/72**, spurious FAIL 3/41 →
  **0/41**, wrong answers detected 44/72 → **59/72**.
- Tests: 1205 backend (1204 pass, 1 documented frozen-baseline failure) and 76 frontend.

## Limitations and next steps
- **60 variations in under 5 minutes is not met:** ~33 tok/s aggregate means ≥ 10.3 min of pure
  decoding at best, and mistral:7b is not faster. Next: a faster model or GPU hardware.
- **1/72 false PASS remains** on the regression replay (a SQL reference that repeats the answer's
  bug). Next: an independent SQL reference (different model/prompt — needs approval).
- **The organiser benchmark and harness were not received**, so PS2 precision, recall and
  false-positive rate are unmeasured.
- The MCQ/fill-in solver is the same 7B model without the key: agreement is evidence, not proof.

Full status: `docs/INTEGRATION_COMPLIANCE_REPORT.md` (earlier: `docs/MVP_COMPLIANCE_REPORT.md`).
