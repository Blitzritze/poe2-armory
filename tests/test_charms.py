"""Charm slots: 6 at most, most characters have fewer. The app counts them from five sources, or the player chooses the number."""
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
import poeitem  # noqa: E402
import server  # noqa: E402

QUEST = {"name": "Medallion (Valley of the Titans)", "reward": "+1 charm slot"}


def item(class_, name, base, *lines):
    return poeitem.parse("\n".join([f"Item Class: {class_}", "Rarity: Rare", name, base, "--------", "Item Level: 60", "--------", *lines]))


def charm(kind):
    return item("Charms", "Some Name", f"{kind} Charm", "Lasts 4 Seconds", "Consumes 20 of 50 Charges on use")


BELT = item("Belts", "Strap", "Plate Belt", "{ Implicit Modifier }", "Has 2 Charm Slots")
ONE = item("Belts", "Cord", "Rawhide Belt", "{ Implicit Modifier }", "Has 1 Charm Slot")
BODY = item("Body Armours", "Coat", "Sacrificial Mantle", "+1 Charm Slots (rune)")
WEAPON = item("Staves", "Pole", "Voltaic Staff", "+1 Charm Slot (rune)")
AMULET = item("Amulets", "Choker", "Stellar Amulet", "{ Enchant Modifier }", "Allocates Hunter's Talisman (enchant)")


class Counting(unittest.TestCase):
    def setUp(self):
        self.allocated = []
        p = mock.patch.object(poeitem, "charm_passives", lambda: ({"Hunter's Talisman": 1}, self.allocated))
        p.start()
        self.addCleanup(p.stop)

    def count(self, equip, **char):
        return poeitem.charm_count(equip, char)["count"]

    def test_more_slots_on_a_belt(self):
        for line, n in (("Has +2 Charm Slots", 4), ("Has +1(0-2) Charm Slot", 3), ("+1 Charm Slot", 3), ("Has 1 Charm Slot", 3)):
            belt = item("Belts", "Strap", "Plate Belt", "{ Implicit Modifier }", "Has 2 Charm Slots", "{ Unique Modifier }", line)
            self.assertEqual((self.count({"belt": belt}), poeitem.more_stats(belt)), (n, {}), line)

    def test_all_sources(self):
        done, open_ = [{**QUEST, "done": True}], [{**QUEST, "done": False}]
        self.assertEqual(self.count({}), 0)
        self.assertEqual(self.count({"belt": BELT}, quests=open_), 2)
        self.assertEqual(self.count({"belt": BELT}, quests=done), 3)
        self.assertEqual(self.count({"belt": BELT, "body": BODY, "weapon": WEAPON}, quests=done), 5)
        self.assertEqual(self.count({"belt": BELT, "body": BODY, "weapon": WEAPON, "amulet": AMULET}, quests=done), 6)

    def test_a_notable_on_an_amulet_copied_without_alt(self):
        """Then no line says what kind of modifier the next one is. All other values of such an item counted."""
        plain = item("Amulets", "Choker", "Stellar Amulet", "Allocates Hunter's Talisman (enchant)", "--------", "+20 to maximum Life")
        self.assertEqual((self.count({"belt": BELT, "amulet": plain}), poeitem.values(plain)["life"]), (3, 20))

    def test_rewards_are_written_differently(self):
        for reward in ("+1 charm slot", "+1 Charm Slot", "+1 Charm-Slot", "Skill Gem, +1 Charm Slot"):
            self.assertEqual(self.count({"belt": BELT}, quests=[{**QUEST, "reward": reward, "done": True}]), 3, reward)

    def test_a_notable_counts_once(self):
        self.allocated = ["Hunter's Talisman"]
        self.assertEqual(self.count({"belt": BELT}), 3)
        self.assertEqual(self.count({"belt": BELT, "amulet": AMULET}), 3)

    def test_chosen_number(self):
        c = poeitem.charm_count({"belt": BELT}, {"charm_slots": 4})
        self.assertEqual((c["count"], c["found"], c["chosen"]), (4, 2, 4))

    def test_number_from_old_versions(self):
        """It stood for the quest, so it must not be added to it."""
        self.assertEqual(self.count({"belt": BELT}, charm_slots_extra=1), 3)
        self.assertEqual(self.count({"belt": BELT}, charm_slots_extra=1, quests=[{**QUEST, "done": True}]), 3)

    def test_only_unlocked_slots_are_compared(self):
        equip = {"belt": BELT, "charm1": charm("Ruby"), "charm2": charm("Topaz")}
        slots = lambda **char: sorted(v["slot"] for v in poeitem.compare(charm("Sapphire"), equip, {"level": 60, **char})["variants"])  # noqa: E731
        self.assertEqual(slots(), ["charm1", "charm2"])
        self.assertEqual(slots(charm_slots=6), [f"charm{n}" for n in range(1, 7)])

    def test_warning_when_an_item_takes_slots_away(self):
        equip = {"belt": BELT, "weapon": WEAPON, **{f"charm{n}": charm(k) for n, k in enumerate(("Ruby", "Topaz", "Sapphire"), 1)}}
        warnings = lambda new, **char: [w for v in poeitem.compare(new, equip, {"level": 60, **char})["variants"] for w in v["warnings"] if w.startswith("Charm slots")]  # noqa: E731
        self.assertEqual(warnings(ONE), ["Charm slots: only 2, you are using 3 charms."])
        self.assertEqual(warnings(item("Staves", "Rod", "Voltaic Staff", "10% increased Cast Speed")), ["Charm slots: only 2, you are using 3 charms."])
        self.assertEqual(warnings(ONE, charm_slots=5), [])
        self.assertEqual(warnings(BELT), [])


class Choosing(unittest.TestCase):
    def test_the_ai_gets_the_number(self):
        old, base = server.C, Path(tempfile.mkdtemp())
        try:
            shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", base / "A")
            server.C = server.Paths(base / "A")
            c = json.loads(server.C.character.read_text(encoding="utf-8"))
            server.C.character.write_text(json.dumps({**c, "charm_slots": 5}), encoding="utf-8")
            self.assertIn("Charm slots: 5 of at most 6", server.char_text(server.state()))
        finally:
            server.C = old
            shutil.rmtree(base)


if __name__ == "__main__":
    unittest.main()
