"""Quests: all permanent rewards, the ones you can choose from with the advice of the guide, and the list of every quest. The pages are made up."""
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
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

    def test_what_you_only_ticked_off_is_the_one_of_your_guide(self):
        """Path of Building 2 was not told which one, so its values did not match and there were no numbers. And another guide changed what you had taken."""
        ticked = rewards(GUIDE, [{**q, "done": q["id"] in ("tawhoa", "tasalio")} for q in rewards(GUIDE).values()])
        self.assertEqual([(ticked[i].get("pick"), ticked[i].get("attributes")) for i in ("tawhoa", "tasalio", "venom-draught")], [("dex", {"dex": 5}), (None, None), (None, None)])
        self.assertEqual(server.pob_calc.rewards(list(ticked.values()))[1], [(server.pob_calc.QUESTS["tawhoa"], server.pob_calc.CHOSEN["dex"])])
        for other in ("", "Take Kaom's Lesson.", GUIDE.replace("+5 to Dexterity", "+5% to Lightning Resistance")):
            self.assertEqual(rewards(other, list(ticked.values()))["tawhoa"]["reward"], "+5 Dexterity")

    def test_a_reward_that_becomes_known_later(self):
        """The values of the character panel have it already. It counted once more as soon as a guide or you named it."""
        char = {"level": 50, "act": 5, "quests": campaign.apply_choices([{**q, "done": q["act"] < 5} for q in rewards().values()])[0]}
        server.sync_values(char, {}, {"level": 50, "life": 1000, "es": 0, "mana": 500, "spirit": 100, "str": 40, "dex": 50, "int": 60, "resi_uncapped": {"cold": 40}})
        c, now = poeitem.calculate({}, char), lambda: poeitem.calculate({}, char)
        self.assertEqual((c["attributes"], c["resi"]["cold"]["uncapped"], c["life_estimated"]), ({"str": 40, "dex": 50, "int": 60}, 40, 1000))
        char["quests"] = campaign.apply_choices(char["quests"], GUIDE)[0]  # Tawhoa: Dexterity
        for quest, pick in (("ngamahu", "str"), ("tasalio", "cold")):
            next(q for q in char["quests"] if q["id"] == quest).update(pick=pick)
        char["quests"] = campaign.apply_choices(char["quests"], GUIDE)[0]
        self.assertEqual([q["reward"] for q in char["quests"] if q["id"] in ("ngamahu", "tasalio", "tawhoa")], ["+5 Dexterity", "+5% Cold", "+5 Strength"])
        self.assertEqual([now()[k] for k in ("attributes", "resi", "life_estimated", "mana_estimated")], [c[k] for k in ("attributes", "resi", "life_estimated", "mana_estimated")])
        server.sync_values(char, {}, {"level": 50, "life": 1000, "es": 0, "mana": 500, "spirit": 100, "str": 40, "dex": 50, "int": 60, "resi_uncapped": {"cold": 40}})
        self.assertEqual([now()[k] for k in ("attributes", "resi", "life_estimated")], [c[k] for k in ("attributes", "resi", "life_estimated")], "entered once more")
        next(q for q in char["quests"] if q["id"] == "tasalio").update(pick="int")  # now it is known what the values had
        char["quests"] = campaign.apply_choices(char["quests"], GUIDE)[0]
        self.assertEqual((now()["attributes"]["int"], now()["resi"]["cold"]["uncapped"]), (65, 35))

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

    def test_a_guide_that_names_the_quest(self):
        """“Tribal Vengeance” stood next to “Ignagduk, the Bog Witch”, with the same 30 Spirit."""
        listed = [{"act": q["act"], "area": "Somewhere else", "quest": name, "reward": q["reward"]} for q in campaign.REWARDS if q.get("area") for name in (q["name"].split(" (")[0], q.get("quest")) if name]
        new, changed = campaign.merge_quests(list(rewards().values()), listed)
        self.assertEqual((new, changed), (list(rewards().values()), False))
        guide = GUIDE.replace("Venom Draught", "The Slithering Dead").replace("How it Plays", "Whakapanu Island — Great White One\n30% increased Global Armour, Evasion and Energy Shield\nHalls of the Dead — Tribal Medicine\nKaom's Lesson\nHow it Plays")
        self.assertEqual([rewards(guide)[i]["guide"] for i in ("venom-draught", "great-white-one")], ["stone", rewards(GUIDE.replace("Tawhoa's Test\n+5 to Dexterity", "Great White One\n30% increased Global Armour, Evasion and Energy Shield"))["great-white-one"]["guide"]])

    def test_the_second_entry_of_an_earlier_version(self):
        """It goes, its tick and its reward stay."""
        second = lambda i, name, act, reward, **more: {"id": i, "act": act, "name": f"{name} (Somewhere)", "area": "Somewhere", "reward": reward, "done": True, "from_guide": True, **more}  # noqa: E731
        old = [*rewards(GUIDE).values(), second("tribal-vengeance", "Tribal Vengeance", 3, "+30 Spirit", done_at="2026-12-01 10:00:00"), second("the-slithering-dead", "The Slithering Dead", 3, "25% increased Mana Regeneration Rate"),
               second("dark-mists", "Dark Mists", 3, "another act")]
        new, changed = campaign.apply_choices(old, GUIDE)
        q = {x["id"]: x for x in new}
        self.assertEqual((changed, campaign.apply_choices(new, GUIDE)), (True, (new, False)))
        self.assertEqual((len(new), "tribal-vengeance" in q, "the-slithering-dead" in q, "dark-mists" in q), (len(campaign.REWARDS) + 1, False, False, True))
        self.assertEqual((q["ignagduk"]["done"], q["ignagduk"]["done_at"], q["ignagduk"]["spirit"], q["venom-draught"]["done"]), (True, "2026-12-01 10:00:00", 30, True))
        self.assertIn("Mana Regeneration", q["venom-draught"]["reward"])

    def test_every_choice_can_be_told_apart(self):
        for q in campaign.REWARDS:
            for c in q.get("choices", []):
                self.assertEqual(campaign._fitting(q["choices"], c["reward"]), c["key"], q["id"])


def page(names, gold="Gold", act="Act", missing=(), ids=True):
    """Made up in the structure of the source: first the table with all rewards, then the cards."""
    link = lambda a, text, kind="Quest": f'<a class="{kind}" href="{a}">{text}</a>'  # noqa: E731
    item = lambda a: link(a, names.get(a, a.replace("_", " ")), "Item") + "(iLv5)"  # noqa: E731
    picture = lambda kind, name: f'<img alt="reward{kind}" data-bs-title="{names.get(name, name)}&lt;br&gt;This quest will reward you.">'  # noqa: E731
    number = lambda x: f'<div class="property">Id: <span class="colourDefault">{x}</span></div>' if ids else ""  # noqa: E731
    table = [("Pick_One", 1, ["Red_Ring", "Blue_Ring", "Big_Gem"]), ("Plain", 2, ["Big_Gem"]), ("Bog", 3, ["Red_Ring", "Blue_Ring"]), ("Smith", 4, ["Ore"])] + [(f"T{n}", 5, ["Big_Gem"]) for n in range(30)]
    cards = [("Pick_One", "Optional", 1, "100 Gold, " + item("Red_Ring") + " , " + item("Big_Gem"), "<br>Find, the ring."), ("Plain", "Normal", 2, item("Big_Gem"), "Go."),
             ("Master", "MasterMission", 1, "", ""), ("Pick_One", "Optional", 2, "", "Complete {0}."),
             ("Bog", "Normal", 3, item("Red_Ring") + '</div><div class="property">' + picture("flasks", "Flask") + picture("spiritdraught", "Skull"), ""),
             ("Smith", "Normal", 4, link("Ore", names.get("Ore", "Ore"), "Item") + ' x30</div><div class="property">' + picture("craftingbench", "Anvil Unlock"), "")] + [
             (f"T{n}", "Normal", 5, item("Big_Gem"), "") for n in range(70)] + [
             ("Tower", "Normal", "Map", item("Red_Ring") + " , " + item("Blue_Ring"), "Look at a tower."), ("Foe", "Normal", "Map", "", "Defeat a boss."), ("Omens", "Optional", 7, "", "")]
    return ('<div id="QuestRewards" class="tab-pane fade"><table>' + "".join(f"<tr><td>{link(a, names.get(a, a))}<div>{act} {n}</div></td><td>{', '.join(map(item, i))}</td></tr>" for a, n, i in table if a not in missing) +
            '</table></div><div id="Anything" class="tab-pane fade"><div class="row">' + f'<img src="x/rewardgold.webp" data-bs-title="{gold}&lt;br&gt;Money">' +
            "".join(f'<div class="col">{link(a, "<img>")}{link(a, names.get(a, a))}<div class="property">{k}</div>{number("League7")}<div class="property">{n if n == "Map" else f"{act} {n}"}</div>' +
                    (f'<div class="property">Reward: {r}</div>' if r else "") + f'<div class="implicitMod">{t}</div></div>' for a, k, n, r, t in cards if a not in missing) +
            f'<div class="col">{link("End", "End")}<div class="property">Normal</div>{number("A6Beast")}<div class="property">{act} 6</div><div class="property">{picture("book", "Book") * 2}</div></div></div></div><div id="Last" class="tab-pane"></div>')


ENGLISH = page({"Pick_One": "Pick One"})


class InTheApp(unittest.TestCase):
    """What a click in the Campaign tab stores."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()) / "Briarwen"
        shutil.copytree(ROOT / "tests/demo/Briarwen", self.dir)
        self.addCleanup(shutil.rmtree, self.dir.parent, True)
        settings = mock.patch.object(server.ai, "settings_file", lambda: self.dir.parent / "armory-settings.json")
        settings.start()
        self.addCleanup(settings.stop)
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

    PANEL = {"level": 40, "life": 1000, "es": 0, "mana": 500, "spirit": 100, "str": 40, "dex": 50, "int": 60, "resi_uncapped": {"cold": 40}}

    def intelligence(self):
        return server.state()["calculated"]["attributes"]["int"]

    def test_ticked_off_while_the_values_were_entered(self):
        """Then they have the reward, whichever it is. Naming it must not add it."""
        server.write(server.C.guide, "")
        server.change_character({"quests": {"tasalio": True}})
        server.sync_character(self.PANEL)
        for change in ({"picks": {"tasalio": "cold"}}, {"quests": {"tasalio": False}}, {"picks": {"tasalio": "int"}}):  # the wrong one, corrected
            server.change_character(change)
            self.assertEqual(self.intelligence(), 60, change)
        self.assertEqual(self.quest("tasalio")["reward"], "+5 Intelligence")
        server.change_character({"quests": {"tasalio": False}})
        server.sync_character(self.PANEL)
        server.change_character({"picks": {"tasalio": "int"}})
        self.assertEqual(self.intelligence(), 65, "the values were entered without it")

    def test_ticked_off_by_mistake(self):
        """“Tick off everything before Act 5” also takes the quest you have skipped. When you do it later, its reward counts."""
        server.write(server.C.guide, "")
        server.setup_action({"action": "quests_until", "act": 5})
        server.sync_character(self.PANEL)
        server.change_character({"quests": {"tasalio": False}})
        self.assertEqual(self.intelligence(), 60)
        server.change_character({"picks": {"tasalio": "int"}})
        self.assertEqual(self.intelligence(), 65)
        self.assertIn("ngamahu", server.read_char()["sync"]["unknown_rewards"])

    def test_a_profile_of_an_older_version(self):
        """1.15.0 did not keep which rewards were unknown when the values were entered. What you have done since then counts."""
        server.write(server.C.guide, "")
        server.add_quests_from_guide()
        for done_at, there in ((None, 60), ("2026-12-01 10:00:00", 60), ("2026-12-03 10:00:00", 65)):
            server.change_character({"quests": {"tasalio": False}})
            server.change_character({"quests": {"tasalio": True}})
            char = server.read_char()
            next(q for q in char["quests"] if q["id"] == "tasalio")["done_at"] = done_at
            server.sync_values(char, server.read_gear()[0], self.PANEL)
            char["sync"] = {**{k: v for k, v in char["sync"].items() if k != "unknown_rewards"}, "time": "2026-12-02 10:00:00"}
            server.write_json(server.C.character, char)
            server.add_quests_from_guide()
            self.assertEqual(self.intelligence(), 60)
            server.change_character({"picks": {"tasalio": "int"}})
            self.assertEqual(self.intelligence(), there, done_at)

    def test_a_reward_an_older_version_has_named_later(self):
        """The calculator of 1.15.0 did keep how you were when you entered your values: without a name for this reward. You have named it later, or your guide has."""
        named = GUIDE.replace("How it Plays", "Whakapanu Island — Tasalio's Test\n+5 to Intelligence\nHow it Plays")
        cases = (("2026-12-02 10:00:00", None, 60), ("2026-12-02 10:00:00", "int", 65), ("2026-12-01 10:00:00", None, 65))
        for guide, (time_, pick, there) in [(g, c) for g in ("", named) for c in cases]:
            server.write(server.C.guide, "")
            server.change_character({"quests": {"tasalio": False}})
            char = server.read_char()
            server.sync_values(char, server.read_gear()[0], self.PANEL)
            char["sync"] = {**{k: v for k, v in char["sync"].items() if k != "unknown_rewards"}, "time": "2026-12-02 10:00:00"}
            char["quests"] = [{**q, "done": True, "done_at": "2026-12-01 09:00:00", "pick": "int"} if q["id"] == "tasalio" else q for q in char["quests"]]
            server.write_json(server.C.character, char)
            server.write_json(server.C.at_sync, {"time": time_, "character": {"quests": [{"id": "tasalio", "pick": pick, "done": True}]}, "gear": {}})
            server.write(server.C.guide, guide)
            server.add_quests_from_guide()
            self.assertEqual((self.intelligence(), self.quest("tasalio")["guide"]), (there, "int" if guide else None), (time_, pick))

    def test_attributes_an_older_version_did_not_keep(self):
        """1.15.0 only kept Life and Spirit of the quests you had done when the values were entered. The day of each quest says which attributes are in them."""
        server.write(server.C.guide, "")
        server.add_quests_from_guide()
        cases = ((None, "int", 60), ("2026-12-01 10:00:00", "int", 60), ("2026-12-01 10:00:00", None, 60), ("2026-12-03 10:00:00", "int", 65))
        for done_at, then, there in cases:
            server.change_character({"quests": {"tasalio": False, "ngamahu": False}})
            server.change_character({"picks": {"tasalio": "int", "ngamahu": "str"}})
            char = server.read_char()
            server.sync_values(char, server.read_gear()[0], self.PANEL)
            kept = {k: char["sync"]["quest_at_sync"][k] for k in ("life", "spirit")}
            char["sync"] = {**{k: v for k, v in char["sync"].items() if k != "unknown_rewards"}, "time": "2026-12-02 10:00:00", "quest_at_sync": kept}
            for q in char["quests"]:
                q.update({"done_at": done_at} if q["id"] == "tasalio" else {"done_at": "2026-12-04 10:00:00"} if q["id"] == "ngamahu" else {})
            server.write_json(server.C.character, char)
            server.write_json(server.C.at_sync, {"time": "2026-12-02 10:00:00", "character": {"quests": [{"id": "tasalio", "pick": then, "done": True}]}, "gear": {}})
            server.add_quests_from_guide()
            c = server.state()["calculated"]
            self.assertEqual((c["attributes"]["int"], c["attributes"]["str"], c["life_estimated"]), (there, 45, 1010), (done_at, then))

    def test_the_second_entry_and_the_values_you_have_entered(self):
        """The tick was at “Tribal Vengeance”, which gave nothing. Your values have the Spirit if you entered them later."""
        server.write(server.C.guide, "")
        for done_at, more in (("2026-12-01 10:00:00", 0), (None, 0), ("2026-12-03 10:00:00", 30)):
            server.add_quests_from_guide()
            server.change_character({"quests": {"ignagduk": False}})
            server.sync_character(self.PANEL)
            char, before = server.read_char(), server.state()["calculated"]["spirit_estimated"]
            char["sync"]["time"] = "2026-12-02 10:00:00"
            char["quests"].append({"id": "tribal-vengeance", "act": 3, "name": "Tribal Vengeance (The Azak Bog)", "area": "The Azak Bog", "reward": "+30 Spirit", "done": True, "done_at": done_at, "from_guide": True})
            server.write_json(server.C.character, char)
            server.add_quests_from_guide()
            self.assertTrue(self.quest("ignagduk")["done"])
            self.assertEqual(server.state()["calculated"]["spirit_estimated"] - before, more, done_at)

    def test_everything_before_your_act(self):
        """The button of the setup. It has to settle the rewards as well, before you enter your values."""
        server.write(server.C.guide, GUIDE)
        server.setup_action({"action": "quests_until", "act": 5})
        self.assertEqual([(self.quest(i)["done"], self.quest(i).get("pick")) for i in ("tawhoa", "tasalio")], [(True, "dex"), (True, None)])
        server.sync_character(self.PANEL)
        self.assertEqual([i in server.read_char()["sync"]["unknown_rewards"] for i in ("tawhoa", "tasalio", "ngamahu", "king")], [False, True, True, False])
        self.assertEqual(server.state()["calculated"]["attributes"], {"str": 40, "dex": 50, "int": 60})

    def test_ticking_off(self):
        server.change_character({"quests": {"king": True}})
        self.assertTrue(self.quest("king")["done"] and self.quest("king")["done_at"])
        server.change_character({"picks": {"tasalio": "int"}})
        server.change_character({"quests": {"tasalio": False}})
        self.assertEqual([self.quest("tasalio").get(k) for k in ("done", "pick", "done_at")], [False, None, None])

    def points(self, act, *visited):
        """The game log of somebody who is in this act. → function that puts the points of a quest into it: time, place"""
        log = self.dir / "Client.txt"
        lines = [z for i, name in enumerate(visited) for z in (f'Generating level 9 area "X{i}" with seed 1', f"[SCENE] Set Source [{name}]")]
        log.write_text("".join(f"2026/12/01 09:00:00 {n} cff945b9 [INFO Client 1] {z}\n" for n, z in enumerate(lines)), encoding="utf-8")
        patch = mock.patch.object(server, "GAME_LOG", log)
        patch.start()
        self.addCleanup(patch.stop)
        char = server.read_char()
        quests_ = [{**{k: v for k, v in q.items() if k not in ("done_at", "from_log")}, "done": False} for q in char["quests"]]
        server.write_json(server.C.character, {**{k: v for k, v in char.items() if k not in ("quest_question", "points_back")}, "act": act, "quests": quests_})
        return lambda time_, place: server.quest_from_log(f"2026-12-01 {time_} 000000001000", 2, "", place)

    def ticked(self):
        return [q["id"] for q in server.read_char()["quests"] if q.get("done")]

    def test_two_quests_in_an_hour(self):
        """The first one was ticked off by the app. It took that for a tick of yours and said nothing about the points of the second one."""
        got = self.points(1, "Hunting Grounds", "Ogham Farmlands", "Clearfell Encampment")
        with mock.patch.object(server, "now", lambda: "2026-12-01 10:00:02"):
            got("10:00:00", "Hunting Grounds")
            self.assertEqual(self.ticked(), ["the-crowbell"])
            got("10:30:00", "Clearfell Encampment")
        self.assertEqual(self.ticked(), ["the-crowbell", "una-s-hut"])

    def test_a_tick_of_your_own_explains_the_points_of_one_quest(self):
        got = self.points(2, "Keth", "Deshar", "The Ardura Caravan")
        with mock.patch.object(server, "now", lambda: "2026-12-01 10:00:00"):
            server.change_character({"quests": {"kabala-constrictor-queen": True, "una-s-hut": True}})  # one of an older act has nothing to do with it
            got("10:05:00", "The Ardura Caravan")
            self.assertEqual(self.ticked(), ["una-s-hut", "kabala-constrictor-queen"], "you were faster")
            got("10:10:00", "The Ardura Caravan")
        self.assertEqual(self.ticked(), ["una-s-hut", "kabala-constrictor-queen", "final-letter"])

    def test_your_answer_is_no_tick_of_your_own(self):
        got = self.points(1, "Hunting Grounds", "Ogham Farmlands", "Clearfell Encampment")
        with mock.patch.object(server, "now", lambda: "2026-12-01 10:00:02"):
            got("10:00:00", "Clearfell Encampment")
            self.assertEqual((self.ticked(), server.read_char()["quest_question"]["ids"]), ([], ["the-crowbell", "una-s-hut"]))
            server.change_character({"quests": {"una-s-hut": True}})
            got("10:20:00", "Clearfell Encampment")
        self.assertEqual(self.ticked(), ["the-crowbell", "una-s-hut"])

    def test_points_in_the_town_of_an_older_act(self):
        """You go back for a reward, or the app was closed and you are further by now. It looked among the quests of your act and ticked off the wrong one."""
        got = self.points(3, "Deshar", "The Ardura Caravan", "Ziggurat Encampment", "Jungle Ruins")
        got("10:00:00", "The Ardura Caravan")
        self.assertEqual(self.ticked(), ["final-letter"])
        got("13:00:00", "Ziggurat Encampment")
        self.assertEqual(self.ticked(), ["final-letter", "mighty-silverfist"])

    def possible(self):
        """The quests the app asks about, for each reward that is open."""
        return [x["ids"] for q in [server.read_char().get("quest_question")] if q for x in (q, *q.get("more", []))]

    def test_the_question_stays_until_it_is_answered(self):
        """It went away as soon as you ticked off or unticked anything in the list."""
        self.points(1, "Hunting Grounds", "Ogham Farmlands", "Clearfell Encampment")("10:00:00", "Clearfell Encampment")
        for id_, there, asked in (("king", True, 1), ("final-letter", True, 1), ("final-letter", False, 1), ("una-s-hut", False, 1), ("una-s-hut", True, 0), ("una-s-hut", False, 0)):
            server.change_character({"quests": {id_: there}})
            self.assertEqual(self.possible(), [["the-crowbell", "una-s-hut"]] * asked, id_)

    def test_a_quest_of_another_act_is_no_answer(self):
        """The points of act 1 were gone then, and the next ones in act 2 ticked off a quest that was not done."""
        got = self.points(1, "Hunting Grounds", "Ogham Farmlands", "Clearfell Encampment", "Keth", "Deshar", "The Ardura Caravan")
        got("10:00:00", "Clearfell Encampment")
        with mock.patch.object(server, "now", lambda: "2026-12-01 11:00:00"):
            server.change_character({"quests": {"kabala-constrictor-queen": True}, "act": 2})
            got("11:05:00", "The Ardura Caravan")
        self.assertEqual((self.ticked(), self.possible()), (["kabala-constrictor-queen"], [["the-crowbell", "una-s-hut"]]))

    def test_two_rewards_before_your_answer(self):
        """The second one took the place of the first, and two points were never entered."""
        got = self.points(1, "Hunting Grounds", "Ogham Farmlands", "Clearfell Encampment")
        with mock.patch.dict(server.STATUS, {"note": None}):
            got("10:00:00", "Clearfell Encampment")
            got("10:00:04", "Clearfell Encampment")
            self.assertEqual((self.ticked(), self.possible()), (["the-crowbell", "una-s-hut"], []), "as many as there are quests")
            self.assertEqual([server.STATUS["note"][k] for k in ("title", "text")], ["Quest rewards", "Ticked off: you got 4 passive points."])

    def test_one_question_after_the_other(self):
        here = ["captain-hartlin", "yama-the-white", "trial-of-the-ancestors"]
        for answer, ticked, asked in ((here[1], [here[1]], [[here[0], here[2]]]), (None, [], [here])):
            got = self.points(4, "Journey's End", "Halls of the Dead", "Trial of the Ancestors", "Kingsmarch")
            got("10:00:00", "Kingsmarch")
            got("10:20:00", "Kingsmarch")
            self.assertEqual((self.ticked(), self.possible()), ([], [here, here]))
            with mock.patch.dict(server.STATUS, {"note": None}):
                if answer:
                    server.change_character({"quests": {answer: True}})
                else:
                    self.none_of_them()
                self.assertEqual((self.ticked(), self.possible()), (ticked, asked))
                server.change_character({"quests": {asked[0][0]: True}})
                self.assertEqual((len(self.ticked()), self.possible()), (len(ticked) + 1, []))

    def test_a_question_that_is_already_there(self):
        """From 1.15.0, or from the time before you had been to the other areas."""
        got = self.points(1, "Hunting Grounds", "Clearfell Encampment")
        server.write_json(server.C.character, {**server.read_char(), "quest_question": {"time": "2026-12-01 09:30:00", "points": 2, "ids": ["the-crowbell", "una-s-hut", "blackjaw"]}})  # 1.15.0
        got("10:00:00", "Clearfell Encampment")
        self.assertEqual((self.ticked(), self.possible()), (["the-crowbell"], [["una-s-hut", "blackjaw"]]))

    def none_of_them(self):
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        with mock.patch.dict(server.STATUS, port=web.server_address[1]):
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{web.server_address[1]}/api/quests/log", b'{"none": true}', {"X-Token": server.TOKEN})).read()
        web.shutdown()
        web.server_close()

    def test_quests_of_the_past_explain_no_points(self):
        """You tick them off in the setup or read in an export code, and within the hour you get the next reward."""
        def setup():
            server.change_character({"quests": {"kabala-constrictor-queen": True}, "earlier": True})

        def button():
            server.setup_action({"action": "quests_until", "act": 3})
            server.change_character({"quests": {"final-letter": False}})
        for tick in (setup, button):
            got = self.points(2, "Keth", "Deshar", "The Ardura Caravan")
            with mock.patch.object(server, "now", lambda: "2026-12-01 10:00:00"):
                tick()
                got("10:40:00", "The Ardura Caravan")
            self.assertEqual([self.quest(k)["done"] for k in ("kabala-constrictor-queen", "final-letter")], [True, True], tick.__name__)
        self.assertIn("quests: { [q.dataset.quest]: q.checked }, earlier: true", (ROOT / "_app/static/setup.js").read_text(encoding="utf-8"))

    def test_a_corrected_answer(self):
        """The right quest, ticked off instead of the wrong one, was taken for a tick before the next points."""
        for corrected, ticked in (({"una-s-hut": False, "the-crowbell": True}, ["the-crowbell"]), ({"una-s-hut": False}, []), ({}, ["una-s-hut"])):
            got = self.points(1, "Hunting Grounds", "Ogham Farmlands", "Clearfell Encampment")
            with mock.patch.object(server, "now", lambda: "2026-12-01 10:02:00"):
                got("10:00:00", "Clearfell Encampment")
                server.change_character({"quests": {"una-s-hut": True}})
                for id_, there in corrected.items():
                    server.change_character({"quests": {id_: there}})
                if not corrected:  # unticked by mistake
                    server.change_character({"quests": {"una-s-hut": False}})
                    server.change_character({"quests": {"una-s-hut": True}})
                self.assertEqual(self.ticked(), ticked)
                got("10:30:00", "Clearfell Encampment")
            self.assertEqual((self.ticked(), self.possible()), ((["the-crowbell", "una-s-hut"], []) if ticked else ([], [["the-crowbell", "una-s-hut"]])), corrected)

    def test_a_tick_of_your_own_only_counts_for_an_hour(self):
        for minutes, ticked in (("05", ["kabala-constrictor-queen"]), ("59", ["kabala-constrictor-queen"]), (None, ["kabala-constrictor-queen", "final-letter"])):
            got = self.points(2, "Keth", "Deshar", "The Ardura Caravan")
            with mock.patch.object(server, "now", lambda: "2026-12-01 10:00:00"):
                server.change_character({"quests": {"kabala-constrictor-queen": True}})
                got(f"10:{minutes}:00" if minutes else "11:00:01", "The Ardura Caravan")
            self.assertEqual(self.ticked(), ticked, minutes)

    def test_ticked_off_again_later(self):
        """What the log said before you took the tick away says nothing about the next points."""
        got = self.points(2, "Keth", "Deshar", "The Ardura Caravan")
        clock = mock.patch.object(server, "now", lambda: self.time)
        clock.start()
        self.addCleanup(clock.stop)
        self.time = "2026-12-01 10:00:00"
        got("10:00:00", "Keth")
        server.change_character({"quests": {"kabala-constrictor-queen": False}})
        self.time = "2026-12-01 12:00:00"
        server.change_character({"quests": {"kabala-constrictor-queen": True}})
        got("12:10:00", "The Ardura Caravan")
        self.assertEqual(self.ticked(), ["kabala-constrictor-queen"], "you were faster this time")

    def test_the_endgame_is_not_act_7(self):
        """The campaign has six acts. The message, the history and the text for the AI said “Act 7”, and for the resistances also “Act 8”."""
        with mock.patch.dict(server.STATUS, {"note": None}):
            for act, area, name in ((5, "All That Remains", "Act 6"), (6, "The Ziggurat Refuge", "Endgame")):
                server.write_json(server.C.character, {**server.read_char(), "act": act})
                server.area_entered(area, True)
                self.assertEqual((server.read_char()["act"], server.STATUS["note"]["title"]), (act + 1, name))
                about = server.char_text(server.state())
                self.assertEqual(about.count("in the endgame"), 1 if act == 5 else 2)
                self.assertNotRegex(about, "Act [78]")
        self.assertIn("Reached the endgame (from the game log: The Ziggurat Refuge)", server.C.history.read_text(encoding="utf-8"))


class AllQuests(unittest.TestCase):
    def test_reading(self):
        q = {x["id"]: x for x in quests.read(ENGLISH)}
        one = q["pick-one-1"]
        self.assertEqual((one["kind"], one["act"], one["text"]), ("side", 1, "Find, the ring."))
        self.assertEqual([[a for a, _ in g] for g in one["rewards"]], [["100 Gold"], ["Red Ring", "Blue Ring"], ["Big Gem"]])
        self.assertEqual((q["pick-one-2"]["rewards"], q["pick-one-2"]["text"]), ([], ""))
        self.assertNotIn("master-1", q)
        self.assertEqual(quests.read(ENGLISH), quests.read(page({"Pick_One": "Pick One"}, ids=False)), "poe2db.tw put an “Id” into every card. Quests moved to other acts, and “Act 1” was their reward")

    def test_the_endgame(self):
        """Its quests have no act. Only three were in the list, because the website calls them “Act 7”."""
        for own in (None, page({"Tower": "Turm", "Red_Ring": "Roter Ring", "Blue_Ring": "Ring, blau"}, act="Akt")):
            found = [(q["id"], q["name"], q["rewards"]) for q in quests.read(ENGLISH, own) if q["act"] > 6]
            self.assertEqual(found, [("tower-7", "Turm" if own else "Tower", [[["Red Ring", "Roter Ring" if own else "Red Ring"]], [["Blue Ring", "Ring, blau" if own else "Blue Ring"]]]), ("omens-7", "Omens", [])])

    def test_what_was_ticked_off_in_the_wrong_act(self):
        q = [{"id": x} for x in ("tidal-omens-4", "pick-one-1", "pick-one-2", "bog-3")]
        self.assertEqual(quests.ticked(["bog-3", "tidal-omens-7", "pick-one-9", "gone-2"], q), ["bog-3", "tidal-omens-4", "pick-one-9", "gone-2"], "nothing gets lost")
        self.assertEqual(quests.ticked(["tidal-omens-7"], []), ["tidal-omens-7"])

    def test_what_only_a_picture_names(self):
        """Two bosses give Spirit, and the list only had their charms. The books with passive points and the workbenches were missing as well."""
        german = page({"Red_Ring": "Roter Ring", "Blue_Ring": "Ring, blau", "Ore": "Erz", "Skull": "Sch&auml;del", "Anvil Unlock": "Amboss", "Book": "Buch"}, act="Akt")
        q, own = ({x["id"]: x["rewards"] for x in quests.read(ENGLISH, z)} for z in (None, german))
        for id_, want, local in (("bog-3", [["Skull"], ["Red Ring", "Blue Ring"]], [["Schädel"], ["Roter Ring", "Ring, blau"]]), ("smith-4", [["Anvil Unlock"], ["Ore x30"]], [["Amboss"], ["Erz x30"]]),
                                 ("end-6", [["Book"], ["Book"]], [["Buch"], ["Buch"]])):
            self.assertEqual(([[a for a, _ in g] for g in q[id_]], [[b for _, b in g] for g in own[id_]]), (want, local))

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
        """The first time somebody has to wait. Later the stored list is there at once: in 14 days the tab waited once more, up to 20 seconds for each page."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gamedata, "DIR", Path(folder)), mock.patch.dict(quests._FAILED, clear=True):
            asked, go_on = [], threading.Event()
            source = lambda url: asked.append(url) or ENGLISH  # noqa: E731
            listed = lambda *a, **k: quests.load(*a, **k)["quests"]  # noqa: E731

            def broken(url):
                asked.append(url)
                go_on.wait(10)
                raise OSError("no connection")

            def done():
                until = time.monotonic() + 10
                while quests._RENEWING and time.monotonic() < until:
                    time.sleep(.01)
            self.assertEqual(listed("de", offline=True, source=source), [])
            first = listed("de", source=source)
            self.assertEqual((len(asked), listed("de", source=source) == first, len(asked)), (2, True, 2))
            for old in ({"format": 2}, {"time": "2020-01-01 10:00:00"}):  # until 1.15.0 many rewards were missing
                with self.subTest(old):
                    asked.clear()
                    go_on.clear()
                    quests._FAILED.clear()
                    stored = {**gamedata._read("quests-de.json", {}), **old}
                    gamedata._write("quests-de.json", stored)
                    self.assertEqual((listed("de", offline=True, source=source), asked), (first, []))
                    for _ in range(3):
                        found = quests.load("de", source=broken)
                        self.assertEqual((found["quests"], found["renewing"], found["failed"]), (first, True, None), "it does not wait")
                    go_on.set()
                    done()
                    found = quests.load("de", source=source)
                    self.assertEqual((found["quests"], found["time"], found["renewing"], found["failed"]["error"], len(asked)), (first, stored["time"], False, "The app cannot reach poe2db.tw. Is there an internet connection?", 1), "better than none, and not again at once")
                    quests._FAILED["de"]["time"] = "2020-01-01 10:00:00"
                    self.assertTrue(quests.load("de", source=source)["renewing"], "after six hours")
                    done()
                    found = quests.load("de", source=source)
                    self.assertEqual((found["quests"], found["renewing"], found["failed"], found["time"] > "2026", len(asked)), (first, False, None, True, 3))
            self.assertEqual(listed("fr", source=broken), [])

    def test_the_picture_of_a_quest(self):
        """Blackjaw showed the “Burning Heart”, another quest item. poe2db.tw names “The Flame Core” for this quest."""
        self.assertEqual(campaign.quest_images([{"id": "a", "name": "Blackjaw (Jiquani's Machinarium)", "reward": "+10% to Fire Resistance"}, {"id": "b", "name": "Any", "reward": "2 Passive Skill Points"}]), {"a": "The Flame Core", "b": campaign.BOOK})


class Compared(unittest.TestCase):
    """The rewards of the app against the list of poe2db.tw. The page is made up, with the same structure."""

    def compare(self, quests_: list[dict], *cards: tuple) -> list[str]:
        cards = (*cards, *(("Filler", "Somewhere", "1% increased Rarity") for _ in range(15)))
        page = '<div id="QuestChoicePassive" class="tab-pane fade"><div class="row">' + "".join(
            f'<div class="col"><div><a class="PassiveSkills" href="x">{name}</a></div>' + "".join(f'<div class="implicitMod"><span class="mod-value">{z}</span></div>' for z in lines) + f'<div class="text-secondary">Find it in {place}</div></div>'
            for name, place, *lines in cards) + '</div><div id="QuestItem" class="tab-pane fade"></div>'
        with mock.patch.object(server, "_facts_page", lambda name: page), mock.patch.object(server, "_quests_to_check", lambda: quests_):
            return server.facts_quests()

    def test_quests_with_another_area_or_none(self):
        """The settings said that the rewards match, but nobody had compared the Goddess of Justice and the Boons."""
        goddess = {"name": "Goddess of Justice (Abandoned Prison)", "area": "Abandoned Prison", "reward": "30% increased Life Recovery from Flasks or 30% increased Mana Recovery from Flasks"}
        boon = {"name": "Medved's Boon (Grand Expedition)", "area": None, "reward": "5% increased maximum Life, 5% increased maximum Mana"}
        cards = lambda life, mana, boon_: [("Goddess of Justice", "Solitary Confinement"), ("Goddess of Justice", "Solitary Confinement", f"{life}% increased Life Recovery from Flasks"),  # noqa: E731
                                           ("Goddess of Justice", "Solitary Confinement", f"{mana}% increased Mana Recovery from Flasks"), ("Medved's Boon", "Remnants", "5% increased maximum Life", f"{boon_}% increased maximum Mana")]
        self.assertEqual(self.compare([goddess, boon], *cards(30, 30, 5)), [])
        self.assertEqual(self.compare([goddess, boon], *cards(30, 25, 8)), [
            "Goddess of Justice (Abandoned Prison): app “30% increased Mana Recovery from Flasks”, according to the data you get 25% increased Mana Recovery from Flasks there",
            "Medved's Boon (Grand Expedition): app “5% increased maximum Mana”, according to the data you get 8% increased maximum Mana there"])
        self.assertEqual(self.compare([{**boon, "reward": "Grants a Passive Skill Point"}, {"name": "Unknown", "area": "Nowhere", "reward": "+5 Spirit"}], *cards(30, 30, 5)), [], "points are not in the list")

    def test_every_choice_is_compared(self):
        tawhoa = {"name": "Tawhoa's Test (Halls of the Dead)", "area": "Halls of the Dead", "reward": "+5% Lightning or +5 Dexterity"}
        cards = lambda a, b: [("Tattoo", "the Halls of the Dead", f"+{a}% to Lightning Resistance"), ("Tattoo", "the Halls of the Dead", f"+{b} to Dexterity")]  # noqa: E731
        self.assertEqual((self.compare([tawhoa], *cards(5, 5)), len(self.compare([tawhoa], *cards(5, 10))), len(self.compare([tawhoa], *cards(6, 10)))), ([], 1, 2))
        old = [{"name": "Beira of the Rotten Pack (Clearfell)", "area": "Clearfell", "reward": "+10 % Kälte"}, {"name": "Candlemass (Ogham Manor)", "area": "Ogham Manor", "reward": "+20 Leben"}]
        self.assertEqual(self.compare(old, ("Head", "Clearfell", "+10% to Cold Resistance"), ("Essence", "Ogham Manor", "+20 to maximum Life")), [], "a profile from the time before December 2026")
        self.assertEqual(len(self.compare(old, ("Head", "Clearfell", "+15% to Cold Resistance"), ("Essence", "Ogham Manor", "+25 to maximum Life"))), 2)


if __name__ == "__main__":
    unittest.main()
