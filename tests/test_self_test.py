"""The self-test and its text for bug reports, which must not contain anything private. Run: python -m unittest discover tests"""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import ai_accounts  # noqa: E402
import pob_calc  # noqa: E402
import self_test  # noqa: E402
import server  # noqa: E402
import translation  # noqa: E402

FOLDERS = [r"C:\Users\Max Mustermann\Documents\PoE2", r"C:\Users\Max Mustermann"]
NAMES = ["Briarwen", "Max Mustermann", "MAX-PC"]


def facts(**kw) -> dict:
    return {"version": "1.3.0", "kind": "package", "system": "Windows 11 (10.0.28000)", "python": "3.14.10", "language": "de", "game_language": "English", "window": "open",
            "admin": False, "offline": False, "log": "2026-12-20 13:00", "logger": True, "last_item": "13:05", "data_running": False, "data_checked": "2026-12-20", "data_error": "",
            "tree": 5134, "writable": True, "overlay": {"installed": True, "running": True, "taken": False, "key": "F2", "version": "45.8.1", "game_seen": True},
            "ai": {"chosen": True, "provider": "claude", "name": "Claude", "missing": None}, **kw}


class SelfTest(unittest.TestCase):
    def failed(self, **kw) -> list[str]:
        return [p["name"] for p in self_test.check(facts(**kw)) if p["ok"] is False]

    def test_everything_works(self):
        self.assertEqual({p["ok"] for p in self_test.check(facts())}, {True})

    def test_each_problem_has_advice(self):
        o = facts()["overlay"]
        cases = [({"log": ""}, "Game log"), ({"logger": False}, "Copying items"), ({"writable": False}, "Folder of the app"), ({"data_checked": "", "data_error": "timed out"}, "Game data"),
                 ({"overlay": {**o, "installed": False}}, "Overlay"), ({"overlay": {**o, "running": False}}, "Overlay"), ({"overlay": {**o, "taken": True}}, "Overlay"),
                 ({"ai": {"chosen": True, "name": "Claude", "missing": "Not signed in to Claude."}}, "AI")]
        for change, name in cases:
            with self.subTest(change=change):
                self.assertEqual(self.failed(**change), [name])
                self.assertTrue(all(p["advice"] for p in self_test.check(facts(**change)) if p["ok"] is False))

    def test_not_a_problem(self):
        for change in ({"last_item": ""}, {"ai": {"chosen": False, "name": "", "missing": None}}, {"tree": 0}, {"data_running": True, "data_checked": ""}):
            self.assertEqual(self.failed(**change), [], change)


class Messages(unittest.TestCase):
    def setUp(self):
        translation.RECENT.clear()
        self.addCleanup(translation.RECENT.clear)

    def test_what_is_remembered(self):
        with contextlib.redirect_stdout(io.StringIO()) as log:
            translation.report("saved: Doom Idol")
            translation.report("poe2db.tw not reachable: timed out")
            for e in (ConnectionAbortedError("the page was closed"), KeyError("resi")):
                try:
                    raise e
                except Exception as x:  # noqa: BLE001
                    translation.problem(x, "/api/state")
        self.assertEqual([m[21:] for m in translation.RECENT], ["poe2db.tw not reachable: timed out", "/api/state: KeyError: 'resi'"])
        self.assertIn("KeyError", log.getvalue())

    def test_every_error_is_remembered(self):
        """“Card on top of the game: …” has none of the words of a problem in it."""
        with contextlib.redirect_stdout(io.StringIO()):
            for n in (1, 1, 1, 2):
                try:
                    raise OSError(f"no window {n}")
                except OSError as e:
                    translation.report(f"Card on top of the game: {e}")
            translation.report("Image index, page skipped: Bows: timed out")
            translation.report("Gear: Doom Idol → Amulet")
        self.assertEqual([m[21:] for m in translation.RECENT], ["Card on top of the game: no window 1", "Card on top of the game: no window 2", "Image index, page skipped: Bows: timed out"], "the same one only once")

    def test_a_folder_with_the_name_of_a_class(self):
        """It is not private, and without the word nobody knows what a message is about."""
        words = "Druid Duelist Huntress Marauder Mercenary Monk Ranger Shadow Sorceress Templar Warrior Witch".split()
        translation.RECENT.append("2026-12-30 10:00:00  not found: " + " ".join(words) + " Finn")
        with mock.patch.object(server, "self_test_facts", lambda: facts()), mock.patch.object(server, "character_names", lambda: ["Finn"]), \
                mock.patch.object(server.characters, "profiles", lambda base: [{"folder": w} for w in words]), mock.patch.object(server, "C", SimpleNamespace(dir=Path("Shadow"))):
            report = server.self_test_answer([])["report"]
        self.assertIn(" ".join(words) + " <name>", report)


class NothingPrivate(unittest.TestCase):
    def clean(self, t: str) -> str:
        return self_test.clean(t, FOLDERS, NAMES)

    def test_folders(self):
        for t in (r"No such file: 'C:\\Users\\Max Mustermann\\Documents\\PoE2\\Briarwen\\gear.txt'", r"C:\Users\Max Mustermann\Documents\PoE2\_app\server.py", "C:/Users/Max Mustermann/AppData/x.json",
                  r"cannot open D:\Games\Secret Place\Client.txt now", r"D:\Private Stuff\Games of Anna\x.txt", r"error in 'D:\Private Stuff\Anna\Client.txt'", r"\\nas-anna\share\poe", "at file://///nas-anna/share/Stuff/x.js:3:4", r"cannot open “D:\Private\„Anna“ Stuff\x.txt” now", "c:\\users\\someone else\\x", r"C:\Users\someone else\Private Stuff\x.txt", "/home/anna/poe/x.py"):
            out = self.clean(t)
            for secret in ("Max", "Mustermann", "Briarwen", "Anna", "anna", "Private", "Games", "someone", "Secret", "Place", "Stuff", "share"):
                self.assertNotIn(secret, out, f"{t} → {out}")

    def test_an_apostrophe_in_a_folder(self):
        """It is no quotation mark there. What came behind it stayed in the text."""
        for path in (r"C:\Users\O'Brien\Private\x.txt", r"D:\Anna's Games\Private\x.txt", r"D:\James' Games\Private\x.txt", r"C:\Users\James'\Private\x.txt", r"\\o'brien\share\x.txt", r"\\James'\share\Kids' games\x.txt", r"C:\Users\O’Brien\Private\x.txt"):
            for p in (path, path.replace("\\", "/"), path.replace("\\", "\\\\")):
                for t in (str(FileNotFoundError(2, "No such file or directory", p)), f"cannot open '{p}' now", f"cannot open “{p}” now", f"cannot open {p} now", f"cannot open ({p}) now", f"'{p}' -> '{p}'"):
                    out = self.clean(t)
                    self.assertEqual([s for s in ("brien", "anna", "james", "games", "private", "share") if s in out.lower()], [], f"{t} → {out}")
                    self.assertIn("x.txt", out)
                    self.assertTrue("open" not in t or "open" in out and (" now" in t) == (" now" in out), out)
        for t, out in ((r"'C:\Users\O'Brien' is locked", "'<folder>/<name>' is locked"), (r'"C:\Users\O' + r"""'Brien" is locked""", '"<folder>/<name>" is locked'), (r"C:\Users\O'Brien", "<folder>/<name>"),
                       (r"C:\Users\Rosa is not D:\Secret\x.txt", "<folder>/<name><folder>/x.txt"), (r"'D:\Secret\x.txt' isn't there", "'<folder>/x.txt' isn't there")):
            self.assertEqual(self.clean(t), out)

    def test_quotation_marks_in_a_folder(self):
        """“C:\\My “old” games\\x.txt”: the name of the folder stayed, because it looked like the end of the path or the beginning of another one."""
        for folder in ("“Secret”", "My „Secret“ Stuff", "«Secret» Stuff", "»Secret«", "Secret”s", "‘Secret’", "‚Secret‘", "“Secret”\\“Private”"):
            for path in (rf"C:\{folder}\x.txt", rf"C:\Games\{folder}\Stuff\x.txt", rf"\\nas\{folder}\x.txt"):
                for p in (path, path.replace("\\", "/") if path[0] == "C" else path, path.replace("\\", "\\\\")):
                    for t in ("open “{}”", "open „{}“ now", "open «{}»", "open « {} »", 'open "{}"', "open '{}'", "open 「{}」", "open {}", "open (“{}”)"):
                        out = self.clean(t.format(p))
                        self.assertEqual([s for s in ("Secret", "Private", "Stuff", "Games", "nas") if s in out], [], f"{t.format(p)} → {out}")
                        self.assertIn("x.txt", out)
        self.assertEqual(self.clean(r"“D:\Secret\x.txt” and “D:\Private\y.txt” are damaged"), "“<folder>/x.txt” and “<folder>/y.txt” are damaged")

    def test_a_long_message(self):
        """It is cut off, but not in the middle of a name that would not be recognised any more."""
        for before in range(370, 401):
            t = self_test.text(facts(), [], ["x" * before + " Briarwen " + r"D:\Private\Stuff\x.txt"], FOLDERS, NAMES)
            self.assertEqual([s for s in ("Bri", "Pri", "Stu") if s in t.splitlines()[-1]], [], before)

    def picture(self, output: str) -> str:
        """What a picture that cannot be read leaves in the self-test. The player only gets a sentence."""
        stand_in = {"image_python": lambda: Path(sys.executable), "take_picture": lambda d, to: None, "read_char": lambda: {"class": "Witch"}, "C": SimpleNamespace(dir=Path("x"), images=Path("x"))}
        with mock.patch.multiple(server, **stand_in), mock.patch.multiple(server.tree, find_class=lambda c: ({"start": "Witch", "ascendancies": []}, None), compact=lambda: {"nodes": {}}), \
                mock.patch.object(server.subprocess, "run", return_value=SimpleNamespace(stdout="", stderr=output)), mock.patch.object(translation, "report") as log, self.assertRaises(RuntimeError) as e:
            server.tree_screenshot("current", {})
        self.assertNotIn("Error", str(e.exception))
        return log.call_args[0][0]

    def calculator(self, output: str) -> Exception:
        p = pob_calc.Process(Path("x"))
        p.errors, p.process = output.splitlines(True), SimpleNamespace(wait=lambda: 1)
        p.lines.put(None)
        with mock.patch.object(p, "_close"), self.assertRaises(pob_calc.Gone) as e:
            p._answer(0, 1)
        return e.exception

    def test_the_end_of_a_long_output(self):
        """Only the end of what another program has said is shown. If that began in the middle of a path, the rest of the name stayed: “ustermann\\Documents\\…”."""
        file = r'  File "C:\Users\Max Mustermann\Documents\PoE2\_app\tree_image.py", line 391, in main'
        for more in range(90):
            output = "\n".join([file, "    " + "x" * more] * 4 + ["ValueError: too small"])
            for what in (lambda x: ai_accounts._error("openai", x), self.calculator, self.picture):
                shown = self_test.clean(str(what(output)), FOLDERS, NAMES)
                self.assertNotIn("mann", shown)
                self.assertIn("ValueError: too small", shown)

    def test_the_name_of_the_file_stays(self):
        self.assertIn("gear.txt", self.clean(r"No such file: 'C:\\Users\\Max Mustermann\\Documents\\PoE2\\Briarwen\\gear.txt'"))

    def test_names_addresses_and_keys(self):
        for t, secret in (("BRIARWEN reached level 5", "BRIARWEN"), ("max mustermann", "mustermann"), ("on MAX-PC", "MAX-PC"), ("mail max.m@example.org now", "example"), ("http://192.168.178.20:11434/api", "192.168"),
                          ("sk-or-v1-0123456789abcdef", "0123456789"), ("Bearer abcdefgh12345678", "abcdefgh"), ("x 0a1b2c3d4e5f60718293a4b5c6d7e8f901234567 y", "0a1b2c"),
                          ("https://user:pw@host.example/a", "pw"), ("https://www.poe2wiki.net/w/api.php?titles=File:X&q=secret", "secret")):
            self.assertNotIn(secret, self.clean(t), t)

    def test_useful_things_stay(self):
        for t in ("http://127.0.0.1:8737 not reachable", "KeyError 'resi' in server.py:1234 (state)", "poe2db.tw not reachable: timed out", "PoE 2 Armory 1.3.0 (package)", "Image for Maximum Life not loaded",
                  "OpenRouter: API key missing.", "another program uses the key Control+Alt+Shift+F11."):
            self.assertEqual(self.clean(t), t)

    def test_the_whole_report(self):
        points = self_test.check(facts(log=""))
        t = self_test.text(facts(log=""), points, [f"{n}: 'C:\\Users\\Max Mustermann\\{n}.txt'" for n in range(30)], FOLDERS, NAMES)
        self.assertIn("FAIL Game log: Not found.", t)
        self.assertIn("Electron 45.8.1", t)
        self.assertNotIn("Max", t)
        self.assertEqual(len([z for z in t.splitlines() if "<folder>" in z]), self_test.MANY)


if __name__ == "__main__":
    unittest.main()
