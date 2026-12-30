"""The introduction: who gets the tour, what is explained when it is switched on, and the examples of the messages. Run: python -m unittest discover tests"""
import http.client
import json
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app"), str(ROOT / "tests")]
sys.dont_write_bytecode = True
import ai  # noqa: E402
import ai_accounts  # noqa: E402
import introduction  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402
from test_page import STATIC, Page  # noqa: E402

ALWAYS = [f for f in introduction.FEATURES if f not in introduction.OFF_AT_FIRST]


CODE_OF_THE_TOUR = (STATIC / "intro.js").read_text(encoding="utf-8")


class Tree(HTMLParser):
    """The elements of a page with what is around them, for the simple selectors of the tour."""
    EMPTY = ("input", "img", "br", "hr", "meta", "link", "path", "circle", "rect", "source")

    def __init__(self, page):
        super().__init__()
        self.all, self.open = [], []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        e = Element(tag, dict(attrs), self.open[-1] if self.open else None)
        self.all.append(e)
        if tag not in self.EMPTY:
            self.open.append(e)

    def handle_startendtag(self, tag, attrs):
        self.all.append(Element(tag, dict(attrs), self.open[-1] if self.open else None))

    def handle_endtag(self, tag):
        while self.open and self.open.pop().tag != tag:
            pass


class Element:
    def __init__(self, tag, attributes, parent):
        self.tag, self.attributes, self.parent = tag, attributes, parent
        self.id, self.classes = attributes.get("id") or "", (attributes.get("class") or "").split()
        self.tab = self.id[4:] if tag == "section" and self.id.startswith("tab-") else parent.tab if parent else ""

    def up(self):
        return [] if self.parent is None else [self.parent, *self.parent.up()]

    def fits(self, selector):
        """The last part of the selector is enough: “#a > .b” is .b."""
        last = re.split(r"[ >,]+", selector)[-1]
        if last.isalpha():
            return self.tag == last and self.parent.fits(selector.split(" > ")[0])
        if last.startswith("#"):
            return self.id == last[1:]
        if m := re.fullmatch(r'\[([\w-]+)="([\w-]+)"\]', last):
            return self.attributes.get(m[1]) == m[2]
        return last.startswith(".") and last[1:] in self.classes


class Profile(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base)
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.base / "A")
        (self.base / "armory-profiles.json").write_text(json.dumps({"active": "A", "profiles": [{"folder": "A", "created": ""}]}), encoding="utf-8")
        self.ai = "Claude Code is not installed."
        overlay = {**server.OVERLAY, "at": None, "room": (), "shows": ()}
        for p in (mock.patch.object(server, "BASE", self.base), mock.patch.object(server, "C", server.Paths(self.base / "A")), mock.patch.object(server, "APP_DIR", self.base / "_app"),
                  mock.patch.object(ai, "settings_file", lambda: self.base / "armory-settings.json"), mock.patch.object(ai_accounts, "missing", lambda a, fresh=False: self.ai),
                  mock.patch.dict(server.OVERLAY, overlay), mock.patch.dict(server.EXAMPLE), mock.patch.dict(server.STATUS), mock.patch.object(server, "dictionary", lambda: None),
                  mock.patch.dict(server._EXAMPLE, of=None, paths=None, tracker_until=0), mock.patch.object(server, "EXAMPLE_DIR", self.base / "example"),
                  *(mock.patch.object(x, "OFFLINE", True) for x in (server, server.tree, server.images))):  # otherwise the passive tree and the pages of skills are loaded, and into the folder of the app
            p.start()
            self.addCleanup(p.stop)


class Introduction(Profile):
    def char(self, **kw):
        server.write_json(server.C.character, {**server.read_char(), **kw})

    def shown(self):
        d = server.introduction_shown()
        return d["tour"], d["new"]

    def settings(self, **kw):
        ai._write({**ai._read(), **kw})

    def test_a_new_player_gets_the_tour_after_the_setup(self):
        self.char(name="", **{"class": ""})
        server.begin_introduction()
        self.assertEqual(self.shown(), (False, []), "the character is not there yet")
        server.begin_introduction()  # the app was closed in the middle of the setup
        self.settings(path_of_building={"on": True})
        self.char(name="Test", **{"class": "Druid"})
        self.assertEqual(self.shown(), (True, []), "a feature from the setup is part of the tour")
        server.introduction_action({"seen": ["pob"], "tour": True})
        self.assertEqual(self.shown(), (False, []))
        self.assertEqual(ai._read()["path_of_building"], {"on": True}, "the other settings stay")

    def test_after_an_update_only_what_was_never_switched_on_is_new(self):
        self.settings(log_quests=True)
        (self.base / "_app" / "overlay").mkdir(parents=True)
        (self.base / "_app" / "overlay" / "settings.json").write_text('{"room": true}', encoding="utf-8")
        server.begin_introduction()
        self.assertEqual(set(ai._read()["introduction"]["seen"]), {*ALWAYS, "log_quests", "room"})
        server.STATUS["vendor_mode"] = True
        self.assertEqual(self.shown(), (False, []))
        self.settings(log_tree=True)
        self.ai = None
        self.assertEqual(self.shown(), (False, ["ai", "log_tree"]))
        server.introduction_action({"seen": ["ai", "log_tree"]})
        self.ai = "Not signed in to Claude."
        self.assertEqual(self.shown(), (False, []))
        self.ai = None
        self.assertEqual(self.shown(), (False, []), "signed in again is not new")

    def test_the_hints_can_be_switched_off(self):
        server.begin_introduction()
        self.settings(log_tree=True)
        server.introduction_action({"hints": False})
        self.assertEqual(self.shown(), (False, []))
        server.introduction_action({"seen": ["pob"]})
        self.assertFalse(server.introduction_shown()["hints"], "something else was shown in the meantime")
        server.introduction_action({"hints": True})
        self.assertEqual(self.shown(), (False, ["log_tree"]))

    def test_the_tour_from_the_settings_begins_from_the_start(self):
        server.begin_introduction()
        server.introduction_action({"seen": ["log_quests", "nonsense"], "tour": True})
        self.assertEqual(ai._read()["introduction"]["seen"], ["log_quests"])
        server.STATUS["gem_mode"] = True
        self.assertEqual(self.shown(), (False, ["gem"]))

    def test_the_gear_mode_of_the_setup_is_not_a_feature(self):
        server.begin_introduction()
        server.introduction_action({"seen": [], "tour": True})
        for setup, new in ((True, []), (False, ["gear"])):
            server.STATUS.update(gear_mode=True, _gear_setup=setup)
            self.assertEqual(self.shown(), (False, new))

    def test_damaged_settings(self):
        for x in ("text", {"seen": None}, {"tour": 3, "seen": "ai"}, None):
            self.settings(introduction=x)
            server.introduction_shown()
            server.introduction_action({"seen": "ai"})
            self.assertEqual(ai._read()["introduction"]["seen"], introduction.after(x if isinstance(x, dict) else {}, {"seen": []})["seen"])

    def test_the_place_at_which_the_tour_was_stopped(self):
        server.begin_introduction()
        self.assertEqual(server.introduction_shown()["place"], "")
        for d, place in (({"seen": [], "tour": True, "place": "campaign"}, "campaign"), ({"hints": False}, "campaign"), ({"seen": ["ai"]}, "campaign"), ({"place": ""}, ""), ({"place": "x" * 90}, "x" * 20)):
            self.assertEqual(server.introduction_action(d)["place"], place, d)
        self.assertEqual(ai._read()["introduction"]["seen"], ["ai"])

    def test_the_window_after_creating_a_character_comes_once(self):
        """Also for somebody who already plays with the app, but only with the next character and not after an update."""
        for known in (False, True):
            self.settings(introduction=introduction.first(known, set()))
            self.assertEqual((self.shown()[0], server.introduction_shown()["offer"]), (not known, True))
            server.introduction_action({"seen": ["ai"], "hints": True})
            self.assertTrue(server.introduction_shown()["offer"], "nobody has answered yet")
            server.introduction_action({"seen": [], "tour": True})
            for d in ({"hints": False}, {"place": "loot"}):
                server.introduction_action(d)
                self.assertEqual((self.shown()[0], server.introduction_shown()["offer"]), (False, False))

    # --- Examples of the messages ---

    def overlay(self, *shows, ago=0):
        server.OVERLAY.update(at=time.monotonic() - ago, shows=shows)
        return server.introduction_shown()["examples"]

    def test_only_messages_that_can_appear(self):
        everything = ("messages", "card", "tracker", "answers")
        self.assertEqual(server.introduction_shown()["examples"], [], "without the overlay nothing appears on top of the game")
        self.char(quests=[])
        self.assertEqual(self.overlay(*everything), ["level", "card", "kept", "ai", "tracker"], "they are about the example character")
        self.assertEqual(self.overlay("messages"), ["level", "kept"], "the others are switched off")
        self.assertEqual(self.overlay(*everything, ago=30), [], "the overlay is gone")
        self.assertEqual(self.overlay(""), [], "an overlay from before this version")

    def test_the_examples_have_the_texts_of_the_real_messages(self):
        self.char(level=12)
        with mock.patch.object(server.threading, "Thread"):
            for kind, id_ in (("level", 1), ("kept", 2), ("ai", 3)):
                server.introduction_action({"example": kind})
                self.assertEqual((server.EXAMPLE["kind"], server.EXAMPLE["id"]), (kind, id_))
                if kind == "level":
                    title, text = server.EXAMPLE["title"], server.EXAMPLE["text"]
                    self.assertEqual(server.read_char()["level"], 12, "it is only an example")
                    with server.as_character(server.example_character()):
                        server.level_reached(41, True)
                    self.assertEqual((server.STATUS["note"]["title"], server.STATUS["note"]["text"]), (title, text))
        with self.assertRaises(RuntimeError):
            server.introduction_action({"example": "nonsense"})


class ExampleCharacter(Profile):
    """What the tour shows. It must have something to see everywhere, and must never touch the character of the user."""
    def setUp(self):
        super().setUp()
        server.write_json(server.C.character, {"name": "Test", "class": "Druid", "level": 1, "act": 1, "quests": []})
        for name in ("drops.txt", "kept.json", "stash.json", "skills.json", "goals.json", "maps.json"):
            (self.base / "A" / name).unlink(missing_ok=True)
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        self.port = web.server_address[1]
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        for p in (mock.patch.dict(server.STATUS, port=self.port), mock.patch.object(server, "TOKEN", "token")):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, path, data=None, example=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(c.close)
        headers = {"X-Token": "token", "Content-Type": "application/json", **({"X-Example": "1"} if example else {})}
        c.request("GET" if data is None else "POST", path, None if data is None else json.dumps(data), headers)
        return json.loads(c.getresponse().read())

    def files(self):
        return {p.relative_to(self.base).as_posix(): p.read_bytes() for folder in (self.base / "A", self.base / "_app") for p in folder.rglob("*") if p.is_file()}

    def test_it_is_where_the_tour_says(self):
        """Whoever plays while the tour is open saw the quests of the place marked where their own character was."""
        with mock.patch.dict(server.STATUS, area="Jungle Ruins"):
            self.assertEqual([self.ask("/api/state", example=x)["status"]["area"] for x in (True, False)], [server.introduction.AREA, "Jungle Ruins"])

    PAGES = ("/api/state", "/api/drops", "/api/craft", "/api/campaign", "/api/tracker", "/api/endgame", "/api/notes", "/api/archive", "/api/skills", "/api/tree",
             "/api/pob-calc", "/api/pob-calc/tree", "/api/pob-calc/skills", "/api/pob-calc/wanted")

    def test_a_click_belongs_to_the_character_on_the_page(self):
        """The game log, the overlay or another window changes the character: a click in the next two seconds went into the tree of the other one."""
        shutil.copytree(self.base / "A", self.base / "Übung 2")
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(c.close)

        def send(path, data, seen):
            c.request("POST", path, json.dumps(data), {"X-Token": "token", "Content-Type": "application/json", **({"X-Character": quote(seen)} if seen else {})})
            r = c.getresponse()
            return r.status, json.loads(r.read())
        goals = lambda: [len(json.loads((self.base / f / "goals.json").read_text(encoding="utf-8"))["goals"]) if (self.base / f / "goals.json").exists() else 0 for f in ("A", "Übung 2")]  # noqa: E731
        before, new = goals(), {"action": "new", "text": "Something"}
        self.assertEqual(send("/api/goals", new, "A")[0], 200)
        with mock.patch.object(server, "C", server.Paths(self.base / "Übung 2")):
            status, answer = send("/api/goals", new, "A")
            self.assertEqual((status, answer["error"]), (409, "Another character is active by now, so nothing was changed."))
            self.assertEqual(goals(), [before[0] + 1, before[1]])
            self.assertEqual((send("/api/goals", new, "Übung 2")[0], send("/api/goals", new, None)[0]), (200, 200), "also with other letters, and for a page from before the update")
            self.assertEqual(goals(), [before[0] + 1, before[1] + 2])
            self.assertNotEqual(send("/api/profiles", {"action": "?"}, "A")[0], 409, "choosing another character always works")

    def test_your_own_character_stays_as_it_is(self):
        self.ask("/api/state", example=False)
        before = self.files()
        for path in self.PAGES:
            self.assertNotIn("error", self.ask(path), path)
        example, own = self.ask("/api/state"), self.ask("/api/state", example=False)
        self.assertEqual((example["char"]["name"], own["char"]["name"]), (introduction.NAME, "Test"))
        self.assertEqual([p["name"] for p in example["profiles"]], [introduction.NAME], "your own are not in the example")
        self.assertEqual(self.ask("/api/drops", example=False)["drops"], [])
        self.assertEqual(self.files(), before)

    def test_nothing_can_be_changed_in_the_example(self):
        before = self.files()
        for path, d in (("/api/character", {"level": 50}), ("/api/drops/action", {"action": "equip"}), ("/api/profiles", {"new": "X"}), ("/api/stash", {}), ("/api/ai/question", {"question": "x"}), ("/api/settings", {})):
            self.assertIn("example", self.ask(path, d)["error"], path)
        self.assertEqual(self.files(), before)
        self.assertNotIn("error", self.ask("/api/introduction", {"place": "loot"}), "only where the tour was stopped is stored")

    def test_the_example_knows_every_patch(self):
        """It has never evaluated any, so every file with patch notes was listed as new."""
        notes = self.base / "patchnotes"
        notes.mkdir()
        (notes / "1.0.0b.md").write_text("Notes", encoding="utf-8")
        web = {"found": [("1.0.0c", 5), ("1.0.1", 0)], "live": {"1.0.1": time.time() + 3600}, "time": "2026-12-23 09:05:00"}
        with mock.patch.object(server, "PATCH_DIR", notes), mock.patch.dict(server.STATUS, patch_web=web):
            example, own = (self.ask("/api/state", example=x)["patch"] for x in (True, False))
        self.assertEqual((example["status"], example["latest"], example["new"], example["coming"]["name"]), ("1.0.0c Hotfix 5", "1.0.0c Hotfix 5", [], "1.0.1"))
        self.assertIn("1.0.0b.md", [n["name"] for n in own["new"]])

    def test_there_is_something_to_see_everywhere(self):
        """The page skips nothing in the tour, so every part needs content."""
        z, drops, campaign_ = (self.ask(p) for p in ("/api/state", "/api/drops", "/api/campaign"))
        self.assertEqual({k for k in poeitem.WORN_SLOTS if not z["equip"].get(k)} & {"weapon", "helmet", "body", "gloves", "boots", "belt", "amulet", "ring1", "ring2"}, set())
        self.assertGreaterEqual(len(drops["kept"]), 3)
        self.assertTrue(campaign_["steps"])
        maps, notes, skills = self.ask("/api/endgame"), self.ask("/api/notes"), self.ask("/api/skills")
        self.assertTrue(maps["checklist"] and maps["maps"]["current"] and maps["maps"]["runs"], maps)
        self.assertTrue(notes["goals"])
        self.assertEqual(len(re.findall("^## ", notes["ai"], re.M)), len(introduction.ANSWERS))
        self.assertGreater(sum(bool(s["supports"]) for s in skills["groups"]), 3)
        quests = [q for q in z["char"]["quests"] if q["act"] == z["char"]["act"]]
        self.assertTrue(any(q["done"] for q in quests) and any(not q["done"] and q.get("area") == introduction.AREA for q in quests))
        self.assertTrue(any(q.get("guide") for q in quests), "the star of the guide")

    def test_the_loot(self):
        """The newest item has what the tour explains: modifiers that could not be better at this level, and one that could."""
        boots, waystone, ring = (d for d in sorted(self.ask("/api/drops")["drops"], key=lambda d: bool(d["waystone"]) + 2 * (d["item"]["name"] == introduction.RING)))
        self.assertEqual((ring["item"]["name"], ring["verdict"], [v["slot"] for v in ring["comparison"]["variants"]]), (introduction.RING, "Equip", ["ring1", "ring2"]))
        self.assertEqual(boots["vendor"], True)
        self.assertGreater(boots["item"]["requirements"]["dex"], self.ask("/api/state")["char"]["sync"]["dex"], "the character cannot wear them")
        self.assertEqual(waystone["waystone"]["verdict"], "dangerous")
        self.assertEqual(self.ask("/api/drops")["drops"][-1]["item"]["name"], introduction.RING, "the newest one is at the top")

    def test_the_numbers_of_path_of_building(self):
        """They are recorded, nothing is calculated, also if you use Path of Building 2. tools/example.py has to run again if the example changes."""
        p = mock.patch.object(server, "pob_asked", side_effect=AssertionError("it is calculated"))
        p.start()
        self.addCleanup(p.stop)
        for path in ("/api/pob-calc", "/api/pob-calc/tree", "/api/pob-calc/skills", "/api/pob-calc/wanted"):
            d = self.ask(path)
            note = d.get("pob", d)
            self.assertEqual((note["ok"], note["problems"], note["checking"], d.get("pending", 0)), (True, [], False, 0), path)
        self.assertTrue(self.ask("/api/pob-calc/wanted")["slots"])
        self.assertTrue(self.ask("/api/pob-calc/tree")["near"])
        numbers = introduction.numbers("items")
        for d in self.ask("/api/drops")["drops"]:
            if not d["waystone"]:
                self.assertEqual(numbers[d["item"]["name"]], {v["slot"]: v["pob"] for v in d["comparison"]["variants"]}, d["item"]["name"])
        skills = {s["name"] for s in json.loads((introduction.EXAMPLE / "skills.json").read_text(encoding="utf-8"))["skills"]}
        self.assertLessEqual({s["name"] for s in introduction.numbers("pob_wanted")["skills"]}, skills)

    def test_the_page_can_read_the_recorded_numbers(self):
        """They are written down once and not made anew with the app. After a change of their form the tour had no numbers for the skills."""
        skills = introduction.numbers("pob_supports")["skills"]
        shown = Page.run_page(self, "pob-more.js", ["pobTotal", "pobBetter"], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), esc = x => x, G = esc, percentSpan = x => `+${x}%`, pobSide = () => [];
            return pobBetter(given.filter(o => o.effect)).replace(/<[^>]+>/g, '');""", *([{k: o[k] for k in ("name", "effect", "replaces", "guide")} for o in s["others"]] for s in skills.values()))
        self.assertEqual([sum(bool(o["effect"]) for o in s["others"]) for s in skills.values()], [t.count(" · ") + 1 if t else 0 for t in shown])
        self.assertTrue(any("(instead of " in t for t in shown), "one takes the place of another")

    def test_it_has_always_just_played(self):
        now = datetime(2027, 3, 5, 9, 30)
        folder = introduction.build(self.base / "later", now)
        texts = {p.name: p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()}
        self.assertEqual([n for n, t in texts.items() if "2026-12-" in t], [])
        times = sorted(x for t in texts.values() for x in re.findall(r"\b2027-\d\d-\d\d \d\d:\d\d", t))
        self.assertLessEqual(times[-1], now.strftime("%Y-%m-%d %H:%M"), "nothing is in the future")
        self.assertGreaterEqual(times[-1], "2027-03-05 09:00")
        self.assertEqual([p.name for p in (folder / "archive").iterdir()], ["2027-03-04_app.txt"])

    def test_every_language(self):
        """What is written about the example is translated, also the lines of the history, which are in the words of the app."""
        prose = [t for t, _ in introduction.GOALS] + [x for row in introduction.CHECKLIST for x in row] + [x for _, row in introduction.SEARCHES for x in row] + [introduction.QUESTION, *introduction.KEPT.values(), *introduction.BUILD]
        prose += [t for _, texts, _, _ in introduction.ANSWERS for t in texts] + [t for _, t in introduction.HISTORY]
        for file in sorted((STATIC / "languages").glob("*.json")):
            with mock.patch.object(server.translation, "code", lambda key=file.stem: key):
                folder = introduction.build(self.base / file.stem)
                texts = "\n".join(json.dumps(json.loads(p.read_text(encoding="utf-8")), ensure_ascii=False) if p.suffix == ".json" else p.read_text(encoding="utf-8") for p in folder.glob("*.*"))
                self.assertEqual([t for t in prose if t in texts], [], file.stem)
                self.assertIn("**Equip**", (folder / "ai-history.md").read_text(encoding="utf-8"), "the app reads this word")

    def test_only_the_loopback_page_of_the_tour_gets_it(self):
        self.assertEqual(self.ask("/api/tracker", example=False)["example"], False)
        self.ask("/api/introduction", {"example": "tracker"})
        shown = self.ask("/api/tracker", example=False)
        self.assertEqual((shown["example"], bool(shown["here"])), (True, True), "the overlay asks without knowing about the tour")
        with mock.patch.dict(server._EXAMPLE, tracker_until=0):
            self.assertEqual(self.ask("/api/tracker", example=False)["example"], False)

    def test_the_ring_of_the_example_can_have_its_modifiers(self):
        """The second ring had item level 20 with “of the Drake”, +(16-20)% to Fire Resistance, which needs 24."""
        for f in (introduction.EXAMPLE / "gear.txt", ROOT / "tests" / "demo" / "Briarwen" / "gear.txt"):
            ring = f.read_text(encoding="utf-8").split("ring2:")[1].split("gloves:")[0]
            self.assertIn("of the Drake", ring)
            self.assertGreaterEqual(poeitem.parse(ring.strip())["ilvl"], 24, f.parent.name)

    def test_the_example_card_fits_the_real_one(self):
        item = poeitem.parse("Item Class: Rings\nRarity: Rare\nTest Loop\nSapphire Ring\n--------\nRequires: Level 20\n--------\nItem Level: 40\n--------\n+35 to maximum Life\n+25% to Cold Resistance\n")
        with mock.patch.dict(server.CARD):
            server.show_card(item)
            real = server.CARD["content"]
        card = self.ask("/api/card?example=1", example=False)
        self.assertLessEqual(set(real), set(card))
        self.assertEqual((card["name"], card["example"], len(card["variants"])), (introduction.RING, True, 2))
        self.assertNotIn("Test Loop", json.dumps(self.ask("/api/card?example=1", example=False)))


class Steps(Page):
    """The whole script runs, with a page that only knows which tab is open."""
    CODE = r"""
        const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), log = [], listeners = {};
        let open = given.open || 'character';
        globalThis.keyShown = k => k;
        const TOUR = given.tour ? { from: '' } : null;
        const element = q => ({ textContent: q, outerHTML: '', nextElementSibling: { outerHTML: '' }, closest: () => null, classList: { contains: c => (c === 'active' ? q === '#tab-' + open : false) }, click: () => { open = q.match(/data-tab="(\w+)"/)[1]; log.push('click ' + open); } });
        const window = {}, document = { documentElement: { classList: { contains: () => !!given.overlay } }, hasFocus: () => given.focus !== false, querySelector: () => given.dialog || null, addEventListener: () => {},
            createElement: () => ({ addEventListener: () => {}, setAttribute: () => {}, showModal: () => {}, remove: () => {} }), body: { append: () => {} } };
        const api = async (path, d) => { if (path === '/api/loading') return { parts: [], running: false }; log.push(d || path); return INTRO.state; };
        const page = new Function('L', '$', '$$', 'window', 'document', 'S', 'esc', 'api', 'given', 'TOUR', code + `
            INTRO.state = { active: [], new: [], examples: [], ...given.state };
            return { INTRO, INTRO_STEPS, INTRO_TABS, INTRO_FEATURES, INTRO_MESSAGES, tourSteps, withTabs, featureSteps, introNew, introTabOf, introChapters, introNextTab, introIsClick, introClickOf };`)
            (L, q => (q === '[data-intro-hints]' ? null : element(q)), () => [], window, document, { game: { log: true }, char: { name: 'Briarwen' } }, x => x, api, given, TOUR);
        const { INTRO, INTRO_STEPS, INTRO_TABS, INTRO_FEATURES, INTRO_MESSAGES, tourSteps, withTabs, featureSteps, introNew, introTabOf, introChapters, introNextTab, introIsClick, introClickOf } = page;
    """
    ALL = {"active": ["ai", "pob", "log_tree", "log_quests", "overlay", "room", "endgame"], "examples": ["level", "card", "kept", "ai", "tracker"]}

    def steps(self, what, *cases):
        return self.run_page("intro.js", [], f"{self.CODE}{what}", *cases)

    def function(self, name):
        """The code of a function or a constant, for the scenarios that replace the rest."""
        return re.search(rf"^(?:function {name}\(.*?^\}}|const {name} = [^\n]*)", CODE_OF_THE_TOUR, re.M | re.S)[0]

    def test_the_tour_goes_through_every_tab(self):
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        tabs = set(re.findall(r'<section id="tab-(\w+)"', page))
        for state in ({}, self.ALL):
            chapters, steps, texts = self.steps("INTRO.steps = tourSteps(); return [introChapters(), INTRO.steps, Object.keys(INTRO_TABS)];", {"state": state, "tour": True})[0]
            self.assertEqual(chapters[-1], "", "what is outside of the tabs comes last")
            self.assertEqual((set(chapters[:-1]), len(chapters)), (tabs, len(tabs) + 1), "every tab, and none of them twice")
            self.assertEqual(set(texts), tabs)
            self.assertEqual(len(steps), len(set(steps)))

    def test_every_part_of_every_tab_is_shown(self):
        """Something new in a tab needs a step. A step counts for the window it lights up, for what is in it and for what is around it."""
        lit = re.findall(r"(introWindow\()?'([#.\[][^']+)'", " ".join(re.findall(r"target: \[(.*?)\](?:, title|, open)", CODE_OF_THE_TOUR)))
        tree = Tree((STATIC / "index.html").read_text(encoding="utf-8"))
        shown = [next((x for x in e.up() if whole and "window" in x.classes), e) for e in tree.all for whole, q in lit if e.fits(q)]
        parts = [e for e in tree.all if e.tab and ("window" in e.classes or e.tag == "details") and not any(x.tag == "dialog" for x in e.up())]
        self.assertGreater(len(parts), 15)
        missing = [f"{e.tab}: {e.id or e.attributes}" for e in parts if not any(e is s or e in s.up() or s in e.up() for s in shown)]
        self.assertEqual(missing, [])

    def test_everything_is_shown_and_what_is_optional_says_so(self):
        """The example has an AI and Path of Building 2. Whoever does not have them sees what they are for, and that nobody needs them."""
        few, all_ = (set(x) for x in self.steps("return tourSteps();", {"state": {}, "tour": True}, {"state": self.ALL, "overlay": True, "tour": True}))
        self.assertEqual(all_ - few, {"overlay", "messages"}, "only what is on top of the game needs the overlay")
        self.assertLessEqual(few, all_)
        optional = "INTRO.tour = !!given.tour; return Object.keys(INTRO_STEPS).filter(s => !['start', 'answered', 'messages'].includes(s) && (INTRO_STEPS[s]().more || []).some(x => x && x.startsWith('This is optional.')));"
        out = self.steps(optional, {"state": {}, "tour": True}, {"state": {"active": ["pob"]}, "tour": True}, {"state": self.ALL, "tour": True}, {"state": {}})
        self.assertEqual(out, [["ask", "pob", "advisor"], ["ask", "advisor"], [], []])

    def test_you_open_the_tabs_yourself(self):
        steps = self.steps("return withTabs(tourSteps()).map(s => [s, introTabOf(s)]);", {"state": self.ALL, "tour": True})[0]
        now = ""
        for (s, tab), (before, _) in zip(steps, [("", "")] + steps):
            if not (s.startswith("click:") or before.startswith("click:")):
                self.assertEqual(s.startswith("open:"), bool(tab) and tab != now, s)
            now = tab or now
        self.assertEqual(self.steps("return withTabs(featureSteps(given.list));", {"state": self.ALL, "list": ["ai"]}, {"state": self.ALL, "list": ["pob", "log_tree"]}),
                         [["open:advisor", "advisor", "answered"], ["open:character", "pob", "click:wanted:0", "wanted", "open:tree", "log_tree"]])
        self.assertEqual(re.findall(r"^.*\bshowTab\(.*$", CODE_OF_THE_TOUR, re.M), [x for x in CODE_OF_THE_TOUR.split("\n") if "only on the way back" in x], "nothing else changes the tab")

    def test_you_open_what_is_folded_up_yourself(self):
        """Before a step comes a click for everything it needs open, and nothing else is opened, except on the way back."""
        steps, opens, clicks = self.steps("""const all = withTabs(tourSteps());
            return [all, Object.fromEntries(tourSteps().map(s => [s, (INTRO_STEPS[s]().open || []).map(q => [q].flat()[0])])), all.filter(s => s.startsWith('click:')).map(s => { const c = introClickOf(s); return [s, c.q, c.before.map(q => [q].flat()[0]), c.step.title]; })];""", {"state": self.ALL, "tour": True})[0]
        for s, open_ in opens.items():
            at = steps.index(s)
            self.assertEqual(steps[at - len(open_):at], [f"click:{s}:{i}" for i in range(len(open_))])
            self.assertEqual([c[1:3] for c in clicks if c[0].startswith(f"click:{s}:")], [[q, open_[:i]] for i, q in enumerate(open_)])
        self.assertEqual({s for s, x in opens.items() if x}, {"numbers", "craft", "odds", "loot_all", "guide_gear", "gear_gives", "wanted", "craft_worn", "char_more", "death", "waystones", "skills", "tree_next", "tree_diff", "tree_update", "knows"})
        self.assertEqual(sorted(re.findall(r"^(.*)\bintroOpen\(q\)", CODE_OF_THE_TOUR, re.M)), ["    ", "  for (const q of INTRO.open) if (!introIsOpen(q) && (INTRO.back || INTRO.opened.has(q))) ", "function "])

    def test_what_can_be_folded_up_in_the_page_is_there(self):
        page = Tree((STATIC / "index.html").read_text(encoding="utf-8"))
        for q in re.findall(r"open: \[+'([#.\[][^' ]+)'", CODE_OF_THE_TOUR):
            self.assertTrue(any(e.fits(q) for e in page.all), q)

    def test_what_loads_late_is_clicked_late(self):
        go = """
            const log = [], opened = new Set(given.opened), INTRO = { steps: ['click:wanted:0', 'wanted'], at: 1, open: ['q'], opened, clicks: false, back: given.back }, introShow = () => log.push(INTRO.steps[INTRO.at]);
            let open = given.open; const introIsOpen = () => open, introOpener = q => q, introSeen = () => given.there, introOpen = q => { log.push('opens'); open = true; };
            introUnfold(); log.push(introLate()); return log;"""
        case = lambda **kw: {"opened": [], "back": False, "open": False, "there": True, **kw}
        out = self.run_page("intro.js", ["introUnfold", "introLate"], go, case(), case(there=False), case(open=True), case(back=True), case(opened=["q"]))
        self.assertEqual(out, [["click:wanted:0", True], [False], [False], ["opens", False], ["opens", False]], "it only opens by itself on the way back, or if it was open and the page has drawn it anew")

    def test_nothing_to_click_if_it_is_open_or_not_there(self):
        go = """
            const introIsClick = s => /^(open|click):/.test(s), introTabOf = () => 'loot', INTRO = { steps: ['more', 'click:craft:0', 'click:craft:1', 'craft', 'click:odds:0', 'odds', 'end'], at: given.at };
            const INTRO_STEPS = { more: () => ({}), craft: () => ({}), odds: () => ({ maybe: true, target: ['odds'] }), end: () => ({}) }, log = [], introEnd = () => log.push('end'), introShow = () => log.push(INTRO.steps[INTRO.at]), $ = () => null;
            const introClickOf = s => ({ q: s.slice(6) }), introIsOpen = q => given.open.includes(q), introOpener = q => q, introSeen = q => given.there.includes(q), introAll = t => (given.there.includes(t) ? [t] : []);
            introGo(given.at + given.way, given.way); return log;"""
        all_ = ["craft:0", "craft:1", "odds:0", "odds"]
        cases = [((0, 1, [], all_), "click:craft:0"), ((0, 1, ["craft:0"], all_), "click:craft:1"), ((0, 1, ["craft:0", "craft:1"], all_), "craft"), ((0, 1, [], []), "craft"),
                 ((3, 1, [], all_), "click:odds:0"), ((3, 1, [], []), "end"), ((5, -1, [], all_), "craft"), ((6, -1, [], []), "craft"), ((3, -1, [], all_), "more")]
        out = self.run_page("intro.js", ["introGo"], go, *({"at": a, "way": w, "open": o, "there": t} for (a, w, o, t), _ in cases))
        self.assertEqual(out, [[x] for _, x in cases])

    def test_to_the_next_step_and_back(self):
        go = """
            const INTRO_STEPS = new Proxy({}, { get: () => () => ({}) }), INTRO = { steps: ['welcome', 'open:loot', 'loot', 'kept', 'open:stash', 'stash', 'end'], at: given.at }, introTabOf = s => (s.startsWith('open:') ? s.slice(5) : { loot: 'loot', kept: 'loot', stash: 'stash' }[s] || '');
            const $ = q => ({ classList: { contains: () => q === '#tab-' + given.open } }), log = [], introEnd = () => log.push('end'), introShow = () => log.push(INTRO.steps[INTRO.at]);
            introGo(given.at + given.way, given.way); return log;"""
        cases = [({"at": 0, "way": 1, "open": "character"}, "open:loot"), ({"at": 0, "way": 1, "open": "loot"}, "loot"), ({"at": 3, "way": 1, "open": "loot"}, "open:stash"),
                 ({"at": 5, "way": -1, "open": "stash"}, "kept"), ({"at": 6, "way": 1, "open": "stash"}, "end")]
        out = self.run_page("intro.js", ["introGo"], go, *(c for c, _ in cases))
        self.assertEqual(out, [[x] for _, x in cases], "a tab that is already open needs no click, and on the way back nobody clicks again")

    def test_skipping_a_tab(self):
        out = self.steps("INTRO.steps = ['start', ...withTabs(tourSteps())]; INTRO.at = INTRO.steps.indexOf(given.from); return INTRO.steps[introNextTab()] || null;",
                         *({"state": {}, "tour": True, "from": s} for s in ("loot", "click:craft:1", "open:campaign", "set_data", "end")))
        self.assertEqual(out, ["open:character", "open:character", "open:endgame", "profiles", None])

    def test_what_belongs_to_the_overlay_waits_for_it(self):
        new = {"state": {"new": ["ai", "overlay", "room"]}}
        self.assertEqual(self.steps("return introNew();", new, {**new, "overlay": True}), [["ai"], ["ai", "overlay", "room"]])

    def test_the_steps_of_a_feature(self):
        for examples, steps in (([], [["advisor"], ["overlay"], ["pob", "wanted", "log_tree"]]), (["level", "ai"], [["advisor", "answered"], ["overlay", "messages"], ["pob", "wanted", "log_tree"]])):
            self.assertEqual(self.steps("return featureSteps(given.list);", *({"state": {"examples": examples}, "list": x} for x in (["ai"], ["overlay"], ["pob", "log_tree"]))), steps)

    def test_only_the_window_somebody_is_working_in(self):
        """The overlay calls itself visible even while it is closed. It must not use up what nobody sees. In the tour nothing begins by itself."""
        body = re.search(r"^window\.introState = (j => \{.*?^\});", CODE_OF_THE_TOUR, re.M | re.S)[1]
        out = self.run_page("intro.js", ["introHas", "introOverlay", "introNew"], f"""
            const log = [], $ = () => null, TOUR = given.in_tour, window = {{ introOffer: () => log.push('offer') }}, INTRO = {{ dialog: null, had: new Set() }}, document = {{ hasFocus: () => given.focus, querySelector: () => given.dialog, documentElement: {{ classList: {{ contains: () => true }} }} }};
            const introBegin = (steps, tour) => log.push([steps, tour]), introSend = d => log.push(d), featureSteps = list => list, withTabs = x => x;
            const state = {body};
            state(given.state); state(given.state); return log;""", *({"focus": f, "dialog": d, "state": s, "in_tour": t} for f, d, s, t in (
                (False, None, {"tour": True, "new": [], "active": []}, None), (False, None, {"tour": False, "new": ["pob"], "active": ["pob"]}, None), (True, {}, {"tour": False, "new": ["pob"], "active": ["pob"]}, None),
                (True, None, {"tour": True, "new": ["pob"], "active": ["pob"]}, {"from": ""}), (True, None, {"tour": False, "new": ["pob"], "active": ["pob"]}, None), (True, None, {"tour": True, "new": [], "active": []}, None))))
        self.assertEqual(out[:5], [[], [], [], [], [{"seen": ["pob"]}, [["pob"], False]]], "and only once, the answer of the server can be from before")
        self.assertEqual(out[5][0], "offer")

    def test_the_window_after_creating_a_character(self):
        """It comes once, says which of the two is recommended and where the tour is found later. The setup goes on after it, whatever has been chosen."""
        body = re.search(r"^window\.introOffer = (async before => \{.*?^\});", CODE_OF_THE_TOUR, re.M | re.S)[1]
        out = self.run_page("intro.js", [], f"""
            const log = [], INTRO = {{ had: new Set(), state: {{ offer: given.offer }} }}, document = {{ querySelector: () => null }};
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({{ raw: x }}, ...w) : x), introTold = async () => log.push('told'), introTour = from => log.push(['tour', from]);
            const runDialog = async html => {{ log.push([...html.matchAll(/<button class="([^"]*)" value="(\\w+)">([^<]*)/g)].map(m => m.slice(1)), html.includes('Recommended') && html.includes('in the settings under')); return given.answer; }};
            const offer = {body}, before = given.setup ? () => log.push('setup later') : undefined;
            return (async () => {{ await offer(before); await offer(before); return log; }})();""",
            *({"offer": o, "answer": a, "setup": s} for o, a, s in ((False, "tour", True), (True, "tour", True), (True, "own", True), (True, None, False))))
        asked = lambda second: [[["button gold", "tour", "Start the tour"], ["button", "own", second]], True, "told"]  # noqa: E731
        self.assertEqual(out, [[], [*asked("Set up my character"), "setup later", ["tour", ""]], asked("Set up my character"), asked("Not now")])

    def test_every_feature_and_every_message_has_a_text(self):
        features, messages, steps = self.steps("return [INTRO_FEATURES, Object.keys(INTRO_MESSAGES), Object.keys(INTRO_STEPS)];", {})[0]
        self.assertEqual(set(features), set(introduction.FEATURES))
        used = {s for x in features.values() for s in x} | {s for state in ({}, self.ALL) for over in (False, True) for s in self.steps("return tourSteps();", {"state": state, "overlay": over, "tour": True})[0]}
        self.assertEqual(set(steps) - used, {"example", "start"}, "no step that never comes")
        self.assertLessEqual(used, set(steps))
        self.assertEqual(messages, introduction.messages(("messages", "card", "tracker", "answers")))


class Overlay(Page):
    def test_an_example_appears_without_the_game_and_ends(self):
        """Real messages only appear over the game. An example also does over the browser, but not for ever."""
        out = self.run_page("../overlay/main.js", ["example", "showExample", "leaveScreen"], """
            let toast = { visible: false, isDestroyed: () => false, isVisible() { return this.visible; }, hide() { this.visible = false; } }, exampleKind = '', exampleUntil = 0, trackerClosed = true, trackerCount = 0, now = 1000;
            const log = [], Date = { now: () => now }, win = { isDestroyed: () => false, isVisible: () => false }, gameRect = null, settings = {}, shownAt = 0, hideCard = () => log.push('card away'), showCard = x => log.push(['card', x]);
            const showToast = (x, rect) => { toast.visible = true; log.push([x.title, x.example, rect]); }, appPost = async p => log.push(p);
            showExample({ kind: given, title: 'T' }, null);
            const r = [log.slice(1), example(given), example('other'), trackerClosed];
            leaveScreen(); r.push(toast.visible); now += 9001; leaveScreen(); return [...r, toast.visible, example()];""", "level", "ai", "card", "tracker")
        self.assertEqual(out, [[[["T", True, None]], True, False, True, True, False, False], [[["T", True, None], "/api/answer/sound"], True, False, True, True, False, False],
                               [[["card", True]], True, False, True, False, False, False], [[], True, False, False, False, False, False]])


if __name__ == "__main__":
    unittest.main()
