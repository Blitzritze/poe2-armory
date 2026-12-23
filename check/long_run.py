"""long_run.py start | drive: the long run on a copy of 1.15.0.
start: puts the copy together and starts the app. drive: two open pages, actions with a check of what they did, one line of measurements a minute."""
import hashlib, json, os, random, re, shutil, signal, subprocess, sys, time, urllib.request
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
import itemgen
L, PORT = ROOT / ".work/long", 8931
URL, APP, BASE, CLIP, LOG = f"http://127.0.0.1:{PORT}", L / "app/_app", L / "base", L / "clip", L / "Client.txt"
now = lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # noqa: E731


def start():
    if L.exists(): sys.exit(f"{L} is there already")
    for d in (APP.parent, BASE, CLIP, L / "home", L / "tmp", L / "shots"): d.mkdir(parents=True)
    subprocess.run(f"git -C '{ROOT}' archive v1.15.0 | tar x -C '{APP.parent}'", shell=True, check=True)
    for d in ("game-data", "tree-data"): shutil.copytree(ROOT / ".work/data-1.0.0c" / d, APP / d)
    shutil.copytree(ROOT / ".work/app/_app/icons", APP / "icons")
    shutil.copytree(ROOT / "tests/demo/Briarwen", BASE / "Briarwen")
    (BASE / "armory-profiles.json").write_text(json.dumps({"active": "Briarwen", "profiles": [{"folder": "Briarwen", "created": now()}]}))
    (BASE / "armory-settings.json").write_text(json.dumps({"language": "en", "path_of_building": {"on": True, "folder": str(ROOT / ".work/pob")}}))
    LOG.write_text("2026/12/18 08:00:00 1 a [INFO Client 1] [SCENE] Set Source [Azak Bog]\n")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(L / "home"), "TMPDIR": str(L / "tmp"), "LANG": "C.UTF-8", "PYTHONUTF8": "1"}  # no program of an AI is in this PATH
    p = subprocess.Popen(["nice", "-n", "10", "/usr/bin/python3", "-u", "-X", "utf8", str(Path(__file__).with_name("long_boot.py")), str(APP), str(CLIP), "--no-logger", "--no-overlay", "--no-browser", "--port", str(PORT), "--base", str(BASE), "--game-log", str(LOG)],
                         stdout=open(L / "server.log", "a"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, cwd=APP, start_new_session=True)
    (L / "server.pid").write_text(str(p.pid)); print("server", p.pid)


def get(u, timeout=90): return json.loads(urllib.request.urlopen(URL + u, timeout=timeout).read())
def token(): return urllib.request.urlopen(URL + "/", timeout=60).read().decode().split('window.TOKEN = "')[1].split('"')[0]
TOKEN = None
def post(u, d):
    try: return json.loads(urllib.request.urlopen(urllib.request.Request(URL + u, json.dumps(d).encode(), {"Content-Type": "application/json", "X-Token": TOKEN}), timeout=90).read())
    except urllib.error.HTTPError as e: raise RuntimeError(f"{u} {json.dumps(d)[:120]}: {e.code} {e.read()[:300]!r}") from None
def event(kind, **x):
    with open(L / "events.jsonl", "a") as f: f.write(json.dumps({"t": now(), "kind": kind, **x}, ensure_ascii=False) + "\n")
def log(line, client=4242):
    with open(LOG, "a", encoding="utf-8") as f: f.write(f"{datetime.now():%Y/%m/%d %H:%M:%S} {int(time.monotonic() * 1000)} cff945b9 [INFO Client {client}] {line}\n")
copies = 0
def copy(text):
    global copies
    copies += 1; tmp = CLIP / f"{copies:06}.tmp"; tmp.write_bytes(text.replace("\n", "\r\n").encode()); tmp.rename(tmp.with_suffix(".txt"))
def until(f, seconds=20, step=.3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if (r := f()): return r
        time.sleep(step)
    return None
def need(ok, what):
    if not ok: raise AssertionError(what)
def gear(): return {s: i["text"] for s, i in get("/api/state")["equip"].items()}
norm = lambda t: "\n".join(z.rstrip() for z in t.replace("\r", "").strip().split("\n"))  # noqa: E731


class Drive:
    def __init__(self):
        global TOKEN
        TOKEN = token(); self.r = random.Random(20261223); self.g = itemgen.Gen(ROOT / ".work/data-1.0.0c/game-data")
        f = L / "original.json"
        if not f.exists():
            st = get("/api/state"); f.write_text(json.dumps({"gear": {s: i["text"] for s, i in st["equip"].items()}, "level": st["char"]["level"], "act": st["char"]["act"], "tree": get("/api/tree")["status"]["current"]}))
        self.first = json.loads(f.read_text()); self.last_watch = {}; self.actions = 0
        if not any(p.get("name") == "Tamsin" for p in get("/api/profiles")["profiles"]):
            post("/api/setup", {"action": "character", "new": True, "name": "Tamsin", "class": "Sorceress", "ascendancy": "Stormweaver", "level": 12, "act": 1}); self.switch("Briarwen")
    def switch(self, to):
        post("/api/profiles", {"action": "switch", "folder": to}); need(get("/api/state")["profile"] == to, f"still not {to}")
    def level(self): return get("/api/state")["char"]["level"]
    # every action says what it did, and fails if the app does not show it
    def a_copy(self):
        n, have = self.r.randint(1, 4), {norm(d["text"]) for d in get("/api/drops")["drops"]}
        new = [self.g.item(self.r, ilvl=None, level=self.level() + 3)["text"] for _ in range(n)]
        for t in new: copy(t)
        got = until(lambda: all(norm(t) in {norm(d["text"]) for d in get("/api/drops")["drops"]} for t in new), 40)
        need(got, "a copied item is not in the loot"); return f"{n} items copied, {len(have)} before"
    def a_vendor_keep(self):
        mode = self.r.choice(["vendor", "keep"]); post(f"/api/{mode}/mode", {"on": True}); t = self.g.item(self.r, page=self.r.choice(["Rings", "Belts", "Boots_dex", "Staves", "Helmets_int"]), level=self.level())["text"]
        try:
            copy(t)
            ok = until(lambda: any(norm(d["text"]) == norm(t) and (d["vendor"] if mode == "vendor" else True) for d in get("/api/drops")["drops" if mode == "vendor" else "kept"]), 40)
            need(ok, f"not there in {mode} mode")
        finally: post(f"/api/{mode}/mode", {"on": False})
        return f"{mode} mode"
    def a_stash(self):
        post("/api/stash/mode", {"on": True}); n, a = self.r.choice(["Exalted Orb", "Regal Orb", "Chaos Orb", "Orb of Annulment", "Vaal Orb"]), self.r.randint(1, 20)
        try: copy(itemgen.currency(n, a)); need(until(lambda: get("/api/state")["stash"]["items"].get(n, {}).get("amount") == a, 20), f"{n} is not {a}")
        finally: post("/api/stash/mode", {"on": False})
        return f"stash {n} = {a}"
    def a_equip(self):
        d = [x for x in get("/api/drops")["drops"] if (x.get("comparison") or {}).get("variants") and not all(v.get("impossible") for v in x["comparison"]["variants"])]
        if not d: return "nothing to equip"
        x = self.r.choice(d); v = self.r.choice([v for v in x["comparison"]["variants"] if not v.get("impossible")])
        post("/api/drops/equip", {"id": x["id"], "slot": v["slot"], "keep_old": self.r.random() < .3}); got = gear().get(v["slot"])
        need(got and norm(got) == norm(re.sub(r"\n-+\nNote: .*", "", x["text"])), f"{v['slot']} is not the item"); return f"{x['item']['name'] if x.get('item') else '?'} equipped as {v['slot']}"
    def a_kept(self):
        k = get("/api/drops")["kept"]
        if len(k) < 6: return "few kept items"
        x = self.r.choice(k); post("/api/kept", {"id": x["id"], "action": "remove"}); need(all(y["id"] != x["id"] for y in get("/api/drops")["kept"]), "still kept"); return "kept item removed"
    def a_gear_undo(self):
        before = gear(); post("/api/gear/mode", {"on": True}); t = self.g.item(self.r, page=self.r.choice(["Rings", "Amulets", "Belts", "Gloves_str", "Boots_dex", "Helmets_dex_int", "Body_Armours_dex_int"]), level=self.level())["text"]
        try:
            copy(t); need(until(lambda: norm(t) in map(norm, gear().values()), 20), "gear mode did not wear it")
            post("/api/gear/undo", {}); after = gear()
        finally: post("/api/gear/mode", {"on": False})
        need({s: norm(x) for s, x in before.items()} == {s: norm(x) for s, x in after.items()}, f"undo is not the gear of before: {[s for s in before if norm(before[s]) != norm(after.get(s, ''))]}"); return "worn and undone"
    def a_archive(self):
        d = get("/api/drops")["drops"]
        if len(d) < 12: return "little loot"
        ids = [x["id"] for x in d[:len(d) - 5]]; post("/api/drops/archive", {"ids": ids}); need(not {x["id"] for x in get("/api/drops")["drops"]} & set(ids), "still in the loot"); return f"{len(ids)} archived"
    def a_level(self):
        n = self.level() + 1
        if n > 92: return self.a_restore()
        log(f": {'Briarwen (Druid)' if get('/api/state')['profile'] == 'Briarwen' else 'Tamsin (Sorceress)'} is now level {n}"); need(until(lambda: self.level() == n, 15), f"level {n} not taken over"); return f"level {n}"
    def a_death(self):
        me = get("/api/state")["profile"]; before = get("/api/campaign")["deaths"]["amount"]; log(f": {me} has been slain."); need(until(lambda: get("/api/campaign")["deaths"]["amount"] == before + 1, 15), "death not counted"); return f"death {before + 1}"
    def a_area(self):
        name, ident, lv = self.r.choice([("The Azak Bog", "G3_7", 38), ("Ziggurat Encampment", "G3_Town", 35), ("Jungle Ruins", "G3_2", 34), ("Felled Hideout", "HideoutFelled", 1)])
        log(f'Generating level {lv} area "{ident}" with seed {self.r.randrange(10 ** 9)}'); log(f"[SCENE] Set Source [{name}]"); need(until(lambda: get("/api/state")["game"]["place"] == name, 15), f"place is not {name}"); return name
    def a_switch(self):
        here = get("/api/state")["profile"]; to = "Tamsin" if here == "Briarwen" else "Briarwen"
        if self.r.random() < .5:
            self.switch(to); how = "in the list"
        else:
            ch = next(p for p in get("/api/profiles")["profiles"] if p["folder"] == to); n = min(99, (ch.get("level") or 1) + 1); log(f": {to} ({'Sorceress' if to == 'Tamsin' else 'Druid'}) is now level {n}")
            need(until(lambda: get("/api/state")["profile"] == to, 20), f"the log did not switch to {to}"); need(self.level() == n, f"{to} is not level {n}"); how = "by a level-up"
        if to == "Tamsin": time.sleep(20); self.a_copy(); self.switch("Briarwen"); how += " and back"
        return f"to {to} {how}"
    def a_tree(self):
        p = (get("/api/campaign").get("next_point") or {}).get("id")
        if not p: return "no next point"
        t0 = get("/api/tree")["status"]["current"]; post("/api/tree/point", {"nodes": p}); t1 = get("/api/tree")["status"]["current"]; need(p in t1["nodes"], "the point is not in the tree")
        post("/api/tree", {"kind": "current", "clicks": {"nodes": {p: []}, "attributes": {}}}); t2 = get("/api/tree")["status"]["current"]; need(t2["nodes"] == t0["nodes"], "the tree is not as before"); return f"point {p} set and taken back"
    def a_enemy(self): e = self.r.choice(["None", "Boss", "Pinnacle"]); post("/api/pob-calc", {"action": "enemy", "enemy": e}); return f"enemy {e}"
    def a_language(self): c = self.r.choice(["de", "fr", "en", "ja"]); post("/api/language", {"code": c}); need(get("/api/state")["language"] == c, "language"); return f"language {c}"
    def a_restore(self):
        """Everything as at the beginning. Then the numbers have to be the ones of the beginning as well."""
        if get("/api/state")["profile"] != "Briarwen": self.switch("Briarwen")
        for m in ("vendor", "keep", "stash"): post(f"/api/{m}/mode", {"on": False})
        post("/api/character", {"level": self.first["level"], "act": self.first["act"]}); post("/api/language", {"code": "en"}); post("/api/pob-calc", {"action": "enemy", "enemy": "None"})
        order = [s for s in ("weapon", "offhand", "weapon2", "offhand2", "helmet", "body", "amulet", "ring1", "ring2", "gloves", "boots", "belt", "flask1", "flask2", *(f"charm{i}" for i in range(1, 7)))]
        for s in gear(): post("/api/setup", {"action": "clear_slot", "slot": s})
        post("/api/gear/mode", {"on": True})
        try:
            for s in order:
                if s in self.first["gear"]: copy(self.first["gear"][s]); need(until(lambda: norm(gear().get(s, "")) == norm(self.first["gear"][s]), 20), f"{s} is not the first item")
        finally: post("/api/gear/mode", {"on": False})
        n = self.numbers(); f = L / "numbers.json"
        if n is None: return "restored, no numbers in time"
        if not f.exists(): f.write_text(json.dumps(n)); return "restored, numbers written down"
        want = json.loads(f.read_text()); need(n == want, f"numbers differ: {[(k, want.get(k), n.get(k)) for k in {*n, *want} if n.get(k) != want.get(k)][:3]}"); return "restored, the same numbers as at the beginning"
    def numbers(self, seconds=240):
        def ready(): s = get("/api/pob-calc"); return s if s.get("ok") and not s.get("checking") else None
        s = until(ready, seconds, 1); return s and {"hits": s["hits"], "skills": s["skills"]}
    def a_tour(self, page):
        """A few tabs of the tour in the overlay page. The own character stays as it is."""
        me = BASE / get("/api/state")["profile"]; files = lambda: {str(p.relative_to(me)): hashlib.sha1(p.read_bytes()).hexdigest() for p in me.rglob("*") if p.is_file()}
        time.sleep(3); before = files(); start_ = self.r.choice(["character", "campaign", "skills", "tree", "stash", "loot", "settings"])
        page.evaluate("f => introTour(f)", start_); page.wait_for_selector("dialog.intro", timeout=60000); steps = 0
        for _ in range(self.r.randint(8, 30)):
            page.wait_for_timeout(500); hit = page.query_selector("dialog.intro .intro-hit:not([hidden])") or page.query_selector("dialog.intro [data-intro=next]") or page.query_selector("dialog.intro [data-from]")
            if not hit: break
            hit.evaluate("e => e.click()"); steps += 1
        if page.query_selector("dialog.intro"): page.keyboard.press("Escape")
        page.wait_for_function("() => !document.querySelector('dialog.intro') && !sessionStorage.getItem('armory-tour')", timeout=30000); page.wait_for_timeout(1500); after = files()
        need(before == after, f"the tour changed files: {sorted(k for k in {*before, *after} if before.get(k) != after.get(k))}"); return f"tour from {start_}, {steps} clicks"


def tree_of(pid):
    out = [pid]
    try:
        for t in os.listdir(f"/proc/{pid}/task"):
            for c in open(f"/proc/{pid}/task/{t}/children").read().split(): out += tree_of(int(c))
    except OSError: pass
    return out
def pss(pid):
    try: return int(next(z for z in open(f"/proc/{pid}/smaps_rollup") if z.startswith("Pss:")).split()[1]) / 1024
    except (OSError, StopIteration): return 0
def size(folder): return sum(p.stat().st_size for p in Path(folder).rglob("*") if p.is_file()) / 1024
def timed(u): t = time.monotonic(); get(u); return round(1000 * (time.monotonic() - t))


def drive():
    from playwright.sync_api import sync_playwright
    until(lambda: _alive(), 120, 1); d = Drive(); (L / "drive.pid").write_text(str(os.getpid())); pid = int((L / "server.pid").read_text())
    srv = next(p for p in tree_of(pid) if "long_boot.py" in open(f"/proc/{p}/cmdline").read() and "nice" not in open(f"/proc/{p}/comm").read())
    head = "time minutes server_mb pob_mb threads children files_open base_kb app_kb version_ms state_ms drops_ms load1 heap1_mb nodes1 listeners1 heap2_mb nodes2 listeners2 browser_mb loot kept errors".split()
    if not (L / "samples.tsv").exists(): (L / "samples.tsv").write_text("\t".join(head) + "\n")
    began = (L / "server.pid").stat().st_mtime; stop = []; signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    with sync_playwright() as pw:
        b = pw.chromium.launch(); pages = []
        for i, (u, w, h) in enumerate(((URL + "/#character", 1280, 800), (URL + "/?overlay=1#campaign", 1000, 720)), 1):
            p = b.new_context(viewport={"width": w, "height": h}).new_page(); p.on("pageerror", lambda e, i=i: event("PAGE ERROR", page=i, text=str(e)[:600])); p.on("console", lambda m, i=i: m.type == "error" and event("console", page=i, text=m.text[:300]))
            p.goto(u); pages.append((p, p.context.new_cdp_session(p)))
            pages[-1][1].send("Performance.enable")
        next_action, minute, last_restore = time.monotonic() + 20, 0, 0.0
        while not stop:
            tick = time.monotonic()
            try:
                st = get("/api/state"); watch = {"patch": st["patch"], "game_data": {k: v for k, v in st["game_data"].items()}, "update": st["update"], "note": (st["status"].get("note") or {})}
                for k, v in watch.items():
                    if d.last_watch.get(k) != v:
                        event("watch " + k, value=v)
                        if k in ("patch", "game_data") and d.last_watch: _shot(pages, k)
                d.last_watch = watch
                m = []
                for p, c in pages:
                    if minute % 10 == 0: c.send("HeapProfiler.collectGarbage")
                    x = {y["name"]: y["value"] for y in c.send("Performance.getMetrics")["metrics"]}; m += [round(x["JSHeapUsedSize"] / 1e6, 1), int(x["Nodes"]), int(x["JSEventListeners"])]
                kids = [p for p in tree_of(srv) if p != srv]; dr = get("/api/drops"); text = (L / "server.log").read_text(errors="replace")
                row = [now(), round((time.time() - began) / 60), round(pss(srv)), round(sum(map(pss, kids))), next(z for z in open(f"/proc/{srv}/status") if z.startswith("Threads")).split()[1], len(kids), len(os.listdir(f"/proc/{srv}/fd")),
                       round(size(BASE)), round(size(APP / "path-of-building") + size(APP / "game-data") + size(APP / "icons") + size(APP / "tree-data")), timed("/api/version"), timed("/api/state"), timed("/api/drops"), os.getloadavg()[0], *m,
                       round(sum(map(pss, tree_of(os.getpid())[1:]))), len(dr["drops"]), len(dr["kept"]), len(re.findall(r"ERROR|Traceback", text))]
                with open(L / "samples.tsv", "a") as f: f.write("\t".join(map(str, row)) + "\n")
            except Exception as e:  # noqa: BLE001
                event("SAMPLE FAILED", text=f"{type(e).__name__}: {e}"[:400])
                if not _alive(): event("THE APP IS GONE"); time.sleep(20)
            minute += 1
            for p, _ in pages:
                try: p.evaluate("n => document.querySelector(`#tabs [data-tab=\"${n}\"]`)?.click()", d.r.choice("character campaign endgame skills tree stash loot advisor archive settings".split())); p.wait_for_timeout(400)
                except Exception as e: event("TAB FAILED", text=str(e)[:200])  # noqa: BLE001
            if time.monotonic() > next_action:
                d.actions += 1; name = "restore" if time.monotonic() - last_restore > 5400 else d.r.choices(*zip(*WEIGHTS))[0]
                if name == "restore": last_restore = time.monotonic()
                try: s = time.monotonic(); r = d.a_tour(pages[1][0]) if name == "tour" else getattr(d, "a_" + name)(); event("action", name=name, text=r, s=round(time.monotonic() - s, 1))
                except Exception as e: event("ACTION FAILED", name=name, text=f"{type(e).__name__}: {e}"[:700])  # noqa: BLE001
                next_action = time.monotonic() + d.r.uniform(60, 240)
            while time.monotonic() - tick < 60 and not stop: pages[0][0].wait_for_timeout(1000)
        b.close()


WEIGHTS = [("copy", 20), ("vendor_keep", 8), ("stash", 5), ("equip", 14), ("kept", 4), ("gear_undo", 8), ("archive", 5), ("level", 7), ("death", 4), ("area", 7), ("switch", 5), ("tree", 6), ("enemy", 3), ("language", 3), ("tour", 5)]
def _alive():
    try: get("/api/version", 20); return True
    except OSError: return False
def _shot(pages, k):
    try:
        p = pages[0][0]; p.evaluate("() => document.querySelector('#tabs [data-tab=settings]').click()"); p.wait_for_timeout(1500); p.screenshot(path=str(L / "shots" / f"{datetime.now():%m%d-%H%M%S}-{k}.png"), full_page=True)
    except Exception as e: event("SHOT FAILED", text=str(e)[:200])  # noqa: BLE001


{"start": start, "drive": drive}[sys.argv[1]]()
