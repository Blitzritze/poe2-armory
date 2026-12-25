"""The endgame: the rating of a waystone, the map tracker and the checklist. Run: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import endgame  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402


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

    def test_the_name_of_a_map_that_was_still_loading(self):
        """At its start the app reads the end of the log again. If it was closed while a map was loading, the map got the name of the first area there."""
        line = "2026/12/20 10:{:02d}:00 1000 cff945b9 [INFO Client 1] {}"
        log = [line.format(1, 'Generating level 60 area "HideoutFelled" with seed 1'), line.format(2, "[SCENE] Set Source [Felled Hideout]"), line.format(20, 'Generating level 70 area "MapBurialBog" with seed 7')]
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(server, "C", server.Paths(Path(folder))), mock.patch.object(server, "language_of_game", lambda: "en"), mock.patch.dict(server.STATUS):
            server.game_log_lines(log, True)
            server.game_log_lines(log, False)
            self.assertEqual(server.map_current()["name"], "Burial Bog")
            server.game_log_lines([*log, line.format(21, "[SCENE] Set Source [Bog of Burials]")], False)
            self.assertEqual(server.map_current()["name"], "Bog of Burials")


if __name__ == "__main__":
    unittest.main()
