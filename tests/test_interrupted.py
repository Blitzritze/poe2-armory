"""An action is interrupted because the disk is full or another program has a file open: nothing the player has may get lost.
Run: python -m unittest discover tests"""
import contextlib
import json
import os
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
import characters  # noqa: E402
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
        clean = mock.patch.dict(server.STATUS, {"_gear_done": [], "_gear_setup": False, "gear_set": 1})  # a new list: the app adds to it, and the one of another test stays as it is
        clean.start()
        self.addCleanup(clean.stop)
        for key in ("gear_last", "_gear_before"):
            server.STATUS.pop(key, None)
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

    @contextlib.contextmanager
    def failing(self, name):
        """The disk is full when this file is to be written. From then on nothing can be written, and a file that is opened for it is empty."""
        write, archive, write_bytes, full = server.write, server.put_in_archive, Path.write_bytes, []

        def fail(p, text):
            if p.name == name:
                full.append(p)
                raise FULL
            write(p, text)

        def fail_archive(entries):
            if name == "archive":
                full.append(name)
                raise FULL
            archive(entries)

        def no_space(p, content):
            write_bytes(p, b"" if full else content)
            if full:
                raise FULL
        with mock.patch.multiple(server, write=fail, put_in_archive=fail_archive), mock.patch.object(Path, "write_bytes", no_space):
            yield

    def equip(self, place):
        if place == "loot":
            return self.post("/api/drops/equip", {"id": server.read_drops()[0]["id"], "slot": "gloves", "keep_old": True})
        return self.post("/api/kept", {"id": next(a["id"] for a in server.read_kept() if "Entropy Vise" in a["text"]), "action": "equip", "slot": "gloves", "keep_old": True})

    def keep(self):
        return self.post("/api/drops/keep", {"id": server.read_drops()[0]["id"]})

    def copy(self, mode, slot=None):
        """An item is copied in the game while a mode is on."""
        with mock.patch.multiple(server, show_card=mock.Mock(), beep=mock.Mock()), mock.patch.dict(server.STATUS, {"gear_mode": False, "keep_mode": False, mode: True}):
            server.take_item(poeitem.parse(GLOVES), GLOVES)
            return dict(server.STATUS)

    def unchanged(self, files, action):
        """Whatever cannot be written: afterwards everything is as it was, and nothing is left over."""
        content = lambda: {p.relative_to(self.base).as_posix(): p.read_bytes() for p in self.base.rglob("*") if p.is_file() and p.suffix != ".tmp" and p.parent.name != "backups"}  # noqa: E731
        before = content()
        for name in files:
            with self.subTest(file=name), self.failing(name):
                action()
            with self.subTest(file=name):
                self.assertEqual({k: v for k, v in content().items() if before.get(k) != v}, {})
                self.assertEqual(set(before) - set(content()), set())

    def test_everything_works(self):
        self.assertEqual(self.equip("stash"), 200)
        self.assertEqual(self.places(), {"gear": ["Entropy Vise"], "loot": ["Cerulean Sombre Gloves of Triumph"], "stash": ["Victory Nails"], "archive": ["Victory Nails", "Entropy Vise"]})
        self.assertEqual([p.name for p in self.base.rglob("*.old")], [])

    def test_one_file_cannot_be_written(self):
        self.assertEqual(self.places(), {"gear": ["Victory Nails"], "loot": ["Cerulean Sombre Gloves of Triumph"], "stash": ["Entropy Vise"], "archive": []})
        self.unchanged(("gear.txt", "archive", "drops.txt", "history.md", "kept.json"), lambda: self.assertEqual(self.equip("loot"), 500))
        self.unchanged(("gear.txt", "archive", "kept.json", "history.md"), lambda: self.assertEqual(self.equip("stash"), 500))

    def test_own_target_is_deleted(self):
        """With its gems and its gear, or not at all."""
        status = server.tree.read(server.C.tree)
        status["targets"]["e-1"] = {"name": "Cheap", "nodes": {}, "attributes": {}}
        server.write_json(server.C.tree, {**status, "final_target": "e-1"})
        for f in (server.C.guide_gems, server.C.guide_gear):
            server.write_json(f, {"acts": {"e-1": {"skills": [], "slots": []}}})
        delete = lambda: self.post("/api/tree/targets", {"action": "delete", "key": "e-1"})  # noqa: E731
        self.unchanged(("history.md", "guide-gems.json", "guide-gear.json", "passive-tree.json"), lambda: self.assertEqual(delete(), 500))
        self.assertEqual(delete(), 200)
        self.assertEqual(([server.read_json(f, {})["acts"] for f in (server.C.guide_gems, server.C.guide_gear)], server.tree.read(server.C.tree)["final_target"]), ([{}, {}], "final"))
        self.unchanged(("kept.json", "archive", "drops.txt", "history.md"), lambda: self.assertEqual(self.keep(), 500))
        self.unchanged(("archive", "drops.txt", "history.md"), lambda: self.assertEqual(self.post("/api/drops/archive", {"ids": [server.read_drops()[0]["id"]]}), 500))

    def test_no_shield_next_to_a_two_handed_weapon(self):
        """The page does not offer it, but it can still show the item from before the new weapon."""
        shield = "Item Class: Targes\nRarity: Rare\nTest Wall\nHardwood Targe\n--------\nItem Level: 30"
        server.set_slots({"weapon": "Item Class: Staves\nRarity: Rare\nTest Pole\nAshen Staff\n--------\nItem Level: 30", "offhand": ""})
        server.write_drops([])
        server.new_drop(shield)
        id_, before = server.read_drops()[0]["id"], server.read_gear()[1]
        self.assertEqual(self.post("/api/drops/equip", {"id": id_, "slot": "offhand"}), 400)
        self.assertEqual((server.read_gear()[1], len(server.read_drops())), (before, 1))
        server.set_slots({"weapon": "Item Class: Wands\nRarity: Rare\nTest Twig\nWithered Wand\n--------\nItem Level: 30"})
        self.assertEqual(self.post("/api/drops/equip", {"id": id_, "slot": "offhand"}), 200)

    def test_no_space_for_the_copies(self):
        """The old content is copied before. If there is no space for that, the action does not begin."""
        copy = shutil.copy2

        def fail(a, b):
            if Path(a).name == "kept.json":
                Path(b).write_bytes(b"half")
                raise FULL
            return copy(a, b)
        with mock.patch.object(shutil, "copy2", fail):
            self.unchanged(("",), lambda: self.assertEqual(self.equip("stash"), 500))

    def test_the_price_is_not_paid_twice(self):
        """An item from the market takes its price off the stock, but only when it is equipped or kept."""
        server.write_drops([])
        server.new_drop(GLOVES + "\n--------\nNote: ~b/o 2 divine")
        server.new_drop(OTHER)
        server.set_stash("Divine Orb", 10)
        for action in (lambda: self.equip("loot"), self.keep):
            self.unchanged(("drops.txt", "history.md"), lambda: self.assertEqual(action(), 500))
        self.assertEqual(self.keep(), 200)
        self.assertEqual(server.read_stash()["items"]["Divine Orb"]["amount"], 8)

    def test_gear_and_keep_mode(self):
        """The item you were wearing is only in the app: it is gone if it is neither worn nor in the archive."""
        self.unchanged(("gear.txt", "archive", "drops.txt", "history.md"), lambda: self.copy("gear_mode"))
        self.unchanged(("kept.json", "archive", "drops.txt", "history.md"), lambda: self.copy("keep_mode"))
        with self.failing("history.md"):
            self.assertEqual(self.copy("gear_mode").get("_gear_done"), [], "it is not recorded")
        self.assertEqual(self.copy("gear_mode")["gear_last"]["old"], "Victory Nails")

    def test_undo_and_the_other_ring(self):
        """It is put back first and then goes into the other slot. In between it is nowhere."""
        ring = "Item Class: Rings\nRarity: Rare\nNew Loop\nSapphire Ring\n--------\nItem Level: 40\n--------\n{ Prefix Modifier “Hale” (Tier: 1) — Life }\n+30(20-40) to maximum Life"
        rings = lambda: [server.read_gear()[0][s]["name"] for s in ("ring1", "ring2")]  # noqa: E731
        old = rings()
        server.STATUS.update(gear_mode=True, keep_mode=False)
        with mock.patch.multiple(server, show_card=mock.Mock(), beep=mock.Mock()):
            server.take_item(poeitem.parse(ring), ring)
        self.assertEqual(rings(), ["New Loop", old[1]])
        for other, files in {"ring2": ("gear.txt", "archive", "history.md"), None: ("gear.txt", "history.md")}.items():
            self.unchanged(files, lambda: self.assertRaises(OSError, server.undo_gear, other))
        server.undo_gear("ring2")
        self.assertEqual(rings(), [old[0], "New Loop"])
        server.undo_gear()
        self.assertEqual(rings(), old)

    def test_the_old_content_cannot_be_put_back(self):
        """The message says where it is, so it has to stay there."""
        before, replace = server.C.gear.read_bytes(), server.os.replace

        def in_use(a, b):
            if str(a).endswith(".old"):
                raise PermissionError(13, "used by another process")
            replace(a, b)
        with mock.patch.object(server.os, "replace", in_use), self.failing("history.md"):
            self.assertEqual(self.equip("loot"), 500)
        messages = " ".join(str(c.args[0]) for c in server.translation.report.call_args_list)
        self.assertEqual(self.equip("stash"), 200)
        self.assertEqual(self.equip("loot"), 200)
        there = {p.name for p in server.C.dir.glob("*.old") if p.name in messages}
        self.assertIn(before, [(server.C.dir / n).read_bytes() for n in there])

    def test_it_is_put_on_before_it_is_taken_out(self):
        """If the PC is switched off in between, nothing puts it back: then it is there twice and not gone."""
        set_slots, there = server.set_slots, []

        def look(texts):
            there.append([z for z in ("Entropy Vise", "Cerulean Sombre Gloves") if z in texts["gloves"] and z in server.read(server.C.kept) + server.read(server.C.drops)])
            return set_slots(texts)
        with mock.patch.object(server, "set_slots", look):
            self.equip("stash")
            self.equip("loot")
        self.assertEqual(there, [["Entropy Vise"], ["Cerulean Sombre Gloves"]])


class Answers(Demo):
    """The disk was full when an answer of the AI came: the request was used up, and nobody saw the answer."""

    TEXT = {"answer": "Take the **ring**.", "duration_ms": 1000, "model": "Made up", "provider": "claude"}

    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(server, "context", lambda *a, **k: ""), mock.patch.object(server, "pob_more_text", lambda *a, **k: ""), mock.patch.object(server, "pob_wait", mock.Mock()),
                  mock.patch.object(server, "craft_texts", lambda *a: {}), mock.patch.object(server, "check_patch", mock.Mock()), mock.patch.object(server, "add_quests_from_guide", mock.Mock())):
            p.start()
            self.addCleanup(p.stop)
        server._SHORT.left_out = []
        server.new_drop(GLOVES)
        server.state()  # brings the files up to date

    def files(self):
        return {p.name: p.read_bytes() for p in server.C.dir.iterdir() if p.is_file()}

    def full(self, name):
        """Nothing can be written into this file."""
        write, append = server.write, server.append

        def no_space(real):
            def f(p, *a):
                if p.name == name:
                    raise FULL
                return real(p, *a)
            return f
        return mock.patch.multiple(server, write=no_space(write), append=no_space(append))

    def test_an_answer_in_words(self):
        for ask in (lambda: server.ai_check([]), server.ai_kept, server.ai_overall, lambda: server.ai_question("Which ring?"), lambda: server.ai_skills()):
            with mock.patch.object(server.ai, "ask", lambda *a, **k: dict(self.TEXT)):
                self.assertNotIn("not_saved", ask())
                before = self.files()
                with self.full("ai-history.md"):
                    r = ask()
            self.assertEqual((r["answer"], r["not_saved"]), (self.TEXT["answer"], server.NOT_SAVED["answer"]))
            self.assertEqual(self.files(), before)

    def not_saved(self, file, answer, ask, shown):
        before = self.files()
        with mock.patch.object(server.ai, "ask", lambda *a, **k: {**self.TEXT, "answer": answer}), self.full(file), self.assertRaises(server.NotSaved) as e:
            ask()
        self.assertEqual((str(e.exception), self.files()), (server.NOT_SAVED["answer"], before), file)
        for x in shown:
            self.assertIn(x, e.exception.answer)

    def test_an_answer_with_a_place_of_its_own(self):
        no_tree = mock.patch.multiple(server.tree, compact=mock.Mock(side_effect=OSError("no connection")), there=lambda: False)  # it would be loaded, 8 MB, and other tests would find it
        no_tree.start()
        self.addCleanup(no_tree.stop)
        self.not_saved("endgame.json", '{"points": [{"text": "Buy a ring", "why": "Cold is low"}]}', server.ai_endgame, ["Buy a ring (Cold is low)"])
        self.not_saved("search-strings.json", '{"name": "Rings", "string": "\\"ring\\"", "explanation": "Finds rings"}', lambda: server.ai_search("rings"), ["Rings", '"ring"', "Finds rings"])
        summary = json.dumps({"build_name": "Vines", "section": "## Build: Vines\n- Physical spells", "vendor_regex": "vine"})
        for file in ("knowledge.md", "character.json", "search-strings.json"):
            self.not_saved(file, summary, lambda: server.setup_build("a guide " * 40, "", ""), ["- Physical spells"])
        news = {"new": [{"name": "9.9.9", "source": "web", "version": "9.9.9", "hotfix": 0}]}
        with mock.patch.object(server, "patch_status", lambda: news), mock.patch.object(server, "patch_notes", lambda n: "Rings are better"):
            for file in ("patch-status.md", "patch-status.json"):
                self.not_saved(file, "# Patch status\n- Rings are better", server.evaluate_patch, ["Rings are better"])

    def test_the_page_gets_the_answer(self):
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        q = urllib.request.Request(f"http://127.0.0.1:{web.server_address[1]}/api/ai/endgame", b"{}", {"X-Token": server.TOKEN})
        with mock.patch.dict(server.STATUS, port=web.server_address[1]), mock.patch.object(server, "ai_endgame", side_effect=server.NotSaved("- Buy a ring")), self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(q, timeout=10)
        self.assertEqual(json.loads(e.exception.read()), {"error": server.NOT_SAVED["answer"], "unsaved": "- Buy a ring"})


class Backup(Demo):
    def test_an_interrupted_backup_is_made_again(self):
        """It is made once a day, so half of one must not count as the backup of the day."""
        files = {p.name: p.read_bytes() for p in [*server.C.dir.iterdir(), *server.common_files()] if p.is_file()}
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

    def test_the_app_ends_at_any_moment(self):
        """Whatever has the name of the day and no mark next to it is complete. A folder cannot be renamed: Windows refuses that while another
        program, for example a virus scanner, looks at one of the files."""
        class End(BaseException):
            pass
        copy = shutil.copytree
        files = {p.name: p.read_bytes() for p in [*server.C.dir.iterdir(), *server.common_files()] if p.is_file()}
        daily = server.C.archive / "backups" / "daily"
        for at in range(1, 200):
            shutil.rmtree(daily, ignore_errors=True)
            steps = 0

            def step(function):
                def run(*a, **k):
                    nonlocal steps
                    steps += 1
                    if steps == at:
                        raise End
                    return function(*a, **k)
                return run
            with mock.patch.multiple(Path, rename=mock.Mock(side_effect=PermissionError(5, "Access is denied")), **{n: step(getattr(Path, n)) for n in ("mkdir", "touch", "unlink")}), \
                 mock.patch.multiple(shutil, copy2=step(shutil.copy2), copytree=lambda a, b: copy(a, b, copy_function=shutil.copy2)):
                try:
                    server.make_backup()
                    break
                except End:
                    pass
            day = server.make_backup() or next(daily.iterdir())
            self.assertEqual(({p.name: p.read_bytes() for p in day.iterdir()}, [p.name for p in daily.iterdir()]), (files, [day.name]), f"step {at}")
        self.assertGreater(at, len(files))
        self.assertIsNone(server.make_backup(), "one is enough")

    def test_an_interrupted_backup_of_another_day_is_removed(self):
        """Otherwise it would count as one of the last 14 days."""
        old = server.C.archive / "backups" / "daily" / "2026-12-01"
        old.mkdir(parents=True)
        (old / "gear.txt").write_bytes(b"half")
        (old.parent / "2026-12-01.unfinished").touch()
        day = server.make_backup()
        self.assertEqual([p.name for p in day.parent.iterdir()], [day.name])


class Damaged(Demo):
    """The PC was switched off while a file was written: the start puts the newest backup in its place."""

    def setUp(self):
        super().setUp()
        self.c = server.C
        server.make_backup()
        self.level = server.read_char()["level"]
        old = next((self.c.archive / "backups" / "daily").iterdir())
        shutil.copytree(old, old.with_name("2020-01-01"))
        for p, level, day in ((old, self.level, 1_700_000_000), (old.with_name("2020-01-01"), 3, 1_600_000_000)):
            (p / "character.json").write_text(json.dumps({**server.read_char(), "level": level}), encoding="utf-8")
            os.utime(p / "character.json", (day, day))
        self.newest = old

    def start(self):
        characters.set_up(self.base, None)
        return characters.REPAIRED

    def test_newest_backup(self):
        whole = self.c.character.read_bytes()
        for name, content in (("cut in half", whole[:len(whole) // 2]), ("empty", b""), ("zeros", bytes(len(whole))), ("no JSON object", b"5")):
            with self.subTest(name):
                self.c.character.write_bytes(content)
                found = self.start()
                self.assertEqual([(x["character"], x["file"], x["backup"][:4]) for x in found], [("Briarwen", "character.json", "2023")])
                self.assertEqual(server.read_char()["level"], self.level)
                aside = list(self.c.dir.glob("character.json.damaged-*"))
                self.assertEqual([p.read_bytes() for p in aside], [content], "nothing is thrown away")
                aside[0].unlink()
                self.assertEqual(self.start(), [], "only once")

    def test_the_player_is_told_once(self):
        self.c.character.write_bytes(b"")
        self.start()
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        port = web.server_address[1]
        state = lambda: json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=10).read())  # noqa: E731
        with mock.patch.dict(server.STATUS, port=port):
            self.assertEqual([x["file"] for x in state()["repaired"]], ["character.json"])
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/repaired", b"{}", {"X-Token": server.TOKEN}), timeout=10).close()
            self.assertEqual(state()["repaired"], [])

    def test_a_damaged_backup_is_no_help(self):
        (self.newest / "character.json").write_bytes(b"{")
        self.c.character.write_bytes(b"{")
        self.assertEqual(self.start()[0]["backup"][:4], "2020")
        self.assertEqual(server.read_char()["level"], 3)

    def test_other_files_and_no_backup(self):
        shutil.rmtree(self.c.archive / "backups")
        self.c.kept.write_bytes(b'{"items": [')
        self.assertEqual([(x["file"], x["backup"]) for x in self.start()], [("kept.json", None)])
        self.assertEqual((server.read_kept(), len(list(self.c.dir.glob("kept.json.damaged-*")))), ([], 1))

    def test_another_shape(self):
        """It can be read, but the app needs a list or an object at this place and did not start."""
        for name, content in (("character.json", []), ("character.json", {"base_attributes": []}), ("skills.json", {"skills": {}}), ("skills.json", {"skills": [], "weapon": None}), ("skills.json", [1]),
                              ("guide-gems.json", {"acts": []}), ("kept.json", {"items": ["x"]}), ("kept.json", []), ("stash.json", {"items": []}), ("stash.json", [])):
            with self.subTest(name, content=content):
                (self.c.dir / name).write_text(json.dumps(content), encoding="utf-8")
                self.assertEqual([x["file"] for x in self.start()], [name])
                server.read_char(), server.read_skills(), server.read_kept(), server.read_stash()["items"]
        self.c.stash.write_text("{}", encoding="utf-8")
        self.assertEqual((self.start(), server.read_stash()), ([], {"items": {}}), "nothing is wrong with it, only nothing is in it")

    def test_files_from_earlier_versions(self):
        """Their fields had German names, so the check must not take them for damaged."""
        old = {"skills.json": {"skills": [{"name": "Entangle"}], "waffe": {"name": ""}}, "guide-gems.json": {"akte": {"1": {"skills": []}}}, "stash.json": {"items": {"Chaos Orb": {"anzahl": 3}}}}
        for name, d in old.items():
            (self.c.dir / name).write_text(json.dumps(d), encoding="utf-8")
        (self.base / "armory-profiles.json").write_text(json.dumps({"aktiv": "Briarwen", "profile": [{"ordner": "Briarwen", "erstellt": ""}]}), encoding="utf-8")
        self.assertEqual(self.start(), [])
        self.assertEqual((server.read_stash()["items"]["Chaos Orb"]["amount"], characters.index(self.base)["active"]), (3, "Briarwen"))

    def test_settings_and_list_of_the_characters(self):
        """They started anew without a word, and with [] in them the app did not start at all."""
        settings, listed = self.base / "armory-settings.json", self.base / "armory-profiles.json"
        settings.write_text(json.dumps({"language": "de", "ai": {"provider": "ollama"}}), encoding="utf-8")
        characters.set_up(self.base, None)
        shutil.rmtree(self.c.archive / "backups")
        server.make_backup()
        for file, content in ((settings, b"[]"), (settings, b'{"language": "d'), (settings, b'{"ai": []}'), (listed, b"[]"), (listed, b""), (listed, b'{"profiles": ["Briarwen"]}')):
            with self.subTest(file.name, content=content):
                good = json.loads(file.read_text(encoding="utf-8"))
                file.write_bytes(content)
                found = self.start()
                self.assertEqual([(x["character"], x["file"], bool(x["backup"])) for x in found], [("", file.name, True)])
                self.assertEqual(json.loads(file.read_text(encoding="utf-8")), good)
                aside = list(self.base.glob(f"{file.name}.damaged-*"))
                self.assertEqual([p.read_bytes() for p in aside], [content])
                aside[0].unlink()
                self.assertEqual(self.start(), [])

    def test_the_list_from_a_backup_is_older(self):
        """A character made after the backup is not in it, but its folder is there. A deleted one does not come back."""
        server.make_backup()
        listed = self.base / "armory-profiles.json"
        for name in ("New", "Gone"):
            shutil.copytree(self.c.dir, self.base / name, ignore=shutil.ignore_patterns("archive"))
        for backup in (True, False):
            with self.subTest(backup=backup):
                if backup:
                    for p in self.c.archive.glob("backups/daily/*/armory-profiles.json"):
                        p.write_text(json.dumps({"active": "Briarwen", "profiles": [{"folder": "Briarwen", "created": ""}], "deleted": ["Gone"]}), encoding="utf-8")
                else:
                    shutil.rmtree(self.base / "Gone")
                    shutil.rmtree(self.c.archive / "backups")
                listed.write_bytes(b"{")
                self.assertEqual([(x["file"], bool(x["backup"])) for x in self.start()], [("armory-profiles.json", backup)])
                self.assertEqual([p["folder"] for p in characters.index(self.base)["profiles"]], ["Briarwen", "New"])

    def test_no_room_for_the_copy(self):
        self.c.character.write_bytes(b"{")
        with mock.patch.object(characters.shutil, "copy2", side_effect=FULL):
            self.assertEqual(self.start(), [])
        self.assertEqual(self.c.character.read_bytes(), b"{", "it stays as it is, next time again")

    def test_a_file_in_order_is_not_touched(self):
        before = {p.name: p.read_bytes() for p in self.c.dir.glob("*.json")}
        self.assertEqual(self.start(), [])
        self.assertEqual({p.name: p.read_bytes() for p in self.c.dir.glob("*.json")}, before)


class Background(Demo):
    """The loops run until the app is closed. If one ends, there are no new game data, no passive tree, no patch notes or no updates any more."""
    class End(BaseException):
        pass

    def test_whatever_fails_the_others_go_on(self):
        names = ("complete_gear", "load_tree", "load_images", "load_missing_supports", "check_patch", "load_game_data", "load_skill_names")
        for broken in ("monsters", *names):
            for error in (PermissionError(13, "in use"), AttributeError("'list' object has no attribute 'get'")):
                jobs = {n: mock.Mock(return_value=None, side_effect=error if n == broken else None) for n in ("monsters", *names)}
                with self.subTest(broken=broken, error=error), mock.patch.multiple(server, **{n: jobs[n] for n in names}), \
                        mock.patch.multiple(server.gamedata, monsters=jobs["monsters"], currencies=mock.Mock(), is_due=lambda patch: "no data yet"), \
                        mock.patch.object(server.time, "sleep", mock.Mock(side_effect=self.End)), self.assertRaises(self.End):
                    server.check_loop()
                self.assertEqual({n: j.call_count for n, j in jobs.items()}, dict.fromkeys(jobs, 1), broken)
                self.assertFalse(server.LOADING.running(), "the bar does not wait for it either")

    def test_the_names_of_the_skills(self):
        """They come at the start and not only with a build, and without a connection it is only a line in the log."""
        with mock.patch.object(server.gamedata, "names", mock.Mock(side_effect=RuntimeError("no connection"))) as names, mock.patch.object(server.translation, "report") as report:
            server.load_skill_names()
        self.assertEqual((names.call_args.args, report.call_args.args), (([],), ("no connection",)))

    def test_old_game_data_is_announced_once(self):
        """If poe2db has changed its pages, the overlay says so once. Without a connection only the settings say it."""
        with mock.patch.multiple(server.gamedata, DIR=self.base / "data"), mock.patch.object(server, "own_items", lambda: []), \
                mock.patch.object(server, "archived_drops", lambda: []):
            server.gamedata._write("mods.json", {"format": server.gamedata.FORMAT, "pages": {"Rings": {"normal": []}}})
            server.gamedata.set_status(checked="2026-01-01 10:00:00", unreadable={"Rings": "x", "Belts": "x"})
            for error, notes in ((OSError("no connection"), 0), (RuntimeError("Index incomplete (3 pages), old data stays."), 0)):
                with mock.patch.object(server.gamedata, "fetch", mock.Mock(side_effect=error)), mock.patch.object(server, "set_notification") as note:
                    server.load_game_data("by hand")
                self.assertEqual(note.call_count, notes, error)
            server.gamedata.set_status(failed=None)
            with mock.patch.object(server.gamedata, "fetch", mock.Mock(side_effect=error)), mock.patch.object(server, "set_notification") as note:
                server.load_game_data("by hand")
                server.load_game_data("by hand")
            self.assertEqual([c.args[1] for c in note.call_args_list], ["Game data not up to date"])
            server.STATUS.pop("game_data")  # like after a restart
            s = server.game_data_short()
            self.assertEqual((s["checked"], s["failed"]["error"], s["old_pages"], s["missing_pages"]), ("2026-01-01 10:00:00", str(error), ["Rings"], ["Belts"]))
            self.assertIn("Index incomplete", server.self_test_facts()["data_error"])

    def test_looking_for_updates_goes_on(self):
        with mock.patch.object(server.ai, "_read", mock.Mock(side_effect=PermissionError(13, "in use"))), \
                mock.patch.object(server.time, "sleep", mock.Mock(side_effect=[None, self.End])), self.assertRaises(self.End):
            server.update_loop()


if __name__ == "__main__":
    unittest.main()
