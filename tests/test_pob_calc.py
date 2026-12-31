"""Calculating with Path of Building 2: what it gets, the checks before a number is shown, and what happens when it is missing, wrong or hangs.

Path of Building 2 itself is not there, a stand-in answers. With an installation on this PC: set ARMORY_POB=1 for the test with the real one."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import crafts  # noqa: E402
import pob_calc  # noqa: E402
import pob_code  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402
import tree  # noqa: E402

RING = "Item Class: Rings\nRarity: Rare\nTest Loop\nRuby Ring\n--------\nItem Level: 40\n--------\n{ Prefix Modifier \"Hale\" (Tier: 9) — Life }\n+12(10-19) to maximum Life\n{ Suffix Modifier \"of the Yeti\" (Tier: 5) — Elemental, Cold, Resistance }\n+21(21-25)% to Cold Resistance"
STAFF = "Item Class: Staves\nRarity: Magic\nTroubadour's Ashen Staff\n--------\nItem Level: 20\n--------\n{ Prefix Modifier \"Test\" (Tier: 1) — Damage }\n30(26-34)% increased Spell Damage"
FOCUS = "Item Class: Foci\nRarity: Normal\nTwig Focus\n--------\nEnergy Shield: 12\n--------\nItem Level: 5"
MANA = FOCUS + "\n--------\n{ Prefix Modifier \"Aqua\" (Tier: 3) }\n+73(65-79) to maximum Mana"
WAND = "Item Class: Wands\nRarity: Normal\nBone Wand\n--------\nItem Level: 5"
CHARACTER = {"level": 40, "penalty": -20, "class": {"number": 11, "name": "Druid"}, "ascendancy": {"id": "Druid1", "name": "Oracle"},
             "tree": {"version": "1_0", "nodes": {"11": "main", "12": "set1", "13": "set2", "14": "main"}, "attributes": {"14": "int", "99": "str"}},
             "quests": [{"id": "beira", "done": True}, {"id": "venom-draught", "done": True, "pick": "stone"}, {"id": "king", "done": False}, {"id": "the-crowbell", "done": True}],
             "skills": [{"name": "Entangle", "level": 10, "quality": 5, "supports": ["Rapid Casting I"]}, {"name": "Ice <Shot>", "level": None, "quality": None, "supports": []}],
             "sync": {"time": "2026-12-20 10:00:00", "life": 900, "mana": 300, "es": 0, "spirit": 30, "str": 10, "dex": 20, "int": 30, "resi_uncapped": {"fire": 10, "cold": 21}, "penalty": -20}}
STATS = {"Life": 900, "Mana": 300.4, "EnergyShield": 0, "Spirit": 30, "Str": 10, "Dex": 20, "Int": 30, "FireResistTotal": 10, "ColdResistTotal": 21, "SpiritUnreserved": 0,
         "PhysicalMaximumHitTaken": 1000, "FireMaximumHitTaken": 1111, "ChaosMaximumHitTaken": "inf"}


def there(text: str) -> dict:
    """How Path of Building 2 describes an item that has arrived completely."""
    i = poeitem.parse(text)
    v = {k: poeitem._num(x) for k, x in i["properties"] if k == "Energy Shield"}
    return {"base": "x", "lines": {"explicitModLines": [poeitem.clean(x) for m in i["mods"] for x in m["lines"]], "runeModLines": i["runes"]}, "unread": [], "energy_shield": v.get("Energy Shield"),
            "grants": bool(i["skills"])}


def text_of(node) -> str:
    return "".join(t for _, parts in node.texts for t in parts)


class Pretended:
    """Answers like the process. The class attributes are what a test wants it to say."""
    stats, item_stats, problem, asked, started = STATS, {**STATS, "FireMaximumHitTaken": 1000}, None, [], 0
    lost = ""  # a slot

    def __init__(self, folder):
        self.folder, self.process, self.info = folder, None, {}

    def alive(self):
        return bool(self.process)

    def ask(self, command, *arguments):
        if not self.process:
            type(self).started += 1
            self.process, self.info = mock.Mock(), {"version": "0.27.0", "gone": []}
        self.asked.append((command, *(arguments[:2] if command == "item" else ())))
        if self.problem and command in self.problem:
            raise self.problem[command]
        if command == "load":
            code = pob_code.read(arguments[0])
            self.weapon = next((text_of(code["items"][i]) for s, i in code["item_sets"][0]["slots"].items() if s == "Weapon 1"), "")
            items = {s: there(text_of(code["items"][i]).strip().replace(" - ", " — ")) for s, i in code["item_sets"][0]["slots"].items()}
            items.pop(self.lost, None)
            groups = [{"gems": [{"name": g.at["nameSpec"], "known": g.at["nameSpec"] != "Ice <Shot>"} for g in x.all("Gem")]} for x in code["skill_sets"][0]["groups"]]
            return {"stats": self.stats, "items": items or [], "groups": groups, "class": "Druid", "ascendancy": "Oracle", "passives": ["11", "12", "13", "14", "34570", "52660"]}
        skill = {"name": "Entangle", "minion": False, "off": False, "AverageDamage": 100, "EnemyDamage": 80, "Speed": 1.5, "TotalDot": 0}
        if command == "ignored":
            return {"lines": {"b": ["Plants are nice"], "11": ["Something of an allocated passive"]}}
        if command == "parts":
            return {"parts": [{**skill, "part": "Fissures"}, {**skill, "part": "Vines", "AverageDamage": 25}]}
        if command == "nodes":  # every passive brings the same, “7:2” only in the second weapon set
            n = sum(-1 if x.startswith("-") else 1 for x in arguments[1].split(",") if x and x.partition(":")[2] in ("", str(arguments[0])))
            return {"stats": {**self.stats, "PhysicalMaximumHitTaken": 1000 + 10 * n}, "skills": [{**skill, "AverageDamage": 100 + 5 * n, "EnemyDamage": 80 + 4 * n}]}
        if command == "supports":
            with_ = [{**skill, "AverageDamage": 100 + 10 * i, "EnemyDamage": 80 + 8 * i, "known": "Nothing" not in x, "instead": [2] if "Two" in x else [1, 2] if "Both" in x else []} for i, x in enumerate(arguments[2:], 1)]
            return {"base": skill, "without": [{**skill, "AverageDamage": 80, "EnemyDamage": 64}] * 2, "with": with_}
        if command == "skills":
            return {"skills": [{**skill, **({"AverageDamage": 50, "EnemyDamage": 24} if "Wand" in self.weapon else {})}]}
        return {"stats": self.item_stats, "skills": [{**skill, "Speed": 1.8}], "item": there(arguments[2])}

    def stop(self):
        self.process = None


class Building(unittest.TestCase):
    def test_what_it_gets(self):
        gear = {"ring1": RING, "weapon": STAFF, "weapon2": poeitem.SAME, "gold": "123", "offhand": ""}
        code = pob_code.read(pob_calc.build(CHARACTER, gear, "Boss"))
        self.assertEqual((code["level"], code["class"], code["ascendancy"], code["penalty"]), (40, "Druid", "Oracle", -20))
        slots = code["item_sets"][0]["slots"]
        ring, staff = RING.replace("—", "-"), STAFF.replace("—", "-")
        self.assertEqual({s: text_of(code["items"][i]).strip() for s, i in slots.items()}, {"Ring 1": ring, "Weapon 1": staff, "Weapon 1 Swap": staff})
        self.assertEqual(slots["Weapon 1"], slots["Weapon 1 Swap"], "one item in two sets")
        self.assertEqual(pob_code.passives(code["trees"][0]) | {"third": []}, {"version": "1.0", "nodes": {"11": "main", "12": "set1", "13": "set2", "14": "main", "34570": "main", "52660": "main"}, "attributes": {"14": "int"}, "third": []})
        self.assertEqual(pob_code.quests(code["trees"][0]), {"beira": None, "venom-draught": "stone"})
        gems = [[(g.at["nameSpec"], g.at["level"], g.at["quality"]) for g in x.all("Gem")] for x in code["skill_sets"][0]["groups"]]
        self.assertEqual(gems, [[("Entangle", "10", "5"), ("Rapid Casting I", "1", "0")], [("Ice <Shot>", "1", "0")]])

    def test_a_corrupted_gem(self):
        """Some items only raise the level of those."""
        gem = CHARACTER["skills"][0]
        code = pob_code.read(pob_calc.build({**CHARACTER, "skills": [{**gem, "corrupted": True}, {**gem, "corrupted": False}, gem]}, {}, "None"))
        self.assertEqual([[g.at.get("corrupted") for g in x.all("Gem")] for x in code["skill_sets"][0]["groups"]], [["true", None], [None, None], [None, None]])

    def test_only_known_enemies(self):
        self.assertIn('string="Pinnacle"', pob_calc.build(CHARACTER, {}, "Pinnacle"))
        self.assertIn('string="None"', pob_calc.build(CHARACTER, {}, '"/><x'))

    def test_only_entities_it_can_read(self):
        self.assertIn("Troubadour&apos;s", pob_calc.build(CHARACTER, {"weapon": STAFF}, "None"))
        self.assertNotIn("&#", pob_calc.build(CHARACTER, {"weapon": STAFF + "\x00\x1b"}, "None"))

    def test_only_the_dash_it_can_read(self):
        """The reader of a stored build does not know the long one of the game. Then a modifier would not say what it is about, and a catalyst would do nothing."""
        self.assertIn("(Tier: 9) - Life }", pob_calc.build(CHARACTER, {"ring1": RING}, "None"))

    def test_every_quest_choice_is_known(self):
        choices = {q: {c["key"] for c in cs} for q, cs in server.campaign.CHOICES.items() if q in pob_calc.QUESTS}
        self.assertEqual({k for c in choices.values() for k in c} - set(pob_calc.CHOSEN), set())


class Ended(unittest.TestCase):
    """The process can end at any time. Then the next question starts a new one, and nothing fails for a reason that is already gone."""
    WORKER = """
import json, pathlib, sys
if (pathlib.Path(sys.argv[1]) / "broken").exists():
    sys.exit(print(json.dumps({"id": 0, "error": "Launch.lua is broken"}), flush=True))
print(json.dumps({"id": 0, "ok": {"version": "0.27.0"}}), flush=True)
loaded = None
for line in sys.stdin:
    d = json.loads(line)
    loaded = d["arguments"][0] if d["command"] == "load" else loaded
    print(json.dumps({"id": d["id"], "ok": {"loaded": loaded}}), flush=True)
"""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name)
        (self.folder / "worker.py").write_text(self.WORKER, encoding="utf-8")
        (self.folder / "manifest.xml").write_text('<PoBVersion><Version number="0.27.0"/></PoBVersion>', encoding="utf-8")
        p = mock.patch.multiple(pob_calc, WORKER=self.folder / "worker.py", libraries=lambda folder: ("", ""))
        p.start()
        self.addCleanup(p.stop)

    def test_after_a_refused_start(self):
        p = pob_calc.Process(self.folder)
        self.addCleanup(p.stop)
        (self.folder / "broken").touch()
        for _ in range(2):
            with self.assertRaisesRegex(pob_calc.Refused, "Launch.lua is broken"):
                p.ask("load", "x")
        (self.folder / "broken").unlink()
        self.assertEqual(p.ask("load", "x"), {"loaded": "x"})

    def test_somebody_has_ended_it(self):
        c = pob_calc.Calculator(mock.Mock(), mock.Mock())
        self.assertEqual(c._load(self.folder, "x"), {"loaded": "x"})
        self.addCleanup(lambda: c.process.stop())
        c.process.process.kill()
        c.process.process.wait()
        self.assertEqual(c._load(self.folder, "x"), {"loaded": "x"})
        self.assertEqual(c.process.ask("item"), {"loaded": "x"}, "the new one needs the character as well")


class Installation(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.folder = self.dir / "Path of Building"
        self.folder.mkdir()
        for n in pob_calc.NEEDED:
            (self.folder / n).write_bytes(n.encode())
        (self.folder / "manifest.xml").write_text('<PoBVersion>\n<Version branch="master" number="0.27.0" platform="win32"/>', encoding="utf-8")

    def test_finding(self):
        with mock.patch.object(pob_calc, "_installed", lambda: [self.dir / "nowhere", self.folder]):
            self.assertEqual(pob_calc.find(), self.folder)
            self.assertEqual(pob_calc.find(f'"{self.folder}"'), self.folder)
            self.assertEqual(pob_calc.find(str(self.folder / "Path of Building-PoE2.exe")), self.folder)
            self.assertIsNone(pob_calc.find(str(self.dir)), "a chosen folder without it is not replaced by another one")
            self.assertIsNone(pob_calc.find("Path of Building"))
            (self.folder / "lua51.dll").unlink()
            self.assertIsNone(pob_calc.find())
        self.assertEqual(pob_calc.version(self.folder), "0.27.0")

    def test_not_started_yet(self):
        """The installer leaves “first.run”. The program loads the rest of its files when it is started for the first time."""
        long_ago = time.time() - 100
        os.utime(self.folder / "manifest.xml", (long_ago, long_ago))
        self.assertFalse(pob_calc.unfinished(self.folder))
        (self.folder / "first.run").touch()
        self.assertTrue(pob_calc.unfinished(self.folder))
        (self.folder / "first.run").unlink()
        os.utime(self.folder / "manifest.xml")
        self.assertTrue(pob_calc.unfinished(self.folder), "it is being updated right now")
        self.assertTrue(pob_calc.unfinished(self.dir / "nowhere"))

    def test_copies_of_the_libraries(self):
        with mock.patch.object(pob_calc, "COPIES", self.dir / "copies"):
            first = pob_calc.libraries(self.folder)
            self.assertEqual((Path(first[0]).read_bytes(), Path(first[1]).name), (b"lua51.dll", "?.dll"))
            self.assertEqual(pob_calc.libraries(self.folder), first)
            (self.folder / "lua51.dll").write_bytes(b"newer")
            self.assertEqual(Path(pob_calc.libraries(self.folder)[0]).read_bytes(), b"newer")
            self.assertEqual(len(list((self.dir / "copies").iterdir())), 1, "the old copy is gone")


class Checks(unittest.TestCase):
    @unittest.skipUnless(sys.platform in ("win32", "linux"), "the app only runs on Windows")
    def test_free_memory(self):
        self.assertGreater(pob_calc.free_memory(), 10)
        for error, free, short in ((pob_calc.Gone("no answer within 10 seconds"), 100, True), (pob_calc.Gone("no answer within 10 seconds"), 5000, False), (pob_calc.Gone("x"), None, False),
                                   (pob_calc.Refused("not enough memory"), 100, True), (pob_calc.Refused("unknown skill"), 100, False)):
            with mock.patch.object(pob_calc, "free_memory", lambda free=free: free):
                self.assertEqual(pob_calc.no_memory(error), short, (error, free))

    def test_items(self):
        self.assertEqual(pob_calc.item_problems(RING, there(RING)), [])
        self.assertEqual(pob_calc.item_problems(RING, None), ["the whole item"])
        d = there(RING)
        d["lines"]["explicitModLines"][0] = "+15 to maximum Life"
        self.assertEqual(pob_calc.item_problems(RING, d), ["+12 to maximum Life"])
        self.assertEqual(pob_calc.item_problems(FOCUS, {**there(FOCUS), "energy_shield": 11}), ["Energy Shield: 12"])

    def test_runes_with_more_effect(self):
        """In the game every rune is rounded down for itself: 28% + 28%. The program multiplies 36%."""
        boots = "\n".join(["Item Class: Boots", "Rarity: Rare", "Test Stride", "Rough Greaves", "--------", "Sockets: S S", "--------", "+56% to Cold Resistance (rune)", "--------",
                           '{ Suffix Modifier "of Horror" (Tier: 1) }', "60% increased effect of Socketed Augment Items"])
        def says(text, line, runes=("Greater Glacial Rune",) * 2):
            return pob_calc.item_problems(text, {**there(text), "lines": {**there(text)["lines"], "runeModLines": ["Bonded: +64 to maximum Life", line]}, "runes": list(runes)})
        self.assertEqual([says(boots, f"+{n}% to Cold Resistance") for n in (55, 56, 57, 58)], [["+56% to Cold Resistance"], [], [], ["+56% to Cold Resistance"]])
        self.assertEqual(says(boots, "+57% to Cold Resistance", []), ["+56% to Cold Resistance"], "it does not know them and counts the effect twice")
        self.assertEqual(says(boots.replace("60% increased effect of Socketed Augment Items", "+20 to maximum Life"), "+57% to Cold Resistance"), ["+56% to Cold Resistance"])
        life = boots.replace("+56% to Cold Resistance", "Regenerate 1.1% of maximum Life per second")
        self.assertEqual([says(life, f"Regenerate {n}% of maximum Life per second") for n in (1.12, 1.3)], [[], ["Regenerate 1.1% of maximum Life per second"]])

    def test_a_rune_line_it_loses(self):
        """One line of a rune with two was missing next to other runes, and every number of the character was hidden."""
        lost = "Increases and Reductions to Movement Speed also apply to Energy Shield Recharge Rate"
        boots = "\n".join(["Item Class: Boots", "Rarity: Rare", "Test Stride", "Rough Greaves", "--------", "Sockets: S S", "--------", "+14% to Cold Resistance (rune)", f"{lost} (rune)", "--------",
                           '{ Prefix Modifier "Hale" }', "+20 to maximum Life"])
        whole = there(boots)
        less = {**whole, "lines": {**whole["lines"], "runeModLines": ["+14% to Cold Resistance"]}}
        self.assertEqual((pob_calc.item_problems(boots, whole), pob_calc.not_counted(boots, whole)), ([], []))
        self.assertEqual((pob_calc.item_problems(boots, less), pob_calc.not_counted(boots, less)), ([], [lost]))
        self.assertEqual(pob_calc.item_problems(boots, {**less, "lines": {**less["lines"], "runeModLines": ["+12% to Cold Resistance"]}}), ["+14% to Cold Resistance"], "a wrong number is still a reason against all")

    def test_only_runes_with_the_same_stat_are_rounded_together(self):
        """Two different ones also loosened every value of the character panel by up to 1%, and an item that is not up to date went unnoticed."""
        text = "60% increased effect of Socketed Augment Items"
        for runes, lines, more in ((["A", "A"], ["x"], 1), (["A", "B"], ["x", "y"], 0), (["A", "B"], ["x"], 1), (["A", "A"], ["x", "y", "Bonded: z"], 1), (["A", "A", "B"], ["x", "y"], 1), (["A", "A", "A"], ["x"], 2), (["A"], ["x", "y"], 0), ([], ["x"], 0)):
            there = {"runes": runes, "lines": {"runeModLines": lines}}
            self.assertEqual((pob_calc._rounded_apart(text, there), pob_calc._rounded_apart("", there)), (more, 0), runes)
        self.assertEqual(pob_calc._rounded_apart(text, None), 0)

    def test_two_different_runes_that_share_one_of_their_stats(self):
        """As many lines as runes, and still two of them are in one: a mace with these two hid every number of the character."""
        runes = [["Desert Rune", "Adds 7 to 11 Fire Damage"], ["Rune of Vital Flame", "Adds 13 to 16 Fire Damage / 15% of Skill Mana Costs Converted to Life Costs / Bonded: +1 to Spirit"], ["Storm Rune", "Adds 1 to 20 Lightning Damage"]]
        mace = "\n".join(["Item Class: One Hand Maces", "Rarity: Rare", "Test Song", "Brigand Mace", "--------", "Sockets: S S", "--------", "Adds 23 to 32 Fire Damage (rune)", "18% of Skill Mana Costs Converted to Life Costs (rune)", "--------",
                          "{ Modifier }", "20% increased effect of Socketed Augment Items"])
        def says(first, line, names=("Desert Rune", "Rune of Vital Flame")):
            text = mace.replace("Adds 23 to 32 Fire Damage", first)
            return pob_calc.item_problems(text, {**there(text), "lines": {**there(text)["lines"], "runeModLines": [line, "18% of Skill Mana Costs Converted to Life Costs"]}, "runes": list(names)})
        with mock.patch.object(pob_calc.gamedata, "data", lambda: {"pages": {"One_Hand_Maces": {"sockets": runes}}}):
            self.assertEqual([says("Adds 23 to 32 Fire Damage", f"Adds {n} to 32 Fire Damage") for n in (23, 24, 26)], [[], [], ["Adds 23 to 32 Fire Damage"]])
            self.assertEqual(says("Adds 1 to 24 Lightning Damage", "Adds 1 to 25 Lightning Damage", ("Storm Rune", "Rune of Vital Flame")), ["Adds 1 to 24 Lightning Damage"], "these two share nothing")

    def test_runes_with_more_effect_in_the_header(self):
        """Two equal runes there are up to one percent more, and that goes into the value of the item. Two iron runes on boots still hid every number."""
        def item(cls, base, header, rune, more, quality=0):
            return "\n".join([f"Item Class: {cls}", "Rarity: Rare", "Test Stride", base, "--------", *([f"Quality: +{quality}% (augmented)"] if quality else []), *header, "--------", "Sockets: S S", "--------", f"{rune} (rune)", "--------",
                              "{ Modifier }", f"{more}% increased effect of Socketed Augment Items", '{ Prefix Modifier "Sturdy" (Tier: 1) }', "50% increased Armour" if cls == "Boots" else "50% increased Physical Damage"])
        def says(text, line, runes=2, **values):
            return pob_calc.item_problems(text, {**there(text), "lines": {**there(text)["lines"], "runeModLines": [line]}, "runes": ["Greater Iron Rune"] * runes, **values})
        boots = item("Boots", "Tasalian Greaves", ["Armour: 692 (augmented)"], "56% increased Armour, Evasion and Energy Shield", 60, 20)  # 280 × 2.06 × 1.2
        line = "57% increased Armour, Evasion and Energy Shield"
        self.assertEqual([says(boots, line, armour=n) for n in (694, 696, 701, 689)], [[], [], ["Armour: 692 (augmented)"], ["Armour: 692 (augmented)"]])  # 280 × 2.07 × 1.2 = 695.5
        self.assertEqual(says(boots, line, 1, armour=696), ["Armour: 692 (augmented)", "56% increased Armour, Evasion and Energy Shield"], "one rune is rounded the same way")
        self.assertEqual(says(boots.replace("60% increased effect of Socketed Augment Items", "+20 to maximum Life"), line, armour=696), ["Armour: 692 (augmented)", "56% increased Armour, Evasion and Energy Shield"])
        bow = item("Bows", "Gemini Bow", ["Physical Damage: 73-135 (augmented)", "Attacks per Second: 1.39"], "42% increased Physical Damage", 25)  # 38-70 × 1.92
        self.assertEqual([says(bow, "43% increased Physical Damage", physical_min=low, physical_max=135, attacks=speed) for low, speed in ((73, 1.39), (73, 1.40), (80, 1.39), (73, 1.43))],
                         [[], [], ["Physical Damage: 73-135 (augmented)"], ["Attacks per Second: 1.39"]])
        fire = item("Bows", "Crude Bow", [], "Adds 32 to 40 Fire Damage", 30)  # 13 to 16 twice: both numbers are rounded
        self.assertEqual([says(fire, line) for line in ("Adds 33 to 41 Fire Damage", "Adds 34 to 42 Fire Damage")], [[], ["Adds 32 to 40 Fire Damage"]])

    def test_values_of_the_game(self):
        self.assertEqual(pob_calc.different(CHARACTER["sync"], STATS), [])
        self.assertEqual(pob_calc.different(CHARACTER["sync"], {**STATS, "Life": 945, "ColdResistTotal": 24}),
                         ["Life: 900 in the game, 945 in Path of Building 2", "Cold Resistance: 21 in the game, 24 in Path of Building 2"])
        self.assertEqual(pob_calc.different(CHARACTER["sync"], {k: v for k, v in STATS.items() if k != "Mana"}), ["Mana: 300 in the game, ? in Path of Building 2"])
        runes = [pob_calc.different(CHARACTER["sync"], {**STATS, "Life": 900 + n, "ColdResistTotal": 21 + m}, more) for n, m, more in ((10, 2, 1), (11, 3, 1), (19, 3, 2), (-2, -2, 2))]  # with two equal runes the program has up to one more
        self.assertEqual(runes, [[], ["Life: 900 in the game, 911 in Path of Building 2", "Cold Resistance: 21 in the game, 24 in Path of Building 2"], [],
                                 ["Life: 900 in the game, 898 in Path of Building 2", "Cold Resistance: 21 in the game, 19 in Path of Building 2"]])

    def test_changes(self):
        s = lambda hit, speed=1.0, off=False, dot=0: [{"name": "A", "minion": False, "off": off, "AverageDamage": hit, "Speed": speed, "TotalDot": dot}]  # noqa: E731
        change = lambda *a, **k: [{x: v for x, v in d.items() if x not in ("name", "minion")} for d in pob_calc.skill_changes(*a, **k)]  # noqa: E731
        self.assertEqual(change({1: s(100)}, {1: s(70, 1.1)}), [{"set": 1, "hit": -30.0, "speed": 10.0, "over_time": None}])
        self.assertEqual(change({1: s(0, dot=50)}, {1: s(0, dot=60)}), [{"set": 1, "hit": None, "speed": 0.0, "over_time": 20.0}])
        self.assertEqual(change({1: s(0)}, {1: s(0)}), [], "a skill without damage")
        self.assertEqual(change({1: s(100)}, {1: s(0, off=True)}), [{"set": 1, "works": False}])
        self.assertEqual(change({1: s(100, off=True), 2: s(100)}, {1: s(100, off=True), 2: s(150)}), [{"set": 2, "hit": 50.0, "speed": 0.0, "over_time": None}])
        against = lambda hit, enemy: [{**s(hit)[0], "EnemyDamage": enemy}]  # noqa: E731
        self.assertEqual(change({1: against(100, 80)}, {1: against(70, 57)}), [{"set": 1, "hit": -30.0, "speed": 0.0, "over_time": None}], "the enemy makes no difference worth telling")
        self.assertEqual(change({1: against(100, 80)}, {1: against(100, 92)}), [{"set": 1, "hit": 0.0, "speed": 0.0, "over_time": None, "enemy": 15.0}], "penetration for example")
        a, b = {**s(100)[0], "ManaCostRaw": 16.4, "AreaOfEffectMod": 1.05}, {**s(100)[0], "ManaCostRaw": 18.86, "LifeCost": 2, "AreaOfEffectMod": .52}
        self.assertEqual(pob_calc.skill_change(a, b), {"hit": 0.0, "speed": 0.0, "over_time": None, "cost": 15.0, "area": -50.5, "life_cost": 2})
        self.assertEqual(pob_calc.skill_change(a, a), {"hit": 0.0, "speed": 0.0, "over_time": None}, "nothing that stays the same")
        self.assertEqual(pob_calc.other_changes({"ManaRegenRecovery": 20, "EffectiveMovementSpeedMod": 1.1, "EvadeChance": 11}, {"ManaRegenRecovery": 22, "EffectiveMovementSpeedMod": 1.1, "EvadeChance": 14, "EffectiveBlockChance": 5}),
                         [{"key": "mana_regen", "percent": 10.0}, {"key": "evade", "points": 3}, {"key": "block", "points": 5}], "a chance in points, also from nothing")
        self.assertEqual({k: v for k, v in pob_calc.skill_change({**a, "Duration": 2, "ProjectileCount": 1, "Cooldown": 4}, {**a, "Duration": 3, "ProjectileCount": 3, "Cooldown": 3}).items() if v},
                         {"duration": 50.0, "cooldown": -25.0, "projectiles": 2})
        self.assertEqual(server.pob_cost(pob_calc.skill_change(a, b)), " (mana cost +15%, life cost +2, area -50.5%)")
        self.assertEqual(server.pob_cost(None), "")
        self.assertEqual(pob_calc.defence_changes(STATS, {**STATS, "FireMaximumHitTaken": 1000, "ChaosMaximumHitTaken": 800}),
                         [{"key": "fire", "before": 1111, "after": 1000, "percent": -10.0}, {"key": "chaos", "before": None, "after": 800, "percent": None}])

    def test_runic_ward_counts_once(self):
        """The largest hits contain it, like Life and Energy Shield. So it has a number, but no weight of its own."""
        a, b = ({**STATS, "Ward": x, "PhysicalMaximumHitTaken": 1000 + x} for x in (200, 300))
        other = pob_calc.other_changes(a, b)
        self.assertEqual(other, [{"key": "ward", "percent": 50.0}])
        effect = {"skills": [], "defence": pob_calc.defence_changes(a, b), "other": other}
        self.assertEqual(pob_calc.worth(effect), pob_calc.worth({**effect, "other": []}))
        words = (ROOT / "_app/static/pob-calc.js").read_text(encoding="utf-8").split("const other = {", 1)[1].split("};", 1)[0]
        self.assertEqual({k for k in {*pob_calc.OTHER, *pob_calc.CHANCES} if f"{k}: L" not in words}, set(), "every number has a word on the page")


class Now(unittest.TestCase):
    """What the window in the character tab shows without any item."""

    def test_largest_hits(self):
        self.assertEqual(pob_calc.largest_hits(STATS), {"physical": 1000, "fire": 1111, "cold": None, "lightning": None, "chaos": None})

    def test_skills(self):
        s = lambda name, hit, off=False, dot=0: {"name": name, "minion": False, "off": off, "AverageDamage": hit, "Speed": 1.234, "TotalDot": dot}  # noqa: E731
        sets = {1: [s("A", 50.04), s("B", 0, off=True), s("Curse", 0), s("Poison", 0, dot=12.3), s("Never", 5, off=True)], 2: [s("A", 70), s("B", 9), s("Curse", 0), s("Poison", 0, dot=20), s("Never", 5, off=True)]}
        parts = {n: [{**x, "part": p, "AverageDamage": x["AverageDamage"] * k} for x in v for p, k in ((("Fissures", 1), ("Vines", .5)) if x["name"] == "A" else (("", 1),))] for n, v in sets.items()}
        self.assertEqual([(d["name"], d["part"], d["set"], d["hit"], d["over_time"]) for d in pob_calc.own_skills(sets, parts)],
                         [("A", "Fissures", 1, 50.04, 0), ("A", "Vines", 1, 25.02, 0), ("B", "", 2, 9, 0), ("Poison", "", 1, 0, 12.3)])


class Ways(unittest.TestCase):
    """start - 1 is allocated. N is reached over a or b (both two points), over c and d (three), and over e, which lies next to 1 as well."""

    def setUp(self):
        kinds = {"start": "start", "N": "notable", "X": "notable", "Z": "asc-start", "Y": "notable"}
        nodes = {k: {"n": k, "t": kinds.get(k, "normal"), "s": [], **({"a": "Druid1"} if k in "ZY" else {})} for k in ("start", "1", "a", "b", "c", "d", "e", "N", "X", "Z", "Y")}
        edges = [["start", "1"], ["1", "a"], ["1", "b"], ["a", "N"], ["b", "N"], ["1", "c"], ["c", "d"], ["d", "N"], ["a", "e"], ["1", "e"], ["e", "N"], ["N", "X"], ["Z", "Y"], ["1", "Y"]]
        for p in (mock.patch.object(server.tree, "compact", lambda: {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None)):
            p.start()
            self.addCleanup(p.stop)

    def test_every_way(self):
        w = server.tree.ways({"1"}, "start", 3)
        self.assertEqual(w["N"], [["a", "N"], ["b", "N"], ["e", "N"], ["c", "d", "N"]], "the shortest first, not a, e, N: whoever wants e begins there")
        self.assertEqual(w["X"], [["a", "N", "X"], ["b", "N", "X"], ["e", "N", "X"]])
        self.assertEqual(set(w), {"N", "X"}, "nothing of an ascendancy")
        self.assertEqual(server.tree.ways({"1"}, "start", 1), {})
        self.assertEqual(server.tree.ways({"1", "a", "N"}, "start", 3), {"X": [["X"]]})
        self.assertEqual(server.tree.ways(set(), "start", 3)["N"][0], ["1", "a", "N"], "a new character")

    def test_the_weapon_set_of_a_way(self):
        only, begin = server.tree.only_set, {"start"}
        self.assertEqual(only(["a", "N"], {"1": "set2"}, begin), 2)
        self.assertEqual(only(["a", "N"], {"1": "main"}, begin), None)
        self.assertEqual(only(["a"], {"1": "set1", "e": "set1"}, begin), 1)
        self.assertEqual(only(["a"], {"1": "set1", "e": "set2"}, begin), None, "you can get there with both")
        self.assertEqual(only(["a"], {"1": "set1", "e": "main"}, begin), None)
        self.assertEqual(only(["1"], {"a": "set1"}, begin), None, "from the start of the tree")
        self.assertEqual(only(["N"], {"1": "set1"}, begin), None, "no connection at all")

    def test_shortest_way(self):
        go = server.tree.shortest
        self.assertEqual(go({"1"}, {"start", "Z"}, "X"), ["a", "N", "X"])
        self.assertEqual(go({"1"}, {"start", "Z"}, "Y"), ["Y"], "from the start of the ascendancy, not over the tree")
        self.assertIsNone(go({"1"}, {"start", "Z"}, "X", 2))

    def test_passives_that_are_not_there_yet(self):
        """The “Paths Not Taken” of an Oracle only appear with “The Unseen Path”, others with some passives of their group. The app led every character over them."""
        nodes, go = server.tree.compact()["nodes"], server.tree.shortest
        nodes["a"]["u"], nodes["e"]["u"], nodes["X"]["u"] = ["Y"], ["Y", "b"], ["N"]
        w = server.tree.ways({"1"}, "start", 3)
        self.assertEqual(w, {"N": [["b", "N"], ["c", "d", "N"]], "X": [["b", "N", "X"]]}, "N is on the way to X")
        self.assertEqual(server.tree.ways({"1", "Y"}, "start", 2), {"N": [["a", "N"], ["b", "N"]]})
        self.assertEqual((go({"1"}, {"start", "Z"}, "N"), go({"1", "Y"}, {"start", "Z"}, "N")), (["b", "N"], ["a", "N"]))
        self.assertEqual((go({"1"}, {"start", "Z"}, "a"), go({"1"}, {"start", "Z"}, "X"), go({"1", "b", "N"}, {"start", "Z"}, "X")), (None, None, ["X"]))
        nodes["d"]["u"] = ["Y"]
        self.assertEqual(server.tree.ways({"1"}, "start", 3)["N"], [["b", "N"]], "nor in the middle of a way")

    def test_points_behind_one_of_a_weapon_set(self):
        """Path of Building 2 leaves out a main point there, and the app said that it “does not know 5 of your passives”."""
        nodes = {"1": "main", "a": "set1", "N": "main", "X": "main", "c": "set1"}
        self.assertEqual(set(server.tree.apart(nodes, {"start"})), {"N", "X"})
        self.assertEqual(server.tree.apart({**nodes, "b": "main"}, {"start"}), {}, "there is another way")
        c = {**CHARACTER, "quests": [], "tree": {"nodes": {**nodes, "Q": "main"}, "apart": {"N": "Big One", "X": "Other"}}}
        there = {"passives": ["1", "a", "c"], "class": "Druid", "ascendancy": "Oracle"}
        self.assertEqual(pob_calc.missing_parts(c, there), ["Behind a point of one weapon set your tree has other points, which the game does not allow: Big One; Other. Please correct your tree.",
                                                            "Path of Building 2 does not know 1 of your passives."])
        go = lambda current: server.tree.next_nodes(set(current), {"1", "a", "N", "X", "b"}, "start", "Z", kinds={**dict.fromkeys(("1", "N", "X", "b"), "main"), "a": "set1"})  # noqa: E731
        self.assertEqual((go({"1", "a"}), go({"1", "a", "b"})), (["b", "N", "X"], ["N", "X"]), "“What next?” does not name one that cannot be there")

    def test_next_points_that_are_not_there_yet(self):
        go = lambda *current, free=1: server.tree.next_nodes(set(current), {"1", "a", "N", "c", "d", "Y"}, "start", "Z", free=free)  # noqa: E731
        self.assertEqual((go("1"), go("1", free=0)), (["Y", "a", "N", "d", "c"], ["a", "N", "d", "c", "Y"]))
        server.tree.compact()["nodes"]["a"]["u"] = ["X"]
        self.assertEqual(go("1", "Y"), ["c", "d", "N", "a"], "never lost: more can be missing in this tree")
        server.tree.compact()["nodes"]["a"]["u"] = ["Y"]
        self.assertEqual((go("1"), go("1", free=0)), (["Y", "a", "N", "d", "c"], ["c", "d", "N", "Y", "a"]), "after what makes it appear")


class Exchange(unittest.TestCase):
    """Which allocated passives can be taken back: start - a - b - c with d on b, and a circle e, f on start."""

    def setUp(self):
        edges = [["start", "a"], ["a", "b"], ["b", "c"], ["b", "d"], ["start", "e"], ["e", "f"], ["f", "start"], ["c", "way"]]
        for p in (mock.patch.object(server.tree, "compact", lambda: {"nodes": {}, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None)):
            p.start()
            self.addCleanup(p.stop)

    def test_branches(self):
        nodes, f = set("abcdef"), frozenset
        found = server.tree.branches(nodes, {"start"}, nodes, 9)
        self.assertEqual(set(found), {f("a" "bcd"), f("bcd"), f("c"), f("d"), f("e"), f("f")}, "with everything that would lose its connection")
        self.assertEqual(set(server.tree.branches(nodes, {"start"}, nodes, 2)), {f("c"), f("d"), f("e"), f("f")})
        self.assertEqual(set(server.tree.branches(nodes | {"way"}, {"start"}, nodes, 9)), {f("d"), f("e"), f("f")}, "the way to the new passive needs a, b and c")
        self.assertEqual(set(server.tree.branches(nodes, {"start"}, nodes - {"d"}, 9)), {f("c"), f("e"), f("f")}, "d must stay, and so what holds it")

    def test_points_of_a_weapon_set_do_not_hold_the_others(self):
        """In this ring c is next to a and to s, and s only counts for weapon set 1. Without a, c would hang on s, which the game does not allow. The app offered a alone."""
        kinds, f = {"a": "main", "b": "main", "c": "main", "s": "set1"}, frozenset
        edges = [["start", "a"], ["a", "c"], ["c", "s"], ["s", "b"], ["b", "start"]]
        with mock.patch.object(server.tree, "compact", lambda: {"nodes": {}, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None):
            self.assertEqual(set(server.tree.branches(set(kinds), {"start"}, set("abc"), 9, kinds)), {f("ac"), f("b"), f("c")})
            self.assertEqual(server.tree.cheapest(set(kinds), {"start"}, {f("ac"): 1, f("b"): 3, f("c"): 2}, 1, kinds=kinds), [f("ac")])
            self.assertEqual(server.tree.connected({"c", "s"}, {"start", "b"}, {**kinds, "c": "set1"}), {"start", "b", "c", "s"}, "the same weapon set")
            self.assertEqual(server.tree.connected({"c", "s"}, {"start", "b"}, {**kinds, "c": "set2"}), {"start", "b", "s"})

    def test_passives_that_need_others(self):
        """d is only there while b is allocated: without b it goes as well, although it hangs on c."""
        f, edges = frozenset, [["start", "a"], ["a", "b"], ["start", "c"], ["c", "d"]]
        loss, whole = {f("b"): 1.0, f("d"): 2.0, f("ab"): 5.0, f("cd"): 4.0}, set("abcd")
        for u, need, best in (([], 1, [f("b")]), (["b"], 1, [f("d")]), (["b"], 2, [f("b"), f("d")]), (["x"], 1, [f("b")])):  # x is missing in the tree: then nobody knows
            with mock.patch.object(server.tree, "compact", lambda u=u: {"nodes": {"d": {"u": u}}, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None):
                self.assertEqual(server.tree.cheapest(whole, {"start"}, loss, need, 0), best, (u, need))

    def test_free_passives_bring_no_point_back(self):
        f, edges = frozenset, [["start", "a"], ["a", "b"], ["a", "c"]]
        loss = {f("b"): .5, f("c"): 4.0, f("abc"): 9.0}
        for free, need, best in (("", 1, [f("b")]), ("b", 1, [f("c")]), ("b", 2, [f("abc")]), ("bc", 1, [f("abc")]), ("bc", 2, None)):
            with mock.patch.object(server.tree, "compact", lambda free=free: {"nodes": {k: {"f": 1} for k in free}, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None):
                self.assertEqual(server.tree.cheapest(set("abc"), {"start"}, loss, need, 0), best, (free, need))

    def test_cheapest(self):
        f, c = frozenset, lambda loss, need: server.tree._least(loss, need, need + 2)
        loss = {f("abcd"): 9.0, f("bcd"): 5.0, f("c"): 1.0, f("d"): 4.5, f("e"): 2.0, f("f"): 3.0}
        self.assertEqual(c(loss, 1), [f("c")])
        self.assertEqual(set(c(loss, 2)), {f("c"), f("e")})
        self.assertEqual(set(c(loss, 4)), {f("bcd"), f("c")} - {f("c")} | {f("e")}, "never a group and a part of it")
        self.assertIsNone(c(loss, 7))
        self.assertEqual(c({f("a"): 5.0, f("bc"): 1.0}, 1), [f("bc")], "one more than needed if that is better")

    def test_against_every_combination(self):
        import itertools
        import random
        rng = random.Random(3)
        for _ in range(60):
            groups, k = [], 0
            for _ in range(rng.randint(1, 3)):  # chains of groups inside each other, with side branches
                chain = []
                for _ in range(rng.randint(1, 3)):
                    chain = [*chain, k]
                    k += 1
                    groups.append(frozenset(chain))
                    if rng.random() < .4:
                        chain, side = [*chain, k], frozenset([k])
                        k += 1
                        groups.append(side)
            groups = list(dict.fromkeys(groups))
            loss, need = {g: rng.randint(-3, 9) / 2 for g in groups}, rng.randint(1, 5)
            fits = [x for n in range(1, len(groups) + 1) for x in itertools.combinations(groups, n)
                    if len(frozenset().union(*x)) == sum(map(len, x)) and need <= sum(map(len, x)) <= need + 2]
            got = server.tree._least(loss, need, need + 2)
            if not fits:
                self.assertIsNone(got)
                continue
            self.assertAlmostEqual(sum(loss[g] for g in got), min(sum(loss[g] for g in x) for x in fits))

    def test_a_search_that_would_never_end(self):
        """In two rings every second passive is cheap, but two of them take the one between them along. The page asks for the same again whenever it draws."""
        names, tree, asked = "abcdefghijkl", server.tree, []
        edges, loss = [["start", "a"], *map(list, zip(names, names[1:])), ["l", "start"], ["start", "f"]], {frozenset(k): 10.0 if i % 2 else 1.0 for i, k in enumerate(names)}
        ask = lambda need: tree.cheapest(set(names), {"start"}, dict(loss), need, 0)  # noqa: E731
        with mock.patch.object(tree, "compact", lambda: {"nodes": {}, "edges": edges}), mock.patch.object(tree, "_GRAPH", None), mock.patch.object(tree, "_least", side_effect=tree._least) as tried:
            best, n = ask(5), tried.call_count
            self.assertEqual((sum(loss[g] for g in best), n > 8), (23.0, True))
            self.assertEqual((ask(5), tried.call_count), (best, n), "the last answer is kept")
            with mock.patch.object(tree, "TRIES", 5):
                for _ in range(2):
                    with self.assertRaises(tree.TooManyWays):
                        ask(3)
            self.assertEqual(tried.call_count, n + 5, "it gives up after five, and does not try again")
            with mock.patch.object(tree, "_cheapest", lambda *question: (time.sleep(.2), asked.append(1), [])[2]):
                threads = [threading.Thread(target=ask, args=(2,)) for _ in range(3)]
                [t.start() for t in threads]
                [t.join() for t in threads]
            self.assertEqual(len(asked), 1, "who asks the same at the same time waits for the answer")

    def test_every_branch_is_only_calculated_once(self):
        """Twelve passives in a row with two more next to each. The cheapest choice in a branch was looked for again with every number of points from the others: three times as often with every passive of the row."""
        groups, inside = [], frozenset()
        for i in range(12):
            side = [frozenset([f"{i}{x}"]) for x in "ab"]
            inside = inside.union(str(i), *side)
            groups += [*side, inside]
        loss = {g: 2 * len(g) if len(g) > 1 else 1 + i / 100 for i, g in enumerate(groups)}  # the ones next to the first passives are the cheapest
        with mock.patch.object(server.tree, "points", side_effect=len) as asked:
            got = server.tree._least(loss, 10, 12)
        self.assertEqual((set(got), asked.call_count), ({g for g in groups if len(g) == 1 and int(min(g)[:-1]) < 5}, len(groups)))

    def test_what_is_lost_with_a_passive(self):
        """It is what cannot be reached any more without it. Also with rings, weapon sets and passives that have no connection at all."""
        import random
        rng = random.Random(5)
        for _ in range(150):
            names = "abcdefghijkl"[:rng.randint(3, 12)]
            edges = [["start" if not i or rng.random() < .2 else rng.choice(names[:i]), k] for i, k in enumerate(names)] + [rng.sample(["start", *names], 2) for _ in range(rng.randint(0, 4))]
            kinds, begin = {k: "main" if rng.random() < .8 else rng.choice(["set1", "set2"]) for k in names}, {"start"}
            nodes, removable, most = {k for k in names if rng.random() < .9}, {k for k in names if rng.random() < .9}, rng.randint(1, 12)
            with mock.patch.object(server.tree, "compact", lambda edges=edges: {"nodes": {}, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None):
                lost = {k: frozenset(nodes - server.tree.connected(nodes - {k}, begin, kinds)) for k in removable & nodes}
                self.assertEqual(set(server.tree.branches(nodes, begin, removable & nodes, most, kinds)), {g for g in lost.values() if len(g) <= most and g <= removable}, (edges, kinds, nodes))

    def test_against_every_combination_in_rings(self):
        """Any passive of a ring can go alone, two of them cut off the ones between them. Some must stay, and some are only there with others."""
        import itertools
        import random
        rng, results = random.Random(8), []
        for _ in range(300):
            names = "abcdefghi"[:rng.randint(4, 9)]
            edges = [["start" if not i or rng.random() < .3 else rng.choice(names[:i]), k] for i, k in enumerate(names)] + [rng.sample(["start", *names], 2) for _ in range(rng.randint(1, 3))]
            cost, need = {k: rng.choice([-1, 0, 1, 2, 3, 5, 8, 13]) / 2 for k in names}, rng.randint(1, 4)
            kinds = {k: "main" if rng.random() < .85 else rng.choice(["set1", "set2"]) for k in names}
            nodes = {k: {"u": rng.sample([x for x in names if x != k], rng.randint(1, 2))} for k in names if rng.random() < .15}
            with mock.patch.object(server.tree, "compact", lambda edges=edges, nodes=nodes: {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None):
                whole = server.tree.connected(set(names), {"start"}, kinds) - {"start"}
                free = {k for k in whole if kinds[k] == "main" and rng.random() < .85}
                there = {k: set(v["u"]) for k, v in nodes.items() if k in whole and whole.issuperset(v["u"])}
                fits = [x for n in range(need, need + 3) for x in map(set, itertools.combinations(sorted(free), n)) if server.tree.connected(whole - x, {"start"}, kinds) == {"start", *whole} - x
                        and not any(u & x for k, u in there.items() if k not in x)]
                got = server.tree.cheapest(whole, {"start"}, {g: sum(cost[k] for k in g) for g in server.tree.branches(whole, {"start"}, free, need + 2, kinds)}, need, kinds=kinds)
            self.assertEqual(got is None, not fits, (edges, free, need))
            if fits:
                self.assertIn(set().union(*got), fits, (edges, free, need))
                self.assertEqual(sum(map(len, got)), len(set().union(*got)), "every passive once")
                self.assertAlmostEqual(sum(cost[k] for g in got for k in g), min(sum(cost[k] for k in x) for x in fits), msg=(edges, free, need, cost))
            results.append(bool(fits))
        self.assertGreater(min(map(results.count, (True, False))), 10)

    def test_worth(self):
        effect = lambda **k: {"skills": [{"name": "A", "minion": False, "hit": 10.0, "speed": 0.0, "over_time": None, **k}, {"name": "B", "minion": False, "hit": 0.0, "speed": 0.0, "over_time": None}], "defence": [], "other": []}  # noqa: E731
        self.assertEqual((pob_calc.worth(effect(), "A"), pob_calc.worth(effect())), (10.0, 5.0))
        self.assertLess(pob_calc.worth(effect(cost=15.0), "A"), 10)
        self.assertLess(pob_calc.worth({**effect(), "other": [{"key": "mana_regen", "percent": -40.0}]}, "A"), 1, "regeneration is not for nothing")
        for had, gets in ((3, 20), (30, 20), (30, -20)):  # the same for everybody with this Life, however little it was before
            other = pob_calc.other_changes({"Life": 1600, "LifeRegenRecovery": had}, {"Life": 1600, "LifeRegenRecovery": had + gets})
            self.assertEqual(pob_calc.worth({"skills": [], "defence": [], "other": other}), gets / 4)
        other = pob_calc.other_changes({"Life": 1, "LifeRegenRecovery": 3}, {"Life": 1, "LifeRegenRecovery": 23})
        self.assertEqual(pob_calc.worth({"skills": [], "defence": [], "other": other}), 0, "Chaos Inoculation")
        self.assertLess(pob_calc.worth({**effect(), "skills": [{"name": "A", "minion": False, "set": 1, "works": False}]}), -50)

    def test_what_the_numbers_do_not_show(self):
        K = {"1": {"t": "notable", "s": ["10% increased Damage", "20% increased Damage while you have Arcane Surge"]}, "2": {"t": "normal", "s": ["Shades are nice"]}, "3": {"t": "attribute", "s": ["+5 to any Attribute"]},
             "4": {"t": "normal", "s": ["5% increased Cast Speed when on Full Life"]}}
        some, none = {"skills": [{"hit": 3.0}], "defence": [], "other": []}, {"skills": [{"hit": 0.0}], "defence": [], "other": []}
        self.assertEqual(server.not_shown(["1", "3", "4"], K, {}, dict.fromkeys(K, some)), ["20% increased Damage while you have Arcane Surge"])
        self.assertEqual(server.not_shown(["2"], K, {"2": ["Shades are nice"]}, {"2": some}), ["Shades are nice"])
        self.assertEqual(server.not_shown(["5"], {"5": {"t": "normal", "s": ["More Damage", "Nothing for Spells,\nbut Shades"]}}, {"5": ["but Shades"]}, {"5": some}), ["Nothing for Spells,\nbut Shades"], "only one line of the value")
        self.assertEqual(server.not_shown(["1", "2", "3"], K, {}, dict.fromkeys(K, none)), ["10% increased Damage", "20% increased Damage while you have Arcane Surge", "Shades are nice"], "nothing changes, so nothing is known")
        self.assertEqual(server.not_shown(["1", "2"], K, {}, {"1": some, "2": none}), ["20% increased Damage while you have Arcane Surge", "Shades are nice"], "one of them has an effect, and that says nothing about the other")

    def test_lines_that_need_something_first(self):
        """37 kinds of them in the tree of 0.5 were taken for lines without a condition."""
        for line, needs in (("Triggered Spells deal 20% increased Spell Damage", True), ("20% increased Melee Damage with Hits on targets within 3 metres", True), ("Empowered Attacks deal 30% increased Damage", True),
                            ("Invocated Spells deal 20% increased Damage", True), ("Enemies you Curse have -5% to Chaos Resistance", True), ("Enemies Frozen by you take 20% increased Cold Damage", True),
                            ("Your Strikes are Vampirically Boosted once every 4 seconds", True), ("10% increased Stun Threshold during Empowered Attacks", True), ("Recover 3% of maximum Life on Killing a Poisoned Enemy", True),
                            ("10% increased Magnitude of Poison you inflict on targets that are not Poisoned", True), ("25% of Damage from Hits is taken from your nearest Totem's Life before you", True),
                            ("10% increased Damage", False), ("10% increased Magnitude of Poison you inflict", False), ("20% increased Totem Damage", False), ("Damage Penetrates 6% of Enemy Elemental Resistances", False),
                            ("15% increased Freeze Duration on Enemies", False), ("+1 to maximum number of Summoned Totems", False), ("3% increased Movement Speed", False)):
            self.assertEqual(bool(server._CONDITION.search(line)), needs, line)


class Calculating(unittest.TestCase):
    def setUp(self):
        self.process = type("P", (Pretended,), {"asked": [], "started": 0})
        for p in (mock.patch.object(pob_calc, "Process", self.process), mock.patch.object(pob_calc, "version", lambda f: "0.27.0"), mock.patch.object(pob_calc, "IDLE_S", .2),
                  mock.patch.object(pob_calc, "free_memory", lambda: 8000)):
            p.start()
            self.addCleanup(p.stop)
        self.reports = []
        self.c = pob_calc.Calculator(lambda: None, self.reports.append)
        self.addCleanup(self.c.stop)

    def asked(self, gear=None, **change):
        return pob_calc.Asked(Path("x"), {**CHARACTER, **change}, {"ring1": RING, "weapon": STAFF} if gear is None else gear, "None")

    def until(self, question):
        end = time.monotonic() + 3
        while (r := question()) is None and time.monotonic() < end:
            time.sleep(.005)
        return r

    def test_a_character_who_wears_nothing(self):
        """A new one. The bridge sends an empty table as a list, and the app said that Path of Building 2 does not start."""
        for gear, lost, problem in (({}, "", []), ({"ring1": RING}, "Ring 1", ["Ring 1: Path of Building 2 does not have"])):
            with self.subTest(gear=gear), mock.patch.object(self.process, "lost", lost):
                known = self.until(lambda: self.c.character(self.asked(gear)))
                self.assertEqual(([x[:len(problem[0])] for x in known["problems"]] if problem else known["problems"], self.reports), (problem, []))

    def test_an_item(self):
        a = self.asked()
        self.assertIsNone(self.c.item(a, "ring2", RING), "it never waits")
        r = self.until(lambda: self.c.item(a, "ring2", RING))
        self.assertEqual(r["skills"], [{"name": "Entangle", "minion": False, "set": 1, "hit": 0.0, "speed": 20.0, "over_time": None}])
        self.assertEqual(r["defence"], [{"key": "fire", "before": 1111, "after": 1000, "percent": -10.0}])
        known = self.c.character(a)
        self.assertEqual((known["problems"], known["version"]), ([], "0.27.0"))
        self.assertEqual(known["notes"], ["Path of Building 2 does not know these gems, they are not counted: Ice <Shot>.",
                                          "Lines of your passives that Path of Building 2 does not count: Something of an allocated passive"])
        n = len(self.process.asked)
        self.c.item(a, "ring2", RING), self.c.character(a)
        self.assertEqual((len(self.process.asked), [x[0] for x in self.process.asked].count("load")), (n, 1), "the same question is not calculated again")

    def test_replaced_while_it_calculates(self):
        """The updater of Path of Building 2 does not wait for the app. The old numbers were then compared with those of the new one, and nothing calculated them again."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        manifest, real, changes = folder / "manifest.xml", self.process.ask, []
        self.c.on_change = lambda: changes.append(1)
        for name, new_version, breaks in (("another version", "0.28.0", False), ("the same one again", "0.27.0", False), ("half of the files do not fit", "0.28.0", True)):
            with self.subTest(name), mock.patch.object(pob_calc, "version", lambda f: manifest.read_text()):
                manifest.write_text("0.27.0")
                os.utime(manifest, (1e9, 1e9))
                ask_for = lambda: pob_calc.Asked(folder, CHARACTER, {"ring1": RING, "weapon": STAFF}, "None")  # noqa: E731
                a, update = ask_for(), []
                self.until(lambda: self.c.character(a))
                self.until(lambda: self.c.item(a, "ring2", STAFF))
                started = self.process.started

                def ask(p, command, *arguments):
                    answer = real(p, command, *arguments)
                    if command == "item" and not update:
                        update.append(1)
                        manifest.write_text(new_version)  # noqa: B023 - used right away
                        if breaks:  # noqa: B023
                            raise pob_calc.Gone("attempt to index a nil value")
                    return answer
                changes.clear()
                with mock.patch.object(self.process, "ask", ask):
                    self.assertIsNone(self.c.item(a, "ring2", RING))
                    self.until(lambda: changes or None)
                    self.assertEqual((self.c.results, self.c.characters, self.c.jobs, self.reports), ({}, {}, {}, []), "nothing of it is left, and it is no error of the program")
                    b = ask_for()
                    self.assertEqual(b.key == a.key, new_version == "0.27.0")
                    self.assertEqual(self.until(lambda: self.c.item(b, "ring2", RING))["skills"][0]["speed"], 20.0)
                self.assertEqual(self.process.started, started + 1)
                self.c.stop()

    def test_switched_off_and_on_while_it_calculates(self):
        """stop() ends the process. That is not a program that does not start, and the same question can be there again by then."""
        a, busy, ended, real = self.asked(), threading.Event(), threading.Event(), self.process.ask

        def ask(process, command, *arguments):
            if not busy.is_set():
                busy.set()
                ended.wait(3)
                raise pob_calc.Gone("the process has ended with code 1: ")
            return real(process, command, *arguments)
        with mock.patch.object(self.process, "ask", ask):
            self.c.character(a)
            self.assertTrue(busy.wait(3))
            self.c.stop()
            self.c.character(a)
            ended.set()
            known = self.until(lambda: self.c.character(a))
        self.assertEqual((known["problems"], self.reports), ([], []))

    def test_a_weapon_is_loaded_as_a_new_character(self):
        a = self.asked()
        r = self.until(lambda: self.c.item(a, "weapon", WAND, {"ring1": RING, "weapon": WAND}))
        self.assertEqual((r["skills"][0]["hit"], r["skills"][0]["enemy"]), (-50.0, -70.0))
        self.assertEqual([x[0] for x in self.process.asked], ["load", "skills", "parts", "ignored", "load", "skills"])
        self.until(lambda: self.c.item(a, "ring2", RING))
        self.assertEqual([x[0] for x in self.process.asked][6:], ["load", "item"], "the old weapon is back before the next item")

    def test_an_item_that_grants_a_skill_is_loaded_too(self):
        """Path of Building 2 only adds such a skill, for example a herald, when it loads a character. It stays there without the item."""
        grants = RING.replace("Item Level: 40", "Item Level: 40\n--------\nGrants Skill: Level 12 Herald of Thunder")
        for name, worn, new, how in (("put on", RING, grants, ["item", "load", "skills"]), ("taken off", grants, RING, ["item", "load", "skills"]), ("neither", RING, STAFF, ["item"])):
            with self.subTest(name):
                a = self.asked({"ring1": worn})
                self.until(lambda: self.c.character(a))
                self.process.asked.clear()
                r = self.until(lambda: self.c.item(a, "ring1", new))
                self.assertEqual(([x[0] for x in self.process.asked], r["skills"][0]["hit"]), (how, 0.0))

    def test_a_skill_for_empty_hands(self):
        """It is off in the set with the weapons. The other one is empty, but that is the one it is used with. Nobody needs it for anything else."""
        def ask(p, command, *arguments):
            r = type(p).real(p, command, *arguments)
            if command != "skills":
                return r
            spell, fist = r["skills"][0], {**r["skills"][0], "name": "Boneshatter", "off": arguments[0] in sets[:-1] or not self.fists}
            return {"skills": [spell, fist]}
        self.process.real, self.fists = self.process.ask, True
        with mock.patch.object(self.process, "ask", ask):
            for hands, sets in (("weapon",), [1, 2]), (("weapon2",), [2, 1]), (("weapon", "weapon3"), [1, 3, 2]), (("weapon3",), [3, 1]):  # the last one is the empty set
                with self.subTest(hands):
                    known = self.until(lambda hands=hands: self.c.character(self.asked({h: STAFF for h in hands})))
                    self.assertEqual((known["problems"], list(known["sets"])), ([], sets), "everything else stays with the weapons")
                    changes = pob_calc.skill_changes(known["sets"], known["sets"])
                    self.assertEqual({x["name"]: x["set"] for x in changes}, {"Entangle": sets[0], "Boneshatter": sets[-1]})
                    self.assertEqual((list(known["parts"]), list(known["stats_of"])), (sets,) * 2)
            self.fists = False
            self.assertEqual(list(self.until(lambda: self.c.character(self.asked({"weapon": STAFF, "ring1": RING})))["sets"]), [1], "a skill that works with nothing")

    def test_weapons_only_in_the_second_set(self):
        """The panel of the game belongs to the first set. What changes has to be compared with the same set, otherwise the weapons themselves count as a change."""
        def ask(p, command, *arguments):
            r = type(p).real(p, command, *arguments)
            if command == "load":
                r["passives"] = [*r["passives"], "8"]
            if command == "nodes" and arguments[1] == "8":  # it grants a skill, so the character is loaded with it
                r["grants"] = True
            return {**r, "stats": {**r["stats"], "Life": 950, "FireMaximumHitTaken": 2000}} if arguments[:1] == (2,) and "stats" in r else r
        self.process.real, self.process.item_stats = self.process.ask, STATS
        grants = RING.replace("Item Level: 40", "Item Level: 40\n--------\nGrants Skill: Level 12 Herald of Thunder")
        with mock.patch.object(self.process, "ask", ask):
            a = self.asked({"ring1": RING, "weapon2": STAFF})
            known = self.until(lambda: self.c.character(a))
            self.assertEqual((known["problems"], known["stats"]["Life"], known["stats_of"][2]["Life"]), ([], 900, 950))
            for text in (RING, grants):
                self.assertEqual(self.until(lambda text=text: self.c.item(a, "ring1", text))["defence"], [], "the same ring again")
            for what in (("like", ("ring1", RING)), ("like", ("weapon2", STAFF)), ("nodes", ()), ("nodes", ("7",)), ("nodes", ("8",))):
                after = self.until(lambda what=what: self.c.more(a, *what))
                for only in (None, 2):
                    effect = server.pob_effect(known, after, only)
                    self.assertEqual([d["key"] for d in effect["defence"]], ["physical"] if "7" in what[1] else [], (what, only))

    def test_a_weapon_for_the_empty_first_set(self):
        """It was compared with bare hands: every skill “works with this weapon”. The Character tab shows the numbers of the second set."""
        better, real = STAFF.replace("30(26-34)%", "34(26-34)%"), self.process.ask

        def ask(p, command, *arguments):
            r = real(p, command, *arguments)
            if command == "skills" and arguments[0] == 1:
                r = {**r, "skills": [{**x, "off": not p.new, "AverageDamage": 200} for x in r["skills"]]}
            if command == "load":
                p.new = "34(26-34)%" in arguments[0]
            stats = {"PhysicalMaximumHitTaken": 1200 if command == "load" and p.new else 1000 if command == "nodes" and arguments[0] == 2 else 500}
            return {**r, "stats": {**r["stats"], **stats}} if "stats" in r else r
        self.process.new = False
        with mock.patch.object(self.process, "ask", ask):
            a = self.asked({"weapon2": STAFF})
            known = self.until(lambda: self.c.character(a))
            self.assertEqual((known["problems"], list(known["sets"])), ([], [2]))
            r = self.until(lambda: self.c.item(a, "weapon", better, {"weapon2": STAFF, "weapon": better}))
            self.assertEqual((r["against"], any("works" in s for s in r["skills"])), (2, False))
            self.assertEqual([(d["key"], d["before"], d["after"]) for d in r["defence"] if d["key"] == "physical"], [("physical", 1000, 1200)])
        self.c.stop()
        a = self.asked({"weapon": STAFF, "weapon2": STAFF})
        self.assertNotIn("against", self.until(lambda: self.c.item(a, "weapon", better, {"weapon": better, "weapon2": STAFF})))
        text = server.pob_text({"variants": [{"slot_label": "Weapon", "pob": {"skills": [], "defence": [], "not_counted": [], "against": 2}}]})
        self.assertIn("compared with the weapons of set 2", text)

    def test_an_item_for_the_second_set_if_it_is_the_only_one(self):
        """What it does for the largest hits, as for a character with the same weapons in the first set. With weapons in both sets the hits are those of the first one."""
        better, real = STAFF.replace("30(26-34)%", "34(26-34)%"), self.process.ask

        def ask(p, command, *arguments):
            if command == "load":
                p.better = "34(26-34)%" in arguments[0]
            r = real(p, command, *arguments)
            return {**r, "stats": {**r["stats"], "Life": 950, "PhysicalMaximumHitTaken": 1100 if p.better else 1050}} if command == "nodes" and arguments[0] == 2 else r
        with mock.patch.object(self.process, "ask", ask):
            for worn, text, change in (({"weapon2": STAFF}, better, [("physical", 4.8)]), ({"weapon2": STAFF}, STAFF, []), ({"weapon": STAFF, "weapon2": STAFF}, better, [])):
                a = self.asked({"ring1": RING, **worn})
                self.assertEqual(self.until(lambda a=a: self.c.character(a))["problems"], [])
                r = self.until(lambda a=a, text=text, worn=worn: self.c.item(a, "weapon2", text, {"ring1": RING, **worn, "weapon2": text}))
                self.assertEqual([(d["key"], d["percent"]) for d in r["defence"]], change, (list(worn), text == better))

    def test_spirit_of_the_set_with_the_weapons(self):
        """A sceptre can bring it. The first set is empty here, so what is left there says nothing."""
        real = self.process.ask
        for worn, left, short in (({"weapon2": STAFF}, {1: -30, 2: 70}, False), ({"weapon2": STAFF}, {1: 10, 2: -5}, True), ({"weapon": STAFF}, {1: -30}, True), ({"weapon": STAFF, "weapon2": STAFF}, {1: 0, 2: -5}, False)):
            def ask(p, command, *arguments, left=left):
                r = real(p, command, *arguments)
                n = 1 if command == "load" else arguments[0] if command == "nodes" else None
                return {**r, "stats": {**r["stats"], "SpiritUnreserved": left[n]}} if n else r
            with self.subTest(worn=list(worn), left=left), mock.patch.object(self.process, "ask", ask):
                self.c.stop()
                known = self.until(lambda worn=worn: self.c.character(self.asked(worn)))
                self.assertEqual((known["problems"], any("more Spirit than you have" in x for x in known["notes"])), ([], short))

    def test_a_passive_that_grants_a_skill_is_loaded_too(self):
        """If it has no connection to the others, Path of Building 2 leaves it out. Then the answer is the one without the skill."""
        real, a = self.process.ask, self.asked()

        def ask(p, command, *arguments):
            r = real(p, command, *arguments)
            if command == "load":
                p.nodes = pob_code.passives(pob_code.read(arguments[0])["trees"][0])["nodes"]
                r["passives"] = [k for k in p.nodes if k != "8"]
            if command == "skills" and "7" in p.nodes:
                r["skills"][0]["AverageDamage"] = 300
            return {**r, "grants": True} if command == "nodes" else r
        with mock.patch.object(self.process, "ask", ask):
            for ids, damage in ((("7",), 300), (("8",), 105), (("-12",), 100)):
                with self.subTest(ids):
                    self.assertEqual(self.until(lambda ids=ids: self.c.more(a, "nodes", ids))["sets"][1][0]["AverageDamage"], damage)
            self.until(lambda: self.c.item(a, "ring2", RING))
        self.assertEqual([x[0] for x in self.process.asked][-2:], ["load", "item"], "the character is as before again")

    def test_refused(self):
        for name, change, reason in (("values", {"stats": {**STATS, "Life": 945}}, "Life: 900 in the game, 945 in Path of Building 2"),
                                     ("item", {"lost": "Ring 1"}, "Ring 1: Path of Building 2 does not have “the whole item”.")):
            with self.subTest(name), mock.patch.multiple(self.process, **change):
                a = self.asked()
                self.assertEqual(self.until(lambda: self.c.character(a))["problems"], [reason])
                self.assertEqual(self.c.item(a, "ring2", RING), {"refused": True})
                self.c.stop()
        with mock.patch.object(pob_calc, "item_problems", lambda text, there: ["+1 to Life", "Something new"]):
            a = self.asked()
            self.assertIn("Ring 1: Path of Building 2 does not have “+1 to Life; Something new”.", self.until(lambda: self.c.character(a))["problems"], "one pair of quotation marks: they are different in every language")
            self.c.stop()

    def test_stopped_when_the_answer_is_there(self):
        """The same question comes again right after it. It got the answer from before, for example the one of the folder that was chosen until then."""
        a, real, stopped = self.asked(), self.c._calculate, []

        def calculate(*job, **more):
            result = real(*job, **more)
            if not stopped:
                stopped.append(result)
                self.c.stop()
                self.process.stats = {**STATS, "Life": 945}
                self.assertIsNone(self.c.character(a), "everything is forgotten")
            return result
        with mock.patch.object(self.c, "_calculate", calculate), mock.patch.object(self.process, "stats", STATS):
            self.c.character(a)
            self.until(lambda: stopped or None)
            self.assertEqual(stopped[0]["problems"], [])
            self.assertEqual(self.until(lambda: self.c.character(a))["problems"], ["Life: 900 in the game, 945 in Path of Building 2"])

    def test_a_charm_without_a_slot(self):
        """Path of Building 2 takes off the charms above the slots it counts, for example while the reward of a quest is not chosen. That changes no number: it only counts charms that are switched on."""
        charm = "Item Class: Charms\nRarity: Normal\nRuby Charm\n--------\nLasts 4 Seconds\n--------\nItem Level: 40\n--------\nUsed when you take Fire damage from a Hit"
        for slot, problems in (("charm4", []), ("charm3", ["Charm 3: Path of Building 2 does not have “the whole item”."])):
            with self.subTest(slot), mock.patch.object(self.process, "lost", pob_calc.SLOTS[slot]):
                a = self.asked({"ring1": RING, slot: charm})
                self.assertEqual(self.until(lambda a=a: self.c.character(a))["problems"], problems)
                self.c.stop()

    def test_the_panel_is_older_than_the_gear(self):
        """With other gear the values are different. Then the character of that time decides whether the numbers can be believed."""
        then = {"character": {k: v for k, v in CHARACTER.items() if k != "sync"} | {"level": 39}, "gear": {"ring1": RING}}
        real, levels = self.process.ask, []

        def ask(p, command, *arguments):
            if command == "load":
                levels.append(pob_code.read(arguments[0])["level"])
                return real(p, command, *arguments) | ({"stats": {**STATS, "Life": 930}} if levels[-1] == 40 else {})
            return real(p, command, *arguments)
        with mock.patch.object(self.process, "ask", ask):
            self.assertEqual(self.until(lambda: self.c.character(self.asked()))["problems"], ["Life: 900 in the game, 930 in Path of Building 2"])
            known = self.until(lambda: self.c.character(self.asked(then=then)))
        self.assertEqual((known["problems"], known["same_since"], levels), ([], "2026-12-20 10:00:00", [40, 39]))

    def test_passives_of_one_weapon_set(self):
        """Behind a point of weapon set 2 a passive changes nothing in weapon set 1."""
        a = self.asked({"weapon": STAFF, "weapon2": WAND})
        known = self.until(lambda: self.c.character(a))
        for ids, damage, first, second in ((("7",), {1: 105, 2: 105}, 1010, 1010), (("7:2",), {1: 100, 2: 105}, 1000, 1010), (("7:2", "8:2"), {1: 100, 2: 110}, 1000, 1020),
                                           (("7:1", "8"), {1: 110, 2: 105}, 1020, 1010), (("-12",), {1: 95, 2: 95}, 990, 990)):
            with self.subTest(ids):
                r = self.until(lambda ids=ids: self.c.more(a, "nodes", ids))
                self.assertEqual({n: s[0]["AverageDamage"] for n, s in r["sets"].items()}, damage)
                self.assertEqual((r["stats"]["PhysicalMaximumHitTaken"], r["stats_of"][2]["PhysicalMaximumHitTaken"]), (first, second))
                defence = [[d["percent"] for d in server.pob_effect(known, r, only)["defence"]] for only in (None, 2)]
                self.assertEqual(defence, [[(x - 1000) / 10] if x != 1000 else [] for x in (first, second)])

    def test_items_come_before_passives(self):
        a, order = self.asked(), []
        self.until(lambda: self.c.character(a))
        real = self.process.ask
        with mock.patch.object(self.process, "ask", lambda p, c, *x: order.append(c) or time.sleep(.02) or real(p, c, *x)):
            for k in range(5):
                self.c.more(a, "nodes", (str(k),))
            self.c.item(a, "ring2", RING)
            self.until(lambda: self.c.item(a, "ring2", RING))
            self.assertLessEqual(order.index("item"), 2, "not after all the passives")
            r = [self.until(lambda k=k: self.c.more(a, "nodes", (str(k),))) for k in range(5)]
        self.assertEqual({x["stats"]["PhysicalMaximumHitTaken"] for x in r}, {1010})

    def test_a_changed_character_does_not_wait_for_the_old_one(self):
        a, b = self.asked(), self.asked(level=41)
        self.c.more(a, "nodes", ("1",)), self.c.more(a, "nodes", ("2",))
        self.c.more(b, "nodes", ("1",))
        with self.c.lock:
            self.assertLessEqual(sum(k[0] == a.key for k in self.c.jobs), 1, "only what is being calculated right now")
        self.assertEqual(self.until(lambda: self.c.more(b, "nodes", ("1",)))["sets"][1][0]["AverageDamage"], 105)

    def test_passives_and_supports_do_not_reload_the_loot(self):
        a, calls = self.asked(), []
        self.until(lambda: self.c.character(a))
        end = time.monotonic() + 3
        while self.c.jobs and time.monotonic() < end:
            time.sleep(.005)
        time.sleep(.05)
        self.c.on_change = lambda: calls.append(1)
        self.until(lambda: self.c.more(a, "nodes", ("1",))), self.until(lambda: self.c.more(a, "supports", (1, ("X",))))
        self.assertEqual(calls, [])
        self.until(lambda: self.c.item(a, "ring2", RING))
        time.sleep(.05)
        self.assertEqual(calls, [1])

    def test_errors(self):
        a = self.asked()
        with mock.patch.object(self.process, "problem", {"item": pob_calc.Gone("no answer within 10 seconds")}):
            self.assertEqual(self.until(lambda: self.c.item(a, "ring2", RING))["problems"], ["Path of Building 2 could not calculate this."])
        self.assertEqual(len(self.reports), 1)
        self.assertIn("skills", self.until(lambda: self.c.item(a, "ring1", RING)), "the next question works")
        self.c.stop()
        self.reports.clear()
        with mock.patch.object(self.process, "problem", {"load": pob_calc.Refused("module 'lzip' not found")}), mock.patch.object(pob_calc, "TRY_AGAIN_S", .3):
            self.c.item(a, "ring2", RING), self.c.item(a, "ring1", RING), self.c.more(a, "nodes", ("1",))
            self.assertIn("Open it once", self.until(lambda: self.c.character(a))["problems"][0])
            self.assertEqual(self.c.item(a, "ring2", RING), {"refused": True})
            time.sleep(.05)
            self.assertEqual((len(self.reports), self.c.jobs), (1, {}), "one attempt, not one for each item")
        time.sleep(.3)
        self.assertEqual(self.until(lambda: self.c.character(a))["problems"], [], "it tries again by itself")

    def test_too_little_memory(self):
        """The log said “Gone: no answer within 10 seconds”, and every number was missing until the next start."""
        a = self.asked()
        self.until(lambda: self.c.character(a))
        with mock.patch.object(self.process, "problem", {"item": pob_calc.Gone("no answer within 10 seconds")}), mock.patch.object(pob_calc, "free_memory", lambda: 120), \
                mock.patch.object(pob_calc, "TRY_AGAIN_S", .3):
            self.c.item(a, "ring2", RING), self.c.item(a, "ring1", RING)
            known = self.until(lambda: (k := self.c.character(a)) and (k["problems"] and k or None))
            self.assertEqual((known["problems"], self.reports, self.c.jobs), ([pob_calc.NO_MEMORY], [pob_calc.NO_MEMORY], {}))
        time.sleep(.3)
        self.assertEqual(self.until(lambda: self.c.character(a))["problems"], [])
        self.assertIn("skills", self.until(lambda: self.c.item(a, "ring2", RING)), "it tries again by itself")

    def crafted(self, mods, refuse=""):
        """(answers for a ring with each of these modifiers, how often the damage of the skills was calculated for it, how many questions there were)"""
        a, full = self.asked(), []

        def ask(p, command, *arguments):
            r = Pretended.ask(p, command, *arguments)
            if command != "item":
                return r
            _, _, text, only, bare = (*arguments, *("all", "")[len(arguments) - 3:])
            if refuse and refuse in text:
                raise pob_calc.Refused("no")
            speed = 1.5 + sum(int(x) for x in re.findall(r"(\d+)% increased Cast Speed", text)) / 100
            full.append(only == "all")
            return {"item": r["item"], "stats": None if bare else {**STATS, "Life": 900 + sum(int(x) for x in re.findall(r"(\d+) to maximum Life", text))},
                    "skills": [{**r["skills"][0], "Speed": speed} if only == "all" else False]}
        base = RING.split("\n--------\n{")[0]
        texts = [base, *(server.wanted.with_modifier(base, {"kind": "prefix", "name": "X", "text": m}) for m in mods)]
        with mock.patch.object(self.process, "ask", ask):
            self.until(lambda: self.c.character(a))
            for t in texts:
                self.c.more(a, "like", ("ring1", t), base=base)
            return [self.until(lambda t=t: self.c.more(a, "like", ("ring1", t), base=base)) for t in texts], sum(full), len(full)

    def test_a_modifier_without_a_say_in_the_damage(self):
        """After a new item everything was calculated for every tier of every modifier: ten minutes, and most of them only change Life or a resistance."""
        mods = [f"+{n} to maximum Life" for n in (90, 60, 30, 10)] + [f"+{n}% to {x} Resistance" for x in ("Fire", "Cold", "Lightning", "Chaos") for n in (40, 30, 20, 10)] + ["20% increased Cast Speed", "10% increased Cast Speed"]
        found, full, _ = self.crafted(mods)
        self.assertEqual([r["sets"][1][0]["Speed"] for r in found], [1.5] * 21 + [1.7, 1.6])
        self.assertEqual([r["stats"]["Life"] for r in found][:6], [900, 990, 960, 930, 910, 900], "Life and defences are still calculated for each")
        self.assertLessEqual(full, 14, "of 23")

    def test_a_modifier_that_is_refused_takes_no_other_along(self):
        found, *_ = self.crafted(["+90 to maximum Life", "+40% to Fire Resistance", "Odd thing", "20% increased Cast Speed"], refuse="Odd")
        self.assertEqual([r["sets"][1][0]["Speed"] if "sets" in r else r["problems"] for r in found], [1.5, 1.5, 1.5, ["Path of Building 2 could not calculate this."], 1.7])

    def test_a_modifier_with_higher_values_is_tried_again(self):
        """Something may only begin to matter with more of it."""
        a = pob_calc.added("Ring", "Ring\n--------\n{ Prefix Modifier \"X\" }\nAdds 3 to 7 Fire damage")
        self.assertEqual((a[1], pob_calc.added("Ring", "Other"), pob_calc.added("", "Ring")), ((3, 7), None, None))
        found, *_ = self.crafted(["+10 to maximum Life", "+90 to maximum Life"])
        self.assertEqual([r["stats"]["Life"] for r in found], [900, 910, 990])

    def test_an_item_is_gone(self):
        """Its numbers were calculated to the end, and those of the new item had to wait for it."""
        a = self.asked()
        self.until(lambda: self.c.character(a))
        real = self.process.ask
        with mock.patch.object(self.process, "ask", lambda p, c, *x: time.sleep(.05) or real(p, c, *x)), mock.patch.object(pob_calc, "ON_SCREEN_S", .2):
            for k in range(20):
                self.c.more(a, "like", ("ring1", f"{RING}\nold {k}"))
            time.sleep(.3)
            self.c.more(a, "like", ("ring1", f"{RING}\nnew"))
            self.assertEqual(self.c._next()[2][1][-3:], "new", "what a page is waiting for comes first")
            self.c.not_now()
            self.assertEqual([k[2][1][-3:] for k in self.c.jobs], ["new"], "nobody waits for the others any more")

    def test_updated_while_it_runs(self):
        """The process has the old program in its memory. It would go on calculating with it as long as somebody asks."""
        self.assertEqual(self.until(lambda: self.c.character(self.asked()))["stats"]["PhysicalMaximumHitTaken"], 1000)
        with mock.patch.object(pob_calc, "version", lambda f: "0.28.0"), mock.patch.object(self.process, "stats", {**STATS, "PhysicalMaximumHitTaken": 900}):
            self.assertEqual(self.until(lambda: self.c.character(self.asked()))["stats"]["PhysicalMaximumHitTaken"], 900)
            self.assertEqual(self.process.started, 2)
            self.until(lambda: self.c.item(self.asked(), "ring2", RING))
            self.assertEqual(self.process.started, 2, "once is enough")

    def test_it_ends_when_nobody_asks(self):
        self.until(lambda: self.c.character(self.asked()))
        end = time.monotonic() + 5
        while self.c.thread and time.monotonic() < end:
            time.sleep(.02)
        self.assertEqual((self.c.thread, self.c.process), (None, None))
        self.assertTrue(self.until(lambda: self.c.item(self.asked(), "ring2", RING)), "and starts again")
        self.assertEqual(self.process.started, 2)


class Versions(unittest.TestCase):
    def test_which_one_is_newer_and_whether_it_was_tested(self):
        with mock.patch.object(pob_calc, "TESTED", "0.28.1"):
            for installed, newest, older, tested in (("0.27.0", "0.28.1", True, True), ("0.28.1", "0.28.1", False, True), ("0.9.0", "0.28.0", True, True), ("0.28.1", "0.29.0", True, False),
                                                     ("0.29.0", "0.29.0", False, False), ("0.30.0", "0.29.0", False, False)):
                with self.subTest(installed=installed, newest=newest):
                    self.assertEqual(pob_calc.compare_versions(installed, newest), {"newest": newest, "older": older, "tested": tested})
            for unknown in (("?", "0.28.1"), ("0.28.1", ""), ("0.28.1-beta", "0.28.1")):
                self.assertIsNone(pob_calc.compare_versions(*unknown))
        self.assertTrue(pob_calc.updates.version_key(pob_calc.TESTED))

    def test_the_newest_one_is_read_from_its_manifest(self):
        def answer(content):
            return mock.patch.object(pob_calc.network, "urlopen", lambda *a, **k: io.BytesIO(content))
        with answer(b"<?xml version='1.0' encoding='UTF-8'?>\n<PoBVersion>\n\t<Version number=\"0.28.1\" />\n\t<Source part=\"default\" url=\"https://example.com/{branch}/\" />"):
            self.assertEqual(pob_calc.newest(), "0.28.1")
        for strange in (b"", b"<html>Log in to the Wi-Fi</html>", b'<Version number="<b>1</b>" />', b"\xff\xfe\x00"):
            with self.subTest(strange), answer(strange), self.assertRaises(RuntimeError):
                pob_calc.newest()


class WithApp(unittest.TestCase):
    """The app with the demo character and a pretended Path of Building 2."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "A")
        self.process = type("P", (Pretended,), {"asked": [], "started": 0})
        self.found, self.new = self.dir, False
        tree = {"classes": [{"name": n} for n in ("Marauder", "Witch", "Ranger", "Duelist", "Shadow", "Templar", "Warrior", "Sorceress", "Huntress", "Mercenary", "Monk", "Druid")],
                "nodes": {k: {"n": "", "s": [], "x": 0, "y": 0} for k in json.loads((self.dir / "A/passive-tree.json").read_text(encoding="utf-8"))["current"]["nodes"]}, "edges": []}
        (self.dir / "tree").mkdir()
        (self.dir / "tree/compact.json").write_text("{}", encoding="utf-8")
        for p in (mock.patch.dict(server.POB_NEWEST, {"version": "", "failed": False, "looking": False}), mock.patch.object(pob_calc, "newest", lambda: "0.27.0"),
                  mock.patch.object(server, "C", server.Paths(self.dir / "A")), mock.patch.object(server.ai, "settings_file", lambda: self.dir / "settings.json"), mock.patch.object(pob_calc, "Process", self.process),
                  mock.patch.object(pob_calc, "find", lambda chosen="": self.found), mock.patch.object(pob_calc, "unfinished", lambda folder: self.new), mock.patch.object(pob_calc, "version", lambda f: "0.27.0"), mock.patch.object(pob_calc, "IDLE_S", .2),
                  mock.patch.object(server.tree, "DIR", self.dir / "tree"), mock.patch.object(server.tree, "compact", lambda load=True: tree), mock.patch.dict(server.STATUS),
                  mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid"}, {"id": "Druid1", "name": "Oracle"})), mock.patch.object(pob_calc, "missing_parts", lambda c, a: []),
                  mock.patch.object(pob_calc, "item_problems", lambda text, there: [])):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(server.CALCULATOR.stop)
        s = server.read_char()["sync"]
        self.process.stats = {**STATS, **{v: s.get(k) for k, (_, v) in pob_calc.IN_GAME.items()}, **{f"{e.title()}ResistTotal": v for e, v in s["resi_uncapped"].items()}}

    def finished(self):
        end = time.monotonic() + 10
        while (s := server.pob_status())["checking"] and time.monotonic() < end:
            time.sleep(.005)
        return s


class App(WithApp):
    def test_an_entry_without_a_value(self):
        """Only somebody who changes the files by hand can write one. Every page ended with an error until it was gone again."""
        server.pob_action({"action": "on", "on": True})
        self.assertTrue(self.finished()["ok"])
        c = server.read_char()
        c["sync"].update(gear_at_sync={"es": 1, "mana": 1, "spirit": 1, "armour": 1, "evasion": 1}, quest_at_sync={"life": 0, "spirit": 0, "str": 0, "dex": 0, "int": 0})
        c["enchants_then"] = {"time": c["sync"]["time"], "gave": {"fire": 1}}
        server.write_json(server.C.character, c)

        def paths(x, before=()):
            for k, v in x.items() if isinstance(x, dict) else enumerate(x[:3]):
                yield *before, k
                if isinstance(v, (dict, list)):
                    yield from paths(v, (*before, k))
        for file in (server.C.character, server.C.at_sync):
            whole = file.read_text(encoding="utf-8")
            for path in paths(json.loads(whole)):
                with self.subTest(file=file.name, path=path), mock.patch.object(server.translation, "report") as log, mock.patch.object(server, "GAPS", set()):
                    data = x = json.loads(whole)
                    for k in path[:-1]:
                        x = x[k]
                    x[path[-1]] = None
                    server.write_json(file, data)
                    server.state()
                    server.pob_status()
                    if path[:1] in (("quests",), ("base_attributes",), ("other_resi",)) and path[-1] not in ("resi", "reward", "area", "done", "from_guide", "pick", "options", "done_at", "guide", "attributes"):
                        self.assertIn(f"{path[0]}", log.call_args[0][0])
                        n = log.call_count
                        server.state()
                        self.assertEqual((log.call_count, "without a value" in log.call_args[0][0]), (n, True), "once is enough")
            server.write(file, whole)
        c["quests"][0].update(act=None, name=None, done=True)
        server.write_json(server.C.character, c)
        first = json.loads(server.C.character.read_text(encoding="utf-8"))["quests"][0]["id"]
        q = server.read_char()["quests"][0]
        self.assertEqual((q["id"], q["done"], q["act"], bool(q["name"])), (first, True, 1, True), "nothing of a known quest gets lost")

    def test_the_hits_of_the_set_with_the_weapons(self):
        """With weapons only in the second set every comparison starts from its numbers, so the page has to show them as well."""
        real = self.process.ask

        def ask(p, command, *arguments):
            r = real(p, command, *arguments)
            return {**r, "stats": {**r["stats"], "FireMaximumHitTaken": 2000}} if command == "nodes" and arguments[0] == 2 else r
        server.pob_action({"action": "on", "on": True})
        with mock.patch.object(self.process, "ask", ask):
            for worn, fire in (({}, 1111), ({"weapon2": STAFF}, 1111), ({"weapon": "", "offhand": ""}, 2000)):
                server.set_slots(worn)
                s = self.finished()
                self.assertEqual((s["problems"], s["hits"]["fire"], s["next_hits"]["fire"]), ([], fire, fire), worn)

    def test_another_character_in_the_meantime(self):
        """The page asks all the time. What is kept for the panel is the character that was checked, not the one that is chosen or changed while the answer comes."""
        server.pob_action({"action": "on", "on": True})
        self.finished()
        shutil.copytree(self.dir / "A", self.dir / "B")
        a, b = server.C, server.Paths(self.dir / "B")
        char = server.read_char()
        server.write_json(b.character, {**char, "sync": {**char["sync"], "time": "2026-12-01 10:00:00"}})
        server.write_json(b.at_sync, then := {**server.read_json(a.at_sync, {}), "time": "2026-12-01 10:00:00", "gear": {"ring1": RING}})
        known, gear = server.CALCULATOR.character(server.pob_asked()), server.pob_gear()

        def answer(change):
            def character(asked):
                change()
                return known
            return mock.patch.object(server.CALCULATOR, "character", character)
        with answer(lambda: setattr(server, "C", b)):
            server.pob_status()
        self.assertEqual(server.read_json(b.at_sync, {}), then)
        server.C = a
        a.at_sync.unlink()
        with answer(lambda: server.set_slots({"ring1": RING})):
            server.pob_status()
        self.assertNotEqual(server.pob_gear(), gear)
        self.assertEqual(server.read_json(a.at_sync, {})["gear"], gear)

    def test_two_pages_ask_at_once(self):
        server.pob_action({"action": "on", "on": True})
        self.finished()
        server.C.at_sync.unlink()
        wrong = []

        def ask():
            try:
                server.pob_status()
            except OSError as e:
                wrong.append(str(e))
        with mock.patch.object(server.translation.os, "fsync", lambda n: time.sleep(.03)):  # both write the same file
            pages = [threading.Thread(target=ask) for _ in range(3)]
            for t in pages:
                t.start()
            for t in pages:
                t.join()
        self.assertEqual(wrong, [])

    def test_switched_off_in_the_meantime(self):
        server.pob_action({"action": "on", "on": True})
        with mock.patch.object(server, "pob_asked", lambda: None):
            s = server.pob_status()
        self.assertEqual((s["on"], s["ok"]), (False, False), "otherwise the page looks for what does not match")

    def test_an_ascendancy_with_its_old_name(self):
        """Until 1.12.1 the app called the Warbringer “Brute”, in the text of the character and in the one it keeps for the values of the panel."""
        server.pob_action({"action": "on", "on": True})
        self.finished()
        then = server.read_json(server.C.at_sync, {})
        then["character"]["ascendancy"] = {"id": "Warrior2", "name": "Brute"}
        server.write_json(server.C.at_sync, then)
        server.write_json(server.C.character, {**server.read_char(), "class": "Warrior / Brute (Brute force)"})
        with mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid"}, {"id": "Warrior2", "name": "Warbringer", "title": "Brute"})):
            self.assertEqual(server.state()["char"]["class"], "Warrior / Warbringer (Brute force)")
            self.assertEqual(server.read_char()["class"], "Warrior / Warbringer (Brute force)")
            c = server.pob_asked().character
            self.assertEqual((c["ascendancy"]["name"], c.get("then")), ("Warbringer", None), "nothing has changed since the panel was read")

    def test_a_reward_named_after_the_panel_was_read(self):
        """You had it by then. Without it the values of Path of Building 2 do not match, and there are no numbers until you read the panel again."""
        server.write(server.C.guide, "")
        server.pob_action({"action": "on", "on": True})
        for done in (False, True):  # the first time, the profile takes over the rewards of this version
            server.change_character({"quests": {"tawhoa": done}})
        server.sync_character({"level": 40, "life": 1000, "es": 0, "mana": 500, "spirit": 100, "str": 40, "dex": 50, "int": 60})
        there = lambda c: {q["id"]: q["pick"] for q in c["quests"]}["tawhoa"]  # noqa: E731
        self.assertIsNone(there(server.pob_asked().character))
        server.change_character({"picks": {"tawhoa": "dex"}})
        c = server.pob_asked().character
        self.assertEqual((there(c), c.get("then")), ("dex", None), "nothing has changed since the panel was read")
        server.set_slots({"ring1": RING})
        self.assertEqual(there(server.pob_asked().character["then"]["character"]), "dex")

    def test_a_reward_you_did_not_have_yet(self):
        """Ticked off by mistake when the panel was read, for example with everything before your act. It is no part of those values when you do the quest later."""
        server.write(server.C.guide, "")
        server.pob_action({"action": "on", "on": True})
        for done in (False, True):
            server.change_character({"quests": {"tawhoa": done}})
        server.sync_character({"level": 40, "life": 1000, "es": 0, "mana": 500, "spirit": 100, "str": 40, "dex": 50, "int": 60})
        server.change_character({"quests": {"tawhoa": False}})
        server.change_character({"picks": {"tawhoa": "dex"}})
        c = server.pob_asked().character
        self.assertEqual([next(q["pick"] for q in x["quests"] if q["id"] == "tawhoa") for x in (c, c["then"]["character"])], ["dex", None])
        self.assertEqual(server.state()["calculated"]["attributes"]["dex"], 55)

    def test_off_by_default(self):
        s = server.pob_status()
        self.assertEqual((s["on"], s["ok"], s["checking"], s["problems"]), (False, False, False, []))
        self.assertIsNone(server.pob_note())
        self.assertIsNone(server.pob_ready())
        self.assertNotIn("pob", json.dumps(server.drops_with_comparison()))
        self.assertEqual(self.process.started, 0)

    def test_switching_on(self):
        server.pob_action({"action": "on", "on": True})
        s = self.finished()
        self.assertEqual((s["ok"], s["problems"]), (True, []))
        self.assertEqual((s["hits"]["physical"], s["next_hits"]["physical"], s["next_act"]), (1000, 1000, server.read_char()["act"] + 1))
        self.assertEqual([(d["name"], d["part"], d["hit"], d["enemy"]) for d in s["skills"]], [("Entangle", "Fissures", 100, 80), ("Entangle", "Vines", 25, 80)])
        self.assertEqual(server.read_json(server.C.at_sync, {})["time"], server.read_char()["sync"]["time"], "it keeps the character the panel belongs to")
        n = self.process.asked.count(("load",))
        self.assertTrue(self.finished()["ok"])
        self.assertEqual(self.process.asked.count(("load",)), n, "and does not calculate again because of that")
        self.found = None
        self.assertEqual((server.pob_status()["found"], server.pob_note()), ("", None))

    def test_an_installation_that_was_never_started(self):
        self.new = True
        s = server.pob_action({"action": "on", "on": True})
        self.assertEqual((s["unfinished"], s["ok"], s["checking"]), (True, False, False))
        self.assertIn("Start it once", s["problems"][0])
        self.assertIsNone(server.pob_ready())
        self.assertEqual(self.process.started, 0, "it is not even tried")
        self.new = False
        self.assertTrue(self.finished()["ok"], "and goes on without another click")

    def test_a_newer_version_is_named(self):
        asked, answer = [], threading.Event()
        with mock.patch.object(pob_calc, "newest", lambda: asked.append(1) or answer.wait(5) and "0.99.0"), mock.patch.object(server, "OFFLINE", False):
            server.look_for_pob()
            self.assertEqual((asked, "update" in server.pob_status()), ([], False), "nothing is asked as long as it is off")
            self.assertTrue(server.pob_action({"action": "on", "on": True})["update"]["looking"], "so the page asks again")
            answer.set()
            end = time.monotonic() + 5
            while (s := server.pob_status())["update"]["looking"] and time.monotonic() < end:
                time.sleep(.005)
            self.assertEqual(s["update"], {"newest": "0.99.0", "older": True, "tested": False, "failed": False, "looking": False})
            with mock.patch.object(pob_calc, "newest", side_effect=OSError("no connection")):
                server.look_for_pob()
            self.assertEqual(server.pob_status()["update"]["newest"], "0.99.0", "what is known stays")
            server.POB_NEWEST.update(version="")
            self.assertEqual(server.pob_status()["update"], {"failed": True, "looking": False})
            asked.clear()
            self.found = None
            server.look_for_pob()
            self.found = self.dir
            with mock.patch.object(server, "OFFLINE", True):
                server.look_for_pob()
                self.assertFalse(server.pob_action({"action": "on", "on": True})["update"]["looking"])
        self.assertEqual(asked, [], "nor without the program or a connection")

    def test_the_mark_for_a_newer_version_goes_when_it_was_seen(self):
        self.assertIsNone(server.pob_news(), "it is off")
        server.pob_action({"action": "on", "on": True})
        self.finished()
        server.POB_NEWEST.update(version="0.27.0")
        self.assertIsNone(server.pob_news(), "it is the newest")
        server.POB_NEWEST.update(version="0.28.0")
        self.assertEqual(server.pob_news(), {"newest": "0.28.0", "seen": False})
        end = time.monotonic() + 10
        while server.CALCULATOR.thread and time.monotonic() < end:  # the answer is there a moment before the page is told about it
            time.sleep(.005)
        started, results = self.process.started, server.STATUS["pob_results"]
        self.assertTrue(server.pob_action({"action": "seen", "version": "0.28.0"})["ok"])
        self.assertEqual((server.pob_news(), self.process.started, server.STATUS["pob_results"]), ({"newest": "0.28.0", "seen": True}, started, results), "nothing is calculated again")
        server.pob_action({"action": "enemy", "enemy": pob_calc.ENEMIES[1]})
        self.assertTrue(server.pob_news()["seen"], "it stays seen")
        server.POB_NEWEST.update(version="0.29.0")
        self.assertFalse(server.pob_news()["seen"], "until the next one")
        with mock.patch.object(pob_calc, "version", side_effect=PermissionError):
            self.assertIsNone(server.pob_news(), "it is just being updated")
        self.found = None
        self.assertIsNone(server.pob_news())

    def test_a_program_that_does_not_start(self):
        with mock.patch.object(self.process, "problem", {"load": pob_calc.Refused("module 'lzip' not found")}):
            server.pob_action({"action": "on", "on": True})
            s = self.finished()
        self.assertEqual((s["ok"], s["retry"], s["unfinished"]), (False, True, False), "the page asks again")
        self.assertEqual((s["notes"], s["version"]), ([], "0.27.0"), "the page needs both, otherwise it stays at “is starting”")

    def test_loot(self):
        server.pob_action({"action": "on", "on": True})
        for text in json.loads((ROOT / "tests/items.json").read_text(encoding="utf-8")):
            server.new_drop(text)
        server.new_drop(RING + "\n--------\nUnidentified")
        before = server.drops_hash()
        end = time.monotonic() + 10
        while "pending" in json.dumps(d := server.drops_with_comparison()) and time.monotonic() < end:
            time.sleep(.01)
        results = {x["item"]["name"]: [("skills" in v["pob"]) if "pob" in v else None for v in x["comparison"]["variants"]] for x in d if x["comparison"]["variants"]}
        self.assertEqual({k for k, v in results.items() if None in v}, {"Test Loop"}, "only what is not identified has none")
        self.assertNotEqual(server.drops_hash(), before, "the page notices that there are numbers")
        self.assertEqual(server.pob_note()["ok"], True)

    def test_the_page_notices_every_change(self):
        """The numbers depend on the passive tree and the skills as well."""
        for p in (server.C.character, server.C.gear, server.C.tree, server.C.skills):
            before = server.drops_hash()
            p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            self.assertNotEqual(server.drops_hash(), before, p.name)

    def test_a_problem_that_comes_while_the_page_asks(self):
        """The reason was read first and the result afterwards. If it came in between, there were neither numbers nor a reason."""
        server.pob_action({"action": "on", "on": True})
        self.finished()
        problems = {"problems": ["Life: 1 in the game, 2 in Path of Building 2"], "notes": []}
        with mock.patch.object(server.CALCULATOR, "character", mock.Mock(side_effect=[None, problems, problems])):
            asked, known, out = server.pob_more()
        self.assertEqual((known["problems"], out["pob"]["problems"], out["pending"]), (problems["problems"], problems["problems"], 0))

    def test_something_is_missing(self):
        char = server.read_char()
        char.pop("sync")
        server.write_json(server.C.character, char)
        server.pob_action({"action": "on", "on": True})
        self.assertEqual(server.pob_status()["problems"], ["Read your character panel first. The app compares its values with the ones of Path of Building 2."])
        self.assertIsNone(server.pob_ready())
        server.drops_with_comparison()  # the comparison of the app goes on

    def test_the_passive_tree_is_missing(self):
        """Without it nothing can be calculated, but the class is known: a message about the class would send the player to the wrong place."""
        (self.dir / "tree/compact.json").unlink()
        server.pob_action({"action": "on", "on": True})
        self.assertEqual(server.pob_status()["problems"], ["The passive tree is not loaded yet. The app downloads it by itself, once it has a connection."])
        server.write_json(server.C.character, {**server.read_char(), "class": ""})
        self.assertEqual(server.pob_status()["problems"], ["The class of your character is not known yet."])

    def test_kept_items(self):
        server.pob_action({"action": "on", "on": True})
        server.write_kept([{"id": "1", "time": "2026-12-20 10:00:00", "text": RING}])
        end = time.monotonic() + 10
        while "pending" in json.dumps(k := server.kept_with_comparison()) and time.monotonic() < end:
            time.sleep(.01)
        self.assertEqual({"skills" in v["pob"] for v in k[0]["comparison"]["variants"]}, {True})

    def test_what_the_ai_gets_about_kept_items(self):
        server.write_kept([{"id": "1", "time": "2026-12-20 10:00:00", "text": RING}, {"id": "2", "time": "2026-12-20 10:00:00", "text": "not an item"}])
        self.assertNotIn("Path of Building 2", server.kept_text())
        server.pob_action({"action": "on", "on": True})
        text = server.kept_text()
        self.assertIn("- as Ring 2: Entangle: speed +20%", text)
        self.assertLess(text.index("Comparison by the app"), text.index("Calculated by Path of Building 2"))
        with mock.patch.object(server.ai, "limit_chars", lambda: 20000):
            self.assertNotIn("Path of Building 2", server.kept_text())

    def test_settings(self):
        self.assertEqual(server.pob_action({"action": "enemy", "enemy": "Boss"})["enemy"], "Boss")
        with self.assertRaises(RuntimeError):
            server.pob_action({"action": "enemy", "enemy": "Nobody"})
        self.found = None
        with self.assertRaisesRegex(RuntimeError, "not in this folder"):
            server.pob_action({"action": "folder", "folder": r"C:\nowhere"})
        self.assertEqual(server.pob_settings()["folder"], "")

    def all(self, question):
        end = time.monotonic() + 10
        while (r := question())["pending"] and time.monotonic() < end:
            time.sleep(.005)
        return r

    def test_tree(self):
        """Current tree: the start and one passive. a and b lead to the notable N, the ascendancy A is not suggested."""
        nodes = {k: {"n": k, "t": t, "s": s, "x": 0, "y": 0, **({"a": "Druid1"} if k in "xA" else {})} for k, t, s in
                 (("start", "start", []), ("x", "asc-start", []), ("1", "normal", []), ("a", "normal", []), ("b", "attribute", []), ("N", "notable", ["10% increased Cast Speed when on Full Life"]), ("M", "notable", ["Life"]),
                  ("A", "notable", []), *((f"f{i}", "normal", []) for i in range(6)), ("F", "notable", []))}
        edges = [["start", "1"], ["1", "a"], ["a", "b"], ["b", "N"], ["1", "M"], ["1", "A"], ["1", "f0"], *([f"f{i}", f"f{i + 1}"] for i in range(5)), ["f5", "F"]]
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "Druid1", "name": "Oracle", "start": "x"})):
            server.write_json(server.C.tree, {"current": {"nodes": {"1": "main"}, "attributes": {}}, "target": {"nodes": {"1": "main", "a": "main", "b": "main"}, "attributes": {}}, "targets": {}})
            self.assertEqual(server.pob_tree(), {"pob": None, "pending": 0})
            server.pob_action({"action": "on", "on": True})
            r = self.all(server.pob_tree)
            text = server.pob_more_text()
            self.assertGreater(server.pob_node("N")["pending"], 0, "the page has to know that it is not finished")
            tips = {k: self.all(lambda k=k: server.pob_node(k)) for k in ("1", "a", "N", "A", "start", "unknown")}
        self.assertEqual((tips["1"]["taken"], tips["a"]["taken"], tips["a"]["ways"]), (True, False, []))
        self.assertEqual(tips["a"]["alone"]["skills"][0]["hit"], 5.0)
        self.assertEqual([(w["way"], w["effect"]["skills"][0]["hit"]) for w in tips["N"]["ways"]], [(["a", "b", "N"], 15.0)])
        self.assertIn("alone", tips["A"], "a passive of the own ascendancy")
        self.assertNotIn("alone", tips["start"] | tips["unknown"])
        self.assertEqual((tips["N"]["ignored"], [x["ways"][0]["ignored"] for x in r["near"] if x["id"] == "N"], r["next"]["b"]["ignored"]), ([], [["Plants are nice"]], ["Plants are nice"]))
        near = {x["id"]: (x["ways"][0]["way"], x["target"], x["ways"][0]["full"], x["ways"][0]["effect"]["skills"][0]["hit"], x["ways"][0]["effect"]["defence"]) for x in r["near"]}
        self.assertEqual(set(near), {"N", "M"}, "F is too far away")
        self.assertEqual(near["N"], (["a", "b", "N"], False, True, 15.0, [{"key": "physical", "before": 1000, "after": 1030, "percent": 3.0}]))
        self.assertEqual(near["M"][0], ["M"])
        self.assertEqual([(k, x["effect"]["skills"][0]["hit"]) for k, x in r["next"].items()], [("a", 5.0), ("b", 4.8)], "the second one on top of the first")
        self.assertIn("- Notables within 5 points for damage of Entangle, best per point first: M +5.0% for 1 point [Life]; N +15.0% for 3 points (only with full Life or Mana) [10% increased Cast Speed when on Full Life] (not counted on the way: Plants are nice)", text)

    def test_tree_behind_a_point_of_one_weapon_set(self):
        """1 only counts in weapon set 2. So does everything that can only be reached over it."""
        nodes = {k: {"n": k, "t": t, "s": [], "x": 0, "y": 0} for k, t in (("start", "start"), ("1", "normal"), ("2", "normal"), ("N", "notable"), ("M", "notable"))}
        edges = [["start", "1"], ["start", "2"], ["1", "N"], ["2", "M"]]
        server.set_slots({"weapon2": WAND})
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "Druid1", "name": "Oracle", "start": "x"})):
            server.write_json(server.C.tree, {"current": {"nodes": {"1": "set2", "2": "main"}, "attributes": {}}, "target": {"nodes": {"1": "set2", "2": "main", "N": "set2"}, "attributes": {}}, "targets": {}})
            server.pob_action({"action": "on", "on": True})
            r = self.all(server.pob_tree)
            text = server.pob_more_text()
            tips = {k: self.all(lambda k=k: server.pob_node(k)) for k in "1NM"}
        near = {x["id"]: x["ways"][0] for x in r["near"]}
        self.assertEqual({k: (x["set"], [s["set"] for s in x["effect"]["skills"] if s["hit"]], x["effect"]["defence"][0]["percent"]) for k, x in near.items()}, {"N": (2, [2], 1.0), "M": (None, [1], 1.0)})
        self.assertEqual({k: x["set"] for k, x in tips.items()}, {"1": 2, "N": 2, "M": None})
        self.assertEqual([s["set"] for s in r["next"]["N"]["effect"]["skills"] if s["hit"]], [2])
        self.assertRegex(text, r"N \+\d\.\d% for 1 point \(in the target tree\) \(only in weapon set 2\)")

    def test_points(self):
        char = {**server.read_char(), "level": 100, "quests": [{"id": str(i), "done": True, "reward": "Grants Two Weapon Set Passive Skill Points"} for i in range(13)] + [{"id": "t", "done": True, "reward": "2 ascendancy points"}]}
        with mock.patch.dict(server.tree.compact(), {"nodes": {"1": {"t": "normal"}, "2": {"t": "normal"}, "3": {"t": "normal"}, "x": {"t": "normal", "a": "Druid1"}}}):
            status = {"current": {"nodes": {"1": "main", "2": "set1", "3": "set2", "x": "main"}}}
            self.assertEqual(server.point_numbers(status, char), {"passive": {"used": 2, "free": 121, "left": 121, "most": 123}, "ascendancy": {"used": 1, "free": 1, "left": 7, "most": 8}})
            self.assertEqual(server.point_numbers(status, {**char, "level": 1, "quests": []})["passive"], {"used": 2, "free": 0, "left": 121, "most": 123})

    def test_points_of_an_ascendancy(self):
        """A Blood Mage gets “Sanguimancy” for free (f), and two passives of an Oracle bring a passive point (p). The app counted the free one, up to “9 of at most 8”, and not the points."""
        nodes = {"start": {"t": "start"}, "x": {"t": "asc-start", "a": "One"}, "free": {"t": "notable", "a": "One", "f": 1}, "leaf": {"t": "notable", "a": "One", "f": 1}, "more": {"t": "normal", "a": "One", "p": 1},
                 **{k: {"t": "normal", "a": "One"} for k in "abcd"}, "1": {"t": "normal"}}
        nodes = {k: {"n": k.upper(), "s": [k], "x": 0, "y": 0, **v} for k, v in nodes.items()}
        edges = [["start", "1"], ["x", "free"], ["free", "a"], ["a", "b"], ["b", "leaf"], ["free", "c"], ["c", "more"], ["free", "d"]]
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "One", "name": "Oracle", "start": "x"})):
            mine = dict.fromkeys(("1", "free", "a", "b", "leaf", "c", "more"), "main")
            server.write_json(server.C.tree, {"current": {"nodes": mine, "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
            server.write_json(server.C.character, {**server.read_char(), "level": 2, "quests": [{"id": str(i), "done": True, "reward": "2 ascendancy points"} for i in range(2)]})
            answer = server.tree_answer()
            self.assertEqual(answer["points"], {"passive": {"used": 1, "free": 1, "left": 123, "most": 124}, "ascendancy": {"used": 4, "free": 0, "left": 4, "most": 8}})
            self.assertEqual((answer["counts"]["current"], answer["log"]["possible"]), ({"main": 1, "set1": 0, "set2": 0, "ascendancy": 4, "most": 124}, 2))
            self.assertEqual(server.ascendancy_points(), 4, "with 5 the app would tick off a trial too much as soon as there is another free one")
            text = server.tree.summary(server.tree.read(server.C.tree), "Druid / Oracle")
            self.assertIn("124 passive points including the ones from quests and from the ascendancy, 8 ascendancy points", text)
            self.assertIn("ascendancy: 4", text)
            server.pob_action({"action": "on", "on": True})
            self.assertEqual({k: (r := server.pob_swap(["d"]))[k] for k in ("need", "free", "missing", "over")}, {"need": 1, "free": 0, "missing": 1, "over": 0})
            r = self.all(lambda: server.pob_swap(["d"]))
            self.assertTrue(r["remove"] and all("free" not in g["nodes"] for g in r["remove"]), "nobody can take back what comes with the ascendancy")
            self.assertEqual(sum(server.tree.points(g["nodes"]) for g in r["remove"]), 1, "“leaf” brings no point")

    def test_what_comes_with_an_ascendancy(self):
        """A tree without “Sanguimancy”: it was the next point to take, and Path of Building 2 calculated without it."""
        nodes = {"start": {"t": "start"}, "x": {"t": "asc-start", "a": "One"}, "free": {"t": "notable", "a": "One", "f": 1}, "a": {"t": "normal", "a": "One"}, "b": {"t": "notable", "a": "One"},
                 "choice": {"t": "notable", "a": "One", "f": 1}, "c": {"t": "normal", "a": "One"}, "late": {"t": "notable", "a": "One", "f": 1, "u": ["b"]}, "1": {"t": "normal"}}
        nodes = {k: {"n": k.upper(), "s": [k], "x": 0, "y": 0, **v} for k, v in nodes.items()}
        edges = [["start", "1"], ["x", "free"], ["free", "a"], ["a", "b"], ["b", "choice"], ["choice", "c"], ["x", "late"]]
        asc = {"id": "One", "name": "Oracle", "start": "x"}
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start", "ascendancies": []}, asc)):
            every = dict.fromkeys(("1", "free", "a", "b", "choice", "c", "late"), "main")
            status = {"current": {"nodes": {"1": "main"}, "attributes": {}}, "target": {"nodes": every, "attributes": {}}, "targets": {}}
            server.write_json(server.C.tree, status)
            u = server.tree_answer()
            self.assertEqual((u["given"], u["next"], u["open"]), (["free"], ["a", "b", "c"], 3), "only what costs a point")
            self.assertEqual(u["missing"], ["b", "choice", "late"], "what you choose without a point is still named")
            self.assertEqual(server.tree.read(server.C.tree)["current"]["nodes"], {"1": "main"}, "nothing is written into your tree")
            text = server.tree.summary(server.tree.read(server.C.tree), "Druid / Oracle")
            self.assertIn("Ascendancy notables:\n- FREE: free", text.split("## Target tree")[0])
            self.assertEqual(server.pob_character()["tree"]["nodes"], {"free": "main", "1": "main"})
            self.assertEqual(server.tree.connected_nodes({"a", "1"}, "start", "x"), {"a", "1"}, "a picture without it keeps what is behind it")
            status["target"]["nodes"] = {"1": "main", "a": "main"}
            server.write_json(server.C.tree, {**status, "current": {"nodes": {"1": "main", "free": "main"}, "attributes": {}}})
            self.assertEqual(server.tree_answer()["extra"], [])
            asc = None
            self.assertEqual((server.tree_answer()["given"], server.pob_character()["tree"]["nodes"]), ([], {"1": "main", "free": "main"}))

    def test_exchange(self):
        """1 - a - b is allocated, 1 - c is new and there is no free point: b is what holds nothing else."""
        nodes = {k: {"n": k.upper(), "t": t, "s": [k], "x": 0, "y": 0} for k, t in (("start", "start"), ("1", "normal"), ("a", "normal"), ("b", "normal"), ("j", "jewel"), ("c", "normal"), ("d", "notable"))}
        edges = [["start", "1"], ["1", "a"], ["a", "b"], ["1", "c"], ["c", "d"], ["1", "j"]]
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "Druid1", "name": "Oracle", "start": "x"})):
            server.write_json(server.C.tree, {"current": {"nodes": dict.fromkeys(("1", "a", "b", "j"), "main"), "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
            server.write_json(server.C.character, {**server.read_char(), "level": 5, "quests": []})
            r = server.pob_swap(["c", "d"])
            self.assertEqual({k: r[k] for k in ("need", "free", "left", "missing", "over", "level")}, {"need": 2, "free": 0, "left": 119, "missing": 2, "over": 0, "level": 7})
            self.assertNotIn("remove", r, "without Path of Building 2 only the points are counted")
            server.pob_action({"action": "on", "on": True})
            r = self.all(lambda: server.pob_swap(["c", "d"], "Entangle"))
            self.assertEqual([g["nodes"] for g in r["remove"]], [["a", "b"]], "not the jewel socket, and not 1, which the way needs")
            self.assertEqual((r["remove"][0]["effect"]["skills"][0]["hit"], r["effect"]["skills"][0]["hit"]), (-10.0, 0.0))
            with mock.patch.object(server.tree, "_cheapest", side_effect=AssertionError("searched again")):
                self.assertEqual(server.pob_swap(["c", "d"], "Entangle"), r, "the page asks again and again")
            with mock.patch.object(server.tree, "TRIES", 0), mock.patch.object(server.tree, "_LAST", []):
                r = self.all(lambda: server.pob_swap(["c", "d"], "Entangle"))
                self.assertEqual((r["missing"], r["pending"], "remove" in r), (2, 0, False), "too many ways to try them all: the page says nothing then")
            with mock.patch.object(server.tree, "MAX_POINTS", 5):
                r = self.all(lambda: server.pob_swap(["c", "d"]))
                self.assertEqual((r["left"], r["over"], r["level"]), (1, 1, None))
            server.write_json(server.C.character, {**server.read_char(), "level": 10})
            self.assertEqual(server.pob_swap(["c", "d"])["missing"], 0)
            with self.assertRaises(RuntimeError):
                server.pob_swap(["a", "nonsense"])
            self.assertIn("123 passive points including the ones from quests", server.tree.summary(server.tree.read(server.C.tree), "Druid"))
            self.assertNotIn("123", server.tree.summary(server.tree.read(server.C.tree), "Druid", limits=False), "a small model has no room for it")
            server.set_slots({"weapon2": STAFF})
            server.set_slots({"weapon": "", "offhand": ""})
            server.write_json(server.C.character, {**server.read_char(), "level": 5})
            margin, real = min(x["margin"] for x in server.state()["calculated"]["requirements"] if x["attr"] == "str"), self.process.ask

            def ask(p, command, *arguments):  # the weapons bring Strength, and so does every passive
                r = real(p, command, *arguments)
                return {**r, "stats": {**r["stats"], "Str": 1000 - lost * arguments[1].count("-")}} if command == "nodes" and arguments[0] == 2 else r
            for lost, possible in ((margin // 2, True), (margin, False)):
                with mock.patch.object(self.process, "ask", ask):
                    server.CALCULATOR.stop()
                    self.assertEqual(bool(self.all(lambda: server.pob_swap(["c", "d"])).get("remove")), possible, f"two passives with {lost} Strength each, {margin} more than needed")

    def test_exchange_in_an_ascendancy(self):
        """The tree in the app can be without the free passive everything else hangs on. “leaf” is free as well, and “j” holds a jewel. For this ascendancy “a” has another name."""
        nodes = {"start": {"t": "start"}, "x": {"t": "asc-start"}, "free": {"t": "notable", "f": 1}, "leaf": {"f": 1}, "j": {"t": "notable", "j": 1}, "a": {}, "b": {}, "c": {}, "d": {}, "e": {}}
        nodes = {k: {"n": k.upper(), "t": "normal", "s": [k], "x": 0, "y": 0, **({"a": "One"} if k != "start" else {}), **v} for k, v in nodes.items()}
        edges = [["x", "free"], ["free", "a"], ["a", "b"], ["free", "j"], ["free", "leaf"], ["leaf", "c"], ["c", "d"], ["d", "e"]]
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": edges, "by_class": {"One": {"a": {"n": "Zeal"}}}}), mock.patch.object(server.tree, "_GRAPH", None), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "One", "name": "Oracle", "start": "x"})):
            server.pob_action({"action": "on", "on": True})
            for trials, mine, way, need, gone in ((2, "abj", ["leaf", "c", "d", "e"], 3, [["b", "a"]]), (1, "aj", ["leaf", "c", "d"], 2, None)):
                server.write_json(server.C.tree, {"current": {"nodes": dict.fromkeys(mine, "main"), "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
                server.write_json(server.C.character, {**server.read_char(), "quests": [{"id": str(i), "done": True, "reward": "2 ascendancy points"} for i in range(trials)]})
                r = self.all(lambda: server.pob_swap(way))  # noqa: B023 - used right away
                self.assertEqual((r["need"], r["missing"], r["remove"] and [g["nodes"] for g in r["remove"]]), (need, 2, gone), "“leaf” costs nothing, “j” stays, and the names are the ones of the ascendancy")

    def test_exchange_in_a_ring(self):
        """start - a - c - b - start: a or b can go alone. Both together would leave c without a connection, and it costs more than they do."""
        nodes = {k: {"n": k.upper(), "t": t, "s": [k] if k != "c" else ["c while moving"], "x": 0, "y": 0}
                 for k, t in (("start", "start"), ("a", "normal"), ("b", "normal"), ("c", "normal"), ("d", "normal"), ("e", "notable"), ("f", "normal"))}
        edges = [["start", "a"], ["a", "c"], ["c", "b"], ["b", "start"], ["start", "d"], ["d", "e"], ["e", "f"]]
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "Druid1", "name": "Oracle", "start": "x"})):
            server.write_json(server.C.tree, {"current": {"nodes": dict.fromkeys("abc", "main"), "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
            server.write_json(server.C.character, {**server.read_char(), "level": 4, "quests": []})
            server.pob_action({"action": "on", "on": True})
            self.assertEqual([g["nodes"] for g in self.all(lambda: server.pob_swap(["d", "e"]))["remove"]], [["b"], ["c"]], "a stays, and so does its connection")
            self.assertEqual([g["nodes"] for g in self.all(lambda: server.pob_swap(["d"]))["remove"]], [["a"]])
            self.assertEqual(sorted(k for g in self.all(lambda: server.pob_swap(["d", "e", "f"]))["remove"] for k in g["nodes"]), ["a", "b", "c"], "the whole ring can go")

    def test_exchange_in_a_ring_with_a_jewel(self):
        """start - a - c - jewel - b - start: b costs the least, but without it nothing else can go. The page said that there are not enough points."""
        nodes = {k: {"n": k.upper(), "t": t, "s": [k] if k not in "ac" else [f"{k} while moving"], "x": 0, "y": 0}
                 for k, t in (("start", "start"), ("a", "normal"), ("b", "normal"), ("c", "normal"), ("j", "jewel"), ("alone", "normal"), ("d", "normal"), ("e", "notable"))}
        edges = [["start", "a"], ["a", "c"], ["c", "j"], ["j", "b"], ["b", "start"], ["start", "d"], ["d", "e"]]
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": edges}), mock.patch.object(server.tree, "_GRAPH", None), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "Druid1", "name": "Oracle", "start": "x"})):
            server.write_json(server.C.tree, {"current": {"nodes": dict.fromkeys("abcj", "main"), "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
            server.write_json(server.C.character, {**server.read_char(), "level": 5, "quests": []})
            server.pob_action({"action": "on", "on": True})
            self.assertEqual([g["nodes"] for g in self.all(lambda: server.pob_swap(["d"]))["remove"]], [["b"]])
            self.assertEqual([g["nodes"] for g in self.all(lambda: server.pob_swap(["d", "e"]))["remove"]], [["a"], ["c"]])
            server.write_json(server.C.tree, {"current": {"nodes": {**dict.fromkeys("abcj", "main"), "alone": "main"}, "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
            server.write_json(server.C.character, {**server.read_char(), "level": 6})
            self.assertEqual([g["nodes"] for g in self.all(lambda: server.pob_swap(["d", "e"]))["remove"]], [["a"], ["c"]], "a jewel can allow a passive without a connection. It holds nothing and changes nothing")

    def test_words_of_the_game(self):
        """The page gets the names as the game writes them, wherever they are in an answer."""
        answer = {"skills": {"1": {"own": {"Zenith II": {"hit": 1}}, "others": [{"name": "Brutality I", "replaces": ["Zenith I"]}]}}, "near": [{"ways": [{"ignored": ["A line"], "effect": {"skills": [{"name": "Entangle"}]}}]}]}
        self.assertEqual(sorted(server.pob_words(answer)), ["A line", "Brutality I", "Entangle", "Zenith I", "Zenith II"])
        with mock.patch.object(server, "dictionary", lambda: mock.Mock(shown=lambda x: {"Entangle": "Umschlingung"}.get(x, x))):
            self.assertEqual(server.with_words({"a": 1}, *server.pob_words(answer), None, "")["in_game"], {"Entangle": "Umschlingung"})
        with mock.patch.object(server, "dictionary", lambda: None):
            self.assertEqual(server.with_words({"a": 1}, "Entangle"), {"a": 1})

    def test_the_list_of_what_is_not_included(self):
        with mock.patch.dict(server.tree.compact(), {"nodes": {"b": {"n": "Bee", "t": "normal", "s": ["x", "Plants are nice"]}, "11": {"n": "Eleven", "t": "normal", "s": ["Something of an allocated passive"]}}, "edges": []}):
            self.assertNotIn("passives", server.pob_ignored())
            server.pob_action({"action": "on", "on": True})
            r = self.all(server.pob_ignored)
        self.assertEqual([(x["name"], x["lines"]) for x in r["passives"]], [("Bee", ["Plants are nice"]), ("Eleven", ["Something of an allocated passive"])])
        self.assertEqual((r["of"], r["jewels"]), (3, 0))

    def test_a_value_with_several_lines(self):
        """Path of Building 2 names single lines. In a value with several of them they stayed English in the window, although the tooltip of the passive had them in the language of the game."""
        nodes = {"b": {"n": "Bee", "t": "normal", "s": ["x", "If you like Plants,\nPlants are nice"]}, "11": {"n": "Eleven", "t": "normal", "s": ["Something of an allocated passive"]}}
        german = {"nodes": {"b": ["Biene", ["x", "Magst du Pflanzen,\nsind Pflanzen schön"]], "11": ["Elf", ["Etwas,\ndas du hast"]]}}
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": []}), mock.patch.object(server, "tree_texts", lambda: german):
            server.pob_action({"action": "on", "on": True})
            r = self.all(server.pob_ignored)
        self.assertEqual([(x["name"], x["lines"]) for x in r["passives"]], [("Biene", ["sind Pflanzen schön"]), ("Elf", ["Etwas,\ndas du hast"])])
        self.assertEqual(r["of"], 4)

    def test_jewels_are_not_included(self):
        """The app does not record them, so every number is without them. The list has to say so."""
        nodes = {"11": {"n": "Eleven", "t": "normal", "s": []}, "12": {"n": "Jewel Socket", "t": "jewel", "s": []}, "13": {"n": "Jewel Socket", "t": "jewel", "s": []}, "14": {"n": "Crystalline Phylactery", "t": "notable", "s": [], "j": 1}}
        with mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": []}):
            server.write_json(server.C.tree, {"current": {"nodes": {"11": "main", "12": "main", "14": "main"}, "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
            server.pob_action({"action": "on", "on": True})
            self.assertEqual(self.all(server.pob_ignored)["jewels"], 2, "only the allocated ones, and a notable can hold one as well")

    def test_supports(self):
        server.pob_action({"action": "on", "on": True})
        skills = server.read_skills()["skills"]
        own = [x["name"] for x in skills[0]["supports"]]
        self.assertGreater(len(own), 1)
        with mock.patch.object(server.gamedata, "supports", lambda: {skills[0]["name"]: {"tiers": [[1, [own[0], "Two of a Kind"]], [2, ["Nothing", "Other", "Both"]]]}}):
            r = self.all(server.pob_supports)
            text = server.pob_more_text(tree_too=False)
        x = r["skills"][skills[0]["id"]]
        self.assertEqual({n: e["hit"] for n, e in x["own"].items()}, dict.fromkeys(own[:2], 25.0))
        found = {o["name"]: (o["replaces"], o["effect"]["hit"]) for o in x["others"]}
        self.assertEqual({n: x[0] for n, x in found.items()}, {"Two of a Kind": [own[1]], "Other": [], "Both": own[:2]}, "only one of each category. Path of Building 2 does not know “Nothing”")
        self.assertIn(f"- {skills[0]['name']}: {own[0]} +25.0%, {own[1]} +25.0%; not used, would add ", text)
        self.assertIn(f"Two of a Kind +10.0% instead of {own[1]}\n", text)
        self.assertIn(f"Both +40.0% instead of {own[0]} and {own[1]}, Other +30.0%, ", text)

    def test_what_the_ai_gets(self):
        item = poeitem.parse(RING)
        v = {"category": "gear", "notes": [], "variants": [{"slot": "ring2", "slot_label": "Ring 2"}]}
        self.assertEqual(server.pob_text(v), "")
        server.pob_action({"action": "on", "on": True})
        server.pob_wait([(item, RING, v)], server.state()["equip"], time.monotonic() + 12)
        self.assertIn("- as Ring 2: Entangle: speed +20%; largest fire hit survived 1111 → 1000", server.pob_text(v))
        self.assertIn("Damage as in the skill window of the game, largest hits against normal monsters of the player’s level", server.pob_text(v))


class Scripts(unittest.TestCase):
    def test_a_first_line_with_a_hash(self):
        """“#@ SimpleGraphic” in Launch.lua: LuaJIT since October 2026 stops there. So window.lua empties such a line and gives no file to LuaJIT directly."""
        code = (ROOT / "_app/path_of_building/window.lua").read_text(encoding="utf-8")
        self.assertIn('text:gsub("^#[^\\n]*", "")', code)
        self.assertNotRegex(code, r"=[^\n]*\b(?:loadfile|dofile)\s*(?:,|\n)", "the original functions are not kept")


@unittest.skipUnless(os.environ.get("ARMORY_POB") and pob_calc.find(), "needs Path of Building 2 and ARMORY_POB=1")
class Real(unittest.TestCase):
    def test_runic_ward(self):
        """The largest hits already contain it, so it is a number of its own beside them, like Energy Shield."""
        def armour(ward):
            return "\n".join(["Item Class: Body Armours", "Rarity: Rare", "Test Shell", "Runefather's Grasping Mail", "--------", f"Runic Ward: {ward} (augmented)", "--------", "Item Level: 80", "--------",
                              '{ Prefix Modifier "Test" (Tier: 1) }', f"+{ward - 550}(10-200) to maximum Runic Ward"])
        ring = "\n".join(["Item Class: Rings", "Rarity: Rare", "Test Loop", "Ruby Ring", "--------", "Item Level: 80", "--------", '{ Prefix Modifier "Runic" (Tier: 1) }', "+40(37-49) to maximum Runic Ward"])
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                bare = p.ask("load", pob_calc.build(CHARACTER, {}, "None"))["stats"]
                self.assertEqual(p.ask("item", 1, "Ring 1", ring)["stats"]["Ward"] - bare.get("Ward", 0), 40)
                worn = p.ask("load", pob_calc.build(CHARACTER, {"body": armour(600)}, "None"))["stats"]
                more = p.ask("item", 1, "Body Armour", armour(660))["stats"]
                self.assertEqual((worn["Ward"], more["Ward"]), (600, 660))
                self.assertGreater(more["PhysicalMaximumHitTaken"], worn["PhysicalMaximumHitTaken"])
                self.assertIn({"key": "ward", "percent": 10.0}, pob_calc.other_changes(worn, more))
            finally:
                p.stop()

    def test_the_third_ring(self):
        """It counts with the notable that gives the slot, and only with it. That is how the app decides as well."""
        rings = {f"ring{n}": "\n".join(["Item Class: Rings", "Rarity: Rare", f"Loop {n}", "Ruby Ring", "--------", "Item Level: 80", "--------", '{ Prefix Modifier "Virile" (Tier: 1) — Life }', "+100(100-119) to maximum Life"]) for n in (1, 2, 3)}
        number = next(i for i, c in enumerate(tree.compact()["classes"]) if c["name"] == "Huntress")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                for nodes, slots in (({"58574": "main", "34785": "main"}, 3), ({"58574": "main"}, 2)):
                    c = {**CHARACTER, "class": {"number": number, "name": "Huntress"}, "ascendancy": {"id": "Huntress3", "name": "Ritualist"}, "tree": {"version": "1_0", "nodes": nodes, "attributes": {}}, "skills": [], "quests": []}
                    bare, worn = (p.ask("load", pob_calc.build(c, gear, "None")) for gear in ({}, rings))
                    self.assertEqual(worn["stats"]["Life"] - bare["stats"]["Life"], 100 * slots)
                    self.assertEqual(slots == 3, any("+1 Ring Slot" in tree.compact()["nodes"][k]["s"] for k in nodes))
            finally:
                p.stop()

    def test_catalysts(self):
        """The game shows the value without the quality of the jewellery. It has to count for worn, new and imported items."""
        def ring(*lines, quality="Life"):
            return "\n".join(["Item Class: Rings", "Rarity: Rare", "Test Loop", "Ruby Ring", "--------", f"Quality ({quality} Modifiers): +20% (augmented)", "--------", "Item Level: 80", "--------", *lines])
        copied = ring('{ Prefix Modifier "Virile" (Tier: 1) — Life  — 20% Increased }', "+100(100-119) to maximum Life", '{ Suffix Modifier "of the Ice" (Tier: 2) — Elemental, Cold, Resistance }', "+38(36-40)% to Cold Resistance")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                bare = p.ask("load", pob_calc.build(CHARACTER, {}, "None"))["stats"]
                new = p.ask("item", 1, "Ring 1", copied)
                worn = p.ask("load", pob_calc.build(CHARACTER, {"ring1": copied}, "None"))
                for stats, item in ((new["stats"], new["item"]), (worn["stats"], worn["items"]["Ring 1"])):
                    self.assertEqual((stats["Life"] - bare["Life"], stats["ColdResistTotal"] - bare["ColdResistTotal"]), (120, 38))
                    self.assertEqual(pob_calc.item_problems(copied, item), [])
                other = p.ask("item", 1, "Ring 1", crafts.with_quality(copied, "Cold", 20))["stats"]  # as in the crafting steps
                self.assertEqual((other["Life"] - bare["Life"], other["ColdResistTotal"] - bare["ColdResistTotal"]), (100, 45))
            finally:
                p.stop()

    def test_runes_with_more_effect(self):
        """The game shows them with it, the program keeps the bare line. Without this a belt like Darkness Enthroned hid all numbers."""
        def item(cls, base, *lines, rune, more, name="Test Stride", rarity="Rare", kind="Suffix"):
            return "\n".join([f"Item Class: {cls}", f"Rarity: {rarity}", name, base, "--------", "Sockets: S S", "--------", f"{rune} (rune)", "--------", f"{{ {kind} Modifier }}", f"{more}% increased effect of Socketed Augment Items", *lines])
        belt = item("Belts", "Fine Belt", "{ Unique Modifier }", "This item gains bonuses from Socketed Items as though it was a Shield", rune="Regenerate 0.8% of maximum Life per second", more=61, name="Darkness Enthroned", rarity="Unique", kind="Unique")
        one, two = (item("Boots", "Rough Greaves", rune=f"+{n}% to Cold Resistance", more=60) for n in (22, 56))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                bare = p.ask("load", pob_calc.build(CHARACTER, {}, "None"))["stats"]
                worn = p.ask("load", pob_calc.build(CHARACTER, {"belt": belt, "boots": one}, "None"))
                self.assertEqual([pob_calc.item_problems(t, worn["items"][s]) for t, s in ((belt, "Belt"), (one, "Boots"))], [[], []])
                self.assertEqual(worn["stats"]["ColdResistTotal"] - bare["ColdResistTotal"], 22)
                new = p.ask("item", 1, "Boots", two)
                self.assertEqual((pob_calc.item_problems(two, new["item"]), new["stats"]["ColdResistTotal"] - bare["ColdResistTotal"]), ([], 57), "28% + 28% in the game, 36% × 1.6 there")
                wrong = p.ask("item", 1, "Boots", item("Boots", "Rough Greaves", rune="+23% to Cold Resistance", more=60))
                self.assertEqual(pob_calc.item_problems(wrong["item"]["name"] and item("Boots", "Rough Greaves", rune="+23% to Cold Resistance", more=60), wrong["item"]), ["+23% to Cold Resistance"], "no rune gives this, so it would count the effect twice")
                iron = item("Boots", "Tasalian Greaves", rune="56% increased Armour, Evasion and Energy Shield", more=60).replace("Sockets: S S", "Armour: 437 (augmented)\n--------\nSockets: S S")  # 280 × 1.56
                there = p.ask("item", 1, "Boots", iron)["item"]
                self.assertEqual((there["armour"], pob_calc.item_problems(iron, there)), (440, []), "two Greater Iron Runes: 28% + 28% in the game, 57% there")
                self.assertEqual(pob_calc.item_problems(iron.replace("437", "431"), there), ["Armour: 431 (augmented)"])
            finally:
                p.stop()

    def test_only_one_support_of_a_category(self):
        """“You cannot have multiple Support Gems of the same Category socketed within one Skill.” The names do not tell, and some belong to two categories."""
        own = ["Accelerated Growth", "Magnified Area I", "Concentrated Area"]
        gem = lambda *supports: [{"name": "Entangle", "level": 10, "quality": 0, "supports": list(supports)}]  # noqa: E731
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                p.ask("load", pob_calc.build({**CHARACTER, "skills": gem(*own)}, {}, "None"))
                asked = {"Malignant Growth": [1], "Magnified Area II": [2], "Vorana's Siege": [2, 3], "Rapid Casting I": [], "No Such Gem": []}
                answer = p.ask("supports", 1, 1, *asked)
                self.assertEqual({n: list(x["instead"]) for n, x in zip(asked, answer["with"])}, asked)
                self.assertEqual([x["known"] for x in answer["with"]], [True] * 4 + [False])
                for n, x in list(zip(asked, answer["with"]))[:4]:
                    p.ask("load", pob_calc.build({**CHARACTER, "skills": gem(*[z for k, z in enumerate(own, 1) if k not in asked[n]], n)}, {}, "None"))
                    alone = p.ask("skills", 1)["skills"][0]
                    self.assertEqual({k: x.get(k) for k in alone if k != "name"}, {k: v for k, v in alone.items() if k != "name"}, n)
            finally:
                p.stop()

    def test_a_corrupted_gem(self):
        """“+1 to Level of all Corrupted Skill Gems” is for those only."""
        amulet = "Item Class: Amulets\nRarity: Rare\nTest Beads\nAmber Amulet\n--------\nItem Level: 80\n--------\n+3 to Level of all Corrupted Skill Gems"
        spark = lambda level, **more: pob_calc.build({**CHARACTER, "skills": [{"name": "Spark", "level": level, "quality": 0, "supports": [], **more}]}, {}, "None")  # noqa: E731
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                bare, with_it = [], []
                for level in (10, 13):
                    p.ask("load", spark(level))
                    bare.append(p.ask("skills", 1)["skills"][0]["AverageDamage"])
                for more in ({}, {"corrupted": True}):
                    p.ask("load", spark(10, **more))
                    with_it.append(p.ask("item", 1, "Amulet", amulet)["skills"][0]["AverageDamage"])
                self.assertEqual(with_it, bare)
                self.assertGreater(bare[1], bare[0])
            finally:
                p.stop()

    def test_every_weapon_set_has_its_own_life_and_defences(self):
        """Also when the first skill only works with the other set: the program would calculate with the weapons of the skill."""
        bow = "Item Class: Bows\nRarity: Normal\nCrude Bow\n--------\nItem Level: 5"
        gear = {"weapon": WAND, "offhand": MANA, "weapon2": bow}
        arrow, both = ({"name": n, "level": 1, "quality": 0, "supports": []} for n in ("Lightning Arrow", "Herald of Ice"))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                found = []
                for skills in ([both, arrow], [arrow, both]):
                    character = p.ask("load", pob_calc.build({**CHARACTER, "skills": skills}, gear, "None"))["stats"]
                    first, second = (p.ask("nodes", n, "")["stats"] for n in (1, 2))
                    self.assertEqual(character, first)
                    self.assertGreater(first["Mana"], second["Mana"], "the focus is only in the first set")
                    self.assertEqual(p.ask("item", 1, "Weapon 1", WAND)["stats"], first)
                    self.assertEqual(p.ask("item", 2, "Weapon 1 Swap", bow)["stats"], second)
                    found.append((first, second))
                self.assertEqual(*found)
            finally:
                p.stop()

    def test_an_aura_and_a_passive_of_one_weapon_set(self):
        """The skill of an item in one set also helps in the others, with the passives of its own set. One of another set made it larger as well, which it does not do in the tree of the program."""
        gear = {"weapon": WAND, "weapon2": "Item Class: Sceptres\nRarity: Normal\nShrine Sceptre\n--------\nSpirit: 100\n--------\nItem Level: 40\n--------\nGrants Skill: Level 14 Purity of Ice"}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                p.ask("load", pob_calc.build(CHARACTER, gear, "None"))
                # 12964: 14% increased Magnitudes, 61836 and 45354: 5% each. Each of them counts everywhere, or only in one set
                ways = {what: ids for what, ids in (("none", ""), ("all", "12964,61836,45354"), ("first", "12964:1,61836:1,45354:1"), ("second", "12964:2,61836:2,45354:2"), ("mixed", "12964,61836:1,45354:1"))}
                cold = {what: [p.ask("nodes", n, ids)["stats"]["ColdResistTotal"] for n in (1, 2)] for what, ids in ways.items()}
                self.assertEqual(cold["first"], cold["none"])
                self.assertEqual(cold["second"], cold["all"])
                self.assertTrue(all(x < y < z for x, y, z in zip(cold["none"], cold["mixed"], cold["all"])), cold)
                self.assertEqual([p.ask("nodes", n, "")["stats"]["ColdResistTotal"] for n in (1, 2)], cold["none"], "nothing of it stays")
            finally:
                p.stop()

    def test_a_skill_is_off_in_the_set_without_its_weapon(self):
        """The program would calculate it with the weapons of the other set, and passives of this set would seem to help it."""
        bow = "Item Class: Bows\nRarity: Normal\nCrude Bow\n--------\nItem Level: 5"
        arrow, both = ({"name": n, "level": 1, "quality": 0, "supports": []} for n in ("Lightning Arrow", "Herald of Ice"))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                for skills in ([both, arrow], [arrow, both]):
                    p.ask("load", pob_calc.build({**CHARACTER, "skills": skills}, {"weapon": WAND, "offhand": MANA, "weapon2": bow}, "None"))
                    for ask in (("skills",), ("nodes", "")):
                        off = [{x["name"]: x["off"] for x in p.ask(ask[0], n, *ask[1:])["skills"]}["Lightning Arrow"] for n in (1, 2)]
                        self.assertEqual(off, [True, False], ask)
                    parts = [sum(x.get("AverageDamage") or 0 for x in p.ask("parts", n)["parts"] if x["name"] == "Lightning Arrow") for n in (1, 2)]
                    self.assertEqual([x > 0 for x in parts], [False, True])
            finally:
                p.stop()

    def test_with_only_what_is_needed_the_numbers_are_the_same(self):
        """Half of the time went into the largest hits next to the damage of every skill, into weapon sets nobody compares, and into modifiers without a say in the damage."""
        bow = "Item Class: Bows\nRarity: Normal\nCrude Bow\n--------\nItem Level: 5"
        skills = [{"name": n, "level": 9, "quality": 0, "supports": []} for n in ("Entangle", "Lightning Arrow")]
        base = RING.split("\n--------\n{")[0]
        items = [base, *(server.wanted.with_modifier(base, {"kind": "prefix", "name": "X", "text": m}) for m in
                         ("+(60-69) to maximum Life", "+(20-25)% to Fire Resistance", "(20-24)% increased Cast Speed", "Adds (5-7) to (9-11) Fire damage to Attacks", "(9-12)% increased Rarity of Items found", "+(10-19) to maximum Life"))]
        a = pob_calc.Asked(pob_calc.find(), {**CHARACTER, "sync": {"time": "", "penalty": -20}, "tree": {**CHARACTER["tree"], "nodes": {}}, "skills": skills}, {"weapon": WAND, "offhand": MANA, "weapon2": bow, "ring1": RING}, "None")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            c = pob_calc.Calculator()
            p = pob_calc.Process(a.folder)
            try:
                p.ask("load", pob_calc.build(a.character, a.gear, a.enemy))
                whole = [{n: p.ask("item", n, "Ring 1", t) for n in (1, 2)} for t in items]
                while (known := c.character(a)) is None:
                    c.wait(.1)
                self.assertEqual(known["problems"], [])
                self.assertEqual([[s["off"] for s in x] for x in known["sets"].values()], [[False, True], [False, False]])
                for t in items:
                    c.more(a, "like", ("ring1", t), base=base)
                for t, w in zip(items, whole):
                    while (r := c.more(a, "like", ("ring1", t), base=base)) is None:
                        c.wait(.1)
                    self.assertEqual((r["stats"], r["sets"][1][0], r["sets"][2][1]), (w[1]["stats"], w[1]["skills"][0], w[2]["skills"][1]), t)
                some = p.ask("item", 2, "Ring 1", items[1], "2", "bare")
                self.assertEqual((some["skills"], "stats" in some), ([False, whole[1][2]["skills"][1]], False))
            finally:
                c.stop()
                p.stop()

    def test_what_the_program_does_not_know(self):
        """Without a skill it calculates the default attack. That is not the damage of a gem it does not have, also not to compare it."""
        bow = "Item Class: Bows\nRarity: Normal\nCrude Bow\n--------\nItem Level: 5"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                skills = [{"name": n, "level": 1, "quality": 0, "supports": ["Martial Tempo"]} for n in ("Lightning Arrow", "No Such Skill")]
                p.ask("load", pob_calc.build({**CHARACTER, "skills": skills}, {"weapon": bow}, "None"))
                for answer in (p.ask("skills", 1), p.ask("nodes", 1, ""), p.ask("item", 1, "Ring 1", RING)):
                    known, unknown = answer["skills"]
                    self.assertGreater(known["AverageDamage"], 0)
                    self.assertEqual(unknown, {"name": "No Such Skill", "minion": False, "off": True})
                self.assertNotIn("AverageDamage", p.ask("supports", 1, 2, "Rapid Attacks I")["with"][0])
            finally:
                p.stop()

    def test_it_reads_only_its_own_folder(self):
        """The ways to open a file: its own sources have to be readable, everything else is refused. With files of our own: whatever is broken here must not touch the real program."""
        code = """import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import engine
folder, library, modules, other = Path(sys.argv[2]), *sys.argv[3:]
lua = engine.start(folder, library, modules, lambda text: None)
ways = {"open": 'io.open(FILE, "rb")', "lines": 'io.lines(FILE)', "input": 'io.input(FILE)', "loadfile": 'loadfile(FILE)', "output": 'io.output(FILE)', "write": 'io.open(FILE, "a")', "remove": 'os.remove(FILE)',
        "require": 'path(FILE) and require((FILE):match("([^/]*)%.lua$")) == "read"', "loader": 'path(FILE) and type(package.loaders[2]((FILE):match("([^/]*)%.lua$"))) == "function"'}
lua.run('function path(file) package.path = file:match("^(.*/)") .. "?.lua" return true end', "path")
file = lambda path: json.dumps(str(path).replace(chr(92), "/"), ensure_ascii=False)
print(json.dumps({k: [lua.run("local ok, x = pcall(function() return " + call.replace("FILE", file(p)) + " end) return ok and x and 1 or 0", "try").decode() for p in (folder / "own.lua", other)] for k, call in ways.items()}))"""
        pob = pob_calc.find()
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as copies, mock.patch.object(pob_calc, "COPIES", Path(copies).resolve()):
            files = own, other = [Path(folder).resolve() / name for name in ("program/own.lua", "somewhere/other.lua")]
            for f in files:
                f.parent.mkdir()
                f.write_text('return "read"', encoding="utf-8")
            r = subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(pob_calc.WORKER.parent), str(own.parent), *pob_calc.libraries(pob), str(other)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(json.loads(r.stdout or "0"), {k: [str(int(k in ("open", "lines", "loadfile", "require", "loader"))), "0"] for k in ("open", "lines", "input", "loadfile", "output", "write", "remove", "require", "loader")}, r.stderr)
            self.assertEqual([f.read_text(encoding="utf-8") for f in files], ['return "read"'] * 2)

    def test_a_gem_is_only_taken_by_its_whole_name(self):
        """The program completes a name like an abbreviation: a gem it does not have became another one, and so did skills of items."""
        staff = "Item Class: Staves\nRarity: Normal\nReaping Staff\n--------\nItem Level: 78\n--------\nGrants Skill: Level 1 Reap"

        def skill(name, *supports):
            return {"name": name, "level": 1, "quality": 0, "supports": list(supports)}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                found = {}
                for name, supports in (("alone", ()), ("Flow", ("Flow",)), ("Rakiata's Flow", ("Rakiata's Flow",))):
                    answer = p.ask("load", pob_calc.build({**CHARACTER, "skills": [skill("Spark", *supports)]}, {"weapon": staff}, "None"))
                    found[name] = [g["known"] for x in answer["groups"] if not x.get("source") for g in x["gems"]], p.ask("skills", 1)["skills"]
                self.assertEqual(found["Flow"], ([True, False], found["alone"][1]))
                self.assertNotEqual(found["Rakiata's Flow"][1], found["alone"][1])
                p.ask("load", pob_calc.build({**CHARACTER, "skills": [skill("Spark"), skill("Reap")]}, {"weapon": staff}, "None"))
                self.assertGreater(p.ask("skills", 1)["skills"][1].get("AverageDamage") or 0, 0, "the skill of the staff")
                more = p.ask("supports", 1, 1, "Flow", "Rakiata's Flow", "Oisín's Oath")["with"]
                self.assertEqual([x["known"] for x in more], [False, True, True], "it writes names without accents")
            finally:
                p.stop()

    def test_a_skill_for_empty_hands(self):
        """Nothing is in the second set, and that is why the skill works with it."""
        bow = "Item Class: Bows\nRarity: Normal\nCrude Bow\n--------\nItem Level: 5"
        gloves = "Item Class: Gloves\nRarity: Unique\nFacebreaker\nStocky Mitts\n--------\nItem Level: 60\n--------\nCan Attack as though using a One Handed Mace while both of your hand slots are empty"
        skills = [{"name": n, "level": 1, "quality": 0, "supports": []} for n in ("Boneshatter", "Lightning Arrow", "Spark")]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            c = pob_calc.Calculator()
            try:
                for n, slot in ((1, "weapon"), (2, "weapon2")):
                    a = pob_calc.Asked(pob_calc.find(), {**CHARACTER, "skills": skills}, {slot: bow, "gloves": gloves}, "None")
                    end = time.monotonic() + 60
                    while not (known := c.character(a)) and time.monotonic() < end:
                        c.wait(1)
                    self.assertEqual({x["name"]: x["set"] for x in pob_calc.own_skills(known["sets"], known["parts"])}, {"Boneshatter": 3 - n, "Lightning Arrow": n, "Spark": n})
            finally:
                running = c.process and c.process.process
                c.stop()
                if running:
                    running.wait(10)  # until then Windows does not delete its files

    def test_a_third_weapon_set(self):
        """Manifold Master: the empty hands are a set of their own, next to the two with weapons."""
        bow = "Item Class: Bows\nRarity: Normal\nCrude Bow\n--------\nItem Level: 5"
        gloves = "Item Class: Gloves\nRarity: Unique\nFacebreaker\nStocky Mitts\n--------\nItem Level: 60\n--------\nCan Attack as though using a One Handed Mace while both of your hand slots are empty"
        character = {**CHARACTER, "class": {"number": 3, "name": "Duelist"}, "ascendancy": {"id": "Duelist1", "name": "Master at Arms"}, "skills": [{"name": n, "level": 1, "quality": 0, "supports": []} for n in ("Boneshatter", "Spark")]}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            c = pob_calc.Calculator()
            try:
                for nodes, found in (([], {"Spark": 1}), (["34463", "50042"], {"Spark": 1, "Boneshatter": 3})):
                    a = pob_calc.Asked(pob_calc.find(), {**character, "tree": {"version": "1_0", "nodes": dict.fromkeys(nodes, "main"), "attributes": {}}}, {"weapon": bow, "weapon2": bow, "gloves": gloves}, "None")
                    end = time.monotonic() + 60
                    while not (known := c.character(a)) and time.monotonic() < end:
                        c.wait(1)
                    self.assertEqual({x["name"]: x["set"] for x in pob_calc.own_skills(known["sets"], known["parts"])}, found)
            finally:
                running = c.process and c.process.process
                c.stop()
                if running:
                    running.wait(10)

    def test_a_skill_of_a_passive_or_an_item(self):
        """The program does not know it as a gem, but it adds the skill itself. The supports are those of the player."""
        wand = "Item Class: Wands\nRarity: Normal\nBone Wand\n--------\nItem Level: 5\n--------\nGrants Skill: Level %d Bone Blast"
        oracle = {**CHARACTER, "tree": {"version": "1_0", "nodes": dict.fromkeys(["56505", "4197"], "main"), "attributes": {}}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())

            def damage(name, level, weapon, *supports, character=oracle):
                skills = [{"name": n, "level": x, "quality": 0, "supports": list(s)} for n, x, s in (("Spark", 5, ()), (name, level, supports), ("No Such Skill", 1, ()))]
                r = p.ask("load", pob_calc.build({**character, "skills": skills}, {"weapon": weapon}, "None"))
                self.assertEqual([g["gems"][0]["known"] for g in r["groups"] if g["gems"][0]["name"] == "No Such Skill"], [False])
                return sum(x.get("AverageDamage") or 0 for x in p.ask("skills", 1)["skills"] if x["name"] == name and not x["off"])
            try:
                self.assertGreater(damage("Moment of Vulnerability", 7, STAFF), 0)
                self.assertGreater(damage("Moment of Vulnerability", 7, STAFF, "Controlled Destruction"), damage("Moment of Vulnerability", 7, STAFF))
                self.assertEqual(damage("Moment of Vulnerability", 7, STAFF, character=CHARACTER), 0, "without the passive")
                self.assertGreater(damage("Bone Blast", 1, wand % 1), 0)
                self.assertEqual(damage("Bone Blast", 5, wand % 5), 0, "it only knows a lower level of it")
            finally:
                p.stop()

    def test_the_offhand_stays(self):
        """A weapon that is tried out takes the offhand off if it needs both hands. The program does not know that a sceptre needs only one."""
        sceptre = "Item Class: Sceptres\nRarity: Normal\nShrine Sceptre\n--------\nSpirit: 100\n--------\nItem Level: 5\n--------\nGrants Skill: Level 1 Impurity"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                for weapon, both in ((sceptre, True), (WAND, True), (STAFF, False)):
                    bare = p.ask("load", pob_calc.build(CHARACTER, {"weapon": weapon}, "None"))["stats"]
                    worn = p.ask("load", pob_calc.build(CHARACTER, {"weapon": weapon, "offhand": MANA}, "None"))["stats"]
                    self.assertEqual(worn["Mana"] > bare["Mana"], both, "next to a staff there is no room for it")
                    self.assertEqual(p.ask("item", 1, "Weapon 1", weapon)["stats"], worn, weapon.split("\n")[2])
            finally:
                p.stop()

    def test_the_real_one(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pob_calc, "COPIES", Path(d)):
            p = pob_calc.Process(pob_calc.find())
            try:
                r = p.ask("load", pob_calc.build({**CHARACTER, "skills": CHARACTER["skills"][:1], "tree": {"version": "1_0", "nodes": {}, "attributes": {}}}, {"ring1": RING, "weapon": STAFF}, "None"))
                self.assertEqual({s: pob_calc.item_problems({"Ring 1": RING, "Weapon 1": STAFF}[s], i) for s, i in r["items"].items()}, {"Ring 1": [], "Weapon 1": []})
                self.assertEqual((r["class"], r["ascendancy"], r["level"]), ("Druid", "Oracle", 40))
                before, after = p.ask("skills", 1)["skills"], p.ask("item", 1, "Ring 2", RING)
                self.assertEqual(before[0]["name"], "Entangle")
                self.assertGreater(before[0]["AverageDamage"], 0)
                self.assertGreater(before[0]["ManaCostRaw"], 0)
                self.assertEqual(before[0]["AreaOfEffectMod"], 1)
                self.assertGreater(len(p.ask("ignored")["lines"]), 100)
                longer = next(x["Duration"] for x in p.ask("nodes", 1, "9009")["skills"])  # “20% increased Skill Effect Duration for Plant Skills”
                self.assertEqual(round(longer / before[0]["Duration"], 2), 1.2, "it only knows “with Plant Skills”")
                parts = p.ask("parts", 1)["parts"]
                self.assertEqual([x["part"] for x in parts], ["Fissures", "Vines"])
                self.assertEqual([parts[0][k] for k in ("AverageDamage", "EnemyDamage")], [before[0][k] for k in ("AverageDamage", "EnemyDamage")])
                self.assertLess(parts[1]["EnemyDamage"], parts[0]["EnemyDamage"])
                self.assertEqual(p.ask("skills", 1)["skills"], before, "looking at the parts changes nothing")
                self.assertEqual(after["stats"]["ColdResistTotal"] - r["stats"]["ColdResistTotal"], 21)
                safety = p.ask("safety")
                self.assertFalse([x for x in safety["refused"] if x.startswith(("write", "read", "popen"))])
                self.assertEqual(safety["pause"], 200, "in the background it must not take twice the memory for a bit of speed")
            finally:
                p.stop()


if __name__ == "__main__":
    unittest.main()
