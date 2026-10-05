# Phase 2.2: false-premise validation

## Goal

A generated question must not PASS when its own premise is objectively false. A "find the
error" question whose given artifact (code, SQL query, calculation) is actually correct is
a defective question. Today it PASSes because only the answer's final result is verified.
The real cases are H19 (correct SQL called broken), H49 (correct roots called wrong) and
M49 (correct derivative called wrong).

## Acceptance criteria (observable)

1. A premise-dependent question whose given artifact is correct gets premise `FALSE`,
   its decision is REJECT, and the pipeline regenerates the QUESTION. It never goes to
   answer repair. At the regeneration cap it is REVIEW, never PASS.
2. A premise-dependent question whose artifact is demonstrably wrong gets premise `TRUE`;
   answer validation then proceeds unchanged.
3. Premise `UNVERIFIABLE` (artifact not extractable or not executable, explanations and
   other domains, unsettled references) can never PASS: a would-be PASS becomes REVIEW.
4. A question with no defect claim (`NOT_APPLICABLE`) behaves exactly as before:
   - no new model calls;
   - no new sandbox runs;
   - identical decisions.
5. Demo Mode is unchanged and deterministic (answer verification off ⇒ no premise check).
6. Unchanged: PS8, PS2, Seed Contract, Strategy Contract, thresholds and the sandbox.
7. There is no topic- or ID-specific logic. H19, H49 and M49 appear only as test data.
8. Proof:
   - `.venv/bin/python -m pytest backend/tests` is green, both locally and inside the
     backend container;
   - `npx vitest run` in `frontend/` passes 18/18;
   - the answer-verification evaluation is re-run on the main and held-out sets.

## Architecture decision (ADR)

Options considered:

- **A. Put the check in PS8.** PS8 is local, deterministic and runs no models. It would
  need a reference model and the sandbox, duplicating execution plumbing.
- **B. A new standalone premise stage.** A parallel architecture.
- **C. A pre-check inside the existing answer validator. Chosen.**
  - It reuses the same reference cache (one model call serves the premise and the answer
    when the signature matches), the same `sandbox.run` and the same result model.
  - The result is attached to `AnswerValidation.premise`.
  - The decision engine treats `FALSE` as a *question* defect.

Consequences: answer verification and the premise check stay switched together
(`verify_answers`); there is no separate switch. PS8 keeps its sole responsibility for
form, drift and duplicates.

## Design

### 1. Detection: `premise_claim(question) -> str | None`, then material extraction

**Defect claim.** A small grammar matches the claim; it is not a list of exact phrases.
The defect noun must stand alone as the object of the claim.

- **Defect noun phrase (DNP).** An optional determiner (the|an|a|any|this|that|its|one|
  some), then a noun from {error(s), bug(s), mistake(s), flaw(s), issue(s), problem(s)}.
  It is **not** followed by a compound modifier from {handling, handler(s), message(s),
  code(s), case(s), check(s), checking, rate(s), log(s), bar(s), term(s)}, and not
  preceded by "-" ("error-handling").
- **The claim.** One of:
  - a finding verb from {find, identify, locate, spot, fix, correct, debug, diagnose,
    explain, point out, describe}, followed within 4 words by a DNP;
  - "what is wrong" / "what's wrong" / "what went wrong";
  - a copula or possession + defect: "is|are|was|were (not correct|incorrect|wrong|
    flawed|buggy|broken|faulty|erroneous)" or "contains|has|have … DNP";
  - a failure predicate: "does not|doesn't|did not|fails to|will not … work|produce|
    return|compute|give|sort|find".
- **Never on its own:** a bare "what is", "error-handling", "error messages", "handle
  errors", and "explain how errors are handled" (no DNP as the object).

**Material.** It is extracted from the question by the existing extractors: a Python
definition (`extract_python`), a query (`extract_sql`), or a stated mathematical result
(`_results_in` per sentence), chosen by the answer kind.

**Outcomes.**

- No claim ⇒ `NOT_APPLICABLE`: no extra work and an unchanged path.
- A claim, but no extractable material ⇒ `UNVERIFIABLE`. The question refers to material
  it doesn't contain, as in the real cases H04 and H09.
- A claim and material ⇒ the check in §2.

The strategy name is not used: `structure` also produces partial or worked solutions that
claim nothing.

### 2. Premise check (reusing the existing validators on the artifact)

- **Python.**
  - Extract the artifact from the question with `extract_python`.
  - Run `validate_python` on a copy of the candidate whose answer_key is the artifact,
    with no listed test cases. This is the same reference, inputs, comparison, tie-break
    and sandbox.
  - If the artifact's entry name differs from the answer's, alias it.
  - Artifact PASS (≥ `answer_min_tests` inputs) ⇒ FALSE.
  - Artifact FAIL (wrong output, crash or timeout) ⇒ TRUE.
  - Artifact UNVERIFIABLE, or no artifact ⇒ UNVERIFIABLE.
- **SQL.** Extract with `extract_sql` and run `validate_sql` on the artifact. PASS ⇒ FALSE,
  FAIL ⇒ TRUE, otherwise UNVERIFIABLE.
- **Maths.**
  - Use the same SymPy reference (`refs.reference("math", question)`, cached and shared
    with the answer check).
  - Collect the results the question states, per sentence, with the existing
    `_results_in`.
  - If any stated result set equals the independent calculation (`sandbox.run` math job)
    ⇒ FALSE.
  - If results are stated and none match ⇒ TRUE.
  - If no result is stated, or the reference isn't computable ⇒ UNVERIFIABLE.
- **Explanations, HTML and other non-executable answers** ⇒ UNVERIFIABLE.

### 3. Result model (additive)

`PremiseValidation`:

- status: `TRUE` | `FALSE` | `UNVERIFIABLE` | `NOT_APPLICABLE`;
- claim, artifact_kind, method;
- tests_run / tests_passed;
- execution_time_ms;
- reason, evidence.

It is stored on `AnswerValidation.premise`, which is optional and defaults to None.

### 4. Flow in `validate_answer`

The premise check runs first.

- **FALSE.** The answer is not checked: status SKIPPED, `method="premise"`, with a
  `failure_reason` naming the false premise.
- **TRUE or UNVERIFIABLE.** Answer validation runs as before.

### 5. Decision (`decide`)

Evaluated before the existing SKIPPED shortcut:

- **premise FALSE ⇒ REJECT**, with the reason "Question premise is false: …".
- **premise UNVERIFIABLE and decision PASS ⇒ REVIEW.**

Everything else is unchanged.

### 6. Regeneration (`run_pipeline`)

- Premise FALSE ⇒ `answer_only` stays False (the answer status is SKIPPED, not FAIL), so
  the existing question regeneration runs.
- `"false premise: <reason>"` is added to the structural reasons sent to `regenerate_one`.
- `failure_instructions` gets one branch for the `"false premise"` prefix:
  > The previous question claimed the supplied code/query/calculation is incorrect, but
  > independent validation found no error. Regenerate the QUESTION. Preserve the seed,
  > learning objective, domain, difficulty and strategy, and give material whose claimed
  > defect is objectively real.
- History records `premise_status` and `action="regenerate question (false premise)"`.

### 7. Metrics (additive)

- Summary: `premise_status_counts`.
- Job metrics: premise counts and `premise_validation_ms`.
- Stopwatch stage: `premise.validation`.
- `drift_eval` aggregate: false-premise detections, premise regenerations, premise time.

## Test matrix (`backend/tests/test_premise_validation.py`)

| # | Case | Level | Expected |
|---|---|---|---|
| 1 | Correct Python artifact claimed buggy (several generic fixtures) | sandbox | FALSE |
| 2 | Actually buggy Python artifact | sandbox | TRUE; answer still validated |
| 3 | Correct SQL claimed broken | sandbox | FALSE |
| 4 | Wrong SQL | sandbox | TRUE |
| 5 | Correct calculation claimed wrong (roots; derivative) | sandbox | FALSE |
| 6 | Wrong calculation | sandbox | TRUE |
| 7 | Defect claim with no extractable artifact / explanation answer | unit | UNVERIFIABLE ⇒ REVIEW |
| 8 | False premise then a valid regenerated question | pipeline | PASS on attempt 2, different question |
| 9 | False premise regenerates the QUESTION (the prompt carries the reason) | pipeline | `regenerate_one` called |
| 10 | No answer repair for a false premise | pipeline | `repair_answer` never called |
| 11 | Non-premise question: no premise work; same decision | pipeline/unit | NOT_APPLICABLE |
| 12 | Detection: paraphrases detected. NOT_APPLICABLE with code attached for: "What is an error-handling strategy for this function?", "Add clear error messages to this function", "Explain how errors are handled here", and worked/partial-solution questions | unit | |
| 13 | Decision table (FALSE/UNVERIFIABLE/TRUE × PASS/REVIEW) | unit | |
| 14 | H19, H49, M49 texts (data only) | sandbox | not PASS |

The existing suites for semantic drift, PS2 and Demo Mode must stay green.

## Security

No new execution path is added: the artifact runs through the same `sandbox.run`, with the
same container flags. Generated code never touches the host or the Docker socket. The
Docker-socket architecture is reviewed but unchanged.

## Non-goals

- PS2 or corpus changes for explanations.
- A second reference model.
- UI changes.
- Committing.

## Risks

- **Detection is lexical.** A defect claim phrased outside the grammar is missed, which
  leaves today's behaviour in place.
- **A wrong reference could agree with buggy material.** That would wrongly say FALSE,
  costing one question regeneration.
- **Each real-bug question costs about one extra model call,** the second-opinion
  tie-break when the artifact disagrees with the reference.
