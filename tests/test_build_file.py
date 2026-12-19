"""Build files of the build planner (*.build), with a small made-up tree: no downloads and no data of the game needed."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import build_file  # noqa: E402
import server  # noqa: E402
import tree  # noqa: E402

# 1 start - 2 - 3 (attribute) - 4 (notable) - 5 - 6 (attribute), 7 (attribute) is not connected to anything, 8 start of the ascendancy - 9
KINDS = {"1": "start", "2": "normal", "3": "attribute", "4": "notable", "5": "normal", "6": "attribute", "7": "attribute", "8": "asc-start", "9": "notable"}
TREE = {"format": tree.FORMAT, "classes": [{"name": "Druid", "start": "1", "ascendancies": [{"id": "Druid1", "name": "Oracle", "start": "8"}]},
                                           {"name": "Witch", "start": "7", "ascendancies": [{"id": "Witch1", "name": "Infernalist", "start": "7"}]}],
        "nodes": {k: {"x": 0, "y": 0, "n": f"Node {k}", "t": t, "s": ["+1 to something"], **({"a": "Druid1"} if k in "89" else {})} for k, t in KINDS.items()},
        "edges": [["1", "2"], ["2", "3"], ["3", "4"], ["4", "5"], ["5", "6"], ["8", "9"]]}
NAMES = {"SkillGemEntangle": "Entangle", "SkillGemCastOnCritical": "Cast on Critical", "SkillGemThunderstorm": "Thunderstorm",
         "SupportGemArcaneTempo": "Rapid Casting I", "SupportGemConduction": "Shock"}


def build(**kw) -> str:
    return json.dumps({"name": "Test", "ascendancy": "Druid1", **kw})


def nodes(*ids) -> list:
    return [{"id": f"id{n}"} for n in ids]


def own(name, *supports) -> dict:
    return {"name": name, "supports": [{"name": s} for s in supports]}


class Case(unittest.TestCase):
    def setUp(self):
        self.old = (tree._COMPACT, tree._GRAPH, tree.node_ids, server.gamedata.gem_names, server.C, server.build_folder)
        tree._COMPACT, tree._GRAPH = TREE, None
        tree.node_ids = lambda: {f"id{k}": k for k in KINDS}
        server.gamedata.gem_names = lambda wanted: NAMES
        self.dir = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "Briarwen")
        server.C = server.Paths(self.dir / "Briarwen")
        for f in (server.C.tree, server.C.guide_gems, server.C.guide_gear):
            f.unlink(missing_ok=True)
        server.build_folder = lambda: self.dir / "BuildPlanner"
        self.class_ = TREE["classes"][0]
        self.asc = self.class_["ascendancies"][0]

    def tearDown(self):
        tree._COMPACT, tree._GRAPH, tree.node_ids, server.gamedata.gem_names, server.C, server.build_folder = self.old
        shutil.rmtree(self.dir)

    def passives(self, *entries):
        return build_file.passives({"passives": list(entries)}, self.class_, self.asc)


class Format(Case):
    def test_other_files(self):
        for text in ("", "[]", "{", '{"name": "x"}', '{"passives": []}', '{"passives": "id1"}'):
            with self.assertRaises(RuntimeError):
                build_file.load(text)
        self.assertEqual(build_file.load("\ufeff" + build(passives=["id2"]))["passives"], ["id2"])

    def test_markup(self):
        self.assertEqual(build_file.plain("<m>{<red>{Buy this}} now\r\n<rgb(1, 2, 3)>{5 < 6}"), "Buy this now\n5 < 6")

    def test_levels(self):
        for value, expected in (([10, 100], [10, 100]), ([0, 100], None), (12, [12, 100]), ([5], [5, 100]), ([1, 30], [1, 30]), ("x", None), (None, None)):
            self.assertEqual(build_file.levels({"level_interval": value}), expected)

    def test_acts_in_names(self):
        for name, expected in (("Act 1 - Guide", ["1"]), ("Acts 5 & 6 - Guide", ["5", "6"]), ("Act 2-4", ["2", "3", "4"]), ("act_3.build", ["3"]), ("My Endgame", ["final"]),
                               ("Impact 3 times", None), ("Act 12", None), ("Deadeye", None)):
            self.assertEqual(build_file.target_keys(name), expected, name)


class Passives(Case):
    def test_objects_and_ids(self):
        t = self.passives("id2", {"id": "id3"}, {"id": "id9", "weapon_set": 1}, {"id": "id4", "weapon_set": 2, "additional_text": "<b>{First}}"}, {"id": "nonsense"}, 7)
        self.assertEqual(t["nodes"], {"2": "main", "3": "main", "9": "main", "4": "set2"})
        self.assertEqual((t["notes"], t["unknown"], t["loose"], t["leftover"]), ({"4": "First"}, ["nonsense"], [], 0))

    def test_second_list_of_attributes(self):
        """mobalytics: 3 is in the tree, 6 and 7 are left over from an older version of the guide."""
        t = self.passives("id2", "id3", "id4", "id3", "id6", "id7")
        self.assertEqual((set(t["nodes"]), t["leftover"]), ({"2", "3", "4"}, 2))

    def test_twice_without_second_list(self):
        t = self.passives("id2", "id3", "id2", "id4")
        self.assertEqual((set(t["nodes"]), t["leftover"]), ({"2", "3", "4"}, 0))

    def test_loose(self):
        self.assertEqual(self.passives("id2", "id7")["loose"], ["Node 7"])

    def test_target_grows_with_the_level(self):
        status = tree.empty()
        status["target"] = {"nodes": dict.fromkeys("2345", "main"), "attributes": {}, "levels": {"3": [1, 20], "4": [30, 100], "5": [40, 100]}}
        status["current"]["nodes"] = {"2": "main", "3": "main"}
        u = tree.overview(status, "Druid", "final", 10)
        self.assertEqual((u["next"], u["open"], u["later"], u["extra"], u["over"]), ([], 0, {"amount": 2, "level": 30}, [], []))
        u = tree.overview(status, "Druid", "final", 35)
        self.assertEqual((u["next"], u["open"], u["later"], u["extra"], u["over"]), (["4"], 1, {"amount": 1, "level": 40}, ["3"], ["3"]))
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

    def test_skill_inside_a_meta_gem(self):
        s, _ = self.read({"id": "x/SkillGemCastOnCritical", "support_skills": ["x/SkillGemThunderstorm", "x/SupportGemConduction"]})
        self.assertEqual(s, [{"skill": "Cast on Critical", "supports": ["Shock"], "contains": [{"skill": "Thunderstorm"}]}])
        self.assertEqual(self.compare(s, [own("Cast on Critical"), own("Thunderstorm", "Shock")], 60), ({"Cast on Critical": []}, [], []))
        self.assertEqual(self.compare(s, [own("Cast on Critical", "Shock")], 60), ({"Cast on Critical": []}, ["Thunderstorm"], []))


class Gear(Case):
    def test_texts(self):
        slots = [{"inventory_id": "Weapon1", "additional_text": "Voltaic Staff\n1. 14% increased Cast Speed\n2. +1 to Level", "level_interval": [2, 100]},
                 {"inventory_id": "Flask1", "slot_x": 1, "additional_text": "Greater Mana Flask"}, {"inventory_id": "Charm1", "slot_x": 2, "additional_text": "Stone Charm"},
                 {"inventory_id": "Belt1", "unique_name": "Headhunter"}, {"inventory_id": "Helm1", "additional_text": "Take any helmet\nwith a lot of life"},
                 {"inventory_id": "Ring1"}, {"inventory_id": "Something9", "additional_text": "New"}]
        self.assertEqual(build_file.gear({"inventory_slots": slots}), [
            {"slot": "Weapon", "item": "Voltaic Staff", "values": ["14% increased Cast Speed", "+1 to Level"], "levels": [2, 100]},
            {"slot": "Mana Flask", "item": "Greater Mana Flask", "values": []}, {"slot": "Charm 3", "item": "Stone Charm", "values": []},
            {"slot": "Belt", "unique": True, "item": "Headhunter", "values": []}, {"slot": "Helmet", "item": "", "values": ["Take any helmet", "with a lot of life"]},
            {"slot": "Something9", "item": "New", "values": []}])


class Import(Case):
    ALL = ["tree", "skills", "gear"]

    def file(self, name, *ids, **kw):
        return {"name": f"{name}.build", "text": build(**{"name": name, "passives": nodes(*ids), "skills": ["x/SkillGemEntangle"],
                                                         "inventory_slots": [{"inventory_id": "Belt1", "unique_name": name}], **kw})}

    def stored(self):
        return [server.read_json(f, None) for f in (server.C.tree, server.C.guide_gems, server.C.guide_gear)]

    def test_check_changes_nothing(self):
        r = server.check_build_files([self.file("Act 1", 2, 3), self.file("Whole build", 2), self.file("Another one", 2)])
        self.assertEqual([b["keys"] for b in r["builds"]], [["1"], ["final"], ["new"]])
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

    def test_only_some_parts(self):
        server.import_build_files([self.file("Act 1", 2)], ["skills"])
        self.assertEqual([x is None for x in self.stored()], [True, False, True])

    def test_own_target_only_has_a_tree(self):
        server.import_build_files([{**self.file("Budget", 2), "target": "new"}], self.ALL)
        t, gems, gear = self.stored()
        self.assertEqual([(z["name"], list(z["nodes"])) for z in t["targets"].values()], [("Budget", ["2"])])
        self.assertEqual((gems, gear), (None, None))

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
        self.assertEqual(server.check_build_files([{"id": f[0]["id"]}])["builds"][0]["keys"], ["3"])
        with self.assertRaises(RuntimeError):
            server.check_build_files([{"id": "../../character.json"}])


if __name__ == "__main__":
    unittest.main()
