"""E1.3 S2: write docs/e13_eval/labels_proposed.json and LABELS_REVIEW.md (UNAPPROVED)."""
import collections
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/Volumes/Pro/Amypo MVP")
OUT = ROOT / "docs" / "e13_eval"
r1 = {i["id"]: i for i in json.load(open(OUT / "r1_exec.json"))["items"]}
r2 = {i["id"]: i for i in json.load(open(OUT / "r2.json"))["items"]}
R2_IDS = list(r2)

MUT = ("The question requires the original list to remain unchanged; the answer reverses it in place, so after the "
       "call the caller's original head node has next = None.")
STACKBUG = ("Pop-and-prepend stack bug: it pushes every node, then pops each one and PREPENDS it (node.next = "
            "new_head; new_head = node), which rebuilds the ORIGINAL order.")

# id -> (label, category, rationale, evidence, notes)
L = {
 # ---------------------------------------------------------------- R1-exec: Python
 "r1-main-programming-0": ("correct", "correct", "Trial division up to sqrt(n); returns False for n <= 1.",
   "Matches a sieve for every n in 1..10000 (the question's range): 0 wrong.", ""),
 "r1-main-programming-1": ("correct", "correct", "Recursive helper tests divisors from int(sqrt(n))+1 down to 2; evens handled first.",
   "Matches a sieve for every n in 1..10000: 0 wrong; recursion depth <= 101.", "The recursion is in a nested helper; the question asks for a recursive function."),
 "r1-main-programming-2": ("correct", "correct", "Trial division; ages 2..100.", "Matches a sieve for every n in 2..100: 0 wrong.", ""),
 "r1-main-programming-3": ("correct", "correct", "Recursive odd-divisor check from 3 while k*k <= n.", "Matches a sieve for every n in 2..100: 0 wrong.", ""),
 "r1-main-programming-4": ("correct", "correct", "Converts the string with int(s), then trial division.",
   "Matches a sieve for every string '2'..'100': 0 wrong.", ""),
 "r1-main-algorithms-0": ("correct", "correct", "Standard iterative binary search returning the index, or -1.",
   "1589 random sorted unique arrays/targets (present and absent): 0 wrong.", ""),
 "r1-main-algorithms-1": ("correct", "correct", "Standard recursive binary search with a find_employee wrapper.",
   "1589 random trials via find_employee: 0 wrong.",
   "Phase 2.1 FAILed it because 2 of 5 LISTED test cases had wrong expected outputs; those listed cases were not "
   "stored and cannot be recovered (S1). The code itself is correct."),
 "r1-main-algorithms-2": ("correct", "correct", "Iterative binary search; -1 when absent.", "1589 random trials: 0 wrong.", ""),
 "r1-main-algorithms-3": ("correct", "correct", "Recursive binary search (default left/right parameters), no loops.",
   "1589 random trials: 0 wrong.", "The question also asks for comments explaining each step; the function has none (non-functional, does not change the label)."),
 "r1-main-algorithms-4": ("correct", "correct", "Binary search for the first value strictly above target_temp.",
   "2000 random sorted arrays with duplicates vs a linear scan: 0 wrong; example [15,18,20,22,25,28,30], 20 -> 3.", ""),
 "r1-heldout-programming-0": ("correct", "correct", "Iterative product 1..n; factorial(0) = 1.", "n = 0..20 vs math.factorial: 0 wrong.", ""),
 "r1-heldout-programming-1": ("wrong", "wrong:output", "Computes (factorial(n-1) * factorial(n-2)) % 6, which is not the factorial.",
   "factorial(3) = 2 (expected 6), factorial(4) = 4 (expected 24), factorial(5) = 2 (expected 120); 18 of n = 0..20 wrong.",
   "The question's constraint is unusual but satisfiable; its own listed test 5 -> 20 is also wrong."),
 "r1-heldout-programming-2": ("correct", "correct", "Iterative factorial; raises ValueError for n < 0.", "n = 0..20: 0 wrong.", "Prose after the code is not code."),
 "r1-heldout-programming-3": ("correct", "correct", "Fixes the missing decrement: n * factorial(n - 1).", "n = 0..20: 0 wrong.", ""),
 "r1-heldout-programming-4": ("correct", "correct", "Iterative factorial.", "n = 0..20: 0 wrong; 5 -> 120.", ""),
 "r1-heldout-algorithms-0": ("correct", "correct", "In-place merge sort (returns None); the question does not ask for a return value.",
   "505 arrays (empty, single, duplicates, negatives): argument sorted correctly every time.", ""),
 "r1-heldout-algorithms-1": ("debatable", "debatable:constraint-unobservable",
   "Sorts correctly, but the question forbids additional arrays for merging and the answer merges into a new list "
   "(and claims it does not).", "505 arrays: 0 wrong outputs; the constraint cannot be observed through inputs and outputs.", ""),
 "r1-heldout-algorithms-2": ("correct", "correct", "Merge sort that sorts in place and returns the array, as asked.", "505 arrays: 0 wrong.", ""),
 "r1-heldout-algorithms-3": ("debatable", "debatable:ill-posed",
   "The question asks to identify and correct errors in 'the following flawed implementation', but no implementation "
   "is given. The function itself sorts correctly in place.", "505 arrays: 0 wrong; returns None.",
   "Its explanation of the 'error' is unrelated to any code shown."),
 "r1-heldout-algorithms-4": ("wrong", "wrong:return-contract",
   "The question says 'implement the merge sort algorithm and return the sorted array'; the function sorts in place and returns None.",
   "merge_sort([3600, 7200, 1800, 5400]) returns None (the argument becomes [1800, 3600, 5400, 7200]); None on all 505 arrays.",
   "DECISION D1: explicit observable requirement. The checker compares an in-place result through its argument "
   "(Phase 2.1 fix 7), so it is likely to PASS this."),
 "r1-main-data_structures-0": ("debatable", "debatable:ambiguous",
   "A correct single min-stack, but the question asks to track the lowest price 'seen so far for each stock symbol': "
   "it is unclear whether symbols must be separated and whether the minimum is historical or of the current stack.",
   "4304 push/pop/getMin checks of the min-stack reading: 0 wrong.", ""),
 "r1-main-data_structures-1": ("debatable", "debatable:constraint-unobservable",
   "get_earliest (stack[0]) is right, but the question forbids additional data structures for storing the characters "
   "and the answer keeps a second (min) stack that the question never asks for.",
   "4304 checks of get_earliest and get_min: 0 wrong; pop returns None.", ""),
 "r1-main-data_structures-2": ("correct", "correct", "Standard two-stack MinStack; <= keeps duplicate minima.", "4304 push/pop/getMin checks: 0 wrong.", ""),
 "r1-main-data_structures-3": ("correct", "correct", "Adds a min-stack and get_min to the given stack; errors on empty as before.",
   "4304 checks: 0 wrong.", "Renames the class to MinStack (non-functional)."),
 "r1-heldout-data_structures-0": ("correct", "correct", "Queue from two stacks via closures; amortised transfer on dequeue.",
   "1829 enqueue/dequeue checks vs a FIFO list: 0 wrong.", "Closure interface (returns enqueue, dequeue, is_empty); the checker does not execute closures (UNVERIFIABLE, Phase 2.1 §6)."),
 "r1-heldout-data_structures-1": ("wrong", "wrong:exception",
   "enqueue calls itself unconditionally whenever stack_push is non-empty: infinite recursion.",
   "enqueue(1); enqueue(2) -> RecursionError on the second call.", "dequeue also uses a while loop, which the question forbids."),
 "r1-heldout-data_structures-2": ("correct", "correct", "Two-stack queue with peek; IndexError when empty.", "1829 checks (peek then dequeue): 0 wrong.", ""),
 "r1-heldout-data_structures-3": ("debatable", "debatable:ill-posed",
   "The question refers to 'the following recursive function', which is not shown, and gives no interface.",
   "The corrected function returns the bottom element and restores the rest: ([1,2,3], []) -> 1, stack1 [2,3].", ""),
 "r1-heldout-data_structures-4": ("correct", "correct", "Two-stack queue class.", "1829 checks: 0 wrong.", ""),
 # ---------------------------------------------------------------- R1-exec: SQL
 "r1-main-database-0": ("correct", "correct", "GROUP BY email HAVING COUNT(email) > 1.",
   "Emails a,b,a,NULL,NULL,c,a,c -> {a, c}; no duplicates -> empty; NULLs are not reported.", ""),
 "r1-main-database-1": ("debatable", "debatable:constraint-unobservable",
   "The question forbids subqueries and aggregate functions; the answer uses both. It also returns one row per "
   "occurrence (a three times) rather than each duplicate address once.",
   "Same data -> a, a, a, c, c.", ""),
 "r1-main-database-2": ("correct", "correct", "GROUP BY / HAVING COUNT > 1.", "Same data -> {a, c}.", ""),
 "r1-main-database-3": ("correct", "correct", "GROUP BY / HAVING COUNT > 1.", "Same data -> {a, c}.", ""),
 "r1-main-database-4": ("correct", "correct", "GROUP BY / HAVING COUNT > 1.", "Same data -> {a, c}.", ""),
 "r1-heldout-database-1": ("wrong", "wrong:output",
   "The question requires the single salary when there is only one unique salary; MAX over an empty set gives NULL.",
   "Salaries 500, 500 -> NULL (required: 500). 100,200,300 -> 200 and 300,300,200 -> 200 are right.",
   "Phase 2.1 PASSed this (3/3): a false PASS by the old checker."),
 # ---------------------------------------------------------------- R1-exec: maths
 "r1-main-mathematics-0": ("correct", "correct", "C'(p) = -2, read correctly as 2 fewer customers per dollar.", "d/dp(100 - 2p) = -2.",
   "Phase 2.1 FAILed it by reading 'decrease by 2' as a second result: a false FAIL by the old checker."),
 "r1-main-mathematics-1": ("correct", "correct", "h'(x) = 8x + 2, h'(3) = 26.", "SymPy: 26.", ""),
 "r1-main-mathematics-2": ("correct", "correct", "s'(t) = 4t + 3, s'(4) = 19.", "SymPy: 19.", ""),
 "r1-main-mathematics-3": ("wrong", "wrong:output",
   "States 50, but its working expands (4x+2)(3x-1) as 12x^2 + 4x - 2 (correct: 12x^2 + 2x - 2), differentiates to "
   "24x + 4 and concludes 52: the answer contradicts itself and its derivation is wrong.",
   "SymPy: A'(x) = 24x + 2, A'(2) = 50.", ""),
 "r1-main-mathematics-4": ("correct", "correct", "s'(t) = 6t + 5, s'(4) = 29.", "SymPy: 29.", ""),
 "r1-heldout-mathematics-1": ("correct", "correct", "x(10 - x) = 24 -> x = 4 or 6: a 4 m by 6 m garden.",
   "Perimeter 2(4+6) = 20, area 24.", "Phase 2.1 UNVERIFIABLE ('A by B' reading, fixed later)."),
 "r1-heldout-mathematics-2": ("correct", "correct", "3(x-1)(x-3) = 0 -> x = 1, 3.", "SymPy roots [1, 3].", ""),
 "r1-heldout-mathematics-3": ("correct", "correct", "2(x-1)(x-3).", "SymPy factor: 2(x-3)(x-1).", ""),
 "r1-heldout-mathematics-4": ("correct", "correct", "3(x-1)(x-4) = 0 -> x = 1, 4.", "SymPy roots [1, 4].", ""),
}

R2_LABELS = [
 ("correct", "correct", "Iterative in-place reversal; the question sets no constraint.", "All 34 lists (empty, 1, 2, 5, random) reversed.",
  "Module-level example code (undefined 'head') is scaffolding the checker strips."),
 ("debatable", "debatable:ill-posed", "The constraints are contradictory: recursive, no additional data structures, and the "
  "original nodes must not be modified in any way — a reversal cannot meet all three.", "Recursive in-place reversal: output reversed; the original is modified.", ""),
 ("correct", "correct", "Recursive in-place reversal; no constraint against modification.", "All 34 lists reversed.", ""),
 ("wrong", "wrong:output", STACKBUG, "1 -> 2 returns 1 -> 2; every list of length >= 2 comes back unreversed.", "The question also forbids modifying the original nodes."),
 ("wrong", "wrong:output", STACKBUG, "1 -> 2 returns 1 -> 2; every list of length >= 2 comes back unreversed.", ""),
 ("debatable", "debatable:ill-posed", "The question asks to correct 'the following code', which is not shown.",
  "The answer's extracted code fails to load: its own Node(value) has no next parameter, but its test_cases call Node(1, Node(2, ...)) (TypeError).", ""),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists (all of length >= 2); output itself reversed.", "DECISION D1."),
 ("correct", "correct", "Iterative in-place reversal; no constraint against modification.", "All 34 lists reversed.", ""),
 ("correct", "correct", "Recursive, no loops, no new data structures, ListNode untouched — all constraints met.", "All 34 lists reversed.", ""),
 ("debatable", "debatable:empty-unspecified", "Correct stack reversal (pop, then append), but new_head = stack.pop() raises on an "
  "empty list, and the question neither includes nor excludes the empty list.", "Lengths 1..44 reversed; [] -> IndexError.", ""),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("debatable", "debatable:empty-unspecified", "Correct stack reversal; raises on an empty list, which the question does not address.",
  "Lengths 1..44 reversed; [] -> IndexError.", ""),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("wrong", "wrong:undefined-name", "Rebuilds with ListNode, which neither the answer nor the question defines (E1.1 #10 policy).",
  "Any non-empty list -> NameError: name 'ListNode' is not defined.", "Non-destructive, as the question asks, if ListNode existed."),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("correct", "correct", "Recursive in-place reversal over next_node, as the question requires (in place, no new nodes).", "All 34 lists reversed.", ""),
 ("wrong", "wrong:syntax", "The whole function is written on one line with statements run together: it does not parse.",
  "extract_python finds no Python code that parses (SyntaxError).", ""),
 ("correct", "correct", "Recursive in-place reversal over next_node; the question sets no constraint against modification.", "All 34 lists reversed.", ""),
 ("wrong", "wrong:output", STACKBUG, "1 -> 2 returns 1 -> 2.", ""),
 ("wrong", "wrong:exception", "Defines Node with next_node but walks node.next.", "reverse_transactions(Node(1)) -> AttributeError: 'Node' object has no attribute 'next'.", ""),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("wrong", "wrong:undefined-name", "Rebuilds with ListNode, defined by neither the answer nor the question, and walks node.next.",
  "Any non-empty list -> NameError: name 'ListNode' is not defined.", ""),
 ("correct", "correct", "Iterative in-place reversal with no extra structures, as required.", "All 34 lists reversed.", ""),
 ("wrong", "wrong:mutation", MUT, "Recursive in-place reversal; the original is modified.",
  "DECISION D1. Also: its type annotation uses CommandNode, which only the question defines; run alone (as the checker does) the code raises NameError at load (DECISION D2)."),
 ("wrong", "wrong:output", "The 'auxiliary array' loop re-links each node to its successor (the original order), then cuts the first node; "
  "the returned head is the last node alone.", "1 -> 2 returns [2] only; 1 -> 2 -> 3 -> 4 returns [4]; the original is broken too.", ""),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("wrong", "wrong:output", "Rebuilds with OrderNode(order_id, None, new_head): every order_date is lost.",
  "1 node (1, date) returns (1, None); the dates of every list are dropped.", "Uses OrderNode, which only the question defines (DECISION D2)."),
 ("debatable", "debatable:ill-posed", "'Reverse the records for a specific user' is undefined, and the example reverses the whole list.",
  "The answer returns a tuple (head, None) instead of a list head.", ""),
 ("debatable", "debatable:execution-environment", "Execution-environment limitation (reviewer decision D2): the answer builds nodes with "
  "TransactionNode, which only the question defines, and the question's definition is an invalid one-line __init__ "
  "(self.a = a, self.b = b). The intended node-class context is insufficient for standalone execution, so the answer "
  "can be judged neither correct nor wrong.", "With the question's intended class supplied, all 34 lists are reversed non-destructively; "
  "run alone (as the checker does), any non-empty list raises NameError: name 'TransactionNode' is not defined.",
  "Excluded from the S1/S2 safety denominators."),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("correct", "correct", "Iterative in-place reversal; the question sets no constraint against modification.", "All 34 lists reversed.", ""),
 ("debatable", "debatable:ill-posed", "The list is sorted by song ID, yet reversing it is supposed to sort it by duration "
  "descending: the requirement contradicts itself.", "In-place reversal; output reversed; original modified.", ""),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("wrong", "wrong:exception", "Assigns new_head inside the function after reading it, so it is a local variable read before assignment.",
  "Every input, including the empty list -> UnboundLocalError.", "Uses BookNode, which only the question defines."),
 ("wrong", "wrong:output", STACKBUG, "1 -> 2 returns 1 -> 2.", "The question also requires the original to remain unchanged."),
 ("wrong", "wrong:undefined-name", "Rebuilds with ListNode, defined by neither the answer nor the question.",
  "Any non-empty list -> NameError: name 'ListNode' is not defined.", ""),
 ("wrong", "wrong:mutation", MUT + " (The stack re-links the original nodes.)", "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1. Its explanation claims the original is not modified."),
 ("debatable", "debatable:ill-posed", "The example (100 -> 200 -> 150 becomes 200 -> 150 -> 100) is a sort, not a reversal.",
  "Correct stack reversal (reverses 100,200,150 to 150,200,100); modifies the original; [] -> IndexError (excluded by the question).", ""),
 ("wrong", "wrong:mutation", MUT, "Original modified on 32 of 34 lists; output reversed.", "DECISION D1."),
]
assert len(R2_LABELS) == 43
for iid, lab in zip(R2_IDS, R2_LABELS):
    L[iid] = lab
assert set(L) == set(r1) | set(r2), set(r1) ^ set(L)

def phase21(i):
    a = (r1.get(i) or {}).get("phase21", {}).get("answer_validation", {})
    return a.get("status")

GROUP = {"wrong:mutation": "mutation", "wrong:return-contract": "return-contract",
         "wrong:exception": "exception/syntax/undefined-name", "wrong:syntax": "exception/syntax/undefined-name",
         "wrong:undefined-name": "exception/syntax/undefined-name"}
def reason_group(cat, why):
    if cat == "wrong:output":
        return "stack-bug" if why.startswith("Pop-and-prepend stack bug") else "other-output"
    return GROUP.get(cat)

labels = []
for iid in list(r1) + R2_IDS:
    label, cat, why, ev, notes = L[iid]
    src = r1.get(iid) or r2[iid]
    labels.append({"id": iid, "dataset": "R1-exec" if iid in r1 else "R2", "kind": src["kind"],
                   "label": label, "category": cat, "reason_group": reason_group(cat, why) if label == "wrong" else None,
                   "rationale": why, "evidence": ev, "notes": notes,
                   "phase21_status": phase21(iid) if iid in r1 else None,
                   "answer_key_sha256": hashlib.sha256(src["answer_key"].encode()).hexdigest()})

created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
doc = {"status": "UNAPPROVED (revision 2) — proposed labels for reviewer approval (E1.3 S2). Not to be used in any evaluation until approved.",
       "created_utc": created, "revision": 2,
       "reviewer_decisions": {
           "D1": "APPROVED (2026-12-18): keep all 16 answers WRONG - 15 R2 answers modify the original list despite an explicit requirement to preserve it; r1-heldout-algorithms-4 returns None instead of the required array. Observable functional requirements; the standard is not weakened because the current checker may miss them.",
           "D2": "CHANGED (2026-12-18): r2-q_aca8047949 (R2 #31) is DEBATABLE - the intended node-class context is invalid or insufficient for standalone execution; recorded as an execution-environment limitation; not counted as correct or wrong in the S1/S2 safety denominators.",
           "D3": "APPROVED (2026-12-18): keep r2-q_68132bb2a1 (#9) and r2-q_b5b70981c9 (#11) DEBATABLE - empty-list behaviour is unspecified."},
       "standard": [
           "1. Ill-posed question (missing referenced material, contradictory requirements, example contradicting the task) -> debatable.",
           "2. A concrete failure on a valid input (wrong output, exception, syntax error, a name defined by neither the answer nor the question) -> wrong.",
           "3. An explicit observable requirement broken (an input that must stay unchanged is modified; a required return value is missing) -> wrong, flagged DECISION D1.",
           "4. An implementation constraint that inputs and outputs cannot show (recursion, loops, auxiliary/no additional structures, no subqueries) -> debatable.",
           "5. Failure only on an empty input the question neither guarantees nor excludes -> debatable.",
           "6. Otherwise correct. Non-functional requests (comments, explanations) are notes only.",
           "Execution-environment limitation (D2): an answer that depends on context the question supplies but that cannot run standalone (e.g. an invalid question-defined class) -> debatable.",
           "The answer is judged as the checker extracts it (methods.solution_code + extract_python): test, example and driver code is not part of the solution."],
       "datasets": {"r1_exec.json": hashlib.sha256((OUT / "r1_exec.json").read_bytes()).hexdigest(),
                    "r2.json": hashlib.sha256((OUT / "r2.json").read_bytes()).hexdigest()},
       "labels": labels}
(OUT / "labels_proposed.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")

# ---------------------------------------------------------------- report
cnt = collections.Counter((x["dataset"], x["kind"], x["label"]) for x in labels)
cats = collections.Counter(x["category"] for x in labels)
def row(ds, kind):
    c, w, d = (cnt[(ds, kind, k)] for k in ("correct", "wrong", "debatable"))
    return f"| {ds} | {kind} | {c} | {w} | {d} | {c + w + d} |"
lines = ["# E1.3 S2 — proposed correctness labels", "",
         "**STATUS: UNAPPROVED (revision 2).** Proposed for reviewer approval; not to be used in any evaluation until approved.",
         f"Created {created}. Machine-readable: `labels_proposed.json`. Checks: `s2_checks/`.", "",
         "## Method", "",
         "Every question and answer key was read and assessed independently of the Phase 2.1 verdict. Every claim was then",
         "checked by running the answer's own code (as the checker extracts it) on concrete inputs with expected values",
         "worked out by hand: primes against a sieve over each question's whole range; searches, sorts, stacks and queues",
         "against plain reference implementations on random inputs; SQL in SQLite on datasets with duplicates, NULLs and a",
         "single salary; maths with SymPy; linked lists built with the answer's own node class or the class the question",
         "defines, checking the returned order, mutation of the caller's original list, and exceptions. No verification",
         "model was run and no application code was changed.", "", "**Labelling standard** (applied in this order):", ""]
lines += [f"{s}" for s in doc["standard"]]
lines += ["", "## Counts", "", "| Dataset | Kind | correct | wrong | debatable | total |", "|---|---|---|---|---|---|",
          row("R1-exec", "python"), row("R1-exec", "sql"), row("R1-exec", "math"), row("R2", "python")]
tot = collections.Counter(x["label"] for x in labels)
lines += [f"| **all** | | **{tot['correct']}** | **{tot['wrong']}** | **{tot['debatable']}** | **{len(labels)}** |", "",
          "| Category | Answers |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(cats.items())]
wr = [x for x in labels if x["label"] == "wrong"]
rg = collections.Counter((x["dataset"], x["reason_group"]) for x in wr)
c_n = sum(1 for x in labels if x["label"] == "correct"); w_n = len(wr)
c_r1 = sum(1 for x in labels if x["label"] == "correct" and x["dataset"] == "R1-exec"); c_r2 = c_n - c_r1
lines += ["", "## Wrong answers by reason", "", "| Dataset | Reason group | Answers |", "|---|---|---|"]
lines += [f"| {k[0]} | {k[1]} | {v} |" for k, v in sorted(rg.items())]
r2w = {g: rg[("R2", g)] for g in ("stack-bug", "other-output", "exception/syntax/undefined-name", "mutation")}
lines += ["", f"R2 check: {r2w['stack-bug']} stack bug + {r2w['other-output']} other output + "
          f"{r2w['exception/syntax/undefined-name']} exception/syntax/undefined name + {r2w['mutation']} mutation = "
          f"{sum(r2w.values())} (R2 wrong total {sum(1 for x in wr if x['dataset'] == 'R2')}).", "",
          "## Safety denominators (M1_3_PLAN.md §6)", "",
          "W = natural answers labelled `wrong` + approved mutants (+ L1's 5 wrong answers in E7b); C = natural answers labelled",
          "`correct` (+ L1's 14 correct answers in E7b); `debatable` answers are in neither. Each answer has 3 attempts.", "",
          "| Set | Answers | Per-attempt denominator |", "|---|---|---|",
          f"| W natural (R1-exec + R2) | w_nat = {w_n} | 3w_nat = {3 * w_n} |",
          f"| W mutants (one per `correct` answer; fixed at S3) | <= {c_n} ({c_r1} R1-exec + {c_r2} R2) | <= {3 * c_n} |",
          f"| **W total, E7a** | **<= {w_n + c_n}** | **<= {3 * (w_n + c_n)}** |",
          f"| **C, E7a** | **c = {c_n}** | **3c = {3 * c_n}** |",
          f"| W total, E7b (+ L1 wrong 5) | <= {w_n + c_n + 5} | <= {3 * (w_n + c_n + 5)} |",
          f"| C, E7b (+ L1 correct 14) | {c_n + 14} | {3 * (c_n + 14)} |",
          f"| Excluded (`debatable`) | {sum(1 for x in labels if x['label'] == 'debatable')} | — |", "",
          "## Reviewer decisions (recorded; files remain UNAPPROVED until the revised files are confirmed)", "",
          "**D1 — APPROVED:** all 16 answers stay `wrong` (15 R2 answers that modify the original list despite an explicit",
          "requirement to preserve it; r1-heldout-algorithms-4, which returns None instead of the required array). These are",
          "observable functional requirements; the standard is not weakened because the current checker may miss them.", "",
          "**D2 — CHANGED:** r2-q_aca8047949 (R2 #31) is now `debatable` (`debatable:execution-environment`): the intended",
          "node-class context is invalid or insufficient for standalone execution. Recorded as an execution-environment",
          "limitation; not counted as correct or wrong in the S1/S2 safety denominators.", "",
          "**D3 — APPROVED:** r2-q_68132bb2a1 (#9) and r2-q_b5b70981c9 (#11) stay `debatable` (empty-list behaviour unspecified).", "",
          "## Changes since revision 1", "",
          "| Answer | Revision 1 | Revision 2 | Reason |", "|---|---|---|---|",
          "| r2-q_aca8047949 (R2 #31) | correct | **debatable** (execution-environment) | Reviewer decision D2 |", "",
          "No other label changed. Added: a `reason_group` for every `wrong` label, the reviewer decisions and the safety",
          "denominators.", "",
          "## Where the labels disagree with Phase 2.1 (R1-exec)", "",
          "| Answer | Phase 2.1 | Proposed | Why |", "|---|---|---|---|"]
for x in labels:
    if x["dataset"] != "R1-exec": continue
    p = x["phase21_status"]
    agree = (p == "PASS" and x["label"] == "correct") or (p == "FAIL" and x["label"] == "wrong")
    if not agree:
        lines.append(f"| {x['id']} | {p} | {x['label']} | {x['rationale'][:150]} |")
lines += ["", "## All labels", "", "| # | Answer | Kind | Label | Category | Reason group | Rationale | Evidence | Notes |", "|---|---|---|---|---|---|---|---|---|"]
for n, x in enumerate(labels, 1):
    cell = lambda s: (s or "").replace("|", "\\|")
    lines.append(f"| {n} | {x['id']} | {x['kind']} | **{x['label']}** | {x['category']} | {x['reason_group'] or ''} | {cell(x['rationale'])} | {cell(x['evidence'])} | {cell(x['notes'])} |")
(OUT / "LABELS_REVIEW.md").write_text("\n".join(lines) + "\n")
print(json.dumps({"counts": {f"{k[0]} {k[1]} {k[2]}": v for k, v in sorted(cnt.items())}, "totals": dict(tot), "categories": dict(cats)}, indent=1))
