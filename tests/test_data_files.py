"""Data files that another program has saved: with a mark at the start (UTF-8 with BOM) or in the old encoding of Windows. The app starts and
keeps what can be read. Run: python -m unittest discover tests"""
import copy
import json
import os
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
import ai  # noqa: E402
import characters  # noqa: E402
import gamedata  # noqa: E402
import images  # noqa: E402
import server  # noqa: E402
import translation  # noqa: E402
import tree  # noqa: E402


class Files(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        shutil.copytree(ROOT / "tests" / "demo", self.base, dirs_exist_ok=True)

    def change(self, how, files):
        for p in files:
            p.write_bytes(how(p.read_bytes()))

    def json_files(self):
        return [p for p in (*self.base.glob("*.json"), *(self.base / "Briarwen").glob("*.json"))]

    def start(self) -> server.Paths:
        """What the app does with the files at its start and for the first page."""
        folder = characters.set_up(self.base, None)
        with mock.patch.object(ai, "settings_file", lambda: self.base / "armory-settings.json"):
            self.assertTrue(ai._read())
        c = server.Paths(folder)
        self.assertEqual(server.read_json(c.character, {}).get("level"), 40)
        self.assertGreater(len(tree.read(c.tree)["current"]["nodes"]), 20)
        for p in c.dir.glob("*.json"):
            self.assertTrue(server.read_json(p, None), p.name)
        return c

    def test_a_file_in_the_old_encoding_of_windows(self):
        def old_encoding(content):
            return json.dumps({**json.loads(content), "note": "Grüße"}, ensure_ascii=False).encode("cp1252", "replace")
        self.change(old_encoding, self.json_files())
        self.start()

    def test_the_active_character_stays_active(self):
        """Other programs save files in other ways. If the name of the character is not read correctly, the app opens another one and forgets this one."""
        shutil.copytree(self.base / "Briarwen", self.base / "Jäger")
        d = {"active": "Jäger", "profiles": [{"folder": "Jäger", "created": "2026-12-01"}, {"folder": "Briarwen", "created": "2026-12-01"}], "deleted": [{"folder": "Früher"}]}
        text = json.dumps(d, ensure_ascii=False)
        for name, content in {"UTF-8": text.encode(), "a mark at the start": text.encode("utf-8-sig"), "UTF-16": text.encode("utf-16"), "the old encoding of Windows": text.encode("cp1252")}.items():
            with self.subTest(name):
                (self.base / "armory-profiles.json").write_bytes(content)
                self.assertEqual(characters.set_up(self.base, None).name, "Jäger")
                self.assertEqual({k: v for k, v in characters.index(self.base).items() if k in d}, d)

    def test_the_app_starts_on_a_full_disk(self):
        """The list of characters was written at every start, also without a change. On a full disk the app ended there, and the log had no room to say why."""
        characters.set_up(self.base, None)
        with mock.patch.object(translation, "save", side_effect=OSError(28, "No space left on device")):
            self.assertEqual(characters.set_up(self.base, None).name, "Briarwen")

    def test_the_page_comes_on_a_full_disk(self):
        """A few things are remembered while the page is shown, for example after an update. On a full disk it stayed empty because of them."""
        c = server.Paths(self.base / "Briarwen")
        with mock.patch.multiple(server, BASE=self.base, C=c, OFFLINE=True):
            shown, char = server.state()["calculated"], server.read_char()
            char["sync"].pop("enchants", None)
            char["sync"]["life_from_gear"] = None
            char.pop("enchants_then", None)
            server.write_json(c.character, char)
            self.assertEqual(server.state()["calculated"], shown, "an empty value counts as missing")
            char["sync"].pop("life_from_gear")
            server.write_json(c.character, char)
            with mock.patch.object(translation, "save", side_effect=OSError(28, "No space left on device")):
                self.assertEqual([server.state()["calculated"] for _ in range(2)], [shown] * 2, "it is worked out again every time")
                full = server.with_enchants(server.read_char())
                with mock.patch.object(tree, "DIR", self.base), mock.patch.object(tree, "find_class", lambda name: (None, {"title": "Brute", "name": "Warbringer"})):
                    (self.base / "compact.json").write_text("{}", encoding="utf-8")
                    self.assertEqual(server.right_ascendancy({**char, "class": "Warrior / Brute"})["class"], "Warrior / Warbringer")
                with mock.patch.multiple(ai, not_ready=lambda: None, _ai_settings=dict):
                    self.assertFalse(ai.off())
            self.assertEqual({k: v for k, v in full.items() if k != "enchants_then"}, {k: v for k, v in server.with_enchants(server.read_char()).items() if k != "enchants_then"})

    def test_what_is_remembered_changes_nothing_else(self):
        """While the page works something out about an old file, the game can report a new level, and the player can choose another character."""
        c = server.Paths(self.base / "Briarwen")
        with mock.patch.multiple(server, BASE=self.base, C=c, OFFLINE=True):
            char = server.read_char()
            for k in ("enchants", "life_from_gear"):
                char["sync"].pop(k, None)
            server.write_json(c.character, char)
            for new in ({"level": 77}, {"level": 5, "sync": {"time": "2026-12-02 10:00", "life": 60}}):
                with self.subTest(new):
                    server.write_json(c.character, {**char, **new})
                    server.worked_out(copy.deepcopy(char), lambda c: c["sync"].update(life_from_gear=300))
                    self.assertEqual(server.read_char(), {**char, **new, **({} if "sync" in new else {"sync": {**char["sync"], "life_from_gear": 300}})})

    def test_one_damaged_letter_leaves_the_others_alone(self):
        (self.base / "x.txt").write_bytes("Größe ".encode() + b"\xff" + " Jäger\r\nzwei".encode())
        self.assertEqual(server.read(self.base / "x.txt"), "Größe ÿ Jäger\nzwei")

    def test_adding_to_a_file_in_another_encoding(self):
        """An editor has saved it as “Unicode”. What the app adds must be readable, and what was there as well."""
        item = "Item Class: Rings\nRarity: Rare\nNew Loop\nSapphire Ring\n--------\nItem Level: 40"
        note = "===== 2026-12-01 12:00:00 =====\r\nItem Class: Rings\r\nRarity: Rare\r\nGrüße\r\nSapphire Ring\r\n\r\n"
        with mock.patch.multiple(server, BASE=self.base, C=server.Paths(self.base / "Briarwen"), OFFLINE=True):
            for encoding in ("utf-8", "utf-8-sig", "utf-16", "cp1252"):
                with self.subTest(encoding):
                    for p in (server.C.drops, server.archive_file(), server.C.ai):
                        p.write_bytes(note.encode(encoding))
                    server.new_drop(item)
                    self.assertEqual([d["text"].split("\n")[2] for d in server.read_drops()], ["Grüße", "New Loop"])
                    server.put_in_archive([("old", item)])
                    server.remove_from_archive(server.archive_file(), [("old", item)])
                    server.put_in_archive([("new", item)])
                    self.assertEqual(server.read(server.archive_file()), note.replace("\r\n", "\n") + f"===== new =====\n{item}\n\n")
                    server.ai_history("Question", "**Equip** Grüße")
                    self.assertTrue(server.read(server.C.ai).startswith(note.replace("\r\n", "\n")))
                    self.assertTrue(server.read(server.C.ai).endswith("**Equip** Grüße\n\n"))

    def test_adding_to_a_file_with_half_a_line(self):
        """The last line of the file can be incomplete: an editor has saved it without the empty line at the end, or the PC was switched off. The item copied next was gone, it had become a part of the last one."""
        item = "Item Class: Rings\nRarity: Rare\nNew Loop\nSapphire Ring\n--------\nItem Level: 40"
        for name, end in {"no empty line at the end": "Sapphire Ring", "cut off": "Sapph", "zeros": "Sapphire Ring\r\n\0\0\0"}.items():
            with self.subTest(name), mock.patch.multiple(server, BASE=self.base, C=server.Paths(self.base / "Briarwen"), OFFLINE=True):
                for p in (server.C.drops, server.archive_file()):
                    p.write_bytes(f"===== 2026-12-01 12:00:00 =====\r\nItem Class: Rings\r\nRarity: Rare\r\nOld Loop\r\n{end}".encode())
                server.new_drop(item)
                self.assertEqual([d["text"].split("\n")[2] for d in server.read_drops()], ["Old Loop", "New Loop"])
                server.put_in_archive([("new", item)])
                self.assertIn(f"\n===== new =====\n{item}", server.read(server.archive_file()))

    def test_nothing_half_stays_on_a_full_disk(self):
        def full(p, mode, **k):
            f = open(p, mode, **k)
            write = f.write

            def half(text):
                write(text[:len(text) // 2])
                f.close()
                raise OSError(28, "No space left on device")
            return mock.MagicMock(__enter__=lambda _: mock.Mock(write=half), __exit__=lambda *_: False)
        with mock.patch.multiple(server, BASE=self.base, C=server.Paths(self.base / "Briarwen"), OFFLINE=True):
            for before in (None, "===== 2026-12-01 12:00:00 =====\r\nItem Class: Rings\r\nRarity: Rare\r\nOld Loop\r\n\r\n"):
                with self.subTest(before):
                    server.C.drops.unlink(missing_ok=True)
                    if before:
                        server.C.drops.write_bytes(before.encode())
                    with mock.patch.object(server, "open", full, create=True), self.assertRaises(OSError):
                        server.new_drop("Item Class: Rings\nRarity: Rare\nNew Loop")
                    self.assertEqual(server.read(server.C.drops), (before or "").replace("\r\n", "\n"))

    def test_a_new_character_from_files_in_the_old_encoding(self):
        """The general knowledge is taken over from the last character, and this is a file you can write in yourself."""
        for name in ("knowledge.md", "patch-status.md"):
            with self.subTest(name):
                p = self.base / "Briarwen" / name
                p.write_bytes(((p.read_text(encoding="utf-8") if p.exists() else "") + "\n## Eigenes\nGrüße\n").encode("cp1252", "replace"))
                new = characters.create(self.base, f"Neu {name[0]}", self.base / "Briarwen")
                self.assertIn("Grüße", (new / name).read_text(encoding="utf-8"))

    def test_a_language_file_in_the_old_encoding(self):
        (self.base / "it.json").write_bytes('{"_name": "Italiano", "texts": {"Save": "Salva così"}, "server": {}}'.encode("cp1252"))
        with mock.patch.object(translation, "FOLDER", self.base):
            self.addCleanup(translation.catalog.cache_clear)
            translation.catalog.cache_clear()
            self.assertEqual(translation.catalog("it").get("texts"), {"Save": "Salva così"})

    def test_a_mark_at_the_start(self):
        texts = [self.base / "Briarwen" / n for n in ("gear.txt", "knowledge.md", "guide.txt")]
        self.change(lambda content: b"\xef\xbb\xbf" + content, [*self.json_files(), *texts])
        with mock.patch.object(server, "C", self.start()):
            self.assertIn("weapon", server.read_gear()[1])
            self.assertEqual(server.read(server.C.knowledge)[:1], "#")
        (self.base / "keys.json").write_bytes(b'\xef\xbb\xbf{"own": "x"}')
        with mock.patch.object(ai, "KEY_FILE", self.base / "keys.json"):
            self.assertEqual(ai._key_file(), {"own": "x"})

    def test_a_language_file_with_a_mark_at_the_start(self):
        (self.base / "it.json").write_bytes(b"\xef\xbb\xbf" + '{"_name": "Italiano", "texts": {"Save": "Salva"}, "server": {}}'.encode())
        with mock.patch.object(translation, "FOLDER", self.base):
            self.addCleanup(translation.catalog.cache_clear)
            translation.catalog.cache_clear()
            self.assertEqual(translation.catalog("it").get("texts"), {"Save": "Salva"})

    def test_a_damaged_file_that_can_be_loaded_again_counts_as_missing(self):
        with mock.patch.object(gamedata, "DIR", self.base):
            for content in (b'{"pages": "\xfc"}', b"{", b"\0\0\0\0"):
                (self.base / "mods.json").write_bytes(content)
                self.assertEqual(gamedata._read("mods.json", {}), {}, content)
                self.assertEqual(images._read(self.base / "mods.json", {}), {}, content)


class Busy(unittest.TestCase):
    """Windows refuses to replace a file while somebody reads it."""

    def test_saving_and_reading_at_the_same_time(self):
        with tempfile.TemporaryDirectory() as folder:
            file, end, errors, saved = Path(folder) / "x.json", time.time() + 1, [], 0
            server.write(file, "{}")

            def reader():
                while time.time() < end:
                    try:
                        self.assertTrue(server.read(file))
                    except Exception as e:  # noqa: BLE001
                        errors.append(repr(e))
                    time.sleep(.0005)
            threads = [threading.Thread(target=reader) for _ in range(2)]
            for t in threads:
                t.start()
            while time.time() < end:
                server.write(file, "x" * 20000)
                saved += 1
            for t in threads:
                t.join()
        self.assertEqual(errors, [])
        self.assertGreater(saved, 5)

    def test_the_old_file_is_gone_before_the_new_one_has_its_name(self):
        """Windows does that now and then. The app took the file for a new one, and would have started again with an empty list."""
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "searches.json"
            new = file.with_name("searches.json.tmp")
            new.write_text('{"strings": [1]}', encoding="utf-8")
            for look in (lambda: server.read_json(file, None), lambda: translation.exists(file) and server.read_json(file, None), lambda: json.loads(translation.read_bytes(file))):
                timer = threading.Timer(.05, lambda: os.replace(new, file))
                timer.start()
                self.assertEqual(look(), {"strings": [1]})
                timer.join()
                file.rename(new)
            os.utime(new, (time.time() - 60,) * 2)  # left behind by a crash
            start = time.monotonic()
            self.assertEqual((server.read_json(file, "none"), server.read(file), translation.exists(file)), ("none", "", False))
            new.unlink()
            self.assertEqual((server.read_json(file, "none"), server.read(file), translation.exists(file)), ("none", "", False))
            self.assertLess(time.monotonic() - start, .5, "nobody waits for a file that is not coming")

    def test_a_file_that_stays_locked(self):
        locked = mock.Mock(side_effect=PermissionError(13, "in use"))
        with mock.patch.object(translation, "PATIENCE_S", .02), self.assertRaises(PermissionError):
            translation.patiently(locked)
        self.assertGreater(locked.call_count, 1)


class Npm(unittest.TestCase):
    def test_claude_from_npm_gets_all_rules(self):
        """Windows cuts the arguments of a .cmd at the first line break. The rules were gone after their first line, and so was everything behind them."""
        rules, asked = "Line one\nLine two", []

        def run(cmd, **k):
            asked.append((cmd, k["input"]))
            return mock.Mock(stdout='{"result": "fine"}', stderr="")
        for exe, as_argument in ((r"C:\npm\claude.CMD", False), (r"C:\bin\claude.exe", True)):
            with mock.patch.object(ai, "claude_exe", lambda exe=exe: exe), mock.patch.object(ai.subprocess, "run", run):
                ai._claude("the question", rules, None, 10, Path("."), False)
            cmd, text = asked[-1]
            self.assertEqual((rules in cmd, text), (as_argument, "the question" if as_argument else rules + "\n\nthe question"))
            self.assertEqual([x for x in cmd if "\n" in x], [rules] if as_argument else [])


if __name__ == "__main__":
    unittest.main()
