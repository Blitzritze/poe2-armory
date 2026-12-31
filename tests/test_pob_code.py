"""Export codes of Path of Building 2: reading, preview, taking over, undo, and what must not get in. No downloads needed.

pob-codes.json has codes of characters that do not exist. Path of Building 2 itself made them, “expected” is what it calculates for each item."""
import base64
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import gamedata  # noqa: E402
import pob_code  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402
import translation  # noqa: E402
import tree  # noqa: E402
import trouble  # noqa: E402
import updates  # noqa: E402

DATA = json.loads((ROOT / "tests/pob-codes.json").read_text(encoding="utf-8"))
BASES, GEMS, CODES = DATA["bases"], DATA["gems"], {k: v["code"] for k, v in DATA["characters"].items()}
TREE = {"format": tree.FORMAT, "version": tree.VERSION, "classes": [{"name": "Druid", "start": "1", "ascendancies": [{"id": "Druid1", "name": "Oracle", "start": "8"}]},
                                                                    {"name": "Witch", "start": "7", "ascendancies": [{"id": "Witch1", "name": "Infernalist", "start": "7"}]}],
        "nodes": {k: {"x": 0, "y": 0, "n": f"Node {k}", "t": t, "s": [], **({"a": "Druid1"} if k == "8" else {})}
                  for k, t in {"1": "start", "2": "normal", "3": "attribute", "4": "notable", "5": "attribute", "6": "normal", "7": "start", "8": "asc-start"}.items()},
        "edges": [["1", "2"], ["2", "3"], ["3", "4"], ["4", "5"], ["5", "6"]]}


def pack(xml: str) -> str:
    return base64.urlsafe_b64encode(zlib.compress(xml.encode("utf-8"), 9)).decode()


def build(items: str = "", sets: str = "", skills: str = "", spec: str = "", active: str = "1", head: str = 'level="44" className="Druid" ascendClassName="Oracle"',
          stats: dict | None = None, penalty: int | None = None, items_head: str = "") -> str:
    values = "".join(f'<PlayerStat stat="{k}" value="{v}"/>' for k, v in (stats or {}).items())
    config = f'<Config activeConfigSet="1"><ConfigSet id="1"><Input name="resistancePenalty" number="{penalty}"/></ConfigSet></Config>' if penalty is not None else ""
    return (f'<?xml version="1.0" encoding="UTF-8"?><PathOfBuilding2><Build {head}>{values}</Build><Tree activeSpec="1">{spec}</Tree><Skills activeSkillSet="{active}">{skills}</Skills>'
            f'<Items activeItemSet="{active}" {items_head}>{items}{sets}</Items>{config}</PathOfBuilding2>')


STATS = {"Str": 48, "Dex": 59, "Int": 61, "Life": 976, "EnergyShield": 86, "Mana": 378.4, "Spirit": 60, "Armour": 208, "Evasion": 255, "EvadeChance": 3, "EffectiveBlockChance": 0,
         "FireResist": 75, "FireResistOverCap": 1, "ColdResist": 75, "ColdResistOverCap": 0, "LightningResist": -5, "LightningResistOverCap": 0, "ChaosResist": 7, "ChaosResistOverCap": 0}


def ring(id_: int, *mods: str, name: str = "Loop of Tests", base: str = "Topaz Ring", more: str = "") -> str:
    return f'<Item id="{id_}">Rarity: RARE\n{name}\n{base}\n{more}Item Level: 40\nLevelReq: 20\nImplicits: 0\n' + "\n".join(mods) + "\n<ModRange id=\"1\" range=\"0.5\"/></Item>"


def worn(**slots) -> str:
    return '<ItemSet id="1" title="One">' + "".join(f'<Slot name="{k.replace("_", " ")}" itemId="{v}"/>' for k, v in slots.items()) + "</ItemSet>"


def first(*mods: str, **kw) -> dict:
    """A ring with these lines, as the app reads it."""
    code = pob_code.read(pack(build(ring(1, *mods, **kw), worn(Ring_1=1))))
    return pob_code.gear(code, code["item_sets"][0], BASES)[0]["ring1"]


def lines(item: dict) -> list[str]:
    return sorted(re.sub(r"\s+", " ", poeitem.clean(z)) for m in item["mods"] for z in m["lines"]) + sorted(item["runes"])


def numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text.replace("-", " "))]


class Reasons(unittest.TestCase):
    def test_what_zlib_says_is_only_kept(self):
        """The error remembers its reason. The player and the log have the same sentence as before."""
        code, recent = pack(build()), []
        text = "The code is damaged or not complete. Please copy it again."
        with mock.patch.object(translation, "RECENT", recent), contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                pob_code.unpack(code[:40] + "AAAA" + code[44:])
            except RuntimeError as e:
                self.assertIsInstance(e.__cause__, zlib.error)
                self.assertEqual(trouble.text(e), text)
                translation.problem(e, "/api/import")
        self.assertRegex(recent[0], rf"^[-\d]+ [:\d]+  /api/import: RuntimeError: {re.escape(text)} in pob_code\.py:\d+ \(unpack\)$")
        self.assertEqual((len(recent), out.getvalue()), (1, recent[0] + "\n"))


class Reading(unittest.TestCase):
    """Every item of every character against what Path of Building 2 calculates."""

    def gear(self, name: str) -> dict[str, dict]:
        code = pob_code.read(CODES[name])
        gear, left = pob_code.gear(code, code["item_sets"][0], BASES)
        self.assertEqual(left, [])
        return gear

    def test_all_characters(self):
        kinds = set()
        for name, c in DATA["characters"].items():
            gear = self.gear(name)
            self.assertEqual(set(gear), {pob_code.SLOTS[s] for s in c["expected"]}, name)
            for place, e in c["expected"].items():
                slot = pob_code.SLOTS[place]
                with self.subTest(character=name, slot=slot):
                    x = gear[slot]
                    self.assertEqual((x["unread"], x["problem"]), ([], None))
                    it = poeitem.parse(x["text"])
                    kinds.add(it["class"])
                    self.check_item(it, e)
        self.assertLessEqual({"Bows", "Quivers", "One Hand Maces", "Tower Shields", "Staves", "Sceptres", "Foci", "Spears", "Helmets", "Body Armours", "Gloves", "Boots", "Belts", "Amulets",
                              "Rings", "Life Flasks", "Mana Flasks", "Charms"}, kinds)

    def check_item(self, it: dict, e: dict) -> None:
        own = {k: v for k, v in it["properties"]}
        wanted = [z for line in e["lines"] for z in line.split("\n") if not pob_code._STATE.match(z)]
        got = [z for m in it["mods"] for z in m["lines"]] + it["runes"] + [f"Grants Skill: {s}" for s in it["skills"]]
        for a, b in zip(sorted(poeitem.clean(z) for z in got), sorted(z.strip() for z in wanted), strict=True):
            self.assertEqual(re.sub(r"\d+(?:\.\d+)?", "#", a), re.sub(r"\d+(?:\.\d+)?", "#", b))
            self.assertEqual(numbers(a), numbers(b), a)
        for label, key in (("Armour", "armour"), ("Evasion Rating", "evasion"), ("Energy Shield", "es"), ("Spirit", "spirit")):
            self.assertEqual(numbers(own.get(label, "0"))[0], e.get(key) or 0, label)
        for a in ("str", "dex", "int"):
            self.assertEqual(it["requirements"].get(a, 0), e.get(a) or 0, a)
        self.assertEqual(it["requirements"].get("level", 0), e["level"])
        if "damage" in e:
            for kind in ("Physical", "Fire", "Cold", "Lightning", "Chaos"):
                self.assertEqual(numbers(own.get(f"{kind} Damage", "")), e["damage"].get(kind, []), kind)
            self.assertEqual((numbers(own["Attacks per Second"])[0], numbers(own["Critical Hit Chance"])[0]), (e["aps"], e["crit"]))
        if "duration" in e:
            v = poeitem.flask_values(it) if "amount" in e else poeitem.charm_values(it)
            self.assertEqual((v["duration"], v["max"], v["cost"]), (e["duration"], int(e["charges"]), e["use"]))
            if "amount" in e:
                self.assertAlmostEqual(v["quantity"], e["amount"], delta=.5)

    def test_our_gear_and_back(self):
        """gear.txt → Path of Building 2 → code → the same items as copied in the game."""
        before = server.C
        server.C = server.Paths(ROOT / "tests/demo/Briarwen")
        self.addCleanup(setattr, server, "C", before)
        own, gear = server.read_gear()[0], self.gear("Briarwen")
        self.assertEqual({s for s, it in own.items() if it}, set(gear))
        for slot, x in gear.items():
            with self.subTest(slot=slot):
                a, b = own[slot], poeitem.parse(x["text"])
                self.assertTrue(pob_code.alike(a, b))
                self.assertEqual(lines(a), lines(b))
                self.assertEqual(a["name"].replace("ö", "o"), b["name"], "Path of Building writes names without accents")
                for f in ("class", "rarity", "base", "ilvl", "quality", "requirements", "sockets", "skills", "flags"):
                    self.assertEqual(a[f], b[f], f)
                self.assertEqual(sorted((m["kind"], tuple(m["flags"]), poeitem.clean(z)) for m in a["mods"] for z in m["lines"]),
                                 sorted((m["kind"], tuple(m["flags"]), poeitem.clean(z)) for m in b["mods"] for z in m["lines"]))
                self.assertEqual((poeitem.values(a), poeitem.more_stats(a)), (poeitem.values(b), poeitem.more_stats(b)))
                if "Flasks" in a["class"]:
                    self.assertEqual(poeitem.flask_values(a), poeitem.flask_values(b))
                if a["class"] == "Charms":  # what a charm does is not in the code
                    self.assertEqual({**poeitem.charm_values(a), "effect": []}, poeitem.charm_values(b))

    def test_two_sets(self):
        gear = self.gear("two weapons")
        self.assertTrue(gear["weapon2"]["same"])
        self.assertNotIn("same", gear["offhand2"])
        self.assertEqual([poeitem.parse(gear[s]["text"])["class"] for s in ("weapon", "offhand", "weapon2", "offhand2")], ["One Hand Maces"] * 3 + ["Tower Shields"])
        self.assertIn("Corrupted", poeitem.parse(gear["offhand"]["text"])["flags"])

    def test_third_set(self):
        items = "".join(ring(n, "+1 to Strength", name=f"Club {n}", base="Slim Mace") for n in (1, 2, 3))
        slots = '<ItemSet id="1"><Slot name="Weapon 1" itemId="1"/><Slot name="Weapon 1 Set 3" itemId="2"/><Slot name="Weapon 2 Set 3" itemId="3"/><Slot name="Weapon 1 Swap" itemId="1"/></ItemSet>'
        code = pob_code.read(pack(build(items, slots)))
        gear, left = pob_code.gear(code, code["item_sets"][0], BASES)
        self.assertEqual(({s: x["name"] for s, x in gear.items()}, left), ({"weapon": "Club 1", "weapon2": "Club 1", "weapon3": "Club 2", "offhand3": "Club 3"}, []))
        self.assertEqual([s for s, x in gear.items() if x.get("same")], ["weapon2"])

    def test_six_charms(self):
        gear = self.gear("six charms")
        self.assertEqual([s for s in gear if s.startswith("charm")], poeitem.CHARM_SLOTS)

    def test_flags(self):
        gear = self.gear("bow")
        self.assertIn("Fractured Item", poeitem.parse(gear["weapon"]["text"])["flags"])
        self.assertIn("Quality (Life Modifiers): +20%", gear["ring1"]["text"])
        staff = poeitem.parse(self.gear("staff")["amulet"]["text"])
        self.assertIn("Mirrored", staff["flags"])
        mace = poeitem.parse(self.gear("two weapons")["weapon"]["text"])
        self.assertTrue(any("desecrated" in m["flags"] for m in mace["mods"]))

    def test_skills(self):
        code = pob_code.read(CODES["Briarwen"])
        s = pob_code.skills(code, code["skill_sets"][0], GEMS, "1")
        self.assertEqual([(x["name"], x["level"], x["quality"], len(x["supports"])) for x in s["skills"]],
                         [("Entangle", 10, 10, 3), ("Thrashing Vines", 10, 0, 3), ("Thunderstorm", 9, 0, 2), ("Ravenous Swarm", 6, 0, 2), ("Attrition", 6, 0, 0)])
        self.assertEqual((code["level"], code["class"], code["ascendancy"]), (40, "Druid", "Oracle"))

    def test_passives(self):
        code = pob_code.read(CODES["Briarwen"])
        t, own = pob_code.passives(code["trees"][0]), json.loads((ROOT / "tests/demo/Briarwen/passive-tree.json").read_text(encoding="utf-8"))["current"]
        self.assertLessEqual(set(own["nodes"]), set(t["nodes"]))
        # What is in this code. The demo character has got the attributes it did not name in the meantime
        self.assertEqual((t["version"], t["attributes"]), ("1.0", {"1433": "dex", "11248": "dex", "15782": "dex", "31238": "str", "44495": "str", "44872": "int", "46628": "str", "48552": "str"}))
        s = pob_code.read(pack(build(spec='<Spec treeVersion="1_0" nodes="2,3,4"><WeaponSet1 nodes="3"/><WeaponSet2 nodes="4,99"/></Spec>')))
        self.assertEqual(pob_code.passives(s["trees"][0])["nodes"], {"2": "main", "3": "set1", "4": "set2"})
        s = pob_code.read(pack(build(spec='<Spec treeVersion="1_0" nodes="2,3,4"><WeaponSet3 nodes="4"/></Spec>')))
        t = pob_code.passives(s["trees"][0])
        self.assertEqual((t["nodes"], t["third"]), ({"2": "main", "3": "main"}, ["4"]), "points of the third set are not points that always count")


class Lines(unittest.TestCase):
    """Values with ranges, and the lines the app cannot use: shown, not guessed."""

    def one(self, *mods: str, **kw) -> list[str]:
        x = first(*mods, **kw)
        self.assertEqual(x["unread"], [])
        return [z for m in poeitem.parse(x["text"])["mods"] for z in m["lines"]]

    def test_ranges(self):
        for text, value in (("{range:0.5}+(10-20) to maximum Life", "+15 to maximum Life"), ("{range:0.894737}+(40-59) to maximum Life", "+57 to maximum Life"),
                            ("{range:1}+(10-20)% to Fire Resistance", "+20% to Fire Resistance"), ("{range:0.5}(10-15)% increased Cast Speed", "13% increased Cast Speed"),
                            ("{range:0.5}(-20--10)% increased Cast Speed", "15% reduced Cast Speed"), ("{range:0.5}Adds (1-3) to (10-20) Fire Damage to Attacks", "Adds 2 to 15 Fire Damage to Attacks"),
                            ("{range:0.496}+(5-10)% to Critical Hit Chance", "+7.48% to Critical Hit Chance"), ("{range:0.8}Leech (7-7.9)% of Physical Attack Damage as Life", "Leech 7.72% of Physical Attack Damage as Life"),
                            ("{range:0.888889}(3.1-4) Life Regeneration per second", "3.9 Life Regeneration per second"), ("{range:0}+(0-30) to maximum Mana", "+0 to maximum Mana")):
            self.assertEqual(self.one(text), [value], text)

    def test_values_per_second(self):
        """The game stores them as whole numbers per minute, so 0.59 charges per second do not exist. The values are the ones of Path of Building 2, it refuses the character otherwise."""
        belt = "Flasks gain (0.57-0.62) charges per Second"
        self.assertEqual([self.one(f"{{range:{x / 10}}}{belt}")[0].split()[2] for x in range(11)], ["0.57", "0.58", "0.58", "0.58", "0.58", "0.6", "0.6", "0.6", "0.62", "0.62", "0.62"])
        for text, value in (("{range:0.46}Regenerate (1-2)% of maximum Life per second", "Regenerate 1.47% of maximum Life per second"),
                            ("{range:0.34}Regenerate (1-2)% of maximum Life per second while Ignited", "Regenerate 1.3% of maximum Life per second while Ignited"),
                            ("{range:0.95}Minions Regenerate (1-2)% of maximum Life per second", "Minions Regenerate 2% of maximum Life per second"),
                            ("{range:0.5}(10-15)% increased Area of Effect per second you've been stationary", "13% increased Area of Effect per second you've been stationary")):
            self.assertEqual(self.one(text), [value], text)

    def test_tags(self):
        x = poeitem.parse(first("{enchant}{rune}+10% to Fire Resistance", "{tags:life}{prefix}{fractured}+20 to maximum Life", "{suffix}{crafted}+5 to Strength", "{enchant}Allocates Catalysis")["text"])
        self.assertEqual(x["runes"], ["+10% to Fire Resistance"])
        self.assertEqual([(m["kind"], m["flags"], m["lines"]) for m in x["mods"]],
                         [("mod", [], ["Allocates Catalysis (enchant)"]), ("prefix", ["fractured"], ["+20 to maximum Life"]), ("suffix", ["crafted"], ["+5 to Strength"])])
        self.assertEqual(x["flags"], ["Fractured Item"])

    def test_catalysts(self):
        """The quality of jewellery only makes some modifiers stronger. Path of Building needs to know what they are about, as the game writes it."""
        mods = ("{tags:life}{prefix}+100 to maximum Life", "{tags:elemental,cold,resistance}{suffix}+38% to Cold Resistance", "{suffix}+5 to Strength")
        x = first(*mods, more="Catalyst: Flesh\nCatalystQuality: 20\n")
        self.assertIn("\nQuality (Life Modifiers): +20% (augmented)\n", x["text"])
        self.assertIn("\n{ Prefix Modifier — Life }\n+100 to maximum Life\n{ Suffix Modifier — Elemental, Cold, Resistance }\n+38% to Cold Resistance\n{ Suffix Modifier }\n+5 to Strength", x["text"])
        self.assertEqual([m["kind"] for m in poeitem.parse(x["text"])["mods"]], ["prefix", "suffix", "suffix"])
        self.assertNotIn("—", first(*mods)["text"], "nobody needs it without a catalyst")
        magic = pack(build('<Item id="1">Rarity: MAGIC\nStout Topaz Ring of Tests\nCatalyst: Flesh\nCatalystQuality: 20\nItem Level: 40\nLevelReq: 20\nImplicits: 0\n'
                           "{tags:mana}{prefix}+20 to maximum Mana\n{tags:mana,life}{prefix}+30 to maximum Life</Item>", worn(Ring_1=1)))
        code = pob_code.read(magic)
        self.assertIn(' — Mana, Life }\n+20 to maximum Mana\n+30 to maximum Life', pob_code.gear(code, code["item_sets"][0], BASES)[0]["ring1"]["text"], "one modifier with two lines")

    def test_second_line_stays_with_the_first(self):
        x = poeitem.parse(first("{prefix}Skills have a chance", "to do something", "{suffix}+5 to Strength")["text"])
        self.assertEqual([m["lines"] for m in x["mods"]], [["Skills have a chance", "to do something"], ["+5 to Strength"]])

    def test_unread_lines(self):
        for text in ("+(10-20) to maximum Life", "{range:nan}+(10-20) to maximum Life", "{shiny}+5 to Strength", "{disabled}+5 to Strength", "{range:0.5}{corruptedRange:1.1}+(10-20) to Strength",
                     "{variant:1}+5 to Strength", "+12345678901 to Strength"):
            x = first(text, "+7 to Dexterity")
            self.assertEqual(len(x["unread"]), 1, text)
            self.assertEqual([m["lines"] for m in poeitem.parse(x["text"])["mods"]], [["+7 to Dexterity"]], text)

    def test_variants(self):
        more = "Variant: Old\nVariant: New\nSelected Variant: 2\n"
        self.assertEqual(self.one("{variant:1}+5 to Strength", "{variant:2}+9 to Strength", "{variant:1,2}+1 to Dexterity", more=more), ["+9 to Strength", "+1 to Dexterity"])
        both = more + "Has Alt Variant: true\nSelected Alt Variant: 1\n"
        self.assertEqual(self.one("{variant:1}+5 to Strength", "{variant:2}+9 to Strength", more=both), ["+5 to Strength", "+9 to Strength"])
        groups = "Version: A\nVersion: B\nSelected Version: 1\nVariant: X\nVariant: Y\nSelected Variant Group: 1=2\n"
        self.assertEqual(self.one("{version:1}+1 to Strength", "{version:2}+2 to Strength", "{group:1}{variant:1}+3 to Strength", "{group:1}{variant:2}+4 to Strength", more=groups), ["+1 to Strength", "+4 to Strength"])

    def test_the_same_variant_twice(self):
        more = "Variant: A\nVariant: B\nSelected Variant: 1\nHas Alt Variant: true\nSelected Alt Variant: 1\nHas Alt Variant Two: true\nSelected Alt Variant Two: 2\n"
        self.assertEqual(self.one("{variant:1}Legacy of A", "{variant:2}Legacy of B", more=more + "Allow Duplicate Variants: true\n"), ["Legacy of A", "Legacy of A", "Legacy of B"])
        self.assertEqual(self.one("{variant:1}Legacy of A", "{variant:2}Legacy of B", more=more), ["Legacy of A", "Legacy of B"])

    def weapon(self, *mods: str, base: str = "Slim Mace", more: str = "") -> dict:
        code = pob_code.read(pack(build(ring(1, *mods, base=base, more=more), worn(Weapon_1=1))))
        return pob_code.gear(code, code["item_sets"][0], BASES)[0]["weapon"]

    def test_attacks_per_second(self):
        """Values of two real items: the game cuts the time of an attack to whole milliseconds. Path of Building shows 1.44 and 1.53 for them."""
        for ms, faster, shown in ((741, 7, "1.45"), (769, 18, "1.54"), (741, 0, "1.35"), (769, 0, "1.30")):
            self.assertIn(f"Attacks per Second: {shown}", pob_code.weapon_lines({"time": ms}, [f"{faster}% increased Attack Speed"] if faster else [], 0))

    def test_items_pasted_as_text(self):
        """Path of Building keeps what it does not know of a text from the game: explanations, the price, what a charm does."""
        text = ("Rarity: MAGIC\nLong Slate Charm of Tests\nCrafted: true\nItem Level: 38\nLevelReq: 25\nImplicits: 1\nUsed when you become Poisoned\n{prefix}18% increased Duration\n"
                "Lasts 3,50 Seconds\nConsumes 20 of 40 Charges on use\nCurrently has 0 Charges\n+25% to Fire Resistance\nNote: ~b/o 1 transmute\n"
                "Used automatically when condition is met. Can only hold charges while in belt. Refill at Wells or by killing monsters.\n{suffix}+5% to Cold Resistance")
        bases = {"Slate Charm": [{"id": "x", "class": "UtilityFlask", "level": 25, "duration": 3, "charges": 40, "use": 20}]}
        code = pob_code.read(pack(build(f'<Item id="1">{text}</Item>', worn(Charm_1=1))))
        x = pob_code.gear(code, code["item_sets"][0], bases)[0]["charm1"]
        it = poeitem.parse(x["text"])
        self.assertEqual((x["problem"], x["unread"]), (None, []))
        self.assertEqual([z for m in it["mods"] for z in m["lines"]], ["Used when you become Poisoned", "18% increased Duration", "+5% to Cold Resistance"])
        self.assertIn("+25% to Fire Resistance", it["other"])  # not a modifier
        self.assertNotIn("Note", x["text"])

    def test_names_of_magic_items(self):
        """The name says what the modifiers are called. All lines of a kind are one modifier."""
        bases = {"Mana Flask": [{"id": "a", "class": "ManaFlask"}], "Gargantuan Mana Flask": [{"id": "b", "class": "ManaFlask", "mana": 100, "duration": 2, "charges": 75, "use": 10}]}
        self.assertEqual(pob_code.affix_names("Hearty Gargantuan Mana Flask of the Mixologist", bases), {"prefix": "Hearty", "suffix": "of the Mixologist"})
        self.assertEqual((pob_code.affix_names("Gargantuan Mana Flask", bases), pob_code.affix_names("Something", bases)), ({}, {}))
        text = ("Rarity: MAGIC\nHearty Gargantuan Mana Flask of the Mixologist\nImplicits: 0\n{prefix}53% increased Recovery rate\n{suffix}22% reduced Charges per use\n"
                "{prefix}Removes 15% of Mana Recovered from Life when used")
        code = pob_code.read(pack(build(f'<Item id="1">{text}</Item>', worn(Flask_2=1))))
        it = poeitem.parse(pob_code.gear(code, code["item_sets"][0], bases)[0]["flask2"]["text"])
        self.assertEqual([(m["kind"], m["name"], len(m["lines"])) for m in it["mods"]], [("prefix", "Hearty", 2), ("suffix", "of the Mixologist", 1)])
        self.assertEqual(it["icon_names"], ["Gargantuan Mana Flask"])
        copied = poeitem.parse("Item Class: Charms\nRarity: Magic\nInvestigator's Antidote Charm of the Plentiful\n--------\nItem Level: 38")  # without names of the modifiers
        self.assertIn("Antidote Charm", copied["icon_names"])

    def test_what_belongs_to_the_weapon(self):
        """“increased Fire Damage” is a bonus of the character, “increased Physical Damage” one of the weapon."""
        b = BASES["Slim Mace"][0]
        own = lambda *mods, **kw: dict(poeitem.parse(self.weapon(*mods, **kw)["text"])["properties"])  # noqa: E731
        p = own("Adds 10 to 20 Fire Damage", "50% increased Fire Damage", "90% increased Elemental Damage", "20% increased Attack Speed", "50% increased Critical Hit Chance", "+1% to Critical Hit Chance")
        self.assertEqual((numbers(p["Physical Damage"]), numbers(p["Fire Damage"])), ([b["low"], b["high"]], [10, 20]))
        self.assertEqual((numbers(p["Attacks per Second"]), numbers(p["Critical Hit Chance"])), ([round(round(1000 / b["time"], 2) * 1.2, 2)], [(b["crit"] + 1) * 1.5]))
        p = own("Adds 10 to 20 Physical Damage", "100% increased Physical Damage", more="Quality: 20\n")
        self.assertEqual(numbers(p["Physical Damage"]), [pob_code.rounded((b["low"] + 10) * 2 * 1.2), pob_code.rounded((b["high"] + 20) * 2 * 1.2)])
        self.assertEqual(numbers(own("Adds 10 to 20 Cold Damage", "Has 50% increased Elemental Damage")["Cold Damage"]), [15, 30])
        self.assertNotIn("Physical Damage", own("No Physical Damage"))

    def test_modifiers_that_change_others(self):
        x = self.weapon("20% increased Physical Damage", "14% increased Explicit Physical Modifier magnitudes")
        self.assertEqual((x["text"], "makes others stronger" in x["problem"]), (None, True))

    def test_second_line_with_a_range(self):
        self.assertEqual(self.one("{range:0.5}Gain (10-20) of something", "and (30-40) of something else"), ["Gain 15 of something", "and 35 of something else"])

    def test_flasks(self):
        def flask(*mods):
            code = pob_code.read(pack(build('<Item id="1">Rarity: MAGIC\nColossal Life Flask\nImplicits: 0\n' + "\n".join(mods) + "</Item>", worn(Flask_2=1))))
            return pob_code.gear(code, code["item_sets"][0], BASES)[0]["flask1"]
        v = poeitem.flask_values(poeitem.parse(flask("47% less Duration", "20% reduced Charges per use", "+15 to maximum Charges")["text"]))
        self.assertEqual((v["quantity"], v["duration"], v["cost"], v["max"]), (450, 2.1, 8, 90))
        self.assertTrue(flask("100% reduced Recovery rate")["text"], "no division by zero")
        self.assertEqual(flask("90% less Life Recovered")["unread"], ["90% less Life Recovered"])

    def test_the_same_item(self):
        game = lambda *rows: poeitem.parse("Item Class: Rings\nRarity: Rare\nMaelström Nail\nTopaz Ring\n--------\nItem Level: 40\n--------\n" + "\n".join(rows))  # noqa: E731
        mods = ('{ Prefix Modifier "Hale" (Tier: 9) — Life }', "+20(15-24) to maximum Life")
        own = poeitem.parse(first("{prefix}+20 to maximum Life", name="Maelstrom Nail")["text"])
        self.assertTrue(pob_code.alike(game(*mods), own))
        for other in (game(*mods, "--------", "Corrupted"), game(mods[0], "+21(15-24) to maximum Life"), game(*mods, "--------", "Quality (Life Modifiers): +20%")):
            self.assertFalse(pob_code.alike(other, own))
        corrupted = poeitem.parse(first("{prefix}+20 to maximum Life", "Twice Corrupted", name="Maelstrom Nail")["text"])
        self.assertTrue(pob_code.alike(game(*mods, "--------", "Twice Corrupted"), corrupted))
        for told, shown, same in (("0.2", "0.20(0.17-0.20)", True), ("1", "1.00", True), ("0.2", "0.25", False), ("2", "20", False)):  # Path of Building leaves out zeros at the end
            text = "Gains {} Charges per Second"
            self.assertIs(pob_code.alike(game("{ Suffix Modifier }", text.format(shown)), poeitem.parse(first("{suffix}" + text.format(told), name="Maelstrom Nail")["text"])), same, (told, shown))

    def test_gems(self):
        groups = ('<Skill enabled="true"><Gem gemId="x/SkillGemEntangle" level="10" corruptLevel="1"/></Skill><Skill enabled="true" removed="true" source="Item:1:Pole"><Gem gemId="x/SupportGemArcaneTempo"/></Skill>'
                  '<Skill enabled="true" removed="true"><Gem gemId="x/SkillGemThunderstorm" level="3"/></Skill>')
        code = pob_code.read(pack(build(skills=f'<SkillSet id="1">{groups}</SkillSet>')))
        s = pob_code.skills(code, code["skill_sets"][0], GEMS, "1")
        self.assertEqual(([(x["name"], x["level"]) for x in s["skills"]], s["weapon"]), ([("Entangle", 11)], []))

    def test_bases(self):
        self.assertIn("is not in the data of the app", first("+5 to Strength", base="Ring of Nowhere")["problem"])
        twice = {"Topaz Ring": [{"id": "a", "class": "Ring"}, {"id": "b", "class": "Ring", "str": 20}]}
        code = pob_code.read(pack(build(ring(1, "+1 to Strength"), worn(Ring_1=1))))
        self.assertIn("Several bases", pob_code.gear(code, code["item_sets"][0], twice)[0]["ring1"]["problem"])
        alike = {"Topaz Ring": [{"id": "a", "class": "Ring", "str": 20, "marks": ["fire_implicit_skill"]}, {"id": "b", "class": "Ring", "str": 20, "marks": ["cold_implicit_skill"]}, {"id": "c", "class": "Ring", "str": 20, "unique": True}]}
        self.assertIn("20 Str", pob_code.gear(code, code["item_sets"][0], alike)[0]["ring1"]["text"], "like the three Shrine Sceptres")
        code = pob_code.read(pack(build(ring(1, "+1 to Strength", more="Base Type Id: b\n"), worn(Ring_1=1))))
        self.assertIn("20 Str", pob_code.gear(code, code["item_sets"][0], twice)[0]["ring1"]["text"])
        fire = {"Topaz Ring": [{"id": "a", "class": "Bow", "low": 1, "high": 2, "time": 800, "more": True}]}
        self.assertIn("elemental damage of its own", pob_code.gear(code, code["item_sets"][0], fire)[0]["ring1"]["problem"])

    def test_places(self):
        items = "".join(ring(n, "+1 to Strength", name=f"Ring {n}") for n in (1, 2, 3))
        code = pob_code.read(pack(build(items, worn(Ring_1=1, Ring_3=2, Helmet=3, Ring_2=77))))
        gear, left = pob_code.gear(code, code["item_sets"][0], BASES)
        self.assertEqual((list(gear), left), (["ring1", "ring3"], ["Ring 3 (Helmet)"]))


class Hostile(unittest.TestCase):
    """A code comes from somewhere else. Whatever is in it: one sentence, quickly, and nothing else."""

    def refused(self, text: str) -> str:
        began = time.monotonic()
        with self.assertRaises(RuntimeError) as e:
            pob_code.read(text)
        self.assertLess(time.monotonic() - began, 5)
        self.assertRegex(str(e.exception), r"^[^\n]{10,120}$")
        return str(e.exception)

    def test_no_code(self):
        self.assertIn("no code", self.refused("  \n "))
        for text in ("hello", "https://example.com/x", "{}", "a" * 50, "é" * 60, base64.b64encode(b"just a text, nothing packed").decode(), "\x00\x01" * 30):
            self.assertIn("not an export code", self.refused(text))

    def test_damaged(self):
        for n in (40, 1001, 1002, 1003, 3000):
            self.assertIn("damaged", self.refused(CODES["bow"][:n]))
        self.assertIn("damaged", self.refused(CODES["bow"][:500] + "AAAA" + CODES["bow"][504:]))

    def test_written_differently(self):
        want = pob_code.read(CODES["bow"])["level"]
        code = CODES["bow"]
        for text in (f"\ufeff  {code}\n", "\r\n".join(code[i:i + 76] for i in range(0, len(code), 76)), code.rstrip("="), code.replace("-", "+").replace("_", "/"), pob_code.unpack(code)):
            self.assertEqual(pob_code.read(text)["level"], want)

    def test_too_large(self):
        bomb = base64.urlsafe_b64encode(zlib.compress(b"<PathOfBuilding2>" + b" " * 200_000_000, 9)).decode()
        self.assertLess(len(bomb), 400_000)
        self.assertIn("too large", self.refused(bomb))
        self.assertIn("too large", self.refused("A" * (pob_code.MAX_CODE + 1)))
        self.assertIn("too large", self.refused("<" + "A" * (pob_code.MAX_XML + 1)))
        self.assertIn("too large", self.refused(pack("<PathOfBuilding2>" + "<a>" * 5000)))
        self.assertIn("too large", self.refused(pack("<PathOfBuilding2>" + "<a/>" * (pob_code.MAX_NODES + 1) + "</PathOfBuilding2>")))

    def test_entities(self):
        laughs = '<!DOCTYPE x [<!ENTITY a "ha"><!ENTITY b "&a;&a;&a;&a;">]><PathOfBuilding2>&b;</PathOfBuilding2>'
        for xml in (laughs, '<!DOCTYPE x SYSTEM "file:///etc/passwd"><PathOfBuilding2/>', '<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]><PathOfBuilding2>&a;</PathOfBuilding2>'):
            self.assertIn("not a build", self.refused(pack(xml)))

    def test_other_content(self):
        self.assertIn("first Path of Exile", self.refused(pack("<PathOfBuilding><Build/></PathOfBuilding>")))
        self.assertIn("not a build", self.refused(pack("<html><body/></html>")))
        for xml in ("<PathOfBuilding2><Build", "<PathOfBuilding2>&nbsp;</PathOfBuilding2>", "<PathOfBuilding2></Build></PathOfBuilding2>", "<a/><b/>", "<PathOfBuilding2>&#0;</PathOfBuilding2>"):
            self.assertIn("damaged", self.refused(pack(xml)))

    def test_odd_content(self):
        """Nothing of this is an error of the app."""
        for xml in (build(head=""), build(head='level="99999999999999999999" className=""'), build(head='level="-5"'), build(items="<Item/><Item id='1'/><Item id='x'>\n\n</Item>", sets=worn(Ring_1=1, Ring_2="x")),
                    build(items='<Item id="1">Rarity: RARE</Item><Item id="2">Rarity: NONSENSE\na\nb\nImplicits: 0</Item><Item id="3">Rarity: RARE\nx\nTopaz Ring\nImplicits: 99999999999</Item>',
                          sets=worn(Ring_1=1, Ring_2=2, Belt=3)),
                    build(items=f'<Item id="1">{"a" * 100_000}</Item><Item id="2">Rarity: RARE\nx\nTopaz Ring\nImplicits: 0\n{"+1 to Strength" + chr(10) * 1 * 1}{"x: " * 60_000}</Item>', sets=worn(Ring_1=1, Ring_2=2)),
                    build(items=ring(1, *["+1 to Strength"] * 50_000), sets=worn(Ring_1=1)), build(items=ring(1, "{" * 10_000, "{a:" * 10_000, "(" * 10_000, "+(1-" * 10_000), sets=worn(Ring_1=1)),
                    build(sets='<ItemSet id="1">' + "".join(f'<Slot name="S{i}" itemId="1"/>' for i in range(20_000)) + "</ItemSet>", items=ring(1, "+1 to Strength")),
                    build(skills='<SkillSet id="1">' + '<Skill><Gem nameSpec="x" level="abc"/><Gem/></Skill>' * 5000 + "</SkillSet>"), build(spec='<Spec nodes=""/><Spec/><Spec nodes="a,b,,1"/>')):
            began = time.monotonic()
            code = pob_code.read(pack(xml))
            for s in code["item_sets"]:
                pob_code.gear(code, s, BASES)
            for s in code["skill_sets"]:
                pob_code.skills(code, s, GEMS, "1")
            for t in code["trees"]:
                pob_code.passives(t)
                pob_code.jewels(code, t)
            self.assertLess(time.monotonic() - began, 5)
            self.assertLessEqual(code["level"], 100)

    def test_slow_texts(self):
        """Short codes that would keep the app busy for minutes."""
        game = "Item Class: Rings\nRarity: Rare\nLoop\nTopaz Ring\n--------\nItem Level: 5\n--------\n"
        for text in ("{a}" * 400_000, "{tags:" + "a," * 400_000 + "}x", " " * 900_000 + "x"):
            for raw in (f"Rarity: RARE\nLoop\nTopaz Ring\nImplicits: 0\n{text}", f"{game}{text}", f"{game}{{ Modifier{' ' * 900}x", f"Rarity: RARE\n{text}\nTopaz Ring\nImplicits: 0"):
                began = time.monotonic()
                code = pob_code.read(pack(build(f'<Item id="1">{raw}</Item>', worn(**{s.replace(" ", "_"): 1 for s in pob_code.SLOTS}))))
                pob_code.gear(code, code["item_sets"][0], BASES)
                pob_code.base_names(code)
                self.assertLess(time.monotonic() - began, 3, raw[:80])
        x = poeitem.parse(first("+1 to Strength", more=f"Sockets: {'S ' * 700}\n")["text"])
        self.assertEqual(x["sockets"], pob_code.MAX_SOCKETS)

    def test_characters_that_end_a_line(self):
        """Some characters are a new line for the reader of gear.txt, but not for the game."""
        game = "Item Class: Rings\nRarity: Rare\nLoop\nTopaz Ring\n--------\nItem Level: 5\n--------\n"
        for c in "\u2028\u2029\x85\x0b\x0c\x1c\x1d\x1e":
            evil = f"+5 to Strength{c}helmet:{c}(gone)"
            for raw in (f"{game}{evil}", f"Rarity: RARE\nLoop{c}helmet:{c}x\nTopaz Ring\nImplicits: 0\n{evil}"):
                code = pob_code.read(pack(build(f'<Item id="1">{raw}</Item>', worn(Ring_1=1))))
                x = pob_code.gear(code, code["item_sets"][0], BASES)[0]["ring1"]
                self.assertEqual((x["text"] or "").splitlines(), (x["text"] or "").split("\n"))
                self.assertFalse([z for z in (x["text"] or "").splitlines() if z.startswith("helmet:")])

    def test_lines_with_a_meaning(self):
        """A modifier called “helmet:” would begin a new slot in gear.txt."""
        for text in ("helmet:", "Life Flask:", "gold: 5", "===== 2026-12-01 =====", "--------", "{ Prefix Modifier }", "Item Class: Rings", "weapon2:"):
            x = first(text, "+7 to Dexterity")
            self.assertEqual([z for m in poeitem.parse(x["text"])["mods"] for z in m["lines"]], ["+7 to Dexterity"], text)
            self.assertIsNone(first("+7 to Dexterity", name=text)["text"], text)
        for header in (*server.SLOT_HEADERS, *server.OLD_SLOT_HEADERS):
            self.assertFalse(pob_code.harmless(f"{header}:"))
            self.assertFalse(pob_code.harmless(f"{header.title()}:"))
        game = 'Item Class: Rings\nRarity: Rare\nLoop\nTopaz Ring\n--------\nItem Level: 5\n--------\nboots:\nnothing'
        code = pob_code.read(pack(build(f'<Item id="1">{game}</Item><Item id="2">{game.replace("boots:", "+1 to Strength")}</Item>', worn(Ring_1=1, Ring_2=2))))
        gear, _ = pob_code.gear(code, code["item_sets"][0], BASES)
        self.assertEqual((gear["ring1"]["text"], bool(gear["ring2"]["text"])), (None, True))

    def test_lines_the_game_never_writes(self):
        """They are not taken over, on both ways an item can be in a code. And an item that is stored with them already can still be shown."""
        game = "Item Class: Rings\nRarity: Rare\nLoop\nTopaz Ring\n--------\nItem Level: 5\n--------\n+7 to Dexterity\n"
        for odd in (f"+{'9' * 400} to maximum Life", "+1 to " * 100, "x" * 600):
            with self.subTest(odd=odd[:20]):
                code = pob_code.read(pack(build(f'<Item id="1">{game}{odd}</Item><Item id="2">{game}</Item>', worn(Ring_1=1, Ring_2=2))))
                gear, _ = pob_code.gear(code, code["item_sets"][0], BASES)
                self.assertEqual((gear["ring1"]["text"], bool(gear["ring2"]["text"])), (None, True))
                if len(odd) != 600:  # there it is cut off after 400 characters, as before
                    self.assertEqual([z for m in poeitem.parse(first("+7 to Dexterity", odd)["text"])["mods"] for z in m["lines"]], ["+7 to Dexterity"])
                self.assertEqual({k: v for k, v in poeitem.parse(game + odd).items() if k != "text"}, {k: v for k, v in poeitem.parse(game).items() if k != "text"})
        self.assertIsNone(first(*["+7 to Dexterity"] * 300)["text"], "nor one with that many lines")


class Links(unittest.TestCase):
    def test_only_the_list(self):
        for link in ("https://example.com/abc", "https://pastebin.com.evil.example/abcdefgh", "https://evil.example/pastebin.com/abcdefgh", "file:///etc/passwd", "https://pastebin.com/../x", "http://127.0.0.1/abcdefgh",
                     "https://pobb.in.evil.example/abcdefgh", "https://pobb.in@evil.example/abcdefgh", "https://pobb.in/u/../abcdefgh", "https://pobb.in/oauth2/abcdefgh", "https://pobb.in/abcdefgh?x=/raw"):
            self.assertTrue(pob_code.is_link(link) or link.startswith("file"))
            with mock.patch("urllib.request.build_opener", side_effect=AssertionError("no request")), self.assertRaisesRegex(RuntimeError, "can only open links"):
                pob_code.fetch(link)
        self.assertFalse(pob_code.is_link(CODES["bow"]))

    def opened(self, content: bytes):
        asked = []

        class Opener:
            def open(self, request, timeout):
                asked.append((request.full_url, request.get_header("User-agent")))
                return mock.MagicMock(__enter__=lambda s: mock.Mock(read=lambda n: content[:n]))
        return asked, mock.patch("urllib.request.build_opener", return_value=Opener())

    def test_address(self):
        for link in ("https://pastebin.com/AbCd1234", "pastebin.com/AbCd1234", " https://www.pastebin.com/raw/AbCd1234/ "):
            asked, p = self.opened(CODES["bow"].encode() + b"\r\n")
            with p:
                self.assertEqual(pob_code.fetch(link), CODES["bow"])
            self.assertEqual(asked, [("https://pastebin.com/raw/AbCd1234", "PoE2-Armory-local/1.0 (private tool)")])

    def test_pobb_in(self):
        """This site asks for the name of the program and a contact, so only it gets the address of the repository."""
        for link, address in (("https://pobb.in/AbCd_1234-xY", "AbCd_1234-xY"), ("pobb.in/AbCd_1234-xY/raw", "AbCd_1234-xY"), ("https://pobb.in/u/Some-Name/AbCd1234", "u/Some-Name/AbCd1234")):
            asked, p = self.opened(CODES["bow"].encode())
            with p:
                self.assertEqual(pob_code.fetch(link), CODES["bow"])
            self.assertEqual(asked, [(f"https://pobb.in/{address}/raw", f"PoE2-Armory/{updates.VERSION} (contact: https://github.com/Blitzritze/poe2-armory)")])

    def test_connection(self):
        import http.client
        import urllib.error
        import socket
        import ssl
        http_error = lambda n: urllib.error.HTTPError("x", n, "Oops", {}, None)  # noqa: E731
        no_network, late, refused, strange = "The app cannot reach pastebin.com", "did not answer in time", "does not give the code to the app", "did not expect"
        for e, message in ((http.client.IncompleteRead(b""), strange), (OSError("no route"), no_network), (urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), no_network), (urllib.error.URLError(ConnectionRefusedError()), no_network),
                           (TimeoutError("The read operation timed out"), late), (urllib.error.URLError(TimeoutError("timed out")), late), (http_error(504), late), (http_error(403), refused), (http_error(429), refused),
                           (http_error(302), strange), (urllib.error.URLError(ssl.SSLError("certificate verify failed")), strange), (urllib.error.URLError("unknown url type"), strange), (urllib.error.HTTPError("x", 404, "Not Found", {}, None), "nothing at this link"),
                           (http_error(500), strange)):
            said = []
            with self.subTest(repr(e)), mock.patch.object(pob_code.translation, "report", said.append), mock.patch("urllib.request.build_opener", return_value=mock.Mock(open=mock.Mock(side_effect=e))):
                with self.assertRaisesRegex(RuntimeError, message) as shown:
                    pob_code.fetch("https://pastebin.com/AbCd1234")
                self.assertNotIn(str(e), str(shown.exception), "the words of Python are for the log")
                self.assertEqual(said, [f"The link could not be opened: {e}"])

    def test_something_else(self):
        for content, message in ((b"a shopping list", "not an export code"), (b"A" * (pob_code.MAX_CODE + 5), "too large")):
            _, p = self.opened(content)
            with p, self.assertRaisesRegex(RuntimeError, message):
                pob_code.fetch("https://pastebin.com/AbCd1234")

    def test_no_other_site_after_a_redirect(self):
        h = pob_code._SameSite()
        r = mock.Mock(host="pastebin.com", full_url="https://pastebin.com/raw/x", headers={}, get_method=lambda: "GET", origin_req_host="pastebin.com")
        self.assertIsNone(h.redirect_request(r, None, 302, "", {}, "http://127.0.0.1/secret"))
        self.assertIsNotNone(h.redirect_request(r, None, 302, "", {}, "https://pastebin.com/raw/y"))


MONSTERS = {"39": [373, 86.63], "40": [391, 90.02], "42": [428, 97.1], "43": [447, 100.79], "44": [468, 104.57]}  # accuracy, physical damage


class Defence(unittest.TestCase):
    def test_percentages_of_the_game(self):
        """Seven character panels of the game: level, armour and evasion of the gear and the character, and what the game showed."""
        with mock.patch.object(gamedata, "monsters", lambda load=False, source=None: MONSTERS):
            for level, armour, evasion, shown in ((39, 75, 323, (8, 17)), (40, 75, 323, (8, 16)), (42, 75, 323, (7, 15)), (42, 208, 255, (18, 12)), (43, 208, 255, (17, 12)), (44, 208, 255, (17, 11))):
                self.assertEqual(tuple(gamedata.defence(armour, evasion, level).values()), shown, level)
            self.assertEqual((gamedata.defence(0, 0, 44), gamedata.defence(None, 5, 44), gamedata.defence(5, 5, 99)), ({"armour_pct": 0, "evasion_pct": 0}, {}, {}))
            self.assertEqual(gamedata.defence(10**6, 10**6, 44), {"armour_pct": 90, "evasion_pct": 95})


class BaseValues(unittest.TestCase):
    """The values of the bases come from the same file as the names of the gems."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        p = mock.patch.object(gamedata, "DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        self.asked = 0
        self.source = {"Metadata/Items/Gems/SkillGemEntangle": {"name": "Entangle"},
                       "Metadata/Items/Weapons/Bows/FourBow1": {"name": "Short Bow", "item_class": "Bow", "requirements": {"level": 5, "strength": 0, "dexterity": 11, "intelligence": 0}, "implicits": [],
                                                                "properties": {"attack_time": 800, "critical_strike_chance": 500, "physical_damage_min": 6, "physical_damage_max": 9}},
                       "Metadata/Items/Weapons/Bows/FourBow2": {"name": "Fire Bow", "item_class": "Bow", "implicits": ["BowImplicitFireDamage1"], "properties": {"attack_time": 800}},
                       "Metadata/Items/Flasks/FourCharm8": {"name": "Ruby Charm", "item_class": "UtilityFlask", "properties": {"duration": 40, "charges_max": 40, "charges_per_use": 20}}}

    def load(self, *_):
        self.asked += 1
        return json.dumps(self.source).encode()

    def offline(self, *_):
        raise OSError("offline")

    def test_content(self):
        b = gamedata.base_values([], self.load)
        self.assertEqual(b["Short Bow"], [{"id": "Metadata/Items/Weapons/Bows/FourBow1", "class": "Bow", "level": 5, "dex": 11, "low": 6, "high": 9, "crit": 5.0, "time": 800}])
        self.assertTrue(b["Fire Bow"][0]["more"])
        self.assertEqual(b["Ruby Charm"][0], {"id": "Metadata/Items/Flasks/FourCharm8", "class": "UtilityFlask", "duration": 4.0, "charges": 40, "use": 20})
        self.assertEqual(gamedata.names(["SkillGemEntangle"], self.offline), ({"SkillGemEntangle": "Entangle"}, {"Short Bow", "Fire Bow", "Ruby Charm"}))
        gamedata.base_values(["Something New"], self.load)
        self.assertEqual(self.asked, 1, "just loaded: not again for every unknown base")

    def test_supports_with_another_kind_of_id(self):
        """Two support gems of the game have no “Gem” in their id."""
        self.source["Metadata/Items/Gems/SupportOlrothsConviction"] = {"name": "Olroth's Conviction"}
        names, _ = gamedata.names(["SupportOlrothsConviction"], self.load)
        code = pob_code.read(pack(build(skills='<SkillSet id="1"><Skill enabled="true"><Gem gemId="Metadata/Items/Gems/SkillGemEntangle" level="10"/>'
                                               '<Gem gemId="Metadata/Items/Gems/SupportOlrothsConviction" level="1"/></Skill></SkillSet>')))
        s = pob_code.skills(code, code["skill_sets"][0], names, None)
        self.assertEqual(([(x["name"], x["supports"]) for x in s["skills"]], s["unknown"]), ([("Entangle", ["Olroth's Conviction"])], []))

    def test_what_charms_do(self):
        entry = lambda name, *effects: (f'<a href="{name.replace(" ", "_")}"><img src="x"></a><a class="x" href="{name.replace(" ", "_")}">{name}</a><div><div class="property">Lasts <span>3</span> Second</div>' +  # noqa: E731
                                        "".join(f"<div class='utilityMod'>{e}</div>" for e in effects) + '<div class="separator"></div><div class="requirements">Requires: Level 12</div>')
        page = entry("Antidote Charm", 'Grants Immunity to <span class="K">Poison</span>') + entry("Strange Charm") + entry("Ruby Charm", "<span class='mod-value'>+25</span>% to Fire Resistance")
        wanted = {"Antidote Charm": ["Grants Immunity to Poison"], "Ruby Charm": ["+25% to Fire Resistance"]}
        self.assertEqual(gamedata.charm_effects(self.offline), {})
        self.assertEqual(gamedata.charm_effects(lambda name: page), wanted)
        self.assertEqual(gamedata.charm_effects(self.offline), wanted, "stored")
        gamedata._write("charms.json", {"time": "2020-01-01 00:00:00", "effects": wanted})
        self.assertEqual(gamedata.charm_effects(lambda name: "<html>something else</html>"), wanted, "a page that has changed does not replace them")

    def test_monsters(self):
        page = lambda url: json.dumps({"44": {"accuracy": 468, "physical_damage": 104.57, "life": 1}}).encode()  # noqa: E731
        self.assertEqual((gamedata.monsters(), gamedata.monsters(True, self.offline)), ({}, {}))
        self.assertEqual(gamedata.monsters(True, page), {"44": [468.0, 104.57]})
        self.assertEqual(gamedata.monsters(True, self.offline), {"44": [468.0, 104.57]})

    def test_file_from_before(self):
        """The list of an older version of the app has no values. Without a connection its names are still good."""
        gamedata._write("names.json", {"format": 1, "time": gamedata.datetime.now().strftime(gamedata.TIME_FORMAT), "gems": {"SkillGemEntangle": "Entangle"}, "bases": ["Short Bow"]})
        self.assertEqual(gamedata.names(["SkillGemEntangle"], self.offline), ({"SkillGemEntangle": "Entangle"}, {"Short Bow"}))
        with self.assertRaisesRegex(RuntimeError, "item bases could not be loaded"):
            gamedata.base_values([], self.offline)
        self.assertIn("Short Bow", gamedata.base_values([], self.load))
        known = gamedata._read("names.json", {})
        gamedata._write("names.json", {**known, "format": 2, "values": {}})  # it did not have the marks of staves and wands yet
        self.assertEqual(gamedata.names([], self.offline)[1], set(known["bases"]))
        gamedata.names([], self.load)
        self.assertEqual(gamedata._read("names.json", {})["values"], known["values"], "loaded again at once, not only after a week")


class TakingOver(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve() / "Briarwen"  # GitHub has the short name of the folder, RUNNER~1
        shutil.copytree(ROOT / "tests/demo/Briarwen", self.dir)
        self.addCleanup(shutil.rmtree, self.dir.parent, True)
        old = (tree._COMPACT, tree._GRAPH, server.C)
        self.addCleanup(lambda: (setattr(tree, "_COMPACT", old[0]), setattr(tree, "_GRAPH", old[1]), setattr(server, "C", old[2])))
        tree._COMPACT, tree._GRAPH, server.C = TREE, None, server.Paths(self.dir)
        own = json.loads((self.dir / "passive-tree.json").read_text(encoding="utf-8"))  # its passives are not in the small tree of this test
        server.write_json(server.C.tree, {"version": own["version"], "current": {"nodes": {"2": "main"}, "attributes": {}, "source": "Test"}, "target": {"nodes": {}, "attributes": {}}, "targets": {}})
        (self.dir.parent / "tree").mkdir()
        (self.dir.parent / "tree/compact.json").write_text(json.dumps(TREE), encoding="utf-8")
        for p in (mock.patch.object(server, "OFFLINE", True),  # otherwise the pages of the new skills would be loaded in the background
                  mock.patch.object(gamedata, "names", lambda wanted, source=None: (GEMS, set(BASES))), mock.patch.object(gamedata, "base_values", lambda wanted, source=None: BASES),
                  mock.patch.object(gamedata, "charm_effects", lambda: {"Stone Charm": ["Cannot be Stunned"]}),
                  mock.patch.object(gamedata, "with_tiers", lambda text: text),  # the modifier data are not there everywhere, see test_gear_mode.py
                  mock.patch.object(gamedata, "monsters", lambda load=False, source=None: MONSTERS), mock.patch.object(tree, "DIR", self.dir.parent / "tree"), mock.patch.object(server, "add_quests_from_guide", lambda: None)):
            p.start()
            self.addCleanup(p.stop)
        server.state()  # as when the page is opened

    def files(self) -> dict:
        """Everything the app stores about the character, without its history and backups."""
        return {str(p.relative_to(self.dir)): json.loads(p.read_bytes()) if p.suffix == ".json" else {s: t for s, t in server.read_gear()[1].items() if t} if p.name == "gear.txt" else p.read_bytes()
                for p in sorted(self.dir.rglob("*")) if p.is_file() and p.name != "history.md" and "backups" not in p.parts}

    def check(self, name: str, **kw) -> dict:
        return server.check_pob_code({"code": CODES[name], **kw})

    def take(self, name: str, slots="all", **parts) -> dict:
        slots = [x["slot"] for x in self.check(name)["items"]] if slots == "all" else slots
        return server.import_pob_code({"code": CODES[name], "parts": {"slots": slots, **parts}})

    def test_preview_changes_nothing(self):
        before = self.files()
        for name in CODES:
            r = self.check(name)
            json.dumps(r)
            self.assertFalse({"names", "in_game", "game_language"} & set(r), "the page takes these as the words of the game")
        self.assertEqual(self.files(), before)

    def test_preview(self):
        r = self.check("two weapons")
        items = {x["slot"]: x for x in r["items"]}
        self.assertEqual((items["weapon"]["now"], items["weapon"]["same"], items["offhand"]["now"], items["weapon"]["item"]["name"]), ("Behemoth Post", False, None, "Grudge Bell"))
        self.assertIn({"label": "Helmet", "now": "Entropy Corona"}, r["missing"])
        self.assertIn("This build is for the class Warrior, your character is a Druid.", r["infos"])
        self.assertIn("Entangle", r["missing_skills"])
        self.assertTrue(all(x["same"] for x in self.check("Briarwen")["items"]))

    def test_nothing_to_do(self):
        before = self.files()
        with self.assertRaisesRegex(RuntimeError, "Nothing has changed"):
            self.take("Briarwen")
        self.assertEqual(self.files(), before, "the texts copied in the game say more than the code, they stay")

    def test_gear(self):
        self.take("two weapons")
        equip, raw = server.read_gear()
        self.assertEqual([equip[s]["name"] for s in ("weapon", "offhand", "weapon2", "offhand2", "body", "belt")], ["Grudge Bell", "Tin Verdict", "Grudge Bell", "Last Door", "Barrow Coat", "Knotted Debt"])
        self.assertEqual((raw["weapon2"], equip["helmet"]["name"]), (poeitem.SAME, "Entropy Corona"))
        archive = server.archive_file().read_text(encoding="utf-8")
        for name in ("Behemoth Post", "Grim Shroud", "Doom Bind"):
            self.assertEqual(archive.count(name), 1)

    def test_what_has_no_place(self):
        """A third ring needs a notable. Limbs and coins have no slot in the app: the preview names them."""
        items = "".join(ring(n, "+20 to maximum Life", name=name) for n, name in ((1, "Loop One"), (2, "Loop Two"), (3, "Loop Three")))
        slots = '<ItemSet id="1"><Slot name="Ring 1" itemId="1"/><Slot name="Ring 3" itemId="2"/><Slot name="Arm 1" itemId="3"/></ItemSet>'
        spec = f'<Spec treeVersion="{tree.VERSION.rpartition(".")[0].replace(".", "_")}" nodes="1,2,3,4"></Spec>'
        said = "Not taken over, the app has no place for: "
        nodes = {**TREE["nodes"], "4": {**TREE["nodes"]["4"], "s": ["+1 Ring Slot"]}}
        with mock.patch.dict(CODES, {"rings": pack(build(items, slots, spec=spec)), "ring": pack(build(items, slots))}), mock.patch.dict(TREE, nodes=nodes):
            r = self.check("ring")
            self.assertEqual(([x["slot"] for x in r["items"]], [i for i in r["infos"] if i.startswith(said)]), (["ring1"], [said + "Loop Three (Arm 1), Loop Two (Ring 3)"]))
            r = self.check("rings")
            self.assertEqual(([x["slot"] for x in r["items"]], [i for i in r["infos"] if i.startswith(said)]), (["ring1", "ring3"], [said + "Loop Three (Arm 1)"]), "its passives give the slot")
            with self.assertRaisesRegex(RuntimeError, "together with the passives"):
                self.take("rings")
            self.take("rings", passives=True)
            self.assertEqual({s: i["name"] for s, i in server.read_gear()[0].items() if i and s.startswith("ring")} | {"ring2": ""}, {"ring1": "Loop One", "ring2": "", "ring3": "Loop Two"})

    def test_only_what_is_chosen(self):
        before = self.files()
        self.take("two weapons", ["belt"])
        after = self.files()
        self.assertEqual(server.read_gear()[0]["belt"]["name"], "Knotted Debt")
        self.assertEqual({k for k in after if after[k] != before.get(k)}, {"gear.txt", "before-pob-code.json", str(server.archive_file().relative_to(self.dir))})
        self.assertEqual(server.read_gear()[0]["weapon"]["name"], "Behemoth Post")

    def test_second_set_without_the_first(self):
        self.take("two weapons", ["weapon2"])
        equip, raw = server.read_gear()
        self.assertEqual((equip["weapon"]["name"], equip["weapon2"]["name"]), ("Behemoth Post", "Grudge Bell"))
        self.assertNotEqual(raw["weapon2"], poeitem.SAME)

    def test_the_same_weapon_in_both_sets(self):
        """“As in set 1” means the old weapon. It must not become the new one when only the first set changes."""
        server.set_slot("weapon2", poeitem.SAME)
        before = self.files()
        for slots in (["weapon"], ["weapon", "offhand"]):
            self.take("two weapons", slots)
            equip, raw = server.read_gear()
            self.assertEqual((equip["weapon"]["name"], equip["weapon2"]["name"], raw["weapon2"] == poeitem.SAME), ("Grudge Bell", "Behemoth Post", False))
            self.assertNotIn("Behemoth Post", server.archive_file().read_text(encoding="utf-8") if server.archive_file().exists() else "", "it is still worn")
            server.undo_pob_code()
            self.assertEqual(self.files()["gear.txt"], before["gear.txt"])

    def test_the_old_weapon_of_both_sets(self):
        """It is one item, so the archive has it once, also if both slots have its text."""
        staff = server.read_gear()[1]["weapon"]
        server.set_slots({"weapon": staff, "weapon2": staff})
        self.take("two weapons")
        gear, name = server.read_gear()[1], staff.splitlines()[2]
        self.assertNotIn(name, gear["weapon"] + gear["weapon2"])
        self.assertEqual(server.archive_file().read_text(encoding="utf-8").count(name), 1)

    def test_two_equal_items(self):
        """Two rings can have the same text, and both are taken off."""
        ring = "Item Class: Rings\nRarity: Unique\nBlackheart\nIron Ring\n--------\nItem Level: 10"
        server.set_slots({"ring1": ring, "ring2": ring})
        self.take("Briarwen", ["ring1", "ring2"])
        self.assertEqual(server.archive_file().read_text(encoding="utf-8").count("Blackheart"), 2)

    def test_rings_the_other_way_round(self):
        """The same two rings in the other order: the texts of the game stay, and nothing has been taken off."""
        code = pob_code.unpack(CODES["Briarwen"])
        a, b = (re.search(rf'<Slot [^>]*itemId="(\d+)"[^>]*name="Ring {n}"', code)[1] for n in (1, 2))
        for _x, y, n in ((a, b, 1), (b, a, 2)):
            code = re.sub(rf'(<Slot [^>]*itemId=")\d+("[^>]*name="Ring {n}")', rf"\g<1>{y}\2", code)
        own = server.read_gear()[1]
        server.import_pob_code({"code": pack(code), "parts": {"slots": ["ring1", "ring2"]}})
        raw = server.read_gear()[1]
        self.assertEqual((raw["ring1"], raw["ring2"]), (own["ring2"], own["ring1"]))
        self.assertFalse(server.archive_file().exists())

    def test_failure_in_between(self):
        """Another program has character.json open: nothing is changed, not half of it."""
        before = self.files()
        write = server.write_json

        def locked(p, data):
            if p.name in ("character.json", "before-pob-code.json"):
                raise PermissionError("locked")
            write(p, data)
        with mock.patch.object(server, "write_json", locked):
            for parts in ({"skills": True, "who": True}, {"skills": True}):
                with self.assertRaises(PermissionError):
                    self.take("two weapons", "all", **parts)
                self.assertEqual({k: v for k, v in self.files().items() if k != "archive"}, before)
        self.take("two weapons", "all", skills=True, who=True)
        now = self.files()
        with mock.patch.object(server, "write_json", locked), self.assertRaises(PermissionError):
            server.undo_pob_code()
        self.assertEqual(self.files(), now)
        with mock.patch.object(server, "add_to_history", mock.Mock(side_effect=OSError("full"))):  # the last thing that is written
            with self.assertRaises(OSError):
                server.undo_pob_code()
            self.assertEqual(self.files(), now)
            server.C.before_code.unlink()
            now = self.files()
            with self.assertRaises(OSError):
                self.take("Briarwen", "all")
            self.assertEqual(self.files(), now)

    def test_new_character(self):
        for p in (server.C.gear, server.C.skills, server.C.character):
            p.unlink()
        server.write_json(server.C.character, {"name": "New", "level": 1, "act": 1})
        self.take("bow", "all", skills=True, who=True)
        self.assertEqual((server.read_gear()[0]["weapon"]["name"], len(server.read_skills()["skills"])), ("Thornwhistle", 1))
        server.undo_pob_code()
        self.assertEqual(server.read_char(), {"name": "New", "level": 1, "act": 1})
        self.assertEqual((any(server.read_gear()[0].values()), server.read_skills()["skills"]), (False, []))

    def test_trials_after_the_tree(self):
        """New ascendancy points tick the trials off. Undo takes that back as well."""
        def trials():
            char = server.read_char()
            server.write_json(server.C.character, {**char, "quests": [{**q, "done": True} for q in char["quests"]]})
        before = self.files()
        code = pack(build(spec='<Spec treeVersion="1_0" nodes="2,3"/>'))
        with mock.patch.object(server, "add_quests_from_guide", trials):
            server.import_pob_code({"code": code, "parts": {"passives": True}})
        self.assertTrue(all(q["done"] for q in server.read_char()["quests"]))
        self.assertEqual(server.undo_pob_code()["kept"], [])
        self.assertEqual(self.files(), before)

    def test_link(self):
        with mock.patch.object(pob_code, "fetch", lambda link: CODES["bow"]):
            r = server.check_pob_code({"code": "https://pastebin.com/AbCd1234"})
        self.assertEqual((r["code"], r["items"][0]["title"]), (CODES["bow"], "Thornwhistle"))
        self.assertNotIn("code", self.check("bow"))

    def test_two_handed_and_the_other_set(self):
        """The focus of both sets: set 2 keeps it, and “Undo” puts back “the same as in set 1”."""
        self.take("six charms", ["weapon", "offhand"])
        server.set_slots({"weapon2": poeitem.SAME, "offhand2": poeitem.SAME})
        before, archive = self.files(), server.archive_file().read_text(encoding="utf-8") if server.archive_file().exists() else ""
        self.take("staff", ["weapon"])
        equip = server.read_gear()[0]
        self.assertEqual((equip["offhand"], equip["offhand2"]["name"]), (None, "Pale Lantern"))
        self.assertNotIn("Pale Lantern", server.archive_file().read_text(encoding="utf-8")[len(archive):] if server.archive_file().exists() else "")
        server.undo_pob_code()
        self.assertEqual(self.files()["gear.txt"], before["gear.txt"])

    def test_two_handed(self):
        """The code has a staff, and here is still a focus: the game would take it off as well."""
        self.take("six charms", ["weapon", "offhand"])
        self.assertEqual(server.read_gear()[0]["offhand"]["name"], "Pale Lantern")
        before = self.files()
        self.take("staff", ["weapon"])
        self.assertIsNone(server.read_gear()[0]["offhand"])
        self.assertIn("Pale Lantern", server.archive_file().read_text(encoding="utf-8"))
        server.undo_pob_code()
        self.assertEqual(server.read_gear()[0]["offhand"]["name"], "Pale Lantern")
        self.assertEqual(self.files()["gear.txt"], before["gear.txt"])

    def test_skills(self):
        self.take("staff", [], skills=True)
        d = {s["name"]: s for s in server.read_skills()["skills"]}
        self.assertLessEqual({"Fireball", "Cast on Critical", "Entangle"}, set(d))
        info = server.gem_data(d["Fireball"]["text"])
        self.assertEqual((info["level"], info["quality"], info["tags"], [x["name"] for x in d["Fireball"]["supports"]]), (12, None, "", ["Rapid Casting I", "Magnified Area I"]))
        self.assertIn("Supported Skills have 15% increased Cast Speed", d["Fireball"]["supports"][0]["text"], "a support that was copied in the game keeps its text")
        self.assertTrue(server.skills_answer()["groups"])

    def test_known_skill(self):
        """A skill with the same level keeps the text of the game, with another level it keeps its tags."""
        old = {s["name"]: s for s in server.read_skills()["skills"]}
        gem = lambda level: f'<Skill enabled="true"><Gem nameSpec="Entangle" gemId="x/SkillGemEntangle" level="{level}" quality="10"/></Skill>'  # noqa: E731
        code = lambda level: pack(build(skills=f'<SkillSet id="1">{gem(level)}</SkillSet>'))  # noqa: E731
        server.import_pob_code({"code": code(10), "parts": {"skills": True}})
        now = {s["name"]: s for s in server.read_skills()["skills"]}
        self.assertEqual((now["Entangle"]["text"], now["Entangle"]["supports"], now["Entangle"]["id"]), (old["Entangle"]["text"], [], old["Entangle"]["id"]))
        server.import_pob_code({"code": code(11), "parts": {"skills": True}})
        info = server.gem_data(next(s for s in server.read_skills()["skills"] if s["name"] == "Entangle")["text"])
        self.assertEqual((info["level"], info["quality"], info["tags"]), (11, 10, "Spell, AoE, Sustained, Physical, Duration, Repeatable, Plant"))

    def test_a_corrupted_gem(self):
        """Its level contains the one of the corruption, and it stays corrupted: items such as “+1 to Level of all Corrupted Skill Gems” need it."""
        gem = lambda level, more: f'<SkillSet id="1"><Skill enabled="true"><Gem nameSpec="Entangle" gemId="x/SkillGemEntangle" level="{level}" {more}/></Skill></SkillSet>'  # noqa: E731
        found = []
        for skills in (gem(20, ""), gem(20, 'corrupted="true" corruptLevel="0"'), gem(20, 'corrupted="true" corruptLevel="1"'), gem(20, 'corrupted="false"')):
            server.import_pob_code({"code": pack(build(skills=skills)), "parts": {"skills": True}})
            info = server.gem_data(next(s for s in server.read_skills()["skills"] if s["name"] == "Entangle")["text"])
            found.append((info["level"], info["corrupted"]))
        self.assertEqual(found, [(20, False), (20, True), (21, True), (20, False)])

    def test_the_preview_knows_what_the_import_changes(self):
        """The preview said “same as now” for a gem that the import then replaced, so “Skills” was not ticked. An old code that does not know about corruption took the sockets and effects away."""
        copied = "\n".join(["Item Class: Skill Gems", "Rarity: Gem", "Entangle", "--------", "Spell, Plant", "Level: 20", "--------", "Sockets: G G G", "--------", "Vines hold your enemies."])
        for state, more, same in (("", 'corrupted="true"', False), ("", 'corrupted="false"', True), ("", "", True), ("Corrupted", 'corrupted="true" corruptLevel="0"', True), ("Corrupted", 'corrupted="nil"', False), ("Corrupted", "", True)):
            mine = copied + (f"\n--------\n{state}" if state else "")
            server.write_json(server.C.skills, {"skills": [{"id": "1", "name": "Entangle", "text": mine, "recorded": "2026-12-01 10:00:00", "supports": []}]})
            code = {"code": pack(build(skills=f'<SkillSet id="1"><Skill enabled="true"><Gem nameSpec="Entangle" gemId="x/SkillGemEntangle" level="20" {more}/></Skill></SkillSet>'))}
            self.assertEqual(server.check_pob_code(code)["skills"][0]["same"], same, (state, more))
            with contextlib.suppress(RuntimeError):  # “Nothing has changed”
                server.import_pob_code({**code, "parts": {"skills": True}})
            self.assertEqual(server.read_skills()["skills"][0]["text"] == mine, same, (state, more))

    def test_the_same_support_in_two_skills(self):
        """Two copies of one support have different times. Each skill keeps its own, so an import without a change changes nothing."""
        d = server.read_skills()
        support = lambda when: {"name": "Rapid Casting I", "text": "Rapid Casting I", "recorded": when}  # noqa: E731
        d["skills"] = [{**d["skills"][i], "name": n, "text": pob_code.gem_text({"name": n, "level": 10, "quality": 0}), "supports": [support(f"2026-12-1{i}")]} for i, n in enumerate(("Entangle", "Fireball"))]
        server.write_json(server.C.skills, d)
        gems = "".join(f'<Skill enabled="true"><Gem nameSpec="{n}" level="10"/><Gem nameSpec="Rapid Casting I"/></Skill>' for n in ("Entangle", "Fireball"))
        with self.assertRaisesRegex(RuntimeError, "Nothing has changed"):
            server.import_pob_code({"code": pack(build(skills=f'<SkillSet id="1">{gems}</SkillSet>')), "parts": {"skills": True}})
        self.assertEqual(server.read_skills(), d)

    def test_weapon_skill_and_what_is_off(self):
        groups = ('<Skill enabled="true" source="Item:1:Murmuring Branch"><Gem nameSpec="Firebolt" skillId="x"/><Gem nameSpec="Rapid Casting I" gemId="x/SupportGemArcaneTempo"/></Skill>'
                  '<Skill enabled="false"><Gem nameSpec="Entangle" gemId="x/SkillGemEntangle" level="3"/></Skill><Skill enabled="true"><Gem nameSpec="Moonbeam" gemId="x/SkillGemMoonbeam"/></Skill>')
        code = pack(build(ring(1, "+1 to Strength"), worn(Weapon_1=1), f'<SkillSet id="1">{groups}</SkillSet>', '<Spec treeVersion="1_0" nodes="2"/>'))
        r = server.check_pob_code({"code": code})
        self.assertEqual((r["skills"], r["weapon_supports"]), ([], ["Rapid Casting I"]))
        self.assertIn("Unknown gems, skipped: Moonbeam", r["infos"])
        self.assertIn("Switched off in Path of Building 2 and left out: Entangle", r["infos"])
        server.import_pob_code({"code": code, "parts": {"skills": True}})
        self.assertEqual([x["name"] for x in server.read_skills()["weapon"]["supports"]], ["Rapid Casting I"])
        server.undo_pob_code()
        self.assertEqual(server.read_skills()["weapon"]["supports"], [])

    def test_level_and_class(self):
        self.take("six charms", ["charm1"])
        self.assertEqual(server.read_char()["level"], 40, "only if the player wants it")
        self.take("six charms", [], who=True)
        char = server.read_char()
        self.assertEqual((char["level"], char["class"]), (70, "Witch / Infernalist (Plant Oracle Druid)"))
        server.undo_pob_code()
        char = server.read_char()
        self.assertEqual((char["level"], char["class"]), (40, "Druid / Oracle (Plant Oracle)"))

    def test_the_higher_level_stays(self):
        """Only the ascendancy is new: the level of an older code replaced the one of the character."""
        code = pack(build(skills='<SkillSet id="1"><Skill enabled="true"><Gem nameSpec="Entangle" level="5" quality="0" enabled="true"/></Skill></SkillSet>', head='level="30" className="Druid" ascendClassName="Oracle"'))
        server.write_json(server.C.character, {**server.read_char(), "class": "Druid", "level": 40})
        who = server.check_pob_code({"code": code})["who"]
        self.assertEqual((who["level"], who["now"]["level"], who["level_stays"]), (30, 40, True))
        server.import_pob_code({"code": code, "parts": {"who": True}})
        self.assertEqual((server.read_char()["level"], server.read_char()["class"]), (40, "Druid / Oracle (Plant Oracle Druid)"))
        server.write_json(server.C.character, {**server.read_char(), "class": "Druid", "level": 20})
        self.assertFalse(server.check_pob_code({"code": code})["who"]["level_stays"])
        server.import_pob_code({"code": code, "parts": {"who": True}})
        self.assertEqual(server.read_char()["level"], 30)

    def test_tree(self):
        spec = '<Spec treeVersion="1_0" nodes="1,2,3,4,5,999"><WeaponSet1 nodes="4"/><Overrides><AttributeOverride strNodes="3" dexNodes="" intNodes=""/></Overrides></Spec>'
        code = pack(build(spec=spec))
        before = self.files()
        r = server.check_pob_code({"code": code})
        self.assertEqual((r["passives"]["amount"], r["passives"]["same"]), (4, False))
        self.assertIn("The code does not say which attribute the attribute nodes give (1 in this tree).", r["infos"])
        server.import_pob_code({"code": code, "parts": {"passives": True}})
        current = tree.read(server.C.tree)["current"]
        self.assertEqual((current["nodes"], current["attributes"]), ({"2": "main", "3": "main", "4": "set1", "5": "main"}, {"3": "str"}))
        server.undo_pob_code()
        self.assertEqual(self.files()["passive-tree.json"], before["passive-tree.json"])
        r = server.check_pob_code({"code": pack(build(ring(1, "+1 to Strength"), worn(Ring_1=1), spec=spec.replace("1_0", "0_5")))})
        self.assertIsNone(r["passives"])
        self.assertTrue(any("from version 0.5" in x for x in r["infos"]))

    def test_sets(self):
        items = ring(1, "+1 to Strength", name="First") + ring(2, "+2 to Strength", name="Second")
        sets = '<ItemSet id="1" title="Maps"><Slot name="Ring 1" itemId="1"/></ItemSet><ItemSet id="7" title="^1Boss  fights"><Slot name="Ring 1" itemId="2"/></ItemSet>'
        skills = '<SkillSet id="1"><Skill><Gem gemId="x/SkillGemEntangle" level="1"/></Skill></SkillSet><SkillSet id="7" title="Two"><Skill><Gem gemId="x/SkillGemThunderstorm" level="2"/></Skill></SkillSet>'
        code = pack(build(items, sets, skills, active="7"))
        r = server.check_pob_code({"code": code})
        self.assertEqual(r["sets"]["item_set"], [{"id": "7", "title": "Boss fights", "active": True}, {"id": "1", "title": "Maps", "active": False}])
        self.assertEqual((r["items"][0]["title"], r["skills"][0]["name"], r["chosen"]), ("Second", "Thunderstorm", {"item_set": "7", "skill_set": "7", "tree": None}))
        r = server.check_pob_code({"code": code, "item_set": "1", "skill_set": "1"})
        self.assertEqual((r["items"][0]["title"], r["skills"][0]["name"]), ("First", "Entangle"))
        server.import_pob_code({"code": code, "item_set": "1", "parts": {"slots": ["ring1"]}})
        self.assertEqual(server.read_gear()[0]["ring1"]["name"], "First")

    def test_undo(self):
        for name in ("two weapons", "bow", "uniques", "six charms"):
            before = self.files()
            self.take(name, "all", skills=True, who=True)
            self.assertNotEqual(self.files()["gear.txt"], before["gear.txt"])
            self.assertEqual(server.undo_pob_code(), {"last": None, "sites": ["pobb.in", "pastebin.com"], "kept": []})
            after = self.files()
            self.assertEqual({k: v for k, v in after.items() if not k.startswith("archive")}, {k: v for k, v in before.items() if not k.startswith("archive")}, name)
            self.assertFalse(b"".join(v for k, v in after.items() if k.startswith("archive")).strip(), "what is worn again is not in the archive")
        with self.assertRaisesRegex(RuntimeError, "nothing to undo"):
            server.undo_pob_code()

    def test_undo_keeps_later_changes(self):
        self.take("two weapons", "all", skills=True)
        new = json.loads((ROOT / "tests/items.json").read_text(encoding="utf-8"))[1].replace("\r\n", "\n")
        server.set_slot("body", new)
        r = server.undo_pob_code()
        equip, _ = server.read_gear()
        self.assertEqual((r["kept"], equip["body"]["name"], equip["weapon"]["name"], equip["belt"]["name"]), (["Body Armour"], "Spiny Votive Raiment of the Storm", "Behemoth Post", "Doom Bind"))
        self.assertIn("Grim Shroud", server.archive_file().read_text(encoding="utf-8"))

    # --- Character panel and quests -------------------------------------------------------------

    @staticmethod
    def shown() -> dict:
        c = server.state()["calculated"]
        return {**c["attributes"], **{k: c[f"{k}_estimated"] for k in ("life", "es", "mana", "spirit")}, **{e: v["uncapped"] for e, v in c["resi"].items()}}

    def panel(self, stats=STATS, penalty=-20, quests="", overrides="", items=None, **kw) -> str:
        items = items or ring(1, "{prefix}+20 to maximum Life", "{suffix}+5 to Strength", "{suffix}+10% to Fire Resistance")
        spec = f'<Spec treeVersion="1_0" nodes="2,3{quests}"><Overrides>{overrides}</Overrides></Spec>'
        return pack(build(items, kw.pop("sets", worn(Ring_1=1)), spec=spec, stats=stats, penalty=penalty, **kw))

    def test_character_panel(self):
        """After the import the app shows what Path of Building has calculated, whatever the character had before."""
        code = self.panel()
        r = server.check_pob_code({"code": code})["values"]
        self.assertEqual({x["key"]: x["value"] for x in r["rows"]}, {"str": 48, "dex": 59, "int": 61, "life": 976, "es": 86, "mana": 378, "spirit": 60, "fire": 76, "cold": 75, "lightning": -5, "chaos": 7})
        self.assertEqual((r["same"], r["problem"], r["armour"], r["evasion"]), (False, None, 208, 255))
        server.write_json(server.C.character, {**server.read_char(), "act": 3})
        server.import_pob_code({"code": code, "parts": {"slots": ["ring1"], "values": True}})
        for slot in server.read_gear()[0]:  # only the ring is in the code, everything else is worn in addition
            if slot != "ring1":
                server.set_slot(slot, "")
        self.assertEqual(self.shown(), {"str": 48, "dex": 59, "int": 61, "life": 976, "es": 86, "mana": 378, "spirit": 60, "fire": 76, "cold": 75, "lightning": -5, "chaos": 7})
        sync = server.read_char()["sync"]
        self.assertEqual((sync["source"], sync["place_act"], sync["armour"], "armour_pct" in sync), ("Path of Building 2", 3, 208, False))
        self.assertEqual([server.state()["calculated"][k] for k in ("armour", "armour_pct", "evasion_pct")], [208, 17, 11])
        server.set_slot("gloves", "Item Class: Gloves\nRarity: Rare\nGrip\nMitts\n--------\nArmour: 100\n--------\nItem Level: 40\n--------\n{ Prefix Modifier }\n+5 to maximum Mana")
        self.assertEqual([server.state()["calculated"][k] for k in ("armour", "armour_pct")], [308, 23], "with other gear")
        server.write_json(server.C.character, {**server.read_char(), "act": 4})
        self.assertEqual(self.shown()["fire"], 66, "10 % less in the next act")

    def test_undo_after_an_update(self):
        """Imported with 1.12.1, which did not know the mods of corruption, and undone with this version."""
        def as_before():  # the values it stored had no mark yet
            for file in (server.C.character, server.C.before_code):
                if file.exists():
                    file.write_text(re.sub(r'\s*"enchants": true,', "", file.read_text(encoding="utf-8")), encoding="utf-8")
        as_before()
        before = self.shown()
        server.import_pob_code({"code": self.panel(), "parts": {"slots": ["ring1"], "values": True}})
        as_before()
        self.assertNotEqual(self.shown(), before)
        self.assertEqual(server.undo_pob_code()["kept"], [])
        self.assertEqual(self.shown(), before)

    def test_level_of_the_log_stays(self):
        server.write_json(server.C.character, {**server.read_char(), "level": 46})
        server.import_pob_code({"code": self.panel(), "parts": {"slots": ["ring1"], "values": True}})
        char = server.read_char()
        self.assertEqual((char["level"], char["sync"]["level"], self.shown()["life"] > 976), (46, 44, True))

    def test_values_need_their_gear(self):
        before = self.files()
        with self.assertRaisesRegex(RuntimeError, "only fits together with the gear.*Ring 1"):
            server.import_pob_code({"code": self.panel(), "parts": {"slots": [], "values": True}})
        self.assertEqual(self.files(), before)
        worn_name = server.read_gear()[0]["ring1"]["name"]
        refused = self.panel(items=ring(1, "+1 to Strength", name=worn_name, base="Ring of Nowhere"))  # the app has a copy from the game of what it cannot read
        self.assertIn("values", server.import_pob_code({"code": refused, "parts": {"slots": [], "values": True}})["done"])

    def test_values_that_are_not_the_ones_of_the_game(self):
        two = worn(Ring_1=1) + '<ItemSet id="2" title="Two"><Slot name="Ring 1" itemId="1"/></ItemSet>'
        on = '<ItemSet id="1"><Slot name="Ring 1" itemId="1"/><Slot name="Charm 1" itemId="0" active="true"/></ItemSet>'
        for code, choice, problem in ((self.panel(items_head='weaponSet="2"'), {}, "weapon set 2"), (self.panel(sets=on), {}, "switched on"), (self.panel(sets=two), {"item_set": "2"}, "active there")):
            r = server.check_pob_code({"code": code, **choice})["values"]
            self.assertIn(problem, r["problem"])
            self.assertNotIn("values", server.import_pob_code({"code": code, **choice, "parts": {"slots": ["ring1"], "values": True}})["done"])
            server.undo_pob_code()
        for stats in ({}, {**STATS, "Life": 0}, {k: v for k, v in STATS.items() if k != "ColdResist"}, {**STATS, "Str": "nan"}, {**STATS, "Str": "1e99"}):
            self.assertIsNone(server.check_pob_code({"code": self.panel(stats)})["values"])
        self.assertEqual(pob_code.act_of({"penalty": -60}), 7)
        self.assertEqual([pob_code.read(self.panel(penalty=p))["penalty"] for p in (None, 0, -20)], [-60, 0, -20])

    def test_effect_of_a_charm(self):
        charm = '<Item id="1">Rarity: MAGIC\nStone Charm of the Medic\nItem Level: 22\nLevelReq: 8\nImplicits: 1\nUsed when you become Stunned\n{suffix}+20 to maximum Life</Item>'
        with mock.patch.object(gamedata, "base_values", lambda wanted, source=None: {**BASES, "Stone Charm": [{"id": "x", "class": "UtilityFlask", "duration": 3, "charges": 40, "use": 20}]}):
            server.import_pob_code({"code": pack(build(charm, worn(Charm_1=1))), "parts": {"slots": ["charm1"]}})
        self.assertEqual(poeitem.charm_values(server.read_gear()[0]["charm1"])["effect"], ["Cannot be Stunned"])

    def test_needs_of_the_gems(self):
        """The code has the highest need of everything. What is more than the items need comes from a gem."""
        ring_ = {"requirements": {"dex": 30, "int": 20}}
        self.assertEqual(pob_code.gem_needs({"stats": {"ReqStr": 5, "ReqDex": 30, "ReqInt": 57}}, [ring_]), {"str": 5, "int": 57})
        gem = '<SkillSet id="1"><Skill enabled="true"><Gem nameSpec="Entangle" level="3"/></Skill></SkillSet>'
        code = self.panel({**STATS, "ReqStr": 5, "ReqDex": 137}, skills=gem)
        with mock.patch.object(gamedata, "names", lambda wanted, source=None: ({**GEMS, "SkillGemEntangle": "Entangle"}, set(BASES))):
            server.import_pob_code({"code": code, "parts": {"slots": ["ring1"], "skills": True}})
        self.assertIn({"name": "Skill gems", "requirements": {"dex": 137}}, server.gem_requirements(), "Strength: a gem that was copied in the game needs more")
        self.assertIn(("Skill gems", "dex", 137), [(r["name"], r["attr"], r["needs"]) for r in server.state()["calculated"]["requirements"]])
        d = server.read_skills()
        removed = d["skills"].pop()
        server.write_json(server.C.skills, d)
        self.assertNotIn("Skill gems", [g["name"] for g in server.gem_requirements()], "other skills than in the code")
        d["skills"].append(removed)
        server.write_json(server.C.skills, d)
        server.undo_pob_code()
        self.assertNotIn("needs", server.read_skills())

    def test_quests(self):
        """Rewards of quests are passives without a connection. Only what is in the code is ticked off, nothing is unticked."""
        char = server.read_char()
        for q in char["quests"]:
            q["done"] = q["id"] == "king"
        server.write_json(server.C.character, char)
        code = self.panel(quests=",34570,30762,52660,12345", overrides='<VariantOverride nodeId="30762" effectId="27836"/><VariantOverride nodeId="52660" effectId="1"/>')
        found = {q["name"].split(" (")[0]: (q["reward"], q["same"]) for q in server.check_pob_code({"code": code})["quests"]}
        self.assertEqual((len(found), found["Tawhoa's Test"]), (3, ("+5 Dexterity", False)))
        open_ = server.check_pob_code({"code": code})["open_quests"]
        self.assertIn("The Crowbell", open_)  # passive points are not in the code
        self.assertFalse({"Beira of the Rotten Pack", "Candlemass, the Living Rite"} & set(open_), "these would be in the code")
        before = self.files()
        self.assertEqual(server.import_pob_code({"code": code, "parts": {"quests": True}})["done"], ["quests"])
        self.assertEqual(server.check_pob_code({"code": code})["open_quests"], [], "only when quests are read for the first time")
        done = {q["id"]: q for q in server.read_char()["quests"] if q.get("done")}
        self.assertEqual(set(done), {"king", "beira", "tawhoa", "venom-draught"})
        self.assertEqual((done["tawhoa"]["pick"], done["tawhoa"]["reward"], done["venom-draught"].get("pick")), ("dex", "+5 Dexterity", None))
        with self.assertRaisesRegex(RuntimeError, "Nothing has changed"):
            server.import_pob_code({"code": code, "parts": {"quests": True}})
        server.undo_pob_code()
        self.assertEqual(self.files()["character.json"], before["character.json"])

    def test_tiers_that_come_later(self):
        """At the very first start the game data are still being loaded. The items get their tiers afterwards, and “Undo” still works."""
        before = self.files()
        with mock.patch.object(gamedata, "data", lambda: {}):
            r = server.check_pob_code({"code": self.panel()})
            self.assertTrue(any("added by themselves" in x for x in r["infos"]))
            self.assertEqual([x["no_tier"] for x in r["items"]], [False])
            server.import_pob_code({"code": self.panel(), "parts": {"slots": ["ring1"]}})
        with mock.patch.object(gamedata, "with_tiers", lambda text: text.replace("{ Prefix Modifier }", '{ Prefix Modifier "Hale" (Tier: 9) }')):
            server.complete_gear()
            self.assertEqual([m["tier"] for m in server.read_gear()[0]["ring1"]["mods"] if m["kind"] == "prefix"], [9])
            server.complete_gear()
        self.assertEqual(server.undo_pob_code()["kept"], [])
        self.assertEqual(self.files()["gear.txt"], before["gear.txt"])

    def test_a_missing_tier_is_reported_every_time(self):
        """Also when nothing else is new, but not for an item that was copied in the game."""
        p = mock.patch.object(gamedata, "data", lambda: {"pages": {"Rings": {"normal": []}}})
        p.start()
        self.addCleanup(p.stop)
        code = self.panel()
        self.assertEqual([x["no_tier"] for x in server.check_pob_code({"code": code})["items"]], [True])
        server.import_pob_code({"code": code, "parts": {"slots": ["ring1"]}})
        self.assertEqual([(x["same"], x["no_tier"]) for x in server.check_pob_code({"code": code})["items"]], [(True, True)])
        text = server.read_gear()[1]["ring1"].replace("{ Prefix Modifier }", '{ Prefix Modifier "A" (Tier: 5) }').replace("{ Suffix Modifier }", '{ Suffix Modifier "of B" (Tier: 5) }')
        server.set_slot("ring1", text)
        self.assertEqual([(x["same"], x["no_tier"]) for x in server.check_pob_code({"code": code})["items"]], [(True, False)])

    def test_a_reward_the_guide_has_settled(self):
        """Ticked off without a choice of your own, it is the reward of the guide. If the code says the same, nothing is new."""
        server.C.guide.write_text("Quest Rewards\nAct 2\nValley of the Titans — Medallion\n30% increased Charm Effect Duration\n+1 Charm Slot\n", encoding="utf-8")
        char = server.read_char()
        char["quests"] = [{k: v for k, v in q.items() if k != "pick"} for q in char["quests"]]
        server.write_json(server.C.character, char)
        server.change_character({"quests": {"medallion": True}})
        quest = next(q for q in server.read_char()["quests"] if q["id"] == "medallion")
        self.assertEqual((quest["done"], quest.get("pick"), quest["guide"]), (True, "duration", "duration"))
        for effect, same in (("53229", True), ("59392", False)):
            code = self.panel(quests=",22820", overrides=f'<VariantOverride nodeId="22820" effectId="{effect}"/>')
            self.assertEqual([q["same"] for q in server.check_pob_code({"code": code})["quests"]], [same])

    def test_undo_of_everything(self):
        before = self.files()
        code = self.panel(quests=",34570,17386")
        done = server.import_pob_code({"code": code, "parts": {"slots": ["ring1"], "values": True, "quests": True, "passives": True, "who": True}})["done"]
        self.assertLessEqual({"gear", "values", "passives", "who"}, set(done))
        self.assertEqual(server.undo_pob_code()["kept"], [])
        after = self.files()
        self.assertEqual({k for k in {*before, *after} if before.get(k) != after.get(k)} - {"history.md"}, set())

    def test_undo_after_a_sync(self):
        server.import_pob_code({"code": self.panel(), "parts": {"slots": ["ring1"], "values": True}})
        server.sync_character({**{k: 50 for k in ("str", "dex", "int", "life")}, "resi_uncapped": {}})
        self.assertIn("Character panel", server.undo_pob_code()["kept"])
        self.assertEqual(server.read_char()["sync"]["str"], 50)

    def test_items_with_a_problem_stay_out(self):
        items = ring(1, "+1 to Strength", name="Good") + ring(2, "+2 to Strength", name="Bad", base="Ring of Nowhere")
        code = pack(build(items, worn(Ring_1=2, Ring_2=1)))
        server.import_pob_code({"code": code, "parts": {"slots": ["ring1", "ring2", "nonsense"]}})
        equip, _ = server.read_gear()
        self.assertEqual((equip["ring1"]["name"], equip["ring2"]["name"]), ("Maelström Nail", "Good"))

    def test_nothing_readable(self):
        with self.assertRaisesRegex(RuntimeError, "nothing in this build"):
            server.check_pob_code({"code": pack(build(skills='<SkillSet id="1"><Skill><Gem nameSpec="Not a Gem"/></Skill></SkillSet>'))})

    def test_a_new_build_without_a_character(self):
        """This is what Path of Building 2 exports when nothing was imported yet: slots without items and only the start of the class."""
        empty = build(sets='<ItemSet id="1" title="Default"><Slot itemId="0" name="Weapon 1"/></ItemSet>', skills='<SkillSet id="1"/>', spec='<Spec treeVersion="1_0" nodes="50459"/>',
                      head='level="1" className="Ranger" ascendClassName="None"')
        with self.assertRaisesRegex(RuntimeError, "This build is empty.*Items and Skills"):
            server.check_pob_code({"code": pack(empty)})


if __name__ == "__main__":
    unittest.main()
