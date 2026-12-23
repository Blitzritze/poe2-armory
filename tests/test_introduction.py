"""The introduction: who gets the tour, what is explained when it is switched on, and the examples of the messages. Run: python -m unittest discover tests"""
import json
import re
import shutil
import sys
import tempfile
import time
import unittest
from html.parser import HTMLParser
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

    def test_the_place_at_which_the_tour_was_stopped(self):
        server.begin_introduction()
        self.assertEqual(server.introduction_shown()["place"], "")
        for d, place in (({"seen": [], "tour": True, "place": "campaign"}, "campaign"), ({"hints": False}, "campaign"), ({"seen": ["ai"]}, "campaign"), ({"place": ""}, ""), ({"place": "x" * 90}, "x" * 20)):
            self.assertEqual(server.introduction_action(d)["place"], place, d)
        self.assertEqual(ai._read()["introduction"]["seen"], ["ai"])

    # --- The example for the loot tab ---

    def test_the_example_item_is_compared_like_any_other(self):
        before = {p.name: p.read_bytes() for p in (self.base / "A").iterdir() if p.is_file()}
        server.new_drop(introduction.ITEM)
        real, d = server.drops_with_comparison()[-1], server.example_item()
        self.assertEqual({k: v for k, v in d["comparison"].items()}, real["comparison"])
        self.assertLessEqual(set(real), set(d))
        self.assertEqual((d["id"], d["example"], d["item"]["base"]), ("example", True, introduction.RING))
        self.assertEqual([va["slot"] for va in d["comparison"]["variants"]], ["ring1", "ring2"])
        self.assertEqual(d["item"]["requirements"], {}, "a character of level 1 can wear it, too")
        server.write_drops([])
        server.example_item()
        self.assertEqual({p.name for p in (self.base / "A").iterdir() if p.is_file() and p.name not in before and "example" in p.read_text(encoding="utf-8", errors="replace").lower()}, set(), "it is in no file")

    def test_what_the_example_can_become(self):
        """With a stash of its own, because a new player has none, and one step in every group."""
        rings = {"normal": [["Sanguine", 1, 16, ["IncreasedLife"], "+(30-39) to maximum Life"], ["of the Fox", 2, 22, ["Dexterity"], "+(13-16) to Dexterity"], ["Test", 1, 1, ["Test"], "+(1-2) to Test"], ["of Test", 2, 1, ["Test2"], "+(1-2) to Test 2"]]}
        with mock.patch.object(server.gamedata, "_read", lambda name, default: {"format": server.gamedata.FORMAT, "pages": {"Rings": rings}} if name == "mods.json" else default):
            item, text, slot = server.craft_item("example", "example")
            d = server.craft_advice("example", "example")
        self.assertEqual((item["base"], text), (introduction.RING, introduction.ITEM))
        self.assertIn(slot, ("ring1", "ring2"))
        self.assertEqual([(s["do"], s["sort"]) for s in d["steps"]][-3:], [("exalt", "open"), ("chaos", "loses"), ("vaal", "ruin")])
        self.assertIsNone(d["pob"])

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
    """The whole script runs, with a page that only knows which tab is open."""
    CODE = r"""
        const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), log = [], listeners = {};
        let open = given.open || 'character';
        const element = q => ({ textContent: q, outerHTML: '', nextElementSibling: { outerHTML: '' }, closest: () => null, classList: { contains: c => (c === 'active' ? q === '#tab-' + open : false) }, click: () => { open = q.match(/data-tab="(\w+)"/)[1]; log.push('click ' + open); } });
        const window = {}, document = { documentElement: { classList: { contains: () => !!given.overlay } }, hasFocus: () => given.focus !== false, querySelector: () => given.dialog || null, addEventListener: () => {} };
        const api = async (path, d) => { log.push(d || path); return INTRO.state; };
        const page = new Function('L', '$', '$$', 'window', 'document', 'S', 'esc', 'api', 'given', code + `
            INTRO.state = { active: [], new: [], examples: [], ...given.state };
            return { INTRO, INTRO_STEPS, INTRO_TABS, INTRO_FEATURES, INTRO_MESSAGES, tourSteps, withTabs, featureSteps, introNew, introTabOf, introChapters, introNextTab, introIsClick, introClickOf };`)
            (L, q => (q === '[data-intro-hints]' ? null : element(q)), () => [], window, document, { game: { log: true } }, x => x, api, given);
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
            chapters, steps, texts = self.steps("INTRO.steps = tourSteps(); return [introChapters(), INTRO.steps, Object.keys(INTRO_TABS)];", {"state": state})[0]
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

    def test_only_what_is_switched_on(self):
        few, all_ = (set(x) for x in self.steps("return tourSteps();", {"state": {}}, {"state": self.ALL, "overlay": True}))
        self.assertEqual(all_ - few, {"ask", "pob", "wanted", "checklist", "advisor", "answers", "knows", "overlay", "messages"})
        self.assertLessEqual(few, all_)
        texts = self.steps("return tourSteps().filter(s => !['set_ai', 'set_pob', 'end'].includes(s)).map(s => { const x = INTRO_STEPS[s](); return [s, [x.title, x.text, x.extra, ...(x.more || []).filter(Boolean)].join(' ')]; });", {"state": {}})[0]
        self.assertEqual([s for s, x in texts if re.search(r"\bAI\b|With Path of Building 2", x)], [], "without an AI nothing talks about it")

    def test_you_open_the_tabs_yourself(self):
        steps = self.steps("return withTabs(tourSteps()).map(s => [s, introTabOf(s)]);", {"state": self.ALL})[0]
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
            return [all, Object.fromEntries(tourSteps().map(s => [s, (INTRO_STEPS[s]().open || []).map(q => [q].flat()[0])])), all.filter(s => s.startsWith('click:')).map(s => { const c = introClickOf(s); return [s, c.q, c.before.map(q => [q].flat()[0]), c.step.title]; })];""", {"state": self.ALL})[0]
        for s, open_ in opens.items():
            at = steps.index(s)
            self.assertEqual(steps[at - len(open_):at], [f"click:{s}:{i}" for i in range(len(open_))])
            self.assertEqual([c[1:3] for c in clicks if c[0].startswith(f"click:{s}:")], [[q, open_[:i]] for i, q in enumerate(open_)])
        self.assertEqual({s for s, x in opens.items() if x}, {"numbers", "craft", "odds", "loot_all", "guide_gear", "gear_gives", "wanted", "craft_worn", "char_more", "death", "waystones", "skills", "tree_next", "tree_diff", "tree_update", "knows"})
        self.assertEqual(sorted(re.findall(r"^(.*)\bintroOpen\(q\)", CODE_OF_THE_TOUR, re.M)), ["    ", "  for (const q of INTRO.open) if (!introIsOpen(q) && (INTRO.back || INTRO.opened.has(q))) ", "function "])

    def test_what_can_be_folded_up_in_the_page_is_there(self):
        page = Tree((STATIC / "index.html").read_text(encoding="utf-8"))
        for q in re.findall(r"open: \[+'([#.\[][^' ]+)'", CODE_OF_THE_TOUR):
            if q not in ("#extra-example",):  # drawn by the loot tab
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
                         *({"state": {}, "from": s} for s in ("loot", "click:craft:1", "open:campaign", "set_data", "end")))
        self.assertEqual(out, ["open:character", "open:character", "open:endgame", "profiles", None])

    def test_what_belongs_to_the_overlay_waits_for_it(self):
        new = {"state": {"new": ["ai", "overlay", "room"]}}
        self.assertEqual(self.steps("return introNew();", new, {**new, "overlay": True}), [["ai"], ["ai", "overlay", "room"]])

    def test_the_steps_of_a_feature(self):
        for examples, steps in (([], [["advisor"], ["overlay"], ["pob", "wanted", "log_tree"]]), (["level", "ai"], [["advisor", "answered"], ["overlay", "messages"], ["pob", "wanted", "log_tree"]])):
            self.assertEqual(self.steps("return featureSteps(given.list);", *({"state": {"examples": examples}, "list": x} for x in (["ai"], ["overlay"], ["pob", "log_tree"]))), steps)

    def test_only_the_window_somebody_is_working_in(self):
        """The overlay calls itself visible even while it is closed. It must not use up what nobody sees."""
        body = re.search(r"^window\.introState = (j => \{.*?^\});", CODE_OF_THE_TOUR, re.M | re.S)[1]
        out = self.run_page("intro.js", ["introHas", "introOverlay", "introNew"], f"""
            const log = [], $ = () => null, INTRO = {{ dialog: null, had: new Set() }}, document = {{ hasFocus: () => given.focus, querySelector: () => given.dialog, documentElement: {{ classList: {{ contains: () => true }} }} }};
            const introBegin = (steps, tour) => log.push([steps, tour]), introSend = d => log.push(d), tourSteps = () => ['loot'], featureSteps = list => list, withTabs = x => x;
            const state = {body};
            state(given.state); state(given.state); return log;""", *({"focus": f, "dialog": d, "state": s} for f, d, s in (
                (False, None, {"tour": True, "new": [], "active": []}), (False, None, {"tour": False, "new": ["pob"], "active": ["pob"]}), (True, {}, {"tour": False, "new": ["pob"], "active": ["pob"]}),
                (True, None, {"tour": False, "new": ["pob"], "active": ["pob"]}), (True, None, {"tour": True, "new": [], "active": []}))))
        self.assertEqual(out[:4], [[], [], [], [{"seen": ["pob"]}, [["pob"], False]]], "and only once, the answer of the server can be from before")
        self.assertEqual(out[4][0], [["welcome", "loot"], True])

    def test_every_feature_and_every_message_has_a_text(self):
        features, messages, steps = self.steps("return [INTRO_FEATURES, Object.keys(INTRO_MESSAGES), Object.keys(INTRO_STEPS)];", {})[0]
        self.assertEqual(set(features), set(introduction.FEATURES))
        used = {s for x in features.values() for s in x} | {s for state in ({}, self.ALL) for over in (False, True) for s in self.steps("return tourSteps();", {"state": state, "overlay": over})[0]}
        self.assertEqual(set(steps) - used, {"welcome", "start"}, "no step that never comes")
        self.assertLessEqual(used, set(steps))
        self.assertEqual(messages, introduction.messages(("messages", "card", "tracker", "answers"), True, True))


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
