"""Copied item texts with lines that are rare in the game, or that another player has written: price notes, mods of corruption, nonsense."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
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


if __name__ == "__main__":
    unittest.main()
