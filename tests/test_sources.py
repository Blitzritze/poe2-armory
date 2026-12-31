"""The sources of the game data give broken answers or the game has changed. Nothing stored gets lost. Run: python -m unittest discover tests"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import game_language as gl  # noqa: E402
import gamedata  # noqa: E402
import images  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402
import tree  # noqa: E402
import updates  # noqa: E402

OLD = "2026-01-01 10:00:00"
# Runs the function of the page that shows the report about the game data, and prints what it shows
REPORT = r"""
const fs = require('fs'), [file, report] = process.argv.slice(1), code = fs.readFileSync(file, 'utf8');
const L = (x, ...w) => (Array.isArray(x) ? x.map((s, i) => s + (w[i] ?? '')).join('') : x), box = {};
const show = new Function('L', 'LS', 'esc', 'range', 'shortTime', '$', code.match(/^function showGameData[^]*?^}/m)[0] + '; return showGameData;');
show(L, x => x, String, x => x, x => x, () => box)(JSON.parse(report));
console.log(box.innerHTML);
"""
# Runs the function of the page that shows the state of the game data: what is in the settings, and the sign on the tab
STATE = r"""
const fs = require('fs'), [file, state] = process.argv.slice(1), code = fs.readFileSync(file, 'utf8'), box = {};
const L = (x, ...w) => (Array.isArray(x) ? x.map((s, i) => s + (w[i] ?? '')).join('') : x), $ = n => box[n] ??= {};
new Function('L', 'LS', 'esc', 'shortTime', '$', 'S', 'loadGameData', 'loadDrops', 'busy', code.match(/^function renderPatch[^]*?^}/m)[0] + '; renderPatch();')(L, x => x, String, x => x, $, { game_data: JSON.parse(state) }, () => 0, () => 0, () => 0);
console.log(box['#settings-new'].textContent + '|' + box['#sd-info'].innerHTML);
"""
STRANGE = [b"", b"<html>Log in to the Wi-Fi</html>", b"[]", b"{}", b"null", b'[1, null, "x"]', b'{"a": [1, 2], "b": null}']


PICTURE = b"RIFF" + (12).to_bytes(4, "little") + b"WEBPVP8 abcd"
LOAD = tree._load


def tree_data(first: int = 1) -> dict:
    """A tree of 2,500 nodes in a row, the first one is the start of the Druid."""
    nodes = {str(i): {"x": i, "y": 0, "name": f"Node {i}", "group": 1, "orbit": 0, "id": f"node{i}", "in": [], "out": [str(i + 1)] if i < first + 2499 else []} for i in range(first, first + 2500)}
    nodes[str(first)]["classStartIndex"] = [0]
    nodes[str(first + 1)].update(isAscendancyStart=True, ascendancyId="Druid1", name="Oracle")
    return {"min_x": 0, "min_y": 0, "max_x": 9, "max_y": 9, "groups": {"1": {"x": 0, "y": 0}}, "nodes": nodes,
            "edges": [{"from": i, "to": i + 1} for i in range(first, first + 2499)],
            "classes": [{"name": "Druid", "ascendancies": [{"id": "Druid1", "name": "Oracle"}]}]}


class Contradictions(unittest.TestCase):
    """The game has its own words for one: “an additional Attack”. The loaded lists do not always have them."""
    PAGE = {"normal": [["of Roaring", 2, 45, ["Warcries"], "Warcries Empower 1 additional Attacks"], ["of Stockpiling", 2, 40, ["Grenades"], "Grenade Skills have +1 Cooldown Uses"],
                       ["of Shelling", 2, 55, ["Ammo"], "Loads an additional bolt"], ["of Bursting", 2, 82, ["Ammo"], "Loads 2 additional bolts"], ["of the Fox", 2, 1, ["Dexterity"], "+(5-8) to Dexterity"]]}

    def found(self, name, tier, text):
        d = {"pages": {"Crossbows": self.PAGE}}
        item = poeitem.parse(f'Item Class: Crossbows\nRarity: Rare\nTest Bolt\nMakeshift Crossbow\n--------\nItem Level: 82\n--------\n{{ Suffix Modifier "{name}" (Tier: {tier}) }}\n{text}')
        with mock.patch.object(gamedata, "data", lambda: d), mock.patch.dict(gamedata._CACHE, {"data": d, "index": {}}):
            info = gamedata.mod_info(item, item["mods"][0], "Crossbows")
            return [(c["game"], c["data"]) for c in gamedata.conflicts(item)], info and (info["tier"], info["of"]), gamedata.affix_name(item, item["mods"][0], "Crossbows")

    def test_the_words_for_one(self):
        for name, tier, text, tiers in (("of Roaring", 1, "Warcries Empower an additional Attack", (1, 1)), ("of Stockpiling", 1, "Grenade Skills have +1 Cooldown Use", (1, 1)),
                                        ("of Shelling", 2, "Loads an additional bolt", (2, 2)), ("of Bursting", 1, "Loads 2 additional bolts", (1, 2))):
            self.assertEqual(self.found(name, tier, text), ([], tiers, name), text)
            self.assertEqual(self.found("из другого языка", tier, text), ([], tiers, name), "the name in another language is not in the lists")

    def test_real_ones_are_still_found(self):
        self.assertEqual(self.found("of the Fox", 1, "+9(9-12) to Dexterity")[0], [("T1 +(9-12) to Dexterity", "T1 +(5-8) to Dexterity")])
        self.assertEqual(self.found("of Shelling", 1, "Loads an additional bolt")[0], [("T1 Loads an additional bolt", "T2 Loads an additional bolt")])


class Folder(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)


class Lists(Folder):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(gamedata, "DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def test_gem_names_and_areas_stay(self):
        gems, areas = {f"SkillGem{i}": f"Gem {i}" for i in range(10)}, {f"G{i}": f"Area {i}" for i in range(10)}
        gamedata._write("names.json", {"format": gamedata.NAMES_FORMAT, "time": OLD, "gems": gems, "bases": ["Ruby Ring"]})
        gamedata._write("areas.json", {"time": OLD, "areas": areas})
        few = json.dumps({"Metadata/Items/Gems/SkillGemNew": {"name": "New"}}).encode()
        for answer in (*STRANGE, few):
            with self.subTest(answer):
                self.assertEqual(gamedata.names([], lambda: answer), (gems, {"Ruby Ring"}))
                self.assertEqual(gamedata.areas(True, lambda url: answer), areas)

    def test_the_currency_of_a_market_offer(self):
        """Only ten had a name, all others showed their short form."""
        line = '{{"name": "{0}", "refName": "{0}", "namespace": "ITEM", "tradeTag": "{1}"}}'
        full = "\n".join([line.format("Greater Chaos Orb", "greater-chaos-orb"), line.format("Orb of Chance", "chance"), '{"name": "Ruby Ring", "refName": "Ruby Ring"}']).encode()
        name = lambda short: poeitem.read_price(f"~b/o 3 {short}")["name"]  # noqa: E731
        self.assertEqual((name("chance"), name("exalted")), (None, "Exalted Orb"), "nothing is loaded yet")
        for answer in (*STRANGE, full, *STRANGE):
            gamedata.currencies(True, lambda url: answer)
            if (self.dir / "currencies.json").exists():
                gamedata._write("currencies.json", {**gamedata._read("currencies.json", {}), "time": OLD})  # so that the next answer counts
        self.assertEqual([name(x) for x in ("chance", "Greater-Chaos-Orb", "exalted", "mark")], ["Orb of Chance", "Greater Chaos Orb", "Exalted Orb", None])

    def test_without_stored_gem_names_there_is_a_message(self):
        for answer in STRANGE:
            with self.subTest(answer), self.assertRaises(RuntimeError):
                gamedata.names([], lambda: answer)

    def test_recommended_supports_stay(self):
        gamedata._write("supports.json", {"Entangle": {"time": OLD, "tiers": [["Zenith II"]]}})
        gamedata.load_supports(["Entangle"], lambda page: "<html>something else</html>", pause=0)
        self.assertEqual(gamedata.supports()["Entangle"]["tiers"], [["Zenith II"]])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_pages_that_cannot_be_read_are_named_in_the_settings(self):
        pages = [f"Page_{i}" for i in range(50)]

        def read_page(text):
            if text == "Page_7":
                raise ValueError("no table")
            return {"normal": []}
        with mock.patch.multiple(gamedata, page_list=lambda text: pages, read_bases=lambda text, s: {}, read_page=read_page, BASE_PAGES=(), OWN_LISTS={}):
            gamedata.update("1.0", [], source=lambda s: s, pause=0)
        app = Path(gamedata.__file__).parent / "static" / "app.js"
        r = subprocess.run(["node", "-e", REPORT, str(app), json.dumps(gamedata.status())], capture_output=True, text=True, encoding="utf-8")
        self.assertIn("Not readable, old data stays: Page_7<", r.stdout, r.stderr)

    MOD = {"Name": "Hale", "ModGenerationTypeID": 1, "Level": 1, "ModFamilyList": ["Life"], "str": "+12 to maximum Life"}

    def load(self, runes: dict, pages: int = 50) -> dict:
        """Loads all pages. runes: {name of the list on the page: [names of the runes]}"""
        text = "new ModsView(" + json.dumps({"normal": [self.MOD], **{k: [{"Name": f"<a>{n}</a>", "str": f"+10% {n}"} for n in v] for k, v in runes.items()}}) + ");"
        with mock.patch.multiple(gamedata, page_list=lambda text: [f"Page_{i}" for i in range(pages)], read_bases=lambda text, s: {}, OWN_LISTS={}, BASE_PAGES=()):
            return gamedata.update("1.0", [], source=lambda s: text, pause=0)

    RUNES = [f"Rune {i}" for i in range(8)]
    SPLIT = {"Idol": ["Fox Idol"], "Rune": RUNES[::-1], "SoulCore": ["Soul Core of Tacati"], "UniqueRune": ["Carved Cunning"], "AbyssalEye": ["Amanamu's Gaze"]}
    ONE = {"socketable": [*RUNES, "Fox Idol", "Soul Core of Tacati", "Carved Cunning", "Amanamu's Gaze"]}

    def test_what_a_patch_changes_beside_the_normal_modifiers(self):
        page = {"normal": [["Hale", 1, 1, ["Life"], "+12 to maximum Life"]], "desecrated": [["of Kurgal", 2, 65, ["Area"], "(5-9)% increased Area of Effect"], ["of Kurgal", 2, 65, ["Time"], "(5-9)% increased Duration"]],
                "corrupted": [["CorruptionLifeLeech1", 5, 1, ["Leech"], "Leech 3% of Physical Attack Damage as Life"]], "upgraded": [["CorruptionUpgradeLifeLeech1", 3, 1, ["Leech"], "Leech 7% of Physical Attack Damage as Life"]],
                "bloodmark": [["Komaki", 2, 65, ["Skill"], "Curses have (9-15)% reduced Duration"]]}
        after = {**page, "desecrated": [page["desecrated"][0], ["of Kurgal", 2, 65, ["Time"], "(3-4)% increased Duration"]], "corrupted": [["CorruptionLifeLeech1", 5, 1, ["Leech"], "Leech 2% of Physical Attack Damage as Life"]],
                 "upgraded": [], "bloodmark": [["Komaki", 2, 65, ["Skill"], "Curses have (9-12)% reduced Duration"]], "soul": [["Medved's", 1, 65, ["Life"], "(1-15)% increased maximum Life"]]}
        changes = gamedata.compare_data({"Rings": page, "Belts": page}, {"Rings": after, "Belts": after})
        self.assertEqual([(c["name"], c["kind"], c["pages"]) for c in changes],
                         [("of Kurgal", "changed", ["Belts", "Rings"]), ("Corrupted", "changed", ["Belts", "Rings"]), ("Orb of Sacrifice", "removed", ["Belts", "Rings"]), ("Bloodvial of Komaki", "changed", ["Belts", "Rings"])],
                         "the list that this version reads for the first time is not new in the game")
        item = lambda *mods: poeitem.parse("Item Class: Rings\nRarity: Rare\nDoom Loop\nIron Ring\n--------\nItem Level: 70\n--------\n" + "\n".join(mods))  # noqa: E731
        area, time_ = ('{ Desecrated Suffix Modifier "of Kurgal" (Tier: 1) }\n' + z for z in ("6(5-9)% increased Area of Effect", "6(5-9)% increased Duration"))
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Rings": after}}):
            own = gamedata.affected(changes, [("a", item(area)), ("b", item(time_)), ("c", item("Leech 3% of Physical Attack Damage as Life (enchant)\n--------\n" + area, "--------\nCorrupted")), ("d", item('{ Suffix Modifier "of Blood" }\nCurses have 12(9-15)% reduced Duration'))])
        self.assertEqual([(x["place"], x["mod"]) for x in own], [("b", "of Kurgal"), ("c", "Corrupted"), ("d", "Bloodvial of Komaki")])

    def test_one_name_for_two_modifiers(self):
        """“Fecund” on a belt is maximum Life or charges for flasks, and 13 other pages have such a pair. A change of one of them named the items with the other one."""
        life, charges, hale = ["Fecund", 1, 65, ["Life"], "+(160-179) to maximum Life"], ["Fecund", 1, 32, ["Charges"], "Flasks gain (0.43-0.48) charges per Second"], ["Hale", 1, 1, ["Mana"], "+(10-19) to maximum Mana"]
        belt = lambda name, line: poeitem.parse(f'Item Class: Belts\nRarity: Rare\nDoom Loop\nLeather Belt\n--------\nItem Level: 70\n--------\n{{ Prefix Modifier "{name}" (Tier: 1) }}\n{line}')  # noqa: E731
        items = [("a", belt("Fecund", "+170(160-179) to maximum Life")), ("b", belt("Fecund", "Flasks gain 0.45(0.43-0.48) charges per Second")), ("c", belt("Fecund", "Something nobody knows")), ("d", belt("Hale", "+12(10-19) to maximum Mana")),
                 ("e", belt("Hale", "Mana from before a patch"))]
        before = {"Belts": {"normal": [life, charges, hale]}}
        for part, new, expected in ((0, "+(150-169) to maximum Life", ["a"]), (1, "Flasks gain (0.2-0.3) charges per Second", ["b"]), (2, "+(5-9) to maximum Mana", ["d", "e"])):
            after = {"Belts": {"normal": [[*e[:4], new] if i == part else e for i, e in enumerate(before["Belts"]["normal"])]}}
            with self.subTest(new), mock.patch.object(gamedata, "data", lambda: {"pages": after}):
                self.assertEqual([x["place"] for x in gamedata.affected(gamedata.compare_data(before, after), items)], expected)
        reworded = {"Belts": {"normal": [life, charges, [*hale[:4], "(10-19) more maximum Mana"]]}}
        with mock.patch.object(gamedata, "data", lambda: {"pages": reworded}):
            found = gamedata.affected(gamedata.compare_data(before, reworded), [*items, ("f", belt("Hale", "12(10-19) more maximum Mana"))])
        self.assertEqual([x["place"] for x in found], ["d", "e"], "the last one has the new words already")

    def test_the_runes_in_their_new_lists(self):
        """Since 22 December 2026 poe2db has a list for every kind of rune, with the same content."""
        self.assertTrue(self.load(self.ONE)["first_time"])
        r = self.load(self.SPLIT)
        self.assertEqual((r["errors"], r["amount"], len(gamedata.data()["pages"]["Page_1"]["sockets"])), ({}, 0, 12))
        less = self.load({**self.SPLIT, "Idol": []})["changes"]
        self.assertEqual([(c["name"], c["kind"], len(c["pages"])) for c in less], [("Fox Idol", "removed", 50)], "a real change is still reported")

    def test_a_rune_in_a_list_of_its_own(self):
        """The Raven-Touched Shard is alone in a list “CongealedMist”, and the app only read the lists it knew by name. What a rune gives with the Shaman is no rune."""
        entry = lambda type_, name, text: {"type": type_, "Name": f'<a class="whiteitem SoulCore" href="X">{name}</a>', "str": f'<span class="KeywordPopups">{text}</span>'}  # noqa: E731
        page = gamedata.read_page("new ModsView(" + json.dumps({"normal": [self.MOD], "Rune": [entry("socketable", "Desert Rune", "+14% to Fire Resistance")], "CongealedMist": [entry("socketable", "Raven-Touched Shard", "Raven-Touched")],
                                                                "bonded": [entry("bonded", "Desert Rune", "5% increased maximum Life")], "opt": {"a": 1}, "gen": ["x"]}) + ");")
        self.assertEqual(page["sockets"], [["Desert Rune", "+14% to Fire Resistance"], ["Raven-Touched Shard", "Raven-Touched"]])

    def test_a_rune_the_app_finds_now_is_not_new_in_the_game(self):
        self.load(self.ONE)
        more = {**self.SPLIT, "Rune": [*self.RUNES, "Raven-Touched Shard"]}
        gamedata.set_status(reader=gamedata.READER - 1)
        self.assertEqual(self.load(more)["amount"], 0)
        self.assertEqual([(c["name"], c["kind"]) for c in self.load({**more, "Idol": ["Fox Idol", "Owl Idol"]})["changes"]], [("Owl Idol", "new")], "one that comes later is")

    def test_internal_names_are_no_part_of_a_modifier(self):
        """The page shows them where the game has no words. With them, every Time-Lost jewel with a larger radius contradicted the data."""
        larger = {**self.MOD, "Name": "Greater", "ModFamilyList": ["Radius"], "str": "Upgrades Radius to Medium<br>local jewel effect base radius [150]"}
        impales, only = {**self.MOD, "Name": "Hale", "str": "[Impales] (1—2) times on Hit"}, {**self.MOD, "str": "minion area of effect +% [3,6]"}
        page = gamedata.read_page("new ModsView(" + json.dumps({"normal": [larger, impales, only]}) + ");")
        self.assertEqual([m[4] for m in page["normal"]], ["Upgrades Radius to Medium", "Impales (1-2) times on Hit", "minion area of effect +% [3,6]"], "the last one has nothing else")
        before = {"normal": [["Greater", 1, 1, ["Radius"], "Upgrades Radius to Medium / local jewel effect base radius [150]"], *page["normal"][1:]]}
        self.assertEqual(gamedata.compare_data({"Time-Lost_Ruby": before}, {"Time-Lost_Ruby": page}), [], "nothing has changed in the game")
        gamedata._write("mods.json", {"format": gamedata.FORMAT, "pages": {"Time-Lost_Ruby": page}, "bases": {}})
        self.assertEqual(gamedata.conflicts(poeitem.parse('Item Class: Jewels\nRarity: Rare\nDoom Glance\nTime-Lost Ruby\n--------\nItem Level: 80\n--------\n{ Prefix Modifier "Greater" (Tier: 1) }\nUpgrades Radius to Medium')), [])

    def test_a_list_that_is_gone_is_no_change_of_the_game(self):
        self.load(self.ONE)
        with self.assertRaisesRegex(RuntimeError, "only 0 instead of 12 mods.*old data stays"):
            self.load({"AnotherName": self.RUNES})
        self.assertEqual(len(gamedata.data()["pages"]["Page_1"]["sockets"]), 12)

    def test_a_page_that_stays_shorter_counts(self):
        """For a day poe2db had 52 modifiers of weapons on the page of the Bucklers. Whoever loaded it then kept them: the right page was shorter, and it was refused every day."""
        wrong, right = {"Rune": [f"Rune {i}" for i in range(12)]}, {"Rune": self.RUNES[:7]}
        amount = lambda: len(gamedata.data()["pages"]["Page_1"]["sockets"])  # noqa: E731
        self.load(wrong)
        with mock.patch.object(gamedata, "SHORTER_DAYS", 3), mock.patch.object(gamedata, "datetime", mock.Mock(wraps=datetime)) as clock:
            for day, runes, there in ((0, right, 12), (2, right, 12), (3, {"Rune": self.RUNES[:6]}, 12), (4, right, 12), (6, right, 12), (7, right, 7)):
                clock.now.return_value = datetime(2026, 12, 24, 12) + timedelta(days=day)
                one = lambda s: s  # noqa: E731
                with mock.patch.multiple(gamedata, page_list=lambda text: [f"Page_{i}" for i in range(50)], read_bases=lambda text, s: {}, OWN_LISTS={}, BASE_PAGES=(),
                                         read_page=lambda s: {"sockets": (runes if s == "Page_1" else wrong)["Rune"]}, compare_data=lambda a, b: []):
                    gamedata.update("1.0", [], source=one, pause=0)
                self.assertEqual((day, amount()), (day, there))
        self.assertNotIn("shorter", gamedata.status(), "nothing is left of it")

    def test_a_new_way_of_reading_takes_a_shorter_page(self):
        """Everything is loaded once more then. The amounts cannot be compared, but a list with nothing in it is still a mistake."""
        self.load(self.ONE)
        gamedata.set_status(reader=gamedata.READER - 1)
        with self.assertRaisesRegex(RuntimeError, "only 0 instead of 12 mods.*old data stays"):
            self.load({})
        self.assertEqual(len(gamedata.data()["pages"]["Page_1"]["sockets"]), 12, "until it has worked, the old data is shown")
        self.load({"socketable": self.RUNES[:7]})
        self.assertEqual(len(gamedata.data()["pages"]["Page_1"]["sockets"]), 7)

    def test_the_app_says_that_it_uses_old_data(self):
        """The old data stays in use, and the player sees that, also after a restart, until loading works again."""
        self.load(self.ONE)
        loaded = gamedata.status()["checked"]
        for error, said in ((urllib.error.URLError(OSError("no connection")), "The app cannot reach poe2db.tw. Is there an internet connection?"), (RuntimeError("Index incomplete (3 pages), old data stays."),) * 2):
            said = str(said)
            with self.assertRaises(type(error)):
                gamedata.update("1.0", [], source=mock.Mock(side_effect=error), pause=0)
            s = gamedata.status()
            self.assertEqual((s["checked"], s["failed"]["error"], len(gamedata.data()["pages"])), (loaded, said, 50))
        self.load(self.ONE)
        self.assertNotIn("failed", gamedata.status())

    def test_whoever_has_lost_the_runes_gets_them_back(self):
        """1.12.1 did not find them any more and reported each of them as removed."""
        self.load({})
        s = gamedata.status()
        s.pop("reader")
        wrong = {"time": OLD, "amount": 494, "errors": {}, "first_time": False, "changes": [{"part": "sockets", "kind": "removed", "name": "Rune 1"}]}
        mixed = {**wrong, "changes": [*wrong["changes"], {"part": "normal", "kind": "changed", "name": "Hale"}]}
        gamedata.set_status(**{**s, "reports": [wrong, mixed, *s["reports"]]})
        status = gamedata.status()
        status.pop("reader", None)
        (self.dir / "status.json").write_text(json.dumps(status), encoding="utf-8")
        self.assertEqual(gamedata.is_due("1.0"), "the app now reads more")
        self.assertEqual(self.load(self.SPLIT)["amount"], 0, "they are not new either")
        self.assertIsNone(gamedata.is_due("1.0"), "only once")
        self.assertEqual([(r["amount"], r["first_time"]) for r in gamedata.status()["reports"]], [(1, False), (0, True)])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_the_settings_say_which_data_is_in_use(self):
        app, uses = Path(gamedata.__file__).parent / "static" / "app.js", "The app uses the last loaded data"
        failed = {"time": "2026-01-02 09:00:00", "error": "timed out"}
        for state, sign, there, gone in (
                ({"checked": OLD}, "", "Up to date", uses),
                ({"checked": OLD, "failed": failed}, "!", f"{uses} from {OLD}.", "Up to date"),
                ({"checked": OLD, "failed": failed, "error": "timed out", "warnings": 2}, "!", "2 notes", "Not everything"),
                ({"checked": OLD, "old_pages": ["Body_Armours_str"]}, "!", f"could not be read: 1. {uses} there", "Up to date"),
                ({"checked": OLD, "missing_pages": ["Rings"]}, "!", "Their data is missing", uses),
                ({"failed": failed, "error": "timed out"}, "", "Not downloaded: timed out", uses)):
            with self.subTest(state=state):
                r = subprocess.run(["node", "-e", STATE, str(app), json.dumps(state)], capture_output=True, text=True, encoding="utf-8")
                shown, _, text = r.stdout.partition("|")
                self.assertEqual(shown, sign, r.stderr)
                self.assertIn(there, text)
                self.assertNotIn(gone, text)

    def test_a_strange_answer_while_looking_for_updates(self):
        for answer in STRANGE:
            with self.subTest(answer), mock.patch.object(updates, "look", lambda: updates_look("1.0.0", lambda url: answer)), \
                    mock.patch.object(server.translation, "report", lambda *a: None):
                server.look_for_update()  # no exception


    def test_a_page_that_is_not_from_the_source_does_not_count_as_loaded(self):
        class Answer(io.BytesIO):
            headers = {}
        for text, fine in (("<html>Log in to the Wi-Fi</html>", False), ("", False), ('<img src="https://cdn.poe2db.tw/x.webp">', True)):
            with self.subTest(text), mock.patch.object(gl.urllib.request, "urlopen", lambda *a, **k: Answer(text.encode())):
                if fine:
                    self.assertEqual(gl._fetch(gl.DB_URL + "de/Rings"), text)
                else:
                    self.assertRaises(OSError, gl._fetch, gl.DB_URL + "de/Rings")

    def test_gems_and_areas_are_renewed_and_stay_until_then(self):
        data = {"format": gl.FORMAT, "code": "de", "loaded": OLD, "words": {}, "words_en": {}, "names": {}, "stats": [], "tags": {}, "lines": [], "mods": [],
                "pages": ["Rings"], "skills": {}, "magic": {}, "classes": {}, "gems": {"Entangle": [["Alt", "Old"]]}, "places": {"Azak Bog": "Alter Name"},
                "more_names": [["Parieren", "Parry", "GEM", ""]], "item_pages": list(gl.ITEM_PAGES), "place_pages": list(gl.PLACE_PAGES), "place_tried": ["Azak Bog"]}
        gamedata._write("language-de.json", data)
        self.addCleanup(gl._CACHE.pop, "de", None)
        gl._CACHE.pop("de", None)
        fresh = {**{k: v for k, v in data.items() if k not in ("places", "place_pages", "place_tried", "more_names", "item_pages")}, "gems": {}, "pages": [], "loaded": server.now()}
        with mock.patch.object(gl, "build", lambda code, source: fresh):
            d = gl.load("de")
        self.assertEqual((d.data["gems"], d.data["places"]), (data["gems"], data["places"]))
        self.assertEqual((d.shown("Parry"), d.data.get("item_pages")), ("Parieren", None), "in use until the page is loaded again")

        def offline(url):
            raise OSError("no connection")
        self.assertEqual(gl.gem_lines(d, "Entangle", offline), [["Alt", "Old"]])
        gl.load_places(d, [], offline, 0)
        self.assertEqual((d.data["places"], d.data["place_pages"]), (data["places"], []))
        with mock.patch.object(gl, "gem_blocks", lambda page: [[(False, [page])]]):
            self.assertEqual(gl.gem_lines(d, "Entangle", lambda url: "Neu" if "/de/" in url else "New"), [["Neu", "New"]])
            self.assertEqual(gl.gem_lines(d, "Entangle", offline), [["Neu", "New"]])  # only once
        with mock.patch.object(gl, "read_places", lambda local, english: {"Azak Bog": "Neuer Name"}), mock.patch.object(gl, "gem_blocks", lambda page: []):
            gl.load_places(d, [], lambda url: "", 0)
        self.assertEqual(d.data["places"], {"Azak Bog": "Neuer Name"})


updates_look = updates.look


class DamagedData(Folder):
    def test_something_else_in_a_file(self):
        """It counts as not loaded yet. The list of bases is asked for on every page, so each of them ended with an error."""
        p = mock.patch.object(gamedata, "DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        for content in ("[]", "null", '"x"', '{"values"', ""):
            for name in ("names.json", "mods.json", "status.json", "supports.json"):
                (self.dir / name).write_text(content, encoding="utf-8")
            gamedata._KNOWN.clear()
            with self.subTest(content):
                self.assertEqual((gamedata.known_bases(), gamedata.data().get("pages"), gamedata.status(), gamedata.supports()), ({}, None, {}, {}))
            for name in ("index.json", "catalog.json"):
                (self.dir / name).write_text(content, encoding="utf-8")
            with self.subTest(images=content), mock.patch.multiple(images, DIR=self.dir, _index=None, _catalog=None):
                self.assertEqual((images.index(), images.catalog()), ({}, {"items": {}, "skills": {}}), "no picture was ever loaded again")

    def test_nothing_in_a_list_of_pictures(self):
        """{} ended with a KeyError and an entry without content with an AttributeError, for every picture."""
        there = {"file": "a.png"}
        for list_, found in ({}, {}), ({"items": None, "skills": None}, {}), ({"A": None, "B": there, "items": {"B": "b"}}, {"B": there, "items": {"B": "b"}}):
            for name in ("index.json", "catalog.json"):
                (self.dir / name).write_text(json.dumps(list_), encoding="utf-8")
            with self.subTest(list_), mock.patch.multiple(images, DIR=self.dir, _index=None, _catalog=None):
                self.assertEqual((images.index(), [images.catalog()[k] for k in ("items", "skills")]), (found, [found.get("items", {}), {}]))


class Patches(Folder):
    """The notes of a patch can be on poe2db before the game has it. On 2026-12-23 those of 1.0.1 were there 13 hours early, and the app took it for the version of the game."""
    LIVE = 1798059600

    def setUp(self):
        super().setUp()
        c = server.Paths(self.dir / "A")
        c.dir.mkdir()
        self.pages = {"": '<a href="/us/Version_1.0.1">x</a><a href="Version_1.0.0C">x</a><a href="/us/Version_1.0.0B">x</a>', "Version_1.0.0B": self.page("1.0.0b"),
                      "Version_1.0.0C": self.page("1.0.0c") + "<h2>1.0.0c Hotfix 5</h2><li>Fixed.</li>", "Version_1.0.1": self.page("1.0.1", f'<div>Tomorrow! <span data-countdown="{self.LIVE}" data-format="day">12h</span></div>')}
        self.asked, self.clock = [], self.LIVE - 3600

        def fetch(page):
            self.asked.append(page)
            return self.pages[page]
        for target, name, value in ((server, "C", c), (server, "PATCH_DIR", self.dir / "none"), (gamedata, "DIR", self.dir), (gamedata, "PAUSE_S", 0), (gamedata, "fetch", fetch), (server.time, "time", lambda: self.clock)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(server.STATUS)
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def page(version, above="", below=""):
        return f'<span data-countdown="1999999999"></span><h1>{version} Patch Notes</h1>{above}<h2>New</h2><li>Something.</li>{below}'

    def look(self, evaluated="1.0.0c", hotfix=5):
        server.write_json(server.C.patch_json, {"status": evaluated, "hotfix": hotfix})
        self.asked.clear()
        server.check_patch()
        return server.patch_status()

    def test_only_a_countdown_above_the_notes_counts(self):
        self.assertEqual([gamedata.goes_live(self.pages[p]) for p in ("Version_1.0.0C", "Version_1.0.1")], [0, self.LIVE])
        self.assertEqual([gamedata.goes_live(x) for x in ("", "<h1>1.0.1</h1>", self.page("1.0.1", below='<b data-countdown="1999999999">'), self.page("1.0.1", '<b data-countdown="soon">'))], [0] * 4)

    def test_before_and_after(self):
        s = self.look()
        at = server.datetime.fromtimestamp(self.LIVE).strftime("%Y-%m-%d %H:%M:%S")
        self.assertEqual((s["latest"], s["new"], s["coming"], server.patch_key()), ("1.0.0c Hotfix 5", [], {"name": "1.0.1", "time": at}, "1.0.0c"))
        with self.assertRaisesRegex(RuntimeError, "No new patch notes"):
            server.evaluate_patch()
        self.clock = self.LIVE  # nobody has to look again
        s = server.patch_status()
        self.assertEqual((s["latest"], [n["name"] for n in s["new"]], s["coming"], server.patch_key()), ("1.0.1", ["1.0.1"], None, "1.0.1"))

    def test_the_ai_knows_your_skills(self):
        """It evaluated the notes without them. Of very long notes it only got the lines about the build, so a change of your support was missing."""
        server.write_json(server.C.skills, {"skills": [{"name": "Entangle", "supports": [{"name": "Heft II"}, {"name": "Rapid Casting I"}]}, {"name": "Attrition", "supports": []}]})
        self.look("1.0.0b", 0)
        lines = ["Something else entirely."] * 2000 + ["Heft now has a lower multiplier.", "Attrition no longer builds up.", "Zenith was renamed."]
        sent = []
        with mock.patch.object(server, "patch_notes", lambda n: "\n".join(lines)), mock.patch.object(server, "ask_ai", lambda prompt, **k: sent.append(prompt) or {"answer": "# Patch status\n- x"}):
            server.evaluate_patch()
        self.assertIn("\n- Entangle: Heft II, Rapid Casting I\n- Attrition\n", sent[0])
        notes = sent[0].partition("# New patch notes\n")[2].partition("# Task")[0]
        self.assertIn("Heft now has a lower multiplier.\nAttrition no longer builds up.\n", notes)
        self.assertNotIn("Something else", notes)

    def test_evaluated_too_early(self):
        """1.14.2 did that. The newest patch is still the one the game has."""
        s = self.look("1.0.1", 0)
        self.assertEqual((s["status"], s["latest"], s["new"], s["coming"]["name"], server.patch_key()), ("1.0.1", "1.0.0c Hotfix 5", [], "1.0.1", "1.0.0c"))
        self.assertEqual(self.asked, ["", "Version_1.0.1", "Version_1.0.0C"], "no older ones than needed")
        self.clock = self.LIVE
        s = self.look("1.0.1", 0)
        self.assertEqual((s["latest"], s["new"], s["coming"], self.asked), ("1.0.1", [], None, ["", "Version_1.0.1"]))

    def test_a_new_player_has_not_evaluated_any(self):
        """The app never looked for patches then, so the newest one was “unknown” for them."""
        def look():
            self.asked.clear()
            server.check_patch()
            return server.patch_status()
        s = look()
        self.assertEqual((s["status"], s["latest"], s["coming"]["name"], server.patch_key()), (None, "1.0.0c Hotfix 5", "1.0.1", "1.0.0c"))
        self.assertEqual(self.asked, ["", "Version_1.0.1", "Version_1.0.0C"], "no older ones than needed")
        self.assertEqual([(n["name"], n["after"]) for n in s["new"]], [("1.0.0c Hotfix 5", None)], "the AI can start with it")
        self.assertIn("Something.", server.patch_notes(s["new"][0]))
        self.clock = self.LIVE
        s = look()
        self.assertEqual((s["latest"], [n["name"] for n in s["new"]], s["coming"], self.asked), ("1.0.1", ["1.0.1"], None, ["", "Version_1.0.1"]))

    def test_the_login_page_of_a_wifi(self):
        """It answers instead of every website, and the app said “Up to date”. Also if you have to sign in between two pages, and before a character is there."""
        login = "<h2>Welcome</h2><p>Please accept the terms.</p>"
        for page in ("", "Version_1.0.1"):
            for c in (server.C, None):
                with self.subTest(page, character=bool(c)), mock.patch.object(server, "C", c), mock.patch.dict(self.pages, {page: login}):
                    server.STATUS.pop("patch_error", None)
                    server.check_patch()
                    self.assertEqual(server.patches_live(), [])
                    self.assertIn("Wi-Fi", server.STATUS["patch_error"])
        with mock.patch.dict(self.pages, {"": login}), self.assertRaisesRegex(RuntimeError, "Wi-Fi"):
            server.evaluate_patch()  # it said that there are no new patch notes
        self.assertIsNone(self.look()["error"])

    def test_an_evaluated_version_the_start_page_does_not_name(self):
        self.pages[""] = '<a href="/us/Version_1.0.0B">x</a>'
        self.assertEqual((self.look()["latest"], self.asked), ("1.0.0c Hotfix 5", ["", "Version_1.0.0C"]))


class NewTree(unittest.TestCase):
    """GGG does not give every version a tag, so the app reads the names of the commits."""

    def look(self, *messages):
        answer = json.dumps([{"commit": {"message": m}} for m in messages]).encode()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gamedata, "DIR", Path(folder)), mock.patch.object(tree, "VERSION", "1.0.1"), \
                mock.patch.object(server.network, "urlopen", lambda *a, **k: io.BytesIO(answer)):
            return server.facts_tree()

    def test_versions(self):
        for messages, new in ((("1.0.1", "1.0.0c", "1.0.0 preview"), None), (("1.0.0c", "0.5.5h"), None), (("Update README.md", "1.0.1b", "1.0.1"), "1.0.1b"),
                              (("1.1.0 preview", "1.0.1"), "1.1.0"), (("1.0.10",), "1.0.10")):
            with self.subTest(messages):
                self.assertEqual(self.look(*messages), [f"GGG has released version {new}, the app uses 1.0.1"] if new else [])

    def test_an_export_without_versions_is_no_all_clear(self):
        with self.assertRaises(RuntimeError):
            self.look("Update README.md")

    def test_the_tree_comes_from_a_fixed_commit(self):
        self.assertRegex(tree.COMMIT, r"^[0-9a-f]{40}$")
        self.assertIn(f"/{tree.COMMIT}/", tree.SOURCE)


class Notes(Folder):
    """The mark on the settings tab goes when the player has seen what it is about, and comes back for something new."""
    RING = {"place": "Ring 1", "item": "Bond", "mod": "Hissing", "old": "(13-17)%", "new": "(15-18)%"}

    def setUp(self):
        super().setUp()
        p = mock.patch.object(gamedata, "DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def count(self):
        with mock.patch.object(server, "tree_version", dict):
            s = server.game_data_short()
        return s["warnings"], s["marks"]

    def test_seen_notes_stay_quiet_until_a_new_one_comes(self):
        gamedata.set_status(affected=[self.RING], facts=[{"topic": "Areas", "source": "x", "ok": False, "points": ["gone"]}, {"topic": "Bones", "source": "x", "ok": None, "points": ["?"]}])
        self.assertEqual(self.count(), (2, 2))
        shown = gamedata.marks(gamedata.status())
        gamedata.set_status(conflicts=[{"page": "Rings", "mod": "Hissing", "game": "20%", "data": "18%", "item": "Bond"}])  # comes in while the list is open
        gamedata.look_at(shown)
        self.assertEqual(self.count(), (1, 3))
        gamedata.look_at(gamedata.marks(gamedata.status()))
        self.assertEqual(self.count(), (0, 3))
        gamedata.set_status(affected=[{**self.RING, "new": "(16-19)%"}])  # the next patch
        self.assertEqual(self.count(), (1, 3))

    def test_old_marks_are_forgotten_and_strange_ones_ignored(self):
        gamedata.set_status(affected=[self.RING])
        gamedata.look_at(["nonsense", 7, None, {}, *gamedata.marks(gamedata.status())])
        self.assertEqual(len(gamedata.status()["seen"]), 1)
        gamedata.set_status(affected=[])
        gamedata.look_at([])
        self.assertEqual((gamedata.status()["seen"], self.count()), ([], (0, 0)))

    def test_a_file_that_is_being_read_is_replaced_a_moment_later(self):
        """Windows refused it: “Passive Tree could not be checked: [WinError 5]”."""
        gamedata.set_status(due=True)
        real, refused = os.replace, []

        def replace(*a):
            if len(refused) < 3:
                refused.append(a)
                raise PermissionError(13, "Access is denied")
            real(*a)
        with mock.patch.object(os, "replace", replace):
            gamedata.set_status(due=False)
        self.assertEqual((len(refused), gamedata.status()["due"]), (3, False))

    def test_threads_do_not_undo_the_changes_of_each_other(self):
        def write(n):
            for i in range(15):
                gamedata.set_status(**{f"{n}-{i}": True})
        threads = [threading.Thread(target=write, args=(n,)) for n in "abcd"]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum("-" in k for k in gamedata.status()), 60)

    def test_what_could_not_be_checked_is_said_and_tried_again(self):
        answers = {"Areas": OSError("no connection"), "Passive Tree": PermissionError(13, "in use", "C:/x/data.json"), "Bones": []}

        def check(topic):
            asked.append(topic)
            if isinstance(answers[topic], Exception):
                raise answers[topic]
            return answers[topic]
        asked = []
        with mock.patch.multiple(server, FACTS=[(t, "x", lambda t=t: check(t)) for t in answers], OFFLINE=False), mock.patch.object(server.translation, "report"):
            server.check_facts()
            s = server.game_data_short()
            self.assertEqual([(f["topic"], f["why"]) for f in s["unchecked"]], [
                ("Areas", "could not be checked: The app cannot reach x. Is there an internet connection?"), ("Passive Tree", "could not be checked: The app cannot use the file “data.json” right now. Does another program have it open?")])
            self.assertTrue(s["tree"]["failed"])
            asked.clear()
            answers["Passive Tree"] = []
            server.recheck_facts()
            self.assertEqual(asked, ["Areas", "Passive Tree"], "only these")
            s = server.game_data_short()
            self.assertEqual(([f["topic"] for f in s["unchecked"]], s["tree"]["failed"]), (["Areas"], False))
            answers["Areas"] = ["one is new"]
            server.recheck_facts()
            asked.clear()
            server.recheck_facts()
        self.assertEqual((asked, [(f["topic"], f["ok"]) for f in gamedata.status()["facts"]]), ([], [("Areas", False), ("Passive Tree", True), ("Bones", True)]))


class Tree(Folder):
    def setUp(self):
        super().setUp()
        for target, name, value in ((tree, "DIR", self.dir), (tree, "_COMPACT", None), (tree, "_GRAPH", None), (tree, "VERSION", "1.0.0"),
                                    (tree, "_RETRY", {"at": 0.0}), (tree, "_load", self.load), (tree.translation, "report", lambda *a: None)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(tree.node_ids.cache_clear)
        tree.node_ids.cache_clear()
        self.source, self.broken = tree_data(), None
        tree.ensure()
        tree.compact()
        tree.VERSION, self.source = "1.1.0", tree_data(first=11)  # ten nodes are gone, ten are new

    def load(self, rel, target):
        if rel == self.broken:
            raise urllib.error.URLError("no connection")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(PICTURE if rel.endswith(".webp") else json.dumps(self.source if rel == "data.json" else {}).encode())

    def test_a_new_version_replaces_the_stored_one(self):
        self.assertTrue(tree.outdated())
        tree.ensure()
        self.assertFalse(tree.outdated())
        self.assertEqual((tree.compact()["version"], "5" in tree.compact()["nodes"], "2505" in tree.compact()["nodes"]), ("1.1.0", False, True))
        self.assertEqual(tree.node_ids()["node2505"], "2505")
        self.assertFalse((self.dir / "new").exists())

    def test_the_app_says_which_tree_it_has_and_whether_it_is_the_newest(self):
        answers = []

        def commits(*a, **k):
            return io.BytesIO(json.dumps([{"commit": {"message": m}} for m in answers]).encode())
        with mock.patch.object(gamedata, "DIR", self.dir), mock.patch.object(server.network, "urlopen", commits), mock.patch.multiple(server, tree_texts=mock.Mock(), read_char=dict, OFFLINE=False):
            short = lambda: [server.tree_version()[k] for k in ("version", "wanted", "ok")]  # noqa: E731
            gamedata.set_status(facts=[{"topic": "Areas", "source": "x", "ok": True, "points": []}, {"topic": "Passive Tree", "source": "GGG", "ok": False, "points": ["GGG has released version 1.1.0, the app uses 1.0.0"]}],
                                tree_checked={"version": "1.0.0", "time": "2026-12-24 10:00:00"})
            self.assertEqual(short(), ["1.0.0", "1.1.0", None], "the new one is not there yet")
            answers[:] = ["1.1.0", "1.0.0"]
            server.load_tree()
            self.assertEqual(short(), ["1.1.0", "1.1.0", True], "compared again, the old note would be wrong now")
            self.assertEqual([f["topic"] for f in gamedata.status()["facts"]], ["Areas", "Passive Tree"])
            answers[:] = ["1.1.1"]
            server.load_tree()
            self.assertEqual(short()[2], True, "not with every start")
            server.check_facts("Passive Tree")
            self.assertEqual((short()[2], server.tree_version()["points"]), (False, ["GGG has released version 1.1.1, the app uses 1.1.0"]))

    def test_the_start_of_an_ascendancy_can_have_a_working_title(self):
        tree.VERSION, self.source = "1.0.0", tree_data()
        self.source["nodes"]["2"]["name"], self.source["classes"][0]["ascendancies"][0]["name"] = "Seer", "Oracle"  # as with “Brute” and Warbringer
        (self.dir / "data.json").write_text(json.dumps(self.source), encoding="utf-8")
        stored = {**json.loads((self.dir / "compact.json").read_text(encoding="utf-8")), "format": 3}  # of version 1.12.1
        stored["classes"][0]["ascendancies"][0]["name"] = "Seer"
        (self.dir / "compact.json").write_text(json.dumps(stored), encoding="utf-8")
        tree._COMPACT = None
        self.assertEqual((server.class_list(), tree.compact()["nodes"]["2"]["n"]), ([{"name": "Druid", "ascendancies": ["Oracle"]}], "Oracle"))
        for text, found in (("Druid / Oracle (Seer)", "Oracle"), ("Druid / Seer (Thrashing Vines)", "Oracle"), ("Druid / Seer", "Oracle"), ("Druid (Seer)", None), ("Druid", None)):
            self.assertEqual((tree.find_class(text)[1] or {}).get("name"), found, text)

    def test_a_witchhunter_is_no_witch(self):
        """The name of this ascendancy begins with that of another class: the tree began at the start of the Witch, and the setup showed one as well."""
        classes = [{"name": c, "start": c, "ascendancies": [{"id": a, "name": a, "start": a} for a in own]} for c, own in
                   (("Witch", ("Infernalist", "Blood Mage", "Lich", "Abyssal Lich")), ("Templar", ()), ("Mercenary", ("Tactician", "Witchhunter")))]
        with mock.patch.object(tree, "_COMPACT", {"nodes": {"1": {}}, "edges": [], "classes": classes}):
            for text, *found in (("Mercenary / Witchhunter", "Mercenary", "Witchhunter"), ("Mercenary / Witchhunter (Witch slayer)", "Mercenary", "Witchhunter"), ("Mercenary", "Mercenary", None),
                                 ("Witch / Blood Mage (Infernalist gone wrong)", "Witch", "Blood Mage"), ("Witch / Abyssal Lich", "Witch", "Abyssal Lich"), ("Witch / Lich", "Witch", "Lich"),
                                 ("Witch (Witchhunter)", "Witch", None), ("Witch (Blood Mage Comet)", "Witch", None), ("Witch(Lich)", "Witch", None), ("Templar", None, None), ("", None, None), (None, None, None)):
                self.assertEqual([x and x["name"] for x in tree.find_class(text)], found, text)
            self.assertEqual(server.class_parts({"class": "Mercenary / Witchhunter"}), ("Mercenary", "Witchhunter"))
            self.assertEqual([tree.in_name(x) for x in ("Witch (Blood Mage Comet)", "Witch / Lich (Blood Mage Comet)", "Witch (Tactician)", "Witch (Comet)", "Witch", "")], ["Blood Mage", None, None, None, None, None])

    def test_passives_that_need_others(self):
        """Node 4 is only there while 3 is allocated. A number that is no passive is a choice inside of one, which the app does not know."""
        tree.VERSION, self.source = "1.0.0", tree_data()
        for k, needs in (("4", [3]), ("6", [19007]), ("7", [5, 19007])):
            self.source["nodes"][k]["unlockConstraint"] = {"nodes": needs, "ascendancy": "Oracle"}
        (self.dir / "data.json").write_text(json.dumps(self.source), encoding="utf-8")
        (self.dir / "compact.json").unlink()
        tree._COMPACT = None
        self.assertEqual({k: v["u"] for k, v in tree.compact()["nodes"].items() if "u" in v}, {"4": ["3"]})
        self.assertEqual((tree.locked("4", {"2"}), tree.locked("4", {"3"}), tree.locked("6", set())), (True, False, False))

    def test_the_ai_learns_which_passives_need_others(self):
        """The order did not matter, it said, and the passive could be taken at once: it only knew the names of what is missing."""
        tree.VERSION, self.source = "1.0.0", tree_data()
        self.source["nodes"]["2"]["isAscendancyStart"] = True
        for k, name, needs in (("3", "Unseen", []), ("4", "Cower", [3]), ("5", "Bite", [3, 4])):
            self.source["nodes"][k].update(name=name, isNotable=True, ascendancyId="Druid1", **({"unlockConstraint": {"nodes": needs, "ascendancy": "Oracle"}} if needs else {}))
        (self.dir / "data.json").write_text(json.dumps(self.source), encoding="utf-8")
        (self.dir / "compact.json").unlink()
        tree._COMPACT = tree._GRAPH = None
        for have, cower, bite in (((), "Cower (only appears with Unseen)", "Bite (only appears with Unseen and Cower)"), (("3",), "Cower", "Bite (only appears with Cower)"), (("3", "4"), None, "Bite")):
            status = {**tree.empty(), "current": {"nodes": dict.fromkeys(have, "main"), "attributes": {}}, "target": {"nodes": dict.fromkeys("345", "main"), "attributes": {}}}
            text = tree.summary(status, "Druid / Oracle")
            self.assertIn("Missing notables/keystones of the target: " + ", ".join(filter(None, (bite, cower, "Unseen" if not have else None))) + "\n", text)
            lines = text.split("\n")
            self.assertEqual([z.partition(" [ascendancy point]: ")[0] for z in lines[lines.index("Next points towards the target, in this order:") + 1:]], [f"- {n}" for n in ("Unseen" if not have else None, cower, bite) if n])

    def test_damaged_files_are_like_none(self):
        """Without a network every tab only said that the tree is damaged, although the app works without it."""
        whole = (self.dir / "compact.json").read_bytes()
        said, again = [], (json.dumps(self.source), json.dumps(self.source).replace('"nodes"', '"nodes', 1), "")
        with mock.patch.object(tree.translation, "report", said.append), mock.patch.object(tree, "_load", side_effect=OSError("no connection")) as load:
            for data in again:
                tree._COMPACT = None
                (self.dir / "compact.json").write_bytes(whole[:len(whole) // 2])
                (self.dir / "data.json").write_text(data, encoding="utf-8")
                self.assertEqual((tree.there(), tree.there(), tree.existing()), (data == again[0],) * 3)
            self.assertEqual((load.call_count, len(said)), (0, 2), "each is said once, and nothing is loaded for a question like that")
            self.assertRaises(OSError, tree.compact)
        (self.dir / "data.json").write_text(again[1], encoding="utf-8")
        with mock.patch.object(tree, "_load", lambda rel, target: target.write_text(again[0], encoding="utf-8")):
            self.assertEqual(len(tree.compact()["nodes"]), len(json.loads(whole)["nodes"]), "loaded again, although its end looks right")
            self.assertTrue(tree.there())

    def test_no_passive_is_connected_with_itself(self):
        """As one is in the official tree. In a picture such a line is only the middle of its symbol: if that is light, the app took the way there for allocated."""
        tree.VERSION, self.source = "1.0.0", tree_data()
        self.source["nodes"]["5"]["out"].append("5")
        (self.dir / "data.json").write_text(json.dumps(self.source), encoding="utf-8")
        (self.dir / "compact.json").unlink()
        tree._COMPACT = tree._GRAPH = None
        self.assertEqual([e for e in tree.compact()["edges"] if e[0] == e[1]], [])
        self.assertEqual(tree.graph()["5"], {"4", "6"})

    def test_a_notable_that_holds_a_jewel(self):
        """Crystalline Phylactery of the Lich. The app only saw a socket: the notable was missing in the questions to the AI, in the history and among the differences."""
        tree.VERSION, self.source = "1.0.0", tree_data()
        self.source["nodes"]["2"]["isAscendancyStart"] = True
        self.source["nodes"]["3"].update(name="Crystalline Phylactery", isNotable=True, isJewelSocket=True, ascendancyId="Druid1", stats=["Can Socket a Jewel into the Phylactery"])
        self.source["nodes"]["5"].update(name="Jewel Socket", isJewelSocket=True)
        (self.dir / "data.json").write_text(json.dumps(self.source), encoding="utf-8")
        (self.dir / "compact.json").unlink()
        tree._COMPACT = tree._GRAPH = None
        K = tree.compact()["nodes"]
        self.assertEqual(([K[k]["t"] for k in "345"], [tree.holds_jewel(k) for k in "345"]), (["notable", "normal", "jewel"], [True, False, True]))
        now, empty = {"nodes": {"3": "main", "5": "main"}, "attributes": {}}, {"nodes": {}, "attributes": {}}
        text = tree.summary({"current": now, "target": empty, "targets": {}, "final_target": None}, "Druid / Oracle")
        self.assertIn("Ascendancy notables:\n- Crystalline Phylactery: Can Socket a Jewel into the Phylactery\n", text)
        self.assertIn("Jewel sockets allocated: 2", text)
        self.assertEqual(tree.change_text({}, now["nodes"], "Druid / Oracle"), "new: Crystalline Phylactery")

    def test_what_a_passive_costs_and_brings(self):
        tree.VERSION, self.source = "1.0.0", tree_data()
        for k, more in (("3", {"isFree": True}), ("4", {"isMultipleChoiceOption": True}), ("5", {"grantedPassivePoints": 1}), ("6", {"passivePointsGranted": -100, "weaponPassivePointsGranted": 100})):  # the last one only turns points into others
            self.source["nodes"][k].update(more)
        (self.dir / "data.json").write_text(json.dumps(self.source), encoding="utf-8")
        (self.dir / "compact.json").unlink()
        tree._COMPACT = None
        self.assertEqual({k: {f: v[f] for f in "fp" if f in v} for k, v in tree.compact()["nodes"].items() if "f" in v or "p" in v}, {"3": {"f": 1}, "4": {"f": 1}, "5": {"p": 1}})
        self.assertEqual((tree.points(["3", "4", "5", "6"]), tree.count_nodes(dict.fromkeys(("3", "5", "6"), "main"))["most"]), (2, 124))

    def with_classes(self) -> dict:
        """Two passives are different for a class and one for an ascendancy, as in the official tree since version 1.0."""
        tree.VERSION, self.source = "1.0.0", tree_data()
        self.source["nodes"]["3"].update(isNotable=True, name="Raw Power", icon="spell.png", stats=["20% increased [Spell] Damage"])
        self.source["nodes"]["4"].update(name="Spell Damage", icon="spell.png", stats=["8% increased [Spell] Damage"])
        self.source["skillOverrides"] = {"90": {"name": "Raw Destruction", "icon": "spell.png", "stats": ["[Minion|Minions] deal 16% increased Damage"]},
                                         "91": {"name": "Minion Damage", "icon": "minion.png", "stats": ["Minions deal 8% increased Damage"]}, "92": {"name": "Node 6", "stats": []}}
        self.source["classes"][0].update(overridePairs={"3": 90, "4": 91, "6": 92, "99999": 91}, ascendancies=[{"id": "Druid1", "name": "Oracle"}, {"id": "Druid2", "name": "Shaman", "overridePairs": {"4": 90}}])
        self.source["nodes"]["5"].update(isAscendancyStart=True, ascendancyId="Druid2", name="Shaman")
        (self.dir / "data.json").write_text(json.dumps(self.source), encoding="utf-8")
        stored = {**json.loads((self.dir / "compact.json").read_text(encoding="utf-8")), "format": 4}  # of version 1.15.0, without them
        (self.dir / "compact.json").write_text(json.dumps(stored), encoding="utf-8")
        tree._COMPACT = None
        return tree.compact()

    def test_passives_that_are_different_for_a_class(self):
        """A Witch has “Raw Destruction” in the game. The app showed everybody “Raw Power”, with other values and another picture."""
        stored = self.with_classes()
        self.assertEqual({own: sorted(x) for own, x in stored["by_class"].items()}, {"Druid": ["3", "4"], "Druid2": ["4"]}, "what is the same has no version of its own")
        for text, names in (("", ["Raw Power", "Spell Damage"]), ("Druid", ["Raw Destruction", "Minion Damage"]), ("Druid / Oracle", ["Raw Destruction", "Minion Damage"]), ("Druid / Shaman", ["Raw Destruction", "Raw Destruction"])):
            K = tree.passives(*tree.find_class(text))
            self.assertEqual([K[k]["n"] for k in "34"], names, text)
        self.assertEqual({f: K["3"][f] for f in ("i", "s", "t", "x")}, {"i": "spell.png", "s": ["Minions deal 16% increased Damage"], "t": "notable", "x": 3})
        self.assertIs(tree.passives(*tree.find_class("Druid")), tree.passives(*tree.find_class("Druid (Vines)")))
        status = {**tree.empty(), "current": {"nodes": {"4": "main"}, "attributes": {}}, "target": {"nodes": {"3": "main", "4": "main"}, "attributes": {}}}
        text = tree.summary(status, "Druid")
        self.assertIn("- Raw Destruction: Minions deal 16% increased Damage", text)
        self.assertIn("Small nodes in total: Minions deal 8% increased Damage", text)
        self.assertNotIn("Raw Power", text)
        self.assertEqual(tree.change_text({}, {"3": "main"}, "Druid / Oracle"), "new: Raw Destruction")

    def test_an_ascendancy_with_the_passives_of_another(self):
        """The Abyssal Lich has the passives of the Lich, some of them changed. The app did not know this ascendancy: no setup, no build and no code had it."""
        stored = self.with_classes()
        shaman = stored["classes"][0]["ascendancies"][1]
        self.assertEqual(shaman, {"id": "Druid2", "name": "Shaman", "start": "5"})
        self.source["nodes"]["6"].update(ascendancyId="Druid2")
        self.source["classes"][0]["ascendancies"].append({"id": "Druid2b", "name": "Wild Shaman", "overridePairs": {"6": 91}})
        d = tree._compress(self.source)
        self.assertEqual(d["classes"][0]["ascendancies"][1:], [shaman, {"id": "Druid2b", "name": "Wild Shaman", "start": "5"}])
        self.assertEqual({k: n["n"] for k, n in d["by_class"]["Druid2b"].items()}, {"5": "Wild Shaman", "6": "Minion Damage"})
        with mock.patch.object(tree, "_COMPACT", d), mock.patch.object(server, "OFFLINE", True):
            for text, found in (("Druid / Shaman", "Shaman"), ("Druid / Wild Shaman", "Wild Shaman"), ("Druid / Wild Shaman (Shaman of the Woods)", "Wild Shaman"), ("Druid / Shaman (Wild Shaman)", "Shaman")):
                self.assertEqual(tree.find_class(text)[1]["name"], found, text)
                self.assertEqual(tree.passives(*tree.find_class(text))["5"]["n"], found)
            self.assertIn("Wild Shaman", server.class_list()[0]["ascendancies"])
            self.assertEqual(server.build_file.class_of({"ascendancy": "Druid2b"}, None)[1]["name"], "Wild Shaman")
            with mock.patch.multiple(server, pob_more=lambda: (object(), {"problems": [], "stats": {}, "ignored": {}}, {"pending": 0}), C=mock.Mock()), mock.patch.object(tree, "read", lambda _: tree.empty()), \
                    mock.patch.object(server.CALCULATOR, "more", lambda *_, **__: None):
                for class_, asked in (("Druid / Shaman", 1), ("Druid / Wild Shaman", 1), ("Druid / Oracle", 0), ("Druid", 0)):
                    with mock.patch.object(server, "read_char", lambda c=class_: {"class": c}):
                        self.assertEqual(bool(server.pob_node("6")["pending"]), bool(asked), class_)

    def test_their_names_in_the_language_of_the_game(self):
        self.with_classes()
        there = {"nodes": {"3": ["Rohe Kraft", ["x"]], "4": ["Zauberschaden", ["y"]], "7": ["Knoten", []]}, "classes": {}}
        for texts, char, names in ((there, "Druid", [None, None]), (there, "", ["Rohe Kraft", "Zauberschaden"]), (there | {"by_class": {"Druid": {"3": ["Rohe Zerstörung", ["z"]]}}}, "Druid", ["Rohe Zerstörung", None])):
            with mock.patch.multiple(server, dictionary=lambda: object(), read_char=lambda c=char: {"class": c}), mock.patch.object(server.game_language, "tree_texts", lambda *_, x=texts: x):
                found = server.tree_texts()["nodes"]
                self.assertEqual([found["3"][0] if "3" in found else None, found["4"][0] if "4" in found else None, found["7"][0]], [*names, "Knoten"], "English is better than the name of another passive")
                self.assertEqual(server.node_name("4"), names[1] or "Minion Damage")

    def test_the_page_opens_without_the_data_for_a_new_short_form(self):
        tree.VERSION = "1.0.0"
        (self.dir / "compact.json").write_text('{"nodes": {"1": {}}, "format": 1}', encoding="utf-8")
        (self.dir / "data.json").unlink()
        tree._COMPACT, char = None, {"class": "Druid / Seer"}
        for error in (OSError("no connection"), ValueError("not the tree")):
            with self.subTest(error), mock.patch.object(tree, "_load", mock.Mock(side_effect=error)):
                self.assertEqual(server.right_ascendancy(char), char)

    def test_several_requests_at_once_after_an_update_of_the_app(self):
        tree.VERSION, writing, found = "1.0.0", tree._write_compact, []

        def slowly(d):
            found.append("written")
            time.sleep(.05)
            writing(d)
        (self.dir / "compact.json").write_text('{"nodes": {"1": {}}, "format": 1}', encoding="utf-8")
        tree._COMPACT, gate = None, threading.Barrier(4)
        with mock.patch.object(tree, "_write_compact", slowly):
            threads = [threading.Thread(target=lambda: (gate.wait(), found.append(len(tree.compact()["nodes"])))) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(found, ["written", 2500, 2500, 2500, 2500])

    def test_the_old_one_stays_if_anything_is_missing(self):
        before = (self.dir / "data.json").read_bytes()
        for self.broken in ("data.json", "assets/frame.webp"):
            tree._RETRY["at"] = 0.0
            tree.ensure()
            self.assertEqual((tree.compact()["version"], "5" in tree.compact()["nodes"], (self.dir / "data.json").read_bytes() == before), ("1.0.0", True, True))
        self.broken, self.source = None, {"nodes": {}, "groups": {}, "classes": [], "min_x": 0, "min_y": 0, "max_x": 0, "max_y": 0}
        tree._RETRY["at"] = 0.0
        tree.ensure()
        self.assertEqual(tree.compact()["version"], "1.0.0")

    def test_saved_trees_lose_only_the_nodes_that_are_gone(self):
        saved = self.dir / "saved.json"
        saved.write_text(json.dumps({"current": {"nodes": {"5": "main", "20": "main"}, "log": {"lost": ["7", "22"]}}, "target": {"nodes": {"6": "main", "21": "set1"}, "levels": {"6": [[1, 9, "main"]]}},
                                     "targets": {"act1": {"nodes": {"7": "main"}}}}), encoding="utf-8")
        self.assertEqual(len(tree.read(saved)["current"]["nodes"]), 2)
        tree.ensure()
        d = tree.read(saved)
        self.assertEqual((d["current"]["nodes"], d["target"]["nodes"], d["targets"]["act1"]["nodes"]), ({"20": "main"}, {"21": "set1"}, {}))
        self.assertEqual(d["current"]["log"]["lost"], ["22"], "points of the game log without a connection: one that is gone stopped every new one")
        tree.overview(d, "Druid / Oracle", "final", 40)
        self.assertIn("1 main points", tree.summary(d, "Druid / Oracle", 3, 40))

    def test_a_damaged_file_is_loaded_again(self):
        tree.VERSION, self.source = "1.0.0", tree_data()
        for n in ("data.json", "compact.json"):
            (self.dir / n).write_text('{"nodes": {"1"', encoding="utf-8")
        tree._COMPACT = None
        self.assertEqual(len(tree.compact()["nodes"]), 2500)

    def test_a_damaged_picture_is_loaded_again(self):
        tree.VERSION, picture, names = "1.0.0", self.dir / "assets/frame.webp", self.dir / "assets/frame.json"
        for damaged in (b"", PICTURE[:-1], bytes(len(PICTURE))):
            picture.write_bytes(damaged)
            names.write_bytes(b'{"frames": {')
            tree.ensure()
            self.assertEqual((picture.read_bytes(), names.read_bytes()), (PICTURE, b"{}"))

    def test_half_a_picture_does_not_count_as_loaded(self):
        for part, there in ((PICTURE[:-1], False), (b"<html>", False), (PICTURE, True)):
            with mock.patch.object(tree.network, "urlopen", lambda request, timeout: io.BytesIO(part)):  # noqa: B023 - used right away
                try:
                    LOAD("assets/frame.webp", self.dir / "new.webp")
                except ValueError:
                    pass
            self.assertEqual((self.dir / "new.webp").exists(), there)


if __name__ == "__main__":
    unittest.main()
