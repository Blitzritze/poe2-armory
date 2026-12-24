"""Quests: all permanent rewards, the ones you can choose from with the advice of the guide, and the list of every quest. The pages are made up."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import campaign  # noqa: E402
import gamedata  # noqa: E402
import poeitem  # noqa: E402
import quests  # noqa: E402
import server  # noqa: E402

GUIDE = """Some guide
Quest Rewards
Act 2
Valley of the Titans — Medallion
30% increased Charm Effect Duration
+1 Charm Slot
Act 3
The Venom Crypts — Venom Draught
25% increased Stun Threshold
Act 4
Halls of the Dead — Tawhoa's Test
+5 to Dexterity
How it Plays
Run around.
"""


def rewards(guide="", existing=None):
    return {q["id"]: q for q in campaign.apply_choices(existing or [], guide)[0]}


class Choices(unittest.TestCase):
    def test_what_the_guide_takes(self):
        q = rewards(GUIDE)
        self.assertEqual([q[i]["guide"] for i in ("medallion", "venom-draught", "tawhoa", "tasalio")], ["duration", "stone", "dex", None])
        self.assertEqual((q["tawhoa"]["reward"], q["tawhoa"]["attributes"], "resi" in q["tawhoa"]), ("+5 Dexterity", {"dex": 5}, False))
        self.assertEqual(q["tasalio"]["reward"], "+5% Cold or +5 Intelligence")
        self.assertNotIn("resi", q["tasalio"])

    def test_guides_that_only_name_the_item(self):
        self.assertEqual(rewards("Take Kaom's Lesson from the old man.")["great-white-one"]["guide"], "kaom")
        self.assertIsNone(rewards("Kaom's Lesson or Rakiata's Lesson, both are fine.")["great-white-one"]["guide"])

    def test_what_you_have_taken_counts_more(self):
        q = rewards(GUIDE, [{**rewards(GUIDE)["venom-draught"], "pick": "veil", "done": True}])["venom-draught"]
        self.assertEqual((q["guide"], q["pick"], q["reward"]), ("stone", "veil", "30% increased Elemental Ailment Threshold"))

    def test_old_profiles(self):
        """They only knew one reward, some of them in German. What is done stays as it is."""
        old = [{"id": "tawhoa", "act": 4, "name": "Tawhoa's Test (Halls of the Dead)", "reward": "+5 % Blitz", "resi": {"lightning": 5}, "done": True},
               {"id": "king", "act": 1, "name": "The King in the Mists (Freythorn)", "reward": "+30 Spirit", "spirit": 30, "done": True}]
        new, changed = campaign.apply_choices(old, GUIDE)
        q = {x["id"]: x for x in new}
        self.assertTrue(changed)
        self.assertEqual((q["tawhoa"]["pick"], q["tawhoa"]["resi"], q["king"]), ("lightning", {"lightning": 5}, {**old[1], "area": "Freythorn"}))
        self.assertEqual(len(new), len(campaign.REWARDS))
        self.assertEqual(campaign.apply_choices(new, GUIDE), (new, False), "the second time nothing changes")
        self.assertEqual([x["act"] for x in new], sorted(x["act"] for x in new))

    def test_the_reward_is_calculated(self):
        done = lambda i, key: [{**rewards()[i], "pick": key, "done": True}]  # noqa: E731
        char = {"quests": campaign.apply_choices(done("tawhoa", "dex"))[0], "base_attributes": {"str": 10, "dex": 10, "int": 10}}
        self.assertEqual(poeitem.calculate({}, char)["attributes"], {"str": 10, "dex": 15, "int": 10})
        char["sync"] = {"quest_at_sync": poeitem.quest_bonuses(char)}  # entered from the character panel afterwards: it is part of the base
        self.assertEqual(poeitem.calculate({}, char)["attributes"]["dex"], 10)
        self.assertEqual(poeitem.quest_bonuses({"quests": campaign.apply_choices(done("tawhoa", "lightning"))[0]})["lightning"], 5)

    def test_a_reward_after_the_values_were_entered(self):
        """+5 Strength counted if the quest was done before that, and never if it came later: only Life and Spirit from quests were remembered."""
        char = {"level": 50, "act": 4, "quests": list(rewards().values())}
        panel = {"level": 50, "life": 1000, "es": 0, "mana": 500, "spirit": 100, "str": 40, "dex": 50, "int": 60, "resi_uncapped": {}}
        server.sync_values(char, {}, panel)
        for quest, pick in (("ngamahu", "str"), ("tawhoa", "dex"), ("tasalio", "int")):
            next(q for q in char["quests"] if q["id"] == quest).update(pick=pick, done=True)
        char["quests"] = campaign.apply_choices(char["quests"])[0]
        c = poeitem.calculate({}, char)
        self.assertEqual(c["attributes"], {"str": 45, "dex": 55, "int": 65})
        self.assertEqual((c["life_estimated"], c["mana_estimated"]), (1010, 510), "2 Life for every Strength, 2 Mana for every Intelligence")
        server.sync_values(char, {}, {**panel, "str": 45, "dex": 55, "int": 65, "life": 1010, "mana": 510})  # read again, now they are in the panel
        c = poeitem.calculate({}, char)
        self.assertEqual((c["attributes"], c["life_estimated"], c["mana_estimated"]), ({"str": 45, "dex": 55, "int": 65}, 1010, 510))
        char["sync"]["quest_at_sync"] = {"life": 0, "spirit": 0}  # an older version did not say it
        self.assertEqual(poeitem.calculate({}, char)["attributes"], {"str": 45, "dex": 55, "int": 65})

    def test_what_the_ai_gets(self):
        q = rewards(GUIDE)
        text = lambda i, act=4: server.quest_reward_text(q[i], act)  # noqa: E731
        with mock.patch.object(server.ai, "limit_chars", lambda: 0):
            self.assertEqual(text("tawhoa"), "choose one: +5% Lightning / +5 Dexterity; the guide takes +5 Dexterity")
            self.assertEqual((text("tawhoa", 3), text("tasalio", 3), text("king")), ("+5 Dexterity", "a choice", "+30 Spirit"))  # not your turn yet
        with mock.patch.object(server.ai, "limit_chars", lambda: 40_000):  # a small model on your own PC
            self.assertEqual((text("tawhoa"), text("tasalio")), ("+5 Dexterity", "a choice"))

    def test_changes_of_a_new_version_reach_every_character(self):
        mine = rewards(GUIDE)
        mine = [{**q, "done": q["act"] < 3} for q in mine.values()]
        template = [dict(t) for t in campaign.REWARDS]
        plain = [t for t in template if "choices" not in t and not t["id"].startswith("trial")]
        changed, renamed, gone = plain[0], plain[1], plain[2]
        changed.update(reward="+99 Spirit", spirit=99)
        renamed.update(name="New Name", area="New Area", act=2)
        template = [t for t in template if t is not gone] + [{"id": "seventh", "act": 6, "name": "New Boss", "area": "New Area", "reward": "+5 Life", "life": 5}]
        with mock.patch.object(campaign, "REWARDS", template), mock.patch.object(campaign, "GONE", {gone["id"]}):
            new, different = campaign.apply_choices(mine, GUIDE)
            again = campaign.apply_choices(new, GUIDE)[1]
        q, before = {x["id"]: x for x in new}, {x["id"]: x for x in mine}
        self.assertEqual((different, again), (True, False))
        self.assertEqual((q[changed["id"]]["reward"], q[changed["id"]]["spirit"], q[changed["id"]]["done"]), ("+99 Spirit", 99, before[changed["id"]]["done"]))
        self.assertEqual((q[renamed["id"]]["name"], q[renamed["id"]]["area"], q[renamed["id"]]["act"]), ("New Name", "New Area", 2))
        self.assertNotIn(gone["id"], q)
        self.assertIn("seventh", q)
        self.assertEqual([(i, x["done"], x.get("guide"), x["reward"]) for i, x in before.items() if i not in (changed["id"], gone["id"])],
                         [(i, before[i]["done"], q[i].get("guide"), q[i]["reward"]) for i in before if i not in (changed["id"], gone["id"])])

    def test_what_a_guide_adds_stays(self):
        own = {"id": "own", "act": 2, "name": "From the guide", "area": "Somewhere", "reward": "+1", "done": True, "from_guide": True}
        self.assertIn(own, campaign.apply_choices([own], "")[0])

    def test_every_choice_can_be_told_apart(self):
        for q in campaign.REWARDS:
            for c in q.get("choices", []):
                self.assertEqual(campaign._fitting(q["choices"], c["reward"]), c["key"], q["id"])


def page(names, gold="Gold", act="Act", missing=()):
    """Made up in the structure of the source: first the table with all rewards, then the cards."""
    link = lambda a, text, kind="Quest": f'<a class="{kind}" href="{a}">{text}</a>'  # noqa: E731
    item = lambda a: link(a, names.get(a, a.replace("_", " ")), "Item") + "(iLv5)"  # noqa: E731
    table = [("Pick_One", 1, ["Red_Ring", "Blue_Ring", "Big_Gem"]), ("Plain", 2, ["Big_Gem"])] + [(f"T{n}", 5, ["Big_Gem"]) for n in range(30)]
    cards = [("Pick_One", "Optional", 1, "100 Gold, " + item("Red_Ring") + " , " + item("Big_Gem"), "Find, the ring."), ("Plain", "Normal", 2, item("Big_Gem"), "Go."),
             ("Master", "MasterMission", 1, "", ""), ("Pick_One", "Optional", 2, "", "Complete {0}.")] + [(f"T{n}", "Normal", 5, item("Big_Gem"), "") for n in range(70)]
    return ('<div id="QuestRewards" class="tab-pane fade"><table>' + "".join(f"<tr><td>{link(a, names.get(a, a))}<div>{act} {n}</div></td><td>{', '.join(map(item, i))}</td></tr>" for a, n, i in table if a not in missing) +
            '</table></div><div id="Anything" class="tab-pane fade"><div class="row">' + f'<img src="x/rewardgold.webp" data-bs-title="{gold}&lt;br&gt;Money">' +
            "".join(f'<div class="col">{link(a, "<img>")}{link(a, names.get(a, a))}<div class="property">{k}</div><div class="property">{act} {n}</div>' +
                    (f'<div class="property">Reward: {r}</div>' if r else "") + f'<div class="implicitMod">{t}</div></div>' for a, k, n, r, t in cards if a not in missing) + '</div></div><div id="Last" class="tab-pane"></div>')


ENGLISH = page({"Pick_One": "Pick One"})


class InTheApp(unittest.TestCase):
    """What a click in the Campaign tab stores."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()) / "Briarwen"
        shutil.copytree(ROOT / "tests/demo/Briarwen", self.dir)
        self.addCleanup(shutil.rmtree, self.dir.parent, True)
        self.addCleanup(setattr, server, "C", server.C)
        server.C = server.Paths(self.dir)
        server.change_character({"quests": dict.fromkeys(("tawhoa", "tasalio", "king"), False)})

    def quest(self, id_):
        return next(q for q in server.read_char()["quests"] if q["id"] == id_)

    def test_choosing_a_reward(self):
        """Was not stored from 1.2.0 to 1.5.0."""
        server.change_character({"picks": {"tawhoa": "dex"}})
        self.assertEqual([self.quest("tawhoa").get(k) for k in ("done", "pick", "reward", "attributes")], [True, "dex", "+5 Dexterity", {"dex": 5}])
        server.change_character({"picks": {"tawhoa": "lightning"}})
        self.assertEqual([self.quest("tawhoa").get(k) for k in ("done", "pick", "resi")], [True, "lightning", {"lightning": 5}])
        self.assertFalse(self.quest("tasalio").get("done"))

    def test_ticking_off(self):
        server.change_character({"quests": {"king": True}})
        self.assertTrue(self.quest("king")["done"] and self.quest("king")["done_at"])
        server.change_character({"picks": {"tasalio": "int"}})
        server.change_character({"quests": {"tasalio": False}})
        self.assertEqual([self.quest("tasalio").get(k) for k in ("done", "pick", "done_at")], [False, None, None])


class AllQuests(unittest.TestCase):
    def test_reading(self):
        q = {x["id"]: x for x in quests.read(ENGLISH)}
        one = q["pick-one-1"]
        self.assertEqual((one["kind"], one["act"], one["text"]), ("side", 1, "Find, the ring."))
        self.assertEqual([[a for a, _ in g] for g in one["rewards"]], [["100 Gold"], ["Red Ring", "Blue Ring"], ["Big Gem"]])
        self.assertEqual((q["pick-one-2"]["rewards"], q["pick-one-2"]["text"]), ([], ""))
        self.assertNotIn("master-1", q)

    def test_another_language(self):
        local = page({"Pick_One": "Wähl, was du willst", "Red_Ring": "Roter Ring", "Blue_Ring": "Ring, blau", "Big_Gem": "Große Gemme"}, "Münzen", "Akt", missing=("Plain",))
        q = {x["id"]: x for x in quests.read(ENGLISH, local)}
        self.assertEqual(q["pick-one-1"]["name"], "Wähl, was du willst")
        self.assertEqual([[b for _, b in g] for g in q["pick-one-1"]["rewards"]], [["100 Münzen"], ["Roter Ring", "Ring, blau"], ["Große Gemme"]])
        self.assertEqual(q["plain-2"]["name"], "Plain")  # this page does not have it

    def test_another_structure_is_reported(self):
        with self.assertRaises(ValueError):
            quests.read("<html></html>")

    def test_the_guide_names_some_items(self):
        q = quests.read(ENGLISH)[0]
        marks = lambda guide: [x["guide"] for g in quests.recommended(q, guide)["rewards"] for x in g]  # noqa: E731
        self.assertEqual(marks("wear a red ring"), [False, True, False, False])
        self.assertEqual(marks("a Red Ring and a Blue Ring"), [False] * 4)  # no advice
        self.assertEqual(marks("any Big Gem"), [False] * 4)  # nothing to choose

    def test_loaded_once(self):
        old, gamedata.DIR = gamedata.DIR, Path(tempfile.mkdtemp())
        try:
            asked = []
            source = lambda url: asked.append(url) or ENGLISH  # noqa: E731
            self.assertEqual(quests.load("de", offline=True, source=source), [])
            first = quests.load("de", source=source)
            self.assertEqual((len(asked), quests.load("de", source=source) == first, len(asked)), (2, True, 2))

            def broken(url):
                raise OSError("no connection")
            self.assertEqual(quests.load("fr", source=broken), [])
        finally:
            gamedata.DIR = old


if __name__ == "__main__":
    unittest.main()
