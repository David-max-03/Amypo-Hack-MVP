"""S2: concrete-input checks of every R1-exec answer (my own expected values; no verifier, no model)."""
import json, math, random, sqlite3, subprocess, sys, textwrap
from pathlib import Path
ROOT = Path("/Volumes/Pro/Amypo MVP"); sys.path.insert(0, str(ROOT))
from backend.app.answers.validator import extract_python, extract_sql
items = {i["id"]: i for i in json.load(open(ROOT / "docs/e13_eval/r1_exec.json"))["items"]}
OUT = {}

def run(iid, harness, timeout=20):
    """Exec the answer's own code, then the harness, in a fresh subprocess; harness prints one JSON line."""
    code = extract_python(items[iid]["answer_key"]) or ""
    prog = "import json, random, math, sys\nsys.setrecursionlimit(3000)\nrandom.seed(13)\n" + \
           "__ns = {}\ntry:\n    exec(compile(" + repr(code) + ", 'answer', 'exec'), __ns)\nexcept Exception as e:\n" + \
           "    print(json.dumps({'load_error': repr(e)})); raise SystemExit\n" + textwrap.dedent(harness)
    p = subprocess.run([sys.executable, "-I", "-c", prog], capture_output=True, text=True, timeout=timeout)
    lines = [l for l in p.stdout.strip().splitlines() if l.startswith("{")]
    OUT[iid] = json.loads(lines[-1]) if lines else {"error": (p.stderr or p.stdout)[-300:]}

SIEVE = """
def sieve(n):
    s = [False, False] + [True] * (n - 1)
    for i in range(2, int(n ** 0.5) + 1):
        if s[i]:
            for j in range(i * i, n + 1, i): s[j] = False
    return s
"""
def prime_check(iid, fn, lo, hi, as_str=False):
    run(iid, SIEVE + f"""
S = sieve({hi}); f = __ns['{fn}']; bad = []
for n in range({lo}, {hi} + 1):
    got = f({'str(n)' if as_str else 'n'})
    if got != S[n]: bad.append([n, got])
print(json.dumps({{'checked': f'{lo}..{hi}', 'wrong': bad[:5], 'n_wrong': len(bad)}}))""")

prime_check("r1-main-programming-0", "is_prime", 1, 10000)
prime_check("r1-main-programming-1", "is_prime", 1, 10000)
prime_check("r1-main-programming-2", "is_eligible", 2, 100)
prime_check("r1-main-programming-3", "is_prime", 2, 100)
prime_check("r1-main-programming-4", "is_prime", 2, 100, as_str=True)

BS = """
bad = []; trials = 0
for _ in range(400):
    arr = sorted(random.sample(range(-500, 5000), random.randint(0, 60)))
    for t in ([random.choice(arr)] if arr else []) + [random.randint(-600, 5100), 5001, -501]:
        exp = arr.index(t) if t in arr else -1
        got = CALL
        trials += 1
        if got != exp: bad.append([len(arr), t, exp, got])
print(json.dumps({'trials': trials, 'wrong': bad[:3], 'n_wrong': len(bad)}))"""
run("r1-main-algorithms-0", BS.replace("CALL", "__ns['binary_search'](arr, t)"))
run("r1-main-algorithms-1", BS.replace("CALL", "__ns['find_employee'](arr, t)"))
run("r1-main-algorithms-2", BS.replace("CALL", "__ns['binary_search'](arr, t)"))
run("r1-main-algorithms-3", BS.replace("CALL", "__ns['binary_search'](arr, t)"))
run("r1-main-algorithms-4", """
bad = []; trials = 0
for _ in range(2000):
    arr = sorted(random.choices(range(-5, 40), k=random.randint(0, 25))); t = random.randint(-6, 41)
    exp = next((i for i, v in enumerate(arr) if v > t), -1); got = __ns['find_first_temp_above'](arr, t); trials += 1
    if got != exp: bad.append([arr, t, exp, got])
print(json.dumps({'trials': trials, 'wrong': bad[:3], 'n_wrong': len(bad)}))""")

FACT = """
bad = []
for n in range(0, 21):
    try: got = __ns['factorial'](n)
    except Exception as e: got = repr(e)
    if got != math.factorial(n): bad.append([n, math.factorial(n), got])
print(json.dumps({'checked': '0..20', 'wrong': bad[:5], 'n_wrong': len(bad)}))"""
for k in range(5): run(f"r1-heldout-programming-{k}", FACT)

SORT = """
bad = []; trials = 0; returns_none = 0
cases = [[], [1], [2, 1], [5, 5, 5], [3, -1, 0, -1, 2]] + [random.choices(range(-50, 50), k=random.randint(0, 40)) for _ in range(500)]
for c in cases:
    a = list(c); r = __ns['merge_sort'](a); trials += 1
    if r is None: returns_none += 1
    res = r if r is not None else a
    if res != sorted(c): bad.append([c, res])
print(json.dumps({'trials': trials, 'wrong': bad[:3], 'n_wrong': len(bad), 'returns_none': returns_none}))"""
for k in range(5): run(f"r1-heldout-algorithms-{k}", SORT)

def stack_check(iid, cls, mn, pop_returns):
    run(iid, f"""
bad = []; trials = 0
for _ in range(300):
    s = __ns['{cls}'](); ref = []
    for _ in range(random.randint(1, 30)):
        if ref and random.random() < 0.4:
            got = s.pop(); exp = ref.pop()
            if {pop_returns} and got != exp: bad.append(['pop', exp, got])
        else:
            v = random.randint(-5, 5); s.push(v); ref.append(v)
        if ref:
            trials += 1; got = s.{mn}()
            if got != min(ref): bad.append(['min', min(ref), got])
print(json.dumps({{'trials': trials, 'wrong': bad[:3], 'n_wrong': len(bad)}}))""")
stack_check("r1-main-data_structures-0", "StockPriceTracker", "getMin", True)
stack_check("r1-main-data_structures-1", "MinStack", "get_min", False)
stack_check("r1-main-data_structures-2", "MinStack", "getMin", True)
stack_check("r1-main-data_structures-3", "MinStack", "get_min", True)
run("r1-main-data_structures-1", """
bad = []; trials = 0
for _ in range(300):
    s = __ns['MinStack'](); ref = []
    for _ in range(random.randint(1, 30)):
        if ref and random.random() < 0.4: s.pop(); ref.pop()
        else: v = random.randint(-5, 5); s.push(v); ref.append(v)
        if ref:
            trials += 1
            if s.get_earliest() != ref[0]: bad.append(['earliest', ref[0], s.get_earliest()])
            if s.get_min() != min(ref): bad.append(['min', min(ref), s.get_min()])
print(json.dumps({'trials': trials, 'wrong': bad[:3], 'n_wrong': len(bad), 'pop_returns': repr(__ns['MinStack']().__class__.pop)}))""")

QUEUE = """
bad = []; trials = 0
for _ in range(300):
    ENQ_DEQ_SETUP
    ref = []
    for _ in range(random.randint(1, 30)):
        if ref and random.random() < 0.45:
            trials += 1; got = DEQ; exp = ref.pop(0)
            if got != exp: bad.append([exp, got])
        else:
            v = random.randint(0, 99); ENQ; ref.append(v)
print(json.dumps({'trials': trials, 'wrong': bad[:3], 'n_wrong': len(bad)}))"""
run("r1-heldout-data_structures-0", QUEUE.replace("ENQ_DEQ_SETUP", "enq, deq, empty = __ns['queue_with_two_stacks']()").replace("DEQ", "deq()").replace("ENQ", "enq(v)"))
run("r1-heldout-data_structures-2", QUEUE.replace("ENQ_DEQ_SETUP", "q = __ns['QueueUsingStacks']()").replace("DEQ", "(q.peek(), q.dequeue())[1]").replace("ENQ", "q.enqueue(v)"))
run("r1-heldout-data_structures-4", QUEUE.replace("ENQ_DEQ_SETUP", "q = __ns['Queue']()").replace("DEQ", "q.dequeue()").replace("ENQ", "q.enqueue(v)"))
run("r1-heldout-data_structures-1", """
ns = __ns; ns['stack_push'].clear(); ns['stack_pop'].clear()
try:
    ns['enqueue'](1); ns['enqueue'](2); res = 'no error'
except RecursionError as e: res = 'RecursionError on the second enqueue'
print(json.dumps({'enqueue(1); enqueue(2)': res}))""")
run("r1-heldout-data_structures-3", """
f = __ns['queueUsingStacks']; out = []
for s1 in ([1, 2, 3], [4, 5, 6], [7]):
    a, b = list(s1), []; out.append([s1, f(a, b), a, b])
print(json.dumps({'calls (stack1, returned, stack1 after, stack2 after)': out}))""")
OUT["r1-main-data_structures-1 (load-time test)"] = None

# ---------------- SQL (sqlite)
def sql_rows(q, rows, table, cols="id INTEGER, email TEXT"):
    db = sqlite3.connect(":memory:"); db.execute(f"CREATE TABLE {table} ({cols})")
    db.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)
    try: return sorted(db.execute(q).fetchall(), key=str)
    except Exception as e: return repr(e)
EMAILS = [(1, "a@x.com"), (2, "b@x.com"), (3, "a@x.com"), (4, None), (5, None), (6, "c@x.com"), (7, "a@x.com"), (8, "c@x.com")]
for iid, table in [("r1-main-database-0", "library_members"), ("r1-main-database-1", "students"), ("r1-main-database-2", "customers"),
                   ("r1-main-database-3", "users"), ("r1-main-database-4", "members")]:
    q = extract_sql(items[iid]["answer_key"])
    OUT[iid] = {"query": q, "data": "emails a,b,a,NULL,NULL,c,a,c", "expected distinct duplicates": ["a@x.com", "c@x.com"],
                "got": sql_rows(q, EMAILS, table), "no duplicates case": sql_rows(q, [(1, "a@x.com"), (2, "b@x.com")], table)}
q = extract_sql(items["r1-heldout-database-1"]["answer_key"])
OUT["r1-heldout-database-1"] = {"query": q,
    "salaries 100,200,300 -> expect 200": sql_rows(q, [(1, 100), (2, 200), (3, 300)], "employees", "id INTEGER, salary INTEGER"),
    "salaries 300,300,200 -> expect 200": sql_rows(q, [(1, 300), (2, 300), (3, 200)], "employees", "id INTEGER, salary INTEGER"),
    "only one unique salary 500,500 -> question says return 500": sql_rows(q, [(1, 500), (2, 500)], "employees", "id INTEGER, salary INTEGER")}
del OUT["r1-main-data_structures-1 (load-time test)"]
print(json.dumps(OUT, indent=1, default=str))
