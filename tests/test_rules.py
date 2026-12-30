"""The rules of Grinding Gear Games for apps, see https://www.pathofexile.com/developer/docs. Run: python -m unittest discover tests"""
import re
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
import server  # noqa: E402

NOTICE = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way."


class Notice(unittest.TestCase):
    """Has to be visible in exactly this wording, in every language of the app."""

    def test_wording(self):
        page = (ROOT / "_app/static/index.html").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'<footer class="legal" id="legal" translate="no">(.*?)</footer>', page), [NOTICE])
        self.assertIn(f"\n{NOTICE}\n", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_not_translated(self):
        for file in (ROOT / "_app/static/languages").glob("*.json"):
            self.assertNotIn("endorsed by", file.read_text(encoding="utf-8"), f"{file.name} must not contain the notice")


class Clipboard(unittest.TestCase):
    """One look per key press, and none at what is copied in another program."""

    def setUp(self):
        self.number, self.in_front, self.reads, self.saved = 1, False, 0, []
        test = self

        self.asked = 0

        class User32:
            @staticmethod
            def GetClipboardSequenceNumber():
                test.asked += 1
                return test.number

        def read(u, k):
            test.reads += 1
            return test.text

        self.text = "a password that was copied before the app was started"
        replaced = {"_clip_api": lambda: (User32, None), "clip_text": read, "foreground": lambda: {"game": test.in_front, "pid": 1}, "beep": lambda *a, **k: None,
                    "loot_again": lambda text: None, "new_drop": lambda text: test.saved.append(text) or False, "map_death_or_item": lambda *a: None}
        self.before = {n: getattr(server, n) for n in replaced}
        for n, f in replaced.items():
            setattr(server, n, f)
        server.gamedata.remember_conflict, self.conflict = lambda item: [], server.gamedata.remember_conflict
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = mock.patch.object(server.ai, "settings_file", lambda: Path(folder.name) / "armory-settings.json")
        settings.start()
        self.addCleanup(settings.stop)
        self.stop = False
        sleep = time.sleep

        def nap(seconds):
            if test.stop:
                raise SystemExit
            sleep(seconds / 10)
        self.time, server.time = server.time, type("Time", (), {"sleep": staticmethod(nap), "time": staticmethod(time.time)})
        self.thread = threading.Thread(target=server.logger_loop, daemon=True)
        self.thread.start()
        self.rounds()

    def tearDown(self):
        self.stop = True
        self.thread.join(2)
        server.time = self.time
        server.gamedata.remember_conflict = self.conflict
        for n, f in self.before.items():
            setattr(server, n, f)

    def rounds(self, n=3):
        """Waits until the logger has looked that often. After that everything before is done, however busy the PC is."""
        target, end = self.asked + n, time.monotonic() + 10
        while self.asked < target and time.monotonic() < end:
            time.sleep(.002)

    def copy(self, text, in_front):
        self.text, self.in_front = text, in_front
        self.number += 1
        self.rounds()

    def test_start(self):
        self.assertEqual(self.reads, 0, "the clipboard must not be read when the app starts")

    def test_other_program(self):
        self.copy("a password", False)
        self.in_front = True  # coming back to the game must not read it afterwards
        self.rounds()
        self.assertEqual((self.reads, self.saved), (0, []))

    def test_game(self):
        item = "Item Class: Rings\nRarity: Rare\nKraken Circle\nPearl Ring\n--------\nItem Level: 34"
        self.copy(item, True)
        self.assertEqual((self.reads, self.saved), (1, [item]))
        self.rounds()
        self.assertEqual(self.reads, 1, "one read per copy")


if __name__ == "__main__":
    unittest.main()
