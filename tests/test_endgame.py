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


class Maps(unittest.TestCase):
    def test_which_areas_are_maps(self):
        """Not every map has an ID that begins with “Map”: 22 of them never started the timer."""
        maps = {"MapBurialBog": "Burial Bog", "MapUberBoss_CopperCitadel": "Uber Boss Copper Citadel", "Conquerors_Prison_Endgame": "Prison", "Conquerors_Karui_Offence_Endgame": "Karui Offence",
                "Conquerors_Village_Offense_Endgame_Story": "Village Offense", "ExpeditionLeagueBoss": "Expedition", "RitualLeagueBoss": "Ritual"}
        for area, name in maps.items():
            with self.subTest(area):
                self.assertTrue(endgame.is_map(area))
                self.assertEqual(endgame.new_map({}, area, 65, "2026-12-20 10:00:00")["name"], name, "until the game names the area")
        for area in ("MapLeaguePortal", "MapHideoutShoreline_Claimable", "Conquerors_Ziggurat_Endgame", "Conquerors_Endgame_Recruit", "ExpeditionLogBook_Coast", "HideoutFelled", "G3_6_1", "G_Endgame_Town", "", None):
            self.assertFalse(endgame.is_map(area), area)


if __name__ == "__main__":
    unittest.main()
