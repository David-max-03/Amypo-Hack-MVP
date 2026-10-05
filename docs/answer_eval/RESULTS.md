# Answer verification: measured results

## What is verified, and by what

A PASS now needs four separate checks. Each one verifies something different, and none
of them covers the others:

| Layer | Question it answers | Mechanism |
|---|---|---|
| 1. Question validation (PS8) | Is this a well-formed, non-duplicate variation of the seed? | Local; Seed and Strategy Contracts |
| 2. **Premise validation** (Phase 2.2) | If the question says its material is wrong, is it really wrong? | The material is run against the same independent reference as the answer |
| 3. Answer validation | Is the answer key correct? | Execution / SQLite / SymPy against an independent reference; PS2 evidence for prose |
| 4. PS2 grounding | Are the statements supported by the reference corpus? | Corpus, embeddings, entailment |

**Correction to Phase 2.1.** Phase 2.1 claimed that "every PASS carries a verified answer".
That was true of the *answers*, but it overstated what a PASS proved. The Phase 2.1 review
found 3 of 30 PASSes (H19, H49 and M49) that were "find the error" questions about
material that was in fact correct. Their answers verified, but the questions were
defective. Answer validation checks the final result; it never checked the question's
claim. Phase 2.2 adds that check (section 7). A verified answer still does not prove
everything about a question. Section 8 lists what the checks cannot see.

Real generations: Qwen2.5-Coder 7B on the host, the real PS8 and PS2, and the answer
validator executing in the `amypo-sandbox:1` container. Nothing was persisted. There are
10 seeds per set, one per domain, and 5 candidates per seed, with regeneration on.

Raw reports are in this folder: `main_answers_{on,off}_*.json`, `heldout_answers_{on,off}_*.json`
and `audit_of_unverified_passes.json`. Runs made with earlier, buggier versions of the
validator are kept in `superseded/`; see section 5.

## 1. The core question: were PASSed answers actually right?

Without answer verification, the pipeline passed 26/50 (main) and 24/50 (held-out)
candidates. `scripts/answer_audit.py` re-ran PS2 and the answer validator on those 50
accepted candidates:

| Accepted without answer checking | Main (26) | Held-out (24) | Total (50) |
|---|---|---|---|
| Answer verified correct | 16 | 10 | **26 (52%)** |
| Answer could not be verified | 9 | 9 | 18 (36%) |
| Answer failed | 1 | 5 | 6 (12%) |

Each of the 6 failures was checked by hand:

- **Correct outcome (2).** One answer's code does not run (`List` used without importing it).
  One queue answer is nonsense: `enqueue` keeps no state.
- **Debatable (3).** Two second-highest-salary queries return no row, or duplicate rows on
  ties, where the references return a single NULL or value. One word problem contradicts
  the equation it tells you to solve, and the answer followed the word problem.
- **False FAIL (1).** "2 meters by 3 meters" was misread. It was fixed after the audit
  (regression test `test_A_dimensions_stated_as_a_by_b_pass`).

So, of the answers the old pipeline accepted, about half are now *confirmed* correct by
execution or calculation. About a third cannot be checked: HTML, explanations the
corpus cannot confirm, and unsettled disagreements. A few are wrong or contestable.
Before this phase, none of these 50 answers had been checked.

## 2. Question, answer and grounding validity, reported separately

| | Main, off | Main, on | Held-out, off | Held-out, on |
|---|---|---|---|---|
| Candidates | 50 | 50 | 50 | 50 |
| **Question validity** (PS8 passed, final attempt) | 94% | 84% | 86% | 86% |
| **Grounding** (PS2 trustworthy / partially / unverifiable) | 26 / 0 / 24 | 23 / 3 / 24 | 28 / 2 / 20 | 23 / 5 / 22 |
| **Answer** PASS / FAIL / UNVERIFIABLE / SKIPPED | not checked | 17 / 0 / 25 / 8 | not checked | 17 / 2 / 24 / 7 |
| PASS / REVIEW / REJECT | 26 / 24 / 0 | 13 / 37 / 0 | 24 / 26 / 0 | 17 / 33 / 0 |
| Regeneration rate | 28% | 30% | 36% | 40% |
| Answer repairs (question kept) | — | 2 | — | 7 |

SKIPPED means the question failed PS8, or PS2 found it actively wrong, so its answer was
not checked. Question validity differs between "on" and "off" runs of the same set:
these are different samples (temperature 0.7), not an effect of answer checking.

In these Phase 2.1 runs, every PASS had its *answer* verified: 30 in total, made up of
20 executed code answers, 3 SQL, 6 maths and 1 explanation confirmed by the corpus. Three
of those 30 were nonetheless defective questions with a false premise (see the correction
above and section 7). In the "off" runs, no PASS answer had been checked.

Answers by method, with verification on (main + held-out):

| Method | PASS | FAIL | UNVERIFIABLE |
|---|---|---|---|
| Python execution | 21 | 2 | 3 |
| SQL (SQLite) | 3 | 0 | 0 |
| Maths (SymPy) | 9 | 0 | 1 |
| Explanation (PS2 grounding) | 1 | 0 | 37 |
| HTML/CSS (no executor) | — | — | 8 |

**Programming execution** (main + held-out, on), counted at each candidate's final
attempt:

- 206 test inputs executed; 195 passed and 3 failed.
- The other 8 were disagreements left UNVERIFIABLE, not counted as failures.
- 0 execution crashes and 0 timeouts.
- 44 test cases listed by the generator were checked against execution. The 2 flagged
  as wrong were both the in-place merge-sort false positive described below.
- At an earlier attempt, one genuinely wrong listed case (iterative binary search) was
  caught and repaired.

Of the 2 final FAILs in the held-out "on" run:

- **Merge sort: a false FAIL, fixed after the run.** Its listed test cases were compared
  with an in-place sort's `None` return value.
- **`queue_operations`: a likely false FAIL that can't be fixed generically.** The
  question's operation format is ambiguous and both references misread it in the same way.

Both candidates ended in REVIEW, not REJECT.

**Why PASS falls.** Explanations make up 4 of the 10 domains. An explanation passes only
when every statement in it is confirmed by the 150-entry corpus, and that happened for
1 of 38. Those candidates now go to REVIEW instead of PASS, as specified ("insufficient
evidence → REVIEW"). The same applies to HTML answers, which have no executor.

## 3. Repairs that worked (from the runs)

- **Iterative binary search** (main): correct code, but 1 of its 2 listed test cases had
  the wrong expected output. Repaired with the question unchanged, then PASS 8/8.
- **Quadratic `2x² − 7x + 3`** (held-out): the answer stated `1, 3/2` and later `1/2, 3`.
  Repaired, then PASS.
- **Second highest salary** (held-out): the query was wrong on 1 of 3 datasets.
  Repaired, then PASS 3/3.
- **Factorial** (held-out): the answer failed 10/10 executed inputs. Repaired, then
  PASS 10/10.
- **Book queue** (held-out): the answer failed 7/8 executed inputs. Repaired, then
  PASS 8/8.

The pre-repair answer text is not stored in the report, only its result and reason, so
these first failures were not re-inspected by hand.

## 4. Performance (measured: same machine, sequential, one Ollama slot)

| | Main, off | Main, on | Held-out, off | Held-out, on |
|---|---|---|---|---|
| Job wall time | 2284 s | 2880 s | 1850 s | 3257 s |
| Per candidate | 45.7 s | 57.6 s | 37.0 s | 65.1 s |
| Candidates / min | 1.31 | 1.04 | 1.62 | 0.92 |
| Answer validation stage (incl. reference model calls) | — | 540 s | — | 452 s |
| of which execution in the sandbox | — | 88 s | — | 10 s |
| Answer repair stage | — | 39 s | — | 244 s |
| PS8 validation / PS2 verification | 2 s / 9 s | 2 s / 8 s | 2 s / 7 s | 3 s / 10 s |

The direct cost of answer validation is **9–11 s per candidate**. Almost all of it is the
independent reference written by the model; execution in the sandbox takes 0.2–1.8 s per
candidate. The rest of the wall-time difference is extra regeneration and repair, and
sampling variance between runs.

Caveats:

- Runs are single samples.
- Ollama was restarted between the main and held-out runs.
- Unit-test runs briefly overlapped the held-out "off" run.

## 5. False failures found and fixed during the evaluation

Real outputs exposed validator bugs that unit tests built from hand-written answers had
missed. Each made correct answers FAIL or UNVERIFIABLE. Each was fixed generically, with
a regression test built from the real case:

1. **Recursive helper parameters.** The reference was shown `is_prime(n, divisor=2)` and
   passed values for `divisor`. Now only required parameters are shown and passed.
2. **`pop()` return values.** The question does not specify them. A method the answer
   made void is no longer compared; its effect is observed through the getters.
3. **Off-topic rule too strict.** "Round robin" schedules were called off-topic because
   they did not name the concept. Overlap with the question's own terms now counts,
   and bare results ("P2") are not judged.
4. **Sequences that observe nothing.** The reference wrote push/pop-only sequences. The
   answer's pure getters (found statically: they return a value and change nothing) are
   now called after each change. An exception ends a sequence at that operation, instead
   of discarding it.
5. **Maths extraction.** It handled units ("29 mph^-1"), "is 6", sentences, an
   intermediate result followed by the final one, and rejected alternatives
   ("x = 2 instead of x = 1"). An opening result that the working contradicts is a FAIL.
6. **Flattened inputs.** Multi-argument inputs written as one flat list are split back
   into cases. A reference that forgets `symbols('x')` now runs.
7. **In-place algorithms.** An answer returning `None` is compared through its mutated
   argument, for both executed inputs and listed test cases.
8. **"A by B" results.** "2 meters by 3 meters" now reads as two results.

The main "on" run used the code before fixes 7 and 8. The held-out "on" run used the
code before fix 8 and before the listed-case part of fix 7. These two fixes only turn a
false FAIL or UNVERIFIABLE into PASS. The main run had no FAIL, and its two
UNVERIFIABLE code answers are unrelated (an unsettled disagreement, and no reference),
so its outcomes would not change. In the held-out run, the merge-sort FAIL would
change. The one held-out maths answer that ended UNVERIFIABLE was not re-checked under
fix 8. Neither run was repeated.

## 6. Known limits

- **References come from the same local model.** When a question is ill-posed or
  ambiguous, two references can agree on the same wrong answer. Two real cases: an
  over-constrained recursive prime question, and `queue_operations`. Setting
  `AMYPO_REFERENCE_TIEBREAK_MODEL` (for example `mistral:7b`) makes the tie-break come
  from a different model; this was not evaluated here.
- **Representation choices are not normalised.** No row vs a NULL row in SQL, and
  duplicates on ties, can make a defensible answer FAIL.
- **Explanations rarely pass.** They are graded only against the 150-entry corpus, which
  is honest about what it cannot confirm but small.
- **Not executed:** Java, C/C++, JavaScript and HTML/CSS.
- **Not executed:** answers whose interface is not a top-level function or a class, such
  as methods without a class or closures. These are UNVERIFIABLE.

## 7. Phase 2.2: false-premise validation (measured)

**The problem.** "The following query does not work; fix it" is only a valid question if
the query really does not work. Answer validation verified the corrected query and so
passed the question, even when the "broken" query was already correct.

**The mechanism** (`backend/app/answers/premise.py`).

- **Detection.** A defect claim must be about material the question presents. It is
  matched by a small grammar, not a phrase list: "the error in the query", "the function
  contains a bug", "the student's solution is incorrect", "what is wrong", "does not work".
  The following are not claims:
  - "explain why it does not return";
  - "error-handling";
  - "standard error";
  - "find errors in a log file".
- **The check.** The material the question gives (a fenced code block, a query, or a
  result the question attributes to someone) is validated exactly as an answer would be:
  same reference, same inputs, same sandbox, compared in strict order.
- **Outcomes.**
  - **FALSE:** the material matches the reference on at least two distinct expected
    results. The question is rejected and the QUESTION is regenerated, with the reason;
    the answer is never repaired.
  - **TRUE:** the material runs and produces wrong results against the reference.
    Answer validation then continues as before.
  - **UNVERIFIABLE:** no material in the question, prose, HTML, a non-functional claim
    ("performance issue"), identical reference results, or **SQL that SQLite cannot
    run**. A syntax error, or an unknown table or column, can come from another
    dialect (SQL Server `TOP`, PostgreSQL `::`) or from names the generated schema chose
    differently, so it is not proof of a defect. The question cannot PASS and goes to
    REVIEW.
  - Questions without a claim do no extra work.

**Replay on the identical Phase 2.1 candidates** (`scripts/premise_replay.py` →
`premise_replay.json`; live references, real sandbox):

| | Count |
|---|---|
| Candidates with a defect claim | 9 of 100 |
| Premise FALSE | 4 (H19, H49, M49, M19) |
| Premise UNVERIFIABLE | 5 (H04, H09: "the following function" is not in the question; M14, M34, H39) |
| PASS → REJECT (question regenerated) | **H19, H49, M49** |
| PASS → REVIEW | **H04, H09** |
| **PASS, Phase 2.1 → with premise validation** | **30 → 25** |
| The other 25 PASSes | unchanged (no claim, so no premise work) |

Every FALSE verdict was checked by hand. In all four, the material really is correct: the
standard second-highest-salary query, x = 2 and x = 3 for x² − 5x + 6, g′(x) = 12x² − 2,
and the standard duplicate-email `GROUP BY … HAVING` query. M19 does not change a
decision, because PS8 had already failed that question.

**Fresh runs with premise validation** (new samples, so not directly comparable):

| | Main | Held-out | Total | Phase 2.1 total |
|---|---|---|---|---|
| PASS / REVIEW / REJECT | 19 / 31 / 0 | 9 / 41 / 0 | **28 / 72 / 0** | 30 / 70 / 0 |
| Premise TRUE / FALSE / UNVERIFIABLE (final) | 0 / 0 / 0 | 1 / 1 / 4 | 1 / 1 / 4 | — |
| False-premise detections (all attempts) | 0 | 3 | 3 | — |
| Question regenerations for a false premise | 0 | 2 | 2 | — |
| … that then reached PASS | — | 0 | 0 | — |
| Answer repairs | 11 | 1 | 12 | 9 |
| Semantic-drift failures (final) | 0 | 2 | 2 | — |
| Question validity (PS8) | 94% | 86% | | 84% / 86% |

What these runs show:

- **Main run.** It happened to contain no "find the error" question: its `structure`
  variations were recursion constraints, worked examples and extension tasks. The fresh
  run therefore says little about the new path, which is why the replay above is the
  primary evidence.
- **Held-out run: correctly handled.**
  - A buggy factorial: premise TRUE (5 of 6 inputs failed), the answer verified, PASS.
  - Two questions citing "the following implementation" without including it:
    UNVERIFIABLE, then REVIEW.
  - A deadlock-code question and a CSS question: UNVERIFIABLE, then REVIEW.
- **Held-out run: the regeneration limit.** A second-highest-salary question was FALSE on
  all three attempts. The model regenerated the same correct query each time despite the
  targeted instruction, so the candidate ended in REVIEW and never PASSed.
- **The guard added after that run.** All 3 of that question's reference datasets
  expected NULL, which cannot distinguish a correct query from one that always returns
  NULL. After the run a guard was added: FALSE requires at least two distinct expected
  results. With it, this case is UNVERIFIABLE, and the outcome is the same (REVIEW).

**Performance.**

- **The premise check runs only for questions with a defect claim** (9 of 100 in the
  replay; about 6 of 50 in the held-out run). Other questions pay nothing.
- **Held-out run:** 46.3 s of premise validation in total, about 5.8 s per checked
  question. Most of that is the reference model call, which the answer check then reuses
  from the cache.
- **Replay:** 7–16 s for questions whose material was executed, and 0 ms when the
  material is missing or not executable (mean 4.9 s over 9).
- **Whole runs:**

  | | Main, 2.1 → 2.2 | Held-out, 2.1 → 2.2 |
  |---|---|---|
  | Per candidate | 57.6 → 68.9 s | 65.1 → 61.3 s |
  | Candidates / min | 1.04 → 0.87 | 0.92 → 0.98 |

  These differences are dominated by sampling: the main run's regeneration rate was
  46% against 30%, and it had no premise work at all. They are not an effect of premise
  validation.

## 8. What verification still cannot see

- **Wrong material that passes the inputs.** A defect that no sampled input hits makes
  the material look correct; FALSE needs at least two distinct expected results, but
  sampling can still miss an edge case.
- **Misreadings shared with the reference.** If the question is read the same wrong way
  by the answer and the reference (Phase 2.1, M47), both agree.
- **Questions without a recognised claim.** A false premise phrased outside the
  detection grammar is not checked, and the item behaves as before Phase 2.2.
- **Premises about prose, HTML/CSS, or non-functional properties.** These are
  UNVERIFIABLE, so they go to REVIEW and are never confirmed.
- **Weak answer oracles.** Identical expected results weaken answer checks too (Phase
  2.1, H17). The distinct-results guard applies only to premise verdicts; answer
  validation is unchanged.
