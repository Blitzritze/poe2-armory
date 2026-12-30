"""What can be made of an item with the stash. Run: python -m unittest discover tests"""
import json
import random
import re
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app"), str(ROOT / "tests")]
import crafts  # noqa: E402
import gamedata  # noqa: E402
import poeitem  # noqa: E402
import search_builder  # noqa: E402
import server  # noqa: E402
from test_pob_calc import WithApp  # noqa: E402

LIFE = [["Hale", 1, 1, ["Life"], "+(10-19) to maximum Life"], ["Healthy", 1, 10, ["Life"], "+(20-29) to maximum Life"], ["Robust", 1, 30, ["Life"], "+(30-39) to maximum Life"]]
NORMAL = [*LIFE, ["Teal", 1, 5, ["Mana"], "+(20-29) to maximum Mana"], ["Stout", 1, 5, ["Shield"], "+(10-19) to maximum Energy Shield"], ["Spiked", 1, 5, ["Thorns"], "(5-9) Physical Thorns damage"],
          ["of the Fox", 2, 5, ["Fire"], "+(6-10)% to Fire Resistance"], ["of the Bear", 2, 5, ["Cold"], "+(6-10)% to Cold Resistance"], ["of Light", 2, 5, ["Light"], "(5-9)% increased Light Radius"],
          ["of Haste", 2, 60, ["Haste"], "(5-9)% increased Movement Speed"]]
DATA = {"normal": NORMAL, "corrupted": [], "sockets": [["Iron Rune", "16% increased Armour"], ["Body Rune", "+60 to maximum Life"]],
        "essence": [["Essence of Fire", 2, 1, ["Fire"], "+(21-25)% to Fire Resistance"], ["Essence of the Body", 1, 1, ["Life"], "+(80-99) to maximum Life"],
                    *(["Essence of the Infinite", 2, 1, [g], "+(9-12) to Strength, Dexterity or Intelligence"] for g in ("Str", "Dex", "Int"))],
        "perfect": [["Perfect Essence of the Body", 1, 1, ["LifePercent"], "(8-10)% increased maximum Life"], ["Swift Alloy", 2, 1, ["Cast"], "(9-12)% increased Cast Speed"]],
        "weights": [1000, 1000, 500, 1000, 1000, 500, 1000, 1000, 1, 1000], "desecrated": [["of Kurgal", 2, 20, ["Special"], "(5-9)% increased Area of Effect"], ["of Ulaman", 2, 65, ["Later"], "(5-9)% increased Duration"]]}
MODS = {"life": '{ Prefix Modifier "Healthy" (Tier: 2) — Life }\n+25(20-29) to maximum Life', "mana": '{ Prefix Modifier "Teal" (Tier: 1) — Mana }\n+25(20-29) to maximum Mana',
        "shield": '{ Prefix Modifier "Stout" (Tier: 1) }\n+12(10-19) to maximum Energy Shield', "fire": '{ Suffix Modifier "of the Fox" (Tier: 1) }\n+8(6-10)% to Fire Resistance',
        "cold": '{ Suffix Modifier "of the Bear" (Tier: 1) }\n+8(6-10)% to Cold Resistance', "light": '{ Suffix Modifier "of Light" (Tier: 1) }\n6(5-9)% increased Light Radius',
        "locked": '{ Fractured Suffix Modifier "of the Bear" (Tier: 1) }\n+8(6-10)% to Cold Resistance', "bone": '{ Desecrated Suffix Modifier "of Kurgal" (Tier: 1) }\n6(5-9)% increased Area of Effect'}


def text(rarity: str, *mods: str, level=34, sockets="", rune="", flags="", kind="Gloves") -> str:
    parts = [f"Item Class: {kind}\nRarity: {rarity}\nTest Grip\nPlate Gauntlets", "Armour: 50", "Requires: Level 10, 20 Str", *([f"Sockets: {sockets}"] if sockets else []), f"Item Level: {level}",
             *([f"{rune} (rune)"] if rune else []), *(["\n".join(MODS[m] for m in mods)] if mods else []), *([flags] if flags else [])]
    return "\n--------\n".join(parts)


def stash(*names: str) -> dict:
    return {n: {"amount": 3} for n in names}


class Rules(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(gamedata, "data", lambda: {"pages": {"Gloves_str": DATA, "Rings": DATA}}), mock.patch.dict(gamedata._CACHE, {"data": {"pages": {"Gloves_str": DATA, "Rings": DATA}}, "index": {}})):
            p.start()
            self.addCleanup(p.stop)

    def steps(self, item: str, *names: str) -> dict[str, dict]:
        return {s["do"]: s for s in crafts.steps(poeitem.parse(item), stash(*names))}

    def come(self, step: dict) -> set[str]:
        return {m["name"] for m in step["mods"]}

    def test_only_what_the_rarity_allows(self):
        orbs = ("Orb of Transmutation", "Orb of Augmentation", "Regal Orb", "Exalted Orb", "Chaos Orb", "Orb of Annulment", "Orb of Alchemy", "Essence of Fire", "Swift Alloy", "Gnawed Rib")
        for item, do in ((text("Normal"), ["transmute", "alchemy"]), (text("Magic", "life"), ["essence", "augment", "regal", "alchemy", "annul"]), (text("Magic", "life", "fire"), ["regal", "alchemy", "annul"]),
                         (text("Rare", "life", "fire", "cold"), ["exalt", "desecrate", "perfect", "chaos", "annul"]),
                         (text("Rare", "life", "mana", "shield", "fire", "cold", "light"), ["desecrate", "perfect", "chaos", "annul"])):
            with self.subTest(item.split("\n")[1], n=item.count("Modifier")):
                self.assertEqual(sorted(self.steps(item, *orbs)), sorted(do))
        self.assertEqual(sorted(self.steps(text("Rare", "life", "mana", "shield", "fire", "cold", "light").replace("{ ", "{ Fractured "), *orbs)), [], "after the Reforging Bench everything can be fractured")

    def test_nothing_for_items_that_cannot_be_changed(self):
        for item in (text("Rare", "life", flags="Corrupted"), text("Rare", "life", flags="Mirrored"), text("Unique", "life"), text("Rare", "life", kind="Life Flasks"), text("Rare", flags="Unidentified")):
            self.assertEqual(self.steps(item, "Exalted Orb", "Regal Orb", "Iron Rune"), {})
        self.assertEqual(crafts.steps(None, {}), [])
        self.assertIsNone(crafts.short([]))

    def test_the_folded_line_needs_no_chances(self):
        """It only names the currency, for every item in the loot and again with every new number. What can come is only worked out for an open box, that takes long."""
        orbs = ("Orb of Transmutation", "Orb of Augmentation", "Regal Orb", "Exalted Orb", "Chaos Orb", "Orb of Annulment", "Orb of Alchemy", "Essence of Fire", "Swift Alloy", "Gnawed Rib", "Iron Rune", "Divine Orb")
        for t in (text("Normal", sockets="S"), text("Magic", "life"), text("Rare", "life", "fire", "cold"), text("Rare", "life", "mana", "shield", "fire", "cold", "light")):
            item = poeitem.parse(t)
            whole = crafts.steps(item, stash(*orbs))
            with mock.patch.object(crafts, "pool", side_effect=AssertionError("not needed")):
                names = crafts.steps(item, stash(*orbs), False)
            self.assertEqual(crafts.short(names), crafts.short(whole))
            self.assertEqual(server.craft_text({"steps": names, "pending": 0}, True), server.craft_text({"steps": whole, "pending": 0}, True))

    def test_an_orb_of_alchemy_is_calculated_once(self):
        """The page asks again and again while Path of Building 2 calculates."""
        crafts._drawn.cache_clear()
        first, again = (self.steps(text("Magic", life, level=33), "Orb of Alchemy") for life in ("life", "mana"))
        self.assertEqual(first["alchemy"]["mods"], again["alchemy"]["mods"])
        misses = crafts._drawn.cache_info().misses
        self.steps(text("Magic", "life", level=33), "Orb of Alchemy")
        self.assertEqual(crafts._drawn.cache_info().misses, misses)

    def test_an_orb_of_alchemy_exactly(self):
        """Three prefixes with the weights 2, 1 and 1 and one suffix with 1, two are drawn and only one prefix has room."""
        tiers = tuple((kind, frozenset(group), frozenset(group), weight) for kind, group, weight in (("prefix", "A", 200), ("prefix", "B", 100), ("prefix", "C", 100), ("suffix", "D", 100)))
        found = crafts._drawn(tiers, (("prefix", 1), ("suffix", 1)), 2)
        for likely, wanted in zip(found, (.5, .25, .25, 1), strict=True):  # the suffix always comes, first or second
            self.assertAlmostEqual(likely, wanted)
        same = crafts._drawn(tuple(("prefix", frozenset(group), frozenset(group), weight) for group, weight in (("A", 200), ("AB", 100), ("B", 100))), (("prefix", 3),), 2)
        for likely, wanted in zip(same, (.5 + .25, .25, .25 + .5), strict=True):  # the middle one rules out both others, and is ruled out by them
            self.assertAlmostEqual(likely, wanted)

    def test_the_range_with_modifiers_that_nobody_has_estimated(self):
        """Any weight from nothing to the largest is possible. The range holds for all of them, for one draw and for the four of an Orb of Alchemy, and it is not wider than needed."""
        rng = random.Random(28)
        for _ in range(60):
            tiers = [{"kind": rng.choice(crafts.KINDS), "groups": [f"G{rng.randint(0, 5)}"], "weight": rng.choice((1, 1, 250, 500, 1000))} for _ in range(rng.randint(5, 10))]
            tiers += [{"kind": k, "groups": [k], "weight": 500} for k in crafts.KINDS]
            inside, room = [rng.random() < .4 for _ in tiers], {"prefix": 3, "suffix": 3}
            (one, one_of), (_, four_of) = crafts.one_draw(tiers, 1000), crafts.four_draws(tiers, 1000, room, 4)
            ranges, seen = [one_of(inside), four_of(inside)], []
            for n in range(12):
                extreme = {0: lambda i: 1000 * i, 1: lambda i: 1000 * (not i)}.get(n, lambda i: rng.choice((0, rng.uniform(0, 1000), 1000)))
                world = [{**t, "weight": extreme(i) if t["weight"] == 1 else t["weight"]} for t, i in zip(tiers, inside)]
                four = crafts._drawn(tuple((t["kind"], frozenset(t["groups"]), frozenset(t["groups"]), t["weight"]) for t in world), tuple(room.items()), 4)
                seen.append([sum(t["weight"] for t, i in zip(world, inside) if i) / sum(t["weight"] for t in world), sum(c for c, i in zip(four, inside) if i)])
            for k, slack in ((0, 1e-9), (1, .02)):  # with groups, more weight on one of four draws can also make room for another one
                low, high = ranges[k]
                self.assertLessEqual(low, min(s[k] for s in seen) + slack)
                self.assertGreaterEqual(high, max(s[k] for s in seen) - slack)
                self.assertAlmostEqual(high, seen[0][k])
                self.assertAlmostEqual(low, seen[1][k])
            self.assertGreaterEqual(sum(c[1] for c, i in zip(one, inside) if i) + 1e-9, ranges[0][1], "it was the sum before, and too much")

    def test_staves_and_wands_for_one_kind_of_spells(self):
        """A Frigid Wand has no modifiers for fire spells, and on every other one a modifier for cold spells rules them out. The app listed them, with a chance."""
        normal = [["Scorching", 1, 2, ["Levels"], "+1 to Level of all Fire Spell Skills"], ["Freezing", 1, 2, ["Levels"], "+1 to Level of all Cold Spell Skills"], ["Teal", 1, 5, ["Mana"], "+(20-29) to maximum Mana"],
                  ["of Ignition", 2, 15, ["Ignite"], "(51-60)% increased Flammability Magnitude"], ["of Freezing", 2, 15, ["Freeze"], "(31-40)% increased Freeze Buildup"], ["of the Fox", 2, 5, ["Fire"], "+(6-10)% to Fire Resistance"]]
        data = {**DATA, "normal": normal, "weights": [1000] * 6, "marks": [[[f"no_{a}_spell_mods"], [f"no_{b}_spell_mods"]] if a else [] for a, b in (("fire", "cold"), ("cold", "fire"), ("", ""), ("fire", "cold"), ("cold", "fire"), ("", ""))]}
        for p in (mock.patch.object(gamedata, "data", lambda: {"pages": {"Wands": data}}), mock.patch.dict(gamedata._CACHE, {"data": {"pages": {"Wands": data}}, "index": {}}),
                  mock.patch.object(gamedata, "known_bases", lambda: {"Attuned Wand": [{"id": "a"}], "Wand": [{"id": "b", "marks": ["no_cold_spell_mods"]}], "Frigid Wand": [{"id": "c", "marks": ["no_fire_spell_mods"]}]})):
            p.start()
            self.addCleanup(p.stop)
        wand = lambda base, rarity="Magic", *mods: "\n--------\n".join([f"Item Class: Wands\nRarity: {rarity}\n" + ("Doom Call\n" if rarity == "Rare" else "") + base, "Requires: Level 10, 20 Int", "Item Level: 34", *(["\n".join(mods)] if mods else [])])  # noqa: E731
        mana, freeze, fox = '{ Prefix Modifier "Teal" (Tier: 1) — Mana }\n+25(20-29) to maximum Mana', '{ Suffix Modifier "of Freezing" (Tier: 1) }\n35(31-40)% increased Freeze Buildup', '{ Suffix Modifier "of the Fox" (Tier: 1) }\n+8(6-10)% to Fire Resistance'
        cold = {"Freezing", "of Freezing", "of the Fox"}
        for base, mods, come in (("Teal Frigid Wand", (mana,), cold - {"Freezing"}), ("Teal Attuned Wand", (mana,), {"of Ignition", "of Freezing", "of the Fox"}), ("Attuned Wand of Freezing", (freeze,), {"Teal", "Freezing"})):
            self.assertEqual(self.come(self.steps(wand(base, "Magic", *mods), "Orb of Augmentation")["augment"]), come, base)
        self.assertEqual(self.come(self.steps(wand("Frigid Wand", "Normal"), "Orb of Alchemy")["alchemy"]), {"Teal", *cold})
        four = {m["name"]: m["chance"][0] for m in self.steps(wand("Attuned Wand", "Normal"), "Orb of Alchemy")["alchemy"]["mods"]}
        self.assertAlmostEqual(four["Scorching"] + four["Freezing"], 1, msg="four are drawn, and one kind has only four: they have to come together")
        self.assertAlmostEqual(four["Scorching"], four["of Ignition"])
        chaos = self.steps(wand("Attuned Wand", "Rare", mana, freeze, fox), "Chaos Orb")["chaos"]["mods"]
        self.assertEqual({m["name"] for m in chaos}, {"Scorching", "Freezing", "Teal", "of Ignition", "of Freezing", "of the Fox"})
        self.assertEqual({m["name"]: sorted(m["tiers"][0]["after"]) for m in chaos if m["name"] in ("Scorching", "Freezing")}, {"Scorching": [1], "Freezing": [0, 1, 2]}, "fire only if the modifier for cold spells goes")

    def test_the_missing_kind_is_certain(self):
        self.assertEqual(self.steps(text("Magic", "life"), "Orb of Augmentation")["augment"]["kinds"], ["suffix"])
        s = self.steps(text("Rare", "life", "mana", "shield", "fire"), "Exalted Orb")["exalt"]
        self.assertEqual((s["sort"], s["kinds"], self.come(s)), ("open", ["suffix"], {"of the Bear", "of Light"}), "no second one of a group, and only up to the item level")

    def test_the_best_tier_for_the_item_level(self):
        for level, name in ((34, "Robust"), (20, "Healthy")):
            self.assertIn(name, self.come(self.steps(text("Normal", level=level), "Orb of Transmutation")["transmute"]))

    def test_greater_orbs_need_the_item_level(self):
        names = ("Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb")
        for level, usable in ((34, 1), (35, 2), (50, 3)):
            item = text("Rare", "life", level=level)
            self.assertEqual([[o["name"] for o in s["orbs"]] for s in crafts.steps(poeitem.parse(item), stash(*names))], [[n] for n in names[:usable]], "each has its own chances")
            self.assertEqual(crafts.way(poeitem.parse(item), stash(*names))[-1]["has"], 3 * usable)

    def test_essences(self):
        s = self.steps(text("Magic", "life"), "Essence of the Body", "Essence of the Infinite")
        self.assertEqual((s["essence"]["orbs"][0]["name"], len(s["essence"]["mods"])), ("Essence of the Infinite", 1), "Life is there already, and the same line is not shown three times")
        self.assertEqual(s["essence"]["sort"], "sure")

    def test_a_perfect_essence_makes_room_in_its_own_kind(self):
        full = self.steps(text("Rare", "life", "mana", "shield", "fire"), "Perfect Essence of the Body")["perfect"]
        self.assertEqual((full["sort"], full["loses"]), ("loses", [0, 1, 2]))
        self.assertEqual(self.steps(text("Rare", "life", "fire"), "Perfect Essence of the Body")["perfect"]["loses"], [0, 1], "with room it can be any")
        self.assertEqual(self.steps(text("Rare", "life", "fire", "locked"), "Chaos Orb")["chaos"]["loses"], [0, 1], "a fractured one stays")

    def test_an_essence_that_can_be_a_prefix_or_a_suffix(self):
        """The same line is only shown once, but with three prefixes a suffix can go as well. The game asks for a modifier that can go."""
        both = {**DATA, "perfect": [["Essence of the Abyss", k, 1, ["Mark"], "Mark of the Abyssal Lord"] for k in (1, 2)]}
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Gloves_str": both}}):
            s = self.steps(text("Rare", "life", "mana", "shield", "fire"), "Essence of the Abyss", "Omen of Dextral Crystallisation")["perfect"]
            self.assertEqual((len(s["mods"]), s["loses"], [o["does"] for o in s["omens"]]), (1, [0, 1, 2, 3], ["removes suffix"]))
            self.assertNotIn("perfect", self.steps(text("Rare", "locked"), "Essence of the Abyss"), "the only modifier is fractured")

    def test_bones(self):
        both = [s for s in crafts.steps(poeitem.parse(text("Rare", "life", level=40)), stash("Gnawed Rib", "Preserved Rib", "Ancient Rib")) if s["do"] == "desecrate"]
        self.assertEqual([(s["sort"], [(o["name"], o["least"]) for o in s["orbs"]]) for s in both], [("open", [("Gnawed Rib", 0), ("Preserved Rib", 0)]), ("open", [("Ancient Rib", 40)])])
        tiers = [{t["level"] for m in s["mods"] if m["name"] == "Teal" for t in m["tiers"]} for s in both]
        self.assertEqual(tiers, [{5}, {5}], "the best tier is never excluded")
        s = both[0]
        self.assertEqual([o["name"] for o in self.steps(text("Rare", "life", level=39), "Gnawed Rib", "Ancient Rib")["desecrate"]["orbs"]], ["Gnawed Rib"], "a minimum modifier level needs the item level, as with the orbs")
        self.assertIn("of Kurgal", self.come(s))
        self.assertNotIn("of Ulaman", self.come(s), "needs a higher item level")
        self.assertEqual(self.steps(text("Rare", "life", "mana", "shield", "fire", "cold", "light"), "Gnawed Rib")["desecrate"]["sort"], "loses")
        self.assertNotIn("desecrate", self.steps(text("Rare", "life", "bone"), "Gnawed Rib"))

    def test_a_bone_on_a_full_item(self):
        """A modifier goes first, so its place and its group are free, as with a Chaos Orb. The new one has the kind of the one that goes."""
        s = self.steps(text("Rare", "life", "mana", "shield", "fire", "cold", "light"), "Gnawed Rib")["desecrate"]
        self.assertEqual({(m["name"], m.get("n")) for m in s["mods"]}, {("Spiked", None), ("of Kurgal", None), ("Robust", 0), ("Teal", 1), ("Stout", 2), ("of the Fox", 3), ("of the Bear", 4), ("of Light", 5)})
        self.assertEqual([t["name"] for m in s["mods"] if m["name"] == "Robust" for t in m["tiers"]], ["Robust", "Healthy", "Hale"])
        s = self.steps(text("Rare", "life", "mana", "shield", "locked", "fire", "light"), "Gnawed Rib")["desecrate"]
        self.assertEqual({m["name"] for m in s["mods"] if m["kind"] == "suffix"}, {"of Kurgal", "of the Fox", "of Light"}, "the fractured one stays")

    def test_what_a_bone_brought_blocks_its_group(self):
        """Its group was not known, so an Exalted Orb seemed to bring a second modifier of it, and all other chances were too small."""
        data = {**DATA, "desecrated": [["of Kurgal", 2, 20, ["Light"], "(5-9)% increased Area of Effect"]]}
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Gloves_str": data}}):
            item = text("Rare", "life", "mana", "shield", "bone")
            s = self.steps(item, "Exalted Orb", "Chaos Orb")
            self.assertEqual(self.come(s["exalt"]), {"of the Fox", "of the Bear"})
            self.assertEqual({(m["name"], m.get("n")) for m in s["chaos"]["mods"] if m["kind"] == "suffix"}, {("of the Fox", None), ("of the Bear", None), ("of Light", 3)}, "it can only come if the bone's goes")
            self.assertEqual([self.steps(text("Magic", kind, "fire"), "Essence of the Body")["essence"]["unsure"] for kind in ("life", "bone") if kind == "bone"], [False], "every modifier is known")

    def test_a_castle_material_raises_a_tier(self):
        s = self.steps(text("Rare", "life", "mana"), "Sanguar Thread", "Sanguar Resin")["upgrade"]
        self.assertEqual(([o["name"] for o in s["orbs"]], [(m["n"], m["name"], m["old"]) for m in s["mods"]]), (["Sanguar Thread"], [(0, "Robust", "+25(20-29) to maximum Life")]), "Mana has the best tier")
        self.assertIn("upgrade", self.steps(text("Magic", "life", level=10), "Sanguar Thread"), "the item level does not limit the tier")
        for item in (text("Rare", "life", level=36), text("Rare", "life", "locked"), text("Rare", "mana")):
            self.assertNotIn("upgrade", self.steps(item, "Sanguar Thread"))

    def test_a_modifier_with_other_words_than_in_the_data(self):
        """A patch has reworded it, or a line below it is in no list: its name, values and tier fit, but its tiers are not known. One such item took the whole loot tab with it."""
        for words in ("+25(20-29) to Life", "+25(20-29) to maximum Life\nA line that is in no list"):
            with self.subTest(words):
                s = self.steps(text("Rare", "life", "mana", "fire").replace("+25(20-29) to maximum Life", words), "Sanguar Thread", "Orb of Annulment", "Chaos Orb", "Omen of Whittling")
                self.assertEqual((s["annul"]["loses"], [o["does"] for o in s["chaos"]["omens"]]), ([0, 1, 2], ["removes lowest"]), "everything else is still offered")
                self.assertNotIn("upgrade", s, "nobody knows the tier above")

    def test_forgemarks_replace_what_you_choose(self):
        """A normal modifier of the same kind comes, also if the other kind has room."""
        s = self.steps(text("Rare", "life", "fire"), "Scarlet Hide", "Incurable Hide")["forgemark"]
        self.assertEqual(([o["name"] for o in s["orbs"]], s["loses"], s["choose"], s.get("odds")), (["Scarlet Hide"], [0, 1], True, None), "Incurable Hide needs item level 35")
        self.assertEqual({(m["name"], m.get("n")) for m in s["mods"]}, {("Robust", 0), ("Teal", None), ("Stout", None), ("Spiked", None), ("of the Fox", 1), ("of the Bear", None), ("of Light", None)})
        self.assertTrue(all(m["chance"] is None for m in s["mods"]), "nobody has published how they are drawn")
        self.assertEqual({m["kind"] for m in self.steps(text("Rare", "life"), "Scarlet Hide")["forgemark"]["mods"]}, {"prefix"})
        self.assertNotIn("forgemark", self.steps(text("Rare", "life", "locked"), "Scarlet Hide"))
        both = [s for s in crafts.steps(poeitem.parse(text("Rare", "life", level=60)), stash("Scarlet Hide", "Incurable Hide")) if s["do"] == "forgemark"]
        self.assertEqual([(s["orbs"][0]["name"], [t["level"] for m in s["mods"] if m["name"] == "Robust" for t in m["tiers"]]) for s in both], [("Scarlet Hide", [30, 10, 1]), ("Incurable Hide", [30])], "the best tier is never excluded")

    def test_a_bloodvial_replaces_a_suffix(self):
        page = {**DATA, "bloodmark": [["Eldra", 2, 30, ["Blood"], "+1 to Level of all Wind Skill Gems"], ["Rithva, Eldra", 2, 30, ["Fire"], "(5-9)% increased Fire Damage"], ["Rithva", 2, 30, ["Cold"], "(5-9)% increased Cold Damage"], ["Eldra", 2, 70, ["Late"], "(5-9)% increased Damage"]]}
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Gloves_str": page}}):
            s = self.steps(text("Rare", "life", "fire", "cold"), "Bloodvial of Eldra", "Bloodvial of Komaki")["bloodmark"]
            self.assertEqual((s["sort"], s["choose"], s["loses"], [o["name"] for o in s["orbs"]]), ("loses", True, [1, 2], ["Bloodvial of Eldra"]))
            self.assertEqual([m["groups"] for m in s["mods"]], [["Blood"], ["Fire"]], "its own ones up to the item level, and one can take the place of its own group")
            self.assertNotIn("odds", s)
            for item in (text("Rare", "life"), text("Rare", "life", "fire", "locked"), text("Magic", "fire")):
                self.assertNotIn("bloodmark", self.steps(item, "Bloodvial of Eldra"))
        self.assertEqual(self.steps(text("Rare", "life", "fire"), "Bloodvial of Eldra"), {}, "data from an older version does not have them")

    def test_corrupted_items(self):
        """Hardly anything works on them. An Orb of Sacrifice raises what the corruption gave them."""
        page = {**DATA, "corrupted": [["X", 5, 1, ["Mana"], "+(20-25) to maximum Mana"], ["Y", 5, 1, ["Odd"], "Loads an additional bolt"]], "upgraded": [["Z", 3, 1, ["Mana"], "+(80-100) to maximum Mana"]]}
        enchanted = lambda line, flags="Corrupted", rarity="Rare", kind="Gloves": text(rarity, "life", "fire", flags=flags, kind=kind).replace("Item Level: 34", "Item Level: 34\n--------\n" + line)  # noqa: E731
        mana, orbs = "{ Corruption Enhancement }\n+22(20-25) to maximum Mana", ("Kopec's Orb of Sacrifice", "Yaomac's Orb of Sacrifice", "Kamasa's Orb of Sacrifice", "Architect's Orb", "Exalted Orb")
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Gloves_str": page, "Rings": page}}):
            found = self.steps(enchanted(mana), *orbs)
            self.assertEqual((sorted(found), [o["name"] for o in found["sacrifice"]["orbs"]], found["sacrifice"]["loses"]), (["architect", "sacrifice"], ["Kopec's Orb of Sacrifice"], [0, 1]))
            m = found["sacrifice"]["mods"][0]
            self.assertEqual((m["old"], m["text"]), ("+22(20-25) to maximum Mana", "+(80-100) to maximum Mana"))
            changed = poeitem.parse(crafts.with_enchantment(crafts.loose(enchanted(mana)), m["old"], m["text"]))
            self.assertEqual([x["lines"] for x in changed["mods"] if x["kind"] == "enchant"], [["+90 to maximum Mana"]])
            self.assertEqual(crafts.outcome({**found["sacrifice"], "mods": [{**m, "value": 4}]}, {0: -9, 1: -1}), {"helps": [.5, .5], "worse": [.5, .5], "beats": [0, 0]})
            self.assertEqual([o["name"] for o in self.steps(enchanted(mana, kind="Rings"), *orbs)["sacrifice"]["orbs"]], ["Kamasa's Orb of Sacrifice"])
            code = self.steps(enchanted("{ Enchant Modifier }\n+22 to maximum Mana (enchant)"), *orbs)
            self.assertEqual([m["text"] for m in code["sacrifice"]["mods"]], ["+(80-100) to maximum Mana"], "from an export code")
            unknown = self.steps(enchanted("{ Corruption Enhancement }\nLoads an additional bolt"), *orbs)["sacrifice"]
            self.assertEqual((unknown["mods"], crafts.outcome(unknown, {0: -9, 1: -1})), ([], None), "nobody knows what it becomes")
            self.assertEqual(sorted(self.steps(enchanted("{ Enchant Modifier }\nAllocates Catalysis (enchant)"), *orbs)), ["architect"], "that is no corruption")
            self.assertEqual(sorted(self.steps(enchanted(mana, "Twice Corrupted"), *orbs)), [])

    def test_unique_items(self):
        unique = lambda flags="": text("Unique", flags=flags, sockets="S").replace("Item Level: 34", "Item Level: 34\n--------\n{ Unique Modifier }\n+25(20-30) to maximum Life")  # noqa: E731
        orbs = ("Divine Orb", "Vaal Orb", "Vaal Cultivation Orb", "Iron Rune", "Exalted Orb", "Chaos Orb", "Orb of Annulment", "Gnawed Rib", "Swift Alloy", "Orb of Alchemy", "Orb of Chance", "Fracturing Orb")
        self.assertEqual(sorted(self.steps(unique(), *orbs)), ["cultivate", "divine", "rune", "vaal"])
        self.assertEqual(sorted(self.steps(unique("Corrupted"), *orbs, "Architect's Orb")), ["architect", "cultivate", "rune"])
        self.assertEqual(sorted(self.steps(unique("Twice Corrupted"), *orbs, "Architect's Orb")), ["rune"])
        self.assertNotIn("divine", self.steps(unique().replace("(20-30)", ""), *orbs), "a value without a range stays")

    def test_an_item_that_lost_its_last_modifier(self):
        """After an Orb of Annulment it is still magic or rare, and there is room for everything."""
        for item in (text("Magic"), text("Magic") + "\n--------\n+10% to Fire Resistance (implicit)", text("Magic").replace("Armour: 50", "Quality (Life Modifiers): +20% (augmented)")):
            self.assertEqual(self.steps(item, "Orb of Augmentation", "Regal Orb")["augment"]["kinds"], ["prefix", "suffix"])
        self.assertIn("exalt", self.steps(text("Rare"), "Exalted Orb"))
        self.assertNotIn("augment", self.steps(text("Magic") + "\n--------\n+25 to maximum Life", "Orb of Augmentation"), "copied without Alt, nobody knows which kind it is")

    def test_runes_and_sockets(self):
        s = self.steps(text("Rare", "life", sockets="S"), "Iron Rune", "Body Rune", "Artificer's Orb")
        self.assertEqual((self.come(s["rune"]), s["rune"]["first"], "socket" in s), ({"Iron Rune", "Body Rune"}, "", False), "gloves have one socket")
        s = self.steps(text("Rare", "life"), "Iron Rune", "Artificer's Orb")
        self.assertEqual((s["rune"]["first"], "socket" in s), ("Artificer's Orb", True))
        self.assertEqual(self.steps(text("Rare", "life"), "Iron Rune"), {}, "no socket and nothing to make one")
        self.assertEqual(self.steps(text("Rare", "life", sockets="S", rune="+60 to maximum Life"), "Iron Rune"), {}, "the socket is in use")

    def test_a_socket_next_to_a_rune(self):
        """The text has the sum of the runes. If it can only be one of them, the second socket is empty."""
        page = {**DATA, "sockets": [["Iron Rune", "+60 to maximum Life"], ["Lesser Iron Rune", "+30 to maximum Life"], ["Storm Rune", "+14% to Lightning Resistance"], ["Lesser Storm Rune", "+10% to Lightning Resistance"],
                                    ["Twin Rune", "+5 to Strength / +10% to Lightning Resistance"], ["Odd Rune", "Upgrades a socketed Rune"]]}
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Staves": page}}), mock.patch.dict(gamedata._CACHE, {"data": {"pages": {"Staves": page}}, "index": {}}):
            def free(sockets, *runes, flags=""):
                return gamedata.free_sockets(poeitem.parse(text("Rare", "life", kind="Staves", sockets=sockets, rune=" (rune)\n".join(runes), flags=flags)))
            self.assertEqual([free(""), free("S"), free("S S")], [(0, 0), (1, 1), (2, 2)])
            self.assertEqual([free("S", "+60 to maximum Life"), free("S", "+5 to nothing")], [(0, 0), (0, 0)], "one socket and a rune in it")
            self.assertEqual(free("S S", "+14% to Lightning Resistance"), (1, 1))
            self.assertEqual([free("S S", "+24% to Lightning Resistance"), free("S S", "+90 to maximum Life"), free("S S", "+30 to maximum Life", "+10% to Lightning Resistance")], [(0, 0)] * 3)
            self.assertEqual([free("S S", "+60 to maximum Life"), free("S S S", "+60 to maximum Life")], [(0, 1), (1, 2)], "one rune, or two weak ones")
            self.assertEqual([free("S S", "+5 to Strength", "+10% to Lightning Resistance"), free("S S", "+5 to Strength", "+24% to Lightning Resistance")], [(1, 1), (0, 0)], "a rune with two lines")
            self.assertEqual([free("S S", "+77 to maximum Life"), free("S S", "+14% to Lightning Resistance", flags="65% increased effect of Socketed Runes")], [(0, 1)] * 2, "nobody knows this rune, or its values are higher")
            step = lambda rune: {k: v for k, v in self.steps(text("Rare", "life", kind="Staves", sockets="S S", rune=rune), "Iron Rune")["rune"].items() if k in ("first", "maybe")}  # noqa: E731
            self.assertEqual([step("+14% to Lightning Resistance"), step("+60 to maximum Life")], [{"first": "", "maybe": False}, {"first": "", "maybe": True}])
            self.assertNotIn("rune", self.steps(text("Rare", "life", kind="Staves", sockets="S S", rune="+24% to Lightning Resistance"), "Iron Rune"))
            full = self.steps(text("Rare", "life", kind="Staves", sockets="S", rune="+60 to maximum Life"), "Iron Rune", "Artificer's Orb")["rune"]
            self.assertEqual((full["first"], full["maybe"]), ("Artificer's Orb", False), "a second socket can still be made")

    def ring(self, *mods: str, quality="", kind="Rings", flags="") -> str:
        return "\n--------\n".join([f"Item Class: {kind}\nRarity: Rare\nTest Loop\nRuby Ring", *([quality] if quality else []), "Item Level: 60", *mods, *([flags] if flags else [])])

    def test_catalysts(self):
        """They make the modifiers of one type stronger, also the implicit one."""
        life = '{ Implicit Modifier — Life }\n3.4(3-4) Life Regeneration per second\n--------\n{ Prefix Modifier "Virile" (Tier: 1) — Life }\n+97(85-99) to maximum Life\n(An explanation with 5 metres)\n{ Suffix Modifier "of the Kiln" (Tier: 3) — Elemental, Fire, Resistance }\n+31(30-35)% to Fire Resistance'
        names = ("Flesh Catalyst", "Xoph's Catalyst", "Carapace Catalyst", "Tul's Catalyst", "Refined Flesh Catalyst")
        of = lambda item, *more: [(m["name"], m["old"], m["text"], m["percent"]) for m in self.steps(item, *names, *more).get("quality", {"mods": []})["mods"]]  # noqa: E731
        self.assertEqual(of(self.ring(life)), [("Flesh Catalyst", "3.4 Life Regeneration per second / +97 to maximum Life", "4.0 Life Regeneration per second / +116 to maximum Life", 20), ("Xoph's Catalyst", "+31% to Fire Resistance", "+37% to Fire Resistance", 20)])
        self.assertEqual(self.steps(self.ring(life), *names)["quality"]["sort"], "sure")
        self.assertEqual([of(self.ring(life, kind="Belts")), of(self.ring(life, flags="Corrupted")), of(self.ring("+97 to maximum Life"))], [[], [], []], "a belt, a corrupted ring and one without the types")
        self.assertEqual(of(self.ring('{ Prefix Modifier "Mist" (Tier: 2) — Evasion, Energy Shield }\n+50 to maximum Energy Shield')), [("Carapace Catalyst", "+50 to maximum Energy Shield", "+60 to maximum Energy Shield", 20)], "one for all defences")
        self.assertEqual(of(self.ring('{ Suffix Modifier "of Skill" (Tier: 1) — Fire }\n+1 to Level of all Fire Spell Skills')), [], "nothing would change")

    def test_a_ring_that_has_quality(self):
        mods = lambda share: f'{{ Prefix Modifier "Virile" (Tier: 1) — Life{share} }}\n+100(85-119) to maximum Life\n{{ Suffix Modifier "of the Kiln" (Tier: 3) — Fire }}\n+30(30-35)% to Fire Resistance'  # noqa: E731
        of = lambda item: self.steps(item, "Flesh Catalyst", "Xoph's Catalyst").get("quality")  # noqa: E731
        full, half = (self.ring(mods(f"  — {n}% Increased"), quality=f"Quality (Life Modifiers): +{n}% (augmented)") for n in (20, 10))
        self.assertEqual([m["name"] for m in of(full)["mods"]], ["Xoph's Catalyst"], "it cannot get more")
        self.assertEqual([(m["old"], m["text"]) for m in of(half)["mods"]], [("+110 to maximum Life", "+120 to maximum Life"), ("+30% to Fire Resistance", "+36% to Fire Resistance")])
        self.assertEqual((of(full)["replaces"], of(self.ring(mods("")))["replaces"]), (True, False))
        breach = self.ring("{ Implicit Modifier }\n+20% to Maximum Quality\n--------\n" + mods("  — 20% Increased"), quality="Quality (Life Modifiers): +20% (augmented)")
        self.assertEqual([(m["percent"], m["old"], m["text"]) for m in of(breach)["mods"]], [(40, "+120 to maximum Life", "+140 to maximum Life"), (40, "+30% to Fire Resistance", "+42% to Fire Resistance")])
        new = crafts.with_quality(full, "Fire", 20)
        self.assertEqual((new.count("Quality ("), "Quality (Fire Modifiers): +20% (augmented)" in new, "Increased }" in new, new.split("\n")[4]), (1, True, False, "--------"))
        self.assertEqual(poeitem.values(poeitem.parse(new))["life"], 100)

    def test_a_trap_has_two_sockets(self):
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Traps": DATA}}), mock.patch.dict(gamedata._CACHE, {"data": {"pages": {"Traps": DATA}}, "index": {}}):
            self.assertIn("socket", self.steps(text("Rare", "life", kind="Traps", sockets="S"), "Artificer's Orb"))
            self.assertNotIn("socket", self.steps(text("Rare", "life", kind="Traps", sockets="S S"), "Artificer's Orb"))

    def test_a_corrupted_item_still_takes_a_rune(self):
        names = ("Iron Rune", "Artificer's Orb", "Chaos Orb", "Vaal Orb", "Exalted Orb")
        self.assertEqual(set(self.steps(text("Rare", "life", sockets="S", flags="Corrupted"), *names)), {"rune"})
        self.assertEqual(self.steps(text("Rare", "life", flags="Corrupted"), *names), {}, "no orb makes a socket any more")
        for flag in ("Mirrored", "Sanctified", "Unidentified"):  # nobody has said it for these
            self.assertEqual(self.steps(text("Rare", "life", sockets="S", flags=flag), *names), {}, flag)
            self.assertEqual(gamedata.fitting_runes(poeitem.parse(text("Rare", "life", sockets="S", flags=flag)), stash(*names)), [], flag)

    def test_a_rune_with_two_entries_for_the_same_item(self):
        """A buckler is a shield as well. For one effect the game has no words, so poe2db shows its internal name."""
        block, parry, slot = "15% increased Block chance", "companions gain onslaught when you parry [1]", "+1 Suffix Modifier allowed / local maximum mods allowed + [1]"
        with mock.patch.dict(DATA, sockets=[["Idol of Silk", block], ["Idol of Silk", parry], ["Serle's Triumph", slot], ["Unknown", parry]]):
            runes = self.steps(text("Rare", "life", sockets="S"), "Idol of Silk", "Serle's Triumph", "Unknown")["rune"]["mods"]
            self.assertEqual([(m["name"], m["text"]) for m in runes], [("Idol of Silk", block), ("Serle's Triumph", "+1 Suffix Modifier allowed"), ("Unknown", parry)])
            self.assertEqual(gamedata.free_sockets(poeitem.parse(text("Rare", "life", sockets="S S", rune="+1 Suffix Modifier allowed"))), (1, 1), "the game only writes the first line")

    def test_runes_that_do_not_go_into_an_empty_socket(self):
        odd = {**DATA, "sockets": [*DATA["sockets"], ["Masterwork Rune", "Upgrades a socketed Rune"], ["Aldur's Legacy", "When socketed into a Unique Kalguuran or Ezomyte item, destroys the item to create a Rune imbued with that item's power"]]}
        names = ("Iron Rune", "Masterwork Rune", "Aldur's Legacy")
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Gloves_str": odd}}):
            item = text("Rare", "life", sockets="S")
            self.assertEqual(self.come(self.steps(item, *names)["rune"]), {"Iron Rune"})
            self.assertEqual([r["name"] for r in gamedata.fitting_runes(poeitem.parse(item), stash(*names))], ["Iron Rune"], "also under “What to do next”")

    def test_omens_only_if_they_change_something(self):
        omens = ("Omen of Dextral Exaltation", "Omen of Greater Exaltation", "Omen of Sinistral Erasure", "Omen of Whittling")
        s = self.steps(text("Rare", "life", "fire"), "Exalted Orb", "Chaos Orb", *omens)
        self.assertEqual([[o["does"] for o in s[k]["omens"]] for k in ("exalt", "chaos")], [["suffix", "two"], ["removes prefix", "removes lowest"]])
        s = self.steps(text("Rare", "life", "mana", "shield", "fire", "cold"), "Exalted Orb", *omens)
        self.assertEqual(s["exalt"]["omens"], [], "one suffix is left anyway")

    def test_omens_follow_what_can_go(self):
        does = lambda s, do: [o["does"] for o in s[do]["omens"]]  # noqa: E731
        whittling, two = "Omen of Whittling", "Omen of Greater Annulment"
        self.assertEqual(does(self.steps(text("Rare", "life", "mana"), "Chaos Orb", whittling), "chaos"), ["removes lowest"], "two prefixes with other levels")
        self.assertEqual(does(self.steps(text("Rare", "mana", "shield"), "Chaos Orb", whittling), "chaos"), [], "both have the same level")
        self.assertEqual(does(self.steps(text("Rare", "life", "locked"), "Chaos Orb", "Orb of Annulment", whittling, two), "annul"), [], "only one can go")
        self.assertEqual(does(self.steps(text("Rare", "life", "mana"), "Orb of Annulment", two), "annul"), ["takes two"])
        crystal = ("Perfect Essence of the Body", "Omen of Sinistral Crystallisation", "Omen of Dextral Crystallisation")
        self.assertEqual(does(self.steps(text("Rare", "life", "fire"), *crystal), "perfect"), ["removes prefix", "removes suffix"])
        self.assertEqual(does(self.steps(text("Rare", "life", "mana", "shield", "fire"), *crystal), "perfect"), [], "it brings a prefix, so only a prefix can make room")

    def test_omens_that_follow_the_item(self):
        """Of the same type as an existing modifier, with the quality of a catalyst, only the desecrated one."""
        does = lambda s: {k: [o["does"] for o in x["omens"]] for k, x in s.items() if x["omens"]}  # noqa: E731
        names = ("Exalted Orb", "Orb of Annulment", "Omen of Light", "Omen of Homogenising Exaltation", "Omen of Catalysing Exaltation", "Omen of Homogenising Coronation")
        self.assertEqual(does(self.steps(text("Rare", "life", "fire"), *names)), {"exalt": ["same type"]})
        self.assertEqual(does(self.steps(text("Rare", "life", "bone"), *names)), {"exalt": ["same type"], "annul": ["removes desecrated"]})
        self.assertEqual(does(self.steps(text("Rare", "bone"), *names)), {"exalt": ["same type"]}, "nothing else can go")
        ring = text("Rare", "life", kind="Rings").replace("Armour: 50", "Quality (Life Modifiers): +20% (augmented)")
        self.assertEqual(does(self.steps(ring, *names)), {"exalt": ["same type", "uses quality"]})
        self.assertEqual(does(self.steps(text("Magic", "life"), "Regal Orb", *names)), {"regal": ["same type"]})

    def test_omens_at_the_well_of_souls(self):
        names = ("Preserved Rib", "Preserved Collarbone", "Omen of the Sovereign", "Omen of the Blackblooded", "Omen of Putrefaction", "Omen of Abyssal Echoes")
        omens = lambda item: [(o["does"], o.get("lord")) for o in self.steps(item, *names)["desecrate"]["omens"]]  # noqa: E731
        self.assertEqual(omens(text("Rare", "life")), [("choose again", None), ("replaces all", None)], "the lords only care about weapons and jewellery")
        self.assertEqual(omens(text("Rare", "life", kind="Rings")), [("choose again", None), ("replaces all", None), ("lord", "Kurgal")], "Ulaman has nothing for this item level")
        self.assertEqual(omens(text("Rare", "life", kind="Rings", level=65))[2:], [("lord", "Ulaman"), ("lord", "Kurgal")])
        s = self.steps(text("Rare", "life", kind="Rings"), *names)["desecrate"]
        self.assertEqual([m["name"] for m in s["mods"] if m.get("lord") == "Kurgal"], ["of Kurgal"])

    def test_a_rune_shows_its_value_for_this_item(self):
        """The list said “+14%”, also on an item that makes 22% of it."""
        horror = '\n{ Suffix Modifier "of Horror" (Tier: 1) }\n60% increased effect of Socketed Augment Items'
        lines = {"Desert Rune": "+14% to Fire Resistance", "Rune of Tithing": "Adds 7 to 11 Fire Damage / Regenerate 0.45% of maximum Life per second", "Warding Rune of Stability": "+4 to Stun Threshold per 10 maximum Runic Ward",
                 "Soul Core of Ticaba": "Hits against you have 50% reduced Critical Damage Bonus", "Citaqualotl's Thesis": "You Recoup 50% of Damage taken by your Offerings as Life", "Carved Mischief": "Gain Guard equal to 10% of maximum Life for 4 seconds on taking Savage Hit",
                 "Carved Cunning": "Gain Onslaught for 5 seconds when your Marks Activate", "Legacy of X": "65% increased effect of Socketed Runes"}
        here = lambda more: [crafts.rune_here(text("Rare", "life", sockets="S") + more, *x) for x in lines.items()]  # noqa: E731
        self.assertEqual(here(""), [*lines.values()])
        self.assertEqual(here(horror), ["+22% to Fire Resistance", "Adds 11 to 17 Fire Damage / Regenerate 0.72% of maximum Life per second", "+6 to Stun Threshold per 10 maximum Runic Ward", "Hits against you have 80% reduced Critical Damage Bonus",
                                        "You Recoup 80% of Damage taken by your Offerings as Life", "Gain Guard equal to 16% of maximum Life for 4 seconds on taking Savage Hit", "Gain Onslaught for 8 seconds when your Marks Activate", lines["Legacy of X"]])
        runes, cores = (here(f"\n--------\n{n}% increased effect of Socketed {what}") for n, what in ((100, "Runes"), (200, "Soul Cores")))
        self.assertEqual([[i for i, (a, b) in enumerate(zip(x, lines.values())) if a != b] for x in (runes, cores)], [[0, 1, 2], [3, 4]], "only those")
        self.assertEqual((runes[0], cores[3]), ("+28% to Fire Resistance", "Hits against you have 150% reduced Critical Damage Bonus"))

    def test_the_lowest_level_with_a_desecrated_modifier(self):
        """The text of the item does not tell how the game decides if the desecrated one has the lowest level. So the omen is still offered, but with that remark."""
        omen = lambda *mods: [(o["does"], o.get("unsure", False)) for o in self.steps(text("Rare", *mods), "Chaos Orb", "Omen of Whittling")["chaos"]["omens"]]  # noqa: E731
        self.assertEqual(omen("life", "bone"), [("removes lowest", False)], "level 10 goes before level 20")
        with mock.patch.dict(DATA, desecrated=[["of Kurgal", 2, 5, ["Special"], "(5-9)% increased Area of Effect"]]):
            self.assertEqual(omen("life", "bone"), [("removes lowest", True)])
            self.assertEqual(omen("life", "mana", "bone"), [("removes lowest", True)], "mana has level 5 as well")
            self.assertEqual(omen("mana", "bone"), [("removes lowest", True)], "the same level: without the desecrated one it is certain what goes")
            self.assertEqual(omen("bone"), [], "nothing else can go")
        with mock.patch.dict(DATA, desecrated=[]):
            self.assertEqual(omen("life", "bone"), [("removes lowest", True)], "its level is not known")

    def test_an_omen_for_a_side_without_room(self):
        """One of this side goes then, although the other side has room."""
        names = ("Preserved Rib", "Omen of Sinistral Necromancy", "Omen of Dextral Necromancy")
        omens = lambda *mods: [o["does"] for o in self.steps(text("Rare", *mods), *names)["desecrate"]["omens"]]  # noqa: E731
        self.assertEqual(omens("life", "fire"), ["prefix", "suffix"])
        self.assertEqual(omens("life", "mana", "shield", "fire"), ["replaces prefix"], "a suffix comes anyway")
        self.assertEqual(omens("life", "fire", "cold", "light"), ["replaces suffix"])
        self.assertEqual(omens("life", "mana", "shield", "fire", "cold", "light"), ["prefix", "suffix"])

    def test_every_omen_has_words(self):
        page = re.search(r"^const CRAFT_OMEN = \{(.*?)^\};", (ROOT / "_app" / "static" / "craft.js").read_text(encoding="utf-8"), re.S | re.M)[1]
        words = {a or b for a, b in re.findall(r"(?:'([\w ]+)'|\b(\w+)): (?:\(\)|o) =>", page)}
        self.assertEqual({does for _, does in crafts.OMENS.values()} | {"replaces prefix", "replaces suffix"} | {*crafts.OMEN_SAYS}, words)

    def test_all_tiers_with_their_chances(self):
        life = lambda *orbs: next(m for m in self.steps(text("Rare", "fire", level=40), *orbs)["exalt"]["mods"] if "Life" in m["text"])  # noqa: E731
        m = life("Exalted Orb")
        self.assertEqual((m["span"], [(t["tier"], t["text"]) for t in m["tiers"]]),
                         ("+(10-39) to maximum Life", [(1, "+(30-39) to maximum Life"), (2, "+(20-29) to maximum Life"), (3, "+(10-19) to maximum Life")]))
        # 6000 is estimated: Life 2500, Mana, Shield and Cold 1000 each, Thorns 500. Nobody has estimated Light, so it is between never and 1000
        self.assertEqual([[round(c, 4) for c in t["chance"]] for t in m["tiers"]], [[round(500 / 7000, 4), round(500 / 6000, 4)], *[[round(1000 / 7000, 4), round(1000 / 6000, 4)]] * 2])
        self.assertEqual([len(m["tiers"]) for m in [life("Greater Exalted Orb")]], [1], "from level 35 on only the best tier is left, although it needs less")

    def test_the_chances_add_up(self):
        all_ = lambda step: [sum(m["chance"][k] for m in step["mods"]) for k in (0, 1)]  # noqa: E731
        with mock.patch.dict(DATA, weights=[1000] * len(NORMAL)):
            r = self.steps(text("Rare", "life", "mana", "fire", "locked"), "Exalted Orb", "Chaos Orb")
            for do in ("exalt", "chaos"):
                self.assertAlmostEqual(all_(r[do])[0], 1, msg=do)
                self.assertAlmostEqual(all_(r[do])[1], 1, msg=do)
            again = [m for m in r["chaos"]["mods"] if "n" in m]
            self.assertEqual({m["groups"][0] for m in again}, {"Life", "Mana", "Fire"}, "the one that goes can come back, but not beside the fractured one")
            four = self.steps(text("Normal"), "Orb of Alchemy")["alchemy"]
            self.assertAlmostEqual(all_(four)[0], 4, delta=.01)
        low, high = all_(self.steps(text("Rare", "life"), "Exalted Orb")["exalt"])
        self.assertTrue(low < 1 < high, "one modifier is not estimated")

    def test_no_chances_without_weights(self):
        with mock.patch.dict(DATA, weights=[]):
            self.assertTrue(all(m["chance"] is None for m in self.steps(text("Rare", "life"), "Exalted Orb")["exalt"]["mods"]), "data of an older version")
        with mock.patch.dict(DATA, weights=[1] * len(NORMAL)):
            self.assertTrue(all(m["chance"] is None for m in self.steps(text("Rare", "life"), "Exalted Orb")["exalt"]["mods"]), "nobody has estimated this kind of item")

    def test_how_likely_it_gets_better_or_worse(self):
        with mock.patch.dict(DATA, weights=[1000] * len(NORMAL)):
            r = self.steps(text("Rare", "life", "fire"), "Exalted Orb", "Chaos Orb", "Orb of Annulment", "Omen of Dextral Exaltation")
        for s in r.values():
            for t in (t for m in s["mods"] for t in m["tiers"]):
                t["value"], t["better"] = {"of the Bear": 6, "Teal": 3}.get(t["name"], 0), t["name"] == "of the Bear"
        lost = {0: -4, 1: 0}  # Life is missed, Fire Resistance is not
        x = crafts.outcome(r["exalt"], lost)
        self.assertEqual([[round(c, 3) for c in x[k]] for k in ("helps", "worse", "beats")], [[.4, .4], [0, 0], [.2, .2]], "Mana, Shield, Thorns, Cold and Light can come")
        self.assertEqual([round(c, 3) for c in crafts.outcome(r["exalt"], lost, omen="Omen of Dextral Exaltation")["helps"]], [.5, .5])
        self.assertEqual(crafts.outcome(r["annul"], lost)["worse"], [.5, .5])
        # Without Life: Cold helps (6 - 4), Mana does not (3 - 4). Three tiers of Life can come back. Without Fire: both help
        x = crafts.outcome(r["chaos"], lost)
        self.assertEqual([round(c, 3) for c in x["helps"]], [round((1 / 8 + 2 / 6) / 2, 3)] * 2)
        self.assertEqual(crafts.outcome(r["chaos"], lost, [1])["worse"], [0, 0], "an omen that only takes the suffix")

    def test_one_line_for_several_tiers(self):
        self.assertEqual(crafts.span(["+(21-25)% to Fire Resistance", "+(6-10)% to Fire Resistance"]), "+(6-25)% to Fire Resistance")
        self.assertEqual(crafts.span(["(13-17)% increased Mana / 10% increased Light", "(8-12)% increased Mana / 5% increased Light"]), "(8-17)% increased Mana / (5-10)% increased Light")
        self.assertEqual(crafts.span(["Adds (3-4) to (5.5-8) Fire Damage"]), "Adds (3-4) to (5.5-8) Fire Damage")
        self.assertEqual(crafts.span(["+2 to Level", "Level +1 and 5"]), "+2 to Level")
        self.assertEqual(crafts.span(["Loads 2 additional bolts", "Loads an additional bolt"]), "Loads (1-2) additional bolts", "the chance is that of both")
        self.assertEqual(crafts.span(["Loads an additional bolt"]), "Loads an additional bolt")
        self.assertEqual(crafts.span(["(40-36)% reduced Poison Duration on you"]), "(36-40)% reduced Poison Duration on you", "the game data have it the other way round")
        arrow = "Bow Attacks have +({})% Surpassing chance to fire an additional Projectile"  # the game has no line with “1 additional Projectile”
        self.assertEqual(crafts.span([arrow.format("175-200"), arrow.format("25-50")]), arrow.format("25-200"))

    def test_everything_that_can_come_is_there(self):
        r = self.steps(text("Rare", "life", "fire"), "Exalted Orb")["exalt"]
        self.assertEqual(self.come(r), {"Teal", "Stout", "Spiked", "of the Bear", "of Light"}, "also what helps nobody. Haste needs item level 60")

    def test_a_divine_orb_needs_a_value_that_can_change(self):
        ring = lambda implicit, *mods: text("Rare", *mods, kind="Rings").replace("--------\n{", f"--------\n{{ Implicit Modifier }}\n{implicit}\n--------\n{{", 1)  # noqa: E731
        fixed = '{ Suffix Modifier "of Haste" (Tier: 1) }\n10% increased Movement Speed'
        orbs = ("Divine Orb", "Omen of the Blessed", "Omen of Sanctification")
        with mock.patch.dict(MODS, {"fixed": fixed}):
            for name, item, does in (("fixed values", text("Rare", "fixed"), None), ("the only range is fractured", text("Rare", "fixed", "locked"), None), ("nothing implicit", text("Rare", "life"), ["sanctify"]),
                                     ("both", ring("+25(20-30)% to Fire Resistance", "life"), ["only implicit", "sanctify"]), ("a fixed implicit value", ring("+1 to Maximum Endurance Charges", "life"), ["sanctify"]),
                                     ("only implicit anyway", ring("+25(20-30)% to Fire Resistance", "fixed"), ["sanctify"])):
                with self.subTest(name):
                    s = self.steps(item, *orbs)
                    self.assertEqual([o["does"] for o in s["divine"]["omens"]] if "divine" in s else None, does)

    def test_a_divine_orb_for_a_normal_item(self):
        ring = text("Normal", kind="Rings") + "\n--------\n{ Implicit Modifier — Fire }\n"
        self.assertEqual(self.steps(ring + "+25(20-30)% to Fire Resistance", "Divine Orb")["divine"]["loses"], [], "“modifiers on an item”: the implicit one is enough")
        self.assertEqual(self.steps(ring + "+1 to Maximum Endurance Charges", "Divine Orb"), {})

    def test_an_orb_of_alchemy_keeps_a_fractured_modifier(self):
        with mock.patch.dict(DATA, weights=[1000] * len(NORMAL)):
            both, only, without = (self.steps(text("Magic", *mods), "Orb of Alchemy")["alchemy"] for mods in (("life", "locked"), ("locked",), ("life", "cold")))
            for step, sort, loses, stays, new in ((both, "loses", [0], True, 3), (only, "open", [], True, 3), (without, "loses", [0, 1], False, 4)):
                self.assertEqual((step["sort"], step["loses"], step["stays"]), (sort, loses, stays))
                self.assertAlmostEqual(sum(m["chance"][0] for m in step["mods"]), new, delta=.01)
                self.assertEqual("of the Bear" in self.come(step), not stays, "it is there already")

    def test_a_line_that_changes_how_many_modifiers_fit(self):
        """Serle's Triumph gives “+1 Suffix Modifier allowed”, and some rings and amulets have such a line themselves."""
        three = ("fire", "cold", "light")
        kinds = lambda item, *orbs: {do: s["kinds"] for do, s in self.steps(item, *orbs).items()}  # noqa: E731
        self.assertEqual(kinds(text("Rare", "life", *three), "Exalted Orb"), {"exalt": ["prefix"]})
        self.assertEqual(kinds(text("Rare", "life", *three, sockets="S", rune="+1 Suffix Modifier allowed"), "Exalted Orb"), {"exalt": ["prefix", "suffix"]})
        self.assertEqual(kinds(text("Rare", "life", "mana", "shield", *three, sockets="S", rune="+1 Suffix Modifier allowed"), "Exalted Orb"), {"exalt": ["suffix"]}, "a seventh one")
        ring = lambda rarity, line, *mods: text(rarity, *mods, kind="Rings").replace("Item Level: 34", f"Item Level: 34\n--------\n{{ Implicit Modifier }}\n{line}")  # noqa: E731
        less, none, more = "-1 Prefix Modifier allowed", "-1 Prefix Modifier allowed\n-1 Suffix Modifier allowed", "+2 Prefix Modifiers allowed\n-2 Suffix Modifiers allowed"
        orbs = ("Orb of Transmutation", "Orb of Augmentation", "Regal Orb", "Exalted Orb")
        self.assertEqual(kinds(ring("Normal", less), *orbs), {"transmute": ["suffix"]})
        self.assertEqual(kinds(ring("Normal", none), *orbs), {})
        self.assertEqual(kinds(ring("Rare", less, "life", "mana"), *orbs), {"exalt": ["suffix"]})
        self.assertEqual(kinds(ring("Magic", more, "life"), *orbs), {"augment": ["prefix"], "regal": ["prefix", "suffix"]})
        for line, n in ((less, 5), (none, 4), (more, 6), ("+1 Suffix Modifier allowed", 7), ("+10 to Strength", 6)):
            self.assertEqual(crafts.places(poeitem.parse(ring("Rare", line, "life"))), n, line)
        self.assertEqual(gamedata.enrich(poeitem.parse(ring("Rare", less, "life", "fire")))["open_affixes"], {"prefix": 1, "suffix": 2}, "also at the tiers and for the AI")

    def test_what_can_ruin_an_item(self):
        orbs = ("Vaal Orb", "Orb of Chance", "Divine Orb", "Fracturing Orb")
        sorts = lambda item: {k: s["sort"] for k, s in self.steps(item, *orbs).items()}  # noqa: E731
        self.assertEqual(sorts(text("Normal")), {"chance": "ruin", "vaal": "ruin"})
        self.assertEqual(sorts(text("Magic", "life")), {"divine": "loses", "vaal": "ruin"})
        self.assertEqual(sorts(text("Rare", "life", "mana", "fire", "cold")), {"fracture": "loses", "divine": "loses", "vaal": "ruin"})
        self.assertNotIn("fracture", sorts(text("Rare", "life", "mana", "fire")), "it takes four")
        self.assertNotIn("fracture", sorts(text("Rare", "life", "mana", "fire", "bone")), "a desecrated modifier does not count")
        self.assertNotIn("fracture", sorts(text("Rare", "life", "mana", "shield", "fire", "locked")), "only one can be fractured")
        self.assertEqual(sorts(text("Rare", "life", flags="Corrupted")), {})

    def test_the_way_to_six(self):
        def way(item):
            return [(w["name"], w["need"]) for w in crafts.way(poeitem.parse(item), {})]
        self.assertEqual(way(text("Normal")), [("Orb of Transmutation", 1), ("Orb of Augmentation", 1), ("Regal Orb", 1), ("Exalted Orb", 3)])
        self.assertEqual(way(text("Magic", "life", "fire")), [("Regal Orb", 1), ("Exalted Orb", 3)])
        self.assertEqual(way(text("Rare", "life", "mana", "shield", "fire", "cold", "light")), [])
        self.assertEqual(way(text("Magic", "life")), [("Orb of Augmentation", 1), ("Regal Orb", 1), ("Exalted Orb", 3)])
        self.assertEqual(way(text("Rare", "life", "mana", "shield", "fire", "cold", "light", sockets="S", rune="+1 Suffix Modifier allowed")), [("Exalted Orb", 1)])
        five = text("Normal", kind="Rings") + "\n--------\n{ Implicit Modifier }\n-1 Prefix Modifier allowed"
        self.assertEqual(way(five), [("Orb of Transmutation", 1), ("Regal Orb", 1), ("Exalted Orb", 3)], "one while it is magic, five in the end")

    def test_the_item_without_a_modifier(self):
        item = crafts.loose(text("Rare", "life", "fire", "cold", rune="+60 to maximum Life", sockets="S"))
        self.assertNotIn("Armour: 50", item)
        mods = lambda t: [m["name"] for m in crafts.affixes(poeitem.parse(t))]  # noqa: E731
        self.assertEqual([mods(crafts.without(item, n)) for n in (0, 1, 2)], [["of the Fox", "of the Bear"], ["Healthy", "of the Bear"], ["Healthy", "of the Fox"]])
        self.assertEqual(poeitem.parse(crafts.without(item, 1))["runes"], poeitem.parse(item)["runes"])
        self.assertEqual(len(poeitem.parse(crafts.with_rune(item, "Rune", "+10% to Cold Resistance"))["runes"]), 2)

    def test_runes_with_more_effect(self):
        """The game shows a rune with “… increased effect of Socketed Augment Items”, so its line changes when this modifier comes or goes."""
        runes = lambda t: poeitem.parse(t)["runes"]  # noqa: E731
        plain = crafts.loose(text("Rare", "life", rune="+14% to Cold Resistance (rune)\nRegenerate 0.5% of maximum Life per second", sockets="S S S"))
        horror = plain + '\n{ Suffix Modifier "of Horror" (Tier: 1) }\n60% increased effect of Socketed Augment Items'
        item = crafts.with_effect(horror, plain)
        self.assertEqual(runes(item), ["+22% to Cold Resistance", "Regenerate 0.8% of maximum Life per second"])
        self.assertEqual(crafts.with_effect(item, item), item)
        self.assertEqual(runes(crafts.with_effect(crafts.without(item, 1), item)), runes(plain), "without the modifier they give what they give elsewhere")
        self.assertEqual(runes(crafts.with_rune(item, "Rune", "+18% to Fire Resistance"))[-1], "+28% to Fire Resistance")
        wand = plain + "\n--------\n{ Unique Modifier }\n200% increased effect of Socketed Runes"
        for name, more in (("Perfect Desert Rune", "+54"), ("Soul Core of Tacati", "+18")):
            new = crafts.with_rune(wand, name, "+18% to Fire Resistance")
            self.assertEqual((runes(new)[-1], crafts.with_effect(new, wand)), (more + "% to Fire Resistance", new), "the name says what it is")
        self.assertEqual(crafts.with_effect(crafts.without(wand, 0), wand), crafts.without(wand, 0))

    def test_a_unique_that_does_more_with_its_runes(self):
        """Runeseeker's Call and Mahuxotl's Machination: their runes were in the bare item with everything the unique adds, so “What to look for” said that the item gives less than it does."""
        data = {**DATA, "sockets": [["Iron Rune", "16% increased Armour"], ["Perfect Iron Rune", "20% increased Armour"], ["Soul Core of Tacati", "16% increased Armour"], ["Body Rune", "+60 to maximum Life"],
                                    ["Soul Core of Xopec", "+5% to Fire Resistance"], ["Idol of Silk", "+7% to Cold Resistance"]]}

        def bare(*lines, runes=(), sockets=2, kind="Gloves", quality="", rarity="Unique"):
            item = "\n--------\n".join([f"Item Class: {kind}\nRarity: {rarity}\nTest Grip\nPlate Gauntlets", *([f"Quality: +{quality}% (augmented)"] if quality else []), "Requires: Level 10, 20 Str", f"Sockets: {'S ' * sockets}", "Item Level: 80",
                                       *(["\n".join(f"{z} (rune)" for z in runes)] if runes else []), "{ Unique Modifier }\n" + "\n".join(lines)])
            text_, all_ = crafts.bare(item, poeitem.parse(item))
            left = poeitem.parse(text_)
            self.assertEqual(left["mods"], [])
            return left["runes"], all_, left["quality"]
        cores, only = "200(66-333)% increased effect of Socketed Soul Cores", ("Only Runes can be Socketed in this item", "100% increased effect of Socketed Runes")
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Gloves_str": data, "Belts": {**DATA, "sockets": []}}}):
            for name, lines, runes, plain, all_ in (
                    ("three times 5%", [cores], ["+15% to Fire Resistance"], ["+5% to Fire Resistance"], True),
                    ("two of them", [cores], ["+30% to Fire Resistance"], ["+10% to Fire Resistance"], True),
                    ("a rune has no more effect", [cores], ["+60 to maximum Life"], ["+60 to maximum Life"], True),
                    ("a rune and a soul core", [cores], ["+60 to maximum Life", "+15% to Fire Resistance"], ["+60 to maximum Life", "+5% to Fire Resistance"], True),
                    ("three times 16%, not a rune", [cores], ["48% increased Armour"], ["16% increased Armour"], True),
                    ("16% and three times 16%", [cores], ["64% increased Armour"], ["32% increased Armour"], True),
                    ("both kinds with more effect", [cores, "50% increased effect of Socketed Augment Items"], ["+90 to maximum Life", "+17% to Fire Resistance"], ["+60 to maximum Life", "+5% to Fire Resistance"], True),
                    ("only runes fit", only, ["32% increased Armour"], ["16% increased Armour"], True),
                    ("one rune twice, or two soul cores", ["100% increased effect of Socketed Runes"], ["32% increased Armour"], ["32% increased Armour"], False),
                    ("nobody knows this rune", [cores], ["+9 to Strength"], ["+9 to Strength"], False),
                    ("an idol", [cores], ["+7% to Cold Resistance"], ["+7% to Cold Resistance"], True),
                    ("as another type", ["This item gains bonuses from Socketed Items as though it was Boots"], ["+60 to maximum Life"], ["+60 to maximum Life"], False)):
                with self.subTest(name):
                    self.assertEqual(bare(*lines, runes=runes)[:2], (plain, all_))
            self.assertEqual([bare(*only, runes=["+120 to maximum Life"], sockets=n)[:2] for n in (3, 5)], [(["+60 to maximum Life"], True), (["+60 to maximum Life"], False)], "a rare item has three at most")
            self.assertEqual(bare(*only, sockets=5)[1], True, "they are empty")
            self.assertEqual(bare("60% increased effect of Socketed Augment Items", runes=["+96 to maximum Life"], kind="Belts")[:2], ([], True), "no other belt has sockets")
            for quality, more, rarity, is_ in ((40, "+20% to Maximum Quality", "Unique", 20), (40, "Maximum Quality is 40%", "Unique", 20), (13, "Maximum Quality is 40%", "Unique", 13), (25, "Can't be frozen", "Unique", 25)):
                self.assertEqual(bare(more, quality=quality, rarity=rarity)[2], is_, more)
            wand = text("Unique", sockets="S S") + "\n--------\n{ Unique Modifier }\n" + "\n".join(only)
            self.assertEqual([r["name"] for r in gamedata.fitting_runes(poeitem.parse(wand), stash("Iron Rune", "Soul Core of Tacati", "Idol of Silk"))], ["Iron Rune"])


HUNT = [["Kolr's", 1, 20, ["Shot"], "(11-20)% increased Projectile Damage"], ["Kolr's", 1, 30, ["Shot"], "(21-30)% increased Projectile Damage"], ["of the Hunt", 2, 20, ["Light"], "(20-30)% increased Light Radius"],
        ["of the Hunt", 2, 20, ["Mark"], "(50-74)% increased Fire Effect"], ["of the Hunt", 2, 20, ["Mark2"], "(50-74)% increased Cold Effect"], ["Kolr's", 1, 45, ["Later"], "(5-9)% increased Projectile Speed"]]
OTHER = [["Burdensome", 1, 1, ["Taken"], "(8-12)% of Damage is taken from Mana before Life"]]
KOLR = "Can roll Marksman modifiers"


class MoreLists(unittest.TestCase):
    """What only comes with a rune, an Altered Collarbone or on a base with a list of its own."""

    def setUp(self):
        data = {**DATA, "marksman": HUNT, "otherworldly": OTHER}
        self.pages = {"Gloves_str": data, "Rings": data, "Crossbows": DATA, "Body_Armours_str_dex_int": DATA}
        for p in (mock.patch.object(gamedata, "data", lambda: {"pages": self.pages}), mock.patch.dict(gamedata._CACHE, {"data": {"pages": self.pages}, "index": {}})):
            p.start()
            self.addCleanup(p.stop)

    def test_a_rune_opens_a_list(self):
        s = {r: crafts.steps(poeitem.parse(text("Rare", "life", sockets="S", rune=r)), stash("Exalted Orb", "Regal Orb"))[0] for r in ("", KOLR, "Can roll Decay modifiers")}
        names = {r: {(m["name"], m["text"]) for m in x["mods"]} for r, x in s.items()}
        self.assertEqual(names[KOLR] - names[""], {(e[0], e[4]) for e in HUNT[1:5]}, "the best tier for the item level, and nothing from level 45 on")
        self.assertEqual(names["Can roll Decay modifiers"], names[""], "this page has no such list")
        light = [m for m in s[KOLR]["mods"] if m["groups"] == ["Light"]]
        self.assertEqual([[t["tier"] for t in m["tiers"]] for m in light], [[1], [1]], "the same words, but tiers of their own")

    def test_the_chances_with_a_list_that_nobody_has_estimated(self):
        """Whatever the unknown weights are, the real chance is within the range. Drawn here, not calculated the same way again."""
        rng = random.Random(27)
        mods = {(t["name"], t["text"]): t["chance"] for m in crafts.steps(poeitem.parse(text("Rare", "life", rune=KOLR)), stash("Exalted Orb"))[0]["mods"] for t in m["tiers"]}
        before = {(t["name"], t["text"]): t["chance"] for m in crafts.steps(poeitem.parse(text("Rare", "life")), stash("Exalted Orb"))[0]["mods"] for t in m["tiers"]}
        self.assertTrue(all(mods[k][0] < before[k][0] for k in before if k[0] != "of Light"), "they get less likely")
        estimated = {(e[0], e[4]): w for e, w in zip(NORMAL, DATA["weights"])}
        for _ in range(20):
            weights = [w if (w := estimated.get(k, 1)) > 1 else rng.choice((0, rng.uniform(0, 1000), 1000)) for k in mods]
            drawn = Counter(rng.choices(list(mods), weights, k=20000))
            for k, (low, high) in mods.items():
                self.assertTrue(low - .015 <= drawn[k] / 20000 <= high + .015, (k, low, drawn[k] / 20000, high))

    def test_what_a_rune_opens_has_a_tier(self):
        item = text("Rare", "life", rune=KOLR).replace(MODS["life"], MODS["life"] + '\n{ Prefix Modifier "Kolr\'s" (Tier: 3) }\n15(11-20)% increased Projectile Damage'
                                                       + "".join(f'\n{{ Suffix Modifier "of the Hunt" (Tier: 1) }}\n60(50-74)% increased {x} Effect' for x in ("Cold", "Fire")))
        mods = gamedata.enrich(poeitem.parse(item))["mods"]
        self.assertEqual([(m["info"]["tier"], m["info"]["of"], m["groups"]) for m in mods[1:]], [(2, 2, ["Shot"]), (1, 1, ["Mark2"]), (1, 1, ["Mark"])], "all of them have the same two names")
        self.assertEqual([c["mod"] for c in gamedata.conflicts(poeitem.parse(item))], ["Kolr's"], "only the tier that the test has made up")
        plain = re.sub(r' "[^"]*" \(Tier: \d+\)', "", re.sub(r"\([\d-]+\)", "", item))
        self.assertIn('{ Prefix Modifier "Kolr\'s" (Tier: 2) }\n15(11-20)% increased', gamedata.with_tiers(plain))
        self.assertNotIn("Kolr", gamedata.with_tiers(plain.replace(f"{KOLR} (rune)", "+60 to maximum Life (rune)")), "the rune has been replaced since, nobody knows the tier for sure")

    def test_an_altered_collarbone(self):
        found = [s for s in crafts.steps(poeitem.parse(text("Rare", "life", kind="Rings")), stash("Preserved Collarbone", "Altered Collarbone")) if s["do"] == "desecrate"]
        self.assertEqual([([o["name"] for o in s["orbs"]], [m["name"] for m in s["mods"] if m.get("special")]) for s in found],
                         [(["Preserved Collarbone"], ["of Kurgal"]), (["Altered Collarbone"], ["of Kurgal", "Burdensome"])])
        ring = poeitem.parse(text("Rare", "life", kind="Rings").replace(MODS["life"], '{ Desecrated Prefix Modifier "Burdensome" (Tier: 1) }\n9(8-12)% of Damage is taken from Mana before Life'))
        self.assertEqual(gamedata.enrich(ring)["mods"][0]["groups"], ["Taken"])

    def test_bases_with_a_list_of_their_own(self):
        page = lambda kind, name, base="": gamedata.page_for({"class": kind, "name": name, "base": base, "requirements": {"str": 1, "dex": 1, "int": 1}})  # noqa: E731
        self.assertEqual(page("Crossbows", "Doom Core", "Trarthan Cannon"), "Crossbows", "until the data is loaded again")
        self.pages.update(Trarthan_Cannon=DATA, Grasping_Mail=DATA)
        self.assertEqual([page("Crossbows", "Doom Core", "Trarthan Cannon"), page("Crossbows", "Heavy Trarthan Cannon of Joy"), page("Crossbows", "Doom Core", "Siege Crossbow"),
                          page("Body Armours", "Doom Shell", "Grasping Mail"), page("Body Armours", "Doom Shell", "Runefather's Grasping Mail")],
                         ["Trarthan_Cannon", "Trarthan_Cannon", "Crossbows", "Grasping_Mail", "Grasping_Mail"])
        self.assertEqual([search_builder.class_of(p) for p in ("Trarthan_Cannon", "Grasping_Mail", "Boots_str_int")], ["Crossbows", "Body Armours", "Boots"])


class App(WithApp):
    def test_every_sentence_of_the_page_exists(self):
        page, rules = ((ROOT / "_app" / f).read_text(encoding="utf-8") for f in ("static/craft.js", "crafts.py"))
        for do in set(re.findall(r'(?:add|_step)\("(\w+)", ', rules)):
            self.assertRegex(page, rf"\n  {do}: ", do)
        for does in {d for _, d in crafts.OMENS.values()}:
            self.assertRegex(page, rf"'?{does}'?: (?:\(\)|o) =>", does)

    def test_worn_items_and_one_that_is_gone(self):
        server.set_stash("Exalted Orb", 5, "Stackable Currency")
        with mock.patch.object(crafts, "steps", lambda item, has, what_comes=True: [crafts._step("exalt", "open", [{"name": "Exalted Orb", "amount": 5, "least": 0}])]):
            slots = server.craft_worn()["slots"]
            self.assertTrue(slots)
            self.assertEqual(slots[0]["short"], {"names": ["Exalted Orb"], "runes": 0, "catalysts": 0})
            r = server.craft_advice("worn", slots[0]["slot"])
            self.assertEqual((r["pob"], r["pending"], [s["do"] for s in r["steps"]]), (None, 0, ["exalt"]))
        with self.assertRaisesRegex(RuntimeError, "no longer there"):
            server.craft_advice("loot", "gone")
        json.dumps(r)

    def test_better_than_yours_only_if_nothing_is_lost(self):
        mod = lambda: {"kind": "prefix", "name": "Hale", "groups": ["Life"], "text": "+(10-19) to maximum Life", "level": 1}  # noqa: E731
        equip, raw = server.read_gear()
        slot = next(s for s in ("gloves", "boots", "helmet", "belt") if equip.get(s))
        found = [crafts._step(do, sort, [{"name": "Orb", "amount": 1, "least": 0}], mods=[mod()], loses=loses) for do, sort, loses in (("exalt", "open", []), ("chaos", "loses", [0]))]
        known = {"problems": [], "stats": {}, "sets": {}, "stats_of": {}}
        answers = lambda asked, kind, what, base="": {"unknown": ["odd line"], "with": "Hale" in what[1]}  # noqa: E731
        worth = lambda before, after, n=None: {"skills": [], "defence": [], "other": [], "is": 9 if after["with"] else -5}  # noqa: E731
        with mock.patch.object(crafts, "steps", lambda item, has, what_comes=True: found), mock.patch.object(server, "pob_more", lambda: ("asked", known, {"pob": {}, "pending": 0})), \
                mock.patch.object(server.CALCULATOR, "more", answers), mock.patch.object(server, "pob_effect", worth), mock.patch.object(server.wanted, "value", lambda e, c="": e["is"]), \
                mock.patch.object(server, "craft_item", lambda where, id_: (equip[slot], raw[slot], slot)):
            r = server.craft_advice("kept", "x")
            self.assertEqual((r["better"], [s["mods"][0]["better"] for s in r["steps"]]), (False, [True, False]))
            self.assertEqual([m["value"] for m in r["steps"][1]["loses"]], [-5])
            for s in found:
                s["loses"] = []
            self.assertFalse(any(s["mods"][0]["better"] for s in server.craft_advice("worn", slot)["steps"]), "it is the item you wear")

    def test_runes_of_an_item_that_increases_their_effect(self):
        """Without its modifier the runes have to be back at what they give elsewhere, or losing it would seem to cost nothing."""
        item = text("Rare", "life", sockets="S S", rune="+22% to Cold Resistance") + '\n{ Suffix Modifier "of Horror" (Tier: 1) }\n60% increased effect of Socketed Augment Items'
        found = [crafts._step("chaos", "loses", [{"name": "Chaos Orb", "amount": 1, "least": 0}], loses=[0, 1]), crafts._step("rune", "sure", [], mods=[{"kind": "rune", "groups": [], "level": 0, "name": "Glacial Rune", "amount": 1, "text": "+12% to Cold Resistance"}])]
        known, asked = {"problems": [], "stats": {}, "sets": {}, "stats_of": {}}, []
        with mock.patch.object(server, "pob_more", lambda: ("asked", known, {"pob": {"ok": True}, "pending": 0})), mock.patch.object(server.CALCULATOR, "more", lambda asked_, kind, what, base="": asked.append(poeitem.parse(what[1]))), \
                mock.patch.object(crafts, "steps", lambda *_: found):
            r = server.craft_steps(poeitem.parse(item), item, "gloves", "worn")
        self.assertEqual([(len([m for m in i["mods"] if m["kind"] in ("prefix", "suffix")]), i["runes"]) for i in asked],
                         [(2, ["+22% to Cold Resistance"]), (1, ["+22% to Cold Resistance"]), (1, ["+14% to Cold Resistance"]), (2, ["+22% to Cold Resistance", "+19% to Cold Resistance"])])
        self.assertEqual(r["steps"][1]["mods"][0]["text"], "+19% to Cold Resistance", "the list says what the rune gives in this item")

    def test_no_numbers_for_a_weapon_set_without_weapons(self):
        """The guide wants something there, but nothing is worn yet, so there is nothing to compare with. Every question was an error in the log."""
        focus = "Item Class: Foci\nRarity: Rare\nMurky Eye\nTwig Focus\n--------\nItem Level: 40\n--------\n{ Prefix Modifier \"Hale\" (Tier: 9) — Life }\n+15(10-19) to maximum Life\n"
        known, asked = {"problems": [], "stats": {}, "sets": {1: []}, "stats_of": {}}, []
        found = lambda *_: [crafts._step("exalt", "open", [{"name": "Exalted Orb", "amount": 5, "least": 0}], mods=[{"kind": "suffix", "name": "x", "groups": ["x"], "text": "+(5-9) to Intelligence", "level": 1}])]  # noqa: E731
        with mock.patch.object(server, "pob_more", lambda: ("asked", known, {"pob": {"ok": True}, "pending": 0})), mock.patch.object(server.CALCULATOR, "more", lambda *what, base="": asked.append(what)), \
                mock.patch.object(crafts, "steps", found):
            for slot, numbers in (("offhand2", False), ("offhand3", False), ("offhand", True)):
                asked.clear()
                r = server.craft_steps(poeitem.parse(focus), focus, slot, "kept")
                self.assertEqual((bool(asked), bool(r["pending"]), bool(r["pob"])), (numbers, numbers, numbers), slot)
                self.assertIn("is not known", server.craft_text(r))


class ForTheAI(WithApp):
    MODS = [{"kind": "suffix", "name": n, "groups": [n], "text": x, "span": x, "level": 1, "chance": c, "effect": {"skills": [], "defence": [], "other": [{"key": "mana", "percent": v}]}, "value": v}
            for n, x, c, v in (("a", "+(5-20) to Intelligence", (.09, .09), 10), ("b", "+1 Life per kill", (.3, .3), 0), ("c", "+(5-9) to maximum Mana", (.1, .2), 4))]

    def text(self, briefly=False, **more):
        orb = lambda n: [{"name": n, "amount": 2, "least": 0}]  # noqa: E731
        odds = {"helps": (.19, .29), "worse": (0, 0), "beats": (0, .004)}
        steps = [crafts._step("exalt", "open", orb("Exalted Orb"), kinds=["suffix"], mods=self.MODS, odds=odds, omens=[{"name": "Omen of Greater Exaltation", "amount": 1, "does": "two"}, {"name": "Omen of Catalysing Exaltation", "amount": 1, "does": "uses quality"}]),
                 crafts._step("chaos", "loses", orb("Chaos Orb"), kinds=["prefix", "suffix"], mods=self.MODS, odds=odds, loses=[{"n": 0, "text": "+50(35-54) to maximum Mana", "effect": self.MODS[0]["effect"], "value": -5}]),
                 crafts._step("vaal", "ruin", orb("Vaal Orb"))]
        return server.craft_text({"steps": steps, "pending": 0, "pob": {"ok": True}, **more}, briefly).split("\n")

    def test_the_steps_in_words(self):
        self.assertEqual(self.text(), [
            "Crafting with the stash (calculated by the app, effects are for the best tier, chances are estimates of the community from Early Access):",
            "- Exalted Orb (2x) [nothing is lost, only a suffix can come]: helps the build: 19-29%, better than the worn one: under 1%; 2 of 3 possible modifiers help, e.g. "
            "+(5-20) to Intelligence (9%, Mana +10%); +(5-9) to maximum Mana (10-20%, Mana +4%); with Omen of Greater Exaltation (1x): two; with Omen of Catalysing Exaltation (1x): uses up the catalyst quality, and modifiers of its type get more likely",
            "- Chaos Orb (2x) [can get worse]: helps the build: 19-29%, makes it worse: 0%, better than the worn one: under 1%; 2 of 3 possible modifiers help",
            "- Vaal Orb (2x) [can ruin the item]",
            "- A random loss takes one of these, each equally likely: +50 to maximum Mana (Mana +10%)"])

    def test_every_effect_has_words(self):
        """That a modifier changes evading, blocking, projectiles or the cost of a skill was only on the page. The two biggest effects, and what gets worse by it."""
        skill = lambda name, **more: {"name": name, "hit": 0, "speed": 0, "over_time": None, "minion": False, "set": 1, **more}  # noqa: E731
        effect = lambda *skills, other=(), hits=0: {"skills": list(skills), "defence": [{"key": "fire", "before": 1, "after": 2, "percent": hits * 5}], "other": [{"key": k, u: x} for k, u, x in other]}  # noqa: E731
        for e, words in ((None, ""), (effect(skill("A")), ""), (effect(skill("A", projectiles=1, hit=4)), "projectiles +1, damage +4%"), (effect(skill("A", hit=5), skill("B", hit=20)), "damage +5 to +20%"),
                         (effect(other=[("evade", "points", 3), ("block", "points", 2), ("stun", "percent", 40)], hits=1), "chance to evade +3 points, chance to block +2 points"),
                         (effect(skill("A", hit=30, cost=20, life_cost=2)), "damage +30%, mana cost +20%"), (effect(skill("A", cost=-20, area=10)), "mana cost -20%, area +10%"),
                         (effect(other=[("deflect", "points", -4), ("spirit", "percent", -10)], hits=-8), "largest hits survived -8%, chance to deflect -4 points"),
                         (effect(other=[("stun", "percent", 9)]), "Stun Threshold +9%"), (effect(other=[("es", "percent", 12), ("ward", "percent", 3)], hits=2), "largest hits survived +2%, Energy Shield +12%")):
            self.assertEqual(server.effect_words(e), words)
        text = server.pob_text({"variants": [{"slot_label": "Weapon", "pob": {"skills": [skill("A", hit=2, projectiles=1, life_cost=-3)], "defence": [], "not_counted": []}}]})
        self.assertIn("A: damage per hit +2%, life cost -3, projectiles +1", text)

    def test_without_numbers(self):
        """While they are missing nothing is guessed: the most likely modifiers and no effect."""
        for more, why in (({"pending": 3}, "is not known yet"), ({"pob": None}, "is not known"), ({"other_weapon": True}, "is not known")):
            self.assertEqual(self.text(**more)[0], f"Crafting with the stash (calculated by the app, the effect on the build {why}, chances are estimates of the community from Early Access):")
        self.assertIn("3 modifiers are possible, e.g. +1 Life per kill (30%); +(5-9) to maximum Mana (10-20%); +(5-20) to Intelligence (9%)", self.text(pending=3)[1])
        self.assertEqual(self.text(True)[2], "- Chaos Orb (2x) [can get worse]: removes a random modifier and adds a random one")
        self.assertEqual(server.craft_text({"steps": [], "pending": 0}), "")

    def test_chances_are_called_estimates(self):
        """Where there are none, nothing is said about them: with small models, with modifiers nobody has estimated and with steps without luck."""
        said = "estimates of the community from Early Access"
        self.assertIn(said, self.text()[0])
        self.assertNotIn(said, "".join(self.text(True)))
        with mock.patch.object(self.__class__, "MODS", [{**m, "chance": None} for m in self.MODS]):
            self.assertNotIn(said, "".join(self.text()))

    def test_only_a_certain_chance_is_called_100_percent(self):
        shown = {c: server.chance_words(c) for c in ((1, 1), (.9999999999999998, 1), (.996, .996), (.996, 1), (.99, 1), (.5, .996), (.004, .004), (0, 0))}
        self.assertEqual(list(shown.values()), ["100%", "100%", "over 99%", "over 99%", "99-100%", "50-99%", "under 1%", "0%"])

    def test_every_step_has_words(self):
        rules = (ROOT / "_app" / "crafts.py").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r'(?:add|_step|come)\("(\w+)", ', rules)), set(crafts.SAYS))
        for orb in crafts.LEVELS:
            self.assertIn(orb, crafts.RULES)

    def test_what_a_question_contains(self):
        """The chances only where it can be about crafting, because that takes a moment and makes the question longer."""
        server.set_stash("Exalted Orb", 5, "Stackable Currency")
        with mock.patch.object(crafts, "steps", lambda item, has, what_comes=True: [crafts._step("exalt", "open", [{"name": "Exalted Orb", "amount": 5, "least": 0}])]):
            z, title = server.state(), "# What the stash can do for the equipped gear"
            self.assertNotIn(title, server.context(z))
            full = server.context(z, crafting=True)
            self.assertIn(title, full)
            self.assertIn("- Exalted Orb (5x) [nothing is lost]", full)
            self.assertIn("What the currency does", full)
            with mock.patch.object(server.ai, "limit_chars", lambda: 20000):
                self.assertNotIn(title, server.context(z, crafting=True))
        self.assertIn("“Crafting with the stash”", server.SYSTEM_CHECK)
        self.assertIn("estimates of the community", server.SYSTEM_CHECK)


class Weights(unittest.TestCase):
    def test_they_are_read_with_the_modifiers(self):
        mod = lambda name, chance: {"Name": name, "ModGenerationTypeID": "1", "Level": "1", "ModFamilyList": ["Life"], "str": f"+{len(name)} to maximum Life", "DropChance": chance}  # noqa: E731
        mods = [mod("Hale", "1000"), mod("Hale", "1000"), mod("Healthy", 250), mod("Stout One", None), mod("Odd", "a few")]
        r = gamedata.read_page(f"<script>new ModsView({json.dumps({'normal': mods, 'essence': [mod('Essence', '5')]})});</script>")
        self.assertEqual([(e[0], w) for e, w in zip(r["normal"], r["weights"], strict=True)], [("Hale", 1000), ("Healthy", 250), ("Stout One", 0), ("Odd", 0)])

    def test_the_lists_that_only_some_items_have(self):
        """The page of the Grasping Mail also has what the Genesis Tree gives to rings, but no currency brings that."""
        mod = lambda name, *tags: {"Name": name, "ModGenerationTypeID": "1", "Level": "1", "ModFamilyList": ["Life"], "str": f"+{len(name)} to maximum Life", "spawn_no": [*tags, "default"]}  # noqa: E731
        lists = {"normal": [mod("Hale", "ring"), mod("Healthy", "ring", "genesis_tree_caster"), mod("Dooming", "belt", "genesis_tree_caster")], "soul": [mod("Medved's", "soul")], "breach_otherworldly": [mod("Dedicated")]}
        for base, names in (("Grasping Mail", ["Hale", "Healthy"]), ("Amethyst Ring", ["Hale", "Healthy", "Dooming"])):
            r = gamedata.read_page(f"new ModsView({json.dumps({**lists, 'baseitem': {'Code': base}})});")
            self.assertEqual([[e[0] for e in r[k]] for k in ("normal", "soul", "otherworldly", "decay")], [names, ["Medved's"], ["Dedicated"], []])
            self.assertEqual(len(r["weights"]), len(names))

    def test_the_marks_of_staves_and_wands(self):
        fire = {"Name": "Scorching", "ModGenerationTypeID": "1", "Level": "2", "ModFamilyList": ["Levels"], "str": "+1 to Level of all Fire Spell Skills", "spawn_no": ["no_fire_spell_mods", "wand", "default"], "adds_no": ["no_cold_spell_mods", "no_chaos_spell_mods"]}
        life = {"Name": "Hale", "ModGenerationTypeID": "1", "Level": "1", "ModFamilyList": ["Life"], "str": "+9 to maximum Life", "spawn_no": ["wand", "default"], "adds_no": []}
        most = {"Name": "of Hording", "ModGenerationTypeID": "2", "Level": "79", "ModFamilyList": ["Infusion"], "str": "+2 to maximum number of Elemental Infusions", "spawn_no": ["physical_implicit_skill", "wand", "default"], "adds_no": []}
        r = gamedata.read_page(f"<script>new ModsView({json.dumps({'normal': [fire, life, most]})});</script>")
        self.assertEqual(r["marks"], [[["no_fire_spell_mods"], ["no_cold_spell_mods", "no_chaos_spell_mods"]], [], [["physical_implicit_skill"], []]])
        self.assertEqual(gamedata._base_value("x", {"tags": ["no_fire_spell_mods", "onehand", "physical_implicit_skill", "wand"]}).get("marks"), ["no_fire_spell_mods", "physical_implicit_skill"])


if __name__ == "__main__":
    unittest.main()
