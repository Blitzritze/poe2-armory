"""Updates: what is offered, what may be unpacked, and that everything can be undone. Nothing is loaded from the internet."""
import contextlib
import io
import itertools
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import server  # noqa: E402
import updates  # noqa: E402

LOG = """# Changelog
## 1.2.0 (2027-01-05)
### Fixed
- A
- B, over
  two lines
### Important
- Read this

A paragraph after the list.
## 1.1.0 (2027-01-02)
Short text.
### New
- **C**
## 1.0.0 (not released yet)
First."""


class Changelog(unittest.TestCase):
    def test_reading(self):
        a, b, c = updates.read_changelog(LOG)
        self.assertEqual((a["version"], a["date"], a["sections"]), ("1.2.0", "2027-01-05", [["Important", ["Read this"]], ["Fixed", ["A", "B, over two lines"]]]))
        self.assertEqual((b["text"], b["sections"], c["text"]), ("Short text.", [["New", ["**C**"]]], "First."))

    def test_all_versions_in_between(self):
        german = "## 1.1.0 (2.1.2027)\n### New\n- Deutsch"
        found = updates.changes({"en": LOG, "de": german}, "de", "1.0.0", "1.2.0")
        self.assertEqual([(v["version"], v["date"]) for v in found], [("1.2.0", "2027-01-05"), ("1.1.0", "2.1.2027")])  # not translated: English
        self.assertEqual(updates.changes({"en": LOG}, "fr", "1.2.0", "1.2.0"), [])

    def test_the_file_of_this_repository(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        versions = updates.read_changelog(text)
        self.assertEqual(versions[0]["version"], updates.VERSION)
        self.assertEqual(re.findall(r"(?m)^### (.+)$", re.sub(r"(?s)<!--.*?-->", "", text)), [n for v in versions for n, _ in v["sections"]], "a heading that the app does not show")
        for v in versions:
            self.assertRegex(v["date"], r"^\d{4}-\d{2}-\d{2}$")


    def test_the_complete_list(self):
        text = "# All changes in 1.2.0\n\nIntro.\n\n## New (1)\n\n- Compare X (420c8a8)\n\n## AI (2)\n\n- Read (a) thing (1234567)\n- Say why (89abcdef0)\n"
        areas = [["New", ["Compare X"]], ["AI", ["Read (a) thing", "Say why"]]]
        self.assertEqual(updates.read_all_changes(text), areas)
        found = updates.changes({"en": LOG}, "en", "1.0.0", "1.2.0", {"1.2.0": text})
        self.assertEqual([(v["version"], v["all"]) for v in found], [("1.2.0", areas), ("1.1.0", [])], "a version before 1.17.0 has no such list")

    def test_the_complete_list_of_this_version(self):
        """_app/tools/all_changes.py writes it. Without it the package is not built."""
        everything = updates.all_changes(ROOT)
        self.assertIn(updates.VERSION, everything)
        for version, text in everything.items():
            for area, amount in re.findall(r"(?m)^## (.+) \((\d+)\)$", text):
                self.assertEqual(len(dict(map(tuple, updates.read_all_changes(text)))[area]), int(amount), (version, area))

    def test_the_titles_of_commits(self):
        sys.path.insert(0, str(ROOT / "_app" / "tools"))
        import all_changes
        import package
        areas = all_changes.grouped([("aaaaaaa", "fix(ai): read a verdict"), ("bbbbbbb", "feat(loot): compare Runic Ward"), ("ccccccc", "test(ai): try more"), ("ddddddd", "perf(game-data): load less"),
                                     ("eeeeeee", "fix: keep the window"), ("fffffff", "fix(ai)!: ask again"), ("0000000", "Merge x")])
        self.assertEqual(areas, [("New", ["Compare Runic Ward (bbbbbbb)"]), ("AI", ["Read a verdict (aaaaaaa)", "Ask again (fffffff)"]), ("Game data", ["Load less (ddddddd)"]), ("The app itself", ["Keep the window (eeeeeee)"])])
        notes = package.release_notes({"text": "Short.", "sections": [["New", ["**C**"]]]}, "# All\n\nIntro\n\n## AI (1)\n\n- Read a verdict (aaaaaaa)\n\n## Loot (1)\n\n- X (bbbbbbb)\n", "A.zip")
        self.assertEqual([z for z in notes.split("\n") if z.startswith(("#", "**D"))], ["### New", "**Download:** `A.zip`, unpack it and run `Start Armory.cmd`. The other files are for the update button.", "## All changes (2)", "### AI (1)", "### Loot (1)"])
        self.assertLess(len(package.release_notes(updates.read_changelog((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))[0], updates.all_changes(ROOT)[updates.VERSION], "A.zip")), 125000, "more is refused by GitHub")

    def test_what_is_new_in_every_language(self):
        import server
        old = server.language
        try:
            for code, word in (("en", "first public version"), ("de", "first public version"), ("fr", "first public version")):  # not translated: English
                server.language = lambda: code
                first = next(v for v in server.own_changelog() if v["version"] == "1.0.0")
                self.assertIn(word, first["text"], code)
        finally:
            server.language = old


class Looking(unittest.TestCase):
    def offer(self, *releases):
        def source(url):
            if url.startswith(updates.RELEASES):
                return json.dumps([{"tag_name": t, "draft": d, "prerelease": p, "html_url": "page", "assets": [{"name": n, "browser_download_url": f"{t}/{n}"} for n in names]}
                                   for t, d, p, names in releases]).encode()
            v = url.split("/")[0][1:]
            return json.dumps({"version": v, "programs": "x", "app": {"name": "a.zip"}, "full": {"name": "f.zip"}}).encode()
        return updates.look("1.0.0", source)

    def test_the_newest_complete_version(self):
        files = ("update.json", "a.zip", "f.zip")
        found = self.offer(("v1.2.0", False, False, files), ("v1.10.0", False, False, files), ("v2.0.0", True, False, files), ("v3.0.0", False, True, files),
                           ("v1.11.0", False, False, ("a.zip",)), ("v4.0.0-beta", False, False, files), ("other", False, False, files))
        self.assertEqual(found["version"], "1.10.0")
        self.assertIsNone(self.offer(("v1.0.0", False, False, files), ("v0.9.0", False, False, files)))
        self.assertIsNone(self.offer())

    def test_nothing_published(self):
        def source(url):
            raise urllib.error.HTTPError(url, 404, "", {}, io.BytesIO())
        self.assertIsNone(updates.look("1.0.0", source))


def shortcut(program: Path, arguments: str) -> bytes:
    """A .lnk like the one Windows writes, see [MS-SHLLINK]: a list of ids, the place on the drive, the description, the folder and the arguments."""
    text = lambda x: struct.pack("<H", len(x)) + x.encode("utf-16-le")  # noqa: E731
    path, wide = str(program).encode("latin-1", "replace") + b"\0", str(program).encode("utf-16-le") + b"\0\0"
    volume = struct.pack("<4I", 17, 3, 0, 16) + b"\0"
    at = 0x24 + len(volume)
    place = struct.pack("<8I", 0x24, 1, 0x24, at, 0, at + len(path) - 1, at + len(path), at + len(path) + len(wide) - 2) + volume + path + wide
    ids = struct.pack("<H", 4) + b"\x1f\x50" + b"\0\0"
    return (struct.pack("<I", 0x4C) + bytes.fromhex("0114020000000000c000000000000046") + struct.pack("<I", 0x1 | 0x2 | 0x4 | 0x10 | 0x20 | 0x80) + bytes(52)
            + struct.pack("<H", len(ids)) + ids + struct.pack("<I", len(place) + 4) + place + text("PoE 2 Armory") + text(str(program.parent)) + text(arguments) + bytes(4))


class Starter(unittest.TestCase):
    def test_a_folder_with_special_characters(self):
        """In “D:\\Games & Tools” everything behind the & would be a command of its own, and nothing would start. Between quotes it belongs to the name."""
        for f in ROOT.glob("Start Armory*.cmd"):
            for line in f.read_text(encoding="utf-8").splitlines():
                with self.subTest(f"{f.name}: {line}"):
                    self.assertNotRegex(re.sub('"[^"]*"', "", line), "%(~dp0|PYTHON%)")

    def test_options_are_handed_on(self):
        """The package has no “python” that could start server.py, so “Start Armory.cmd” takes the options. Outside of ( ) a bracket in a path is only a letter."""
        starters = list(ROOT.glob("Start Armory*.cmd"))
        self.assertEqual(len(starters), 2)
        for f in starters:
            lines = f.read_text(encoding="utf-8").splitlines()
            self.assertEqual([z.split("server.py")[1] for z in lines if "server.py" in z], [" --no-browser %*"], f.name)
            self.assertFalse([z for z in lines if z.rstrip().endswith("(")], f.name)
        for f in ("README.md", "docs/guide.md", "_app/self_test.py"):
            self.assertNotIn("python server.py", (ROOT / f).read_text(encoding="utf-8"), f)

    def test_the_start_with_windows_keeps_the_game_log(self):
        """If the app does not find it by itself, it would be missing after every start of the PC."""
        for found, given in ((None, 'D:\\R & D (2)\\Client.txt'), (Path("C:/Client.txt"), "")):
            with mock.patch.object(server, "GAME_LOG", Path(given) if given else found), mock.patch.object(server, "find_game_log", lambda f=found: f), mock.patch.object(server.subprocess, "run") as run, \
                 mock.patch.object(server, "AUTOSTART_LNK", Path(tempfile.gettempdir()) / "none.lnk"), mock.patch.object(server, "NO_WINDOW", 0):
                server.set_autostart(True)
            self.assertEqual(run.call_args.kwargs["env"]["ARGS"].split("--no-browser")[1], f' --game-log "{given}"' if given else "")

    def written(self, base: str) -> dict:
        with mock.patch.object(server, "GAME_LOG", None), mock.patch.object(server, "find_game_log", lambda: None), mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server, "BASE", base), mock.patch.object(server, "AUTOSTART_LNK", Path(tempfile.gettempdir()) / "none.lnk"), mock.patch.object(server, "NO_WINDOW", 0):
            server.set_autostart(True)
        return run.call_args.kwargs["env"]

    def test_the_start_with_windows_in_the_root_of_a_drive(self):
        """Windows reads \\" as a quotation mark that belongs to the text: the folder was “D:" --no-browser”."""
        for base, there in (("D:\\", '--base "D:\\\\" --no-browser'), ("D:\\Armory", '--base "D:\\Armory" --no-browser')):
            self.assertTrue(self.written(base)["ARGS"].endswith(there), self.written(base)["ARGS"])

    def test_the_start_with_windows_after_the_folder_was_moved(self):
        """The switch still showed on, and the shortcut led nowhere."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        for name in ("here", "other"):
            (folder / name / "_app").mkdir(parents=True)
            (folder / name / "_app/server.py").write_text("")
            (folder / name / "pythonw.exe").write_text("")
        lnk, here, other, gone = folder / "PoE 2 Armory.lnk", folder / "here", folder / "other", folder / "gone"
        arguments = lambda x, base=None: f'-X utf8 "{x / "_app/server.py"}" --base "{base or x}" --no-browser'  # noqa: E731
        for name, content, on, renewed in (
                ("ours", shortcut(here / "pythonw.exe", arguments(here)), True, False),
                ("the folder was moved", shortcut(gone / "pythonw.exe", arguments(gone)), False, True),
                ("another Armory that is there", shortcut(other / "pythonw.exe", arguments(other)), False, False),
                ("ours, with a Python that is gone", shortcut(gone / "pythonw.exe", arguments(here)), True, True),
                ("another one with a Python that is gone", shortcut(gone / "pythonw.exe", arguments(other)), False, False),
                ("ours, written in the root of a drive up to 1.19.0", shortcut(here / "pythonw.exe", arguments(here, "D:\\")), True, True),
                ("letters that Windows could not write", shortcut(folder / "???/pythonw.exe", arguments(folder / "???")), False, False),
                ("made by hand for Start Armory.cmd", shortcut(here / "pythonw.exe", ""), True, False),
                ("not a shortcut", b"nonsense", True, False)):
            with self.subTest(name), mock.patch.object(server, "AUTOSTART_LNK", lnk), mock.patch.object(server, "APP_DIR", here / "_app"), mock.patch.object(server, "MAIN_DIR", here), \
                 mock.patch.object(server, "set_autostart") as write:
                lnk.write_bytes(content)
                self.assertEqual(server.autostart_on(), on)
                server.refresh_autostart()
                self.assertEqual(write.call_args_list, [mock.call(True)] if renewed else [])
        lnk.write_bytes(shortcut(other / "pythonw.exe", arguments(other)))
        with mock.patch.object(server, "AUTOSTART_LNK", lnk), mock.patch.object(server, "APP_DIR", here / "_app"):
            server.set_autostart(False)
            self.assertTrue(lnk.exists(), "it belongs to the other one")
            lnk.write_bytes(shortcut(here / "pythonw.exe", arguments(here)))
            server.set_autostart(False)
            self.assertFalse(lnk.exists())
            self.assertFalse(server.autostart_on())

    def test_the_start_with_windows_after_an_update(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        (folder / "_app").mkdir()
        (folder / "_app/server.py").write_text("")
        for n in ("aaa", "bbb"):
            (folder / f"_programs/{n}/python").mkdir(parents=True)
            (folder / f"_programs/{n}/python/pythonw.exe").write_text("")
        (folder / "_programs/current.txt").write_text("bbb")
        for n, renewed in (("aaa", True), ("bbb", False)):
            with self.subTest(n), mock.patch.object(server, "AUTOSTART_LNK", folder / "x.lnk"), mock.patch.object(server, "APP_DIR", folder / "_app"), mock.patch.object(server, "MAIN_DIR", folder), \
                 mock.patch.object(server, "set_autostart") as write:
                (folder / "x.lnk").write_bytes(shortcut(folder / f"_programs/{n}/python/pythonw.exe", f'-X utf8 "{folder / "_app/server.py"}" --base "{folder}" --no-browser'))
                server.refresh_autostart()
                self.assertEqual(bool(write.call_count), renewed)

    def test_the_python_from_before_the_update(self):
        """Tried with the cmd of Wine. If the PC was switched off right after an update, nobody was there to go back, and a Python that Windows refuses could not do it either."""
        for name, exe in (("Start Armory.cmd", "pythonw.exe"), ("Start Armory (console).cmd", "python.exe")):
            lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
            part = lines[lines.index(":programs"):]
            self.assertEqual([z for z in part if not z.startswith("rem ")], [
                ":programs", "set BEFORE=", f'set "PYTHON=%~dp0_programs\\%PROGRAMS%\\python\\{exe}"',
                f'for /d %%p in (..\\_programs\\*) do if not "%%~nxp"=="%PROGRAMS%" if exist "%%p\\python\\{exe}" set "BEFORE=%%~fp\\python\\{exe}"',
                "if not defined BEFORE exit /b", '"%PYTHON%" -c "" 2>nul || set "PYTHON=%BEFORE%"', "exit /b"], name)
            self.assertEqual(lines[lines.index(":programs") - 2], "exit /b", "it does not run into this part")

    def test_the_starter_is_replaced_while_it_runs(self):
        """Its window stays open as long as the app runs, and Windows goes on at the same place in the file. Up to 1.18.0 “if errorlevel” was at this one."""
        text = "\r\n".join((ROOT / "Start Armory (console).cmd").read_text(encoding="utf-8").splitlines())
        self.assertEqual(text.index("if errorlevel 1 pause\r\nexit /b\r\n"), 307)


class AlreadyRunning(unittest.TestCase):
    """An Armory that had to take another port was not found by the next start. Then two of them watched the clipboard."""
    def setUp(self):
        self.mine = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.mine, True)
        p = mock.patch.object(server, "BASE", self.mine)
        p.start()
        self.addCleanup(p.stop)

    def serve(self, answer=None) -> int:
        """answer: of another program, None is this app"""
        class Other(server.BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(answer[1])
                with contextlib.suppress(OSError):
                    self.wfile.write(answer[0])

            def log_message(self, *a):
                pass
        web = server.SingleServer(("127.0.0.1", 0), Other if answer else server.Handler)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        return web.server_address[1]

    def test_the_same_folder_on_any_port(self):
        port = self.serve()
        with mock.patch.dict(server.STATUS, port=port):
            self.assertEqual(server.armory_here([*range(port - 3, port), port, port + 1]), port)
            answer = updates.urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=5).read()
            self.assertNotIn(self.mine.name.encode(), answer, "the answer does not name the folder")

    def test_others_do_not_count(self):
        ok = b"HTTP/1.0 200 OK\r\n\r\n"
        mark = json.dumps({"version": "1.0.0", "folder": server.folder_mark()}).encode()
        with mock.patch.object(server, "BASE", self.mine / "another"):
            others = [json.dumps({"version": "1.0.0", "folder": server.folder_mark()}).encode(), b'{"version": "1.0.0"}', b"[]", b"<html>", b"\xff"]
        ports = [self.serve((ok + x, 0)) for x in others] + [self.serve((b"no HTTP at all\r\n\r\n", 0))]
        self.assertIsNone(server.armory_here(ports))
        slow = [self.serve((ok, 5)) for _ in range(6)]
        start = time.monotonic()
        self.assertIsNone(server.armory_here(slow))
        self.assertLess(time.monotonic() - start, 3, "all at the same time")
        self.assertEqual(server.armory_here([*ports, *slow, p := self.serve((ok + mark, 0))]), p)

    def start(self, base: Path, port: int):
        """A real one"""
        p = subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "_app/server.py"), "--offline", "--no-logger", "--no-overlay", "--no-browser", "--base", str(base), "--port", str(port)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", env={**os.environ, "BROWSER": "true", "TMPDIR": str(self.mine), "TEMP": str(self.mine), "TMP": str(self.mine)})
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def test_the_same_folder_with_another_port(self):
        """The second one only asked the twenty ports that it would take itself. Then both ran, and every item was saved twice."""
        base = self.mine / "characters"
        shutil.copytree(ROOT / "tests" / "demo", base)
        with socket.socket() as a, socket.socket() as b:
            a.bind(("127.0.0.1", 0))
            b.bind(("127.0.0.1", 0))
            ports = a.getsockname()[1], b.getsockname()[1]
        both = [self.start(base, p) for p in ports]  # at the same time: the first one does not answer yet
        until = time.monotonic() + 60
        while (ended := [p for p in both if p.poll() is not None]) == [] and time.monotonic() < until:
            time.sleep(.1)
        self.assertEqual(len(ended), 1)
        self.assertRegex(ended[0].stdout.read(), rf"PoE 2 Armory is already running: http://127.0.0.1:({ports[0]}|{ports[1]})/")
        self.assertEqual(ended[0].returncode, 0)

    def test_one_that_does_not_answer(self):
        with mock.patch.object(server, "mark_folder", lambda port: 0), mock.patch.object(server, "ALONE_S", .1), mock.patch.object(server, "_LANGUAGE", "en"):
            with self.assertRaises(SystemExit) as e:
                server.another_one(8737, False)
            self.assertIn("Quit it first", str(e.exception))
            self.assertIsNone(server.another_one(8737, True), "after an update the new version starts in any case")

    def test_the_mark(self):
        with mock.patch.object(server.tempfile, "gettempdir", lambda: str(self.mine)), mock.patch.dict(server._MARKS, clear=True):
            self.assertIsNone(server.mark_folder(8738))
            mark = next(iter(server._MARKS.values()))
            self.assertIsNone(server.mark_folder(8738), "it is its own")
            with mock.patch.dict(server._MARKS, clear=True):  # as another process sees it
                self.assertEqual(server.mark_folder(8900), 8738)
                with mock.patch.object(server, "BASE", self.mine / "another"):
                    self.assertIsNone(server.mark_folder(8900), "other characters")
                    next(iter(server._MARKS.values())).close()
                server._MARKS.clear()
                mark.close()
                self.assertIsNone(server.mark_folder(8900), "the other one has ended")
                next(iter(server._MARKS.values())).close()
        with mock.patch.object(server.tempfile, "gettempdir", lambda: str(self.mine / "nowhere")):
            self.assertIsNone(server.mark_folder(8738), "without a folder for temporary files the app starts as before")

    def test_nobody_is_asked_about_a_free_port(self):
        """Windows takes two seconds to say that nobody listens there."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            free = s.getsockname()[1]
        with mock.patch("urllib.request.build_opener", side_effect=AssertionError):
            self.assertIsNone(server.armory_here([free]))


class Installing(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.base = self.dir / "app"
        for f, text in {"_app/server.py": "old", "_app/gone.py": "old", "_app/static/a.js": "same", "README.md": "old", "_app/icons/own.png": "downloaded",
                        "_app/overlay/settings.json": "mine", "Druid/character.json": "mine", "armory-settings.json": "mine", "_programs/current.txt": "p1\n",
                        "_programs/p1/python/python.exe": "1"}.items():
            self.write(self.base / f, text)
        self.write(self.base / "_app" / updates.MANIFEST, json.dumps({"version": "1.0.0", "programs": "p1", "files": {f: "" for f in ("_app/server.py", "_app/gone.py", "_app/static/a.js", "README.md")}}))
        self.before = self.content()

    def tearDown(self):
        until = time.monotonic() + 20
        while True:
            try:
                return shutil.rmtree(self.dir)
            except PermissionError:  # Windows keeps the folder of a program until it has ended
                if time.monotonic() > until:
                    raise
                time.sleep(.2)

    @staticmethod
    def write(p, text):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def content(self):
        return {p.relative_to(self.base).as_posix(): p.read_text(encoding="utf-8") for p in self.base.rglob("*") if p.is_file() and updates.WORK not in p.parts}

    def package(self, files, programs="p1", change=lambda m: None, extra=()):
        folder = self.dir / "build" / "PoE 2 Armory"
        shutil.rmtree(folder.parent, ignore_errors=True)
        for f, text in files.items():
            self.write(folder / f, text)
        m = {"version": "1.1.0", "programs": programs, "files": {f: updates.sha256(folder / f) for f in files if not f.startswith(updates.PROGRAMS)}}
        change(m)
        self.write(folder / "_app" / updates.MANIFEST, json.dumps(m))
        archive = self.dir / "p.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for p in folder.rglob("*"):
                if p.is_file():
                    z.write(p, f"{folder.name}/{p.relative_to(folder).as_posix()}")
            for name in extra:
                z.writestr(name, "x")
        return archive

    NEW = {"_app/server.py": "new", "_app/static/a.js": "same", "_app/added.py": "new", "README.md": "new"}

    def test_new_files_and_back(self):
        root = updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new")
        updates.put_in_place(self.base, root)
        now = self.content()
        self.assertEqual((now["_app/server.py"], now["_app/added.py"], "_app/gone.py" in now), ("new", "new", False))
        for f in ("_app/icons/own.png", "_app/overlay/settings.json", "Druid/character.json", "armory-settings.json"):
            self.assertEqual(now[f], self.before[f], "data is never touched")
        updates.restore(self.base)
        self.assertEqual(self.content(), self.before)
        self.assertEqual((updates.failed(self.base), updates.result(self.base)["ok"]), ("1.1.0", False))
        updates.mark_seen(self.base)
        self.assertIsNone(updates.result(self.base))

    def test_new_programs_and_back(self):
        root = updates.unpack(self.package({**self.NEW, "_programs/p2/python/python.exe": "2"}, "p2"), self.base / updates.WORK / "new")
        self.assertEqual(updates.download_kind(self.base, {"programs": "p2"}), "full")
        updates.put_in_place(self.base, root)
        self.assertEqual((updates.current_programs(self.base), updates.python_of(self.base, window=True).read_text()), ("p2", "2"))
        updates.restore(self.base)
        self.assertEqual((updates.current_programs(self.base), updates.download_kind(self.base, {"programs": "p1"})), ("p1", "app"))

    def test_interrupted_in_the_middle(self):
        root = updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new")
        real, count = updates._put, []

        def put(a, b):
            count.append(b)
            if len(count) == 3:
                raise PermissionError("locked")
            real(a, b)
        updates._put = put
        try:
            with self.assertRaises(PermissionError):
                updates.put_in_place(self.base, root)
        finally:
            updates._put = real
        self.assertEqual(self.content(), self.before)
        self.assertEqual((updates.result(self.base), updates.failed(self.base)), (None, None), "the reason has been said. It was never started, so nobody can say that it did not start")

    def test_switched_off_after_an_error(self):
        """A file was in use, and the PC was switched off while the old ones came back. Nobody could read the reason any more, so the next start says what has happened."""
        root = updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new")
        real, count = updates._put, []

        def put(a, b):
            count.append(b)
            if len(count) == 3:
                raise PermissionError("locked")
            if len(count) == 5:
                raise SystemExit
            real(a, b)
        with mock.patch.object(updates, "_put", put), self.assertRaises(SystemExit):
            updates.put_in_place(self.base, root)
        updates.repair(self.base)
        self.assertEqual(self.content(), self.before)
        self.assertTrue((updates.result(self.base) or {}).get("interrupted"), "nobody has been told")

    def killed(self, at: int, work) -> bool:
        """The PC is switched off before the step with this number. False if there are fewer steps."""
        class Off(BaseException):
            pass
        steps = iter(range(10 ** 6))

        def step(real):
            def run(*a, **k):
                if next(steps) == at:
                    raise Off
                return real(*a, **k)
            return run
        with mock.patch.multiple(updates, _put=step(updates._put), _state=step(updates._state), _copy=step(updates._copy)), \
                mock.patch.multiple(Path, unlink=step(Path.unlink), write_text=step(Path.write_text)), mock.patch.object(updates.os, "replace", step(updates.os.replace)), \
                mock.patch.object(updates.shutil, "rmtree", step(shutil.rmtree)):
            try:
                work()
            except Off:
                return True
        return False

    def start(self, seconds: float) -> str | None:
        """The app is started so many seconds after the update. As in server.py: with the version that is there, before anything else"""
        code = self.base / "_app/updates.py"
        version = "1.1.0" if code.exists() and code.read_text() == "new" else updates.VERSION
        with mock.patch.object(updates.time, "time", lambda: 1.8e9 + seconds), mock.patch.object(updates, "VERSION", version):
            return updates.repair(self.base)

    def test_switched_off_at_every_step(self):
        """There is never a mixture of two versions after the next start, and a new version that does not run does not stay."""
        new = {**self.NEW, "_app/updates.py": "new", "_programs/p2/python/python.exe": "2"}
        fresh, seen, at = self.dir / "fresh", [], 0
        shutil.copytree(self.base, fresh)
        while True:
            shutil.rmtree(self.base)
            shutil.copytree(fresh, self.base)
            root = updates.unpack(self.package(new, "p2"), self.base / updates.WORK / "new")
            if not self.killed(at, lambda: updates.put_in_place(self.base, root)):
                break
            before, server = self.content(), (self.base / "_app/server.py").read_text()
            again, now = self.start(0), self.content()
            complete = updates._state(self.base).get("step") == "starting"
            if complete:
                self.assertEqual((server, now["_app/added.py"], now["_app/updates.py"], "_app/gone.py" in now, updates.current_programs(self.base)), ("new", "new", "new", False, "p2"), at)
                self.assertIsNone(again, "it starts with the right files already")
                self.assertIsNone(updates.result(self.base), "nobody has seen it run yet")
                before, again = now, self.start(1000)  # it did not run
            result, now = updates.result(self.base), {k: v for k, v in self.content().items() if not k.startswith("_programs/p2/")}  # tidy_up() removes these
            self.assertEqual((now, updates.current_programs(self.base)), (self.before, "p1"), at)
            self.assertEqual(again, "restart" if before.get("_app/server.py") != now["_app/server.py"] or before.get("_app/updates.py") != now.get("_app/updates.py") else None, at)
            if result:
                self.assertTrue(result["interrupted"])
                self.assertIsNone(updates.failed(self.base), "the update is offered again")
            self.assertIsNone(self.start(2000), "only once")
            seen.append(result and ("complete" if complete else "back"))
            at += 1
        self.assertEqual(sorted(set(seen), key=seen.index), [None, "back", "complete"], seen)

    def test_the_starter_always_finds_its_programs(self):
        """Switched off while the file that names them is being written. The starter reads it, and only a version that starts can put everything back."""
        class Off(BaseException):
            pass

        def write_text(p, *a, **k):
            p.open("w").close()  # a file that has just been opened for writing is empty
            raise Off
        root = updates.unpack(self.package({**self.NEW, "_programs/p2/python/python.exe": "2"}, "p2"), self.base / updates.WORK / "new")
        for step, now in ((lambda: updates.put_in_place(self.base, root), "p1"), (lambda: updates.restore(self.base), "p2")):
            with self.subTest(now), mock.patch.object(Path, "write_text", write_text), self.assertRaises(Off):
                step()
            self.assertEqual(updates.current_programs(self.base), now)
            updates.repair(self.base)
            self.assertEqual({k: v for k, v in self.content().items() if not k.startswith("_programs/p2/")}, self.before)
            root = updates.unpack(self.package({**self.NEW, "_programs/p2/python/python.exe": "2"}, "p2"), self.base / updates.WORK / "new")
            updates.put_in_place(self.base, root)

    def test_switched_off_while_it_goes_back(self):
        root = updates.unpack(self.package({**self.NEW, "_app/updates.py": "new"}), self.base / updates.WORK / "new")
        updates.put_in_place(self.base, root)
        real, count = updates._put, []

        def put(a, b):
            count.append(b.name)
            if len(count) == 2:
                raise SystemExit
            real(a, b)
        with mock.patch.object(updates, "_put", put), self.assertRaises(SystemExit):
            updates.restore(self.base)  # the new version did not start
        self.assertEqual(count[0], "server.py", "with the old one the next start can go on")
        updates.repair(self.base)
        self.assertEqual((self.content(), updates.failed(self.base)), (self.before, "1.1.0"), "this version does not start, so it is not offered again")

    def test_switched_off_at_every_step_back(self):
        """The new version does not start, and the PC is switched off while the old files are being put back. After two more starts at the latest they are there."""
        updates.put_in_place(self.base, updates.unpack(self.package({**self.NEW, "_app/updates.py": "new"}), self.base / updates.WORK / "new"))
        installed, at = self.dir / "installed", 0
        shutil.copytree(self.base, installed)
        while self.killed(at, lambda: updates.restore(self.base)):
            for later in (0, 1000):
                with mock.patch.object(updates.time, "time", lambda: 1.8e9 + later), mock.patch.object(updates, "VERSION", "1.1.0"):
                    updates.repair(self.base)
            self.assertEqual(self.content(), self.before, at)
            at += 1
            shutil.rmtree(self.base)
            shutil.copytree(installed, self.base)
        self.assertGreater(at, 10)

    def test_nobody_waits_for_the_new_version_any_more(self):
        """The PC is switched off after the files are replaced. The next start shows whether the new version runs, and if it does not, the start after it goes back."""
        for runs in (False, True):
            updates.put_in_place(self.base, updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new"))
            new = self.content()
            with mock.patch.object(updates, "VERSION", "1.1.0"):
                self.assertIsNone(updates.repair(self.base))
                if runs:
                    updates.it_runs(self.base)
                    self.assertTrue(updates.result(self.base)["ok"])
                self.assertIsNone(updates.repair(self.base), "a second click right behind the first one")
            self.assertEqual(self.content(), new)
            with mock.patch.object(updates.time, "time", lambda: 4e9):
                self.assertIsNone(updates.repair(self.base), "the old version has been unpacked over it")
                self.assertEqual(self.content(), new)
                with mock.patch.object(updates, "VERSION", "1.1.0"):
                    self.assertEqual(updates.repair(self.base), None if runs else "restart")
            self.assertEqual(self.content(), new if runs else self.before)
            if not runs:
                self.assertTrue(updates.result(self.base)["interrupted"])
                self.assertIsNone(updates.failed(self.base), "it is offered again")

    def test_another_version_unpacked_by_hand(self):
        """An update was interrupted, and somebody helps themselves with the newest package. The files of long ago must not come back over it."""
        def put(a, b):
            if b.name == "README.md" and ("backup" in a.parts) == (step == "restoring"):
                raise SystemExit
            real(a, b)
        real = updates._put
        for step in ("replacing", "restoring", "replaced"):
            root = updates.unpack(self.package({**self.NEW, "_app/updates.py": "new"}), self.base / updates.WORK / "new")
            with mock.patch.object(updates, "_put", put if step != "replaced" else real), contextlib.suppress(SystemExit):
                updates.put_in_place(self.base, root)
                if step == "restoring":
                    updates.restore(self.base)
            with self.subTest(step):
                self.assertEqual(updates._state(self.base)["step"], step)
                for f in ("_app/server.py", "_app/updates.py", "README.md", "_app/newest.py"):
                    self.write(self.base / f, "newest")
                content = self.content()
                with mock.patch.object(updates, "VERSION", "1.2.0"):
                    self.assertIsNone(updates.repair(self.base))
                    updates.tidy_up(self.base)
                    self.assertFalse((self.base / updates.WORK / "new").exists())
                    updates.undo(self.base, placed=True)
                    self.assertIsNone(updates.result(self.base))
                self.assertEqual(self.content(), content)
            self.tearDown()
            self.setUp()

    def test_the_same_version_unpacked_by_hand(self):
        """The update got stuck in the middle, or its way back did. The newest package is that of the same version, so this is what most people will unpack over it."""
        def put(a, b):
            if b.name == "README.md" and ("backup" in a.parts) == (step == "restoring"):
                raise SystemExit
            real(a, b)
        real = updates._put
        for step, runs in itertools.product(("replacing", "restoring"), (True, False)):
            archive = self.package(self.NEW)
            root = updates.unpack(archive, self.base / updates.WORK / "new")
            with mock.patch.object(updates, "_put", put), contextlib.suppress(SystemExit):
                updates.put_in_place(self.base, root)
                updates.restore(self.base)
            with self.subTest(step, runs=runs), mock.patch.object(updates, "VERSION", "1.1.0"):
                self.assertEqual(updates._state(self.base)["step"], step)
                with zipfile.ZipFile(archive) as z:
                    for f in z.namelist():
                        self.write(self.base / f.split("/", 1)[1], z.read(f).decode("utf-8"))
                updates.repair(self.base)
                new = self.content()
                self.assertEqual((new["_app/server.py"], new["README.md"], "_app/gone.py" in new), ("new", "new", False))
                if runs:
                    updates.it_runs(self.base)
                with mock.patch.object(updates.time, "time", lambda: 9e9):  # the next start
                    updates.repair(self.base)
                self.assertEqual(self.content(), new if runs else self.before)
            self.tearDown()
            self.setUp()

    def installed(self, **files):
        updates.put_in_place(self.base, updates.unpack(self.package({**self.NEW, **files}), self.base / updates.WORK / "new"))

    def test_a_start_that_ends_with_a_reason(self):
        """“--help” or no free port at the first start: 90 seconds later the next start took back a version that was fine."""
        self.installed()
        new = self.content()
        with mock.patch.object(updates, "VERSION", "1.1.0"):
            for seconds, how in ((0, updates.not_counted), (1000, updates.not_counted), (2000, lambda base: None)):  # the last one crashes
                with mock.patch.object(updates.time, "time", lambda: 1.8e9 + seconds):  # noqa: B023 - used right away
                    self.assertIsNone(updates.repair(self.base))
                    self.assertEqual(self.content(), new, seconds)
                    with mock.patch.object(updates.os, "getpid", lambda: 1):
                        updates.not_counted(self.base)  # another process says nothing about this start
                    self.assertEqual(updates._state(self.base)["step"], "starting")
                    how(self.base)
            with mock.patch.object(updates.time, "time", lambda: 1.8e9 + 3000):
                self.assertEqual(updates.repair(self.base), "restart")
        self.assertEqual(self.content(), self.before)

    def test_the_end_of_a_start_is_told(self):
        """What server.py does when it ends. In a package of its own, with the state of a first start."""
        base = self.dir / "package"
        shutil.copytree(ROOT / "_app", base / "_app", ignore=lambda d, names: [n for n in names if Path(d, n).is_dir() and n not in ("static", "languages", "templates") or n == "armory.log"])
        begin = "import runpy, sys; sys.path.insert(0, sys.argv[1]); import updates; updates.wait_for_first = {}; sys.argv = ['server.py', *sys.argv[2:]]; runpy.run_path(updates.__file__[:-10] + 'server.py', run_name='__main__')"
        for args, does, step in ((["--help"], "None", "replaced"), (["--port", "x"], "None", "replaced"), ([], "lambda base: 'back'", "replaced"), ([], "lambda base: 1 / 0", "starting")):  # the last one crashes
            updates._state(base, step="replaced", to=updates.VERSION, **{"from": "1.0.0"})
            r = subprocess.run([sys.executable, "-X", "utf8", "-c", begin.format(does), str(base / "_app"), *args], capture_output=True, text=True, encoding="utf-8", timeout=60)
            s = updates._state(base)
            self.assertEqual((s["step"], bool(s.get("since"))), (step, True), r.stderr[-300:])

    def test_the_state_is_in_use_for_longer(self):
        """A backup program had it open for more than three seconds. The app started with files of two versions."""
        clock = [0.0]

        def sleep(s):
            clock[0] += s

        def read(p, real=Path.read_bytes):
            if p.name == "state.json" and clock[0] < until:
                raise PermissionError(13, "Access is denied", p.name)
            return real(p)
        real, count = updates._put, []

        def put(a, b):
            count.append(b)
            if len(count) == 3:
                raise SystemExit
            real(a, b)
        with mock.patch.object(updates, "_put", put), self.assertRaises(SystemExit):
            self.installed()
        with mock.patch.object(updates.time, "monotonic", lambda: clock[0]), mock.patch.object(updates.time, "sleep", sleep), mock.patch.object(Path, "read_bytes", read):
            until, mixture = 1000, self.content()
            self.assertIsNone(updates.repair(self.base))
            self.assertEqual((self.content(), 55 < clock[0] < 70), (mixture, True), "not without an end")
            clock[0], until = 0.0, 20
            updates.repair(self.base)
            self.assertEqual(self.content(), self.before)
            m = json.loads((self.base / "_app" / updates.MANIFEST).read_text())
            m["files"] = {f: updates.sha256(self.base / f) for f in m["files"]}
            self.write(self.base / "_app" / updates.MANIFEST, json.dumps(m))
            clock[0], until = 0.0, 1000
            with mock.patch.object(updates, "VERSION", "1.0.0"):
                self.assertIsNone(updates.repair(self.base))
            self.assertLess(clock[0], 4, "all files are right, so nobody has to wait")

    def test_unpacked_by_hand_after_a_crash(self):
        """The new version crashed at its first start, and somebody unpacks the same one again. The next start took that back."""
        self.installed()
        with mock.patch.object(updates, "VERSION", "1.1.0"):
            with mock.patch.object(updates.time, "time", lambda: 1.8e9):
                updates.repair(self.base)
            for f in ("_app/server.py", "README.md", "_app/added.py", "_app/static/a.js"):
                os.utime(self.base / f, (1.5e9, 1.5e9))  # as in the package
            new = self.content()
            with mock.patch.object(updates.time, "time", lambda: 1.8e9 + 1000):
                self.assertIsNone(updates.repair(self.base))
                self.assertEqual(self.content(), new)
            with mock.patch.object(updates.time, "time", lambda: 1.8e9 + 2000):
                self.assertEqual(updates.repair(self.base), "restart", "it has crashed again")
        self.assertEqual(self.content(), self.before)

    def test_a_second_start_while_the_first_one_begins(self):
        """It took the port of the one the update had just started. That looked like a crash, and a good version was taken back."""
        def another(step, wait=.4):
            t = threading.Timer(wait, lambda: updates._state(self.base, step=step) if step else alive.clear())
            t.start()
            self.addCleanup(t.join)
        alive = {4711}
        with mock.patch.object(updates, "VERSION", "1.1.0"), mock.patch.object(updates, "_alive", lambda pid: pid in alive):
            for step, answer in (("done", "runs"), ("restoring", "back"), ("interrupted", "back"), ("replaced", None)):
                self.installed()
                with mock.patch.object(updates.os, "getpid", lambda: 4711):
                    updates.repair(self.base)
                    self.assertIsNone(updates.wait_for_first(self.base), "it is the first one itself")
                self.assertIsNone(updates.repair(self.base))
                another(step)
                self.assertEqual(updates.wait_for_first(self.base), answer, step)
            updates._state(self.base, step="starting")
            another(None)
            start = time.monotonic()
            self.assertIsNone(updates.wait_for_first(self.base), "it has ended, and nobody brings the old one back")
            self.assertTrue(4 < time.monotonic() - start < 9)
            start = time.monotonic()
            self.assertIsNone(updates.wait_for_first(self.base), "it had ended before")
            alive.add(4711)
            updates._state(self.base, since=time.time() - 100)
            self.assertIsNone(updates.wait_for_first(self.base), "too long ago, another program has its number now")
            self.assertLess(time.monotonic() - start, 1)

    def test_unfinished_files_are_removed(self):
        """The PC was switched off while they were being written."""
        self.installed()
        updates._state(self.base, step="done")
        left = ["_app/server.py.update", "README.md.update", "_app/gone.py.update", "_app/added.py.update", f"_app/{updates.MANIFEST}.update", "_programs/current.txt.update"]
        others = ["Druid/gear.txt.update", "mine.update", "_app/icons/own.png.update"]
        for f in (*left, *others):
            self.write(self.base / f, "x")
        updates.tidy_up(self.base)
        self.assertEqual([f for f in (*left, *others) if (self.base / f).exists()], others)

    def test_other_unfinished_files_are_removed(self):
        folders = {**{n: self.dir / n for n in ("base", "app", "icons", "tree", "copies")}, "data": self.dir / "app" / "game-data"}
        left = {"base": ["self-test-0123abcd.tmp", "armory-settings.json.tmp"], "app": ["self-test-0123abcd.tmp"], "icons": ["a.png.1234.tmp", "Storm_Wand.webp.99.tmp", "index.json.tmp"],
                "data": ["mods.json.tmp"], "tree": ["compact.json.tmp", "assets/skills.webp.tmp"], "copies": ["results.json.gz.new"]}
        others = {"base": ["my.tmp", "Druid/gear.txt.tmp", "Druid/self-test-0123abcd.tmp", "armory-settings.json"], "app": ["x.json.tmp"], "icons": ["a.png", "a.tmp"], "data": ["mods.json", "notes.tmp"]}
        for k, names in [*left.items(), *others.items()]:
            for f in names:
                self.write(folders[k] / f, "x")
                os.utime(folders[k] / f, (1.5e9, 1.5e9))
        self.write(folders["data"] / "names.json.tmp", "x")  # just now
        with mock.patch.multiple(server, BASE=folders["base"], APP_DIR=folders["app"]), mock.patch.object(server.images, "DIR", folders["icons"]), \
                mock.patch.object(server.tree, "DIR", folders["tree"]), mock.patch.object(server.pob_calc, "COPIES", folders["copies"]):
            server.remove_leftovers()
        self.assertEqual([f"{k}/{f}" for k, names in left.items() for f in names if (folders[k] / f).exists()], [])
        self.assertEqual([f"{k}/{f}" for k, names in others.items() for f in names if not (folders[k] / f).exists()], [])
        self.assertTrue((folders["data"] / "names.json.tmp").exists())

    def test_an_interrupted_update_from_1_12_1(self):
        """Up to 1.12.1 the app replaces its files in the order of the new manifest. Most interruptions left a mixture that did not start any more."""
        with mock.patch.dict(sys.modules), mock.patch.object(sys, "path", [str(ROOT / "_app" / "tools"), *sys.path]):
            import package
            order = package.app_files()
        self.assertEqual((order[:2], len(order) == len(set(order))), (["_app/updates.py", "_app/server.py"], True))
        old = {**{f: "old" for f in self.NEW}, "_app/updates.py": "old", "_app/z.py": "old", "_app/a.py": "old"}
        del old["_app/added.py"]
        files = sorted([*old, "_app/added.py"], key=lambda f: (order.index(f) if f in order[:2] else 2, f))
        for at in range(len(files) + 1):
            shutil.rmtree(self.base)
            for f, text in {**old, f"_app/{updates.MANIFEST}": json.dumps({"version": "1.12.1", "programs": "p1", "files": {f: "" for f in old}})}.items():
                self.write(self.base / f, text)
                self.write(self.base / updates.WORK / "backup" / f, text)
            for f, text in (("p1/python/python.exe", "1"), ("p2/python/python.exe", "2"), ("current.txt", "p2\n")):
                self.write(self.base / updates.PROGRAMS / f, text)
            updates._state(self.base, step="replacing", to=updates.VERSION, added=["_app/added.py"], programs="p1", **{"from": "1.12.1"})
            for f in files[:at]:
                self.write(self.base / f, "new")
            if (self.base / "_app/server.py").read_text() == "new":  # before that, the old one starts and does not repair anything
                with mock.patch.object(updates, "_refused", lambda base: False):
                    self.assertEqual(updates.repair(self.base), "restart", at)
                self.assertEqual({f: (self.base / f).read_text() for f in old}, old, at)
                self.assertEqual(((self.base / "_app/added.py").exists(), updates.current_programs(self.base)), (False, "p1"), at)
            else:
                self.assertLess(at, 2)

    def test_the_page_can_read_the_state_while_it_is_written(self):
        """Windows refuses both for a moment. Without the old state the update could not be undone."""
        updates._state(self.base, step="replacing", to="1.1.0")
        for name in ("read_bytes", "replace"):
            real, refused = getattr(Path, name), []

            def busy(*a, real=real, refused=refused):
                if len(refused) < 3:
                    refused.append(a)
                    raise PermissionError(13, "Access is denied")
                return real(*a)
            with self.subTest(name), mock.patch.object(Path, name, busy):
                updates._state(self.base, step="replaced")
                self.assertEqual((len(refused), updates._state(self.base)), (3, {"step": "replaced", "to": "1.1.0"}))

    def test_a_second_start_waits_for_the_update(self):
        updates._state(self.base, step="replacing", to="1.1.0")
        go, held = threading.Event(), threading.Event()

        def other():
            with updates._alone(self.base):
                held.set()
                go.wait(5)
                updates._state(self.base, step="replaced")
        t = threading.Thread(target=other)
        t.start()
        held.wait(5)
        with self.assertRaises(RuntimeError), updates._alone(self.base, patience=.1):
            pass
        threading.Timer(.3, go.set).start()
        self.assertEqual(updates.repair(self.base), "busy")
        t.join()
        self.assertEqual(self.content(), self.before)

    def test_packages_that_are_refused(self):
        target = self.base / updates.WORK / "new"
        for name, archive in (("changed file", lambda: self.package(self.NEW, change=lambda m: m["files"].update({"README.md": "0" * 64}))),
                              ("character folder", lambda: self.package({**self.NEW, "Druid/character.json": "x"})),
                              ("way out of the folder", lambda: self.package(self.NEW, extra=["PoE 2 Armory/_app/../../evil.py"])),
                              ("way out, programs", lambda: self.package(self.NEW, extra=["PoE 2 Armory/_programs/../evil.py"])),
                              ("no app in it", lambda: self.package({"README.md": "x"}))):
            with self.subTest(name), self.assertRaises(RuntimeError):
                updates.unpack(archive(), target)
        self.assertEqual(self.content(), self.before)

    def test_damaged_download(self):
        file = self.dir / "file"
        file.write_bytes(b"12345")
        good = {"size": 5, "sha256": updates.sha256(file)}
        updates.download(file.as_uri(), self.dir / "copy", good)
        for wrong in ({**good, "size": 4}, {**good, "size": 6}, {**good, "sha256": "0" * 64}):
            with self.assertRaises(RuntimeError):
                updates.download(file.as_uri(), self.dir / "copy", wrong)
            self.assertFalse((self.dir / "copy").exists())

    SERVER = """import http.server, sys

class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"version": "1.1.0"}')

    def log_message(self, *a):
        pass

ports = [int(b) for a, b in zip(sys.argv, sys.argv[1:]) if a == "--port"]
server = http.server.HTTPServer(("127.0.0.1", ports[-1] if ports else 0), Answer)
server.timeout = 20
server.handle_request()
"""

    def test_the_new_version_gets_the_port_of_the_old_one(self):
        """Another program had the usual port when the app started, so it runs on the next one. The page and the update wait for the new version there."""
        self.write(self.base / "_app/server.py", self.SERVER)
        (self.base / "_programs/current.txt").unlink()  # with the Python that runs the tests
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        ended = subprocess.Popen([sys.executable, "-c", ""])
        ended.wait()
        updates._state(self.base, step="replaced", to="1.1.0")
        for args in ([], ["--port", "8737"]):
            with self.subTest(args), mock.patch.object(updates, "VERSION", "1.1.0"):
                self.assertTrue(updates.wait_and_start(self.base, port, "1.1.0", ended.pid, args, patience=15))
        self.assertEqual(updates.result(self.base)["ok"], True)

    def test_a_relative_folder_stays_the_same(self):
        """“server.py --base characters” counts from the folder in which it was typed, also after an update and after going back.
        At the first update from 1.15.0 the small program is started in the main folder and not told where that was: then it counts from _app, as it always did there."""
        self.write(self.base / "_app/server.py", "import pathlib, sys\nwith open(pathlib.Path(__file__).with_name('started.txt'), 'a', encoding='utf-8') as f: print(pathlib.Path(sys.argv[2]).resolve(), file=f)\n")
        (self.base / "_programs/current.txt").unlink()  # with the Python that runs the tests
        here = self.dir / "typed here"
        here.mkdir()
        code = ("import sys, pathlib; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); base = pathlib.Path(sys.argv[2]); sys.argv[1:] = ['--base', 'characters']; "
                "import updates; updates._start(base, sys.argv[1:]).wait(); updates.start_again(base)")
        (self.base / updates.WORK).mkdir()
        with mock.patch.object(updates.subprocess, "Popen") as popen, mock.patch.object(updates.os, "getcwd", lambda: str(here)):
            updates.restart(self.base, 1, "1.1.0", [])
        told = popen.call_args.kwargs.get("env")
        for env, cwd, folder in ((told, here, here), ({k: v for k, v in os.environ.items() if k != "ARMORY_STARTED_IN"}, self.base, self.base / "_app")):
            (self.base / "_app/started.txt").unlink(missing_ok=True)
            subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(ROOT / "_app"), str(self.base)], cwd=cwd, env=env, timeout=60)
            started, again = (self.base / "_app/started.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual((started, again), (str((folder / "characters").resolve()), str((cwd / "characters").resolve())), "again: a process that starts itself again stays in its folder")
        self.assertEqual(told["ARMORY_STARTED_IN"], str(here))

    NO_FILE = "The update did not work: The app (cannot use the file “[^/]+” right now|could not read or write a file)"

    def click(self, download, restart=None) -> str | None:
        """“Update now” → what the window says if it does not work"""
        def load(url, target, entry, progress):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(download, target)

        def at_once(target, daemon):
            return mock.Mock(start=target)
        info = {"programs": "p1", "app": {"name": "small.zip"}, "full": {"name": "big.zip"}}
        with mock.patch.object(server, "MAIN_DIR", self.base), mock.patch.multiple(updates, download=download if callable(download) else load, restart=restart), \
                mock.patch.object(server.threading, "Thread", at_once), mock.patch.object(server.translation, "report"), mock.patch.object(server, "backup_before_update"), \
                mock.patch.object(server.time, "sleep"), mock.patch.object(server.os, "_exit"), \
                mock.patch.dict(server.UPDATE, step=None, error=None, found={"version": "1.1.0", "files": {"small.zip": ""}, "info": info}):
            server.install_update()
            self.assertEqual(server.UPDATE["step"], None if server.UPDATE["error"] else "restart")
            return server.UPDATE["error"]

    def test_ollama_ends_with_the_old_version(self):
        """The new one no longer knows that the app has started it: Ollama and its model would stay in the memory, also after “Quit Armory”."""
        ollama = mock.Mock(poll=lambda: None)
        with mock.patch.object(server.ai, "_OLLAMA_PROCESS", ollama):
            self.assertIsNone(self.click(self.package(self.NEW), mock.Mock()))
        ollama.terminate.assert_called_once_with()

    def test_windows_refuses_to_start_the_new_version(self):
        """For example because a virus scanner has moved the new Python away. It counts like a version that does not start."""
        updates.put_in_place(self.base, updates.unpack(self.package({**self.NEW, "_programs/p2/python/python.exe": "2"}, "p2"), self.base / updates.WORK / "new"))
        started = []

        def start(base, args):
            started.append(updates.current_programs(base))
            if started[-1] == "p2":
                raise PermissionError(13, "Access is denied")
        with mock.patch.multiple(updates, _start=start, _alive=lambda pid: False):
            self.assertFalse(updates.wait_and_start(self.base, 1, "1.1.0", 1, [], patience=1))
        self.assertEqual(started, ["p2", "p1"], "the old one runs again")
        self.assertEqual((self.content()["_app/server.py"], updates.failed(self.base)), ("old", "1.1.0"))

    def test_switched_off_when_windows_has_refused_the_new_python(self):
        """The old files are coming back. The next start can only go on with that if it does not try the new Python again."""
        def put(a, b):
            if b.name == "README.md":
                raise SystemExit
            real(a, b)
        real = updates._put
        updates.put_in_place(self.base, updates.unpack(self.package({**self.NEW, "_programs/p2/python/python.exe": "2"}, "p2"), self.base / updates.WORK / "new"))
        with mock.patch.object(updates, "_put", put), self.assertRaises(SystemExit):
            updates.restore(self.base)
        self.assertEqual((updates.current_programs(self.base), self.content()["_app/server.py"], self.content()["README.md"]), ("p1", "old", "new"))

    def test_switched_off_before_anybody_noticed_that_the_new_python_does_not_start(self):
        """The starter then takes the one from before the update. It puts everything back, but only if the new one really does not start: the shortcut for starting with Windows also still names the old one."""
        old = self.base / "_programs/p1/python/pythonw.exe"
        shutil.copy2(old.with_name("python.exe"), old)
        fresh = self.dir / "fresh"
        shutil.copytree(self.base, fresh)
        for step in ("replaced", "starting", "replacing", "done"):
            for starts in (False, True):
                with self.subTest(step, starts=starts):
                    shutil.rmtree(self.base)
                    shutil.copytree(fresh, self.base)
                    before = self.content()
                    updates.put_in_place(self.base, updates.unpack(self.package({**self.NEW, "_programs/p2/python/pythonw.exe": "#!/bin/sh\n"}, "p2"), self.base / updates.WORK / "new"))
                    updates._state(self.base, step=step, since=updates.time.time())
                    installed = self.content()
                    with mock.patch.object(updates, "VERSION", "1.1.0"), mock.patch.object(updates.sys, "executable", str(old)), \
                         mock.patch.object(updates.subprocess, "run", **{"return_value": mock.Mock(returncode=0)} if starts else {"side_effect": PermissionError(5, "blocked")}):
                        again = updates.repair(self.base)
                    now = {k: v for k, v in self.content().items() if not k.startswith("_programs/p2/")}
                    if starts or step == "done":  # it has run before, so this is no reason to go back
                        self.assertEqual((again, self.content()), (None, installed))
                    else:
                        self.assertEqual((again, now, updates.current_programs(self.base), updates.failed(self.base)), ("restart", before, "p1", "1.1.0"))

    def test_a_file_is_in_use_when_the_old_version_comes_back(self):
        """The small program was the only one that could bring the app back, and it ended with an error."""
        def put(a, b):
            if "backup" in a.parts and b.name == "README.md":
                tries.append(b)
                if len(tries) <= times:
                    raise PermissionError(13, "Access is denied", b.name)
            real(a, b)
        real = updates._put
        for times, back in ((2, True), (99, False)):
            tries, started = [], []
            updates.put_in_place(self.base, updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new"))
            with self.subTest(times), mock.patch.object(updates, "_put", put), mock.patch.object(updates.time, "sleep"), \
                    mock.patch.multiple(updates, _start=lambda base, args: started.append(self.content()["_app/server.py"]), _alive=lambda pid: False):
                self.assertFalse(updates.wait_and_start(self.base, 1, "1.1.0", 1, []))
                self.assertEqual(started, ["new", "old"])
                self.assertEqual((self.content() == self.before, updates.failed(self.base)), (True, "1.1.0") if back else (False, None))
                times = 0
                updates.repair(self.base)  # the app does this at its start
                self.assertEqual((self.content(), updates.failed(self.base)), (self.before, "1.1.0"))
            self.tearDown()
            self.setUp()

    def test_the_first_file_is_in_use_for_minutes(self):
        """Then all files are still the new ones, as if somebody had unpacked them by hand, and the version that does not run was started once more."""
        def put(a, b):
            if "backup" in a.parts and b.name == used:
                raise PermissionError(13, "Access is denied", b.name)
            real(a, b)
        real = updates._put
        self.write(self.base / "_app/updates.py", "old")
        before = self.content()
        for again, used in itertools.product((False, True), ("server.py", "updates.py")):  # again: the state still knows how it went the last time
            updates.put_in_place(self.base, updates.unpack(self.package({**self.NEW, "_app/updates.py": "new"}), self.base / updates.WORK / "new"))
            with self.subTest(used, again=again):
                with mock.patch.object(updates, "_put", put), self.assertRaises(PermissionError):
                    updates.restore(self.base)
                with mock.patch.object(updates, "VERSION", "1.1.0"):  # the next start
                    self.assertEqual(updates.repair(self.base), "restart")
                self.assertEqual((self.content(), updates.failed(self.base)), (before, "1.1.0"))

    def test_windows_refuses_the_new_python_while_a_file_is_in_use(self):
        """The first old file could not come back for a minute. The starter still named the new Python then, and nothing started any more."""
        def put(a, b):
            if "backup" in a.parts and b.name == used:
                raise PermissionError(13, "Access is denied", b.name)
            real(a, b)

        def start(base, args):
            started.append(updates.current_programs(base))
            if started[-1] == "p2":
                raise PermissionError(5, "Access is denied")
        real = updates._put
        self.write(self.base / "_app/updates.py", "old")
        before = self.content()
        for used in ("server.py", "updates.py", "README.md"):
            started = []
            updates.put_in_place(self.base, updates.unpack(self.package({**self.NEW, "_app/updates.py": "new", "_programs/p2/python/python.exe": "2"}, "p2"), self.base / updates.WORK / "new"))
            with self.subTest(used), mock.patch.object(updates, "_put", put), mock.patch.object(updates.time, "sleep"), mock.patch.multiple(updates, _start=start, _alive=lambda pid: False):
                self.assertFalse(updates.wait_and_start(self.base, 1, "1.1.0", 1, [], patience=1))
            self.assertEqual(started, ["p2", "p1"], used)
            with mock.patch.object(updates, "VERSION", updates.VERSION if used == "README.md" else "1.1.0"):  # what starts then goes on with it
                updates.repair(self.base)
            self.assertEqual(({k: v for k, v in self.content().items() if not k.startswith("_programs/p2/")}, updates.failed(self.base)), (before, "1.1.0"), used)

    def test_unpacked_by_hand_after_an_update_of_an_older_version(self):
        """Up to 1.15.0 the state did not say whether old files are back in place. A new version that somebody had unpacked over them by hand was undone at its first start."""
        new = {**self.NEW, "_app/updates.py": "new"}
        updates.put_in_place(self.base, updates.unpack(self.package(new), self.base / updates.WORK / "new"))
        files = self.content()
        s = json.loads((self.base / updates.WORK / "state.json").read_text(encoding="utf-8"))
        for back, expected in ((None, None), (True, None), (False, "restart")):  # False: all files are still the new ones, nobody has unpacked anything
            (self.base / updates.WORK / "state.json").write_text(json.dumps({**s, "step": "restoring", "then": "interrupted", **({} if back is None else {"back": back})}), encoding="utf-8")
            with self.subTest(back), mock.patch.object(updates, "VERSION", "1.1.0"):
                self.assertEqual(updates.repair(self.base), expected)
                self.assertEqual(self.content(), self.before if expected else files)

    def test_the_new_python_is_gone(self):
        """The new version would run with the old Python this time. But the starter takes the one that is named, so nothing would start any more tomorrow."""
        self.write(self.base / "_programs/p1/python/pythonw.exe", "1")
        updates.put_in_place(self.base, updates.unpack(self.package({**self.NEW, "_programs/p2/python/python.exe": "2"}, "p2"), self.base / updates.WORK / "new"))
        started = []

        def popen(cmd, **k):
            started.append(cmd[0])
            return mock.Mock(poll=lambda: None)
        with mock.patch.object(updates.subprocess, "Popen", popen), mock.patch.multiple(updates, _alive=lambda pid: False, _answers=lambda port: "1.1.0"):
            self.assertFalse(updates.wait_and_start(self.base, 1, "1.1.0", 1, [], patience=1))
        self.assertEqual(started, [str(self.base / "_programs/p1/python/pythonw.exe")])
        self.assertEqual((updates.current_programs(self.base), updates.failed(self.base)), ("p1", "1.1.0"))

    def test_the_new_version_runs_but_does_not_answer_in_time(self):
        """The PC was asleep meanwhile, or the new version had to take another port. It must not be ended and undone because of that."""
        for what in ("asleep", "another port"):
            updates.put_in_place(self.base, updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new"))
            new, now, answers = self.content(), [1.8e9], [None, None, "1.1.0"]

            def sleep(seconds):
                now[0] += 3600 if what == "asleep" else seconds
                if what == "another port":
                    updates.it_runs(self.base)
            with self.subTest(what), mock.patch.multiple(updates, _start=mock.Mock(return_value=mock.Mock(poll=lambda: None)), _alive=lambda pid: False, VERSION="1.1.0",
                                                         _answers=lambda port: answers.pop(0) if what == "asleep" and answers else None), \
                    mock.patch.multiple(updates.time, time=lambda: now[0], sleep=sleep):
                self.assertTrue(updates.wait_and_start(self.base, 1, "1.1.0", 1, []))
                self.assertEqual((self.content(), updates.result(self.base)["ok"]), (new, True))
                updates.restore(self.base)
                self.assertEqual(self.content(), new, "it runs, so nothing goes back any more")
            self.tearDown()
            self.setUp()

    def test_tidying_up(self):
        """The app can have been quit while it was loading its very first update. While files are being replaced, everything is still needed."""
        loaded = ("_update/download/small.zip", "_update/new/PoE 2 Armory/_app/server.py", "_programs/p0/python/python.exe")
        for step, stays in ((None, False), ("replacing", True), ("replaced", True), ("starting", True), ("restoring", True), ("restored", False), ("interrupted", False), ("done", False), ("starting", False)):
            for f in loaded:
                self.write(self.base / f, "x")
            if step:
                updates._state(self.base, step=step, to=updates.VERSION if stays else "1.1.0")  # the last one: the old version has been unpacked over the new one
            updates.tidy_up(self.base)
            with self.subTest(step):
                self.assertEqual([(self.base / f).exists() for f in loaded], [stays] * 3)
                self.assertTrue((self.base / "_programs/p1/python/python.exe").exists())

    def test_the_characters_lie_somewhere_else(self):
        """Started with --base. The update belongs to the app, and in the folder of the characters nothing of it has a place."""
        characters, started = self.dir / "characters", mock.Mock()
        self.write(characters / "Druid/character.json", "mine")
        with mock.patch.object(server, "BASE", characters):
            self.assertIsNone(self.click(self.package(self.NEW), started))
            self.assertEqual([p.name for p in characters.iterdir()], ["Druid"])
            self.assertEqual((self.content()["_app/server.py"], started.call_args[0][0]), ("new", self.base))
            self.write(self.base / "_programs/p1/electron/electron.exe", "x")
            with mock.patch.object(server, "MAIN_DIR", self.base):
                self.assertEqual(server.overlay_program(), self.base / "_programs/p1/electron/electron.exe")
                self.assertEqual(server.image_python(), self.base / "_programs/p1/python/python.exe")
                self.assertEqual(server.update_details()["kind"], "package")

    def test_a_failed_update_leaves_nothing_behind(self):
        """On a full disk what it has loaded would still take up the room, and the app could not save anything any more."""
        def full(url, target, entry, progress):
            self.write(target, "the first half")
            raise OSError(28, "No space left on device")
        incomplete = self.package(self.NEW, change=lambda m: m["files"].update({"_app/missing.py": "0" * 64}))
        for download, reason in ((full, "The disk is full"), (incomplete, "The package is incomplete: _app/missing.py")):
            with self.subTest(reason):
                self.assertIn(reason, self.click(download))
            self.assertEqual([p.name for p in (self.base / updates.WORK).rglob("*") if p.is_file()], [])
            self.assertEqual(self.content(), self.before)

    def test_the_new_version_cannot_be_started(self):
        """The files are replaced, but then the disk is full or a virus scanner forbids to start another program. The app goes on running, so it needs its old files."""
        def forbidden(*a):
            raise PermissionError(13, "Access is denied")
        package = self.package(self.NEW)
        self.assertRegex(self.click(package, forbidden), self.NO_FILE)
        self.assertEqual(self.content(), self.before)
        self.assertEqual((updates.result(self.base), updates.failed(self.base)), (None, None), "it can be tried again")
        self.assertIsNone(self.click(package, mock.Mock()))
        self.assertEqual(self.content()["_app/server.py"], "new")
        updates.restore(self.base)
        self.assertEqual(self.content(), self.before, "the backup is still the one of the old version")

    def test_the_last_note_cannot_be_written(self):
        """All files are replaced, only that could not be written down. The window says that the update did not work, so the old files have to be there again."""
        def state(base, **kw):
            if kw.get("step") == "replaced":
                raise PermissionError(13, "Access is denied")
            return real(base, **kw)
        real = updates._state
        with mock.patch.object(updates, "_state", state):
            self.assertRegex(self.click(self.package(self.NEW)), self.NO_FILE)
        self.assertEqual(self.content(), self.before)

    def test_a_failed_download_does_not_bring_back_an_older_version(self):
        """“replaced” can still be there from an earlier update, if its small program was ended before it could note that the new version runs."""
        def damaged(url, target, entry, progress):
            raise RuntimeError("The download is damaged. Please try again.")
        updates.put_in_place(self.base, updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new"))
        new = self.content()
        self.assertIn("The download is damaged", self.click(damaged))
        self.assertEqual(self.content(), new)

    def test_the_state_is_in_use(self):
        """The open page reads it all the time, and a virus scanner or OneDrive can have it open too. Windows refuses to replace it then, or even to read it."""
        def in_use(real, times):
            def run(p, *a):
                if p.name in ("state.json", "state.new") and next(times):
                    raise PermissionError(13, "Access is denied")
                return real(p, *a)
            return run
        updates._state(self.base, step="replacing", to="1.1.0", added=["_app/added.py"], programs="p1")
        for name in ("read_bytes", "replace"):
            with self.subTest(name), mock.patch.object(Path, name, in_use(getattr(Path, name), iter([True] * 5 + [False] * 99))):
                self.assertEqual(updates._state(self.base, step=name)["added"], ["_app/added.py"], "for a moment")
                self.assertEqual(updates._state(self.base)["step"], name)
            with self.subTest(name), mock.patch.object(Path, name, in_use(getattr(Path, name), itertools.repeat(True))), mock.patch.object(updates.time, "monotonic", itertools.count().__next__):
                with self.assertRaises(PermissionError):
                    updates._state(self.base, step="lost")
                with mock.patch.object(updates.time, "sleep", side_effect=AssertionError("the page waits")):
                    updates.failed(self.base), updates.result(self.base)  # the page asks for it with every answer, so this never fails and never waits
            self.assertEqual({k: updates._state(self.base).get(k) for k in ("step", "added", "programs")}, {"step": name, "added": ["_app/added.py"], "programs": "p1"}, "nothing is lost")

    def test_nobody_can_say_what_has_to_be_undone(self):
        """The state is in use for longer than anybody waits for it. That was taken for “there was no update”."""
        def read(p):
            if p.name == "state.json" and blocked:
                raise PermissionError(13, "Access is denied", p.name)
            return real(p)

        def put(a, b):
            if b.name in held and (b.name != "README.md" or "backup" in a.parts):
                raise PermissionError(13, "Access is denied", b.name)
            real_put(a, b)
        real, real_put, blocked, held = Path.read_bytes, updates._put, False, set()
        clock = itertools.count().__next__
        with mock.patch.object(Path, "read_bytes", read), mock.patch.object(updates, "_put", put), mock.patch.object(updates.time, "monotonic", clock), mock.patch.object(updates.time, "sleep"):
            with self.subTest("the old Python is still needed"):
                files = {**self.NEW, "_programs/p2/python/python.exe": "2"}
                updates.put_in_place(self.base, updates.unpack(self.package(files, "p2"), self.base / updates.WORK / "new"))
                held = {"current.txt"}  # switched off right before the old Python was named again
                with self.assertRaises(PermissionError):
                    updates.restore(self.base)
                held, blocked = set(), True
                updates.repair(self.base)
                updates.tidy_up(self.base)
                blocked = False
                updates.repair(self.base)
                self.assertEqual(self.content(), {**self.before, "_programs/p2/python/python.exe": "2"})
            with self.subTest("a second try does not replace the backup"):
                package = self.package(self.NEW)
                held = {"server.py", "README.md"}
                self.assertRegex(self.click(package), self.NO_FILE)
                held, blocked = {"server.py"}, True
                self.assertIn("state.json", self.click(package))
                held, blocked = set(), False
                updates.repair(self.base)
                self.assertEqual({k: v for k, v in self.content().items() if "p2" not in k}, self.before)

    def test_switched_off_while_the_next_backup_is_made(self):
        """Nobody could note that this version runs, because the file was in use. Then the next update deletes the backup, and the start after it went back with what was there of the new one."""
        def copy(a, b):
            if "backup" in b.parts and b.name == name:
                raise SystemExit
            real(a, b)
        real = updates._copy
        for name in ("a.js", "added.py", "README.md", "server.py"):
            updates.put_in_place(self.base, updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new"))
            with self.subTest(name), mock.patch.object(updates, "VERSION", "1.1.0"):
                updates.repair(self.base)
                content, package = self.content(), self.package({**self.NEW, "_app/server.py": "newest"}, change=lambda m: m.update(version="1.2.0"))
                with mock.patch.object(updates, "_copy", copy), self.assertRaises(SystemExit):
                    updates.put_in_place(self.base, updates.unpack(package, self.base / updates.WORK / "new"))
                with mock.patch.object(updates.time, "time", lambda: 9e9):
                    updates.repair(self.base)
                self.assertEqual(self.content(), content)
            self.tearDown()
            self.setUp()

    def test_the_old_python_is_gone(self):
        """Going back must not name programs that are not there any more: the starter would find none at all."""
        files = {**self.NEW, "_programs/p2/python/python.exe": "2"}
        updates.put_in_place(self.base, updates.unpack(self.package(files, "p2"), self.base / updates.WORK / "new"))
        shutil.rmtree(self.base / "_programs/p1")
        updates.restore(self.base)
        self.assertEqual((self.content()["_app/server.py"], updates.current_programs(self.base)), ("old", "p2"))

    def test_the_new_version_gets_through_with_its_note(self):
        """Otherwise the next start would take it for one that does not run."""
        def state(base, **kw):
            if kw and tries:
                raise tries.pop()
            if kw and (base / updates.WORK / "new").exists():
                raise OSError(28, "No space left on device")
            return real(base, **kw)
        real = updates._state
        for tries, runs in (([], lambda: updates.it_runs(self.base)), ([PermissionError(13, "Access is denied")] * 3, lambda: server.update_runs())):  # the disk is full, or the file is in use for longer
            updates.put_in_place(self.base, updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new"))
            with self.subTest(tries), mock.patch.object(updates, "_state", state), mock.patch.object(updates, "VERSION", "1.1.0"), mock.patch.object(server, "MAIN_DIR", self.base), mock.patch.object(server.time, "sleep"):
                runs()
                self.assertEqual(real(self.base)["step"], "done")
            self.tearDown()
            self.setUp()

    def test_a_second_try_while_a_file_is_in_use(self):
        """One of the old files could not come back. The next try must not take this mixture for the old version: the backup is the only place that still has all of its files."""
        def put(a, b):
            if b.name in held and (b.name != "README.md" or "backup" in a.parts):
                raise PermissionError(13, "Access is denied", b.name)
            real(a, b)
        real, package = updates._put, self.package(self.NEW)
        with mock.patch.object(updates, "_put", put):
            for held in ({"server.py", "README.md"}, {"server.py"}):  # noqa: B007 - put() above uses it
                self.assertRegex(self.click(package), self.NO_FILE)
                self.assertNotEqual(self.content(), self.before)
            held = set()
            updates.repair(self.base)
            self.assertEqual(self.content(), self.before, "the next start")
            for held in ({"server.py", "README.md"}, {"README.md"}):  # noqa: B007 - put() above uses it
                self.assertRegex(self.click(package), self.NO_FILE)
            held = set()
            self.assertIsNone(self.click(package, mock.Mock()))
            self.assertEqual(self.content()["README.md"], "new")
            updates.restore(self.base)
        self.assertEqual(self.content(), self.before, "the next try")

    def test_going_back_on_a_full_disk(self):
        """The disk gets full while the files are being replaced, or the PC is switched off at that moment. Going back needs room as well."""
        class Off(BaseException):
            pass

        def copy(source, target):
            if target.suffix == ".update":  # the backup is complete, now the files are replaced
                if replaced[1:] and root.exists():
                    target.write_text("half of it")
                    raise error
                replaced.append(target)
            real(source, target)
        real, full = updates._copy, OSError(28, "No space left on device")
        for error in (full, Off()):
            replaced, root = [], updates.unpack(self.package(self.NEW), self.base / updates.WORK / "new")
            with self.subTest(error), mock.patch.object(updates, "_copy", copy):
                with self.assertRaises(type(error)):
                    updates.put_in_place(self.base, root)
                if error is not full:
                    self.assertNotEqual(self.content(), self.before)
                    error = full
                    updates.repair(self.base)
                self.assertEqual(self.content(), self.before)

    def test_folder_from_git(self):
        self.assertEqual(updates.kind(self.base), "package")
        (self.base / ".git").mkdir()
        self.assertEqual(updates.kind(self.base), "git")


if __name__ == "__main__":
    unittest.main()
