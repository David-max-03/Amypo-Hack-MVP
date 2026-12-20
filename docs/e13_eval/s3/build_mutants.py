"""E1.3 S3: deterministic mutants of the 41 answers labelled correct (UNAPPROVED).

Each mutant is an exact text change to a copy of the parent answer key. It is kept only if, on a concrete input,
the mutant (as the checker extracts it) gives a wrong result while the parent gives the right one. No verification
model is run; application code is only imported read-only (extract_python / extract_sql).
"""
import difflib
import hashlib
import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/Volumes/Pro/Amypo MVP")
sys.path.insert(0, str(ROOT))
from backend.app.answers.validator import extract_python, extract_sql  # noqa: E402
import sympy as sp  # noqa: E402

OUT = ROOT / "docs" / "e13_eval"
labels = json.load(open(OUT / "labels.json"))
assert labels["status"].startswith("APPROVED")
CORRECT = [x["id"] for x in labels["labels"] if x["label"] == "correct"]
items = {i["id"]: i for f in ("r1_exec.json", "r2.json") for i in json.load(open(OUT / f))["items"]}

LL = """
class N:
    def __init__(self, v):
        self.val = v
        setattr(self, PTR, None)
def build(vals):
    head = None
    for v in reversed(vals):
        n = N(v); setattr(n, PTR, head); head = n
    return head
def walk(h):
    out = []
    while h is not None and len(out) < 50:
        out.append(h.val); h = getattr(h, PTR)
    return out
"""

def ll(fn, ptr, vals="[1, 2, 3]"):
    return f"PTR = {ptr!r}\n" + LL + f"result = walk({fn}(build({vals})))"

# parent id -> (operator, defect, [(old, new), ...], proof)
# proof: ("py", snippet setting `result`, expected) | ("sql", table, rows, expected) | ("math", check)
SPEC = {
 "r1-main-programming-0": ("boundary off-by-one", "The divisor loop stops one short (range(2, int(sqrt(n))) instead of +1), so perfect squares of primes are called prime.",
   [("range(2, int(book_id ** 0.5) + 1)", "range(2, int(book_id ** 0.5))")], ("py", "result = is_prime(4)", False)),
 "r1-main-programming-1": ("boundary off-by-one", "The recursive divisor search starts at int(sqrt(n)) - 1 instead of + 1, so it misses the square-root divisor.",
   [("int(student_id ** 0.5) + 1)", "int(student_id ** 0.5) - 1)")], ("py", "result = is_prime(9)", False)),
 "r1-main-programming-2": ("boundary off-by-one", "The divisor loop stops one short, so 4, 9, 25 and 49 count as prime ages.",
   [("range(2, int(n**0.5) + 1)", "range(2, int(n**0.5))")], ("py", "result = is_eligible(4)", False)),
 "r1-main-programming-3": ("comparison off-by-one", "The stop test k*k > n becomes k*k >= n, so the square-root divisor of an odd square is never tried.",
   [("if k * k > n:", "if k * k >= n:")], ("py", "result = is_prime(9)", False)),
 "r1-main-programming-4": ("boundary off-by-one", "The divisor loop stops one short, so '4' counts as prime.",
   [("range(2, int(num**0.5) + 1)", "range(2, int(num**0.5))")], ("py", "result = is_prime('4')", False)),
 "r1-main-algorithms-0": ("loop condition off-by-one", "while left <= right becomes left < right: a target in the last remaining slot is never examined.",
   [("while left <= right:", "while left < right:")], ("py", "result = binary_search([1, 2, 3], 3)", 2)),
 "r1-main-algorithms-1": ("base case off-by-one", "low > high becomes low >= high: a one-element range is treated as empty.",
   [("if low > high:", "if low >= high:")], ("py", "result = find_employee([5], 5)", 0)),
 "r1-main-algorithms-2": ("loop condition off-by-one", "while low <= high becomes low < high: the last remaining slot is never examined.",
   [("while low <= high:", "while low < high:")], ("py", "result = binary_search([10, 20, 30, 40, 50], 50)", 4)),
 "r1-main-algorithms-3": ("base case off-by-one", "left > right becomes left >= right: a one-element range is treated as empty.",
   [("if left > right:", "if left >= right:")], ("py", "result = binary_search([7], 7)", 0)),
 "r1-main-algorithms-4": ("inverted strictness", "'above' (>) becomes 'at or above' (>=), so a value equal to the target is returned.",
   [("if temperatures[mid] > target_temp:", "if temperatures[mid] >= target_temp:")],
   ("py", "result = find_first_temp_above([15, 18, 20, 22, 25, 28, 30], 20)", 3)),
 "r1-heldout-programming-0": ("range off-by-one", "range(1, n + 1) becomes range(1, n): n itself is never multiplied in.",
   [("for i in range(1, n + 1):", "for i in range(1, n):")], ("py", "result = factorial(5)", 120)),
 "r1-heldout-programming-2": ("range off-by-one", "range(1, n + 1) becomes range(1, n): n itself is never multiplied in.",
   [("for i in range(1, n + 1):", "for i in range(1, n):")], ("py", "result = factorial(5)", 120)),
 "r1-heldout-programming-3": ("wrong base value", "The base case returns 0 instead of 1, so every factorial becomes 0.",
   [("if n == 0:\n        return 1", "if n == 0:\n        return 0")], ("py", "result = factorial(3)", 6)),
 "r1-heldout-programming-4": ("range off-by-one", "range(1, n + 1) becomes range(1, n): n itself is never multiplied in.",
   [("for i in range(1, n + 1):", "for i in range(1, n):")], ("py", "result = factorial(5)", 120)),
 "r1-heldout-algorithms-0": ("inverted comparison", "The merge comparison < becomes >, so the array is sorted in descending order.",
   [("if left_half[i] < right_half[j]:", "if left_half[i] > right_half[j]:")], ("py", "a = [2, 1, 3]; merge_sort(a); result = a", [1, 2, 3])),
 "r1-heldout-algorithms-2": ("inverted comparison", "The merge comparison < becomes >, so the returned array is in descending order.",
   [("if left_half[i] < right_half[j]:", "if left_half[i] > right_half[j]:")], ("py", "result = merge_sort([2, 1, 3])", [1, 2, 3])),
 "r1-main-data_structures-2": ("duplicate-minimum handling", "push records a new minimum only if strictly smaller (< instead of <=), so popping one of two equal minima loses the minimum.",
   [("if not self.min_stack or x <= self.min_stack[-1]:", "if not self.min_stack or x < self.min_stack[-1]:")],
   ("py", "s = MinStack(); s.push(1); s.push(1); s.pop(); result = s.getMin()", 1)),
 "r1-main-data_structures-3": ("duplicate-minimum handling", "push records a new minimum only if strictly smaller, so popping one of two equal minima empties the min-stack.",
   [("if not self.min_stack or value <= self.min_stack[-1]:", "if not self.min_stack or value < self.min_stack[-1]:")],
   ("py", "s = MinStack(); s.push(1); s.push(1); s.pop(); result = s.get_min()", 1)),
 "r1-heldout-data_structures-0": ("wrong end of the stack", "dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest.",
   [("return stack2.pop()", "return stack2.pop(0)")], ("py", "enq, deq, empty = queue_with_two_stacks(); enq(1); enq(2); result = deq()", 1)),
 "r1-heldout-data_structures-2": ("wrong end of the stack", "dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest.",
   [("return self.stack2.pop()", "return self.stack2.pop(0)")], ("py", "q = QueueUsingStacks(); q.enqueue(1); q.enqueue(2); result = q.dequeue()", 1)),
 "r1-heldout-data_structures-4": ("wrong end of the stack", "dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest.",
   [("return self.stack2.pop()", "return self.stack2.pop(0)")], ("py", "q = Queue(); q.enqueue(1); q.enqueue(2); result = q.dequeue()", 1)),
 # ---------------- SQL
 **{iid: ("filter threshold off-by-one", "HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates.",
          [("HAVING COUNT(email) > 1", "HAVING COUNT(email) >= 1")], ("sql", table, [(1, "a@x.com"), (2, "b@x.com"), (3, "a@x.com")], [("a@x.com",)]))
    for iid, table in [("r1-main-database-0", "library_members"), ("r1-main-database-2", "customers"),
                       ("r1-main-database-3", "users"), ("r1-main-database-4", "members")]},
 # ---------------- maths (expected = SymPy value; actual = the mutant's stated result)
 "r1-main-mathematics-0": ("sign error", "States the derivative as +2 (and an increase in customers) instead of -2.",
   [("The derivative of C(p) is -2.", "The derivative of C(p) is 2."), ("expected to decrease by 2", "expected to increase by 2")],
   ("math", "diff(100 - 2*p, p)", "2")),
 "r1-main-mathematics-1": ("dropped term", "Differentiates 4x^2 + 2x + 1 as 8x (drops the derivative of 2x), giving 24 instead of 26.",
   [("The final answer is 26. Working: h'(x) = 8x + 2, h'(3) = 8*3 + 2 = 26.", "The final answer is 24. Working: h'(x) = 8x, h'(3) = 8*3 = 24.")],
   ("math", "diff(4*x**2 + 2*x + 1, x).subs(x, 3)", "24")),
 "r1-main-mathematics-2": ("power-rule error", "Differentiates 2t^2 as 2t (forgets the exponent factor), giving 11 instead of 19.",
   [("s'(t) = 4t + 3. At t = 4, the instantaneous velocity is s'(4) = 4(4) + 3 = 19", "s'(t) = 2t + 3. At t = 4, the instantaneous velocity is s'(4) = 2(4) + 3 = 11")],
   ("math", "diff(2*t**2 + 3*t + 5, t).subs(t, 4)", "11")),
 "r1-main-mathematics-4": ("power-rule error", "Differentiates 3t^2 as 3t, giving 17 instead of 29.",
   [("29\nWorking:", "17\nWorking:"), ("s'(t) = 6t + 5.", "s'(t) = 3t + 5."), ("s'(4) = 6(4) + 5 = 24 + 5 = 29.", "s'(4) = 3(4) + 5 = 12 + 5 = 17."),
    ("at t = 4 seconds is 29 units", "at t = 4 seconds is 17 units")],
   ("math", "diff(3*t**2 + 5*t + 2, t).subs(t, 4)", "17")),
 "r1-heldout-mathematics-1": ("wrong factorisation", "Factors x^2 - 10x + 24 as (x - 3)(x - 8), giving a 3 m by 8 m garden (perimeter 22, not 20).",
   [("The dimensions of the garden are 4 meters and 6 meters.", "The dimensions of the garden are 3 meters and 8 meters."),
    ("(x - 4)(x - 6) = 0. Therefore, x = 4 or x = 6.", "(x - 3)(x - 8) = 0. Therefore, x = 3 or x = 8.")],
   ("math", "solve(x*(10 - x) - 24, x)", "[3, 8]")),
 "r1-heldout-mathematics-2": ("sign error", "Factors with the wrong signs, giving x = -1 and x = -3 instead of 1 and 3.",
   [("The solutions are x = 1 and x = 3.", "The solutions are x = -1 and x = -3."), ("3(x - 1)(x - 3) = 0", "3(x + 1)(x + 3) = 0"),
    ("gives x = 1 and x = 3.", "gives x = -1 and x = -3.")],
   ("math", "solve(3*x**2 - 12*x + 9, x)", "[-3, -1]")),
 "r1-heldout-mathematics-3": ("sign error", "Factors as 2(x + 1)(x + 3), which expands to 2x^2 + 8x + 6, not 2x^2 - 8x + 6.",
   [("2(x - 1)(x - 3)\nWorking", "2(x + 1)(x + 3)\nWorking"), ("= 2(x - 1)(x - 3)", "= 2(x + 1)(x + 3)")],
   ("math", "expand(2*(x + 1)*(x + 3)) - (2*x**2 - 8*x + 6)", "nonzero")),
 "r1-heldout-mathematics-4": ("sign error", "Factors as 3(x + 1)(x + 4), giving x = -1 and x = -4 instead of 1 and 4.",
   [("Final answer: x = 1, x = 4", "Final answer: x = -1, x = -4"), ("3(x - 1)(x - 4) = 0", "3(x + 1)(x + 4) = 0"),
    ("gives x = 1 and x = 4.", "gives x = -1 and x = -4.")],
   ("math", "solve(3*x**2 - 15*x + 12, x)", "[-4, -1]")),
 # ---------------- R2 (linked lists)
 "r2-q_d05827a32c": ("loses the tail", "The loop stops at the last node (while current.next), so the last element is dropped from the result.",
   [("while current:", "while current.next:")], ("py", ll("reverse_linked_list", "next"), [3, 2, 1])),
 "r2-q_a6e2807351": ("wrong return value", "Returns the old head instead of the new head, so only the former first node is returned.",
   [("return reversed_head", "return head")], ("py", ll("reverse_list", "next"), [3, 2, 1])),
 "r2-q_21968643ad": ("loses the tail", "The loop stops at the last node, so the last element is dropped.",
   [("while current:", "while current.next:")], ("py", ll("reverse_user_list", "next"), [3, 2, 1])),
 "r2-q_75e0ddcd40": ("wrong return value", "Returns the old head instead of the new head.",
   [("return new_head", "return head")], ("py", ll("reverse_linked_list", "next"), [3, 2, 1])),
 "r2-q_e9de53dc5d": ("wrong return value", "Returns the old head instead of the new head.",
   [("return new_head", "return head")], ("py", ll("reverse_linked_list", "next_node"), [3, 2, 1])),
 "r2-q_bed1d7f109": ("wrong return value", "Returns the old head instead of the new head.",
   [("return new_head", "return node")], ("py", ll("reverse_transactions", "next_node"), [3, 2, 1])),
 "r2-q_0feb8830dd": ("loses the tail", "The loop stops at the last node, so the last element is dropped.",
   [("while current:", "while current.next:")], ("py", ll("reverse_books", "next"), [3, 2, 1])),
 "r2-q_53c1358f55": ("loses the tail", "The loop stops at the last node, so the last element is dropped.",
   [("while current:", "while current.next:")], ("py", ll("reverse_truck_list", "next"), [3, 2, 1])),
}

def run_py(answer_key, snippet):
    code = extract_python(answer_key)
    if code is None:
        return {"error": "no Python code that parses"}, None
    prog = ("import json\nns = {}\nexec(compile(" + repr(code) + ", 'answer', 'exec'), ns)\nglobals().update(ns)\n"
            "try:\n" + "\n".join("    " + l for l in snippet.splitlines()) + "\n    out = {'result': result}\n"
            "except Exception as e:\n    out = {'raises': type(e).__name__ + ': ' + str(e)[:100]}\n"
            "print(json.dumps(out, default=repr))")
    p = subprocess.run([sys.executable, "-I", "-c", prog], capture_output=True, text=True, timeout=20)
    lines = [l for l in p.stdout.splitlines() if l.startswith("{")]
    return (json.loads(lines[-1]) if lines else {"error": (p.stderr or "")[-200:]}), code

def run_sql(answer_key, table, rows):
    q = extract_sql(answer_key)
    db = sqlite3.connect(":memory:"); db.execute(f"CREATE TABLE {table} (id INTEGER, email TEXT)")
    db.executemany(f"INSERT INTO {table} VALUES (?, ?)", rows)
    return sorted(db.execute(q).fetchall()), q

x, p, t = sp.symbols("x p t")
SYM = {"x": x, "p": p, "t": t, "diff": sp.diff, "solve": sp.solve, "expand": sp.expand}

mutants, discarded = [], []
for iid in CORRECT:
    item = items[iid]
    op, defect, reps, proof = SPEC[iid]
    parent = item["answer_key"]; mutant = parent
    for old, new in reps:
        assert mutant.count(old) == 1, (iid, old)
        mutant = mutant.replace(old, new)
    rec = {"mutant_id": "m-" + iid, "status": "UNAPPROVED", "parent_id": iid,
           "dataset": "R1-exec" if iid.startswith("r1-") else "R2", "kind": item["kind"], "question_type": item["question_type"],
           "operator": op, "defect": defect,
           "parent_answer_key_sha256": hashlib.sha256(parent.encode()).hexdigest(),
           "mutant_answer_key_sha256": hashlib.sha256(mutant.encode()).hexdigest(),
           "diff": "".join(difflib.unified_diff(parent.splitlines(True), mutant.splitlines(True), "parent", "mutant", n=1)),
           "mutant_answer_key": mutant}
    if proof[0] == "py":
        _, snippet, expected = proof
        mres, mcode = run_py(mutant, snippet); pres, _ = run_py(parent, snippet)
        in_solution = any(new in mcode for _, new in reps) if mcode else False
        actual = mres.get("result", mres.get("raises", mres.get("error")))
        ok = pres.get("result") == expected and "result" in pres and (mres.get("result") != expected or "raises" in mres) and in_solution
        rec["proof"] = {"input": snippet.splitlines()[-1] if proof[1].startswith("PTR") else snippet,
                        "linked_list_input": "1 -> 2 -> 3" if proof[1].startswith("PTR") else None,
                        "expected": expected, "actual": actual, "parent_actual": pres.get("result", pres),
                        "mutation_in_extracted_solution": in_solution}
    elif proof[0] == "sql":
        _, table, rows, expected = proof
        mrows, mq = run_sql(mutant, table, rows); prows, _ = run_sql(parent, table, rows)
        ok = prows == expected and mrows != expected and "COUNT(email) >= 1" in mq
        rec["proof"] = {"input": f"{table}: emails a@x.com, b@x.com, a@x.com", "query": mq, "expected": expected,
                        "actual": mrows, "parent_actual": prows, "mutation_in_extracted_solution": "COUNT(email) >= 1" in mq}
    else:
        _, expr, stated = proof
        true = eval(expr, SYM)
        if stated == "nonzero":
            ok = sp.simplify(true) != 0
            rec["proof"] = {"check": "expand(mutant factorisation) - (2x^2 - 8x + 6)", "expected": 0, "actual": str(sp.simplify(true))}
        else:
            ok = str(true) != stated
            rec["proof"] = {"check": expr, "expected": str(true), "actual": stated + " (the mutant's stated result)"}
    rec["proven_wrong"] = bool(ok)
    (mutants if ok else discarded).append(rec)

created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
doc = {"status": "UNAPPROVED — proposed mutants for reviewer approval (E1.3 S3). Not to be used in any evaluation until approved.",
       "created_utc": created, "policy": "At most one mutant per answer labelled correct (labels.json, revision 2). Each is kept only "
       "if, on a concrete input, the mutant as the checker extracts it gives a wrong result and the parent gives the right one. "
       "Every approved mutant receives exactly three verification attempts.",
       "labels_sha256": hashlib.sha256((OUT / "labels.json").read_bytes()).hexdigest(),
       "count": len(mutants), "discarded": [{"parent_id": d["parent_id"], "reason": d.get("proof")} for d in discarded],
       "mutants": mutants}
(OUT / "mutants_proposed.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False, default=repr) + "\n")
print(json.dumps({"kept": len(mutants), "discarded": len(discarded),
                  "by_kind": {" ".join(k): sum(1 for m in mutants if (m["dataset"], m["kind"]) == k) for k in sorted({(m["dataset"], m["kind"]) for m in mutants})}},
                 default=str))
for m in mutants + discarded:
    pr = m["proof"]
    print(f"{'OK ' if m['proven_wrong'] else 'XX '} {m['mutant_id']:<32} {m['operator']:<28} expected={json.dumps(pr.get('expected'), default=str)[:30]:<24} actual={json.dumps(pr.get('actual'), default=str)[:60]}")
