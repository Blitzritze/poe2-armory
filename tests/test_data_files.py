"""Data files that another program has saved: with a mark at the start (UTF-8 with BOM) or in the old encoding of Windows. The app starts and
keeps what can be read. Run: python -m unittest discover tests"""
import json
import shutil
import sys
import tempfile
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

    def test_a_mark_at_the_start(self):
        texts = [self.base / "Briarwen" / n for n in ("gear.txt", "knowledge.md", "guide.txt")]
        self.change(lambda content: b"\xef\xbb\xbf" + content, [*self.json_files(), *texts])
        with mock.patch.object(server, "C", self.start()):
            self.assertIn("weapon", server.read_gear()[1])
            self.assertEqual(server.read(server.C.knowledge)[:1], "#")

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


if __name__ == "__main__":
    unittest.main()
