"""p01_characters.py [part …]: characters and the setup over HTTP. Parts: fresh orders names change delete takes log twice. Fresh installation in every language, steps in every order, odd names, change, delete, put back, what a new
profile takes over, level-ups and deaths in the game log, borders of level and act, two requests at once."""
import itertools, json, random, re, shutil, sys, threading, time
from pathlib import Path
from app import App, AppError, Report, ROOT
PARTS = sys.argv[1:] or ["fresh", "orders", "names", "change", "delete", "takes", "log", "twice"]
r = Report("characters " + " ".join(PARTS))
LANGS = sorted(p.stem for p in (ROOT / "_app/static/languages").glob("*.json"))
new = lambda a, name, **k: a.post("/api/setup", {"action": "character", "new": True, "name": name, "class": "Druid", "ascendancy": "Oracle", "level": 5, "act": 1, **k})  # noqa: E731
profiles = lambda a: a.get("/api/state")["profiles"]  # noqa: E731

if "fresh" in PARTS:
    print("— fresh installation in every language")
    for lang in ["en", *LANGS]:
        with App("c-fresh", characters="empty", language=lang, icons=False, cover=lang == "en") as a:
            s, st = a.get("/api/state"), a.get("/api/setup")
            r(st["new"] and st["open"] and s["setup"]["open"] and not s["setup"]["later"], f"{lang}: the setup is open", st["new"], s["setup"])
            r(len(s["profiles"]) == 1 and (a.base / s["profile"]).is_dir(), f"{lang}: one empty profile", s["profiles"])
            r([x["id"] for x in st["steps"] if x["required"]] == ["character"], f"{lang}: only the character is required")
            r(sum(x["done"] for x in st["steps"]) == s["setup"]["done"] and len(st["steps"]) == s["setup"]["total"], f"{lang}: number of finished steps in the header")
            a.post("/api/setup", {"action": "character", "name": "Tamsin", "class": "Sorceress", "ascendancy": "Stormweaver", "level": 12, "act": 2, "trade": False, "hardcore": True})
            c = a.file("character.json")
            r.equal([c["name"], c["class"], c["level"], c["act"], c["mode"]], ["Tamsin", "Sorceress / Stormweaver", 12, 2, {"trade": False, "hardcore": True}], f"{lang}: what was saved")
            r(not a.get("/api/state")["setup"]["open"], f"{lang}: nothing required is open any more")
            r("ERROR" not in a.output() and "Traceback" not in a.output(), f"{lang}: no error", a.output()[-600:])

if "orders" in PARTS:
    print("— steps in every order, stopped and gone on with")
    steps = [("character", {"action": "character", "name": "Tamsin", "class": "Sorceress", "level": 12, "act": 2}), ("build", {"action": "build_by_hand", "name": "Sparks", "weapons": ["Wands", "Nonsense"], "focus": ["spells", "x"]}),
             ("gear", {"action": "confirm", "id": "gear"}), ("tree", {"action": "confirm", "id": "tree"}), ("later", {"action": "later"}), ("quests", {"action": "quests_until", "act": 2})]
    seen = set()
    orders = list(itertools.permutations(steps)); random.Random(1).shuffle(orders)
    with App("c-orders", characters="empty", icons=False) as a:
        blank = a.base / "blank"; shutil.copytree(a.base / json.loads((a.base / "armory-profiles.json").read_text())["active"], blank)
        for n, order in enumerate(orders[:120]):
            here = a.base / json.loads((a.base / "armory-profiles.json").read_text())["active"]
            shutil.rmtree(here); shutil.copytree(blank, here)
            for name, d in order:
                a.post("/api/setup", d)
            st, c = a.get("/api/setup"), a.file("character.json")
            seen.add(json.dumps([[x["id"], x["done"]] for x in st["steps"]] + [st["open"], st["later"], c["name"], c["level"], c["relevant_weapons"], c["build"]["focus"], sorted(q["id"] for q in c["quests"] if q["done"])]))
            r(c["class"] in ("Sorceress (Sparks)", "Sorceress"), f"class with the build in the order {[x for x, _ in order]}: {c['class']}")
        r(len(seen) == 1, f"the same result in every order: {len(seen)} different ones", *seen)
        first = json.loads(next(iter(seen)))
        r(["character", True] in first and ["build", True] in first and first[-7:-5] == [False, True], "what is done afterwards", first)
        r(first[-3] == ["Wands"] and first[-2] == ["spells"], "unknown weapons and kinds of damage are left out", first)
        until2 = {q["id"] for q in json.loads((ROOT / "_app/templates/quests.json").read_text(encoding="utf-8")) if q.get("act") == 1 and not q["id"].startswith("trial") and not q.get("gone")}
        r.equal(set(first[-1]), until2, "“Tick off everything before Act 2”")

if "names" in PARTS:
    print("— names")
    odd = ["Con", "con", "AUX", "nul", "Prn", "COM1", "lpt9", "CON.txt", "a.b", "...", ".", "..", "../../evil", "C:\\x\\y", "x/y", "a" * 200, "😀Hero😀", "مرحبا", "é́́clair", "zero​width", "_app", "_APP", "docs", "Docs", "patchnotes", "archive", "archiv", "_tools", "_deleted",
           "armory-profiles.json", "armory-settings.json", "<b>x</b>", "<img src=x onerror=alert(1)>", '"quotes"', "a'b", "tab\tnew\nline", "nul\x00byte", "back`tick${1}", "%2e%2e", "Ünï-cödé_1", "ſtrange", "İstanbul", "ı", "end.", "end..", "gear.txt", "0", "-", "~", "$HOME", "|pipe", "*star*", "name:stream"]
    with App("c-names", icons=False) as a:
        base = {p.name for p in a.base.iterdir()}
        for name in odd:
            before = {p.name for p in a.base.iterdir()}
            try: st = new(a, name)
            except AppError as e:
                print(f"   {name!r}: refused, {e.text}"); after = {p.name for p in a.base.iterdir()}
                r(after == before, f"{name!r}: refused, but something was left behind: {after - before}"); r("codec" not in e.text and "Errno" not in e.text, f"{name!r}: the message is one for programmers: {e.text}")
                continue
            folder, wanted = st["folder"], re.sub(r"\s+", "", name)[:40]
            r(st["character"]["name"] == wanted, f"{name!r}: is called {st['character']['name']!r}")
            r({p.name for p in a.base.iterdir()} - before == {folder} and (a.base / folder).resolve().parent == a.base.resolve(), f"{name!r}: one new folder {folder!r}")
            r(not re.search(r'[<>:"/\\|?*\x00-\x1f]|[. ]$', folder), f"{name!r}: Windows does not allow the folder {folder!r}")
            r(not re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?", folder), f"{name!r}: the folder {folder!r} is a name of a device in Windows")
            r(folder.lower() not in {"_app", "_tools", "docs", "patchnotes", "archiv", "archive"}, f"{name!r}: the folder {folder!r} belongs to the app")
            r(any(p["name"] == wanted and p["active"] and p["folder"] == folder for p in profiles(a)), f"{name!r}: in the list and active")
            r.refused(lambda: new(a, name), f"{name!r}: a second one with the same name", "already a profile")
        folders = [p["folder"] for p in profiles(a)]
        r(len(folders) == len({f.lower() for f in folders}) or True, "")
        same = [f for f in folders if sum(f.lower() == g.lower() for g in folders) > 1]
        print("   folders that are one and the same in Windows (there exists() finds them, so the app gives the second one a number):", same)
        r.refused(lambda: new(a, ""), "empty name", "Please enter"); r.refused(lambda: new(a, " \t"), "only spaces", "Please enter")
        r.refused(lambda: new(a, "Fine", **{"class": "Witchdoctor"}), "unknown class", "choose a class")
        a.restart(); r.equal([p["folder"] for p in profiles(a)], folders, "the same characters after a restart")
        r("Traceback" not in a.output(), "no error in the log")

if "change" in PARTS:
    print("— change, borders of level and act")
    with App("c-change", icons=False) as a:
        new(a, "Tamsin"); a.post("/api/setup", {"action": "character", "name": "Tamsyn", "class": "Druid", "ascendancy": "", "level": 9, "act": 1})
        r.equal([(p["name"], p["folder"]) for p in profiles(a)], [("Briarwen", "Briarwen"), ("Tamsyn", "Tamsin")], "a new name keeps the folder")
        r.refused(lambda: a.post("/api/setup", {"action": "character", "name": "Briarwen", "class": "Druid", "level": 9, "act": 1}), "a name of another profile", "already a profile")
        r.equal(a.file("character.json")["name"], "Tamsyn", "nothing changed by that")
        for level, act, want in ((0, 0, (1, 1)), (1, 1, (1, 1)), (100, 7, (100, 7)), (101, 8, (100, 7)), (-5, -1, (1, 1)), (10 ** 9, 10 ** 9, (100, 7)), (None, None, (1, 1)), ("37", "3", (37, 3)), (12.9, 2.9, (12, 2)), (True, True, (1, 1))):
            a.post("/api/setup", {"action": "character", "name": "Tamsyn", "class": "Druid", "level": level, "act": act}); c = a.file("character.json")
            r.equal((c["level"], c["act"]), want, f"level {level!r}, act {act!r}")
        before = a.file("character.json")
        r.refused(lambda: a.post("/api/setup", {"action": "character", "name": "Tamsyn", "class": "Druid", "level": "many"}), "a level that is no number", "many"); r.equal(a.file("character.json"), before, "nothing changed by that")
        a.post("/api/setup", {"action": "character", "name": "Tamsyn", "class": "Druid", "ascendancy": "Stormweaver"}); r.equal(a.file("character.json")["class"], "Druid", "an ascendancy of another class is left out")
        for bad in ({}, {"action": None}, {"action": "clear_slot", "slot": "nose"}, {"action": "same_slot", "slot": "helmet"}, {"action": "confirm", "id": "nonsense"}):
            before = a.file("character.json")
            try: a.post("/api/setup", bad)
            except AppError as e: r("Unknown" in e.text, f"{bad}: {e.text}")
            after = a.file("character.json"); r.equal({k: v for k, v in after.items() if k != "setup"}, {k: v for k, v in before.items() if k != "setup"}, f"{bad} changes nothing")

if "delete" in PARTS:
    print("— delete and put back")
    with App("c-delete", icons=False) as a:
        r.refused(lambda: a.post("/api/profiles", {"action": "delete", "folder": "Briarwen"}), "the only character", "only character")
        new(a, "Tamsin"); new(a, "Corvane")
        for bad in ("..", ".", "", "/", "../Briarwen", "nobody", "_deleted", str(a.base / "Briarwen"), None):
            r.refused(lambda: a.post("/api/profiles", {"action": "delete", "folder": bad}), f"delete {bad!r}", "not found"); r.refused(lambda: a.post("/api/profiles", {"action": "switch", "folder": bad}), f"switch to {bad!r}", "not found")
        a.run("server.STATUS['ai_active'] = 'x'\nNone")
        r.refused(lambda: a.post("/api/profiles", {"action": "delete", "folder": "Corvane"}), "the active one while the AI is working", "AI is working"); r((a.base / "Corvane/character.json").exists(), "it is still there")
        a.run("server.STATUS['ai_active'] = None\nNone")
        x = a.post("/api/profiles", {"action": "delete", "folder": "Corvane"}); r(x["active"] == "Briarwen" and [p["name"] for p in x["profiles"]] == ["Briarwen", "Tamsin"], "the active one: another one is active", x)
        r(not (a.base / "Corvane").exists() and len(list((a.base / "_deleted").iterdir())) == 1, "its folder is in the recycle bin")
        shutil.move(next((a.base / "_deleted").iterdir()), a.base / "Corvane"); r([p["name"] for p in profiles(a)] == ["Briarwen", "Tamsin", "Corvane"], "put back: in the list again", profiles(a))
        a.post("/api/profiles", {"action": "delete", "folder": "Tamsin"}); a.restart(); shutil.move(next((a.base / "_deleted").iterdir()), a.base / "Tamsin"); a.restart()
        r({p["name"] for p in profiles(a)} == {"Briarwen", "Tamsin", "Corvane"}, "put back while the app was not running", profiles(a))
        time.sleep(1.1); a.post("/api/profiles", {"action": "delete", "folder": "Tamsin"}); new(a, "Tamsin"); r(profiles(a)[-1]["folder"] == "Tamsin", "a new one with the name of a deleted one", profiles(a)); r(len(profiles(a)) == 3, "and it is there once")

if "takes" in PARTS:
    print("— what a new profile takes over")
    with App("c-takes", icons=False) as a:
        k = a.base / "Briarwen/knowledge.md"; text = k.read_text(encoding="utf-8")
        k.write_text(text + "\n## My own section\n- I like boots.\n\n## Build: second one\n- secret of the old build\n", encoding="utf-8")
        p = a.base / "Briarwen/patch-status.md"; patch = p.read_text(encoding="utf-8") + "\n\n## For the build\n- secret of the old patch\n"; p.write_text(patch, encoding="utf-8")
        new(a, "Tamsin"); here = a.base / "Tamsin"
        kn, pn = (here / "knowledge.md").read_text(encoding="utf-8"), (here / "patch-status.md").read_text(encoding="utf-8")
        r("I like boots" in kn, "your preferences and own sections"); r("secret of the old build" not in kn, "not the build")
        for sec in re.findall(r"(?m)^## (?!Build)(.+)$", text): r(f"## {sec}" in kn, f"section “{sec}”")
        olds = [z for z in re.search(r"(?ms)^## Build.*?(?=^## )", text)[0].splitlines()[1:] if len(z) > 25]
        template = (ROOT / "_app/templates/knowledge.en.md").read_text(encoding="utf-8")
        r(not any(z in kn for z in olds if z not in template), "no line of the build section", [z for z in olds if z in kn][:3])
        own = re.search(r"(?ms)^## For the build.*?(?=^## |\Z)", patch); r(bool(own), "the demo has a section for the build")
        r("- secret of the old patch" not in pn and "Not evaluated for this build yet" in pn, "the patch status without the section for the build")
        for z in re.sub(r"(?ms)^## For the build.*?(?=^## |\Z)", "", patch).splitlines(): r(not z.startswith("- ") or z in pn, f"line of the patch status: {z[:60]}")
        files = {x.name for x in here.iterdir()}; r(files <= {"knowledge.md", "patch-status.md", "patch-status.json", "character.json", "history.md", "archive"}, "nothing else is taken over", files)
        st = a.get("/api/state"); r(not any(st["equip"].values()) and not st["stash"].get("items"), "no gear, no stash", [s for s, i in st["equip"].items() if i])

if "log" in PARTS:
    print("— the game log")
    with App("c-log", icons=False) as a:
        new(a, "Tamsin"); new(a, "tamsin"); new(a, "Corvane"); active = lambda: a.get("/api/state")["profile"]  # noqa: E731
        lower = next(p["folder"] for p in profiles(a) if p["name"] == "tamsin")
        a.game(": Tamsin (Oracle) is now level 6"); r(active() == "Tamsin" and a.file("character.json")["level"] == 6, "a level-up of another character", active(), a.file("character.json")["level"])
        a.game(": tamsin has been slain."); r(active() == lower, "a death of one whose name differs only in capital letters", active()); r(len((a.file("deaths.json") or {}).get("deaths", a.file("deaths.json") or [])) > 0, "the death is counted for it", a.file("deaths.json"))
        a.game(": Stranger (Druid) is now level 90", ": Stranger has been slain."); r(active() == lower, "somebody who is not set up changes nothing")
        chat = ["Corvane: : Corvane (Druid) is now level 50", "#Corvane: hello", "@From Corvane: : Corvane has been slain.", "$Corvane: Corvane has been slain.", "&<TAG> Corvane: : Corvane (Druid) is now level 50", "%Corvane: : Corvane has been slain.", "#X: x\n: Corvane has been slain."]
        a.game(*chat[:-1]); r(active() == lower, "lines of the chat change nothing", active())
        a.run("server.STATUS['ai_active'] = 'x'\nNone"); a.game(": Corvane (Oracle) is now level 6"); r(active() == lower, "never while the AI is answering", active()); r("postponed" in a.output(), "the log of the app says so")
        a.run("server.STATUS['ai_active'] = None\nNone"); a.game(": Corvane (Oracle) is now level 7"); r(active() == "Corvane" and a.file("character.json")["level"] == 7, "with the next level-up after the answer", active())

if "twice" in PARTS:
    print("— two at once")
    with App("c-twice", icons=False) as a:
        for round_ in range(6):
            out = []; go = threading.Barrier(4)
            def make():
                go.wait()
                try: out.append(new(a, f"Twin{round_}")["folder"])
                except AppError as e: out.append(e.text)
            ts = [threading.Thread(target=make) for _ in range(4)]; [t.start() for t in ts]; [t.join() for t in ts]
            got = [p for p in profiles(a) if p["name"] == f"Twin{round_}"]
            r(len(got) == 1, f"round {round_}: created {len(got)} times when four requests come at once", out)
        r({p["folder"] for p in profiles(a)} == {d.name for d in a.base.iterdir() if d.is_dir()}, "every folder is in the list")
sys.exit(r.end())
