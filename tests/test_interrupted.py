"""An action is interrupted because the disk is full or another program has a file open: nothing the player has may get lost.
Run: python -m unittest discover tests"""
import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import poeitem  # noqa: E402
import server  # noqa: E402

GLOVES, OTHER = (t.replace("\r\n", "\n") for t in json.loads((ROOT / "tests" / "items.json").read_text(encoding="utf-8"))[:2])
FULL = OSError(28, "No space left on device")


class Demo(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        shutil.copytree(ROOT / "tests" / "demo", self.base, dirs_exist_ok=True)
        for p in (mock.patch.multiple(server, BASE=self.base, C=server.Paths(self.base / "Briarwen"), OFFLINE=True), mock.patch.dict(server.STATUS),
                  mock.patch.multiple(server.translation, report=mock.Mock(), problem=mock.Mock())):
            p.start()
            self.addCleanup(p.stop)


class Equip(Demo):
    def setUp(self):
        super().setUp()
        server.new_drop(GLOVES)
        server.new_drop(OTHER)  # with something left in it the file is written and not deleted
        self.web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)

    def post(self, path, data) -> int:
        q = urllib.request.Request(f"http://127.0.0.1:{self.web.server_address[1]}{path}", json.dumps(data).encode(), {"X-Token": server.TOKEN})
        with mock.patch.dict(server.STATUS, port=self.web.server_address[1]):
            try:
                return urllib.request.urlopen(q, timeout=10).status
            except urllib.error.HTTPError as e:
                return e.code

    def places(self) -> dict[str, list[str]]:
        """Where which gloves are."""
        gloves = lambda texts: [i["name"] for t in texts if (i := poeitem.parse(t)) and i["class"] == "Gloves"]  # noqa: E731
        return {"gear": gloves([server.read_gear()[1]["gloves"]]), "loot": gloves(d["text"] for d in server.read_drops()), "stash": gloves(a["text"] for a in server.read_kept()),
                "archive": [z for z in ("Victory Nails", "Entropy Vise") if server.C.archive.exists() and z in server.read(server.archive_file())]}

    def failing(self, name):
        """This file cannot be written, all others can."""
        write, archive = server.write, server.put_in_archive

        def fail(p, text):
            if p.name == name:
                raise FULL
            write(p, text)

        def fail_archive(entries):
            if name == "archive":
                raise FULL
            archive(entries)
        return mock.patch.multiple(server, write=fail, put_in_archive=fail_archive)

    def equip(self, place):
        if place == "loot":
            return self.post("/api/drops/equip", {"id": server.read_drops()[0]["id"], "slot": "gloves"})
        return self.post("/api/kept", {"id": next(a["id"] for a in server.read_kept() if "Entropy Vise" in a["text"]), "action": "equip", "slot": "gloves"})

    def test_everything_works(self):
        self.assertEqual(self.equip("stash"), 200)
        self.assertEqual(self.places(), {"gear": ["Entropy Vise"], "loot": ["Cerulean Sombre Gloves of Triumph"], "stash": [], "archive": ["Victory Nails", "Entropy Vise"]})

    def test_one_file_cannot_be_written(self):
        before = self.places()
        self.assertEqual(before, {"gear": ["Victory Nails"], "loot": ["Cerulean Sombre Gloves of Triumph"], "stash": ["Entropy Vise"], "archive": []})
        old = {p: p.read_bytes() for p in (server.C.gear, server.C.drops, server.C.kept)}
        for place, files in {"loot": ("gear.txt", "archive", "drops.txt"), "stash": ("gear.txt", "archive", "kept.json")}.items():
            for name in files:
                with self.subTest(place=place, name=name), self.failing(name):
                    self.assertEqual(self.equip(place), 500)
                    self.assertEqual(self.places(), before)
                for p, content in old.items():
                    p.write_bytes(content)
                server.archive_file().unlink(missing_ok=True)


class Backup(Demo):
    def test_an_interrupted_backup_is_made_again(self):
        """It is made once a day, so half of one must not count as the backup of the day."""
        files = {p.name: p.read_bytes() for p in server.C.dir.iterdir() if p.is_file()}
        copy, copied = shutil.copy2, []

        def copy_some(a, b):
            copied.append(a)
            if len(copied) == 6:
                raise FULL
            return copy(a, b)
        with mock.patch.object(shutil, "copy2", copy_some), self.assertRaises(OSError):
            server.make_backup()
        day = server.make_backup()
        self.assertIsNotNone(day)
        self.assertEqual({p.name: p.read_bytes() for p in day.iterdir()}, files)
        self.assertEqual([p.name for p in day.parent.iterdir()], [day.name])
        self.assertIsNone(server.make_backup(), "one is enough")


class Background(Demo):
    def test_one_file_that_cannot_be_saved(self):
        """The loop runs until the app is closed. If it ends, there are no new game data, no passive tree and no patch notes any more."""
        class End(BaseException):
            pass
        jobs = {n: mock.Mock(return_value=None) for n in ("complete_gear", "renew_tree", "load_images", "load_missing_supports", "check_patch", "load_game_data")}
        with mock.patch.multiple(server, **jobs), mock.patch.object(server.gamedata, "monsters", mock.Mock(side_effect=PermissionError(13, "in use"))), \
                mock.patch.object(server.gamedata, "is_due", lambda patch: "no data yet"), mock.patch.object(server.time, "sleep", mock.Mock(side_effect=End)), self.assertRaises(End):
            server.check_loop()
        self.assertEqual({n: j.call_count for n, j in jobs.items()}, dict.fromkeys(jobs, 1))


if __name__ == "__main__":
    unittest.main()
