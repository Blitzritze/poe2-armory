"""Which weapon a skill needs: read from its page, compared with the worn ones, and told to the AI. The pages are made up."""
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import gamedata  # noqa: E402
import pob_code  # noqa: E402
import server  # noqa: E402


def page(*needs: str) -> str:
    return ('<div class="requirements">Requires: something of the menu</div><div class="newItemPopup GemPopup">Name' + "".join(f'<div class="requirements">Requires: <span>{x}</span></div>' for x in needs) +
            '<div class="secDescrText">Fires.</div></div><div class="requirements">Requires: Spears</div>')


LEVEL = 'Level (1<span class="ndash">—</span>90)</span>, <span>(4<span>—</span>157) Dex'
PAGES = {"Lightning_Arrow": page(LEVEL, ' <a href="Bows">Bows</a>'), "Leap_Slam": page(LEVEL, "<a>One Hand Maces</a> , <a>Two Hand Maces</a>"), "Contagion": page(LEVEL),
         "Ancestral_Cry": page(LEVEL, "Any Melee Martial Weapon or Unarmed"), "Entangle": page(LEVEL), "Shield_Charge": page(LEVEL, "Armoured Shield"), "Herald_of_Ash": page(LEVEL, "Any Martial Weapon")}


def source(name: str) -> str:
    if name not in PAGES:
        raise urllib.error.HTTPError(name, 404, "Not Found", {}, None)
    return PAGES[name]


class Weapons(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "A")
        self.addCleanup(setattr, server, "C", server.C)
        server.C = server.Paths(self.dir / "A")
        for p in (mock.patch.object(gamedata, "DIR", self.dir / "data"), mock.patch.object(gamedata, "fetch", source), mock.patch.object(server, "dictionary", lambda: None), mock.patch.object(server, "OFFLINE", False),
                  mock.patch.dict(server.STATUS, {"_supports_tried": {}})):
            p.start()
            self.addCleanup(p.stop)
        gems = {"SkillGemLightningArrow": "Lightning Arrow", "SkillGemContagion": "Contagion", "SkillGemIceShot": "Ice Shot", "SkillGemIce": "Ice", "SupportGemRapid": "Rapid Casting I", "SkillGemEntangle": "Entangle"}
        gamedata._write("names.json", {"format": gamedata.NAMES_FORMAT, "time": datetime.now().strftime(gamedata.TIME_FORMAT), "gems": gems, "bases": [], "values": {}})

    def test_reading(self):
        self.assertEqual({k: gamedata.read_weapon(v) for k, v in PAGES.items()},
                         {"Lightning_Arrow": "Bows", "Leap_Slam": "One Hand Maces, Two Hand Maces", "Contagion": "", "Ancestral_Cry": "Any Melee Martial Weapon or Unarmed", "Entangle": "",
                          "Shield_Charge": "Armoured Shield", "Herald_of_Ash": "Any Martial Weapon"})
        for text in ("", "<html>something else</html>", page()):
            self.assertIsNone(gamedata.read_weapon(text), "it does not say, so nothing is claimed")

    def test_loading(self):
        """Entries of an older version have no weapon and are loaded again. A page that has changed does not delete what is known."""
        now = datetime.now().strftime(gamedata.TIME_FORMAT)
        gamedata._write("supports.json", {"Contagion": {"time": now, "tiers": [[1, ["Unleash"]]]}})
        self.assertEqual(gamedata.supports_missing(["Contagion"]), ["Contagion"])
        gamedata.load_supports(["Contagion", "Lightning Arrow", "Nowhere"], pause=0)
        self.assertEqual({n: (e["weapon"], e["tiers"]) for n, e in gamedata.supports().items()}, {"Contagion": ("", [[1, ["Unleash"]]]), "Lightning Arrow": ("Bows", []), "Nowhere": (None, [])})
        self.assertEqual(gamedata.supports_missing(["Contagion", "Lightning Arrow", "Nowhere"]), [])
        gamedata._write("supports.json", {"Lightning Arrow": {"time": "2020-01-01 00:00:00", "tiers": [], "weapon": "Bows"}})
        gamedata.load_supports(["Lightning Arrow"], lambda name: "<html></html>", pause=0)
        self.assertEqual(gamedata.supports()["Lightning Arrow"]["weapon"], "Bows")

    def test_a_skill_from_an_export_code_has_its_tags(self):
        """The code does not say that Entangle is a physical spell, so “+2 to Level of all Physical Spell Skills” did not count, and its card had no tags."""
        tag = '<span class="GemTags"><span class="KeywordPopups" data-hover="?s=LZ4uj%3D">{}</span></span>'
        head = '<span class="GemTags">Menu</span><div class="newItemPopup GemPopup">Entangle ' + tag.format("Spell") + '<div class="property">' + ", ".join(map(tag.format, ("AoE", "Physical"))) + '</div><div class="property">Tier: 1</div>'
        whole = head + f'<div class="requirements">Requires: <span>{LEVEL}</span></div><div class="secDescrText">A fissure. ' + tag.format("Fire") + "</div></div>"
        code, bonus = pob_code.gem_text({"name": "Entangle", "level": 10, "quality": 0}), [(2, "physical spell", None)]
        self.assertEqual((server.gem_data(code)["tags"], server.gem_level_bonus(server.gem_data(code), bonus)), ("", 0))
        gamedata._write("supports.json", {"Entangle": {"time": datetime.now().strftime(gamedata.TIME_FORMAT), "tiers": [[1, ["Unleash"]]], "weapon": ""}})
        gamedata.load_supports(["Entangle"], lambda name: whole, pause=0)
        self.assertEqual((server.gem_data(code)["tags"], server.gem_level_bonus(server.gem_data(code), bonus)), ("Spell, AoE, Physical", 2))
        self.assertEqual(server.gem_data("Item Class: Skill Gems\nRarity: Gem\nEntangle\n--------\nSpell, Fire\nLevel: 3")["tags"], "Spell, Fire", "what the game says counts")
        self.assertEqual(server.gem_data("Item Class: Support Gems\nRarity: Gem\nEntangle")["tags"], "")
        gamedata._write("supports.json", {"Entangle": {**gamedata.supports()["Entangle"], "time": "2020-01-01 00:00:00"}})
        gamedata.load_supports(["Entangle"], lambda name: "<html></html>", pause=0)
        self.assertEqual(gamedata.gem_tags("Entangle"), "Spell, AoE, Physical", "a page that says nothing does not delete them")

    def test_compared_with_the_worn_weapons(self):
        gamedata.load_supports(["Lightning Arrow", "Leap Slam", "Contagion", "Ancestral Cry", "Nowhere"], pause=0)
        need = lambda skill, **worn: server.weapon_needed(skill, {k: {"class": v} for k, v in worn.items()})  # noqa: E731
        self.assertEqual(need("Lightning Arrow", weapon="Staves"), "needs a weapon: Bows (NOT worn)")
        self.assertEqual(need("Lightning Arrow", weapon="Staves", weapon2="Bows"), "needs a weapon: Bows (worn in weapon set 2)")
        self.assertEqual(need("Leap Slam", weapon="Two Hand Maces", offhand2="One Hand Maces"), "needs a weapon: One Hand Maces, Two Hand Maces (worn in weapon set 1 and 2)")
        self.assertEqual(need("Contagion", weapon="Staves"), "needs no particular weapon")
        self.assertEqual(need("Ancestral Cry", weapon="Staves"), "needs a weapon: Any Melee Martial Weapon or Unarmed", "this is for the AI to decide")
        self.assertEqual((need("Nowhere", weapon="Staves"), need("Never Loaded")), ("", ""))

    def test_names_in_a_question(self):
        find = gamedata.skills_named
        self.assertEqual(find("Is lightning arrow better than Contagion? And Rapid Casting I?"), ["Lightning Arrow", "Contagion"])
        self.assertEqual((find("Ice Shot"), find("Icecold or Contagions"), find("Nothing here")), (["Ice Shot"], [], []))
        self.assertEqual(find("Taugt der Blitzpfeil etwas?", lambda n: "Blitzpfeil" if n == "Lightning Arrow" else n), ["Lightning Arrow"])

    def test_names_in_a_language_without_spaces(self):
        for arrow, contagion, text in (("閃電箭矢", "蔓延", "閃電箭矢比蔓延好嗎?"), ("ライトニングアロー", "コンテイジョン", "ライトニングアローはコンテイジョンより強い?"),
                                       ("번개 화살", "전염", "번개 화살이 전염보다 나아?"), ("ธนูสายฟ้า", "Contagion", "ธนูสายฟ้าดีกว่าContagionไหม"), ("Молния", "Зараза", "Молния или Зараза?")):
            shown = {"Lightning Arrow": arrow, "Contagion": contagion}
            self.assertEqual(gamedata.skills_named(text, lambda n: shown.get(n, n)), ["Lightning Arrow", "Contagion"], text)
        shown = {"Lightning Arrow": "화살", "Contagion": "Зараза"}
        for text in ("번개화살을 쓸까?", "Незараза?", "Заразаный?"):
            self.assertEqual(gamedata.skills_named(text, lambda n: shown.get(n, n)), [], f"{text}: only a part of a longer word")

    def test_a_name_that_begins_with_another(self):
        """In Chinese “Cyclone” is 旋風斬 and “Twister” is 旋風. Which of the two the app took depended on the length of the English names."""
        shown = {"Ice": "旋風斬", "Lightning Arrow": "旋風"}
        self.assertEqual([gamedata.skills_named(text, lambda n: shown.get(n, n)) for text in ("旋風斬好嗎?", "旋風比旋風斬好嗎?")], [["Ice"], ["Lightning Arrow", "Ice"]])
        self.assertEqual([gamedata.skills_named(text, lambda n: shown.get(n, n)) for text in ("旋風斬 (Ice) 好嗎?", "旋風斬好嗎? 還是不用旋風斬?")], [["Ice"], ["Ice"]], "the same skill twice, in both languages or again later")

    def test_a_question_does_not_wait_for_the_names(self):
        """The game has 700 skills. A pattern for each name in both languages, built anew for every question, took seconds of a whole processor."""
        gamedata._write("names.json", {"gems": {f"SkillGem{i}": f"Skill {chr(65 + i % 26)}{i}" for i in range(700)}})
        begin = time.process_time()
        for _ in range(2):
            self.assertEqual(gamedata.skills_named("Is Skill B27 better than Skill C280 or Fertigkeit C28?", lambda n: n.replace("Skill", "Fertigkeit")), ["Skill B27", "Skill C28"])
        self.assertLess(time.process_time() - begin, .3)

    def test_what_the_ai_gets(self):
        sent = []
        with mock.patch.object(server, "ask_ai", lambda prompt, *a, **k: sent.append(prompt) or {"answer": "ok"}), mock.patch.object(server, "ai_history", lambda *a: None):
            gamedata.load_supports(server.own_skills(), pause=0)
            server.ai_question("Can I use Lightning Arrow or Entangle?")
            server.ai_question("What next?")
        self.assertIn("(from the game data)\n- Lightning Arrow: needs a weapon: Bows (NOT worn)\n", sent[0])
        self.assertNotIn("- Entangle: needs", sent[0], "a recorded skill has it in its own section")
        self.assertIn("## Entangle", sent[0])
        self.assertIn("\nNeeds no particular weapon\n", sent[0])
        self.assertNotIn("Skills in the question", sent[1])

    def test_the_tree_in_a_question(self):
        """The AI only got the names of the next points and guessed what they do. It did not know how many points are free, and what the target only wants at a later level."""
        nodes = {"start": {"t": "start"}, "1": {"n": "Spell Damage", "s": ["10% increased Spell Damage"]}, "2": {"n": "Critical Overload", "t": "notable", "s": ["20% increased Spell Damage", "Second line"]},
                 "3": {"n": "Momentum", "t": "keystone", "s": ["Move faster"]}, "4": {"n": "", "s": []}, "5": {"n": "Elsewhere", "t": "notable", "a": "Other", "s": ["Of another ascendancy"]}, "x": {"t": "asc-start", "a": "One"},
                 "6": {"n": "Unseen", "t": "notable", "a": "One", "s": ["Hidden"]}}
        nodes = {k: {"n": k, "s": [], "t": "normal", "x": 0, "y": 0, **v} for k, v in nodes.items()}
        T, target = server.tree, {"nodes": dict.fromkeys("1234", "main"), "attributes": {}, "levels": {"3": [[60, 100, "main"]]}}
        small = {"nodes": nodes, "edges": [["start", "4"], ["4", "1"], ["1", "2"], ["2", "3"], ["x", "6"]], "classes": [], "version": "1.0.0"}
        (self.dir / "tree").mkdir()
        (self.dir / "tree" / "compact.json").write_text("{}", encoding="utf-8")
        with mock.patch.object(T, "DIR", self.dir / "tree"), mock.patch.object(T, "compact", lambda load=True: small), mock.patch.object(T, "_GRAPH", None), mock.patch.object(T, "_OWN", (None, {})), \
                mock.patch.object(T, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "One", "name": "Oracle", "start": "x"})), mock.patch.object(server, "game_language") as words:
            words.stored.return_value = mock.Mock(passives={"Critical Overload": "Kritische Überlastung"})
            server.write_json(server.C.tree, {"current": {"nodes": {"4": "main"}, "attributes": {}}, "target": target, "targets": {}})
            server.write_json(server.C.character, {**server.read_char(), "level": 40, "quests": []})
            text = server.tree_text(z := server.state())
            self.assertIn("Next points towards the target, in this order:\n- Spell Damage: 10% increased Spell Damage\n- Critical Overload: 20% increased Spell Damage; Second line\n", text)
            self.assertIn("quests and trials: 38 passive points, 0 ascendancy points", text)
            self.assertIn("- Momentum [only from level 60]: Move faster", text)
            asked = lambda q: server.passives_in_question(q, z).split("\n")[3:]  # noqa: E731
            self.assertEqual(asked("Lohnt sich Kritische Überlastung vor Momentum?"), ["- Critical Overload (“Kritische Überlastung”): 20% increased Spell Damage; Second line [in the target, not allocated yet]",
                                                                                    "- Momentum: Move faster [in the target from level 60, not allocated yet]"])
            self.assertEqual((asked("How do I gain momentum? Elsewhere?"), asked("critical overload or Unseen")), ([], [
                "- Critical Overload (“Kritische Überlastung”): 20% increased Spell Damage; Second line [in the target, not allocated yet]", "- Unseen: Hidden [neither allocated nor in the target]"]))
            server.write_json(server.C.tree, {"current": {"nodes": dict.fromkeys("412", "main"), "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
            self.assertIn("Second line [allocated]", asked("Critical Overload")[0])

    def test_the_language_of_the_app_counts_too(self):
        """The game is in English, the app and the question are not."""
        words = mock.Mock(local_name=lambda name, kinds: {"Lightning Arrow": "Blitzpfeil"}.get(name))
        with mock.patch.object(server, "language", lambda: "de"), mock.patch.object(server.game_language, "stored", {"de": words}.get):
            self.assertIn("- Lightning Arrow: needs a weapon: Bows", server.skills_in_question("Taugt Blitzpfeil?", server.state()))

    def test_without_a_connection(self):
        with mock.patch.object(gamedata, "fetch", side_effect=OSError("offline")), mock.patch.object(server.translation, "report", lambda *a, **k: None):
            self.assertEqual(server.skills_in_question("Lightning Arrow?", server.state()), "")

    def test_a_question_does_not_wait_for_a_slow_page(self):
        go_on, asked = threading.Event(), []
        slow = lambda name: asked.append(name) or go_on.wait(20) and PAGES[name]  # noqa: E731
        with mock.patch.object(gamedata, "fetch", slow), mock.patch.object(server, "QUESTION_WAIT_S", .1):
            start = time.monotonic()
            self.assertEqual([server.skills_in_question("Lightning Arrow?", server.state()) for _ in range(2)], ["", ""])
            self.assertLess(time.monotonic() - start, 5)
            loading = [t for t in threading.enumerate() if t.name.endswith("(run)")]
            go_on.set()
            for t in loading:
                t.join(10)
        self.assertEqual(asked, ["Lightning_Arrow"], "one attempt, not one for each question")
        self.assertIn("Bows", server.skills_in_question("Lightning Arrow?", server.state()), "it came later and is there for the next question")


class Levels(unittest.TestCase):
    """The level in the skills tab: the one of the gem and what the gear adds."""

    setUp = Weapons.setUp

    @staticmethod
    def gem(name: str, tags: str, *lines: str, level: str = "Level: 10", requires: str = "Level 36, 37 Str, 37 Int") -> str:
        return "\n".join(["Item Class: Skill Gems", "Rarity: Gem", name, "--------", tags, level, "--------", f"Requires: {requires}", "--------", "Sockets: G G", *lines])

    def levels(self, **worn: str) -> dict[str, int]:
        """worn: the line on an item in this slot"""
        kinds = {"weapon": "Staves", "weapon2": "Bows", "weapon3": "Spears"}
        head = "Item Class: {}\nRarity: Rare\nBrood Hold\nSome Base\n--------\nItem Level: 80\n--------\n{}".format
        gear = {slot: server.poeitem.parse(head(kinds.get(slot, "Amulets"), line)) for slot, line in worn.items()}
        with mock.patch.object(server, "read_gear", lambda *a: (gear, {})):
            return {g["name"]: g["info"]["level"] for g in server.skills_answer()["groups"][1:]}

    def record(self, *gems: str) -> None:
        server.write_json(server.C.skills, {"skills": [{"id": str(n), "name": server.poeitem.parse(t)["name"], "text": t, "supports": []} for n, t in enumerate(gems)]})

    def test_what_to_do_with_a_gem_is_no_effect(self):
        """The last lines of a gem say where it belongs. With a short gem such as Attrition they stood among its effects, in the tooltip and for the AI."""
        skill = self.gem("Attrition", "Buff, Persistent", "--------", "You deal 1% more Hit damage", "--------", "Corrupted", "--------", "Skills can be managed in the Skills Panel.")
        support = skill.replace("Skill Gems", "Support Gems").replace("Skills can be managed in the Skills Panel.", "Place into a Skill's Support Gem socket in the Skills Panel to apply its effects to that Skill.")
        for text in (skill, support, skill.replace("\n", "\r\n")):
            self.assertEqual(server.gem_data(text)["effect"], ["You deal 1% more Hit damage", "Corrupted"], text)

    def test_every_form_of_the_line(self):
        plant, fire = self.gem("Entangle", "Spell, AoE, Physical, Plant"), self.gem("Fireball", "Spell, Projectile, Fire", "--------", "Corrupted", requires="Level 36, 70 Int")
        self.record(plant, fire)
        for line, more in (("Skills", (2, 2)), ("Spell Skills", (2, 2)), ("Fire Spell Skills", (0, 2)), ("Attack Skills", (0, 0)), ("Plant Skill Gems (rune)", (2, 0)), ("Corrupted Skill Gems", (0, 2)),
                           ("Corrupted Spell Skill Gems", (0, 2)), ("Elemental Skills", (0, 2)), ("Entangle Skills", (2, 0)), ("Raise Zombie Gems", (0, 0)), ("Skills with a Strength requirement", (2, 0)),
                           ("Skills with an Intelligence requirement", (2, 2)), ("Fire Skills with a Dexterity requirement", (0, 0))):
            self.assertEqual(self.levels(amulet=f"+2(1-2) to Level of all {line}"), {"Entangle": 10 + more[0], "Fireball": 10 + more[1]}, line)

    def test_only_the_weapons_of_one_set(self):
        """The first set the skill works with. The same weapon in two sets is there twice, but it is one."""
        self.record(self.gem("Contagion", "Spell"), self.gem("Lightning Arrow", "Attack, Projectile"))
        gamedata.load_supports(["Contagion", "Lightning Arrow"], pause=0)
        all_ = "+{} to Level of all Skills".format
        self.assertEqual(self.levels(weapon=all_(2), weapon2=all_(3), weapon3=all_(5), amulet=all_(1)), {"Contagion": 13, "Lightning Arrow": 14})
        self.assertEqual(self.levels(weapon2=all_(3)), {"Contagion": 13, "Lightning Arrow": 13}, "nothing in the first set")
        self.assertEqual(self.levels(weapon=all_(2), offhand=all_(1), offhand2=all_(1)), {"Contagion": 13, "Lightning Arrow": 13}, "no bow at all")

    def test_passives_that_raise_the_level(self):
        """Endless Blizzard gives “+1 to Level of all Cold Skills” as an amulet does, but only the gear was counted, and the level was one lower than in the game."""
        self.record(self.gem("Comet", "Spell, AoE, Cold"), self.gem("Contagion", "Spell, Chaos"), self.gem("Lightning Arrow", "Attack, Projectile"))
        gamedata.load_supports(["Contagion", "Lightning Arrow"], pause=0)
        nodes = {"1": {"n": "Endless Blizzard", "t": "notable", "s": ["+1 to Level of all Cold Skills"]}, "2": {"n": "Dark Entries", "t": "notable", "s": ["+1 to Level of all Chaos Skills"]}, "3": {"n": "Cold Damage", "t": "normal", "s": ["12% increased Cold Damage"]}}
        yours: dict = {}
        with mock.patch.object(server.tree, "compact", lambda load=True: {"nodes": nodes, "classes": []}), mock.patch.object(server.tree, "read", lambda _: {"current": {"nodes": yours}}), \
                mock.patch.object(server.tree, "DIR", self.dir):
            for there, tree, worn, levels in ((False, {"1": "main"}, {}, (10, 10)), (True, {}, {}, (10, 10)), (True, {"1": "main", "3": "main"}, {}, (11, 10)), (True, {"1": "set1", "2": "set2"}, {"weapon": "x", "weapon2": "y"}, (11, 10)),
                                              (True, {"2": "main"}, {"amulet": "Allocates Endless Blizzard (enchant)\n+2 to Level of all Cold Skills"}, (13, 11)),
                                              (True, {"1": "main"}, {"amulet": "Allocates Endless Blizzard"}, (11, 10))):
                yours.clear()
                yours.update(tree)
                (self.dir / "compact.json").write_text("") if there else (self.dir / "compact.json").unlink(missing_ok=True)
                self.assertEqual(self.levels(**worn), {"Comet": levels[0], "Contagion": levels[1], "Lightning Arrow": 10}, (tree, worn))
            self.assertEqual((server.skills_answer()["groups"][1]["info"]["bonus"], server.skills_answer()["groups"][1]["info"]["from_passives"]), (1, 1))

    def test_a_group_of_weapons(self):
        """With a staff in the first set and a mace in the second one, a skill for any melee weapon had the levels of the staff."""
        gamedata.load_supports(["Lightning Arrow", "Ancestral Cry", "Shield Charge", "Herald of Ash", "Contagion"], pause=0)
        of = lambda skill, **worn: server.weapon_set_of(skill, {k: {"class": v} for k, v in worn.items()})  # noqa: E731
        for skill, worn, number in (("Ancestral Cry", {"weapon": "Staves", "weapon2": "One Hand Maces"}, 2), ("Ancestral Cry", {"weapon": "Bows", "weapon2": "Quarterstaves"}, 2), ("Ancestral Cry", {"weapon": "Wands", "offhand2": "Shields"}, 2),
                                    ("Ancestral Cry", {"weapon": "Staves"}, 1), ("Herald of Ash", {"weapon": "Wands", "offhand": "Foci", "weapon2": "Bows"}, 2), ("Herald of Ash", {"weapon": "Spears", "weapon2": "Bows"}, 1),
                                    ("Shield Charge", {"weapon": "One Hand Maces", "offhand": "Bucklers", "weapon2": "One Hand Maces", "offhand2": "Shields"}, 2), ("Lightning Arrow", {"weapon": "Staves", "weapon3": "Bows"}, 3),
                                    ("Contagion", {"weapon2": "Bows"}, 2), ("Never Loaded", {"weapon": "Staves", "weapon2": "Bows"}, 1), ("Contagion", {}, 1)):
            self.assertEqual(of(skill, **worn), number, (skill, worn))

    def test_a_higher_tier_of_a_recommended_support(self):
        """Only exactly the recommended tier was ticked off: with Rapid Casting III the page still recommended II."""
        advice = {"Contagion": {"tiers": [[1, ["Rapid Casting I", "Unleash"]], [3, ["Rapid Casting II", "Zenith II"]], [5, ["Rapid Casting III"]]]}}
        for own, there, lower in ((["Rapid Casting II"], ["Rapid Casting I", "Rapid Casting II"], {"Rapid Casting III": "Rapid Casting II"}), (["Rapid Casting III", "Zenith I"], ["Rapid Casting I", "Rapid Casting II", "Rapid Casting III"], {"Zenith II": "Zenith I"}),
                                  (["Unleash"], ["Unleash"], {}), (["Rapid Casting"], ["Rapid Casting I"], {"Rapid Casting II": "Rapid Casting", "Rapid Casting III": "Rapid Casting"})):
            skills = {**server.read_skills(), "skills": [{"id": "a", "name": "Contagion", "text": self.gem("Contagion", "Spell"), "supports": [{"name": n, "text": self.gem(n, "Support")} for n in own]}]}
            with mock.patch.object(gamedata, "supports", lambda: advice), mock.patch.object(server, "read_skills", lambda skills=skills: skills), self.subTest(own):
                found = [s for t in next(g for g in server.skills_answer()["groups"] if g["name"] == "Contagion")["recommended"] for s in t["supports"]]
                self.assertEqual(([s["name"] for s in found if s["has"]], {s["name"]: s["yours"] for s in found if s.get("yours")}), (there, lower))

    def test_a_corruption_belongs_to_the_gem(self):
        """The game names it below the level, like the bonuses from the gear. Those are counted by the app, because they can change."""
        parts = "Level: {} (augmented)\n20 Levels from Gem{}".format
        for level, own in ((parts(21, "\n+1 Level from Corruption (augmented)"), 21), (parts(19, "\n-1 Level from Corruption"), 19), (parts(24, "\n+1 Level from Corruption (augmented)\n+3 Levels from Global Modifiers (augmented)"), 21),
                           (parts(23, "\n+3 Levels from Global Modifiers (augmented)"), 20), ("Level: 20 (Max)", 20)):
            text = self.gem("Contagion", "Spell", level=level)
            self.assertEqual(server.gem_data(text)["level"], own, level)
        self.record(text)
        self.assertEqual(self.levels(amulet="+1 to Level of all Spell Skills"), {"Contagion": 21})


if __name__ == "__main__":
    unittest.main()
