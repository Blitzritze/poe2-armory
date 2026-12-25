"""The endgame: the rating of a waystone, the map tracker and the checklist. Run: python -m unittest discover tests"""
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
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


class Checklist(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.points = []
        self.web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        for part in (mock.patch.object(server, "C", server.Paths(Path(folder.name))), mock.patch.dict(server.STATUS, port=self.web.server_address[1]), mock.patch.object(server, "context", lambda *a: ""),
                     mock.patch.object(server, "endgame_checks", lambda: []), mock.patch.object(server, "state", lambda: {}), mock.patch.object(server, "ask_ai", lambda *a, **k: {"answer": json.dumps({"points": self.points})})):
            part.start()
            self.addCleanup(part.stop)

    def post(self, action, number=0, path="endgame", key="checklist"):
        entry = server.read_json(getattr(server.C, path), {})[key][number]
        request = urllib.request.Request(f"http://127.0.0.1:{self.web.server_address[1]}/api/{path}", json.dumps({"action": action, "id": entry["id"], "done": True}).encode(), {"X-Token": server.TOKEN})
        with urllib.request.urlopen(request, timeout=10) as r:
            return json.load(r)[key]

    def test_a_point_is_a_goal_only_once(self):
        """Every click on “→ Goal” made another goal: a double click, a second page, and the same point in a new list."""
        self.points = [{"text": "Cap Fire Resistance"}, {"text": "Buy boots"}]
        server.ai_endgame()
        for _ in range(2):
            self.assertEqual([bool(x.get("as_goal")) for x in self.post("goal")], [True, False])
        again = [bool(x.get("as_goal")) for x in server.ai_endgame()["checklist"]]
        self.post("goal")
        self.assertEqual([x["text"] for x in server.read_goals()["goals"]], ["Cap Fire Resistance"])
        self.assertEqual(again, [True, False], "the new list says so too")
        self.post("delete", 0, "goals", "goals")
        self.assertEqual([[x["as_goal"] for x in z] for z in (server.endgame_answer()["checklist"], server.ai_endgame()["checklist"], self.post("goal"))], [[False, False], [False, False], [True, False]], "a deleted goal can be added again")

    def test_texts_in_a_list(self):
        """They were shown as “['Cap Fire Resistance']”."""
        self.points = [{"text": ["Cap Fire Resistance"], "why": ["Maps hit hard.", "You have 40%."]}, {"text": 5, "why": None}, {"text": [None]}]
        self.assertEqual([(x["text"], x["why"]) for x in server.ai_endgame()["checklist"]], [("Cap Fire Resistance", "Maps hit hard. You have 40%."), ("5", "")])


if __name__ == "__main__":
    unittest.main()
