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


class LongGaps(unittest.TestCase):
    def test_hundreds_of_spaces_do_not_stop_the_app(self):
        """In a process of its own: a regular expression that never ends cannot be interrupted."""
        gap = " " * 400
        program = (f"import sys; sys.path.insert(0, {str(ROOT / '_app')!r}); import poeitem; "
                   f"i = poeitem.parse(sys.stdin.read()); print(i['mods'][0]['name'], i['mods'][0]['lines'], len(i['mods']))")
        text = "\n".join([RING, "{" + gap + 'Prefix Modifier "Stout"' + gap + "}", "+10" + gap + "to Strength", "{" + gap + "Suffix Modifier" + gap + "x"])
        r = subprocess.run([sys.executable, "-B", "-c", program], input=text, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.stdout.strip(), "Stout ['+10 to Strength', '{ Suffix Modifier x'] 1", r.stderr)


if __name__ == "__main__":
    unittest.main()
