"""The endgame: the rating of a waystone and the map tracker. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import endgame  # noqa: E402
import poeitem  # noqa: E402


class Waystone(unittest.TestCase):
    def test_the_head_and_a_price_are_no_modifiers(self):
        """The game writes “Pack Size”, not “Monster Pack Size”. These lines and the price of a stash stood among the modifiers."""
        head = {"Waystone Tier": "15", "Revives Available": "1", "Monster Level": "79", "Pack Size": "+16%", "Item Rarity": "+29%", "Monster Rarity": "+18%", "Monster Effectiveness": "+16%", "Waystone Drop Chance": "+65%"}
        w = endgame.waystone_check(poeitem.parse(
            "Item Class: Waystones\nRarity: Rare\nDread Passage\nWaystone (Tier 15)\n--------\n" + "\n".join(f"{k}: {v} (augmented)" for k, v in head.items()) +
            '\n--------\nItem Level: 79\n--------\n{ Prefix Modifier "Freezing" (Tier: 1) }\nMonsters deal 21(20-24)% of Damage as Extra Cold\n--------\nCorrupted\n--------\nNote: ~b/o 5 exalted'))
        self.assertEqual((w["tier"], w["bonuses"], [m["text"] for m in w["mods"]]), (15, head, ["Monsters deal 21(20-24)% of Damage as Extra Cold"]))

    def test_every_modifier_is_listed(self):
        """Two of a waystone from an abyss have no number and no word about monsters, players or the area."""
        mods = ["Abysses lead to an Abyssal Boss", "Abysses lead to an Abyssal Depths", "Area is overrun by the Abyssal", "Monsters are Evasive"]
        w = endgame.waystone_check(poeitem.parse("Item Class: Waystones\nRarity: Rare\nDread Passage\nWaystone (Tier 15)\n--------\nWaystone Tier: 15\n--------\nItem Level: 79\n--------\n" + "\n".join(mods)))
        self.assertEqual([m["text"] for m in w["mods"]], mods)


if __name__ == "__main__":
    unittest.main()
