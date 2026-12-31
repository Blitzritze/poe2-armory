"""Deleting characters: the folder goes to the recycle bin (here to a folder next to it) and comes back from there. Creating new ones."""
import contextlib
import json
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import characters  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402


class Profiles(unittest.TestCase):
    def setUp(self):
        self.old = (server.BASE, server.C, characters.recycle, dict(server.STATUS))
        self.base, self.bin = Path(tempfile.mkdtemp()).resolve(), Path(tempfile.mkdtemp()).resolve()  # on GitHub it is a short name, RUNNER~1
        for n in ("A", "B", "C"):
            shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.base / n)
        characters.write_index(self.base, {"active": "A", "profiles": [{"folder": n, "created": ""} for n in "ABC"]})
        server.BASE, server.C = self.base, server.Paths(self.base / "A")
        characters.recycle = lambda folder: shutil.move(folder, self.bin / folder.name)

    def tearDown(self):
        server.BASE, server.C, characters.recycle, status = self.old
        server.STATUS.clear()
        server.STATUS.update(status)
        shutil.rmtree(self.base)
        shutil.rmtree(self.bin)

    def list(self):
        return "".join(p["folder"].lower() if not p["active"] else p["folder"] for p in characters.profiles(self.base))


class Delete(Profiles):
    def test_another_character(self):
        server.delete_profile("B")
        self.assertEqual((self.list(), (self.bin / "B" / "character.json").exists(), (self.base / "B").exists()), ("Ac", True, False))

    def test_active_character(self):
        server.delete_profile("A")
        self.assertEqual((self.list(), server.C.dir.name), ("Bc", "B"))

    def test_the_last_one_stays(self):
        server.delete_profile("A")
        server.delete_profile("B")
        with self.assertRaises(RuntimeError):
            server.delete_profile("C")
        self.assertTrue((self.base / "C" / "character.json").exists())

    def test_only_folders_of_the_list(self):
        (self.base / "docs").mkdir()
        for name in ("docs", "", ".", "..", "../" + self.bin.name, "a/../B", str(self.bin)):
            with self.assertRaises(RuntimeError):
                server.delete_profile(name)
        self.assertEqual((self.list(), (self.base / "docs").exists(), self.bin.exists()), ("Abc", True, True))

    def test_put_back(self):
        server.delete_profile("B")
        shutil.move(self.bin / "B", self.base / "B")
        self.assertEqual(self.list(), "Acb")
        self.assertEqual(characters.index(self.base)["deleted"], [])

    def test_a_full_disk(self):
        """The folder was in the recycle bin and the character gone, and the page only said “No space left on device”."""
        full = mock.Mock(side_effect=OSError(28, "No space left on device", "C:/x/armory-profiles.json"))
        with mock.patch.object(characters, "write_index", full), self.assertRaises(RuntimeError) as e, mock.patch.object(server.translation, "report") as log:
            server.delete_profile("B")
        for part in ("Briarwen", "is in the recycle bin", "The disk is full"):
            self.assertIn(part, str(e.exception))
        self.assertIn("Profile deleted", log.call_args[0][0])
        self.assertEqual((self.list(), (self.bin / "B").exists()), ("Ac", True), "the list is right without the note")
        characters.set_up(self.base, None)
        self.assertEqual(self.list(), "Ac", "after a start as well")
        shutil.move(self.bin / "B", self.base / "B")
        self.assertEqual(self.list(), "Abc", "put back")

    def test_a_full_disk_and_the_active_character(self):
        """The app has to switch first, and cannot. So nothing has happened."""
        with mock.patch.object(characters, "write_index", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            server.delete_profile("A")
        self.assertEqual((self.list(), server.C.dir.name, any(self.bin.iterdir())), ("Abc", "A", False))

    def test_a_level_up_with_any_ascendancy(self):
        name = server.read_char()["name"]
        for level, who in enumerate(("Druid", "Blood Mage", "Smith of Kitava"), 41):
            server.game_log_lines([f"2026/12/20 10:00:00 1000 abc [INFO Client 1] : {name} ({who}) is now level {level}"], False)
            self.assertEqual(server.read_char()["level"], level, who)

    def test_the_ascendancy_out_of_the_game_log(self):
        """You only get it in act 2, when the setup is long finished."""
        name, line = server.read_char()["name"], "2026/12/20 10:00:00 1000 abc [INFO Client 1] : {} ({}) is now level {}"
        parts = lambda char: tuple(re.match(r"(\w+)(?: / ([\w ]+))?", char.get("class", "")).groups(""))  # noqa: E731
        with mock.patch.object(server, "class_parts", parts), mock.patch.object(server, "class_list", lambda: [{"name": "Huntress", "ascendancies": ["Amazon", "Ritualist"]}]):
            for before, who, after in (("Huntress", "Huntress", "Huntress"), ("Huntress", "Oracle", "Huntress"), ("Huntress", "Ritualist", "Huntress / Ritualist"), ("Huntress / Amazon", "Ritualist", "Huntress / Amazon")):
                with self.subTest(before=before, who=who):
                    server.write_json(server.C.character, {**server.read_char(), "class": before, "level": 30, "build": {}})
                    server.game_log_lines([line.format(name, who, 30)], False)
                    self.assertEqual(server.read_char()["class"], after)
            server.write_json(server.C.character, {**server.read_char(), "class": "Huntress", "build": {"name": "Spear"}})
            words = mock.Mock(classes={"ritualistin": "Ritualist"})
            with mock.patch.object(server, "language_of_game", lambda: "de"), mock.patch.object(server, "dictionary", lambda: words), mock.patch.object(server, "area_in_english", lambda n, *a: n):
                server.game_log_lines(["2026/12/20 10:00:00 1000 abc [INFO Client 1] : " + f"{name} (Ritualistin) ist jetzt Stufe 31"], False)
            self.assertEqual((server.read_char()["class"], server.read_char()["level"]), ("Huntress / Ritualist (Spear)", 31), "the name of the build stays")
        self.assertIn("Ascendancy: Ritualist (from the game log)", server.read(server.C.history))

    def test_not_while_the_ai_is_working(self):
        server.STATUS["ai_active"] = True
        with self.assertRaises(RuntimeError):
            server.delete_profile("A")
        self.assertEqual(self.list(), "Abc")

    def test_folder_in_use(self):
        def recycle(folder):
            raise RuntimeError("in use")
        characters.recycle = recycle
        with self.assertRaises(RuntimeError):
            server.delete_profile("B")
        self.assertEqual(self.list(), "Abc", "the character stays in the list if the folder is still there")


    def test_the_last_two_from_two_pages(self):
        """One of them stays."""
        server.delete_profile("A")
        move = characters.recycle
        characters.recycle = lambda folder: (time.sleep(.1), move(folder))  # Windows needs a moment, and the other page asks in the meantime

        def delete(folder):
            with contextlib.suppress(RuntimeError):
                server.delete_profile(folder)
        pages = [threading.Thread(target=delete, args=(folder,)) for folder in "BC"]
        for t in pages:
            t.start()
        for t in pages:
            t.join()
        self.assertEqual(len(characters.profiles(self.base)), 1)


class WhileTheAiAnswers(Profiles):
    """The log reports another character. That was dropped until its next level-up or death, and what you copied replaced gear of the old one."""
    RING = "Item Class: Rings\r\nRarity: Rare\r\n{}\r\nRuby Ring\r\n--------\r\nRequires: Level 12\r\n--------\r\nItem Level: 20\r\n--------\r\n{{ Prefix Modifier }}\r\n+24 to maximum Life"

    def setUp(self):
        super().setUp()
        for n in "ABC":
            c = server.Paths(self.base / n).character
            server.write_json(c, {**server.read_json(c, {}), "name": f"Hero{n}", "level": 40})
            server.Paths(self.base / n).drops.unlink(missing_ok=True)
        server.STATUS.update(dict.fromkeys((*server.MODES, "gem_mode", "gear_mode", "ai_active", "waiting_for", "note", "last"), None), ai_active=0)
        server.WAITING.clear()

    def log(self, *lines):
        server.game_log_lines(["2026/12/20 10:00:00 1000 abc [INFO Client 1] " + z for z in lines], True)

    def level(self, who, level):
        self.log(f": Hero{who} (Druid) is now level {level}")

    def copy(self, name):
        text = self.RING.format(name)
        if not server.comes_later("item", text):
            server.take_copied(text)

    def answered(self, work):
        work.__exit__(None, None, None)
        end = time.monotonic() + 10
        while (server.STATUS["waiting_for"] or server.CHANGING.locked()) and time.monotonic() < end:
            time.sleep(.01)

    def loot(self):
        out = {}
        for n in "ABC":
            with server.as_character(server.Paths(self.base / n)):
                out[n] = [poeitem.parse(d["text"])["name"] for d in server.read_drops()]
        return out

    def test_the_change_comes_after_the_answer(self):
        gear, one, two = server.read(self.base / "A" / "gear.txt"), server.ai_at_work(), server.ai_at_work()
        one.__enter__(), two.__enter__()
        server.gear_mode(True)
        self.level("B", 41)
        self.assertEqual((self.list(), server.STATUS["waiting_for"], server.STATUS["gear_mode"]), ("Abc", "HeroB", False), "it waits, and the mode was for the old character")
        self.copy("Doom Hold")
        self.level("B", 42)
        with self.assertRaisesRegex(RuntimeError, "Please wait for the answer"):
            server.switch_profile("C")  # a click
        one.__exit__(None, None, None)
        self.assertEqual((self.list(), self.loot()), ("Abc", {"A": [], "B": [], "C": []}), "not before the last answer")
        self.answered(two)
        self.assertEqual((self.list(), server.read_char()["level"], server.STATUS["waiting_for"]), ("aBc", 42, None))
        self.assertEqual((self.loot(), server.read(self.base / "A" / "gear.txt")), ({"A": [], "B": ["Doom Hold"], "C": []}, gear))

    def test_the_last_one_counts(self):
        for last, active in (("C", "abC"), ("A", "Abc")):
            with self.subTest(last):
                server.switch_profile("A")
                work = server.ai_at_work()
                work.__enter__()
                self.level("B", 43)
                self.copy("Doom Hold")
                self.log(f": Hero{last} has been slain.")
                self.copy("Pain Grip")
                self.answered(work)
                self.assertEqual((self.list(), server.read_json(self.base / "B" / "character.json", {})["level"]), (active, 43))
                self.assertEqual({k: v for k, v in self.loot().items() if v}, {"B": ["Doom Hold"], last: ["Pain Grip"]})
            for n in "ABC":
                server.Paths(self.base / n).drops.unlink(missing_ok=True)

    def test_a_mode_switched_on_while_it_waits(self):
        work = server.ai_at_work()
        work.__enter__()
        self.level("B", 41)
        server.STATUS["keep_mode"] = True
        self.copy("Doom Hold")
        self.answered(work)
        self.assertEqual((self.loot()["B"], [poeitem.parse(k["text"])["name"] for k in server.read_kept()][-1], server.STATUS["keep_mode"]), ([], "Doom Hold", True))

    def test_the_app_ends_or_the_character_is_deleted(self):
        for deleted in (False, True):
            work = server.ai_at_work()
            work.__enter__()
            self.level("B", 41)
            self.copy("Doom Hold")
            if deleted:
                server.delete_profile("B")
                self.answered(work)
                self.assertEqual((self.list(), self.loot()["A"]), ("Ac", []))
            else:
                server.keep_waiting_items()
                self.assertEqual((self.list(), self.loot()), ("Abc", {"A": [], "B": ["Doom Hold"], "C": []}))
                self.answered(work)
                server.switch_profile("A")


class Start(Profiles):
    def test_the_folders_were_changed_by_hand(self):
        """Renamed or deleted in the Explorer: if not a single folder of the list was left, the app ended at every start without a word."""
        shutil.move(self.base / "A", self.bin / "A")
        self.assertEqual((characters.set_up(self.base, None).name, self.list()), ("B", "Bc"))
        for n in "BC":
            shutil.move(self.base / n, self.bin / n)
        shutil.copytree(self.bin / "B", self.base / "Druid")
        self.assertEqual((characters.set_up(self.base, None).name, self.list()), ("Druid", "Druid"))
        shutil.move(self.base / "Druid", self.bin / "Druid")
        (self.base / "docs").mkdir()
        new = characters.set_up(self.base, None)
        self.assertEqual((new.name, characters._read_json(new / "character.json", {})["class"], self.list()), ("New character", "", "New character"))
        shutil.move(self.bin / "C", self.base / "C")  # put back from the recycle bin
        self.assertEqual((characters.set_up(self.base, None).name, self.list()), ("New character", "cNew character"))


    def test_a_new_folder_with_the_name_of_one_that_is_gone(self):
        """The only character is still called “New character”, as after every installation, and its folder is deleted by hand. The new one gets the same name."""
        for n in "ABC":
            shutil.move(self.base / n, self.bin / n)
        for _ in range(2):
            shutil.rmtree(characters.set_up(self.base, None))
        characters.set_up(self.base, None)
        self.assertEqual(self.list(), "New character")
        with self.assertRaisesRegex(RuntimeError, "This is your only character"):
            server.delete_profile("New character")


class Options(Profiles):
    """Wrong ones started another character without a word, or ended with an error of Python."""
    def read(self, *args):
        with mock.patch.object(sys, "argv", ["server.py", *args]), mock.patch.object(server, "MAIN_DIR", self.base), mock.patch.object(server, "_LANGUAGE", "en"):
            o = server.start_options()
        return o.port, str(server.BASE.relative_to(self.base.parent)), Path(o.folder).name if o.folder else None

    def refused(self, *args):
        with self.assertRaises(SystemExit) as e:
            self.read(*args)
        return str(e.exception)

    def test_ports(self):
        for n in ("0", "65536", "-1", "abc", "", "8737.5"):
            self.assertEqual(self.refused("--port", n), f"--port needs a number from 1 to 65535, not “{n}”.")
        self.assertEqual([self.read("--port", n)[0] for n in ("1", "8737", "65535")] + [self.read()[0]], [1, 8737, 65535, 8737])
        self.assertEqual((len(server.ports_from(8737)), list(server.ports_from(65530)), list(server.ports_from(65535))), (server.PORTS, list(range(65530, 65536)), [65535]), "there are none behind the last one")

    def test_a_folder_that_is_not_there(self):
        (self.base / "docs").mkdir()
        for folder in ("Nobody", str(self.base / "Nobody"), str(self.base / "docs"), "docs", str(self.base / "x" / "A")):
            self.assertEqual(self.refused("--folder", folder), f"There is no character folder “{folder}”. In {self.base} there are: A, B, C.")
            self.assertEqual(self.refused("--base", str(self.base), "--folder", folder), f"There is no character folder “{folder}”. In {self.base} there are: A, B, C.")
        self.assertEqual(self.list(), "Abc", "and it does not come into the list")
        self.assertEqual(self.refused("--base", str(self.bin), "--folder", "A"), f"There is no character folder “A”, and there is none at all in {self.bin}.")

    def test_a_folder_that_is_there(self):
        for args in (("--folder", str(self.base / "B")), ("--folder", "B"), ("--base", str(self.base), "--folder", "B"), ("--base", str(self.base), "--folder", str(self.base / "B"))):
            self.assertEqual(self.read(*args), (8737, self.base.name, "B"), args)
        (self.base / "Fresh").mkdir()
        self.assertEqual(self.read("--folder", "")[2], None, "as if it was not given")
        self.assertEqual(self.read("--folder", str(self.base / "Fresh"))[2], "Fresh", "an empty one becomes a new character, as before")

    def test_a_base_that_is_not_there(self):
        self.assertEqual(self.refused("--base", str(self.base / "x")), f"Folder not found: {self.base / 'x'}")
        self.assertEqual(self.read("--base", str(self.bin))[1], self.bin.name)

    def test_other_options(self):
        self.assertEqual(self.refused("--prot", "5"), "The app does not understand how it was started: unrecognized arguments: --prot 5")
        self.assertEqual(self.refused("--port"), "The app does not understand how it was started: argument --port: expected one argument")

    def test_right_after_an_update(self):
        """The new version gets the options of the old one. The character can be deleted by then, and a version that ends would be taken back."""
        with mock.patch.object(server.updates, "just_replaced", lambda base: True):
            self.assertEqual(self.read("--folder", str(self.base / "Nobody")), (8737, self.base.name, None))
        self.assertEqual(characters.set_up(self.base, None).name, "A")


class Found(Profiles):
    """Copied into the folder of the app by hand, for example from another PC. It was in no list."""
    def copy(self, folder: str, **change):
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.base / folder)
        c = json.loads((self.base / folder / "character.json").read_text(encoding="utf-8")) | change
        (self.base / folder / "character.json").write_text(json.dumps(c), encoding="utf-8")

    def test_it_is_shown_and_added_with_a_click(self):
        self.assertEqual(characters.found(self.base), [])
        self.copy("Tamsin", name="Tamsin", level=52)
        (self.base / "docs").mkdir()
        (self.base / "notes").mkdir()
        self.assertEqual(characters.found(self.base), [{"folder": "Tamsin", "name": "Tamsin", "class": "Druid / Oracle (Plant Oracle)", "level": 52, "twice": False}])
        self.assertEqual(self.list(), "Abc", "never by itself")
        characters.set_up(self.base, None)
        self.assertEqual(self.list(), "Abc", "and not at the next start")
        server.add_profile("Tamsin")
        self.assertEqual((self.list(), characters.found(self.base), server.C.dir.name), ("Abctamsin", [], "A"))
        self.assertRaises(RuntimeError, server.add_profile, "Tamsin")

    def test_a_copy_to_be_safe(self):
        """With the same name in both the game log could choose the wrong one."""
        self.copy("B - Copy")
        self.assertEqual([(x["folder"], x["twice"]) for x in characters.found(self.base)], [("B - Copy", True)])

    def test_only_what_was_found(self):
        (self.base / "docs").mkdir()
        for name in ("docs", "", ".", "..", "../" + self.bin.name, "A", str(self.bin)):
            self.assertRaises(RuntimeError, server.add_profile, name)
        self.assertEqual(self.list(), "Abc")

    def test_deleted_ones_stay_away(self):
        server.delete_profile("B")
        shutil.copytree(self.bin / "B", self.base / "_deleted" / "B_2026-12-30_120000")
        shutil.copytree(self.bin / "B", self.base / "_deleted_B")
        self.assertEqual((characters.found(self.base), self.list()), ([], "Ac"))

    def test_a_folder_of_an_earlier_version(self):
        """Its files are brought up to date as at a start, with a copy, and damaged ones are repaired. Before that nothing in it is changed."""
        self.copy("Old")
        c = json.loads((self.base / "Old/character.json").read_text(encoding="utf-8"))
        (self.base / "Old/character.json").write_text(json.dumps({"klasse" if k == "class" else k: v for k, v in c.items()}), encoding="utf-8")
        (self.base / "Old/goals.json").write_text("{half", encoding="utf-8")
        before = {p: p.read_bytes() for p in (self.base / "Old").rglob("*") if p.is_file()}
        self.assertEqual([(x["folder"], x["class"]) for x in characters.found(self.base)], [("Old", "Druid / Oracle (Plant Oracle)")])
        self.assertEqual({p: p.read_bytes() for p in (self.base / "Old").rglob("*") if p.is_file()}, before)
        with mock.patch.object(characters, "REPAIRED", []):
            server.add_profile("Old")
            self.assertEqual([(x["character"], x["file"]) for x in characters.REPAIRED], [("Old", "goals.json")])
        self.assertEqual(json.loads((self.base / "Old/character.json").read_text(encoding="utf-8"))["class"], "Druid / Oracle (Plant Oracle)")
        self.assertTrue(list((self.base / "Old").glob("goals.json.damaged-*")))
        self.assertTrue(list((self.base / "Old/archive/backups").glob("before-english-fields_*/character.json")))

    def test_a_file_that_cannot_be_read(self):
        self.copy("Broken")
        for content in (b"{half", b"\xff\xfe\x00", b"[1]"):
            (self.base / "Broken/character.json").write_bytes(content)
            self.assertEqual([(x["folder"], x["name"], x["level"]) for x in characters.found(self.base)], [("Broken", "Broken", None)], content)


class Create(Profiles):
    def setUp(self):
        super().setUp()
        self.classes, server.class_list = server.class_list, lambda: [{"name": "Druid", "ascendancies": ["Oracle"]}]

    def tearDown(self):
        server.class_list = self.classes
        super().tearDown()

    def create(self, name="Tamsin"):
        return server.setup_action({"action": "character", "new": True, "name": name, "class": "Druid", "ascendancy": "", "level": 3, "act": 1})

    def folders(self):
        return sorted(p.name for p in self.base.iterdir() if p.is_dir())

    def test_the_name_of_a_folder_that_was_deleted_by_hand(self):
        self.create()
        shutil.rmtree(self.base / "Tamsin")
        server.switch_profile("A")
        self.create()
        self.assertEqual(self.list(), "abcTamsin")
        server.delete_profile("Tamsin")
        self.assertEqual(self.list(), "Abc")

    def test_new_while_the_ai_is_working(self):
        server.STATUS["ai_active"] = True
        with self.assertRaises(RuntimeError):
            self.create()
        self.assertEqual((self.list(), self.folders()), ("Abc", ["A", "B", "C"]), "nothing is left behind")
        server.STATUS["ai_active"] = None
        self.assertEqual(self.create()["character"]["name"], "Tamsin")

    def test_names_of_devices(self):
        for name in ("Con", "AUX", "nul", "Prn", "COM1", "lpt9", "con.txt"):
            folder = characters.folder_for_name(self.base, name)
            self.assertNotRegex(folder, r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", "Windows cannot create a folder with this name")
            self.assertIn(name, folder)
        for name in ("Conrad", "Auxilia", "Comet", "Nulla"):
            self.assertEqual(characters.folder_for_name(self.base, name), name)

    def test_the_same_one_from_two_pages(self):
        for name in ("Tamsin", "Corvane", "Wren", "Isolde"):
            start, answers = threading.Barrier(4), []

            def create(name=name):
                start.wait()
                try:
                    answers.append(self.create(name)["folder"])
                except Exception as e:  # noqa: BLE001
                    answers.append(str(e))
            pages = [threading.Thread(target=create) for _ in range(4)]
            for t in pages:
                t.start()
            for t in pages:
                t.join()
            self.assertIn(name, answers)
            self.assertEqual([p["folder"] for p in characters.profiles(self.base) if p["name"] == name], [name], answers)
        self.assertEqual(self.folders(), sorted(p["folder"] for p in characters.profiles(self.base)), "every folder is in the list")

    def test_a_full_disk_leaves_nothing_behind(self):
        """Otherwise the name would be taken by half a character that is in no list."""
        folders, active, full = self.folders(), server.C.dir.name, mock.Mock(side_effect=OSError(28, "No space left on device"))
        for name in ("_write_json", "write_index"):  # the files of the character, the list
            with mock.patch.object(characters, name, full), self.assertRaises(OSError):
                self.create("Tamsin")
            self.assertEqual((self.folders(), server.C.dir.name), (folders, active), name)
        with mock.patch.object(server, "write_json", full):  # the last one is the list, afterwards the character is complete
            self.create("Con")
        self.assertEqual((server.read_char()["name"], server.read_char()["level"], server.STATUS["note"]["title"]), ("Con", 3, "Character: Con"))
        self.assertEqual(self.create("Tamsin")["folder"], "Tamsin")


if __name__ == "__main__":
    unittest.main()
