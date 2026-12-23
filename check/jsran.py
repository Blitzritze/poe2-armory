"""jsran.py [file.js …] [--feature 1] [--blocks]: what no check has run in the scripts of the pages, from .work/cover/js. With --blocks also the parts inside functions that did run.
Names are the ones of ledger.py."""
import argparse, hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(Path(__file__).parent))
import ledger  # noqa: E402
ap = argparse.ArgumentParser(); ap.add_argument("files", nargs="*"); ap.add_argument("--feature"); ap.add_argument("--blocks", action="store_true"); ap.add_argument("--quiet", action="store_true")
o = ap.parse_args()
rows, total, never = ledger.load(), 0, []
for f in sorted((ROOT / "_app/static").glob("*.js")):
    if o.files and f.name not in o.files: continue
    source, h = f.read_bytes().decode("utf-8"), hashlib.sha256(f.read_bytes()).hexdigest()[:12]
    units = source.encode("utf-16-le")  # offsets of the browser count UTF-16
    at = {}
    if len(units) // 2 != len(source):
        n = 0
        for i, c in enumerate(source): at[i] = n; n += 1 + (ord(c) > 0xffff)
    where = lambda i: at.get(i, i)  # noqa: E731
    seen = {}
    for c in (ROOT / ".work/cover/js").glob(f"*--{f.name}.json"):
        d = json.loads(c.read_text())
        if d["hash"] == h:
            for k, n in d["seen"].items(): seen[k] = seen.get(k, 0) + n
    ranges = [(int(a), int(b), first == "True", n) for k, n in seen.items() for a, b, first, _ in [k.split("-", 3)]]
    functions = [(a, b, n) for a, b, first, n in ranges if first]
    names, found = {}, list(ledger.SCRIPT.finditer(source))
    for m, following in zip(found, [*found[1:], None]):
        g = m.groupdict()
        name = g["f"] or g["w"] or g["c"] or g["k"] or g["l"] or (f"on {g['on'] or g['o']} {g['e']}" if g["e"] else f"on {g['ipc']} {g['i']}")
        nr = 1
        while (key := f"js static/{f.name} {name}" + (f" #{nr}" if nr > 1 else "")) in names: nr += 1
        names[key] = (m, following.start() if following else len(source), bool(g["k"]))
    for key, (m, end, constant) in names.items():
        if o.feature and rows.get(key, [""])[0] != o.feature: continue
        total += 1
        a, z = where(m.start()), where(end)
        inside = [x for x in functions if a <= x[0] < max(z, where(m.end()) + 200) and x[0] >= a]
        inside = [x for x in inside if x[0] <= where(m.end()) + 160] or inside
        ran = any(n for *_, n in functions if constant) if constant else bool(inside) and min(inside, key=lambda x: x[0])[2] > 0
        if not ran: never.append(key); print("never:", key.removeprefix("js static/"))
    if o.blocks:
        dead, called = [], [(a, b) for a, b, n in functions if n]
        for a, b, first, n in ranges:
            if n: continue
            more = [x for x in ranges if x[0] == a and x[1] == b and x[3]]
            if not more and not any(a >= c and b <= d and (c, d) != (a, b) for c, d in dead): dead.append((a, b))
        for a, b in sorted(dead):
            text = units[a * 2:b * 2].decode("utf-16-le", "replace").strip()
            if len(text) > 3: print(f"  {f.name}:{units[:a * 2].decode('utf-16-le', 'replace').count(chr(10)) + 1}  {' '.join(text.split())[:150]}")
print(f"{total} looked at, {len(never)} never")
