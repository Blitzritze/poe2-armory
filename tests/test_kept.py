"""Kept items that can be worn after a level-up. Run: python -m unittest discover tests"""
import shutil
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app"), str(ROOT / "tests")]
import server  # noqa: E402
from test_pob_calc import WithApp  # noqa: E402


def gloves(name: str, needs: int, life: int, cls: str = "Gloves") -> str:
    return (f"Item Class: {cls}\nRarity: Rare\n{name}\nGoldcast Cuffs\n--------\nRequires: Level {needs}\n--------\nItem Level: 40\n--------\n"
            f'{{ Prefix Modifier "Stout" (Tier: 5) — Life }}\n+{life} to maximum Life\n')


class Kept(WithApp):
    def setUp(self):
        super().setUp()
        self.level(34)
        self.slept = []
        for p in (mock.patch.object(server.time, "sleep", self.slept.append), mock.patch.object(server, "dictionary", lambda: None)):
            p.start()
            self.addCleanup(p.stop)
        server.set_slots({"gloves": gloves("Worn", 10, 20)})

    def level(self, n):
        server.write_json(server.C.character, {**server.read_char(), "level": n})

    def keep(self, *texts):
        server.write_kept([{"id": str(i), "text": t, "time": "2026-12-22 12:00:00", "reason": ""} for i, t in enumerate(texts)])

    def better(self, above=0):
        found = server.kept_better(server.state(), above)
        return None if found is None else [k["name"] for k in found]

    def test_only_what_can_be_worn_and_is_better(self):
        self.keep(gloves("Better", 33, 90), gloves("Worse", 33, 5), gloves("Too early", 35, 120), "Item Class: Stackable Currency\nRarity: Currency\nExalted Orb\n--------\nStack Size: 1/20")
        self.assertEqual(self.better(), ["Better"])
        self.level(35)
        self.assertEqual(self.better(), ["Too early", "Better"])
        self.assertEqual(self.better(above=34), ["Too early"], "only what the last level has made possible")

    def test_only_what_can_be_worn_helps_a_resistance(self):
        cold = lambda name, needs, n: f"Item Class: Gloves\nRarity: Rare\n{name}\nGoldcast Cuffs\n--------\nRequires: {needs}\n--------\nItem Level: 60\n--------\n+{n}% to Cold Resistance"  # noqa: E731
        server.set_slots(dict.fromkeys(("ring1", "ring2", "belt", "boots"), ""))
        items = cold("Too early", "Level 35", 45), cold("Too heavy", "Level 30, 400 Str", 42), cold("Fits", "Level 30", 35)

        def named():
            z = server.state()
            self.assertLess(z["calculated"]["resi"]["cold"]["value"], 40)
            return (server.best_kept(z, "cold", z["calculated"]["act"]) or (0, "", ""))[2], next((i for i in ("Too early", "Too heavy", "Fits") if i in server.resi_warning()), "")
        self.keep(*items[:2])
        self.assertEqual(named(), ("", ""))
        self.keep(*items)
        self.assertEqual(named(), ("Fits", "Fits"))
        self.level(35)
        self.assertEqual(named(), ("Too early", "Too early"))

    def test_no_shield_next_to_a_two_handed_weapon(self):
        shield = "Item Class: Crest Shields\nRarity: Rare\nTest Wall\nHardwood Crest\n--------\nRequires: Level 5\n--------\nItem Level: 30\n--------\n+90 to maximum Life\n+17% to Chaos Resistance"
        self.keep(shield)
        weapon = lambda cls: server.set_slots({"weapon": f"Item Class: {cls}\nRarity: Normal\nTest Pole\n--------\nItem Level: 5", "offhand": "", "weapon2": "", "offhand2": ""})  # noqa: E731
        for cls, found in (("Staves", False), ("Wands", True)):
            weapon(cls)
            z = server.state()
            self.assertEqual((self.better(), bool(server.best_kept(z, "chaos", z["calculated"]["act"]))), (["Test Wall"] if found else [], found), cls)

    def test_charms_are_a_matter_of_taste(self):
        self.keep(next(a["text"] for a in server.read_json(ROOT / "tests/demo/Briarwen/kept.json", {})["items"] if "Item Class: Charms" in a["text"]))
        self.level(90)
        self.assertEqual(self.better(), [])

    def test_wait_for_the_numbers(self):
        """While Path of Building 2 calculates, the answer could still change."""
        self.keep(gloves("Better", 33, 90))

        def pending(item, text, comparison, equip, asked):
            comparison["variants"][0]["pob"] = {"pending": True}
        with mock.patch.object(server, "pob_for", pending):
            self.assertIsNone(self.better())
            self.assertEqual(server.step_facts()["kept"], [])

    def test_the_message(self):
        self.keep(gloves("Better", 34, 90))
        server.STATUS["note"] = None
        server.announce_kept(34)
        self.assertEqual((server.STATUS["note"], self.slept), (None, []), "it could be worn before already")
        server.announce_kept(33)
        note = server.STATUS["note"]
        self.assertEqual((note["kind"], note["title"], self.slept), ("kept", "Better", [server.NOTE_S]), "after the message about the level")
        self.assertIn("better than your Gloves", note["text"])

    def test_no_message_for_something_worse(self):
        self.keep(gloves("Worse", 34, 5))
        server.STATUS["note"] = None
        server.announce_kept(33)
        self.assertIsNone(server.STATUS["note"])

    def test_several_levels_at_once(self):
        """Each of them starts a thread of its own. The overlay only shows the last message, so the first one could not be read."""
        self.keep(gloves("Better", 33, 90), gloves("Also better", 34, 80))
        said, wake = [], threading.Event()
        with mock.patch.object(server, "set_notification", lambda kind, title, text: said.append(title)), mock.patch.object(server.time, "sleep", lambda s: wake.wait(5)):
            threads = [threading.Thread(target=server.announce_kept, args=(before,)) for before in (31, 32, 33)]
            for t in threads:
                t.start()
            threads[-1].join(.3)
            wake.set()
            for t in threads:
                t.join()
            self.assertEqual(said, ["Better"])
            self.keep(gloves("Next", 35, 90))
            self.level(35)
            server.announce_kept(34)
        self.assertEqual(said, ["Better", "Next"], "the next level has its own message")

    def test_a_level_during_the_last_look(self):
        """The message about the one before is not sent yet, but it has not looked at this level any more."""
        self.keep(gloves("First", 34, 90), gloves("Second", 35, 100))
        said, real, threads = [], server.kept_better, []

        def look(z, above=0):
            found = real(z, above)
            if not threads:  # it is only now that the next level is reached
                self.level(35)
                threads.append(threading.Thread(target=server.announce_kept, args=(34,)))
                threads[0].start()
                threads[0].join(.3)
            return found
        with mock.patch.object(server, "set_notification", lambda kind, title, text: said.append(title)), mock.patch.object(server, "kept_better", look), \
                mock.patch.object(server.time, "sleep", lambda s: threading.Event().wait(.05)):
            server.announce_kept(33)
            threads[0].join()
        self.assertEqual(sorted(said), ["First", "Second"])

    def test_a_level_while_the_numbers_are_missing(self):
        """The look after it is about both levels. So nothing is said twice, and nothing is lost if the time was nearly over."""
        for long in (False, True):
            self.level(34)
            self.keep(gloves("First", 34, 60), gloves("Second", 35, 100))
            said, real, looks, threads = [], server.kept_better, [], []

            def look(z, above=0):
                looks.append(above)
                if len(looks) == 1:  # the next level is reached while Path of Building 2 is busy
                    self.level(35)
                    threads.append(threading.Thread(target=server.announce_kept, args=(34,)))
                    threads[0].start()
                    threads[0].join(.1)
                    return None
                if long and len(looks) == 2:  # now the time for the first level is over
                    threading.Event().wait(.2)
                    return None
                return real(z, above)
            with mock.patch.object(server, "set_notification", lambda kind, title, text: said.append(title)), mock.patch.object(server, "kept_better", look), mock.patch.object(server, "KEPT_WAIT_S", .25), \
                    mock.patch.object(server.time, "sleep", lambda s: threading.Event().wait(.5 if threads else .01)), mock.patch.object(server.CALCULATOR, "wait", lambda s: None):
                server.announce_kept(33)
                threads[0].join()
            self.assertEqual(said, ["Second"], looks)

    def test_it_waits_for_the_numbers(self):
        """With a full list of loot the numbers of a new level take 20 seconds here, on a slow computer longer. After 40 the message would no longer fit to what happens in the game."""
        self.keep(gloves("Better", 35, 90))
        self.level(35)
        for ready, told in ((5, 1), (25, 1), (39, 1), (45, 0)):
            clock, said, real = [0.0], [], server.kept_better
            wait = lambda s: clock.__setitem__(0, clock[0] + s)  # noqa: B023, E731
            with self.subTest(ready), mock.patch.object(server, "time", mock.Mock(wraps=server.time, sleep=wait, monotonic=lambda: clock[0])), mock.patch.object(server.CALCULATOR, "wait", wait), \
                    mock.patch.object(server, "kept_better", lambda z, above=0: real(z, above) if clock[0] >= ready else None), mock.patch.object(server, "set_notification", lambda *x: said.append(x)):  # noqa: B023
                server.announce_kept(34)
                self.assertEqual(len(said), told)

    def test_the_best_one_first(self):
        """Only one of them is in the message."""
        self.keep(gloves("Good", 34, 60), gloves("Best", 34, 120), gloves("Better", 34, 90))
        self.assertEqual(self.better(), ["Best", "Better", "Good"])

    def test_only_for_the_character_with_the_new_level(self):
        """Who changes the character right after a level-up must not get a message about the items of the other one."""
        self.keep(gloves("Better", 34, 90))
        shutil.copytree(self.dir / "A", self.dir / "B")
        server.STATUS["note"] = None
        with mock.patch.object(server.time, "sleep", lambda s: setattr(server, "C", server.Paths(self.dir / "B"))):
            server.announce_kept(33)
        self.assertIsNone(server.STATUS["note"])

    def test_after_a_level_up_in_the_game_only(self):
        with mock.patch.object(server.threading, "Thread") as thread:
            server.level_reached(35, live=False)
            server.level_reached(35, live=True)
            self.assertEqual(thread.call_count, 0, "from an old log, and no new level")
            server.level_reached(36, live=True)
        self.assertEqual(thread.call_args.kwargs["args"], (35,))


if __name__ == "__main__":
    unittest.main()
