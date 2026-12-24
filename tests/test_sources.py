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
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import game_language as gl  # noqa: E402
import gamedata  # noqa: E402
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
new Function('L', 'LS', 'esc', 'shortTime', '$', 'S', 'loadGameData', 'loadDrops', code.match(/^function renderPatch[^]*?^}/m)[0] + '; renderPatch();')(L, x => x, String, x => x, $, { game_data: JSON.parse(state) }, () => 0, () => 0);
console.log(box['#settings-new'].textContent + '|' + box['#sd-info'].innerHTML);
"""
STRANGE = [b"", b"<html>Log in to the Wi-Fi</html>", b"[]", b"{}", b"null", b'[1, null, "x"]', b'{"a": [1, 2], "b": null}']


def tree_data(first: int = 1) -> dict:
    """A tree of 2,500 nodes in a row, the first one is the start of the Druid."""
    nodes = {str(i): {"x": i, "y": 0, "name": f"Node {i}", "group": 1, "orbit": 0, "id": f"node{i}", "in": [], "out": [str(i + 1)] if i < first + 2499 else []} for i in range(first, first + 2500)}
    nodes[str(first)]["classStartIndex"] = [0]
    nodes[str(first + 1)].update(isAscendancyStart=True, ascendancyId="Druid1", name="Oracle")
    return {"min_x": 0, "min_y": 0, "max_x": 9, "max_y": 9, "groups": {"1": {"x": 0, "y": 0}}, "nodes": nodes,
            "edges": [{"from": i, "to": i + 1} for i in range(first, first + 2499)],
            "classes": [{"name": "Druid", "ascendancies": [{"id": "Druid1", "name": "Oracle"}]}]}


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
        with mock.patch.multiple(gamedata, page_list=lambda text: pages, read_bases=lambda text, s: {}, read_page=read_page, BASE_PAGES=()):
            gamedata.update("1.0", [], source=lambda s: s, pause=0)
        app = Path(gamedata.__file__).parent / "static" / "app.js"
        r = subprocess.run(["node", "-e", REPORT, str(app), json.dumps(gamedata.status())], capture_output=True, text=True, encoding="utf-8")
        self.assertIn("Not readable, old data stays: Page_7<", r.stdout, r.stderr)

    MOD = {"Name": "Hale", "ModGenerationTypeID": 1, "Level": 1, "ModFamilyList": ["Life"], "str": "+12 to maximum Life"}

    def load(self, runes: dict, pages: int = 50) -> dict:
        """Loads all pages. runes: {name of the list on the page: [names of the runes]}"""
        text = "new ModsView(" + json.dumps({"normal": [self.MOD], **{k: [{"Name": f"<a>{n}</a>", "str": f"+10% {n}"} for n in v] for k, v in runes.items()}}) + ");"
        with mock.patch.multiple(gamedata, page_list=lambda text: [f"Page_{i}" for i in range(pages)], read_bases=lambda text, s: {}, BASE_PAGES=()):
            return gamedata.update("1.0", [], source=lambda s: text, pause=0)

    RUNES = [f"Rune {i}" for i in range(8)]
    SPLIT = {"Idol": ["Fox Idol"], "Rune": RUNES[::-1], "SoulCore": ["Soul Core of Tacati"], "UniqueRune": ["Carved Cunning"], "AbyssalEye": ["Amanamu's Gaze"]}
    ONE = {"socketable": [*RUNES, "Fox Idol", "Soul Core of Tacati", "Carved Cunning", "Amanamu's Gaze"]}

    def test_the_runes_in_their_new_lists(self):
        """Since 22 December 2026 poe2db has a list for every kind of rune, with the same content."""
        self.assertTrue(self.load(self.ONE)["first_time"])
        r = self.load(self.SPLIT)
        self.assertEqual((r["errors"], r["amount"], len(gamedata.data()["pages"]["Page_1"]["sockets"])), ({}, 0, 12))
        less = self.load({**self.SPLIT, "Idol": []})["changes"]
        self.assertEqual([(c["name"], c["kind"], len(c["pages"])) for c in less], [("Fox Idol", "removed", 50)], "a real change is still reported")

    def test_a_list_that_is_gone_is_no_change_of_the_game(self):
        self.load(self.ONE)
        with self.assertRaisesRegex(RuntimeError, "only 0 instead of 12 mods.*old data stays"):
            self.load({"AnotherName": self.RUNES})
        self.assertEqual(len(gamedata.data()["pages"]["Page_1"]["sockets"]), 12)

    def test_the_app_says_that_it_uses_old_data(self):
        """The old data stays in use, and the player sees that, also after a restart, until loading works again."""
        self.load(self.ONE)
        loaded = gamedata.status()["checked"]
        for error in (urllib.error.URLError("no connection"), RuntimeError("Index incomplete (3 pages), old data stays.")):
            with self.assertRaises(type(error)):
                gamedata.update("1.0", [], source=mock.Mock(side_effect=error), pause=0)
            s = gamedata.status()
            self.assertEqual((s["checked"], s["failed"]["error"], len(gamedata.data()["pages"])), (loaded, str(error), 50))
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
                "place_pages": list(gl.PLACE_PAGES), "place_tried": ["Azak Bog"]}
        gamedata._write("language-de.json", data)
        self.addCleanup(gl._CACHE.pop, "de", None)
        gl._CACHE.pop("de", None)
        fresh = {**{k: v for k, v in data.items() if k not in ("places", "place_pages", "place_tried")}, "gems": {}, "pages": [], "loaded": server.now()}
        with mock.patch.object(gl, "build", lambda code, source: fresh):
            d = gl.load("de")
        self.assertEqual((d.data["gems"], d.data["places"]), (data["gems"], data["places"]))

        def offline(url):
            raise OSError("no connection")
        self.assertEqual(gl.gem_lines(d, "Entangle", offline), [["Alt", "Old"]])
        gl.load_places(d, [], offline, 0)
        self.assertEqual((d.data["places"], d.data["place_pages"]), (data["places"], []))
        with mock.patch.object(gl, "gem_box", lambda page: [[page]]):
            self.assertEqual(gl.gem_lines(d, "Entangle", lambda url: "Neu" if "/de/" in url else "New"), [["Neu", "New"]])
            self.assertEqual(gl.gem_lines(d, "Entangle", offline), [["Neu", "New"]])  # only once
        with mock.patch.object(gl, "read_places", lambda local, english: {"Azak Bog": "Neuer Name"}), mock.patch.object(gl, "gem_box", lambda page: []):
            gl.load_places(d, [], lambda url: "", 0)
        self.assertEqual(d.data["places"], {"Azak Bog": "Neuer Name"})


updates_look = updates.look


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

    def test_without_a_character_or_a_version(self):
        self.pages[""] = "<p>nothing</p>"
        for c in (server.C, None):
            with mock.patch.object(server, "C", c):
                server.check_patch()
            self.assertEqual((server.patches_live(), server.STATUS.get("patch_error")), ([], None))

    def test_an_evaluated_version_the_start_page_does_not_name(self):
        self.pages[""] = '<a href="/us/Version_1.0.0B">x</a>'
        self.assertEqual((self.look()["latest"], self.asked), ("1.0.0c Hotfix 5", ["", "Version_1.0.0C"]))


class NewTree(unittest.TestCase):
    """GGG does not give every version a tag, so the app reads the names of the commits."""

    def look(self, *messages):
        answer = json.dumps([{"commit": {"message": m}} for m in messages]).encode()
        with mock.patch.object(tree, "VERSION", "1.0.1"), mock.patch.object(server.network, "urlopen", lambda *a, **k: io.BytesIO(answer)):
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
        answers = {"Areas": OSError("no connection"), "Passive Tree": PermissionError("in use"), "Bones": []}

        def check(topic):
            asked.append(topic)
            if isinstance(answers[topic], Exception):
                raise answers[topic]
            return answers[topic]
        asked = []
        with mock.patch.multiple(server, FACTS=[(t, "x", lambda t=t: check(t)) for t in answers], OFFLINE=False), mock.patch.object(server.translation, "report"):
            server.check_facts()
            s = server.game_data_short()
            self.assertEqual([(f["topic"], f["why"]) for f in s["unchecked"]], [("Areas", "could not be checked: no connection"), ("Passive Tree", "could not be checked: in use")])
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
        target.write_text(json.dumps(self.source if rel == "data.json" else {}), encoding="utf-8")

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
        saved.write_text(json.dumps({"current": {"nodes": {"5": "main", "20": "main"}}, "target": {"nodes": {"6": "main", "21": "set1"}, "levels": {"6": [[1, 9, "main"]]}},
                                     "targets": {"act1": {"nodes": {"7": "main"}}}}), encoding="utf-8")
        self.assertEqual(len(tree.read(saved)["current"]["nodes"]), 2)
        tree.ensure()
        d = tree.read(saved)
        self.assertEqual((d["current"]["nodes"], d["target"]["nodes"], d["targets"]["act1"]["nodes"]), ({"20": "main"}, {"21": "set1"}, {}))
        tree.overview(d, "Druid / Oracle", "final", 40)
        self.assertIn("1 main points", tree.summary(d, "Druid / Oracle", 3, 40))

    def test_a_damaged_file_is_loaded_again(self):
        tree.VERSION, self.source = "1.0.0", tree_data()
        for n in ("data.json", "compact.json"):
            (self.dir / n).write_text('{"nodes": {"1"', encoding="utf-8")
        tree._COMPACT = None
        self.assertEqual(len(tree.compact()["nodes"]), 2500)


if __name__ == "__main__":
    unittest.main()
