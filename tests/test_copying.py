"""Copying items in the game: what goes where, copying the same item again, and keeping what you take off. The clipboard is simulated."""
import io
import json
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
import poeitem  # noqa: E402
import server  # noqa: E402

ITEMS = json.loads((ROOT / "tests" / "items.json").read_text(encoding="utf-8"))
GEM = "Item Class: Skill Gems\r\nRarity: Gem\r\nContagion\r\n--------\r\nSpell, AoE, Chaos\r\nLevel: 5\r\n--------\r\nRequires: Level 10, 24 Int"
SUPPORT = "Item Class: Support Gems\r\nRarity: Gem\r\nUnleash\r\n--------\r\nSupport, Spell\r\n--------\r\nSupport Requirements: +5 Int"
ORBS = "Item Class: Stackable Currency\r\nRarity: Currency\r\nExalted Orb\r\n--------\r\nStack Size: 7/20"


class Copying(unittest.TestCase):
    def setUp(self):
        self.dir, self.number, self.text, self.stop, self.clock = Path(tempfile.mkdtemp()), 1, "", False, 1000.0
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "Briarwen")
        test = self

        self.asked = {}  # how often the logger has asked for a number: the second time it is done with the copy before

        class User32:
            @staticmethod
            def GetClipboardSequenceNumber():
                n = test.number
                test.asked[n] = test.asked.get(n, 0) + 1
                return n

        sleep = time.sleep

        def nap(seconds):
            if test.stop:
                raise SystemExit
            sleep(seconds / 20)
        self.old = {n: getattr(server, n) for n in ("BASE", "C", "OFFLINE", "_clip_api", "clip_text", "foreground", "beep", "map_death_or_item", "time")}
        server.BASE, server.C, server.OFFLINE = self.dir, server.Paths(self.dir / "Briarwen"), True
        server.C.drops.unlink(missing_ok=True)
        server.write_kept([])
        server._clip_api, server.clip_text, server.foreground = lambda: (User32, None), lambda u, k: test.text, lambda: {"game": True, "pid": 1}
        server.beep, server.map_death_or_item = lambda *a, **k: None, lambda *a: None
        server.time = type("Time", (), {"sleep": staticmethod(nap), "time": staticmethod(lambda: test.clock)})
        self.status = dict(server.STATUS)
        server.STATUS.update(stash_mode=False, vendor_mode=False, keep_mode=False, gem_mode=False, gear_mode=False, gem_target=None)
        self.thread = threading.Thread(target=server.logger_loop, daemon=True)
        self.thread.start()
        self.wait()

    def tearDown(self):
        self.stop = True
        self.thread.join(2)
        for n, f in self.old.items():
            setattr(server, n, f)
        server.STATUS.clear()
        server.STATUS.update(self.status)
        shutil.rmtree(self.dir)

    def wait(self):
        end = time.monotonic() + 10
        while self.asked.get(self.number, 0) < 2 and time.monotonic() < end:
            time.sleep(.002)

    def copy(self, text, after=5.0):
        self.clock += after
        self.text = text
        self.number += 1
        self.wait()
        return server.STATUS["last"] and server.STATUS["last"]["target"]

    def loot(self):
        return [poeitem.parse(d["text"])["name"] for d in server.read_drops()]

    def kept(self):
        return [poeitem.parse(a["text"])["name"] for a in server.read_kept()]

    def test_gem_mode_after_copying(self):
        """The case of the player: the gem landed in the loot first, then gem mode was switched on and the same gem copied again."""
        self.copy(GEM)
        self.assertEqual(self.loot(), ["Contagion"])
        server.STATUS["gem_mode"] = True
        self.assertEqual(self.copy(GEM), "Skill (now copy the supports)")
        self.assertEqual(self.loot(), [], "it moves")
        self.copy(SUPPORT)
        group = next(s for s in server.read_skills()["skills"] if s["name"] == "Contagion")
        self.assertEqual([s["name"] for s in group["supports"]], ["Unleash"])

    def test_another_tier_of_a_support(self):
        """Copied without its skill it stood next to the old one. The game only takes one support of a category, and some have two."""
        def support(name, category=None):
            return SUPPORT.replace("Unleash", name).replace("Support, Spell", "Support, Spell" + (f"\r\nCategory: {category}" if category else ""))
        server.STATUS["gem_mode"] = True
        self.copy(GEM)
        for name, category, there in (("Rapid Casting I", "Rapid Casting", ["Rapid Casting I"]), ("Magnified Area I", "Increased Area of Effect", ["Rapid Casting I", "Magnified Area I"]),
                                      ("Rapid Casting II", "Rapid Casting", ["Magnified Area I", "Rapid Casting II"]), ("Vorana's Siege", "Seal, Increased Area of Effect", ["Rapid Casting II", "Vorana's Siege"]),
                                      ("Rapid Casting III", None, ["Vorana's Siege", "Rapid Casting III"])):  # a text without the line
            self.copy(support(name, category))
            group = next(s for s in server.read_skills()["skills"] if s["name"] == "Contagion")
            self.assertEqual([s["name"] for s in group["supports"]], there)

    def test_other_languages_do_not_hold_up_the_clipboard(self):
        """A German item waits for its translation in a queue, the next items are saved at once."""
        german = "Gegenstandsklasse: Ringe\r\nSeltenheit: Selten\r\nPest-Griff\r\nSaphirring\r\n--------\r\nGegenstandsstufe: 38"
        self.copy(german)
        self.assertEqual(self.copy(ITEMS[0]), "Drops")
        self.assertEqual((len(self.loot()), server.STATUS["translating"]), (1, 1))
        code, text, copied = server.FOREIGN.get_nowait()
        self.assertEqual((code, text, copied["paths"].dir), ("de", german, server.C.dir))
        self.copy("Eşya Sınıfı: Yüzükler\r\nNadirlik: Nadir\r\nX\r\n--------\r\nY")
        self.assertIn("cannot read the language", server.STATUS["note"]["text"])
        self.assertEqual(len(self.loot()), 1)

    def test_one_copy_reported_twice(self):
        self.copy(GEM)
        server.STATUS["gem_mode"] = True
        self.copy(GEM, after=.2)
        self.assertEqual(self.loot(), ["Contagion"], "within a second it is the same copy")

    def test_same_item_again(self):
        self.assertEqual((self.copy(ITEMS[0]), self.copy(ITEMS[1]), self.copy(ITEMS[0])), ("Drops", "Drops", "already in the loot"))
        self.assertEqual(len(self.loot()), 2)
        server.write_drops([])
        self.assertEqual((self.copy(ITEMS[0]), len(self.loot())), ("Drops", 1), "after archiving it counts again")

    def test_vendor_mode_after_copying(self):
        self.copy(ITEMS[0])
        server.STATUS["vendor_mode"] = True
        self.assertEqual((self.copy(ITEMS[0]), [d["vendor"] for d in server.read_drops()]), ("Vendor", [True]))

    def test_stash_mode_after_copying(self):
        self.copy(ORBS)
        server.STATUS["stash_mode"] = True
        self.copy(ORBS)
        self.assertEqual((self.loot(), server.read_stash()["items"]["Exalted Orb"]["amount"]), ([], 7))
        for typed, stored in ((12, 12), (0, 0), (-5, 0)):  # by hand: less than nothing is nothing
            server.set_stash("Exalted Orb", typed)
            self.assertEqual(server.read_stash()["items"]["Exalted Orb"]["amount"], stored)

    def test_an_error_does_not_stop_the_logger(self):
        new_drop, server.new_drop = server.new_drop, lambda text: 1 / 0
        try:
            self.copy(ITEMS[0])
        finally:
            server.new_drop = new_drop
        self.assertEqual((self.copy(ITEMS[1]), len(self.loot())), ("Drops", 1))

    def test_an_item_that_cannot_be_saved(self):
        """On a full disk a copied item was gone, and only the log knew about it."""
        def full(*_):
            raise OSError(28, "No space left on device", "drops.txt")
        old, server.append = (server.append, server.STATUS.get("note")), full
        try:
            self.copy(ITEMS[0])
            note = server.STATUS["note"] or {}
        finally:
            server.append, server.STATUS["note"] = old
        self.assertEqual((self.loot(), note.get("title"), note.get("text")), ([], "Item not saved", "The disk is full. Make some room, then try it again."))

    def test_a_log_that_cannot_grow(self):
        """On a full disk the line for the log failed as well. The loop ended with it, and nothing was recorded until the next start."""
        class Disk(io.RawIOBase):
            full = True

            def writable(self):
                return True

            def write(self, data):
                if self.full:
                    raise OSError(28, "No space left on device")
                return len(data)

        def on_disk(f, mode="r", **k):
            if Path(f).name != "armory.log":
                return open(f, mode, **k)
            file = io.BufferedWriter(disk)
            return file if "b" in mode else io.TextIOWrapper(file, encoding="utf-8", line_buffering=True)

        disk = Disk()
        with mock.patch.multiple(sys, stdout=None, stderr=None), mock.patch.object(server, "APP_DIR", self.dir), mock.patch.dict(server.STATUS, {"note": None}), \
                mock.patch.object(server, "open", on_disk, create=True):
            server.output_to_file()
            with mock.patch.object(server, "append", side_effect=OSError(28, "No space left on device")):
                self.copy(ITEMS[0])
            title = (server.STATUS["note"] or {}).get("title")
            server.translation.problem(ValueError("x"), "/api/state")
            self.assertEqual((title, self.copy(ITEMS[1]), len(self.loot())), ("Item not saved", "Drops", 1))
            print("a long line " * 1000, flush=True)
            disk.full = False

    def test_a_start_that_fails_says_why(self):
        """Without a console window the app ended and nobody knew why, for example unpacked into “Program Files”."""
        def shown(problem, program="C:/x/pythonw.exe"):
            with mock.patch.object(server.subprocess, "Popen") as run, mock.patch.object(sys, "executable", program), mock.patch.object(server.os, "name", "nt"):
                server.tell_why(problem)
            return run.call_args[0][0][-1] if run.called else None
        text = shown(PermissionError(13, "Permission denied", "A/character.json"))
        for part in ("could not start", "“character.json”", "Move the whole folder"):
            self.assertIn(part, text)
        self.assertNotIn("Move the whole folder", shown(SystemExit("No free port found.")))
        self.assertIn("No free port found.", shown(SystemExit("No free port found.")))
        self.assertEqual([shown(SystemExit(0)), shown(SystemExit(None)), shown(ValueError("x"), "C:/x/python.exe")], [None] * 3, "a normal end, and with a console window it stands there")

    def test_a_log_in_use_does_not_stop_the_start(self):
        """Windows neither renames nor opens a file that another program holds. While an older Armory was running, a second start could end without a word."""
        log, really = self.dir / "armory.log", open
        log.write_bytes(b"x" * 2_000_001)

        def in_use(*a, **k):
            raise PermissionError(13, "in use")

        def opened(f, *a, **k):
            return in_use() if Path(f) == log else really(f, *a, **k)
        for what, patch in (("renaming", mock.patch.object(Path, "replace", in_use)), ("opening", mock.patch.object(server, "open", opened, create=True))):
            with self.subTest(what), mock.patch.multiple(sys, stdout=None, stderr=None), mock.patch.object(server, "APP_DIR", self.dir), patch:
                server.output_to_file()
                print("one more line")
                sys.stdout.close()
                self.assertIn(b"one more line", (log if what == "renaming" else log.with_name("armory.old.log")).read_bytes()[-20:])

    def test_an_item_that_is_saved_although_something_else_fails(self):
        """The list of the map or the loot could not be written: “Item not saved” was wrong then."""
        for mode, text, name, fails, saved in ((None, ITEMS[0], "Cerulean Sombre Gloves of Triumph", "map_death_or_item", self.loot), ("stash_mode", ORBS, "Exalted Orb", "take_from_loot", lambda: list(server.read_stash()["items"])),
                                               ("gem_mode", GEM, "Contagion", "take_from_loot", lambda: [s["name"] for s in server.read_skills()["skills"]])):
            server.write_json(server.C.stash, {"items": {}})
            with self.subTest(mode), mock.patch.object(server, fails, side_effect=OSError(28, "No space left on device")) as failed, \
                    mock.patch.dict(server.STATUS, {"note": None, "last": None, **({mode: True} if mode else {})}):
                self.copy(text)
                self.assertEqual((failed.called, server.STATUS["last"]["name"], name in saved(), server.STATUS["note"]), (True, name, True, None))

    def test_keep_mode(self):
        self.copy(ITEMS[0])
        server.STATUS["keep_mode"] = True
        self.assertEqual([self.copy(x) for x in (ITEMS[0], ITEMS[0], ITEMS[2], ORBS)], ["Kept", "already kept", "Kept", "Drops"])
        self.assertEqual((self.loot(), self.kept()), (["Exalted Orb"], [poeitem.parse(ITEMS[0])["name"], "Gale League"]))
        self.copy(ITEMS[2].replace("+30(30-49) to Stun Threshold", "+44(30-49) to Stun Threshold"))
        self.assertEqual((server.STATUS["last"]["target"], len(self.kept())), ("Kept, updated", 2), "crafted on it: the entry is updated")


class Kept(unittest.TestCase):
    """The list of kept items, without the game."""

    def setUp(self):
        self.old, self.dir = server.C, Path(tempfile.mkdtemp())
        server.C = server.Paths(self.dir / "B")
        server.C.dir.mkdir()

    def tearDown(self):
        server.C = self.old
        shutil.rmtree(self.dir)

    def test_the_same_item_is_there_once(self):
        """You copy a kept item again and click “Keep” in the loot, or you put it on and take it off."""
        server.keep(ITEMS[0], "**Keep**: for Act 4", id_="1")
        server.keep(ITEMS[2], "", id_="2")
        server.keep(ITEMS[0], "", id_="3")
        self.assertEqual([(a["id"], a["reason"]) for a in server.read_kept()], [("2", ""), ("3", "**Keep**: for Act 4")], "the reason stays")
        server.keep(ITEMS[0], "**Keep**: for Act 5", id_="4")
        self.assertEqual([a["reason"] for a in server.read_kept()], ["", "**Keep**: for Act 5"])


class Replaced(unittest.TestCase):
    """The AI wants to keep what is taken off."""

    def setUp(self):
        self.old, self.dir = server.C, Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "B")
        server.C = server.Paths(self.dir / "B")
        server.write_kept([])

    def tearDown(self):
        server.C = self.old
        shutil.rmtree(self.dir)

    def answers(self, *texts):
        server.write(server.C.ai, "".join(f"## 2026-12-19 1{i}:00:00 · Check: X\n\n{t}\n\n" for i, t in enumerate(texts)))

    def test_advice(self):
        self.answers("### New Ring\n**Equip**\n- better\n\n**Keep:** Old Ring (spare (Cold) for Act 4), Other Belt (base)\n\n**Discard:** Junk Cap (weak)")
        self.assertEqual(server.replaced_advice("New Ring", "Old Ring"), "(2026-12-19 10:00)\n**Keep**: spare (Cold) for Act 4")
        self.assertEqual(server.replaced_advice("New Ring", "Other Belt"), "(2026-12-19 10:00)\n**Keep**: base")
        self.assertIsNone(server.replaced_advice("New Ring", "Junk Cap"))
        self.assertIsNone(server.replaced_advice("New Ring", "Never Mentioned"))
        self.answers("### New Ring\n**Equip**\n- 生命 +72\n\n**Keep：** Old Ring（冰冷抗性較高（第四章）），Other Belt（備用）")  # the signs of a Chinese or Japanese answer
        self.assertEqual([server.replaced_advice("New Ring", x) for x in ("Old Ring", "Other Belt")], ["(2026-12-19 10:00)\n**Keep**: 冰冷抗性較高（第四章）", "(2026-12-19 10:00)\n**Keep**: 備用"])

    def test_the_reason_is_the_one_for_keeping_it(self):
        """The first bracket behind the name can be one of the reasons for the new ring."""
        why, equip = "cold resistance for Act 4", "### New Ring\n**Equip**\n- +72 Life"
        for text in (f"### New Ring\n**Equip** instead of Old Ring (12 Life, 20% Fire Resistance)\n\n**Keep:** Old Ring ({why})", f"{equip}\n- better than Old Ring (only 12 Life)\n\n**Keep:** Old Ring ({why})",
                     f"{equip}\n- Ersetzt Old Ring (Ring 1)\n\n**Aufheben:** Old Ring ({why})", f"{equip}\n- better than Old Ring (only 12 Life)\n\n### Old Ring\n**Keep**\n- {why}", f"{equip}\n\n### Old Ring (Ring 1)\n**Keep**\n- {why}",
                     f"{equip}\n\n### Old Ring\n**Keep** – {why}\n\n**Discard:** all others", f"{equip}\n- better than Old Ring (only 12 Life)\n\n**Keep:**\n- Old Ring ({why})", f"{equip}\n\n**Old Ring** (Ring 1)\n**Keep**\n- {why}",
                     f"{equip}\n- Old Ring (only 12 Life) is weaker\n\n**Keep:** Other Belt (base), Old Ring ({why})\n\n**Next steps:** put on New Ring instead of Old Ring (Ring 1)."):
            with self.subTest(text):
                self.answers(text)
                self.assertIn(server.replaced_advice("New Ring", "Old Ring"), [f"(2026-12-19 10:00)\n**Keep**: {x}{why}" for x in ("", "- ")])
        self.answers(f"{equip}\n- better than Old Ring (only 12 Life)\n\n**Keep:**\n- Old Ring: {why}\n- Other Belt: a good base")
        self.assertEqual(server.replaced_advice("New Ring", "Old Ring"), f"(2026-12-19 10:00)\n**Keep**: Old Ring: {why}")

    def test_where_it_is_worn_is_no_reason(self):
        """“**Keep:** Old Ring (Ring 1) – …” showed “Ring 1” as the reason to keep it, and a remark that begins with “**Keep** in mind” the Life of the old ring."""
        why, equip = "cold resistance for Act 4", "### New Ring\n**Equip**\n- +72 Life"
        for text, reason in ((f"**Keep:** Old Ring (Ring 1) ({why})", why), (f"**Aufheben:** Old Ring (Ring 1) ({why}), Other Belt (Gürtel)", why), (f"**保管：** Other Cap（兜）、Old Ring（指輪1）（{why}）", why), (f"**Keep:** Old Ring (Ring) ({why})", why),
                             (f"**Keep:** Old Ring (Ring 1) – {why}", f"**Keep:** Old Ring (Ring 1) – {why}"), (f"**Keep:**\n- **Old Ring** (Ring 1): {why}", f"**Old Ring** (Ring 1): {why}"),
                             (f"**Keep:** Old Ring ({why})\n\n**Keep** in mind: level 45 is needed, wear Old Ring (12 Life) until then.", why),
                             (f"### Old Ring (Ring 1)\n**Keep**\n- {why}\n\n**Keep** in mind: level 45 is needed, wear Old Ring (12 Life) until then.", f"- {why}")):
            with self.subTest(text):
                self.answers(f"{equip}\n\n{text}")
                self.assertEqual(server.replaced_advice("New Ring", "Old Ring"), f"(2026-12-19 10:00)\n**Keep**: {reason}")

    def test_only_the_latest_answer_counts(self):
        self.answers("### Old Ring\n**Keep**\n- for later", "### New Ring\n**Equip** (instead of Old Ring)\n- better")
        self.assertIsNone(server.replaced_advice("New Ring", "Old Ring"), "the old Keep was about something else")
        self.answers("### New Ring\n**Equip**\n\n**Keep:** Old Ring (spare)", "### New Ring\n**Discard**\n- the numbers have changed")
        self.assertIsNone(server.replaced_advice("New Ring", "Old Ring"))

    def test_the_new_one_is_only_for_the_stash(self):
        self.answers("### New Ring\n**Keep**\n- Old Ring stays on. New Ring costs 40 Life.\n- Better than Other Belt\n\n**Discard:** nothing")
        self.assertEqual(server.replaced_advice("New Ring", "Old Ring"), "(2026-12-19 10:00)\n**Keep**: - Old Ring stays on. New Ring costs 40 Life.")
        self.assertIsNone(server.replaced_advice("New Ring", "Other Belt"))
        self.answers("### New Ring\n**Equip**\n- Old Ring is worse")
        self.assertIsNone(server.replaced_advice("New Ring", "Old Ring"))

    def test_equipping(self):
        equip, raw = server.read_gear()
        self.answers(f"### Gale League\n**Equip**\n\n**Keep:** {equip['boots']['name']} (spare for Act 4)")
        va = server.with_replaced(poeitem.compare(poeitem.parse(ITEMS[2]), equip, server.read_char()), poeitem.parse(ITEMS[2]))["variants"][0]
        self.assertTrue(va["keep_old"].endswith("spare for Act 4"))
        server.keep_replaced(raw["boots"], "Gale League")
        a = server.read_kept()[0]
        self.assertEqual((poeitem.parse(a["text"])["name"], a["reason"].split("\n")[1]), (equip["boots"]["name"], "**Keep**: spare for Act 4"))


if __name__ == "__main__":
    unittest.main()
