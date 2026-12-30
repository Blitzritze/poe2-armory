# -*- coding: utf-8 -*-
"""Errors in plain words: nobody can do anything with “[WinError 5]”, “HTTP Error 503” or the traceback of another program."""
import errno
import http.client
import json
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
sys.dont_write_bytecode = True
import network  # noqa: E402
import trouble  # noqa: E402
import pob_code  # noqa: E402
import server  # noqa: E402
import translation  # noqa: E402

TECHNICAL = re.compile(r"Errno|WinError|HTTP Error|urlopen|Traceback|Exception|Error\b|C:\\|[\\/]Users|line \d")
NETWORK = {
    "no connection": urllib.error.URLError(OSError(errno.ENETUNREACH, "Network is unreachable")), "no such name": urllib.error.URLError(OSError(-2, "Name or service not known")),
    "too slow": TimeoutError("The read operation timed out"), "too slow at the start": urllib.error.URLError(TimeoutError("timed out")),
    "refused": urllib.error.HTTPError("https://x.example/", 403, "Forbidden", {}, None), "broken": urllib.error.HTTPError("https://x.example/", 503, "Service Unavailable", {}, None),
    "a part": http.client.IncompleteRead(b""), "left alone": OSError("x.example does not answer"), "no JSON": json.JSONDecodeError("Expecting value", "", 0)}
FILES = {
    "full": OSError(errno.ENOSPC, "No space left on device", r"C:\Users\Finn\Armory\Finn\drops.txt.tmp"), "in use": PermissionError(errno.EACCES, "Permission denied", r"C:\Users\Finn\Armory\Finn\char.json.tmp"),
    "gone": FileNotFoundError(errno.ENOENT, "No such file or directory", "/home/finn/Armory/Finn/tree.json"), "broken": OSError(errno.EIO, "Input/output error", r"C:\Users\Finn\Armory\x.json"), "no name": OSError(errno.EIO, "Input/output error")}


class Sentences(unittest.TestCase):
    def test_network(self):
        said = {k: trouble.text(e, "poe2db.tw") for k, e in NETWORK.items()}
        for k, t in said.items():
            with self.subTest(k):
                self.assertRegex(t, r"poe2db\.tw.*[.?]$")
                self.assertNotRegex(t, TECHNICAL)
        self.assertEqual(said["no connection"], "The app cannot reach poe2db.tw. Is there an internet connection?")
        self.assertEqual((said["no such name"], said["left alone"], said["too slow"]), (said["no connection"], said["no connection"], said["too slow at the start"]))
        self.assertEqual(len(set(said.values())), 4, said)

    def test_files(self):
        said = {k: trouble.text(e) for k, e in FILES.items()}
        self.assertEqual([k for k, t in said.items() if TECHNICAL.search(t) or "inn" in t], [], "neither the folder nor the name in it")
        self.assertIn("full", said["full"])
        self.assertIn("“char.json”", said["in use"])
        self.assertIn("“tree.json”", said["gone"])
        self.assertEqual(len(set(said.values())), 5)
        self.assertEqual(trouble.text(FILES["full"], "poe2db.tw"), said["full"], "it could be loaded, but not be saved")

    def test_own_sentences_stay(self):
        self.assertEqual(trouble.text(RuntimeError("This build is too large.")), "This build is too large.")
        self.assertEqual(trouble.text(trouble.Said("The download is damaged. Please try again."), "GitHub"), "The download is damaged. Please try again.")

    def test_a_mistake_of_the_app(self):
        for e in (KeyError("resi"), TypeError("'NoneType' object is not subscriptable"), ValueError("invalid literal for int() with base 10: 'x'")):
            self.assertIn("self-test", trouble.text(e))
            self.assertNotIn(str(e), trouble.text(e))

    def test_in_every_language(self):
        said = {trouble.text(e, "poe2db.tw") for e in NETWORK.values()} | {trouble.text(e) for e in [*FILES.values(), KeyError("x")]}
        for language in translation.languages()[1:]:
            with self.subTest(language["code"]), mock.patch.dict(translation._active, code=language["code"]):
                self.assertEqual([t for t in said if translation.ls(t) == t], [])

    def test_the_host_is_known(self):
        """Whoever hands the error on does not have to know where the app wanted to load something."""
        for host, name in (("raw.githubusercontent.com", "GitHub"), ("poe2db.tw", "poe2db.tw")):
            with mock.patch.object(network.urllib.request, "urlopen", side_effect=urllib.error.URLError(OSError(errno.ENETUNREACH, "Network is unreachable"))), mock.patch.dict(network._NO_ANSWER, clear=True):
                with self.assertRaises(OSError) as c, network.urlopen(network.urllib.request.Request(f"https://{host}/x"), timeout=1):
                    pass
            self.assertEqual(trouble.text(c.exception), f"The app cannot reach {name}. Is there an internet connection?")

    def test_the_same_for_links(self):
        self.assertEqual(pob_code.why_not(NETWORK["no connection"], "pobb.in"), trouble.text(NETWORK["no connection"], "pobb.in"))


class Pictures(unittest.TestCase):
    """The two programs that read a picture say what is wrong with it."""
    def read(self, data: bytes, script: str) -> str:
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "picture.png"
            p.write_bytes(data)
            try:
                server.read_picture(script, *((p, folder) if script == "death_image.py" else (server.STATIC / "layout" / "stash.json", p, "x")))
            except RuntimeError as e:
                return str(e)
        return ""

    def test_no_picture(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow is not installed")
        part = lambda kind, d: struct.pack(">I", len(d)) + kind + d + struct.pack(">I", zlib.crc32(kind + d))  # noqa: E731
        png = lambda w, h: b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + part(b"IDAT", zlib.compress(b"\0" * 9)) + part(b"IEND", b"")  # noqa: E731
        with mock.patch.object(server, "image_python", lambda: Path(sys.executable)):
            for script in ("death_image.py", "tree_image.py"):
                with self.subTest(script):
                    self.assertEqual(self.read(b"This is a text.", script), "This file is not a picture the app can read.")
                    self.assertEqual(self.read(png(200, 200), script), "This file is not a picture the app can read.", "cut off")
                    self.assertEqual(self.read(png(60_000, 60_000), script), "The image is too large.")

    def test_everything_else(self):
        answer = subprocess.CompletedProcess([], 1, "", 'Traceback (most recent call last):\n  File "C:\\Users\\Finn\\x.py", line 3\nModuleNotFoundError: No module named \'numpy\'')
        for what in ({"return_value": answer}, {"side_effect": subprocess.TimeoutExpired("python", 60)}, {"side_effect": FileNotFoundError(2, "No such file", r"C:\Users\Finn\python.exe")}):
            with mock.patch.object(server.subprocess, "run", **what), mock.patch.object(translation, "report") as log, self.assertRaises(RuntimeError) as c:
                server.read_picture("tree_image.py", Path("x.png"))
            self.assertNotRegex(str(c.exception), TECHNICAL)
            self.assertTrue(log.called, "the technical text is in the log")


if __name__ == "__main__":
    unittest.main()
