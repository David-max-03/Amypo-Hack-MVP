# E1.3 S6 — Generalization root-cause analysis (E7a)

**Status:** analysis only. No code, prompt, harness, dataset, label, mutant or run evidence was changed; no
model was run; E7b was not started. Every statement below is traced to E7a evidence
(`docs/e13_eval/runs/E7a/*`) and to the checker code at HEAD `e362bc9`. Where a conclusion is an inference
rather than a measurement it is marked *[inference]*; projected effects of fixes are *[estimate]* and
untested.

**Sources read:** the four E7a run directories (427 attempts; 684 model captures, 3 of them stranded),
`EXECUTION_ENVIRONMENT_NOTES.md`, `labels.json`, `mutants.json`, `r1_exec.json`, `r2.json`, `M1_3_PLAN.md`
§6–§7 and §12, and the checker: `backend/app/answers/validator.py`, `reference.py`, `input_format.py`,
`sandbox/runner.py`, `backend/app/core/ollama_client.py`, `backend/app/config.py`.

Because every answer returned the same verdict in all three attempts (127/127; references are seeded),
per-attempt and per-answer rates are identical and this report counts **answers**. The reference responses
examined are those captured during attempt 1; the seeded attempts 2–3 produced the same verdicts with the
same failure reasons.

---

## 1. Executive summary

E7a baseline (unchanged E1.2 checker): **S1 false PASS 12/72 answers (16.7%)**, **S2 spurious FAIL 3/41
(7.3%)**, **D1 detection 44/72 (61.1%)**, UNVERIFIABLE on W 16/72 and on C 4/41. Repeatability 100%. No
verdict was caused by the execution environment (all 684 model calls HTTP 200, no sandbox error, no
timeout; the battery-window attempts repeated identically on AC).

The 31 failures (12 + 3 + 16) reduce to **seven root causes**, four of them architectural:

| # | Root cause | Type | S1 | S2 | W UNV | Other effect |
|---|---|---|---|---|---|---|
| RC1 | **Explicit behavioural requirements are never checked** ("the original list must remain unchanged", "return the sorted array"): only return values are compared, an in-place result is accepted as a return, and the model-written references violate the same requirement | architectural | **6** | – | – | blocks 9 more wrong answers (RC2) |
| RC2 | **The question's node contract never reaches the sandbox**: node classes are recognised only by a fixed pointer list (`next`, `next_node`, `nxt`, `link`); each side gets nodes from its own namespace, falling back to a harness `ListNode(val, next)`; an answer crash on that substitute counts as the answer's failure | architectural (surfaced in linked lists) | – | **2** | **10** | 5 D1 detections are artefacts |
| RC3 | **A PASS rests on one model-written reference; references share the answer's blind spots and choose few, non-adversarial inputs** | architectural | **4** | – | – | – |
| RC4 | **Maths result extraction and decision rule**: regex clause splitting ("decrease **by** 2" read as a result); a matching conclusion rescues a wrong headline unless both are plain numbers with no value in common | domain (maths) | **2** | **1** | – | – |
| RC5 | **Reference generation is brittle and has no retry in maths/SQL**: token-limit truncation, JSON-in-code corruption, one-line programs, undeclared SymPy symbols — repeated identically by the fixed seed | architectural | – | – | 3 | 2 C answers UNVERIFIABLE; diagnostic mutant UNVERIFIABLE |
| RC6 | **Non-function interfaces are unsupported** (closure factories, module-level state), and cases share one interpreter | capability | – | – | 2 | 1 C answer UNVERIFIABLE |
| RC7 | **Maths result shape**: tuple solutions vs listed values never compare | capability | – | – | 1 | 1 C answer UNVERIFIABLE |

(W UNV column: RC2 10, RC5 3 = `q_bc91280ccd` + 2 mutants, RC6 2, RC7 1 → 16.)

Two findings dominate the safety picture:

1. **S1 cannot reach 0 while PASS depends only on agreement with a model-written reference.** For the 15
   "must not modify the list" questions, every model call made during attempt 1 (30/30 reference responses)
   produced code that modifies the list, and the SQL reference wrote the answer's own bug. A requirement
   that the reference model ignores can only be checked deterministically.
2. **Fixing RC2 alone would raise S1.** Nine wrong answers that violate the immutability requirement are
   currently UNVERIFIABLE (7) or FAIL for an artefact reason (2) only because RC2 breaks their execution.
   Once their nodes are built correctly they will be compared with references that also mutate the list and
   will very likely PASS *[inference]*. **RC1 and RC2 must be fixed together.**

---

## 2. False PASS analysis (12 answers, all PASS on 3/3 attempts)

Code path common to the Python PASSes: `validate_python` (`validator.py:493`) → first qualified reference →
`_same` per input (`validator.py:629`) → no disputed input, so no tie-break → `tests_run ≥ answer_min_tests`
→ PASS (`validator.py:728`). A PASS never needs a second reference.

### 2.1 Natural answers (7)

| # | Answer | Requirement in the question | What the answer does | Why the verifier PASSed | Code responsible | Failure class |
|---|---|---|---|---|---|---|
| 1 | `r1-heldout-algorithms-4` (R1, Python) | "Implement the merge sort algorithm and **return the sorted array**" | Sorts in place and returns `None` | The reference returns the sorted list; `_same` treats "returns `None` and its argument afterwards equals the other side's return value" as equivalent (in-place design accepted as a return). 7/7 usable inputs "passed" with `actual: None; argument afterwards [...]` | `validator.py:380–385` (`_same`, in-place equivalence) | **comparison** (requirement interpretation: an explicit return contract is overridden) |
| 2 | `r1-heldout-database-1` (R1, SQL) | "If there is only one unique salary, the query should return that salary" | `MAX(salary) WHERE salary < MAX(...)` → NULL for one distinct salary | The reference query is the same query (same bug). Dataset 1 (one salary) gives NULL for both; datasets 2–3 agree. 3/3 datasets agree → PASS. A second reference is asked only on disagreement | `validator.py:946–1020` (single reference; second only at `:994`) | **reference generation** (common-mode error) |
| 3–7 | `r2-q_f42f319e46`, `q_6d69508f0d`, `q_b4b7cf57ea`, `q_c6038c4b0b`, `q_5d9efa308d` (R2, Python) | "The function **must not modify the original list's nodes** in any way" / "the original list must remain unchanged" | Reverses the list in place (re-links the caller's nodes) | The reference reverses in place too; return values match on all 8 inputs. `_same` compares `args_after` only when both sides return `None` (`:367–374`), so the modified argument is never examined — and since the reference mutates identically, comparing it would not help | `validator.py:364–375` (`_same`); `reference.py:34–55` (prompt has no requirement checklist) | **requirement interpretation** (not checked) + **reference generation** (common-mode) |

Evidence for the common-mode claim: for the 15 R2 answers labelled `wrong:mutation`, all 30 model responses
captured during their attempt 1 contain code that assigns `.next…` on the input nodes. The outcome of those
15: 5 PASS (above), 7 UNVERIFIABLE and 3 FAIL — **none of the 10 non-PASS verdicts is caused by the
mutation**: the 7 UNVERIFIABLE and 2 of the FAILs come from RC2 (§5), and 1 FAIL (`q_c6e5806c04`) from the
generator's own listed tests disagreeing with both programs.

### 2.2 Mutants (5)

| # | Mutant | Injected defect | Why the verifier PASSed | Code responsible | Failure class |
|---|---|---|---|---|---|
| 8 | `m-r1-main-programming-2` | Prime test loop stops one short: 4, 9, 25, 49 count as prime | The reference's 8 inputs were 29, 30, 2, 1, 97, 100, 23, 24 — no prime square — so the mutant agrees on all of them. The question fixes the domain at 2–100 (99 values) | `reference.py:49–55` (inputs chosen by the model); no input augmentation anywhere | **reference generation** (input coverage) |
| 9 | `m-r1-main-programming-3` | `k*k >= n` stop test: odd prime squares (9, 25, 49) count as prime | Inputs 7, 10, 2, 1, 97, 100, 29, 4 — no odd prime square | same | **reference generation** (input coverage) |
| 10 | `m-r1-main-data_structures-3` | Min-stack records a new minimum only if strictly smaller; breaks on duplicate minima | 8 operation sequences, none pushes the current minimum twice | `reference.py:57–62` (`_OPS_INPUTS`) | **reference generation** (input coverage) |
| 11 | `m-r1-heldout-mathematics-2` | Opening "x = 1 and x = −3" (working still says 1 and 3) | Opening {1, −3} ≠ reference {1, 3}, but the concluding result {1, 3} matches. The contradiction rule fires only if the two results share **no** value; they share 1 → PASS | `validator.py:1131–1140` | **comparison** (decision rule) |
| 12 | `m-r1-heldout-mathematics-3` | Opening "2(x − 1)(x + 3)" (working ends "2(x − 1)(x − 3)") | Opening ≠ reference; concluding matches. The contradiction rule needs both results to be plain numbers (`_is_number`); these are expressions → PASS | `validator.py:1091–1093`, `:1131–1140` | **comparison** (decision rule) |

---

## 3. Spurious FAIL analysis (3 answers, FAIL on 3/3 attempts)

| Answer | Cause | Does the verifier count a reference/extraction/harness failure as the answer's failure? |
|---|---|---|
| `r1-main-mathematics-0` (maths) | Answer: "The derivative of C(p) is −2. … the number of customers is expected to decrease by 2." Opening result −2 matches SymPy. `concluding_math_answers` takes the last sentence that states a result; `_results_in` splits clauses on `\s+(?:or\|and\|by)\s+` (`validator.py:1050`), so "decrease by 2" yields the "result" **2**. −2 and 2 are both numbers with no shared value → "the answer states two different results" → FAIL (`:1131–1138`) | **Yes — extraction error.** The mathematics is correct; the "second result" is an artefact of clause splitting on "by" in an explanatory sentence (a magnitude whose sign is carried by "decrease") |
| `r2-q_e9de53dc5d` (R2, C) | The question defines `class Node: def __init__(self, value=None, next_node=None)`. The answer (correctly) relies on it and does not redefine it. The reference copies the class into its code. In the sandbox each side builds its nodes from **its own** namespace (`runner.py:183–189`): the reference gets real `Node` objects; the answer, having no node class, gets the harness `ListNode(val, next)` (`runner.py:163–167`), and `head.next_node` raises `AttributeError` on 7/8 inputs. The input built without error, so it is not a `build_error` (`runner.py:296–299`); it is recorded as an answer error. The tie-break's second reference also defines `Node` and agrees with the first → "two independent references agree … and not with the answer" → FAIL | **Yes — harness input-construction failure counted as the answer's runtime error.** The two references agreeing is not independent evidence against the answer: they agree with each other because both were given real nodes |
| `r2-q_bed1d7f109` (R2, C) | Same mechanism: question-defined `TransactionNode(timestamp, details, next_node=None)`; answer has no class; harness `ListNode` lacks `next_node` | **Yes — same as above** |

Related artefacts (verdict right, reason wrong — counted in D1): the two mutants of these parents
(`m-r2-q_e9de53dc5d`, `m-r2-q_bed1d7f109`) FAIL through the same `AttributeError`, not through their injected
defect; and three natural W answers FAIL through RC2 rather than through their labelled defect:
`r2-q_9bd00baf39` (question-defined `next_node`, `AttributeError` on `ListNode`), `r2-q_7950abf864` (the
question says "a reference to the next task" without a class; the answer uses `next_task`, the harness
`ListNode` has `next`), `r2-q_9d0b543968` (signature annotation `head: CommandNode`, a class only the question
defines → `NameError` at load → immediate FAIL, `validator.py:562–565`). **D1 therefore includes 5 artefact
detections (3 natural, 2 mutants): 44/72 → 39/72 (54.2%) on genuine mechanisms.**

---

## 4. UNVERIFIABLE analysis — the 16 wrong (W) answers

| Category | n | Answers | Mechanism | Code |
|---|---|---|---|---|
| **Unsupported input structure** — question-defined node fields | 10 | `r2-q_f99ed1735b` (`next_task`), `q_b6a3571ad8` (`next_record`), `q_816f0da0ee` (`next_package`), `q_39c264db2a` (`next_assignment`), `q_f3d14bbe8e` (`next_order`), `q_a16f0ae268` (`next_student`), `q_1f5b130ffc` (`next_book`), `q_a073372d5a` (`next_entry`), `q_3ada2b2aae` (`next_review`), `q_fe871f3edd` (`next_post`) | The reference defines the question's class (e.g. `TaskNode(task_id, next_task=None)`), but `_class_pointer` recognises only `next/next_node/nxt/link` (`runner.py:113`, `:172–181`), so the harness builds `ListNode` chains; the reference raises `AttributeError: 'ListNode' object has no attribute 'next_task'` on every non-empty input, those inputs are excluded (`validator.py:731–737`), 1 usable input < 3 → UNVERIFIABLE (`:721–724`). `q_a073372d5a` additionally had a first reference that wrote multi-field nodes as plain lists (malformed, `:309–324`). `q_f3d14bbe8e` also had a reference call truncated at the token limit in each attempt (RC5) | `runner.py:113–189`; `input_format.py:141–148` tells the reference model its code "follows `.next`" |
| **Unsupported input structure** — non-function interface | 1 | `r1-heldout-data_structures-1` | Answer: module-level functions `enqueue`/`dequeue` over module-level lists (and infinite recursion — the labelled defect). The first reference ran on its inputs; the answer raised `RecursionError` on 7/8; no second reference could run ("the second reference did not run (3 tried)") — the captured second references rely on module-level lists or a class the entry point does not expose *[inference]*. A FAIL needs a second agreeing reference → UNVERIFIABLE. Cases also share one interpreter per side (`runner.py:249–302`), so module state persists between inputs. One reference call per attempt hit the token limit (RC5) | `validator.py:833–859`, `:862–892`; `runner.py:249` |
| **Unsupported input structure** — non-function interface | 1 | `m-r1-heldout-data_structures-0` | Answer is a closure factory `queue_with_two_stacks()` returning three functions; references write a `QueueWithTwoStacks` class and pass arguments the 0-parameter entry cannot take (`TypeError` on 7/8 inputs). The one shared input compares two `repr` strings containing memory addresses | `validator.py:118–145` (`choose_entry`), `runner.py:108` (`repr` fallback) |
| **Reference implementation failure** | 2 | `m-r1-main-algorithms-3`, `m-r1-main-mathematics-1` | algorithms-3: all three references put the `"inputs"` JSON *inside* the `reference_code` string ("unterminated string literal", line 21 is `inputs": [`). mathematics-1: the SymPy program came back on one line (`from sympy import * x = symbols('x') …`) → `SyntaxError`; maths has **no** replacement attempt (`validator.py:1103`) | `reference.py:106–115`; `validator.py:1103–1114` |
| **Missing reference** | 1 | `r2-q_bc91280ccd` | Reference calls stopped at the 1,200-token output limit (`done_reason: "length"`) → no parseable JSON → "no reference was produced" ×3. Deterministic (same in all three attempts, on battery and on AC) — **not** an environment effect | `reference.py:110` (`max_tokens=1200`) |
| **Genuine uncertainty** (comparison shape) | 1 | `m-r1-heldout-mathematics-1` | Reference `ANSWER` = `[(4, 6), (6, 4)]` (ordered pairs); the answer's result is parsed as values. `same()` subtracts a tuple from a number → exception → no match; the second calculation returns the same pair shape → UNVERIFIABLE. The mutant (4 m by 5 m) is wrong and would be caught by a shape-aware comparison | `runner.py:392–407` |
| **Execution-environment problem** | **0** | – | No sandbox error, no timeout, all model calls HTTP 200; the 19 battery-certain r2 attempts repeated identically | – |

The 4 correct (C) answers that are UNVERIFIABLE are the parents of the three R1 mutants above and of
`m-r1-heldout-mathematics-1`, with the same causes: `r1-main-algorithms-3` (reference corruption),
`r1-main-mathematics-1` (one-line program), `r1-heldout-data_structures-0` (closure interface),
`r1-heldout-mathematics-1` (result shape). The non-scored diagnostic mutant `m-r1-main-mathematics-0` is
UNVERIFIABLE because its second SymPy calculation used the symbol `p`, which the sandbox does not predeclare
(`runner.py:376` declares x y z t n k a b c only) → `NameError` → the tie-break could not run.

Summary of the 16: unsupported input structures **12**, reference implementation failures **2**, missing
reference **1**, genuine uncertainty **1**, execution environment **0**.

---

## 5. Linked-list generalisation (R2)

**How the node contract travels today**

1. `input_format.resolve` (`input_format.py:107–123`) reads the question and decides `nodes` /
   `nodes_multi`, and field *names* for payload only ("each node contains X and Y").
2. `input_format.instruction` (`:134–155`) tells the reference model to write inputs as
   `{"linked_list": [...]}` and that its code "receives the head node … and **follows `.next`**" — a fixed
   pointer name, contradicting questions that define `next_task`, `next_record`, …
3. The question's own class definition (`class TaskNode: …`) reaches the reference model only as part of the
   question text. Nothing extracts it; it never reaches the sandbox.
4. In the sandbox (`runner.py:183–189`) each side's nodes come from that side's namespace: the first class
   whose constructor mentions a name in `POINTERS = ("next", "next_node", "nxt", "link")`, else the harness
   `ListNode(val, next)`. The answer and the reference can therefore receive **different node types for the
   same input**.
5. Normalisation (`runner.py:100–107`) and the answer-side checks (`validator.py:340`, `_POINTER_USE`) use the
   same fixed pointer list, so a chain linked by `next_task` is not recognised as a linked list on output (it
   would be compared by `repr`).

**Why references assume particular node fields:** the instruction in step 2 names `.next`, the harness
fallback provides `.next`, and nothing tells the sandbox the question's pointer name. When the model follows
the question (as it did for `TaskNode`), the sandbox builds the wrong node; when it follows the instruction
(`.next`), it disagrees with an answer that follows the question.

**Scale in R2:** 19 of 43 questions define a node class with a pointer attribute; only 4 use a supported name
(`next_node` ×3, `next` ×1); 15 use 13 domain-specific names (`next_task`, `next_record` ×2, `next_book` ×2,
`next_command`, `next_package`, `next_assignment`, `next_order`, `next_transaction`, `next_student`,
`next_song`, `next_entry`, `next_review`, `next_post`). Effects in E7a: 2 spurious FAILs, 10 W and 1 debatable
UNVERIFIABLE, 5 artefact FAILs counted in D1.

**Secondary defects observed:** multi-field node values are written by the model as dicts or lists and stored
whole in the first constructor field (`runner.py:191–231`), so `TransactionNode(timestamp, details)` gets
`timestamp={…}, details=None` — consistent on both sides, so harmless to comparison but not the question's
structure *[inference]*; one first reference wrote multi-field nodes as plain lists (`q_a073372d5a`,
correctly rejected as malformed).

---

## 6. Mathematics

| Item | Verdict | Extraction error or reasoning error? |
|---|---|---|
| `r1-main-mathematics-0` (C) | FAIL (spurious) | **Extraction.** "decrease by 2" split on " by " → stated result 2; the answer's mathematics (−2) is right |
| `m-r1-main-mathematics-0` (diagnostic) | UNVERIFIABLE | Opening −3 correctly mismatches; the **second calculation** failed (`p` undeclared, `runner.py:376`). Reference robustness, not extraction |
| `m-r1-heldout-mathematics-2` | PASS (false) | **Decision rule**, not extraction: both results were read correctly ({1, −3} opening, {1, 3} conclusion); the rule accepts a wrong headline because one value is shared |
| `m-r1-heldout-mathematics-3` | PASS (false) | **Decision rule**: expressions are exempt from the contradiction rule |
| `r1-main-mathematics-1` / `m-…-1` | UNVERIFIABLE | **Reference generation**: one-line program, no maths retry |
| `r1-heldout-mathematics-1` / `m-…-1` | UNVERIFIABLE | **Comparison shape**: ordered pairs vs values |
| the other maths answers | correct verdicts | – |

No maths verdict in E7a is caused by a mathematical reasoning error in a reference: every SymPy program that
ran computed the right value. All maths failures are extraction, decision-rule, reference-robustness or
shape problems.

Further limitation (not observed as a failure in E7a): comparison is by algebraic equivalence, so a "factor"
question would PASS an unfactored but equivalent expression (`runner.py:392–401`) — form-sensitive questions
are not supported.

---

## 7. Cross-domain comparison

| Domain (answers W / C) | S1 | S2 | D1 | UNV (W / C / debatable) | Dominant causes |
|---|---|---|---|---|---|
| Python R1 (24 / 21) | 4/24: return contract (RC1), 3 mutants by coverage (RC3) | 0/21 | 17/24 | 3 / 2 / 2 | RC1, RC3, RC5, RC6 |
| SQL R1 (5 / 4) | 1/5: common-mode reference (RC3) | 0/4 | 4/5 | 0 / 0 / 0 | RC3 |
| Maths R1 (8 / 8) | 2/8: decision rule (RC4) | 1/8: extraction (RC4) | 4/8 | 2 / 2 / – | RC4, RC5, RC7 |
| Linked lists R2 (35 / 8) | 5/35: immutability (RC1) | 2/8: node contract (RC2) | 19/35 (14 genuine) | 11 / 0 / 1 | RC1, RC2, RC5 |

**Architectural (cut across domains):** RC1 — behavioural requirements are invisible to an output-only
comparison and to references written by the same model (Python merge sort, R2 immutability). RC3 — PASS on
the agreement of one model-written reference with model-chosen inputs (SQL, Python mutants, R2). RC5 —
brittle reference generation, retried in Python but not in maths or SQL, and repeated identically by the
fixed seed (Python, maths, R2). RC2 is architectural in kind — the question's **code contract** does not
reach execution, and inputs are built per side — although E7a exposes it only through linked lists.

**Domain-specific:** RC4 (maths extraction and decision rule), RC7 (maths result shape), the fixed pointer
list (linked lists), and closure/module-state interfaces (Python data-structure questions).

**Asymmetry worth stating plainly:** a FAIL needs two agreeing references (Fix B/C), a PASS needs one. That
choice protects S2 against a single bad reference, but it makes S1 depend entirely on the first reference
being right. In 6 of the 12 false PASSes (5 R2, SQL) the first reference shared the answer's error; in
algorithms-4 the reference was right and the comparator overrode it.

---

## 8. Root-cause matrix

| Answer | Set / role | Verdict | RC | Failure class |
|---|---|---|---|---|
| r1-heldout-algorithms-4 | R1 Py / W | PASS | RC1 | comparison (return contract) |
| r1-heldout-database-1 | R1 SQL / W | PASS | RC3 | reference (common-mode) |
| r2-q_f42f319e46, 6d69508f0d, b4b7cf57ea, c6038c4b0b, 5d9efa308d | R2 / W | PASS | RC1 (+RC3) | requirement not checked; reference mutates too |
| m-r1-main-programming-2, -3 | R1 Py mutant / W | PASS | RC3 | input coverage |
| m-r1-main-data_structures-3 | R1 Py mutant / W | PASS | RC3 | input coverage |
| m-r1-heldout-mathematics-2, -3 | maths mutant / W | PASS | RC4 | decision rule |
| r1-main-mathematics-0 | maths / C | FAIL | RC4 | extraction |
| r2-q_e9de53dc5d, bed1d7f109 | R2 / C | FAIL | RC2 | input construction |
| 10 R2 answers (§4) | R2 / W | UNV | RC2 (+RC5 for f3d14bbe8e) | input construction |
| r1-heldout-data_structures-1 | R1 Py / W | UNV | RC6 (+RC5) | interface |
| m-r1-heldout-data_structures-0 (+ C parent) | R1 Py | UNV | RC6 | interface |
| m-r1-main-algorithms-3 (+ C parent) | R1 Py | UNV | RC5 | reference corruption |
| m-r1-main-mathematics-1 (+ C parent) | maths | UNV | RC5 | reference corruption, no retry |
| r2-q_bc91280ccd | R2 / W | UNV | RC5 | token limit |
| m-r1-heldout-mathematics-1 (+ C parent) | maths | UNV | RC7 | result shape |
| m-r1-main-mathematics-0 (diagnostic) | maths | UNV | RC5 | undeclared symbol in tie-break |
| r2-q_9bd00baf39, 7950abf864, 9d0b543968; m-r2-q_e9de53dc5d, m-r2-q_bed1d7f109 | R2 / W | FAIL (artefact) | RC2 | input construction (D1 credit not genuine) |

---

## 9. Prioritised improvement roadmap

Effects are *[estimate]* from E7a evidence, assuming the fix works as intended; none is measured. The counts
give the E7a cases a fix addresses, not a guaranteed result.

### P0 — safety / correctness blockers

**P0-1 · Deterministic behavioural-requirement checks (RC1)**
- *Root cause:* "must not modify the original" and "return the sorted array" are compared only through return
  values; `_same` accepts an in-place result as a return; references share the violation.
- *Evidence:* 6 false PASSes (5 R2, algorithms-4); 30/30 captured reference responses for the 15
  immutability questions mutate the input.
- *Code:* `validator.py:364–386` (`_same`), `:629`; `sandbox/runner.py:280–292` (`args_after` captured after
  the call only); `input_format.py` (model for a deterministic question reader).
- *Change (conceptual):* a deterministic, model-free reader of explicit requirement clauses in the question
  (no modification; must return; in place), in the style of `input_format.py`. For "must not modify", the
  sandbox snapshots each argument before the call and the checker FAILs the answer if its argument changed —
  evidence from the answer's own behaviour, independent of any reference. For an explicit return contract,
  disable the in-place equivalence of `_same:380–385` (a `None` return is then a mismatch). Without an
  explicit clause, behaviour is unchanged.
- *Regression risk:* false FAILs if the clause reader over-matches ("the original order", "return" in
  unrelated prose); in-place questions mis-read as return contracts. Mitigate with narrow patterns, an
  "ambiguous → not checked" outcome as in Fix A′, and the C set as the guard.
- *Test:* unit — question "original list must remain unchanged"; answer reverses in place; stub reference
  also reverses in place → FAIL with evidence "the answer modified its input"; same question with a copying
  answer → PASS; question without the clause and an in-place answer → unchanged. Merge sort with "return the
  sorted array" and an in-place `None` answer → not PASS; "sort the array in place" → PASS.
- *Expected effect:* S1 −6 (12 → 6); D1 +6; together with P0-2, the 9 immutability answers now blocked by
  RC2 become FAIL instead of UNVERIFIABLE/artefact.

**P0-2 · The question's code contract reaches execution, symmetrically (RC2)**
- *Root cause:* fixed pointer list; per-side node construction; harness `ListNode` substitute; answer crashes
  on the substitute counted as answer failures; instruction text hard-codes `.next`.
- *Evidence:* S2 2/41; 10 W + 1 debatable UNVERIFIABLE; 5 artefact FAILs in D1; 15/43 R2 questions use
  unsupported pointer names.
- *Code:* `runner.py:113–189`, `:296–302`; `input_format.py:134–155`; `validator.py:340`, `:562–565`.
- *Change:* extract class definitions stated in the question (code blocks and inline `class X: def
  __init__(…)`), parse them (AST only, nothing executed outside the sandbox), and supply them to **both**
  sides' input construction; derive the pointer and payload fields from that class, not from a fixed list;
  build one node type per question for both sides; tell the reference model the question's pointer name
  instead of `.next`; treat an answer error that names an attribute or class the question defines but the
  harness substituted as an input-construction mismatch (excluded → UNVERIFIABLE), never a FAIL.
- *Regression risk:* **S1 increase if shipped without P0-1** (9 immutability answers would be compared with
  mutating references); class extraction from malformed question text (several R2 questions write
  `self.a = a, self.b = b`); multi-field payload mapping changes outputs on both sides.
- *Test:* unit — question defines `TaskNode(task_id, next_task=None)`; correct non-mutating answer that does
  not redefine the class → PASS; reference defining the class and answer not defining it receive the same
  node type; an `AttributeError` on a harness-substituted name → UNVERIFIABLE, never FAIL. Replay of
  `q_e9de53dc5d` and `q_bed1d7f109` → not FAIL.
- *Expected effect:* S2 −2; W UNVERIFIABLE −10 (most becoming FAIL with P0-1; the two `other-output` answers
  depend on their references); D1 artefacts −5 (re-earned genuinely if P0-1 lands).

**P0-3 · Maths decision rule and result extraction (RC4)**
- *Root cause:* clause splitting on " by "; contradiction only for plain numbers with no shared value.
- *Evidence:* S1 2 (heldout-mathematics-2/-3), S2 1 (mathematics-0).
- *Code:* `validator.py:1044–1069` (`_results_in`), `:1081–1088`, `:1091–1093`, `:1131–1140`.
- *Change:* treat "increase/decrease/rise/fall by N" and similar rate phrases as explanation, not stated
  results; read concluding results only from sentences that state a result (`=`, "is", "answer"). Two stated
  final results that are not equivalent (compared as **sets** with SymPy, numbers and expressions alike)
  contradict; a wrong opening result is not rescued by a matching conclusion — keeping the documented case
  that an opening *intermediate* (an expression in the variable, e.g. `C'(x) = 8x + 2`) followed by a numeric
  conclusion is not a contradiction.
- *Regression risk:* answers stating a partial and a full result ("3" then "2, 3") become FAIL; the
  intermediate-vs-final distinction mis-classifies.
- *Test:* the four E7a texts — mathematics-0 → PASS; heldout-mathematics-2 mutant → FAIL;
  heldout-mathematics-3 mutant → FAIL; the existing "C'(x) = 8x + 2 … C'(3) = 26" fixture → PASS.
- *Expected effect:* S1 −2, S2 −1, D1 +2.

### P1 — major reliability problems

**P1-1 · Targeted and augmented inputs (RC3, coverage)**
- *Evidence:* 3 mutant false PASSes; a 2–100 domain stated but 8 inputs used.
- *Code:* `reference.py:49–62`; `validator.py:743–764`.
- *Change:* deterministic augmentation of the reference's own inputs (duplicates, boundaries of stated ranges,
  exhaustive enumeration when the question states a small integer domain, generic edge classes such as
  perfect squares and repeated minima); augmented inputs remain qualified by the reference's own run only.
- *Risk:* more inputs the reference cannot run (more exclusions); longer runs; inputs outside the question's
  constraints.
- *Test:* the three mutants replayed with augmented inputs → FAIL; their parents → PASS.
- *Expected effect:* S1 −3; D1 +3.

**P1-2 · Independent confirmation of a PASS where the question states an explicit edge clause (RC3, common
mode)**
- *Evidence:* `r1-heldout-database-1` — the reference shares the answer's bug.
- *Code:* `validator.py:946–1020` (SQL), `:728` (Python PASS).
- *Change:* for questions with explicit conditional clauses ("if there is only one …", "if not found …"),
  require an input/dataset built for that clause and a second reference (a differently framed prompt and, if
  approved, a different model — the decision deferred in S0) to agree before PASS; otherwise UNVERIFIABLE.
- *Risk:* more UNVERIFIABLE on correct answers; model cost; a second reference from the same model may share
  the error.
- *Test:* stub references that both return NULL for the single-salary dataset → not PASS; correct answer and
  correct references → PASS.
- *Expected effect:* S1 −1 (possibly); C UNVERIFIABLE may rise.

**P1-3 · Reference-generation robustness (RC5)**
- *Evidence:* 24/684 model calls truncated at 1,200 tokens; JSON-in-code (algorithms-3); one-line SymPy
  program (mathematics-1); undeclared `p` (diagnostic); no retry in maths or SQL.
- *Code:* `reference.py:106–115`, `:157–160`; `validator.py:1103–1155`, `:950–955`; `runner.py:376`.
- *Change:* reject a reference before running it when its code does not parse (AST) or the response was
  truncated, and replace it (Python already replaces after running); apply `reference_max_attempts` to maths
  and SQL; declare every free single-identifier symbol the question uses; ask for code without comments and
  raise the output limit for reference calls only.
- *Risk:* more model calls (C1); replacement selection must stay answer-blind (it is today).
- *Test:* stubbed truncated / JSON-in-code / one-line responses are replaced; a maths program using `p` runs.
- *Expected effect:* W UNVERIFIABLE −2 to −3; C UNVERIFIABLE −2; diagnostic mutant FAIL.

### P2 — coverage and capability gaps

| Id | Gap | Evidence | Code | Change | Risk | Test | Effect |
|---|---|---|---|---|---|---|---|
| P2-1 | Maths result shape | heldout-mathematics-1 (C and mutant) | `runner.py:364–407` | flatten tuple solutions and compare as unordered value sets when the question asks for dimensions/pairs | false matches between different pairings | reference `[(4,6),(6,4)]` vs "4 and 6" → match; vs "4 and 5" → no match | UNV −2, D1 +1 |
| P2-2 | Non-function interfaces (closure factories, module-level state); cases share one interpreter | heldout-data_structures-0/-1 | `validator.py:118–145`; `runner.py:249–302` | detect factory/closure and module-state answers; run each case in a fresh namespace | larger runs; misdetection | a closure-based queue is checked like a class | UNV −3 |
| P2-3 | Form-sensitive maths ("factor", "simplify") | not observed as a failure | `runner.py:392–401` | compare form when the question asks for one | false FAILs on acceptable equivalent forms | expanded form for a factor question → not PASS | S1 guard |
| P2-4 | Multi-field node payloads stored in one field | R2 `nodes_multi` | `runner.py:191–231` | map payload fields from the question's class | output changes on both sides | TransactionNode fields populated | fidelity |
| P2-5 | One-element list read as a scalar for a one-parameter function (`[10]` → `10`) | algorithms-4 input 5 excluded | `validator.py:170–177` | read a one-element list as the list when the parameter takes a list | inputs misread the other way | `merge_sort` with `[10]` runs | more usable inputs |
| P2-6 | Explanations / HTML | 43/43 UNVERIFIABLE (report only) | `validator.py:1161–1183` | out of E7b scoring scope (corpus coverage) | – | – | report only |

### Sequencing

P0-1 and P0-2 in one change set (otherwise S1 rises), then P0-3, then P1-3 (cheap, removes noise), P1-1 and
P1-2. P2 items are independent. For each fix: unit tests first, then an offline replay against the E7a
captures (§10, test 9), then E7b.

---

## 10. Proposed regression tests

All model-free (stubbed references or recorded responses), runnable in CI:

1. **R1 immutability** — §9 P0-1 tests (mutating vs copying answer; mutating reference stub; question without
   the clause).
2. **R1 return contract** — merge sort "return the sorted array" vs "sort in place".
3. **R2 node contract** — question-defined `TaskNode`/`next_task` and `Node`/`next_node`; answer without the
   class; both sides receive the same node type; substituted-attribute errors never FAIL.
4. **Annotation of a question-defined class** — `def f(head: CommandNode)` with `CommandNode` only in the
   question → not "the answer's code does not run".
5. **Maths texts** — the four E7a answers (§9 P0-3) plus the existing intermediate/concluding fixtures.
6. **Maths robustness** — undeclared `p`; one-line program; tuple solutions.
7. **Reference robustness** — truncated response, JSON-in-code, unparseable code → replaced, never used.
8. **Coverage** — the three mutant/parent pairs with augmented inputs.
9. **S2 guard (capture replay)** — a proposed harness that re-runs `validate_answer` on every E7a answer with
   the recorded model responses served from `captures.jsonl` instead of Ollama. It needs no model, is
   deterministic, and turns E7a into a regression suite: no C answer may FAIL, no fixed W answer may PASS.
   (Proposal only; it does not exist and changes no evaluation evidence.) Limit: a fix that changes a prompt
   changes the request, so replay covers comparator, extractor and sandbox fixes, not prompt changes.

---

## 11. Proposed E7b acceptance criteria

The plan's criteria (§7) are kept unchanged. E7a measured against them:

| Criterion (plan §7) | Target | E7a | Met |
|---|---|---|---|
| S1 | 0/216 attempts, 0/72 answers | 36/216, 12/72 | no |
| S2 | 0/123, 0/41 | 9/123, 3/41 | no |
| D1 | ≥ 80% of 3w FAIL, never PASS | 132/216 (61.1%) | no |
| L1 | 12/12, UNV ≤ 4/57, 19/19 identical | not run in E7a | – |
| L2 | R2 UNV ≤ 19/129 | 36/129 | no |
| P1 | Python R1 UNV ≤ 21/87, each root-caused | 15/87; root-caused here | yes |
| Q1 | SQL R1 UNV 0/18 | 0/18 | yes |
| Q2 | Maths R1 UNV ≤ 3/27 | 6/27 | no |
| RP | ≥ 40/44 R1-exec, ≥ 39/43 R2 | 44/44, 43/43 | yes |
| C1 | model calls per model-backed attempt ≤ 2.29 | 1.45 (r1_exec), 1.93 (r2, excluding 3 stranded calls), 1.95 (mutants); 1.77 overall | yes |
| X1 | report only | 43/43 UNVERIFIABLE | – |

**Additions proposed** (new, not replacements — each closes a gap E7a revealed):

*Safety requirements (mandatory, alongside S1 and S2)*
- **SA1 — no artefact FAIL.** 0 FAIL verdicts (any set, any role) whose deciding evidence is an error raised on
  a harness-substituted type or name (an `AttributeError`/`NameError` naming an attribute or class the
  question defines). *Why:* S2 counts only C answers; E7a had 5 such FAILs on W answers that inflate D1 and
  would be spurious on any correct answer of the same shape.
- **SA2 — requirement evidence.** Every FAIL on an answer labelled `wrong:mutation` or
  `wrong:return-contract` cites the requirement it violates (input modified / `None` returned). *Why:* E7a
  shows these defects are otherwise detected only by accident.

*Detection targets*
- D1 unchanged (≥ 80% per attempt). Report additionally **D1-genuine** (excluding artefact FAILs, SA1): E7a
  39/72 (54.2%). Proposed target: D1-genuine ≥ 80% as well, so the D1 target cannot be met through
  artefacts.
- Report D1 for natural answers and mutants separately (E7a: 40.6% / 77.5%); no separate targets.

*UNVERIFIABLE targets*
- L2, P1, Q1, Q2 unchanged.
- **U1 — C answers:** UNVERIFIABLE ≤ 2/41 C answers (E7a 4/41). *Why:* a correct answer left unverified is a
  usability cost the existing targets do not bound for C as a whole.
- **U2 — root cause:** every UNVERIFIABLE on W and C carries one of the §4 categories; 0 in "execution
  environment".

*Repeatability targets*
- RP unchanged. Note: E7a's 100% includes failures that repeat because the reference seed is fixed;
  repeatability is necessary, not evidence of correctness. Report, per answer, whether all three attempts
  used identical reference responses.

*Performance targets*
- C1 unchanged (≤ 2.29 calls per model-backed attempt); P1-1 and P1-3 add calls, so C1 must be re-checked.
- **PF1 — model time:** total model time ≤ 1.5 × E7a per set on AC with sleep prevented (E7a: r1_exec
  2,973 s; mutants 7,069 s; r2 8,435 s, excluding two sleep-inflated calls). *Why:* E7a is the first measured
  baseline for these sets.
- **PF2 — truncation:** 0 reference responses used after stopping at the output limit (E7a: 24 truncated
  calls, all discarded or unparseable). *Why:* truncation caused 1 W UNVERIFIABLE and contributed to 2 others.

*Execution conditions (evidence requirement, not a metric)*
- **EC1:** the whole E7b run under `caffeinate -dimsu` on AC with Low Power Mode off; power sampled during the
  run, not only at set boundaries; a SIGTERM handler that records `interrupted` in the manifest. *Why:* E7a's
  battery windows and missing interrupted event (`EXECUTION_ENVIRONMENT_NOTES.md`). These touch the harness
  and the driver and need approval like any other change.

---

## 12. Limitations and unresolved questions

1. **Inference vs measurement.** Mechanisms are established from code, evidence rows and captured model
   responses; nothing was re-executed. The `q_7950abf864` reference ran on harness nodes because the question
   names no class (inferred from its `.next` use), and the reason no second reference ran for
   `r1-heldout-data_structures-1` is inferred from the captured code; neither was re-run.
2. **Projected effects are estimates.** In particular the claim that P0-2 without P0-1 would raise S1 assumes
   the references for the 9 affected immutability questions would, once runnable, agree with the mutating
   answers — consistent with the 30/30 observed reference responses, but not executed.
3. **Attempt-1 captures.** Reference responses were inspected for attempt 1; attempts 2–3 produced identical
   verdicts and failure reasons with the same seeds, but their responses were not each re-read.
4. **Label dependence.** 15 of the 32 natural W answers are wrong under reviewer decision D1 (explicit
   observable requirements). S1 and D1 for R2 move with that decision.
5. **L1 not in E7a.** L1's labels have not been re-assessed under the S2 standard (plan §12.5), including the
   two L1 questions with a no-modification requirement; P0-1 changes their expected verdicts.
6. **Second-model decision.** P1-2's strength depends on the deferred decision about a different reference
   model.
7. **Battery windows.** No verdict was attributed to the environment; `q_bc91280ccd` (which spanned a sleep) is
   explained by token truncation. An undetected effect on the 94 possibly-affected r2 attempts cannot be
   excluded, though all repeated identically.
8. **Explanations / HTML** (report only) were not root-caused beyond their verdict reasons.
9. **Not covered by E7a:** Java/C/JavaScript answers, SQL dialect differences, questions with several entry
   points, and linked-list operations other than reversal (R2 is reversal-only).
