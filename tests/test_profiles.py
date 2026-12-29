"""Deleting characters: the folder goes to the recycle bin (here to a folder next to it) and comes back from there. Creating new ones."""
import contextlib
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
import server  # noqa: E402


class Profiles(unittest.TestCase):
    def setUp(self):
        self.old = (server.BASE, server.C, characters.recycle, dict(server.STATUS))
        self.base, self.bin = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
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
