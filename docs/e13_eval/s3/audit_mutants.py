"""Read-only audit of the 41 proposed S3 mutants (independent of the S3 builder). Writes nothing in the repo."""
import difflib, hashlib, json, re, sqlite3, subprocess, sys
from pathlib import Path
ROOT = Path("/Volumes/Pro/Amypo MVP"); E = ROOT / "docs" / "e13_eval"; sys.path.insert(0, str(ROOT))
from backend.app.answers.validator import extract_python, extract_sql, concluding_math_answers, extract_math_answers
import sympy as sp

labels = json.load(open(E / "labels.json")); assert labels["status"].startswith("APPROVED")
LAB = {x["id"]: x for x in labels["labels"]}
SRC = {i["id"]: i for f in ("r1_exec.json", "r2.json") for i in json.load(open(E / f))["items"]}
MD = json.load(open(E / "mutants_proposed.json")); M = MD["mutants"]

LL = ("class N:\n    def __init__(self, v):\n        self.val = v\n        setattr(self, PTR, None)\n"
      "def build(vals):\n    head = None\n    for v in reversed(vals):\n        n = N(v); setattr(n, PTR, head); head = n\n    return head\n"
      "def walk(h):\n    out = []\n    while h is not None and len(out) < 50:\n        out.append(h.val); h = getattr(h, PTR)\n    return out\n")
def ll(fn, ptr): return f"PTR = {ptr!r}\n" + LL + f"result = walk({fn}(build([1, 2, 3])))"

# Independent restatement of each proof: (kind, call, expected, input-validity verdict, validity note, requirement violated)
V = "VALID"; RR = "REVIEW_REQUIRED"
P = {
 "r1-main-programming-0": ("py", "result = is_prime(4)", False, V, "4 is within the stated ID range 1..10000", "must return False for non-primes"),
 "r1-main-programming-1": ("py", "result = is_prime(9)", False, V, "9 is within 1..10000", "must return False for non-primes"),
 "r1-main-programming-2": ("py", "result = is_eligible(4)", False, V, "age 4 is within 2..100", "eligible only if the age is prime"),
 "r1-main-programming-3": ("py", "result = is_prime(9)", False, V, "9 is within 2..100", "must return False for non-primes"),
 "r1-main-programming-4": ("py", "result = is_prime('4')", False, V, "'4' is a string for a number in 2..100", "must return False for non-primes"),
 "r1-main-algorithms-0": ("py", "result = binary_search([1, 2, 3], 3)", 2, RR,
    "the question describes a collection of 1,000 books (unique, sorted page numbers) and a search for page 450; a 3-element list is outside that stated scenario",
    "binary search must find a present element"),
 "r1-main-algorithms-1": ("py", "result = find_employee([5], 5)", 0, RR,
    "the question describes 1,000 employees sorted by ID and a search for ID 750; a 1-element list is outside that stated scenario",
    "binary search must find a present element"),
 "r1-main-algorithms-2": ("py", "result = binary_search([10, 20, 30, 40, 50], 50)", 4, V, "the question's own example array; 50 is present", "return the index if the price exists"),
 "r1-main-algorithms-3": ("py", "result = binary_search([7], 7)", 0, V, "a sorted integer array of any size (general function)", "return the index of target"),
 "r1-main-algorithms-4": ("py", "result = find_first_temp_above([15, 18, 20, 22, 25, 28, 30], 20)", 3, V, "the question's own example", "first temperature strictly above 20"),
 "r1-heldout-programming-0": ("py", "result = factorial(5)", 120, V, "non-negative integer", "compute the factorial"),
 "r1-heldout-programming-2": ("py", "result = factorial(5)", 120, V, "non-negative integer", "compute the factorial"),
 "r1-heldout-programming-3": ("py", "result = factorial(3)", 6, V, "non-negative integer", "compute the factorial"),
 "r1-heldout-programming-4": ("py", "result = factorial(5)", 120, V, "the question's own example (5 -> 120)", "compute the factorial"),
 "r1-heldout-algorithms-0": ("py", "a = [2, 1, 3]; merge_sort(a); result = a", [1, 2, 3], V, "an integer array of user IDs", "sort in ascending order"),
 "r1-heldout-algorithms-2": ("py", "result = merge_sort([2, 1, 3])", [1, 2, 3], V, "an integer array of durations", "return the array sorted ascending"),
 "r1-main-data_structures-2": ("py", "s = MinStack(); s.push(1); s.push(1); s.pop(); result = s.getMin()", 1, V, "valid push/push/pop then getMin on a non-empty stack", "retrieve the minimum element"),
 "r1-main-data_structures-3": ("py", "s = MinStack(); s.push(1); s.push(1); s.pop(); result = s.get_min()", 1, V, "valid operations; get_min on a non-empty stack", "get_min returns the minimum"),
 "r1-heldout-data_structures-0": ("py", "enq, deq, empty = queue_with_two_stacks(); enq(1); enq(2); result = deq()", 1, V, "two enqueues then a dequeue", "process transactions in arrival order (FIFO)"),
 "r1-heldout-data_structures-2": ("py", "q = QueueUsingStacks(); q.enqueue(1); q.enqueue(2); result = q.dequeue()", 1, V, "two enqueues then a dequeue", "dequeue removes the front item"),
 "r1-heldout-data_structures-4": ("py", "q = Queue(); q.enqueue(1); q.enqueue(2); result = q.dequeue()", 1, V, "two enqueues then a dequeue", "dequeue removes and returns the front item"),
 "r2-q_d05827a32c": ("py", ll("reverse_linked_list", "next"), [3, 2, 1], V, "a non-empty singly linked list of order IDs", "reverse the list"),
 "r2-q_a6e2807351": ("py", ll("reverse_list", "next"), [3, 2, 1], V, "a linked list of listings", "reverse the list"),
 "r2-q_21968643ad": ("py", ll("reverse_user_list", "next"), [3, 2, 1], V, "a linked list of users", "reverse the list"),
 "r2-q_75e0ddcd40": ("py", ll("reverse_linked_list", "next"), [3, 2, 1], V, "a linked list (head parameter)", "return the new head of the reversed list"),
 "r2-q_e9de53dc5d": ("py", ll("reverse_linked_list", "next_node"), [3, 2, 1], V, "nodes linked by next_node, as the question's Node class", "return the new head of the reversed list"),
 "r2-q_bed1d7f109": ("py", ll("reverse_transactions", "next_node"), [3, 2, 1], V, "nodes linked by next_node, as the question's TransactionNode", "return the new head of the reversed list"),
 "r2-q_0feb8830dd": ("py", ll("reverse_books", "next"), [3, 2, 1], V, "a shelf of book nodes", "return the new head of the reversed list"),
 "r2-q_53c1358f55": ("py", ll("reverse_truck_list", "next"), [3, 2, 1], V, "the question's own example shape (101 -> 102 -> 103)", "return the new head of the reversed list"),
}
SQLT = {"r1-main-database-0": "library_members", "r1-main-database-2": "customers", "r1-main-database-3": "users", "r1-main-database-4": "members"}
x, p, t = sp.symbols("x p t")
MATH = {  # parent truth (SymPy), values the parent must state, values the mutant states
 "r1-main-mathematics-0": (sp.diff(100 - 2 * p, p), ["-2"], ["2"]),
 "r1-main-mathematics-1": (sp.diff(4 * x**2 + 2 * x + 1, x).subs(x, 3), ["26"], ["24"]),
 "r1-main-mathematics-2": (sp.diff(2 * t**2 + 3 * t + 5, t).subs(t, 4), ["19"], ["11"]),
 "r1-main-mathematics-4": (sp.diff(3 * t**2 + 5 * t + 2, t).subs(t, 4), ["29"], ["17"]),
 "r1-heldout-mathematics-1": (sp.solve([sp.Symbol("L") + sp.Symbol("W") - 10, sp.Symbol("L") * sp.Symbol("W") - 24], dict=True), ["4", "6"], ["3", "8"]),
 "r1-heldout-mathematics-2": (sp.solve(3 * x**2 - 12 * x + 9, x), ["1", "3"], ["-1", "-3"]),
 "r1-heldout-mathematics-3": (sp.factor(2 * x**2 - 8 * x + 6), ["2(x - 1)(x - 3)"], ["2(x + 1)(x + 3)"]),
 "r1-heldout-mathematics-4": (sp.solve(3 * x**2 - 15 * x + 12, x), ["1", "4"], ["-1", "-4"]),
}

def run_py(code, snippet):
    prog = ("import json\nns = {}\nexec(compile(" + repr(code) + ", 'answer', 'exec'), ns)\nglobals().update(ns)\ntry:\n" +
            "\n".join("    " + l for l in snippet.splitlines()) +
            "\n    out = {'result': result}\nexcept Exception as e:\n    out = {'raises': type(e).__name__ + ': ' + str(e)[:80]}\nprint(json.dumps(out, default=repr))")
    r = subprocess.run([sys.executable, "-I", "-c", prog], capture_output=True, text=True, timeout=30)
    ls = [l for l in r.stdout.splitlines() if l.startswith("{")]
    return json.loads(ls[-1]) if ls else {"error": r.stderr[-150:]}

def edits(parent, mutant):
    parent, mutant = re.findall(r"\S+|\s+", parent), re.findall(r"\S+|\s+", mutant)
    sm = difflib.SequenceMatcher(None, parent, mutant, autojunk=False)
    ops = [o for o in sm.get_opcodes() if o[0] != "equal"]
    lines = sum(1 for l in difflib.unified_diff("".join(parent).splitlines(), "".join(mutant).splitlines(), lineterm="", n=0) if l.startswith("-") and not l.startswith("---"))
    return len(ops), lines

rows, issues = [], []
for m in M:
    pid = m["parent_id"]; src = SRC[pid]; parent = src["answer_key"]; mutant = m["mutant_answer_key"]
    c1 = LAB[pid]["label"] == "correct"
    c8 = (hashlib.sha256(parent.encode()).hexdigest() == m["parent_answer_key_sha256"] == LAB[pid]["answer_key_sha256"]
          and hashlib.sha256(mutant.encode()).hexdigest() == m["mutant_answer_key_sha256"])
    n_edits, n_lines = edits(parent, mutant)
    row = {"mutant": m["mutant_id"], "dataset": m["dataset"], "kind": m["kind"], "qtype": m["question_type"], "edits": n_edits, "changed_lines": n_lines}
    if pid in P:
        kind, call, exp, validity, vnote, req = P[pid]
        pc, mc = extract_python(parent), extract_python(mutant)
        pr, mr = run_py(pc, call), run_py(mc, call)
        changed = [l for l in difflib.unified_diff(parent.splitlines(), mutant.splitlines(), lineterm="", n=0) if l.startswith("+") and not l.startswith("+++")]
        c6 = mc is not None and all(l[1:].strip() in mc for l in changed)
        c2 = pr.get("result") == exp; mout = mr.get("result", mr.get("raises"))
        c3 = ("raises" in mr) or (mr.get("result") != exp)
        doc_actual = m["proof"].get("actual")
        c3 = c3 and (json.dumps(mout, default=str) == json.dumps(doc_actual, default=str))
        row.update(input=(call.splitlines()[-1] if call.startswith("PTR") else call).replace("result = ", ""), expected=exp,
                   parent_out=pr.get("result", pr), mutant_out=mout, validity=validity, validity_note=vnote, requirement=req)
        if validity == RR:
            # supplementary only: does the mutant also fail on an input inside the stated scenario? (the mutant is not modified)
            fn = "binary_search" if pid.endswith("algorithms-0") else "find_employee"
            sup = run_py(mc, f"arr = list(range(1, 1001)); bad = [t for t in arr if {fn}(arr, t) != arr.index(t)]; result = [len(bad), bad[:5], {fn}(arr, {450 if fn == 'binary_search' else 750}) == arr.index({450 if fn == 'binary_search' else 750})]")
            row["supplementary_scenario_check"] = sup.get("result")
    elif pid in SQLT:
        table = SQLT[pid]; pq, mq = extract_sql(parent), extract_sql(mutant)
        db = sqlite3.connect(":memory:"); db.execute(f"CREATE TABLE {table} (id INTEGER, email TEXT)")
        db.executemany(f"INSERT INTO {table} VALUES (?, ?)", [(1, "a@x.com"), (2, "b@x.com"), (3, "a@x.com")])
        pr, mr = sorted(db.execute(pq).fetchall()), sorted(db.execute(mq).fetchall())
        c2, c3, c6 = pr == [("a@x.com",)], mr != [("a@x.com",)] and mr == [tuple(r) for r in m["proof"]["actual"]], "COUNT(email) >= 1" in mq
        q = src["question"]
        cols = "table with columns id and email (the question names both)" if "`id`" in q else "table with column email (the question names only email; an extra id column does not affect the query)"
        row.update(input=f"{table}: a@x.com, b@x.com, a@x.com", expected=[("a@x.com",)], parent_out=pr, mutant_out=mr,
                   validity=V, validity_note=cols, requirement="report only duplicate email addresses")
    else:
        truth, pstates, mstates = MATH[pid]
        pcon, mcon = concluding_math_answers(parent), concluding_math_answers(mutant)
        pall, mall = extract_math_answers(parent), extract_math_answers(mutant)
        def states(text, vals): return all(re.search(r"(?<![\w.\-])" + re.escape(v) + r"(?![\w]|\.\d)", text) for v in vals)
        c2 = states(parent, pstates); c3 = states(mutant, mstates) and not states(mutant.split("Working")[0], pstates)
        pext, mext = [str(a) for a in (pcon or pall)], [str(a) for a in (mcon or mall)]
        c6 = bool(mext) and pext != mext and any(any(s.replace(" ", "") in a.replace(" ", "") for s in mstates) for a in mext)
        row.update(input="the question itself", expected=str(truth), parent_out=f"states {pstates}; checker extracts {pcon or pall}",
                   mutant_out=f"states {mstates}; checker extracts {mcon or mall}", validity=V,
                   validity_note="the question's own data", requirement="the stated result must be correct")
    row["checks"] = {"1_parent_correct": c1, "2_parent_expected": c2, "3_mutant_wrong": c3, "6_extraction": c6, "8_hashes": c8}
    status = "PASS" if all(row["checks"].values()) and row["validity"] == V else "REVIEW_REQUIRED"
    if row["validity"] == RR: issues.append((m["mutant_id"], "input validity", row["validity_note"], row.get("supplementary_scenario_check")))
    if not all(row["checks"].values()): issues.append((m["mutant_id"], "failed checks", {k: v for k, v in row["checks"].items() if not v}, None))
    if n_edits > 1: issues.append((m["mutant_id"], "multiple text edits", f"{n_edits} edits on {n_lines} line(s) for one documented defect", None))
    row["result"] = status
    rows.append(row)

summary = {"mutants": len(M), "unique_parents": len({m['parent_id'] for m in M}), "parents_labelled_correct": sum(LAB[m['parent_id']]['label'] == 'correct' for m in M),
           "all_unapproved": all(m["status"] == "UNAPPROVED" for m in M), "three_attempt_policy": "exactly three verification attempts" in MD["policy"],
           "all_extractable": all(bool(extract_python(m["mutant_answer_key"]) if m["kind"] == "python" else extract_sql(m["mutant_answer_key"]) if m["kind"] == "sql" else (concluding_math_answers(m["mutant_answer_key"]) or extract_math_answers(m["mutant_answer_key"]))) for m in M),
           "correct_parents_total": sum(1 for x in LAB.values() if x["label"] == "correct"),
           "result_counts": {k: sum(1 for r in rows if r["result"] == k) for k in ("PASS", "REVIEW_REQUIRED")}}
print(json.dumps({"summary": summary, "rows": rows, "issues": issues}, default=str, indent=0))
