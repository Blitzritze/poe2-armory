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


class Checks(unittest.TestCase):
    @staticmethod
    def checks(asc=0, equip=None, level=70):
        char = {"level": level, "quests": []}
        z = {"char": char, "equip": equip or {}, "calculated": poeitem.calculate(equip or {}, char)}
        with mock.patch.object(server, "state", lambda: z), mock.patch.object(server, "ascendancy_points", lambda: asc), mock.patch.object(server.tree, "read", side_effect=OSError):
            return server.endgame_checks()

    def test_the_trial_that_comes_next(self):
        """“Stage 3” stood there with no point at all."""
        said = {n: next((c["ok"], c["tip"][:11]) for c in self.checks(n) if c["text"].startswith("Ascendancy points")) for n in (0, 1, 2, 3, 4, 5, 6, 8)}
        self.assertEqual(said, {0: (False, "Ascension 1"), 1: (False, "Ascension 1"), 2: (False, "Ascension 2"), 3: (False, "Ascension 2"),
                                4: (False, "Ascension 3"), 5: (False, "Ascension 3"), 6: (True, ""), 8: (True, "")})

    def test_without_gear(self):
        """“135% missing” for a character whose gear nobody has recorded yet."""
        ring = poeitem.parse("Item Class: Rings\nRarity: Rare\nDoom Hold\nSapphire Ring\n--------\nRequires: Level 12\n--------\nItem Level: 20\n--------\n{ Prefix Modifier }\n+24 to maximum Life")
        without, with_ring = ([(c["text"].split(":")[0], c["ok"]) for c in self.checks(6, equip)] for equip in ({}, {"ring1": ring}))
        self.assertEqual(without, [("Resistances, Movement Speed and Life", False), ("Level 70", True), ("Ascendancy points", True)])
        self.assertEqual([t for t, _ in with_ring][:5], ["Fire res in the endgame", "Cold res in the endgame", "Lightning res in the endgame", "Chaos res in the endgame", "Movement Speed"])

    def test_a_higher_maximum(self):
        """Only the first weapon set was looked at, and nobody said that more than 75% counts for you. The goal stays 75%."""
        item = lambda cl, base, *mods: poeitem.parse(f"Item Class: {cl}\nRarity: Rare\nDoom Hold\n{base}\n--------\nItem Level: 80\n--------\n" + "\n".join(f"{{ Prefix Modifier }}\n{m}" for m in mods))  # noqa: E731
        shield = item("Shields", "Tower Shield", "+5% to maximum Fire Resistance", "+30% to Fire Resistance", "+20% to Chaos Resistance")
        ring = item("Rings", "Ruby Ring", "+138% to Fire Resistance", "+140% to Cold Resistance", "+90% to Lightning Resistance")
        found = lambda **equip: {c["text"]: (c["ok"], c["tip"]) for c in self.checks(6, {"ring1": ring, "weapon": item("One Hand Maces", "Wooden Club"), **equip}) if " res " in c["text"]}  # noqa: E731
        cold, lightning = {"Cold res in the endgame: 75% (uncapped 80%)": (True, "")}, {"Lightning res in the endgame: 30% (uncapped 30%)": (False, "45% missing. The full penalty applies in the endgame.")}
        none = "Not a must, but any chaos resistance helps against chaos damage."
        self.assertEqual(found(), {"Fire res in the endgame: 75% (uncapped 78%)": (True, ""), **cold, **lightning, "Chaos res in the endgame: 0%": (False, none)})
        self.assertEqual(found(offhand=shield), {"Fire res in the endgame: 80% (uncapped 108%, at most 80%)": (True, ""), **cold, **lightning, "Chaos res in the endgame: 20%": (True, "")})
        self.assertEqual(found(weapon2=item("One Hand Maces", "Wooden Club"), offhand2=shield), {
            "Fire res in the endgame: 75% (uncapped 78%)": (True, "Weapon set 2: 80% (at most 80%)"), **cold, **lightning, "Chaos res in the endgame: 0%": (False, none + " · Weapon set 2: 20%")})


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


    RED = ("Players and their Minions deal no damage for 3 out of every 10 seconds", "Players are Marked for Death for 10 seconds",
           "Players have 3% less Movement and Skill Speed for each time they've used a Skill Recently")
    YELLOW = ("Monsters inflict 1 Grasping Vines on Hit", "Monsters inflict 1 Grasping Vine on Hit", "Natural Rare Monsters in Area Eat the Souls of slain Monsters in their Presence", "Rare Monsters have 1 additional Modifiers",
              "Natural Rare Monsters in Area have 1 extra Abyssal Modifiers", "Abysses lead to an Abyssal Boss", "Area is overrun by the Abyssal", "Abyss Pits have 60(50-80)% chance to spawn all Monsters as at least Magic",
              "Abyssal Monsters have increased Difficulty and Reward for each closed Pit", "Players have 17(20-15)% less Cooldown Recovery Rate", "Monsters have 55(50-60)% increased Stun Buildup",
              "Monsters have 50% increased Area of Effect", "Monsters Break Armour equal to 18(15-20)% of Physical Damage dealt", "Monsters are Evasive", "Area has patches of Mana Siphoning Ground")
    HARMLESS = ("Abyssal Monsters grant 70(50-100)% increased Experience", "Area contains 3(2-3) additional Abysses", "Abysses spawn 80(50-100)% increased Monsters", "3 additional Rare Monsters are spawned from Abysses",
                "Area contains 1 additional Incubator Queens", "Abysses lead to an Abyssal Depths", "Abyss Pits in Area always have Rewards", "Players steal the Eaten Souls of Slain Rare Monsters in Area",
                "Monsters have 15(10-20)% increased Accuracy Rating", "Monsters have 35(30-39)% increased Stun Threshold", "8% more Pack size", "Rare Monsters have 25% more chance of Monster Modifiers")

    @staticmethod
    def check(*mods, focus=None):
        return endgame.waystone_check({"text": "Waystone Tier: 15\n--------\n" + "\n".join(mods)}, focus)

    def test_modifiers_that_had_no_rating(self):
        """“You deal no damage for 3 out of every 10 seconds” was “Fine for your build”."""
        for level, mods in (("red", self.RED), ("yellow", self.YELLOW), (None, self.HARMLESS)):
            for mod in mods:
                with self.subTest(mod):
                    m, = self.check(mod)["mods"]
                    self.assertEqual((m["level"], m["unknown"]), (level, False))
        self.assertEqual([self.check(m)["verdict"] for m in (self.RED[0], self.YELLOW[0], self.HARMLESS[0])], ["dangerous", "ok", "ok"])

    def test_a_rule_of_another_build_is_no_unknown_modifier(self):
        w = self.check("Monsters are Evasive", focus=["spells"])
        self.assertEqual((w["mods"][0]["level"], w["mods"][0]["unknown"], w["verdict"]), (None, False, "ok"))
        self.assertEqual(self.check("Monsters are Evasive", focus=["attacks"])["yellow"], 1)

    def test_a_modifier_nobody_knows(self):
        w = self.check("Monsters dance for 5 seconds")
        self.assertEqual((w["verdict"], endgame.waystone_short(w)), ("caution", "Modifiers without a rating: 1"))

    def test_the_weekly_check(self):
        """It did not read the desecrated modifiers. Now it also names those without a rating."""
        def table(mods):
            return "".join(f"<tr><td>x</td><td>Suffix</td><td>{m}</td></tr>" for m in mods)
        normal = ["Players have 25% less Recovery Rate of Life and Energy Shield", "Players are Cursed with Elemental Weakness", "Monsters dance", *(f"Area has {n} patches of Ignited Ground" for n in range(30))]
        desecrated = [*self.RED[:1], "Players are Marked for Death for 10 seconds<br>after killing a Rare or Unique monster<br>map pack size +% final from map [10]", *self.HARMLESS, "Players forget their name"]
        page, status = f'<div id="DesecratedWaystoneMods">{table(desecrated)}</div><div id="WaystonesMods">{table(normal)}</div>', {}
        with mock.patch.object(server, "_facts_page", lambda name: page), mock.patch.object(server.gamedata, "status", lambda: status), \
                mock.patch.object(server.gamedata, "set_status", lambda **k: status.update(k)):
            found = server.facts_waystones()
            self.assertEqual([x for x in found if "without a rating" in x], ["map modifier without a rating: Monsters dance", "map modifier without a rating: Players forget their name"])
            self.assertFalse([x for x in found if "Marked" in x or "take far more" in x or "deal no damage" in x], "these rules are found among the desecrated ones")
            self.assertFalse([x for x in server.facts_waystones() if x.startswith("new")], "nothing is new")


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

    def test_the_game_is_quit_inside_a_map(self):
        """The timer went on until the next hideout, up to three hours. The line before the start of the game has the time at which it was last there."""
        line = lambda time, text: f"2026/12/20 {time} 1000 cff945b9 [INFO Client 1] {text}"  # noqa: E731
        enter, start = 'Generating level 70 area "MapBurialBog" with seed 7', "2026/12/20 12:00:00 ***** LOG FILE OPENING *****"
        played = [start.replace("12:00", "09:00"), line("10:00:00", enter), line("10:04:00", "a line"), "a second line of it"]
        after = [start, line("12:01:00", 'Generating level 60 area "HideoutFelled" with seed 1')]
        chat = [line("10:03:00", "#Somebody: ***** LOG FILE OPENING *****")]
        cases = {"seen while it happens": [(played, True), (after, True)], "in one reading": [(played + after, True)], "while the app was off": [(played, True), (played + after, False)],
                 "read again": [(played, True), (after, True), (played + after, False)], "somebody writes it in the chat": [(played[:2] + chat + played[2:], True), (after, True)],
                 "the line before it is not there any more": [(played[:2], True), (after, False)]}
        for name, steps in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as folder, mock.patch.object(server, "C", server.Paths(Path(folder))), mock.patch.object(server, "language_of_game", lambda: "en"), mock.patch.dict(server.STATUS):
                for lines, live in steps:
                    server.game_log_lines(lines, live)
                d = server.read_json(server.C.maps, {})
                seconds = 0 if "any more" in name else 240
                self.assertEqual((len(d["runs"]), d["inside_since"], d["runs"][0]["seconds"]), (1, None, seconds))
                if seconds:  # and back through the portal
                    server.game_log_lines([line("12:03:00", enter), line("12:05:00", 'Generating level 60 area "HideoutFelled" with seed 1')], True)
                    d = server.read_json(server.C.maps, {})
                    self.assertEqual((len(d["runs"]), d["runs"][0]["seconds"]), (1, 360))

    def test_a_map_without_an_end_is_not_in_the_average(self):
        """As long as the log is silent nobody knows whether you are still in it."""
        run = lambda start, seconds: {"start": f"2026-12-20 {start}", "seconds": seconds, "deaths": 0, "items": []}  # noqa: E731
        self.assertEqual(endgame.statistics({"runs": [run("10:00:00", 300), run("11:00:00", 2)], "inside_since": "2026-12-20 11:00:00"}, "2026-12-20")["average_s"], 300)

    def test_the_name_in_the_game_after_a_restart(self):
        """Maps had English names until you entered them again. The name of the game is stored with the map now, entries of earlier versions stay as they are."""
        line = "2026/12/20 10:{:02d}:00 1000 cff945b9 [INFO Client 1] {}"
        enter = lambda minute, area, name, live=True: server.game_log_lines([line.format(minute, f'Generating level 70 area "{area}" with seed {minute}'), line.format(minute + 1, f"[SCENE] Set Source [{name}]")], live)  # noqa: E731
        old = {"id": "MapOld", "name": "Old Map", "scene": "Old Map", "level": 65, "seed": "3", "start": "2026-12-19 10:00:00", "end": "2026-12-19 10:05:00", "seconds": 300, "deaths": 0, "items": []}
        areas = {"MapBurialBog": "Burial Bog", "MapVaalCity": "Vaal City", "MapOld": "Old Map"}
        with (tempfile.TemporaryDirectory() as folder, mock.patch.object(server, "C", server.Paths(Path(folder))), mock.patch.dict(server.STATUS), mock.patch.dict(server._GAME, code="de", areas={}),
              mock.patch.object(server, "dictionary", lambda: None), mock.patch.object(server.gamedata, "areas", lambda: areas)):
            server.write_json(server.C.maps, {"runs": [old]})
            enter(1, "MapBurialBog", "Moor der Gräber")
            enter(5, "MapVaalCity", "Ville Vaal", live=False)  # read at the start: that can be from a time when the game ran in another language
            self.assertEqual(server.place_in_game("Burial Bog"), "Moor der Gräber")
            server._GAME.update(areas={}, read=None)  # the app starts again
            shown = [server.place_in_game(r["name"]) for r in server.read_json(server.C.maps, {})["runs"]]
            self.assertEqual(shown, ["Old Map", "Moor der Gräber", "Vaal City"])
            self.assertEqual(server.place_in_english("Moor der Gräber"), "Burial Bog")
            self.assertEqual(server.read_json(server.C.maps, {})["runs"][0], old)
            self.assertIn("Burial Bog (level 70", server.maps_text())  # the AI gets one language
            server._GAME.update(code="fr", areas={})
            self.assertEqual(server.place_in_game("Burial Bog"), "Burial Bog", "the game runs in another language now")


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
