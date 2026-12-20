"""S2: concrete-input checks of every R2 answer: output order, mutation of the original, errors."""
import json, re, subprocess, sys, textwrap
from pathlib import Path
ROOT = Path("/Volumes/Pro/Amypo MVP"); sys.path.insert(0, str(ROOT))
from backend.app.answers.validator import extract_python, choose_entry
items = json.load(open(ROOT / "docs/e13_eval/r2.json"))["items"]
OUT = {}
QCLASS = re.compile(r"class\s+(\w+)\s*:\s*\n?\s*def __init__\(self,\s*([^)]*)\)")

HARNESS = r'''
import json, random, copy
random.seed(7)
PTR, QNAME, QFIELDS, ANS_CLASS, ENTRY, EXTRA = __cfg
class Flex:
    def __init__(self, *args, **kw):
        names = QFIELDS + [PTR]
        vals = dict(zip(names, args)); vals.update(kw)
        object.__setattr__(self, "_f", {n: vals.get(n) for n in QFIELDS})
        object.__setattr__(self, PTR, vals.get(PTR))
    def __getattr__(self, name):
        f = object.__getattribute__(self, "_f")
        if name in f: return f[name]
        if name in ("val", "value", "data") and f: return next(iter(f.values()))
        raise AttributeError(name)
    def __setattr__(self, name, value):
        if name == PTR: object.__setattr__(self, name, value)
        else: object.__getattribute__(self, "_f")[name] = value
def payload(n):
    if isinstance(n, Flex): return tuple(object.__getattribute__(n, "_f").values())
    d = {k: v for k, v in vars(n).items() if k != PTR}
    return tuple(d.values())
def build(vals):
    head = None
    for v in reversed(vals):
        if ANS_CLASS:
            cls = __ns[ANS_CLASS]
            try: node = cls(*v)
            except TypeError: node = cls(v[0])
            setattr(node, PTR, head)
        else:
            node = Flex(*v); setattr(node, PTR, head)
        head = node
    return head
def walk(h, limit=200):
    out = []
    while h is not None and len(out) < limit:
        out.append(payload(h)); h = getattr(h, PTR, None)
    return out
nf = max(1, len(QFIELDS)) if not ANS_CLASS else None
def rec(i):
    width = nf or 1
    return tuple([i] + [f"f{k}_{i}" for k in range(1, width)]) if width > 1 else (i,)
cases = [[], [1], [1, 2], [1, 2, 3, 4, 5]] + [list(range(10, 10 + random.randint(3, 40))) for _ in range(30)]
res = {"cases": 0, "wrong_output": [], "errors": [], "mutated_original": 0, "returns_new_nodes": 0}
f = __ns[ENTRY]
for c in cases:
    vals = [rec(i) for i in c]
    head = build(vals); before = walk(head); orig_ids = []
    h = head
    while h is not None: orig_ids.append(id(h)); h = getattr(h, PTR, None)
    res["cases"] += 1
    try:
        out = f(*EXTRA, head) if EXTRA else f(head)
    except Exception as e:
        res["errors"].append([len(c), type(e).__name__ + ": " + str(e)[:80]]); continue
    got = walk(out) if not isinstance(out, tuple) else ["returned a tuple: " + repr(type(out[0]).__name__)]
    exp = list(reversed(before))
    if got != exp: res["wrong_output"].append([len(c), "expected first 3 " + repr(exp[:3]), "got first 3 " + repr(got[:3])])
    if walk(head) != before: res["mutated_original"] += 1
    if out is not None and not isinstance(out, tuple) and id(out) not in orig_ids: res["returns_new_nodes"] += 1
res["wrong_output"] = res["wrong_output"][:3]; res["errors"] = res["errors"][:3]
print(json.dumps(res))
'''

for n, it in enumerate(items):
    code = extract_python(it["answer_key"])
    if code is None:
        OUT[f"[{n}] {it['id']}"] = {"extract": "no Python code that parses"}; continue
    entry = choose_entry(code, it["question"])
    ptrs = re.findall(r"\.(next\w*)\b", code)
    ptr = max(set(ptrs), key=ptrs.count) if ptrs else "next"
    m = QCLASS.search(it["question"])
    qname, qfields = (m.group(1), [p.split("=")[0].strip() for p in m.group(2).split(",") if p.strip()]) if m else (None, [])
    qfields = [f for f in qfields if f != ptr]
    ans_class = None
    for cm in re.finditer(r"^class\s+(\w+)", code, re.M):
        ans_class = cm.group(1)
    if ans_class and not re.search(rf"self\.{ptr}\b", code): ans_class = None
    used = set(re.findall(r"\b([A-Z]\w*)\(", code)) - {ans_class}
    inject = ""
    if qname and qname in used and not ans_class:
        inject = f"__ns['{qname}'] = Flex\n"
    if not qfields: qfields = ["val"]
    extra = [123] if entry and entry[0] == "reverse_viewing_records" else []
    cfg = [ptr, qname, qfields, ans_class, entry[0] if entry else None, extra]
    prog = ("import json\n__ns = {}\n__cfg = " + repr(cfg) + "\n" + HARNESS.split("f = __ns[ENTRY]")[0] +
            "\n__src = " + repr(code) + "\n" + inject +
            "try:\n    exec(compile(__src, 'answer', 'exec'), __ns)\nexcept Exception as e:\n"
            "    print(json.dumps({'load_error': type(e).__name__ + ': ' + str(e)[:120]})); raise SystemExit\n" +
            "f = __ns[ENTRY]" + HARNESS.split("f = __ns[ENTRY]")[1])
    p = subprocess.run([sys.executable, "-I", "-c", prog], capture_output=True, text=True, timeout=30)
    lines = [l for l in p.stdout.splitlines() if l.startswith("{")]
    r = json.loads(lines[-1]) if lines else {"harness_error": (p.stderr or "")[-250:]}
    r.update({"entry": entry[0] if entry else None, "ptr": ptr, "node_class": ans_class or (qname + " (from question)" if inject else "Flex (harness)"),
              "undefined_names_used": sorted(n2 for n2 in used if n2 not in (qname,) and not re.search(rf"^class\s+{n2}\b", code, re.M))})
    OUT[f"[{n}] {it['id']}"] = r
print(json.dumps(OUT, indent=0))
