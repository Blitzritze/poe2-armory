"""Build files of the build planner (*.build), with a small made-up tree: no downloads and no data of the game needed."""
import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import build_file  # noqa: E402
import server  # noqa: E402
import translation  # noqa: E402
import tree  # noqa: E402

# 1 start - 2 - 3 (attribute) - 4 (notable) - 5 - 6 (attribute), 7 (attribute) is not connected to anything, 8 start of the ascendancy - 9
KINDS = {"1": "start", "2": "normal", "3": "attribute", "4": "notable", "5": "normal", "6": "attribute", "7": "attribute", "8": "asc-start", "9": "notable"}
TREE = {"format": tree.FORMAT, "classes": [{"name": "Druid", "start": "1", "ascendancies": [{"id": "Druid1", "name": "Oracle", "start": "8"}]},
                                           {"name": "Witch", "start": "7", "ascendancies": [{"id": "Witch1", "name": "Infernalist", "start": "7"}]}],
        "nodes": {k: {"x": 0, "y": 0, "n": f"Node {k}", "t": t, "s": ["+1 to something"], **({"a": "Druid1"} if k in "89" else {})} for k, t in KINDS.items()},
        "edges": [["1", "2"], ["2", "3"], ["3", "4"], ["4", "5"], ["5", "6"], ["8", "9"]]}
NAMES = {"SkillGemEntangle": "Entangle", "SkillGemCastOnCritical": "Cast on Critical", "SkillGemThunderstorm": "Thunderstorm",
         "SupportGemArcaneTempo": "Rapid Casting I", "SupportGemConduction": "Shock"}
BASES = {"Voltaic Staff", "Withered Wand", "Crone Knife", "Vaal Cuirass", "Stone Charm", "Greater Mana Flask", "Messer"}


def build(**kw) -> str:
    return json.dumps({"name": "Test", "ascendancy": "Druid1", **kw})


def nodes(*ids) -> list:
    return [{"id": f"id{n}"} for n in ids]


def own(name, *supports) -> dict:
    return {"name": name, "supports": [{"name": s} for s in supports]}


class Case(unittest.TestCase):
    def setUp(self):
        self.old = (tree._COMPACT, tree._GRAPH, tree.node_ids, server.gamedata.names, server.C, server.build_folder)
        tree._COMPACT, tree._GRAPH = TREE, None
        tree.node_ids = lambda: {f"id{k}": k for k in KINDS}
        server.gamedata.names = lambda wanted: (NAMES, BASES)
        self.dir = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "Briarwen")
        server.C = server.Paths(self.dir / "Briarwen")
        for f in (server.C.tree, server.C.guide_gems, server.C.guide_gear):
            f.unlink(missing_ok=True)
        server.build_folder = lambda: self.dir / "BuildPlanner"
        self.class_ = TREE["classes"][0]
        self.asc = self.class_["ascendancies"][0]

    def tearDown(self):
        tree._COMPACT, tree._GRAPH, tree.node_ids, server.gamedata.names, server.C, server.build_folder = self.old
        shutil.rmtree(self.dir)

    def passives(self, *entries):
        return build_file.passives({"passives": list(entries)}, self.class_, self.asc)


class Format(Case):
    def test_other_files(self):
        for text in ("", "[]", "{", '{"name": "x"}', '{"passives": []}', '{"passives": "id1"}'):
            with self.assertRaises(RuntimeError):
                build_file.load(text)
        self.assertEqual(build_file.load("\ufeff" + build(passives=["id2"]))["passives"], ["id2"])

    def test_a_file_that_is_meant_to_do_harm(self):
        """The player reads what is wrong and not a message of Python."""
        for text in ('{"passives": ' + "[" * 100_000, '{"passives": ' + "[" * 30_000 + "]" * 30_000 + "}", '{"skills":' * 30_000 + "1" + "}" * 30_000):
            with self.assertRaisesRegex(RuntimeError, "not a build file"):
                build_file.load(text)
        self.assertEqual(list(self.passives({"id": "id2", "additional_text": "Allocation Step #" + "9" * 5000})["nodes"]), ["2"])

    def test_markup(self):
        self.assertEqual(build_file.plain("<m>{<red>{Buy this}} now\r\n<rgb(1, 2, 3)>{5 < 6}"), "Buy this now\n5 < 6")

    def test_markup_in_the_tree(self):
        self.assertEqual(tree.clean("Grants Skill: <underline>{Into The Shadows}, 10% [Physical|Physical Damage]"), "Grants Skill: Into The Shadows, 10% Physical Damage")

    def test_weapon_set_with_a_decimal_point(self):
        """Some programs write every number like that. “set1.0” is no weapon set of the app."""
        for value, expected in ((1, "set1"), (1.0, "set1"), (2.0, "set2"), (0, "main"), ("1", "main"), ([1], "main")):
            self.assertEqual(self.passives({"id": "id2", "weapon_set": value})["nodes"], {"2": expected}, value)

    def test_third_weapon_set(self):
        """The app only knows points of two sets. They must not become normal ones, a code of Path of Building leaves them out as well."""
        t = self.passives("id2", {"id": "id3", "weapon_set": 3}, {"id": "id4", "weapon_set": 3}, {"id": "id4", "weapon_set": 1})
        self.assertEqual((t["nodes"], t["third"]), ({"2": "main", "4": "set1"}, 1))

    def test_levels(self):
        for value, expected in (([10, 100], [10, 100]), ([0, 100], None), (12, [12, 100]), ([5], [5, 100]), ([1, 30], [1, 30]), ([31.0, 100.0], [31, 100]), ([31.5, 100], [31, 100]), (float("inf"), None), ("x", None), (None, None)):
            self.assertEqual(build_file.levels({"level_interval": value}), expected)

    def test_levels_written_backwards(self):
        """From level 60 to level 50 is no level at all, so the skill was never shown."""
        for value, expected in (([60, 50], [50, 60]), ([1, 0], [0, 1]), ([100, 0], None), (150, [150, 150])):
            self.assertEqual(build_file.levels({"level_interval": value}), expected)
        t = self.passives("id2", {"id": "id3", "level_interval": [60, 50]})
        self.assertEqual([tree.at_level(t, n)[0].get("3") for n in (49, 50, 60, 61)], [None, "main", "main", None])

    def test_acts_in_names(self):
        for name, expected in (("Act 1 - Guide", ["1"]), ("Acts 5 & 6 - Guide", ["5", "6"]), ("Act 2-4", ["2", "3", "4"]), ("act_3.build", ["3"]), ("My Endgame", ["final"]),
                               ("SRS · Akt 1–2 · Bosse · 1.0", ["1", "2"]), ("End Game - Build", ["final"]), ("Campaign Variant", list("123456")), ("ZiggyD - Leveling", list("123456")),
                               ("Act 1 - Leveling Guide", ["1"]), ("Acte 2", ["2"]), ("Акт 3", ["3"]), ("Impact 3 times", None), ("Act 12", None), ("Deadeye", None)):
            self.assertEqual(build_file.target_keys(name), expected, name)

    def test_several_acts_in_other_languages(self):
        for name, expected in (("Actes 1 et 2", "12"), ("Actos 1 y 2", "12"), ("Atos 5 e 6", "56"), ("Акты 1 и 2", "12"), ("Actes 1 à 3", "123"), ("Actos 2 a 4", "234"), ("Atos 1 até 3", "123"),
                               ("Act 1 - Druide y Entangle", "1"), ("Act 1 - 2H Mace", "1"), ("Akt 1 - 2-Hand-Streitkolben", "1"), ("Act1-3攻略", "123"), ("Act 1-3까지", "123"), ("Acts1-3Druid", "123")):
            self.assertEqual(build_file.target_keys(name), list(expected), name)

    def test_acts_in_every_language_of_the_app(self):
        for name, expected in (("Perde 1 - Druid", "1"), ("Perde 1-3", "123"), ("3. Perde", "3"), ("Perde 1 ve 2", "12"), ("1. ve 2. perde", "12"), ("Perdeler 2 ile 4", "234"),
                               ("บทที่ 1", "1"), ("ไกด์บทที่ 1-3", "123"), ("บทที่ 1 และ 2", "12"), ("องก์ 4", "4"),
                               ("액트 3", "3"), ("드루이드 액트1~3", "123"), ("3막", "3"), ("1막 공략", "1"), ("1-3막", "123"), ("1막과 2막", "12"), ("제4막", "4"),
                               ("アクト3", "3"), ("ドルイド攻略アクト１〜３", "123"), ("アクト1と2", "12"), ("アクト1-アクト3", "123"), ("第3幕", "3"),
                               ("第3章", "3"), ("第 1 章 開荒", "1"), ("第1-3章", "123"), ("第一章至第三章", "123"), ("第1章和第2章", "12"), ("章節 5", "5"),
                               ("캠페인", "123456"), ("キャンペーン攻略", "123456"), ("劇情", "123456"), ("เนื้อเรื่อง", "123456"), ("Hikâye", "123456")):
            self.assertEqual(build_file.target_keys(name), list(expected), name)
        for name in ("エンドゲーム用", "엔드게임", "เอนด์เกม", "終局"):
            self.assertEqual(build_file.target_keys(name), ["final"], name)
        for name in ("第12章", "10막", "1.3章", "アクト12", "퍼펙트 3", "3人", "Perdex 3", "บทความ 3", "第七章"):
            self.assertIsNone(build_file.target_keys(name), name)


    def suggest(self, *files):
        """files: (name, tree or None, level range of the tree)"""
        return build_file.suggest([({"passives": [{"id": "id2", **({"level_interval": v[0]} if v else {})}] if has_tree else []}, n, n) for n, has_tree, *v in files])

    def test_several_files_for_one_act(self):
        """“Act 1” before “Acts 1–2”. The second file for an act: a target of its own with a tree, otherwise left out."""
        self.assertEqual(self.suggest(("Akt 1–2 · B", 0), ("Akt 1 · A", 0), ("Akt 1 · C", 1), ("Akt 2", 0), ("X", 1), ("Y", 0), ("Act 6", 1)), ["skip", "1", "new", "2", "final", "skip", "6"])

    def test_variants(self):
        """What is called Endgame comes before files that do not say it."""
        self.assertEqual(self.suggest(("Act 4 - R", 1), ("Acts 5 & 6 - R", 1), ("Cheap - R", 1), ("Endgame - R", 1), ("God Tier - R", 1)), ["4", "5,6", "new", "final", "new"])

    def test_parts_for_different_levels(self):
        self.assertEqual(self.suggest(("1-30 - [1.0] - C", 1), ("31-40 - [1.0] - C", 1), ("65+ - [1.0] - C", 1), ("T15 Maps (2Div) - [1.0] - C", 1)), ["level:1", "level:31", "level:65", "new"])  # mobalytics
        self.assertEqual(self.suggest(("Guide Leveling - Campaign", 1, [1, 100]), ("Guide Leveling - Late", 1, [92, 100]), ("Guide Leveling - Mid", 1, [80, 100])), ["level:1", "level:92", "level:80"])  # Maxroll
        self.assertEqual(self.suggest(("G - Early", 1, [1, 100]), ("G - Hybrid Endgame", 1, [70, 100])), ["level:1", "level:70"])
        self.assertEqual(self.suggest(("Akt 4", 1, [0, 100]), ("Mapping", 1, [0, 100])), ["4", "final"])
        self.assertEqual(self.suggest(("Act 1", 1), ("31-40 - C", 1), ("65+ - C", 1)), ["1", "new", "level:65"], "acts and parts of the campaign do not mix")

    def test_levels_in_names(self):
        for name, expected in (("1-30 - Guide", 1), ("65+ - Guide", 65), ("lvl 1-14 - 0.5.5 Guide", 1), ("Guide (Level 31-40)", 31), ("Acolyte - Level 99 - Name", None), ("T15+ Maps", None), ("Giga (100+ Div)", None),
                               ("[1.0] Guide", None), ("1-100 Guide", None)):
            self.assertEqual(build_file.start_level({}, name), expected, name)

    def test_numbers_that_are_no_levels(self):
        """“50+ Million DPS Bow” was the part from level 50, “10-15 Div Budget Warrior” the one from level 10."""
        for name in ("50+ Million DPS Bow", "10-15 Div Budget Warrior", "5-10 Exalt Starter", "10-15-div-budget-warrior", "10-15_Div_Budget", "20+% Movement Speed", "2-3 Button Druid"):
            self.assertIsNone(build_file.start_level({}, name), name)
        for name, expected in (("31-40", 31), ("65+", 65), ("(31-40) Guide", 31), ("31-40: Guide", 31), ("65+ | Guide", 65), ("31-40- Guide", 31), ("31-40 – Guide", 31), ("31-40---guide", 31), ("31-40_-_Guide", 31), ("[65+] Guide", 65),
                               ("Level 65+ Guide", 65), ("lvl 31-40 Guide", 31), ("Stufe 31-40 Druide", 31)):
            self.assertEqual(build_file.start_level({}, name), expected, name)
        self.assertEqual(self.suggest(("50+ Million DPS Bow", 1)), ["final"])


class Passives(Case):
    def test_objects_and_ids(self):
        t = self.passives("id2", {"id": "id3"}, {"id": "id9", "weapon_set": 1}, {"id": "id4", "weapon_set": 2, "additional_text": "<b>{First}}"}, {"id": "nonsense"}, 7)
        self.assertEqual(t["nodes"], {"2": "main", "3": "main", "9": "main", "4": "set2"})
        self.assertEqual((t["notes"], t["unknown"], t["loose"], t["leftover"]), ({"4": "First"}, ["nonsense"], [], 0))

    def test_second_list_of_attributes(self):
        """mobalytics: 3 is in the tree, 6 and 7 are left over from an older version of the guide."""
        t = self.passives("id2", "id3", "id4", "id3", "id6", "id7")
        self.assertEqual((set(t["nodes"]), t["leftover"]), ({"2", "3", "4"}, 2))

    def test_second_list_after_weapon_sets(self):
        """A node can be there twice because of the weapon sets. The second list still starts later."""
        t = self.passives("id2", "id3", "id4", {"id": "id5", "weapon_set": 1}, {"id": "id5", "weapon_set": 2}, {"id": "id6", "weapon_set": 2}, "id3", "id7")
        self.assertEqual((t["nodes"], t["leftover"]), ({"2": "main", "3": "main", "4": "main", "5": "main", "6": "set2"}, 1))

    def test_attributes_in_every_language_of_the_game(self):
        """With the words of the game, as they stand in its modifiers. Russian bends them, Asian languages write them without spaces."""
        for texts, expected in ((("# к силе", "Возьмите силу", "Сила", "повышение силы", "筋力", "筋力を取る", "おすすめは筋力です", "힘", "힘을 찍으세요", "추천: 힘", "點力量", "選擇力量", "เลือกStrengthก่อน", "Strength +5",
                                   "Attribut : Force", "a la fuerza", "à Força"), "str"),
                                (("к ловкости", "Ловкость", "器用さ", "器用さを取得", "민첩", "민첩을 찍기", "點敏捷", "Dexterity #", "ใช้Dexterity"), "dex"),
                                (("к интеллекту", "Интеллект", "интеллекта", "知性", "知性を取る", "지능", "지능 추천", "點智慧", "選智慧", "เพิ่มIntelligence", "d'Intelligence"), "int"),
                                (("к силе и ловкости", "筋力か知性", "힘 및 민첩", "力量與敏捷", "Strength หรือ Dexterity", "насилие", "усилие", "힘들다", "협력", "Forced", ""), None)):
            for text in texts:
                self.assertEqual(build_file.attribute(text), expected, text)

    def test_attributes_in_the_text(self):
        for text, expected in (("Allocate Strength", "str"), ("<m>{<blue>{Intelligence +5 is recommended}}", "int"), ("Attribut: Geschick", "dex"), ("Strength or Dexterity", None),
                               (f"<rgb({'9' * 5000}, 1, 1)>{{Attribute}} is recommended", None),
                               ("<b>{<m>{Allocation Step #2}}\r\n<s>{- }<i>{<s>{Next node: Attribute (<rgb(134, 189, 163)>{Attribute})}}\r\n\r\n<b>{<m>{Option:}}\r\n<s>{<rgb(200, 103, 110)>{Attribute} is recommended}", "str"),
                               ("<b>{<m>{Allocation Step #2}}\r\n<s>{- }<i>{<s>{Next node: Attribute (<rgb(134, 189, 163)>{Attribute})}}", None)):
            t = self.passives("id2", {"id": "id3", "additional_text": text})
            self.assertEqual(t["attributes"], {"3": expected} if expected else {}, text)
        self.assertEqual((t["steps"], t["notes"], t["open_attributes"]), ([[0, 100, {"3": 2}]], {}, 1))

    def test_one_file_for_the_whole_campaign(self):
        """The same node has one entry for each part of the campaign, later in a weapon set."""
        e = lambda k, a, b, **kw: {"id": f"id{k}", "level_interval": [a, b], **kw}
        t = self.passives(e(2, 1, 30), e(2, 31, 60), e(2, 61, 100, weapon_set=1), e(3, 1, 30), e(4, 31, 60), e(4, 61, 100), "id5")
        self.assertEqual(t["levels"], {"2": [[1, 60, "main"], [61, 100, "set1"]], "3": [[1, 30, "main"]], "4": [[31, 100, "main"]]})
        self.assertEqual(tree.at_level(t, 20), ({"2": "main", "3": "main", "5": "main"}, {"4": 31}, set()))
        self.assertEqual(tree.at_level(t, 70), ({"2": "set1", "4": "main", "5": "main"}, {}, {"3"}))

    def test_order_of_the_guide(self):
        status = tree.empty()
        status["target"] = {"nodes": dict.fromkeys("2349", "main"), "attributes": {}}
        self.assertEqual([tree.overview(status, "Druid / Oracle", free=n)["next"][0] for n in (0, 2)], ["2", "9"], "9 is of the ascendancy")
        status["target"]["steps"] = [[0, 30, {"2": 1, "3": 2, "9": 3, "4": 4}], [31, 100, {"9": 1, "2": 2, "3": 3, "4": 4}]]
        for free, last in ((0, ["2", "3", "4", "9"]), (1, ["9", "2", "3", "4"])):
            self.assertEqual([tree.overview(status, "Druid / Oracle", level=v, free=free)["next"] for v in (10, 40, None)], [last] * 3, "nobody can take it without a point, whatever the guide says")
        status["target"]["steps"][0][2].update({"3": 1, "2": 2})
        self.assertEqual(tree.overview(status, "Druid / Oracle", level=10)["next"], ["2", "3", "4", "9"], "3 hangs on 2")

    def test_sums_of_both_weapon_sets_for_the_ai(self):
        """The small passives of both sets were one sum, more than anybody ever has at once."""
        small = lambda text: {"t": "normal", "n": "Small", "s": [text], "x": 0, "y": 0}  # noqa: E731
        nodes = {"a": small("10% increased Damage"), "b": small("10% increased Damage"), "c": small("5% increased Damage"), "d": small("+8 to Dexterity"), "e": {**small("+5 to any Attribute"), "t": "attribute"}, "f": {**small("+5 to any Attribute"), "t": "attribute"}}
        status = {**tree.empty(), "current": {"nodes": {"a": "main", "b": "set1", "c": "set1", "d": "set2", "e": "main", "f": "set2"}, "attributes": {"e": "str"}}}
        with mock.patch.object(tree, "passives", lambda *who: nodes), mock.patch.dict(tree.compact(), {"nodes": {**tree.compact()["nodes"], **nodes}}):
            lines = [z for z in tree.summary(status, "Druid / Oracle").split("\n") if "nodes" in z and "##" not in z]
        self.assertEqual(lines, ["Small nodes in total: 10% increased Damage", "Attribute nodes: 1 (Str +5, Dex +0, Int +0)", "Small nodes in total that only count with weapon set 1: 15% increased Damage",
                                 "Small nodes in total that only count with weapon set 2: +8 to Dexterity", "Attribute nodes that only count with weapon set 2: 1 (Str +0, Dex +0, Int +0, 1 with an unknown choice)"])

    def test_a_level_brings_no_ascendancy_point(self):
        """With the final tree of a guide the first passives were those of the ascendancy, and every level-up named one of them."""
        (self.dir / "compact.json").write_text("{}", encoding="utf-8")
        status = {**tree.empty(), "target": {"nodes": dict.fromkeys("2349", "main"), "attributes": {}, "steps": [[0, 100, {"9": 1, "2": 2, "3": 3, "4": 4}]]}}
        server.write_json(server.C.character, {**server.read_char(), "class": "Druid / Oracle", "act": 7})
        for mine, point, first in (("", "2", "2"), ("9", "2", "2"), ("2", "3", "3"), ("234", None, "9"), ("2349", None, None)):
            status["current"]["nodes"] = dict.fromkeys(mine, "main")
            server.write_json(server.C.tree, status)
            with mock.patch.object(tree, "DIR", self.dir), mock.patch.object(server, "tree_texts", dict):
                self.assertEqual((server.next_point() or {}).get("name"), point and f"Node {point}", mine)
                self.assertIn(f"Next towards the target: Node {point}" if point else "set it in the game" if server.follows("log_tree") else "allocate it in the game", server.level_message(12)[1])
            info = tree.overview(status, "Druid / Oracle")
            self.assertEqual((info["next_point"], next(iter(info["next"]), None)), (point, first), mine)
        status["current"]["nodes"] = {}
        server.write_json(server.C.tree, status)
        nodes = {**tree.compact()["nodes"], "2": {**tree.compact()["nodes"]["2"], "s": ["One", "Two\nThree"]}}
        with mock.patch.object(tree, "DIR", self.dir), mock.patch.object(server, "tree_texts", dict), mock.patch.object(tree, "passives", lambda *who: nodes):
            self.assertIn("Next towards the target: Node 2 (One; Two; Three)", server.level_message(12)[1], "not only the first line")
        with mock.patch.dict(tree.compact()["nodes"], {"4": {**tree.compact()["nodes"]["4"], "u": ["9"]}}):  # 4 only appears with 9
            for mine, point in (("2", "3"), ("23", None), ("239", "4")):
                status["current"]["nodes"] = dict.fromkeys(mine, "main")
                self.assertEqual(tree.overview(status, "Druid / Oracle")["next_point"], point, mine)

    def test_for_both_weapon_sets_in_every_part(self):
        """A passive that both sets have in each part of the guide was one of set 2 in the final tree, because the ranges of the two sets lay between each other."""
        both = lambda *spans: [{"id": "id3", "weapon_set": n, "level_interval": list(s)} for s in spans for n in (1, 2)]  # noqa: E731
        self.assertEqual(build_file.merge([[0, 30, "set1"], [0, 30, "set2"], [31, 100, "set1"], [31, 100, "set2"]]), [[0, 100, "set1"], [0, 100, "set2"]])
        self.assertEqual(build_file.merge([[0, 30, "set1"], [20, 50, "set2"], [32, 40, "set1"], [41, 100, "set1"]]), [[0, 30, "set1"], [20, 50, "set2"], [32, 100, "set1"]])
        for entries, kind, ranges in ((both((0, 30), (31, 100)), "main", {}),
                                      (both((20, 100)), "main", {"3": [[20, 100, "set1"], [20, 100, "set2"]]}),
                                      ([*both((0, 30)), {"id": "id3", "weapon_set": 1, "level_interval": [31, 100]}], "set1", {"3": [[0, 100, "set1"], [0, 30, "set2"]]})):
            t = self.passives("id2", *entries)
            self.assertEqual((t["nodes"]["3"], t["levels"]), (kind, ranges), entries)
            self.assertEqual(tree.at_level(t, 100)[0]["3"], kind, "the same as at the last level")

    def test_not_part_of_the_tree(self):
        """Rewards of quests and notables from an amulet cost no points."""
        t = self.passives("id2", "id3", "id5", "id4", "QuestFlagRewardPassiveTattoo1_", "DeliriumAnoint_Dominion")
        self.assertEqual((len(t["nodes"]), t["unknown"], t["instilled"]), (4, [], []))
        t = build_file.passives({"passives": ["id2", "id3", "id9"]}, self.class_, None)
        self.assertEqual((sorted(t["nodes"]), t["instilled"], t["loose"]), (["2", "3"], ["Node 9"], []))

    def test_class_without_ascendancy(self):
        druid, witch = TREE["classes"]
        self.assertEqual(build_file.class_of({"passives": ["id2", "id3"]}, witch), (druid, None))
        self.assertEqual(build_file.class_of({"passives": []}, witch), (witch, None))
        self.assertEqual(build_file.class_of({"ascendancy": "Witch1"}, druid)[0], witch)

    def test_twice_without_second_list(self):
        t = self.passives("id2", "id3", "id2", "id4")
        self.assertEqual((set(t["nodes"]), t["leftover"]), ({"2", "3", "4"}, 0))

    def test_loose(self):
        self.assertEqual(self.passives("id2", "id7")["loose"], ["Node 7"])

    def test_target_grows_with_the_level(self):
        status = tree.empty()
        status["target"] = {"nodes": dict.fromkeys("2345", "main"), "attributes": {}, "levels": {"3": [[1, 20, "main"]], "4": [[30, 100, "main"]], "5": [[40, 100, "main"]]}}
        status["current"]["nodes"] = {"2": "main", "3": "main"}
        u = tree.overview(status, "Druid", "final", 10)
        self.assertEqual((u["next"], u["open"], u["later"], u["extra"], u["over"]), ([], 0, {"amount": 2, "level": 30, "nodes": ["4", "5"]}, [], []))
        u = tree.overview(status, "Druid", "final", 35)
        self.assertEqual((u["next"], u["open"], u["later"], u["extra"], u["over"]), (["4"], 1, {"amount": 1, "level": 40, "nodes": ["5"]}, ["3"], ["3"]))
        self.assertEqual(tree.overview(status, "Druid", "final")["open"], 2, "without a level everything counts")


class Gems(Case):
    def read(self, *entries):
        return build_file.skills({"skills": list(entries)}, NAMES)

    def test_names(self):
        s, unknown = self.read({"id": "Metadata/Items/Gem/SkillGemEntangle", "level_interval": [4, 100], "support_skills":
                                ["Metadata/Items/Gems/SupportGemArcaneTempo", {"id": "Metadata/Items/Gem/SupportGemConduction", "level_interval": [30, 100]}, {"id": "x/SupportGemNew"}]}, "x/SkillGemNew")
        self.assertEqual(s, [{"skill": "Entangle", "supports": ["Rapid Casting I", "Shock"], "support_levels": {"Shock": [30, 100]}, "levels": [4, 100]}])
        self.assertEqual(unknown, ["SupportGemNew", "SkillGemNew"])

    def compare(self, skills, groups, level):
        server.write_json(server.C.guide_gems, {"acts": {"2": {"skills": skills}}})
        r = server.guide_comparison(groups, 3, level)
        return {s["skill"]: s["missing"] for s in r["skills"]}, r["missing_skills"], [x["skill"] for x in r["later"]]

    def test_comparison_by_level(self):
        s = [{"skill": "Entangle", "supports": ["Rapid Casting I", "Shock"], "support_levels": {"Shock": [30, 100]}}, {"skill": "Thunderstorm", "supports": [], "levels": [14, 100]}]
        self.assertEqual(self.compare(s, [own("Entangle")], 10), ({"Entangle": ["Rapid Casting I"]}, [], ["Thunderstorm"]))
        self.assertEqual(self.compare(s, [own("Entangle", "Rapid Casting II")], 30), ({"Entangle": ["Shock"]}, ["Thunderstorm"], []))

    def test_a_skill_twice_for_the_same_level(self):
        """The answer at the top counted both, the line showed the first and the damage the last."""
        s = [{"skill": "Entangle", "supports": ["Shock"], "levels": [1, 100]}, {"skill": "Thunderstorm", "supports": []}, {"skill": "Entangle", "supports": ["Rapid Casting I", "Swift"], "levels": [8, 100]}]
        server.write_json(server.C.guide_gems, {"acts": {"2": {"skills": s}}})
        r = server.guide_comparison([own("Entangle"), own("Thunderstorm")], 3, 10)["skills"]
        self.assertEqual(sorted((x["skill"], x["missing"]) for x in r), [("Entangle", ["Rapid Casting I", "Swift"]), ("Thunderstorm", [])])
        self.assertEqual(self.compare(s, [own("Entangle"), own("Thunderstorm")], 5), ({"Entangle": ["Shock"], "Thunderstorm": []}, [], []), "the other one only comes later")

    def test_skill_inside_a_meta_gem(self):
        s, _ = self.read({"id": "x/SkillGemCastOnCritical", "support_skills": ["x/SkillGemThunderstorm", "x/SupportGemConduction"]})
        self.assertEqual(s, [{"skill": "Cast on Critical", "supports": ["Shock"], "contains": [{"skill": "Thunderstorm"}]}])
        self.assertEqual(self.compare(s, [own("Cast on Critical"), own("Thunderstorm", "Shock")], 60), ({"Cast on Critical": []}, [], []))
        self.assertEqual(self.compare(s, [own("Cast on Critical", "Shock")], 60), ({"Cast on Critical": []}, ["Thunderstorm"], []))


    def test_supports_only_as_text(self):
        s, _ = self.read({"id": "x/SkillGemEntangle", "additional_text": "Level 5\n<yellow>{Placeholder} · Unleash"})
        self.assertEqual(s, [{"skill": "Entangle", "supports": [], "note": "Level 5\nPlaceholder · Unleash"}])
        self.assertEqual(self.compare(s, [own("Entangle", "Shock")], 60), ({}, [], []), "your supports must not count as wrong")
        self.assertEqual(self.compare(s, [], 60), ({}, ["Entangle"], []))

    def test_same_skill_in_several_parts_of_the_campaign(self):
        s = [{"skill": "Entangle", "supports": ["Shock"], "levels": [0, 15]}, {"skill": "Entangle", "supports": ["Rapid Casting I"], "levels": [16, 100]}]
        self.assertEqual(self.compare(s, [own("Entangle", "Shock")], 10), ({"Entangle": []}, [], []))
        self.assertEqual(self.compare(s, [own("Entangle", "Shock")], 20), ({"Entangle": ["Rapid Casting I"]}, [], []))


class Gear(Case):
    def slots(self, *slots):
        return build_file.gear({"inventory_slots": [{"inventory_id": "Weapon1", **s} for s in slots]}, BASES)

    def test_texts_of_every_site(self):
        for text, expected in (
                ("Withered Wand\r\n\r\n<b>{<m>{Stat Priority}}\r\n-------------------\r\n<s>{<b>{Required:}\r\n1. # to Level\r\n\r\n<b>{Optional:}\r\n1. # to Mana}", ("Withered Wand", ["# to Level"], "", ["# to Mana"])),
                ("Voltaic Staff\n1. 14% increased Cast Speed\n2. +1 to Level\n\nAny staff for <red>{now}", ("Voltaic Staff", ["14% increased Cast Speed", "+1 to Level"], "Any staff for now")),  # mobalytics
                ("Crone Knife (Dex/Int Base)\r\n\r\n<b>{<m>{Stat Priority}}\r\n-------------------\r\n<s>{1. #% increased Damage (local)\r\n2. # to Accuracy}\r\n\r\n<b>{<m>{Notes}}\r\n-------------------\r\n<s>{GET ONE}",
                 ("Crone Knife (Dex/Int Base)", ["#% increased Damage", "# to Accuracy"], "GET ONE")),  # Maxroll
                ("<rgb(255, 255, 119)>{<b>{Storm Shell\nVaal Cuirass}}\n\n<rgb(136, 136, 255)>{+120 to Armour}\n<rgb(136, 136, 255)>{+90 to maximum Life}", ("Storm Shell, Vaal Cuirass", ["+120 to Armour", "+90 to maximum Life"], "")),  # Path of Building
                ("<rgb(136, 136, 255)>{<b>{Withered Wand of the Spark}}\n\n<rgb(136, 136, 255)>{+1 to Level}", ("Withered Wand of the Spark", ["+1 to Level"], "")),
                ("Rarity: RARE\nLab Weapon 1\nMesser\nItem Level: 85\n+162 to Accuracy Rating", ("Lab Weapon 1, Messer", ["+162 to Accuracy Rating"], "")),
                ("Withered Wand\nZauber-Gem-Level\nMana-Regeneration", ("Withered Wand", ["Zauber-Gem-Level", "Mana-Regeneration"], "")),  # Buildschmiede
                ("Maximales Leben\nElementarwiderstände", ("", ["Maximales Leben", "Elementarwiderstände"], "")),
                ("<silver>{Any Two Handed Mace}\n\n<grey>{Stat Priority\n-------------------\n1. Physical dps}", ("Any Two Handed Mace", ["Physical dps"], "")),  # example of GGG
                ("Stone Charm", ("Stone Charm", [], "")), ("Any ring with life", ("", ["Any ring with life"], ""))):
            s = self.slots({"additional_text": text})[0]
            self.assertEqual((s["item"], s["values"], s.get("note", ""), s.get("optional", [])), (*expected, [])[:4], text)

    def test_names_of_the_slots(self):
        for id_, x, expected in (("Flask1", 0, "Life Flask"), ("Flask1", 1, "Mana Flask"), ("Flask1", 1.0, "Mana Flask"), ("Flask1", 2, "Charm 1"), ("Charm1", 0, "Charm 1"), ("Trinket1", 3, "Charm 2"), ("Weapon2", 0, "Weapon (set 2)"), ("Weapon3", 0, "Weapon (set 3)"), ("Offhand3", 0, "Offhand (set 3)"),
                                 ("Offhand1", None, "Offhand"), ("Something9", 0, "Something9")):
            self.assertEqual(self.slots({"inventory_id": id_, "slot_x": x, "additional_text": "x"})[0]["slot"], expected)

    def test_guides_read_by_an_earlier_version(self):
        """Until 1.16.0 the third weapon set and until 1.19.0 the third ring were stored with the names of the file."""
        old = [{"slot": "Weapon3", "item": "A"}, {"slot": "Offhand3", "item": "B"}, {"slot": "Ring3", "item": "C"}, {"slot": "Waffe", "item": "D"}, {"slot": "Life Flask", "item": "E"}]
        self.assertEqual([x["slot"] for x in build_file.current(old, 50)], ["Weapon (set 3)", "Offhand (set 3)", "Ring 3", "Waffe", "Life Flask"])

    def test_uniques_and_levels(self):
        self.assertEqual(self.slots({"unique_name": "Headhunter", "level_interval": [40, 100]}, {}), [{"slot": "Weapon", "unique": True, "item": "Headhunter", "values": [], "levels": [40, 100]}])
        self.assertEqual(self.slots({"unique_name": "Prism", "additional_text": "Vaal Cuirass (Str Base)\n\n1. +8 to Spirit"})[0]["values"], ["+8 to Spirit"], "the base of a unique is not a mod")

    def test_only_what_fits_the_level(self):
        s = [{"slot": "Weapon", "item": "A", "levels": [0, 9]}, {"slot": "Weapon", "item": "B", "levels": [10, 49]}, {"slot": "Weapon", "item": "C", "levels": [50, 100]}, {"slot": "Belt", "item": "D", "levels": [30, 49]},
             {"slot": "Belt", "item": "E", "levels": [50, 100]}, {"slot": "Boots", "item": "F"}]
        self.assertEqual(["".join(x["item"] for x in build_file.current(s, v)) for v in (5, 20, 40, 60)], ["ADF", "BDF", "BDF", "CEF"])


class Saving(Case):
    """The page only sends your clicks: {node: [weapon set or attribute]}, an empty list takes it back."""

    def tree(self, kind, key=None):
        s = tree.read(server.C.tree)
        return s["current"] if kind == "current" else tree.get_target(s, key)

    def test_what_comes_in_at_the_same_time_stays(self):
        """From the game log, a screenshot or another window: 4 and 6 are new, 5 is gone. You have taken back 3 and set 9 without knowing that."""
        for kind, key in (("current", None), ("target", "5"), ("target", "final")):
            with self.subTest(kind=kind, key=key):
                server.save_tree(kind, {"2": "main", "4": "set1", "3": "main", "6": "main"}, {"3": "dex", "6": "int"}, target_key=key)
                server.save_tree(kind, {"3": [], "5": [], "9": ["main"]}, {"3": []}, target_key=key, clicks=True)
                t = self.tree(kind, key)
                self.assertEqual((t["nodes"], t["attributes"]), ({"2": "main", "4": "set1", "6": "main", "9": "main"}, {"6": "int"}))
                server.save_tree(kind, {}, {"9": ["str"], "6": []}, target_key=key, clicks=True)
                self.assertEqual((self.tree(kind, key)["nodes"], self.tree(kind, key)["attributes"]), (t["nodes"], {"9": "str"}))

    def test_your_choice_wins(self):
        """You set a passive for weapon set 2, and the game log brings the same one before it is saved. The log does not know the set."""
        server.save_tree("current", {"2": "main", "4": "main"}, {"4": "int"})
        server.save_tree("current", {"4": ["set2"]}, {"4": ["str"]}, clicks=True)
        self.assertEqual((self.tree("current")["nodes"], self.tree("current")["attributes"]), ({"2": "main", "4": "set2"}, {"4": "str"}))
        server.save_tree("current", {"4": ["main"]}, {"4": []}, clicks=True)  # taken back and set again, now without an attribute
        self.assertEqual((self.tree("current")["nodes"], self.tree("current")["attributes"]), ({"2": "main", "4": "main"}, {}))

    def test_a_point_you_have_taken_is_the_one_of_the_target(self):
        """“✓ taken” in the Campaign tab: it was always a main point, and the app asked for the attribute although the target names it."""
        (self.dir / "compact.json").write_text("{}", encoding="utf-8")
        server.write_json(server.C.character, {**server.read_char(), "class": "Druid / Oracle", "act": 7})
        server.write_json(server.C.tree, {**tree.empty(), "current": {"nodes": {"2": "main"}, "attributes": {}}, "target": {"nodes": {"2": "main", "3": "set1", "4": "set2"}, "attributes": {"3": "dex"}}})
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        with mock.patch.dict(server.STATUS, port=web.server_address[1]), mock.patch.object(tree, "DIR", self.dir), mock.patch.object(server, "tree_texts", dict):
            for k in "34":
                question = urllib.request.Request(f"http://127.0.0.1:{web.server_address[1]}/api/tree/point", json.dumps({"nodes": k}).encode(), {"X-Token": server.TOKEN})
                urllib.request.urlopen(question, timeout=10).close()
        self.assertEqual({f: tree.read(server.C.tree)["current"][f] for f in ("nodes", "attributes")}, {"nodes": {"2": "main", "3": "set1", "4": "set2"}, "attributes": {"3": "dex"}})

    def test_a_point_you_have_taken_goes_by_your_level(self):
        """A guide with level ranges can move a passive into a weapon set later. “✓ taken” and the game log then took that set at once."""
        (self.dir / "compact.json").write_text("{}", encoding="utf-8")
        later = {"nodes": {"3": "set1"}, "attributes": {"3": "dex"}, "levels": {"3": [[1, 60, "main"], [61, 100, "set1"]]}}
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        with mock.patch.dict(server.STATUS, port=web.server_address[1]), mock.patch.object(tree, "DIR", self.dir), mock.patch.object(server, "tree_texts", dict), mock.patch.object(server, "own_nodes", list):
            for level, kind in ((20, "main"), (60, "main"), (61, "set1")):
                server.write_json(server.C.character, {**server.read_char(), "class": "Druid / Oracle", "act": 7, "level": level})
                for way in ("clicked", "log"):
                    server.write_json(server.C.tree, {**tree.empty(), "current": {"nodes": {"2": "main"}, "attributes": {}}, "target": later})
                    if way == "log":
                        server.points_from_log([("2026-12-20 10:00:00 000000000001", "+", "3", "1")], "1")
                    else:
                        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{web.server_address[1]}/api/tree/point", b'{"nodes": "3"}', {"X-Token": server.TOKEN}), timeout=10).close()
                    b = tree.read(server.C.tree)["current"]
                    self.assertEqual((b["nodes"], b["attributes"]), ({"2": "main", "3": kind}, {"3": "dex"}), (level, way))

    def test_a_deleted_target_never_changes_another_one(self):
        act = str(server.read_char()["act"])
        server.save_tree("target", {"2": "main", "3": "main"}, {}, target_key=act)
        found = mock.Mock(stdout=json.dumps({"nodes": ["2", "3", "4"], "area_rect": [-1, -1, 1, 1]}), stderr="")
        with self.assertRaises(RuntimeError):
            server.save_tree("target", {"4": "main"}, {}, target_key="e-gone")
        with mock.patch.object(server, "image_python", lambda: Path(sys.executable)), mock.patch.object(server, "take_picture", lambda *a: "x"), mock.patch.object(server.subprocess, "run", return_value=found) as run:
            with self.assertRaises(RuntimeError):
                server.tree_screenshot("target", {}, "e-gone")
            self.assertEqual(self.tree("target", act)["nodes"], {"2": "main", "3": "main"})
            server.save_tree("target", {"2": ["set1"]}, {"3": ["dex"]}, target_key=act, clicks=True)
            answer = server.tree_screenshot("target", {}, None)
            self.assertEqual(run.call_args[0][0][-2:], ["1", "Druid1"], "the start of your class, and the ascendancy: some passives only appear with it")
            server.write_json(server.C.character, {**server.read_char(), "class": "Druid"})
            server.tree_screenshot("target", {}, None)
            self.assertEqual(run.call_args[0][0][-2:], ["1", "Druid1"], "without an ascendancy all of your class, so that nobody else gets these passives")
        self.assertEqual(list(self.tree("target", act)["nodes"]), ["2", "3", "4"], "without a choice it is the target of your act")
        self.assertEqual(answer["import"]["before"], {"nodes": {"2": "set1", "3": "main"}, "attributes": {"3": "dex"}}, "for “Undo” on the page")

    def test_a_picture_stays_with_its_character(self):
        """Reading it can take minutes. Whoever changed the character in that time got the passives and the guide of the one before."""
        server.save_tree("current", {"2": "main"}, {})
        first, picture = server.C, {"image": "data:image/png;base64,eA=="}
        other = server.Paths(first.dir.parent / "Another")
        shutil.copytree(first.dir, other.dir)
        files = lambda c: [server.read(p) for p in (c.tree, c.guide_gems, c.guide_gear, c.history)]  # noqa: E731
        before = files(first), files(other)

        def meanwhile(answer):
            def read(*a, **k):
                server.C = other
                return answer
            return read
        found = mock.Mock(stdout=json.dumps({"nodes": ["2", "3", "4"], "area_rect": [-1, -1, 1, 1]}), stderr="")
        gems, gear = ({"answer": json.dumps(d)} for d in ({"is_gem_list": True, "skills": [{"skill": "Spark", "supports": []}]}, {"is_gear": True, "slots": [{"slot": "Belt", "item": "Headhunter"}]}))
        with mock.patch.object(server, "image_python", lambda: Path(sys.executable)), mock.patch.object(server, "take_picture", lambda *a: "x"), mock.patch.object(server.subprocess, "run", meanwhile(found)):
            for read, answer in ((lambda: server.tree_screenshot("current", picture), None), (lambda: server.read_guide_gems(3, picture), gems), (lambda: server.read_guide_gear(3, picture), gear)):
                server.C = first
                with mock.patch.object(server, "ask_ai", meanwhile(answer)), self.assertRaisesRegex(RuntimeError, "changed the character"):
                    read()
        server.C = first
        self.assertEqual((files(first), files(other)), before)

    def test_the_target_you_have_chosen(self):
        """What the page sends arrives in this one and not in the target of your act."""
        act = str(server.read_char()["act"])
        other = "6" if act != "6" else "5"
        for key in (act, other):
            server.save_tree("target", {"2": "main"}, {}, target_key=key)
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        clicks = {"kind": "target", "target": other, "clicks": {"nodes": {"3": ["set2"]}, "attributes": {"3": ["dex"]}}}
        with mock.patch.dict(server.STATUS, port=web.server_address[1]):
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{web.server_address[1]}/api/tree", json.dumps(clicks).encode(), {"X-Token": server.TOKEN}), timeout=10).close()
        self.assertEqual([(t["nodes"], t["attributes"]) for t in (self.tree("target", k) for k in (act, other))], [({"2": "main"}, {}), ({"2": "main", "3": "set2"}, {"3": "dex"})])

    def post(self, address, **data):
        """What a click on the page sends."""
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        with mock.patch.dict(server.STATUS, port=web.server_address[1]):
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{web.server_address[1]}{address}", json.dumps(data).encode(), {"X-Token": server.TOKEN}), timeout=10).close()

    def test_the_name_of_your_own_target(self):
        """“Life” is a word of the app. As the name of your target it stays as you have typed it, wherever the app writes it into a longer text. Its own names are translated."""
        self.addCleanup(translation.activate, translation.code())
        translation.activate("de")
        said, life, mana = [], "e-aaaaaa", "e-bbbbbb"
        with mock.patch.object(server, "add_to_history", lambda text: said.append(translation.ls(text))), mock.patch.object(server.secrets, "token_hex", side_effect=[life[2:], mana[2:]]):
            server.save_tree("target", {"2": "main", "3": "main"}, {}, target_key="3")
            self.post("/api/tree/targets", action="new", name="Life", copy_of="3")
            self.post("/api/tree/targets", action="new", name="Mana", copy_of=life)
            self.assertEqual([translation.ls(self.tree("target", k)["source"]) for k in (life, mana)], ["Kopie von Akt 3", "Kopie von „Life“"])
            for key in (life, "final", life):
                self.post("/api/tree/targets", action="final_target", key=key)
            server.save_tree("target", {"4": ["main"]}, {}, target_key=life, clicks=True)
        self.assertEqual([z for z in said if "Endziel" in z], [f"Passivbaum: Endziel ist jetzt „{x}“" for x in ("Life", "Endbaum", "Life")])
        self.assertRegex(said[-1], "^Passivbaum .Ziel „Life“. ")
        for current, points in (({}, "3 Punkte fehlen"), ({"2": "main", "3": "main"}, "1 Punkt fehlt"), ({"2": "main", "3": "main", "4": "main"}, "0 Punkte fehlen")):
            server.save_tree("current", current, {})
            self.assertIn(f"Passivbaum: {points} bis zum Endziel („Life“)", [translation.ls(p["text"]) for p in server.endgame_checks()])
        self.assertEqual([translation.ls(f"Guide gems for {server.guide_label(k)} read in: Entangle") for k in (life, "final", "3")],
                         [f"Guide-Gems für {x} eingelesen: Entangle" for x in ("„Life“", "Endgame", "Akt 3")])

    def test_nothing_is_known_without_a_target(self):
        """“✓ Passive tree: 0 points missing to the final target” for a new character: it counted as passed, and the AI was told that the tree is fine."""
        self.addCleanup(translation.activate, translation.code())
        translation.activate("en")
        tree_ = lambda: [(p["text"], p["ok"]) for p in server.endgame_checks() if "Passive tree" in p["text"]]  # noqa: E731
        server.save_tree("target", {}, {}, target_key="final")
        server.save_tree("current", {"2": "main"}, {})
        self.assertEqual(tree_(), [])
        server.save_tree("target", {"2": "main", "3": "main"}, {}, target_key="final")
        self.assertEqual(tree_(), [("Passive tree: 1 point missing to the final target (Final tree)", False)])

    def test_the_question_counts_the_points(self):
        """The message on top of the game: “1 Punkte” was wrong."""
        self.addCleanup(translation.activate, translation.code())
        translation.activate("de")
        for hour, clicks, said in (("10", "-3 +9", "1 Punkt zurückgenommen und 1 gesetzt"), ("11", "-4 -3 +9", "2 Punkte zurückgenommen und 1 gesetzt")):
            server.save_tree("current", {"2": "main", "3": "main", **({"4": "main"} if "4" in clicks else {})}, {"3": "dex"})
            clicks, notes = [(f"2026-12-20 {hour}:00:00 {n:012d}", c[0], f"id{c[1:]}", hour) for n, c in enumerate(clicks.split())], []
            with mock.patch.object(server, "set_notification", lambda kind, title, text, *a: notes.append(translation.ls(text))):
                server.points_from_log(clicks, hour)
            self.assertEqual(len(notes), 1)
            self.assertIn(f"Du hast {said}.", notes[0])

    def test_the_tree_from_the_game_log(self):
        """It knows neither weapon sets nor attributes: yours stay. The page needs the tree from before for its “Undo”."""
        server.save_tree("current", {"2": "set1", "3": "set2", "5": "main"}, {"3": "dex"})
        log = self.dir / "Client.txt"
        log.write_text("", encoding="utf-8")
        clicks = [(f"2026-12-20 10:00:00 {int(k):012d}", "+", f"id{k}", sitting) for k, sitting in (("2", "1"), ("3", "2"), ("4", "2"))]
        with mock.patch.object(server, "GAME_LOG", log), mock.patch.object(server, "read_game_log", lambda *a: {"clicks": clicks}):
            r = server.tree_from_log()
            server.points_from_log([], "2")  # the next look at the log does not change that
        self.assertEqual((self.tree("current")["nodes"], self.tree("current")["attributes"]), ({"2": "set1", "3": "set2", "4": "main"}, {"3": "dex"}))
        self.assertEqual((r["before"], r["added"], r["removed"]), ({"nodes": {"2": "set1", "3": "set2", "5": "main"}, "attributes": {"3": "dex"}}, ["4"], ["5"]))

    def test_damaged_files_of_the_tree(self):
        """Without a network every tab only said that they cannot be loaded, although the app works without them."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "compact.json").write_text('{"nodes": {"1"', encoding="utf-8")
        server.save_tree("current", {"2": "main"}, {})
        with mock.patch.object(tree, "DIR", folder), mock.patch.object(tree, "_COMPACT", None), mock.patch.object(tree, "_load", side_effect=OSError("no connection")):
            for ask in (server.state, server.tree_answer, server.next_point, server.ascendancy_points, server.endgame_checks, server.steps, lambda: server.level_message(12)):
                ask()
            self.assertFalse(server.tree_answer()["data"])
        self.assertEqual(self.tree("current")["nodes"], {"2": "main"}, "nothing of yours is lost")

    def test_a_game_log_without_a_tree(self):
        """“The game log has no passive points of this character” also stood there if it had some without a connection to the start: the log had begun later."""
        log = self.dir / "Client.txt"
        log.write_text("", encoding="utf-8")
        self.addCleanup(translation.activate, translation.code())
        translation.activate("en")
        server.save_tree("current", {"2": "main"}, {})
        before, char = server.tree.read(server.C.tree), server.read_char()
        no_start = " without a connection to the start of the class Druid. The beginning is missing in the log, or the class of this character is another one. Your tree stays as it is."
        for clicks, class_, said in (("", "Druid / Oracle", "The game log has no passive points of this character."), ("+4 +5", "Druid / Oracle", "The game log only has 2 passive points" + no_start),
                                     ("+4", "Druid / Oracle", "The game log only has 1 passive point" + no_start), ("+2 -2", "Druid / Oracle", "The game log has no passive points of this character."),
                                     ("+2 +3", "", "The class of your character is not known yet.")):
            found = [(f"2026-12-20 10:00:00 {n:012d}", c[0], f"id{c[1:]}", "1") for n, c in enumerate(clicks.split())]
            server.write_json(server.C.character, {**char, "class": class_})
            with self.subTest(clicks), mock.patch.object(server, "GAME_LOG", log), mock.patch.object(server, "read_game_log", lambda *a: {"clicks": found}):
                with self.assertRaises(RuntimeError) as e:
                    server.tree_from_log()
                self.assertEqual(translation.ls(str(e.exception)), said)
                self.assertEqual(server.tree.read(server.C.tree), before)

    def test_the_tree_from_the_game_log_with_a_question(self):
        """The last change in the log was a rebuild, and the app asks whether you have confirmed it. It forgot what you had chosen for its points."""
        clicks = [(f"2026-12-20 10:00:00 {n:012d}", c[0], f"id{c[1:]}", str(n // 2)) for n, c in enumerate(("+2", "+9", "-9", "+3"))]
        log = self.dir / "Client.txt"
        log.write_text("", encoding="utf-8")
        for confirmed, there in ((True, ({"2": "set1", "3": "set2"}, {"3": "dex"})), (False, ({"2": "set1", "9": "main"}, {}))):
            server.save_tree("current", {"2": "set1", "3": "set2"}, {"3": "dex"})
            with mock.patch.object(server, "GAME_LOG", log), mock.patch.object(server, "read_game_log", lambda *a: {"clicks": clicks}):
                server.tree_from_log()
                self.assertEqual((self.tree("current")["nodes"], self.tree("current")["attributes"]), ({"2": "set1", "9": "main"}, {}))
                server.answer_rebuild(confirmed)
            t = self.tree("current")
            self.assertEqual(((t["nodes"], t["attributes"]), {"attributes", "worlds", "open"} & t["log"].keys()), (there, set()))


class Import(Case):
    ALL = ["tree", "skills", "gear"]

    def file(self, name, *ids, **kw):
        return {"name": f"{name}.build", "text": build(**{"name": name, "passives": nodes(*ids), "skills": ["x/SkillGemEntangle"],
                                                         "inventory_slots": [{"inventory_id": "Belt1", "unique_name": name}], **kw})}

    def stored(self):
        return [server.read_json(f, None) for f in (server.C.tree, server.C.guide_gems, server.C.guide_gear)]

    def test_check_changes_nothing(self):
        r = server.check_build_files([self.file("Act 1", 2, 3), self.file("Whole build", 2), self.file("Another one", 2)])
        self.assertEqual([b["target"] for b in r["builds"]], ["1", "final", "new"])
        self.assertEqual(self.stored(), [None, None, None])

    def test_import_and_undo(self):
        server.save_tree("target", {"2": "main", "3": "main"}, {"3": "dex"}, target_key="5")
        before = self.stored()
        server.import_build_files([self.file("Acts 5 & 6", 2, 3, 4), self.file("Endgame", 2, 3, 4, 5)], self.ALL)
        t, gems, gear = self.stored()
        self.assertEqual({k: sorted(z["nodes"]) for k, z in t["targets"].items()}, {"5": ["2", "3", "4"], "6": ["2", "3", "4"]})
        self.assertEqual((sorted(t["target"]["nodes"]), t["targets"]["5"]["attributes"]), (["2", "3", "4", "5"], {"3": "dex"}), "the attribute you have chosen stays")
        self.assertEqual((sorted(gems["acts"]), sorted(gear["acts"])), (["5", "6", "final"],) * 2)
        self.assertEqual([server.guide_gear_for(a) and server.guide_gear_for(a)["act"] for a in (1, 5, 6, 7)], ["final", "5", "6", "final"])
        now = server.check_build_files([self.file("Acts 5 & 6", 2, 3, 4)])["builds"][0]["now"]
        self.assertTrue(all(now[p]["same"] for p in self.ALL), now)
        self.assertEqual(server.undo_build_files()["kept"], [])
        t, gems, gear = self.stored()
        self.assertEqual((t["targets"], t["target"], gems["acts"], gear["acts"]), (before[0]["targets"], before[0]["target"], {}, {}))
        with self.assertRaises(RuntimeError):
            server.undo_build_files()

    def test_undo_keeps_later_changes(self):
        server.import_build_files([self.file("Act 1", 2, 3), self.file("Act 2", 2, 3, 4)], self.ALL)
        server.save_tree("target", {"2": "main"}, {}, target_key="1")
        self.assertEqual(server.undo_build_files()["kept"], ["Act 1"])
        self.assertEqual({k: list(z["nodes"]) for k, z in self.stored()[0]["targets"].items()}, {"1": ["2"]})

    def test_a_full_disk_changes_nothing(self):
        """Otherwise the new tree would be there with the gems and the gear of the old guide."""
        server.import_build_files([self.file("Act 1", 2)], self.ALL)
        write = server.write_json

        def full(p, d):
            if p == server.C.guide_gear:
                raise OSError(28, "No space left on device")
            write(p, d)
        no_history = mock.Mock(side_effect=OSError(28, "No space left on device"))
        for action in (lambda: server.import_build_files([self.file("Act 1", 2, 3), self.file("Act 2", 3)], self.ALL), server.undo_build_files):
            for name, function in (("write_json", full), ("add_to_history", no_history)):
                before = self.stored(), server.read_json(server.C.before_build, None)
                with mock.patch.object(server, name, function), self.assertRaises(OSError):
                    action()
                self.assertEqual((self.stored(), server.read_json(server.C.before_build, None)), before, name)
        self.assertEqual(server.undo_build_files()["kept"], [])

    def test_only_some_parts(self):
        server.import_build_files([self.file("Act 1", 2)], ["skills"])
        self.assertEqual([x is None for x in self.stored()], [True, False, True])

    def test_own_target(self):
        """Its gems and gear are used as soon as it is the final target."""
        server.import_build_files([{**self.file("Budget", 2), "target": "new"}], self.ALL)
        t, gems, gear = self.stored()
        key = next(iter(t["targets"]))
        self.assertEqual((t["targets"][key]["name"], list(t["targets"][key]["nodes"]), list(gems["acts"]), list(gear["acts"])), ("Budget", ["2"], [key], [key]))
        self.assertIsNone(server.guide_gear_for(7))
        t["final_target"] = key
        server.write_json(server.C.tree, t)
        self.assertEqual((server.guide_gear_for(7)["name"], server.guide_comparison([], 3, 10)["name"]), ("Budget", "Budget"))

    def test_parts_for_different_levels(self):
        """They become one target, which takes the place of the acts."""
        server.import_build_files([self.file("Act 1", 2)], self.ALL)
        before = self.stored()
        files = [self.file("1-30 - Guide of X", 2, 3), self.file("31-64 - Guide of X", 2, 3, 4), self.file("65+ - Guide of X", 2, 3, 5)]
        r = server.check_build_files(files)
        self.assertEqual(([b["target"] for b in r["builds"]], r["give_way"]), (["level:1", "level:31", "level:65"], True))
        server.import_build_files(files, self.ALL)
        t, gems, gear = self.stored()
        self.assertEqual((t["targets"], list(gems["acts"]), list(gear["acts"]), t["target"]["source"]), ({}, ["final"], ["final"], "Build file Guide of X"))
        at = lambda v: ("".join(sorted(tree.at_level(t["target"], v)[0])), [g["item"] for g in build_file.current(gear["acts"]["final"]["slots"], v)])  # noqa: E731
        self.assertEqual([at(v) for v in (1, 30, 31, 100)], [("23", ["1-30 - Guide of X"])] * 2 + [("234", ["31-64 - Guide of X"]), ("235", ["65+ - Guide of X"])])
        self.assertTrue(all(x["same"] for x in server.check_build_files(files)["builds"][0]["now"].values()))
        server.undo_build_files()
        self.assertEqual(self.stored(), before)

    def test_gems_of_a_part_start_later(self):
        """The tree of the second part applies from level 70, its gems from level 80: until then the gems of the first part apply."""
        e = lambda k, a: {"id": f"id{k}", "level_interval": [a, 100]}  # noqa: E731
        server.import_build_files([self.file("G - Hybrid", passives=[e(2, 50)], skills=["x/SkillGemEntangle"]), self.file("G - Late", passives=[e(3, 70)], skills=[{"id": "x/SkillGemThunderstorm", "level_interval": [80, 100]}])], self.ALL)
        skills = self.stored()[1]["acts"]["final"]["skills"]
        self.assertEqual([(s["skill"], s["levels"]) for s in skills], [("Entangle", [50, 79]), ("Thunderstorm", [80, 100])])

    def test_gems_of_a_part_start_after_the_next_part(self):
        """Nothing is left of the second part then, and the first one still ends where the third one starts."""
        part = lambda name, *levels: {"name": name, "skills": [{"skill": name, "supports": [], **({"levels": [*levels]} if levels else {})}], "gear": [], "tree": None}  # noqa: E731
        b = build_file.combine([(1, part("Entangle")), (40, part("Thunderstorm", 75, 100)), (60, part("Spark"))], 50)
        self.assertEqual([(s["skill"], s["levels"]) for s in b["skills"]], [("Entangle", [0, 59]), ("Spark", [60, 100])])

    def test_no_endgame_gear_in_the_campaign(self):
        """The guide has a tree for act 1 but no gear: what it wants in the endgame does not count yet."""
        server.import_build_files([self.file("Act 1", 2, inventory_slots=[]), self.file("Endgame", 2)], self.ALL)
        self.assertEqual([server.guide_gear_for(a) and server.guide_gear_for(a)["act"] for a in (1, 2, 7)], [None, "final", "final"])

    def test_parts_only_for_the_endgame(self):
        server.import_build_files([self.file("Act 1", 2)], self.ALL)
        server.import_build_files([self.file("55-79 - Guide of X", 2, 3), self.file("80+ - Guide of X", 2, 4)], self.ALL)
        self.assertEqual(list(self.stored()[0]["targets"]), ["1"], "the targets of the acts stay")

    def test_file_without_a_tree(self):
        server.import_build_files([self.file("Act 3", description="Take Raw Power first")], self.ALL)
        self.assertEqual(server.tree.read(server.C.tree)["targets"], {})
        self.assertEqual(server.guide_gems_for(3)[1]["no_tree"], True)

    def test_left_out(self):
        files = [{**self.file("Act 1", 2), "target": "skip"}, self.file("Act 2", 2)]
        self.assertEqual(server.check_build_files(files)["builds"][0]["now"], {})
        server.import_build_files(files, self.ALL)
        self.assertEqual(list(self.stored()[0]["targets"]), ["2"])

    def test_attribute_of_the_file_goes_first(self):
        server.save_tree("target", {"2": "main", "3": "main"}, {"3": "dex"}, target_key="1")
        server.import_build_files([self.file("Act 1", passives=["id2", {"id": "id3", "additional_text": "Allocate Strength"}])], ["tree"])
        self.assertEqual(self.stored()[0]["targets"]["1"]["attributes"], {"3": "str"})

    def test_same_target_twice(self):
        with self.assertRaises(RuntimeError):
            server.import_build_files([{**self.file("A", 2), "target": "1"}, {**self.file("B", 2), "target": "1"}], self.ALL)

    def test_other_class(self):
        infos = server.read_build_files([self.file("Act 1", 2, ascendancy="Witch1")])[0]["infos"]
        self.assertIn("This build is for the class Witch, your character is a Druid.", infos)

    def test_folder_of_the_game(self):
        self.assertEqual(server.build_files(), {"files": [], "last": None})
        server.build_folder().mkdir()
        (server.build_folder() / "Act 3.build").write_text(self.file("Act 3", 2)["text"], encoding="utf-8")
        f = server.build_files()["files"]
        self.assertEqual([x["name"] for x in f], ["Act 3"])
        self.assertEqual(server.check_build_files([{"id": f[0]["id"]}])["builds"][0]["target"], "3")
        with self.assertRaises(RuntimeError):
            server.check_build_files([{"id": "../../character.json"}])


class Hints(unittest.TestCase):
    def test_a_long_hint(self):
        """Whether a line is an item was looked up for every group of its words, however long. The names of bases have up to four."""
        self.assertTrue(build_file.is_item("Cracked Withered Old Wand of the Spark", {"Withered Old Wand"}))
        asked = []

        class Bases(set):
            def __contains__(self, name):
                asked.append(name)
                return False
        self.assertFalse(build_file.is_item("a " * 1000, Bases()))
        self.assertLess(len(asked), 10_000)


if __name__ == "__main__":
    unittest.main()
