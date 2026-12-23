"""p01_codes.py [made.json] [--plant]: export codes of characters that the real Path of Building 2 has made (pob_make.py) against what the program itself says about them:
every item with its lines, values and requirements, the gems, the passives, level and class, the numbers of the character panel."""
import collections, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import App, AppError, Report, WORK  # noqa: E402
made = json.loads(Path(next((a for a in sys.argv[1:] if not a.startswith("--")), WORK / "pobmade/a.json")).read_text(encoding="utf-8")); r = Report("codes"); kinds = collections.Counter()
SLOT = {"Weapon 1": "weapon", "Weapon 2": "offhand", "Weapon 1 Swap": "weapon2", "Weapon 2 Swap": "offhand2", "Weapon 1 Set 3": "weapon3", "Weapon 2 Set 3": "offhand3", "Helmet": "helmet", "Body Armour": "body",
        "Gloves": "gloves", "Boots": "boots", "Belt": "belt", "Amulet": "amulet", "Ring 1": "ring1", "Ring 2": "ring2", "Flask 1": "flask1", "Flask 2": "flask2", **{f"Charm {i}": f"charm{i}" for i in range(1, 7)}}
NUM = re.compile(r"\d+(?:\.\d+)?")
def shape(z): return NUM.sub("#", z).strip()
def nums(z): return [float(x) for x in NUM.findall(z)]
def rows(texts): return sorted((shape(z), nums(z)) for t in texts for z in t.split("\n") if z.strip())
def near(a, b, d): return abs(a - b) <= d + 1e-9
def differ(what, c, slot, *more): kinds[what] += 1; r(False, f"{c['seed']} {slot}: {what}", *more) if kinds[what] <= 6 else r.bad.append(what)
def check_item(c, slot, p, x):
    """p: what Path of Building says, x: what the app shows"""
    if x["problem"]: kinds["problem: " + re.sub("“.*?”", "“…”", x["problem"])[:90]] += 1; return
    i = x["item"]; own = dict(i["properties"])
    r(i["name"] == p["name"].strip() or p["rarity"] in ("MAGIC", "NORMAL"), f"{c['seed']} {slot}: name {i['name']} {p['name']}")
    r(i["rarity"].upper() == p["rarity"].replace("RELIC", "UNIQUE"), f"{c['seed']} {slot}: rarity")
    # lines
    want = rows(z["text"] for z in p["lines"] if not z.get("bonded") and not z.get("disabled") and not z["text"].startswith("Bonded:"))
    clean = lambda z: re.sub(r"(?<=[\d.])\(-?[\d.]+--?[\d.]+\)", "", z).replace(" (enchant)", "").strip()  # noqa: E731
    got = rows([clean(z) for m in i["mods"] for z in m["lines"]] + i["runes"] + [f"Grants Skill: {s}" for s in i["skills"]] + x["unread"])
    if p.get("catalyst"): kinds["with a catalyst"] += 1; want, got = [w[0] for w in want], [g[0] for g in got]
    r.n += 1
    if want != got:
        a, b = [w for w in want if w not in got], [g for g in got if g not in want]
        if sorted(w if isinstance(w, str) else w[0] for w in a) == sorted(g if isinstance(g, str) else g[0] for g in b):
            for w, g in zip(sorted(a), sorted(b)):
                raw = next((z for z in p["lines"] if shape(z["text"].split("\n")[0]) == w[0] or shape(z["text"]) == w[0]), {})
                if all(near(u, v, .011 if u % 1 or v % 1 else 0) for u, v in zip(w[1], g[1])): kinds["last decimal: " + w[0][:70]] += 1
                else: differ("another number", c, slot, w, g, raw.get("raw"), raw.get("range"))
        else: differ("other lines", c, slot, "only Path of Building:", a[:5], "only the app:", b[:5])
    for z in x["unread"]: kinds["unread: " + shape(z)[:80]] += 1
    # values
    for label, key in (("Armour", "Armour"), ("Evasion Rating", "Evasion"), ("Energy Shield", "EnergyShield"), ("Runic Ward", "Ward")):
        if (p.get("armour") or {}).get(key) is not None: r.n += 1; v = nums(own.get(label, "0"))[0]; v == p["armour"][key] or differ(f"value {label}", c, slot, v, p["armour"][key])
    if w := p.get("weapon"):
        for k in ("Physical", "Fire", "Cold", "Lightning", "Chaos"): r.n += 1; v = nums(own.get(f"{k} Damage", "")); v == (w.get(k) or []) or differ(f"damage {k}", c, slot, v, w.get(k), own)
        for label, key, d in (("Attacks per Second", "rate", .011), ("Critical Hit Chance", "crit", .0051)): r.n += 1; v = nums(own.get(label, "0"))[0]; near(v, w[key], d) or differ(label, c, slot, v, w[key])
    if f := p.get("flask") or p.get("charm"):
        text = i["text"]; m = re.search(r"Consumes (\d+) of (\d+) Charges", text); r.n += 1
        if not m or (int(m[1]), int(m[2])) != (int(f["use"] + 1e-6), int(f["charges"] + 1e-6)): differ("charges", c, slot, m and m[0], f)
        if p.get("flask"):
            a = re.search(r"Recovers (\d+) (Life|Mana) over ([\d.]+) Seconds?", text); r.n += 1
            if not a or not near(int(a[1]), f["life" if a[2] == "Life" else "mana"], .51) or not near(float(a[3]), f["duration"], .051): differ("recovery", c, slot, a and a[0], f)
        else: a = re.search(r"Lasts ([\d.]+) Seconds?", text); r.n += 1; a and near(float(a[1]), f["duration"], .051) or differ("duration", c, slot, a and a[0], f)
    # requirements, sockets, quality, corrupted
    q = i["requirements"]
    for k in ("str", "dex", "int"): r.n += 1; q.get(k, 0) == int((p.get("req") or {}).get(k) or 0) or differ("need " + k, c, slot, q, p.get("req"), p["base"])
    r.n += 4
    q.get("level", 0) == (p["level"] if p["level"] and p["level"] > 1 else 0) or differ("level", c, slot, q, p["level"], p["base"])
    i["sockets"] == p["sockets"] or differ("sockets", c, slot, i["sockets"], p["sockets"])
    (i["quality"] or 0) == (p.get("quality") or 0) or differ("quality", c, slot, i["quality"], p.get("quality"))
    ("Corrupted" in i["flags"]) == bool(p.get("corrupted")) or differ("corrupted", c, slot, i["flags"])
def check(a, c):
    try: d = a.post("/api/pob-code", {"action": "check", "code": c["code"]})
    except AppError as e: return r(False, f"{c['seed']}: {e}")
    there = {x["slot"]: x for x in d["items"]}; left = " ".join(d["infos"]); flasks = [p for s, p in c["items"].items() if s.startswith("Flask")]
    for slot, p in c["items"].items():
        s = SLOT[slot]
        if p["class"] == "Flask": s = "flask1" if p["sub"] == "Life" else "flask2"
        if p["class"] == "Flask" and len({f["sub"] for f in flasks}) < len(flasks) and slot == "Flask 2": r(p["name"] in left, f"{c['seed']} {slot}: second flask of the same kind is not mentioned: {left}"); continue
        if r(s in there, f"{c['seed']} {slot}: missing: {p['name']} ({p['base']}); {left}"): check_item(c, slot, p, there.pop(s))
    r(not there, f"{c['seed']}: items nobody has: {list(there)}")
    # gems: the first active one of an enabled group has the supports
    want, off = {}, set()
    for g in c["skills"]:
        if g.get("source"): continue
        act = [m for m in g["gems"] if not m["support"] and m["enabled"] and g["enabled"]]; sup = [m["name"] for m in g["gems"] if m["support"] and m["enabled"] and g["enabled"]]
        off |= {m["name"] for m in g["gems"] if not (m["enabled"] and g["enabled"])}
        for n, m in enumerate(act): want.setdefault(m["name"], (m["level"] + (m["corrupt"] or 0), m["quality"], list(dict.fromkeys(sup)) if not n else []))
    got = {s["name"]: (s["level"], s["quality"], list(dict.fromkeys(s["supports"]))) for s in d["skills"]}
    r.equal({k: list(v) for k, v in got.items()}, {k: list(v) for k, v in want.items()}, f"{c['seed']} gems")
    r(all(n in left for n in list(off)[:3]) or len(off) > 12, f"{c['seed']}: gems that are switched off are not mentioned: {off}; {left}")
    # who
    r.equal([d["who"]["level"], d["who"]["class"], d["who"]["ascendancy"] or "None"], [c["level"], c["class"], c["ascendancy"]], f"{c['seed']} who")
    v = {x["key"]: x["value"] for x in d["values"]["rows"]}; s = c["stats"]
    r.equal([v[k] for k in ("str", "dex", "int", "life", "es", "mana", "spirit")], [int(s[k] + .5) for k in ("Str", "Dex", "Int", "Life", "EnergyShield", "Mana", "Spirit")], f"{c['seed']} panel")
    r.equal([v[k] for k in ("fire", "cold", "lightning", "chaos")], [int(s[k + "Resist"] + s.get(k + "ResistOverCap", 0)) for k in ("Fire", "Cold", "Lightning", "Chaos")], f"{c['seed']} resistances")
    # passives, from the import: the preview only has their number
    a.post("/api/pob-code", {"action": "import", "code": c["code"], "parts": {"passives": True}}); t = a.file("passive-tree.json")["current"]
    start = {k for k, n in c["nodes"].items() if n["type"] in ("ClassStart", "AscendClassStart")}
    want = {k: {0: "main", 1: "set1", 2: "set2"}[n["mode"]] for k, n in c["nodes"].items() if k not in start}
    rewards = {k: want.pop(k) for k in list(want) if not c["nodes"][k].get("linked")}; r.equal(len(d["quests"]), len(rewards), f"{c['seed']} passives without a connection are rewards of quests")
    free = {k for k in t["nodes"] if k not in want}; r(not free and all(t["nodes"].get(k) == w for k, w in want.items()), f"{c['seed']} passives", {k: (w, t['nodes'].get(k)) for k, w in want.items() if t['nodes'].get(k) != w}, free)
    short = {"Strength": "str", "Dexterity": "dex", "Intelligence": "int"}
    r.equal({k: v for k, v in sorted(t["attributes"].items()) if k in want}, {k: short[v] for k, v in sorted(c["attributes"].items()) if v in short and k in want}, f"{c['seed']} attributes")
if "--plant" in sys.argv:  # one mistake of every kind in what Path of Building is supposed to have said: everything has to be found
    c = made[0]; done = 0
    for p in c["items"].values():
        for z in p["lines"][:1]: z["text"] = NUM.sub(lambda m: str(int(float(m[0])) + 1), z["text"], count=1)
        if p.get("armour"): p["armour"]["Armour"] = (p["armour"].get("Armour") or 0) + 1
        if p.get("weapon"): p["weapon"]["crit"] += .02; p["weapon"]["Fire"] = [1, 2]
        if p.get("charm"): p["charm"]["duration"] += .1; p["charm"]["use"] += 1
        p["level"] += 1; p["sockets"] += 1; p["req"]["str"] = (p["req"].get("str") or 0) + 1
    c["skills"][0]["gems"][0]["level"] += 1; c["level"] += 1; c["stats"]["Life"] += 1; c["stats"]["FireResist"] += 1; k = next(k for k, n in c["nodes"].items() if n["type"] == "Normal"); c["nodes"][k]["mode"] = 2; made = made[:1]
with App("codes-" + Path(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "a").stem) as a:
    for c in made: check(a, c)
for k, n in kinds.most_common(60): print(f"{n:5}  {k}")
sys.exit(r.end())
