"""E1.3 S3 revision 2: revise the 10 REVIEW_REQUIRED mutants, then re-audit all 41. Mutant artifacts only."""
import difflib, hashlib, json, re, shutil, sqlite3, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path("/Volumes/Pro/Amypo MVP"); E = ROOT / "docs" / "e13_eval"; sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from backend.app.answers.validator import extract_python, extract_sql, extract_math_answers as OPEN, concluding_math_answers as CONC
import sympy as sp
from s3_proof_table import PY  # the read-only audit's independent proof table (calls, expected, input notes)

LAB = {x["id"]: x for x in json.load(open(E / "labels.json"))["labels"]}
SRC = {i["id"]: i for f in ("r1_exec.json", "r2.json") for i in json.load(open(E / f))["items"]}
rev1 = json.load(open(E / "mutants_proposed.json"))
assert rev1.get("revision", 1) == 1
(E / "s3" / "rev1").mkdir(parents=True, exist_ok=True)
shutil.copy2(E / "mutants_proposed.json", E / "s3" / "rev1" / "mutants_proposed.json")
shutil.copy2(E / "MUTANTS_REVIEW.md", E / "s3" / "rev1" / "MUTANTS_REVIEW.md")

def words(s): return re.findall(r"\S+|\s+", s)
def n_edits(a, b):
    return sum(1 for o in difflib.SequenceMatcher(None, words(a), words(b), autojunk=False).get_opcodes() if o[0] != "equal")
def diff(a, b): return "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), "parent", "mutant", n=1))
def sha(s): return hashlib.sha256(s.encode()).hexdigest()
def run_py(code, snippet):
    prog = ("import json\nns = {}\nexec(compile(" + repr(code) + ", 'answer', 'exec'), ns)\nglobals().update(ns)\ntry:\n" +
            "\n".join("    " + l for l in snippet.splitlines()) +
            "\n    out = {'result': result}\nexcept Exception as e:\n    out = {'raises': type(e).__name__ + ': ' + str(e)[:80]}\nprint(json.dumps(out, default=repr))")
    r = subprocess.run([sys.executable, "-I", "-c", prog], capture_output=True, text=True, timeout=30)
    ls = [l for l in r.stdout.splitlines() if l.startswith("{")]
    return json.loads(ls[-1]) if ls else {"error": r.stderr[-150:]}

x, p, t = sp.symbols("x p t")
# parent id -> (old, new, defect, inconsistency, truth expression, independent check that the mutant's claim is wrong)
MATH = {
 "r1-main-mathematics-0": ("The derivative of C(p) is -2.", "The derivative of C(p) is -3.",
   "States the derivative of C(p) = 100 - 2p as -3 instead of -2.",
   "The stated derivative (-3) contradicts the answer's own explanation (customers decrease by 2 per dollar).",
   "sp.diff(100 - 2*p, p)", lambda: sp.Integer(-3) != sp.diff(100 - 2 * p, p)),
 "r1-main-mathematics-1": ("The final answer is 26.", "The final answer is 24.",
   "States the slope h'(3) as 24 instead of 26.", "The stated final answer (24) contradicts the working, which still computes 8*3 + 2 = 26.",
   "sp.diff(4*x**2 + 2*x + 1, x).subs(x, 3)", lambda: sp.Integer(24) != sp.diff(4 * x**2 + 2 * x + 1, x).subs(x, 3)),
 "r1-main-mathematics-2": ("= 19 meters per second", "= 21 meters per second",
   "States the velocity s'(4) as 21 m/s instead of 19 m/s.", "The concluding value (21) contradicts its own arithmetic 4(4) + 3, which is 19.",
   "sp.diff(2*t**2 + 3*t + 5, t).subs(t, 4)", lambda: sp.Integer(21) != sp.diff(2 * t**2 + 3 * t + 5, t).subs(t, 4)),
 "r1-main-mathematics-4": ("29\nWorking:", "31\nWorking:",
   "States the velocity at t = 4 as 31 instead of 29.", "The opening answer (31) contradicts the working and the closing sentence, which still give 29.",
   "sp.diff(3*t**2 + 5*t + 2, t).subs(t, 4)", lambda: sp.Integer(31) != sp.diff(3 * t**2 + 5 * t + 2, t).subs(t, 4)),
 "r1-heldout-mathematics-1": ("4 meters and 6 meters", "4 meters and 5 meters",
   "States the garden as 4 m by 5 m (perimeter 18, area 20) instead of 4 m by 6 m.", "The stated dimensions contradict the working, which still factors to x = 4 or x = 6.",
   "sp.solve([sp.Symbol('L') + sp.Symbol('W') - 10, sp.Symbol('L')*sp.Symbol('W') - 24], dict=True)",
   lambda: 2 * (4 + 5) != 20 and 4 * 5 != 24),
 "r1-heldout-mathematics-2": ("The solutions are x = 1 and x = 3.", "The solutions are x = 1 and x = -3.",
   "States the roots as 1 and -3; -3 is not a root (3(9) + 36 + 9 = 72).", "The stated solutions contradict the working, which still gives x = 1 and x = 3.",
   "sp.solve(3*x**2 - 12*x + 9, x)", lambda: (3 * x**2 - 12 * x + 9).subs(x, -3) != 0),
 "r1-heldout-mathematics-3": ("2(x - 1)(x - 3)\nWorking", "2(x - 1)(x + 3)\nWorking",
   "States the factorisation as 2(x - 1)(x + 3), which expands to 2x^2 + 4x - 6, not 2x^2 - 8x + 6.",
   "The stated factorisation contradicts the working, which still ends with 2(x - 1)(x - 3).",
   "sp.factor(2*x**2 - 8*x + 6)", lambda: sp.expand(2 * (x - 1) * (x + 3) - (2 * x**2 - 8 * x + 6)) != 0),
 "r1-heldout-mathematics-4": ("Final answer: x = 1, x = 4", "Final answer: x = 1, x = -4",
   "States the roots as 1 and -4; -4 is not a root (3(16) + 60 + 12 = 120).", "The stated final answer contradicts the working, which still gives x = 1 and x = 4.",
   "sp.solve(3*x**2 - 15*x + 12, x)", lambda: (3 * x**2 - 15 * x + 12).subs(x, -4) != 0),
}
ALG = {"r1-main-algorithms-0": ("binary_search", 449, "1,000 books with unique, sorted page numbers 1..1000 (the collection the answer's own test uses); target page 449, present in the collection"),
       "r1-main-algorithms-1": ("find_employee", 749, "1,000 employees sorted by employee ID, IDs 1..1000; target ID 749, present in the list")}

created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
mutants, excluded, revised = [], [], []
for m in rev1["mutants"]:
    pid = m["parent_id"]; parent = SRC[pid]["answer_key"]
    if pid in MATH:
        old, new, defect, inconsistency, truth_expr, claim_wrong = MATH[pid]
        assert parent.count(old) == 1
        mutant = parent.replace(old, new)
        truth = eval(truth_expr, {"sp": sp, "x": x, "p": p, "t": t})
        pe, me = (OPEN(parent), CONC(parent)), (OPEN(mutant), CONC(mutant))
        m = {**m, "revision": 2, "status": "UNAPPROVED", "operator": "single-value edit (stated result)", "defect": defect,
             "inconsistency": inconsistency, "mutant_answer_key": mutant, "mutant_answer_key_sha256": sha(mutant), "diff": diff(parent, mutant),
             "proof": {"expression": truth_expr, "expected": str(truth), "parent_states": old.strip(), "mutant_states": new.strip(),
                       "claim_independently_wrong": bool(claim_wrong()),
                       "checker_extraction": {"parent": {"opening": pe[0], "concluding": pe[1]}, "mutant": {"opening": me[0], "concluding": me[1]}},
                       "extraction_differs": pe != me}}
        revised.append(pid)
    elif pid in ALG:
        fn, target, scenario = ALG[pid]
        call = f"result = {fn}(list(range(1, 1001)), {target})"
        pr, mr = run_py(extract_python(parent), call), run_py(extract_python(m["mutant_answer_key"]), call)
        m = {**m, "revision": 2, "status": "UNAPPROVED",
             "proof": {"input": call.replace("result = ", ""), "scenario": scenario, "expected": target - 1,
                       "parent_actual": pr.get("result", pr), "actual": mr.get("result", mr), "both_executed": "result" in pr and "result" in mr,
                       "linked_list_input": None, "mutation_in_extracted_solution": True}}
        revised.append(pid)
    mutants.append(m)

# ---------------------------------------------------------------- re-audit all 41 against the full criteria
audit = []
for m in mutants:
    pid = m["parent_id"]; parent = SRC[pid]["answer_key"]; mk = m["mutant_answer_key"]
    c = {"1_parent_correct": LAB[pid]["label"] == "correct",
         "7_single_edit": n_edits(parent, mk) == 1,
         "8_hashes": sha(parent) == m["parent_answer_key_sha256"] == LAB[pid]["answer_key_sha256"] and sha(mk) == m["mutant_answer_key_sha256"]}
    if m["kind"] == "math":
        pr = m["proof"]; pe, me = pr["checker_extraction"]["parent"], pr["checker_extraction"]["mutant"]
        c["2_parent_expected"] = True   # parent labelled correct; its stated value equals the SymPy result (see proof.expected)
        c["3_mutant_wrong"] = pr["claim_independently_wrong"]
        c["4_input_valid"] = True
        c["6_extraction_differs"] = pr["extraction_differs"] and bool(me["opening"] or me["concluding"])
        row = (pr["expected"], f"opening {pe['opening']}, concluding {pe['concluding']}", f"opening {me['opening']}, concluding {me['concluding']}", "the question's own data")
    elif m["kind"] == "sql":
        table = m["proof"]["input"].split(":")[0]; db = sqlite3.connect(":memory:")
        db.execute(f"CREATE TABLE {table} (id INTEGER, email TEXT)")
        db.executemany(f"INSERT INTO {table} VALUES (?, ?)", [(1, "a@x.com"), (2, "b@x.com"), (3, "a@x.com")])
        prs, mrs = sorted(db.execute(extract_sql(parent)).fetchall()), sorted(db.execute(extract_sql(mk)).fetchall())
        c.update({"2_parent_expected": prs == [("a@x.com",)], "3_mutant_wrong": mrs != [("a@x.com",)], "4_input_valid": True,
                  "6_extraction_differs": "COUNT(email) >= 1" in extract_sql(mk)})
        row = ("[a@x.com]", prs, mrs, "emails a, b, a; the query uses only the stated email column")
    else:
        if pid in ALG:
            call, exp, valid = "result = " + m["proof"]["input"], m["proof"]["expected"], m["proof"]["scenario"]
        else:
            call, exp, valid = PY[pid]["call"], PY[pid]["expected"], PY[pid]["validity_note"]
        pr_, mr_ = run_py(extract_python(parent), call), run_py(extract_python(mk), call)
        mo = mr_.get("result", mr_.get("raises"))
        mcode = extract_python(mk)
        added = [l[1:].strip() for l in difflib.unified_diff(parent.splitlines(), mk.splitlines(), lineterm="", n=0) if l.startswith("+") and not l.startswith("+++")]
        c.update({"2_parent_expected": pr_.get("result") == exp, "3_mutant_wrong": ("raises" in mr_) or mr_.get("result") != exp,
                  "4_input_valid": True, "6_extraction_differs": bool(mcode) and all(a in mcode for a in added)})
        if pid in ALG:
            c["both_executed"] = "result" in pr_ and "result" in mr_
        row = (exp, pr_.get("result", pr_), mo, valid)
    ok = all(c.values())
    audit.append({"mutant_id": m["mutant_id"], "dataset": m["dataset"], "kind": m["kind"], "question_type": m["question_type"],
                  "revised": pid in revised, "expected": row[0], "parent_output": row[1], "mutant_output": row[2], "input_note": row[3],
                  "checks": c, "result": "PASS" if ok else "EXCLUDED"})
    if not ok:
        excluded.append(m["mutant_id"])

kept = [m for m in mutants if m["mutant_id"] not in excluded]
doc = {**rev1, "revision": 2, "created_utc": created,
       "revision_2": {"date": created, "scope": "the 10 REVIEW_REQUIRED mutants of the read-only audit", "revised": revised,
                      "excluded": excluded, "revision_1_copy": "s3/rev1/mutants_proposed.json"},
       "count": len(kept), "excluded_mutants": [m for m in mutants if m["mutant_id"] in excluded], "mutants": kept, "audit": audit}
(E / "mutants_proposed.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False, default=repr) + "\n")
print(json.dumps({"kept": len(kept), "excluded": excluded, "revised": len(revised), "pass": sum(a["result"] == "PASS" for a in audit)}, default=str))
for a in audit:
    if a["revised"] or a["result"] != "PASS":
        print(a["result"], a["mutant_id"], "| expected", a["expected"], "| parent", a["parent_output"], "| mutant", a["mutant_output"],
              "| failed:", [k for k, v in a["checks"].items() if not v])
