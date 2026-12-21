"""Copied item texts with lines that are rare in the game, or that another player has written: price notes, mods of corruption, nonsense."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import pob_code  # noqa: E402
import poeitem  # noqa: E402

RING = """Item Class: Rings
Rarity: Rare
Grim Turn
Sapphire Ring
--------
Requires: Level 30
--------
Item Level: 60
--------"""


def ring(*lines):
    return poeitem.parse("\n".join([RING, *lines]))


class PriceNotes(unittest.TestCase):
    """The seller writes the note, so anything can be in it."""

    def test_prices(self):
        self.assertEqual(ring("+10 to Strength", "--------", "Note: ~b/o 1/2 divine")["price"]["quantity"], 0.5)
        self.assertEqual(ring("+10 to Strength", "--------", "Note: ~price 12 exalted")["price"]["name"], "Exalted Orb")

    def test_a_division_by_zero_is_no_price(self):
        item = ring("+10 to Strength", "--------", "Note: ~b/o 1/0 divine")
        self.assertEqual((item["name"], item["price"]), ("Grim Turn", None))


class LongGaps(unittest.TestCase):
    def test_hundreds_of_spaces_do_not_stop_the_app(self):
        """In a process of its own: a regular expression that never ends cannot be interrupted."""
        gap = " " * 400
        program = (f"import sys; sys.path.insert(0, {str(ROOT / '_app')!r}); import poeitem; "
                   f"i = poeitem.parse(sys.stdin.read()); print(i['mods'][0]['name'], i['mods'][0]['lines'], len(i['mods']))")
        text = "\n".join([RING, "{" + gap + 'Prefix Modifier "Stout"' + gap + "}", "+10" + gap + "to Strength", "{" + gap + "Suffix Modifier" + gap + "x"])
        r = subprocess.run([sys.executable, "-B", "-c", program], input=text, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.stdout.strip(), "Stout ['+10 to Strength', '{ Suffix Modifier x'] 1", r.stderr)


class Enhancements(unittest.TestCase):
    """The game calls the mods of corruption and other enchantments “Enhancement”, not “Modifier”."""
    LIFE = ('{ Prefix Modifier "Stout" (Tier: 5) — Life }', "+50(40-59) to maximum Life")

    def test_they_count_like_every_other_mod(self):
        for header in ("{ Corruption Enhancement — Elemental, Fire, Resistance }", "{ Corruption Enhancement }", "{ Enhancement }", "{ Enchant Modifier }"):
            item = ring(header, "+15(10-20)% to Fire Resistance", "--------", *self.LIFE, "--------", "Corrupted")
            self.assertEqual({k: v for k, v in poeitem.values(item).items() if v}, {"res_fire": 15, "life": 50}, header)
            self.assertEqual([(m["kind"], m["lines"]) for m in item["mods"]],
                             [("mod", ["+15(10-20)% to Fire Resistance"]), ("prefix", ["+50(40-59) to maximum Life"])], header)
            self.assertEqual(item["other"], [], header)

    def test_totals_and_comparison(self):
        worn = ring("{ Corruption Enhancement — Elemental, Fire, Resistance }", "+15(10-20)% to Fire Resistance", "--------", *self.LIFE, "--------", "Corrupted")
        equip = {"ring1": worn, "ring2": worn}
        self.assertEqual(poeitem.total(equip)["res_fire"], 30)
        r = poeitem.compare(ring(*self.LIFE), equip, {"level": 40, "act": 4, "quests": [], "base": {}, "other_resi": {}})
        for v in r["variants"]:
            self.assertEqual({x["element"]: x["after"] - x["before"] for x in v["resi"] if x["act"] == 4 and x["after"] != x["before"]}, {"fire": -15}, v["slot"])

    def test_charm_slots(self):
        belt = poeitem.parse(RING.replace("Rings", "Belts").replace("Sapphire Ring", "Rawhide Belt") + "\n{ Corruption Enhancement }\n+1 Charm Slot")
        amulet = poeitem.parse(RING.replace("Rings", "Amulets").replace("Sapphire Ring", "Stellar Amulet") + "\n{ Enhancement }\nAllocates Hunter's Talisman")
        with mock.patch.object(poeitem, "charm_passives", lambda: ({"Hunter's Talisman": 1}, [])):
            self.assertEqual(poeitem.charm_count({"belt": belt, "amulet": amulet}, {})["count"], 2)

    def test_the_same_item_from_an_export_code(self):
        copied = ring("{ Corruption Enhancement — Elemental, Fire, Resistance }", "+15(10-20)% to Fire Resistance", "--------", *self.LIFE, "--------", "Corrupted")
        from_code = ring("{ Enchant Modifier }", "+15% to Fire Resistance (enchant)", "--------", "{ Prefix Modifier }", "+50 to maximum Life", "--------", "Corrupted")
        self.assertTrue(pob_code.alike(copied, from_code))


if __name__ == "__main__":
    unittest.main()
