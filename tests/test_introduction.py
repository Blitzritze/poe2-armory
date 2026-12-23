"""The introduction: who gets the tour, what is explained when it is switched on, and the examples of the messages. Run: python -m unittest discover tests"""
import json
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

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


class Introduction(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base)
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.base / "A")
        (self.base / "armory-profiles.json").write_text(json.dumps({"active": "A", "profiles": [{"folder": "A", "created": ""}]}), encoding="utf-8")
        self.ai = "Claude Code is not installed."
        overlay = {**server.OVERLAY, "at": None, "room": (), "shows": ()}
        for p in (mock.patch.object(server, "BASE", self.base), mock.patch.object(server, "C", server.Paths(self.base / "A")), mock.patch.object(server, "APP_DIR", self.base / "_app"),
                  mock.patch.object(ai, "settings_file", lambda: self.base / "armory-settings.json"), mock.patch.object(ai_accounts, "missing", lambda a, fresh=False: self.ai),
                  mock.patch.dict(server.OVERLAY, overlay), mock.patch.dict(server.EXAMPLE), mock.patch.dict(server.STATUS), mock.patch.object(server, "dictionary", lambda: None)):
            p.start()
            self.addCleanup(p.stop)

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

    # --- Examples of the messages ---

    def overlay(self, *shows, ago=0):
        server.OVERLAY.update(at=time.monotonic() - ago, shows=shows)
        return server.introduction_shown()["examples"]

    def test_only_messages_that_can_appear(self):
        everything = ("messages", "card", "tracker", "answers")
        self.assertEqual(server.introduction_shown()["examples"], [], "without the overlay nothing appears on top of the game")
        self.assertEqual(self.overlay(*everything), ["level", "card", "kept", "tracker"], "no AI")
        self.ai = None
        self.assertEqual(self.overlay(*everything), ["level", "card", "kept", "ai", "tracker"])
        self.assertEqual(self.overlay("messages"), ["level", "kept"], "the others are switched off")
        self.assertEqual(self.overlay(*everything, ago=30), [], "the overlay is gone")
        self.assertEqual(self.overlay(""), [], "an overlay from before this version")
        self.char(quests=[])
        self.assertNotIn("tracker", self.overlay(*everything))

    def test_the_examples_have_the_texts_of_the_real_messages(self):
        self.char(level=12)
        with mock.patch.object(server.threading, "Thread"):
            for kind, id_ in (("level", 1), ("kept", 2), ("ai", 3)):
                server.introduction_action({"example": kind})
                self.assertEqual((server.EXAMPLE["kind"], server.EXAMPLE["id"]), (kind, id_))
                if kind == "level":
                    title, text = server.EXAMPLE["title"], server.EXAMPLE["text"]
                    self.assertEqual(server.read_char()["level"], 12, "it is only an example")
                    server.level_reached(13, True)
                    self.assertEqual((server.STATUS["note"]["title"], server.STATUS["note"]["text"]), (title, text))
        with self.assertRaises(RuntimeError):
            server.introduction_action({"example": "nonsense"})

    def test_the_example_card_fits_the_real_one(self):
        item = poeitem.parse("Item Class: Rings\nRarity: Rare\nTest Loop\nSapphire Ring\n--------\nRequires: Level 20\n--------\nItem Level: 40\n--------\n+35 to maximum Life\n+25% to Cold Resistance\n")
        with mock.patch.dict(server.CARD):
            server.show_card(item)
            real = server.CARD["content"]
        card, one = server.example_card(), introduction.CARD["variants"][0]
        self.assertLessEqual(set(real), set(card))
        self.assertLessEqual(set(real["variants"][0]), set(one))
        labels = {label for _, label, _ in poeitem.DELTA_KEYS}
        self.assertLessEqual({r["label"] for r in one["rows"]}, labels)
        good = [r["good"] for r in one["rows"]] + [r["now"][1] > r["now"][0] for r in one["resi"]]
        self.assertEqual((one["better"], one["worse"]), (sum(good), len(good) - sum(good)))


class Steps(Page):
    CODE = """
        const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), $ = () => ({ nextElementSibling: { outerHTML: '' } }), S = { game: { log: true } };
        INTRO.state = { active: given.active, new: given.new || [], examples: given.examples || [] };
        const document = { documentElement: { classList: { contains: () => !!given.overlay } } };
    """
    NAMES = ["INTRO", "introHas", "introOverlay", "INTRO_FEATURES", "tourSteps", "introNew", "featureSteps"]

    def steps(self, what, *cases):
        code = (STATIC / "intro.js").read_text(encoding="utf-8")
        table = re.search(r"^const INTRO_FEATURES = (\{.*?\});", code, re.M | re.S)[1]
        names = [n for n in self.NAMES if n != "INTRO_FEATURES"]
        return self.run_page("intro.js", names, f"const INTRO_FEATURES = {table};{self.CODE}return {what};", *cases)

    def test_the_tour_only_shows_what_is_switched_on(self):
        few, all_ = self.steps("tourSteps()", {"active": []}, {"active": ["ai", "pob", "overlay", "endgame"], "examples": ["level"], "overlay": True})
        self.assertEqual(few, ["loot", "character", "campaign", "tree", "skills", "stash", "goals", "modes", "end"])
        self.assertEqual(all_, ["loot", "character", "pob", "campaign", "endgame", "tree", "skills", "stash", "advisor", "modes", "overlay", "messages", "end"])

    def test_what_belongs_to_the_overlay_waits_for_it(self):
        new = {"active": [], "new": ["ai", "overlay", "room"]}
        self.assertEqual(self.steps("introNew()", new, {**new, "overlay": True}), [["ai"], ["ai", "overlay", "room"]])

    def test_the_steps_of_a_feature(self):
        for examples, steps in (([], [["advisor"], ["overlay"], ["pob", "log_tree"]]), (["level", "ai"], [["advisor", "answered"], ["overlay", "messages"], ["pob", "log_tree"]])):
            self.assertEqual(self.steps("featureSteps(given.list)", *({"active": [], "examples": examples, "list": x} for x in (["ai"], ["overlay"], ["pob", "log_tree"]))), steps)

    def test_only_the_window_somebody_is_working_in(self):
        """The overlay calls itself visible even while it is closed. It must not use up what nobody sees."""
        code = (STATIC / "intro.js").read_text(encoding="utf-8")
        body = re.search(r"^window\.introState = (j => \{.*?^\});", code, re.M | re.S)[1]
        out = self.run_page("intro.js", ["introHas", "introOverlay", "introNew"], f"""
            const log = [], $ = () => null, INTRO = {{ dialog: null, had: new Set() }}, document = {{ hasFocus: () => given.focus, querySelector: () => given.dialog, documentElement: {{ classList: {{ contains: () => true }} }} }};
            const introBegin = (steps, tour) => log.push([steps, tour]), introSeen = list => log.push(list), tourSteps = () => ['loot'], featureSteps = list => list;
            const state = {body};
            state(given.state); state(given.state); return log;""", *({"focus": f, "dialog": d, "state": s} for f, d, s in (
                (False, None, {"tour": True, "new": [], "active": []}), (False, None, {"tour": False, "new": ["pob"], "active": ["pob"]}), (True, {}, {"tour": False, "new": ["pob"], "active": ["pob"]}),
                (True, None, {"tour": False, "new": ["pob"], "active": ["pob"]}), (True, None, {"tour": True, "new": [], "active": []}))))
        self.assertEqual(out[:4], [[], [], [], [["pob"], [["pob"], False]]], "and only once, the answer of the server can be from before")
        self.assertEqual(out[4][0], [["welcome", "loot"], True])

    def test_every_feature_and_every_message_has_a_text(self):
        code = (STATIC / "intro.js").read_text(encoding="utf-8")
        steps = set(re.findall(r"^  (\w+): \(\) => \(\{", code, re.M))
        table = dict(re.findall(r"(\w+): \[([^\]]+)\]", re.search(r"const INTRO_FEATURES = \{(.*?)\};", code, re.S)[1]))
        self.assertEqual(set(table), set(introduction.FEATURES))
        self.assertLessEqual({s for v in table.values() for s in re.findall(r"'(\w+)'", v)}, steps)
        self.assertLessEqual(set(re.findall(r"'(\w+)'", re.search(r"function tourSteps\(\) \{(.*?)\n\}", code, re.S)[1])) - {"endgame", "ai", "pob", "overlay"}, steps)
        for tab in set(re.findall(r"tab: '(\w+)'", code)):
            self.assertIn(f'<section id="tab-{tab}"', (STATIC / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(re.findall(r"^  (\w+): \[", re.search(r"const INTRO_MESSAGES = \{(.*?)\n\};", code, re.S)[1], re.M), introduction.messages(("messages", "card", "tracker", "answers"), True, True))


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
