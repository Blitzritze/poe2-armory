"""The short answer above a comparison in the loot. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import item_summary  # noqa: E402
import poeitem  # noqa: E402

CHAR = {"level": 40, "act": 3, "base_attributes": {"str": 50, "dex": 50, "int": 50}, "quests": []}
POOL = 1000


def item(cls: str, *mods: str, name: str = "X", needs: str = "Requires: Level 20") -> dict:
    return poeitem.parse(f"Item Class: {cls}\nRarity: Rare\n{name}\nBase\n--------\n{needs}\n--------\nItem Level: 30\n--------\n" + "\n".join(mods) + "\n")


def compared(new: dict, pob: dict | None = None, focus: list = (), char: dict = CHAR, **worn) -> dict:
    c = poeitem.compare(new, worn, char)
    for va in c["variants"]:
        if pob:
            va["pob"] = pob
    item_summary.add(c, char["act"], POOL, focus)
    return c


def answer(*args, **kw) -> dict:
    return compared(*args, **kw)["variants"][0]["summary"]


def skill(name: str, hit: float = 0, speed: float = 0, minion: bool = False) -> dict:
    return {"name": name, "hit": hit, "speed": speed, "over_time": None, "minion": minion, "set": 1}


class Summary(unittest.TestCase):
    def test_only_gains_only_losses_and_nothing(self):
        life = item("Boots", "+50 to maximum Life")
        self.assertEqual(answer(life)["tone"], "better")
        self.assertEqual(answer(item("Boots"), boots=life)["tone"], "worse")
        self.assertEqual((answer(life, boots=life)["tone"], answer(life, boots=life)["gains"]), ("none", []))

    def test_only_a_gem_that_could_be_used_before(self):
        char = {**CHAR, "_gems": [{"name": n, "requirements": {"str": need}} for n, need in (("Entangle", 60), ("Attrition", 90), ("Entangle", 80))]}
        strong = item("Boots", "+20 to Strength")
        self.assertEqual(answer(item("Boots", "+50 to maximum Life"), char=char)["tone"], "better")  # none of them can be used, before and after
        v = compared(item("Boots", "+50 to maximum Life"), char=char, boots=strong)["variants"][0]
        self.assertEqual([(b["name"], b["needs"], b["has"]) for b in v["blocked"]], [("Entangle", 60, 50)])
        self.assertEqual((v["summary"]["tone"], len(v["warnings"])), ("blocked", 1))

    def test_the_heaviest_comes_first(self):
        s = answer(item("Boots", "+100 to maximum Life", "+5 to Dexterity"), boots=item("Boots", "+20% to Fire Resistance", "+3 to Intelligence"))
        self.assertEqual((s["tone"], s["gains"][0]["key"], s["losses"][0]["element"], s["losses"][0]["act"]), ("mixed", "life_eq", "fire", 4))

    def test_the_block_chance_of_a_shield(self):
        """It was not compared at all. The modifiers of the shield are in the number already, so they do not stand there a second time."""
        shield = lambda block, *mods: poeitem.parse(f"Item Class: Shields\nRarity: Rare\nX\nBase\n--------\nBlock chance: {block}% (augmented)\nArmour: 100\n--------\nItem Level: 30\n--------\n" + "\n".join(mods))  # noqa: E731
        low, high = shield(25), shield(31, "24% increased Block chance")
        v = compared(high, offhand=low)["variants"][0]
        self.assertEqual([(d["key"], d["label"], d["before"], d["after"], d["unit"]) for d in v["deltas"]], [("block", "Block chance", 25, 31, "%")])
        self.assertEqual(([x["label"] for x in v["more"]], v["summary"]["tone"], v["summary"]["gains"][0]["key"]), ([], "better", "block"))
        self.assertEqual(answer(low, offhand=high)["tone"], "worse")
        self.assertIn("Block chance: 25 -> 31 (+6%)", poeitem.comparison_text(high, compared(high, offhand=low)))

    def test_the_reload_time_of_a_crossbow(self):
        """The shorter one is better. Another weapon has none, and that is no loss and no gain."""
        weapon = lambda cls, reload, *mods: poeitem.parse(f"Item Class: {cls}\nRarity: Rare\nX\nBase\n--------\nPhysical Damage: 10-20\nCritical Hit Chance: 5.00%\nAttacks per Second: 1.60\n"  # noqa: E731
                                                          + (f"Reload Time: {reload} (augmented)\n" if reload else "") + "--------\nItem Level: 30\n--------\n" + "\n".join(mods))
        slow, fast, bow = weapon("Crossbows", "0.80"), weapon("Crossbows", "0,65"), weapon("Bows", "")
        v = compared(fast, focus=["attacks"], weapon=slow)["variants"][0]
        self.assertEqual([(d["key"], d["before"], d["after"], d["unit"], d["lower_is_better"]) for d in v["deltas"]], [("reload", .8, .65, " s", True)])
        self.assertEqual((v["summary"]["tone"], answer(slow, focus=["attacks"], weapon=fast)["tone"]), ("better", "worse"))
        self.assertEqual([x["label"] for x in compared(weapon("Crossbows", "0.65", "23% increased Reload speed"), weapon=slow)["variants"][0]["more"]], ["x% increased Reload speed (local to the weapon)"])
        self.assertIn("Reload time: 0.8 -> 0.65 (-0.15 s) (lower is better)", poeitem.comparison_text(fast, compared(fast, weapon=slow)))
        for new, old in ((slow, bow), (bow, slow)):
            self.assertEqual(compared(new, weapon=old)["variants"][0]["deltas"], [])

    def test_nothing_comes_after_the_endgame(self):
        """The penalty to the resistances rises with every act and ends with -60% in the endgame. There is no “Act 8” that takes another 10%."""
        for act, more, acts in ((7, 0, [7]), (6, -10, [6, 7])):
            char = {**CHAR, "act": act, "other_resi": {"fire": 132 + more, "cold": 140 + more}}
            v = compared(item("Boots"), char=char, boots=item("Boots", "+13% to Fire Resistance"))["variants"][0]
            self.assertEqual([r["act"] for r in v["resi"]], acts)
            self.assertEqual([(r["element"], r["before"], r["after"]) for r in v["resi"] if r["act"] == act], [("fire", 75, 72)])
        end = poeitem.calculate({}, {**CHAR, "act": 7, "other_resi": {"cold": 140}})
        self.assertEqual((end["resi"], end["resi"]["cold"]), (end["resi_next"], {"value": 75, "uncapped": 80, "max": 75}))

    def test_runic_ward_weighs_like_energy_shield(self):
        """Path of Building 2 adds both to what a hit has to get through."""
        s = answer(item("Rings", "+100 to maximum Runic Ward"), ring1=item("Rings", "+30 to maximum Energy Shield"), ring2=item("Rings"))
        self.assertEqual((s["tone"], s["gains"][0]["key"], s["gains"][0]["label"], s["losses"][0]["key"]), ("mixed", "ward", "Runic Ward", "es"))
        self.assertEqual(answer(item("Rings", "+200 to maximum Runic Ward"), ring1=item("Rings", "+30 to maximum Energy Shield"), ring2=item("Rings"))["tone"], "mostly_better")

    def test_one_sided(self):
        old = item("Boots", "+90 to maximum Life", "+30% to Cold Resistance")
        self.assertEqual(answer(item("Boots", "+10 to Dexterity"), boots=old)["tone"], "mostly_worse")
        self.assertEqual(answer(old, boots=item("Boots", "+10 to Dexterity"))["tone"], "mostly_better")

    def test_lines_the_app_cannot_weigh_are_no_clear_answer(self):
        s = answer(item("Boots", "+50 to maximum Life"), boots=item("Boots", "15% increased Rarity of Items found"))
        self.assertEqual(s["tone"], "mostly_better", "the lost line could be worth something")

    def test_an_empty_slot(self):
        """Nothing is lost there. A magic flask was only “Mostly better” because of its own line, and so was every ring with a line the app does not weigh."""
        flask = lambda *mods: poeitem.parse("Item Class: Life Flasks\nRarity: Magic\nX\nBase\n--------\nRecovers 260 Life over 4 Seconds\nConsumes 10 of 75 Charges\n--------\nRequires: Level 20\n"  # noqa: E731
                                            "--------\nItem Level: 30\n--------\n" + "".join(f'{{ Prefix Modifier "Y" (Tier: 1) }}\n{z}\n' for z in mods) + "--------\nRight click to drink. Can only hold charges while in belt.\n")
        gain, drawback = "Gains 0.2 Charges per Second", "25% reduced Amount Recovered"
        extra = "30% increased Charges gained"
        self.assertEqual([answer(flask(*mods))["tone"] for mods in ((), (gain,), (extra,), (extra, drawback), (drawback,))], ["better", "better", "better", "mostly_better", "mostly_better"])
        self.assertEqual([answer(flask(*new), flask1=flask(*old))["tone"] for new, old in (((gain, drawback), ()), ((gain, extra), ()), ((gain,), (extra,)))], ["mostly_better"] * 3, "a slot with a flask in it")
        self.assertEqual([compared(flask(gain, drawback), flask1=flask(*old))["variants"][0]["drawback"] for old in ((), (drawback,))], [True, False], "the old one has it as well")
        ring = lambda *mods: answer(item("Rings", "+50 to maximum Life", *mods))["tone"]  # noqa: E731
        for line in ("15% increased Rarity of Items found", "Gain 5 Life per Enemy killed", "12% of Damage taken Recouped as Life", "8% increased Mana Cost Efficiency", "Attacks have 10% chance to cause Bleeding"):
            self.assertEqual(ring(line), "better", line)
        for line in ("10% increased Damage taken", "20% reduced Rarity of Items found", "12% increased Mana Cost of Skills", "Blood Magic", "You have no Mana Regeneration", "10% increased effect of Curses on you"):
            self.assertEqual(ring("15% increased Rarity of Items found", line), "mostly_better", line)

    def test_the_requirements_stand_there_once(self):
        """“Requires” has the lower number already. What it does for other things you wear is something else."""
        more = lambda *mods: [x["label"] for x in compared(item("Boots", *mods))["variants"][0]["more"]]  # noqa: E731
        self.assertEqual((more("20% reduced Attribute Requirements"), more("Has no Attribute Requirements")), ([], []))
        self.assertEqual(more("Equipment and Skill Gems have 10% reduced Attribute Requirements"), ["Equipment and Skill Gems have x% increased Attribute Requirements"])

    def test_only_a_value_is_left_open(self):
        """“… against Enemies further than xm” said nothing, and with two such items the metres were added up as well."""
        lines = {"Projectiles deal 25% increased Damage with Hits against Enemies further than 6m": ("Projectiles deal x% increased Damage with Hits against Enemies further than 6m", [25]),
                 "Projectiles deal 25% reduced Damage with Hits against Enemies within 2m": ("Projectiles deal x% increased Damage with Hits against Enemies within 2m", [-25]),
                 "1% increased Movement Speed per 15 Spirit, up to a maximum of 40%": ("x% increased Movement Speed per 15 Spirit, up to a maximum of 40%", [1]),
                 "45% increased Cold Damage if you've collected a Cold Infusion in the past 8 seconds": ("x% increased Cold Damage if you've collected a Cold Infusion in the past 8 seconds", [45]),
                 "20% chance to gain Onslaught for 3 seconds when you kill an enemy": ("x% chance to gain Onslaught for 3 seconds when you kill an enemy", [20]),
                 "Recover 5% of Maximum Mana when you expend at least 10 Combo": ("Recover x% of Maximum Mana when you expend at least 10 Combo", [5]),
                 "Gain 1 Endurance Charge on reaching Low Life, only once every 2 seconds": ("Gain x Endurance Charge on reaching Low Life, only once every 2 seconds", [1]),
                 "Adds 13 to 27 Chaos damage to Attacks": ("Adds x to x Chaos damage to Attacks", [13, 27]), "+2 metres to Melee Strike Range": ("x metres to Melee Strike Range", [2])}
        for line, (label, value) in lines.items():
            self.assertEqual([(x["label"], x["after"]) for x in compared(item("Rings", line))["variants"][0]["more"]], [(label, value)], line)
        line = next(iter(lines))
        both = compared(item("Rings", line), ring1=item("Rings", line), ring2=item("Rings"))["variants"][1]["more"]
        self.assertEqual([(x["before"], x["after"]) for x in both], [([25], [50])])

    def test_a_tiny_change_is_left_to_the_list_of_all_numbers(self):
        s = answer(item("Boots", "+100 to maximum Life", "+4 to maximum Energy Shield"))
        self.assertEqual([p["key"] for p in s["gains"]], ["life_eq"])

    def test_what_cannot_be_worn(self):
        c = compared(item("Boots", "+90 to maximum Life", needs="Requires: Level 60"))
        b = c["variants"][0]["summary"]["blocked"]
        self.assertEqual((c["variants"][0]["summary"]["tone"], b["own"], b["attr"], b["needs"], b["has"]), ("blocked", True, "level", 60, 40))
        self.assertIn(b["text"], c["variants"][0]["warnings"], "the page does not show it twice")

    def test_what_could_no_longer_be_worn(self):
        needs = item("Helmets", name="Cap", needs="Requires: Level 20, 60 Int")
        b = answer(item("Gloves"), helmet=needs, gloves=item("Gloves", "+15 to Intelligence"))["blocked"]
        self.assertEqual((b["own"], b["name"], b["attr"], b["needs"], b["has"]), (False, "Cap", "int", 60, 50))

    def test_a_resistance_above_the_limit_is_not_mentioned(self):
        worn = {"gloves": item("Gloves", "+90% to Fire Resistance"), "helmet": item("Helmets", "+90% to Fire Resistance"), "boots": item("Boots", "+10% to Fire Resistance")}
        self.assertEqual(answer(item("Boots"), **worn)["tone"], "none")

    def test_damage_of_path_of_building(self):
        new = item("Rings", "10% increased Cast Speed")
        s = answer(new, {"skills": [skill("A", -1, 6), skill("B", 0, 2), skill("Pets", 50, 0, True)], "defence": []})
        self.assertEqual([(p["kind"], p.get("low"), p.get("high")) for p in s["gains"]], [("damage", 2, 5)], "with the speed in it, without the minions")
        s = answer(new, {"skills": [skill("A", 8), skill("B", -5)], "defence": []})
        self.assertEqual(([(p["name"], p["low"]) for p in s["gains"]], [(p["name"], p["low"]) for p in s["losses"]]), ([("A", 8)], [("B", -5)]), "both are named")
        self.assertEqual(answer(new, {"skills": [skill("Pets", 50, 0, True)], "defence": []})["gains"][0]["low"], 50, "somebody with minions only")
        self.assertEqual(answer(new, {"pending": True})["gains"][0]["key"], "cast_speed", "until the numbers are there")

    def test_a_skill_that_needs_another_weapon(self):
        s = answer(item("Wands", "80% increased Spell Damage"), {"skills": [{"name": "Slam", "works": False, "minion": False, "set": 1}], "defence": []})
        self.assertEqual((s["losses"][0]["kind"], s["losses"][0]["name"]), ("skill", "Slam"))

    def test_largest_physical_hit(self):
        s = answer(item("Boots", "+50 to maximum Life"), {"skills": [], "defence": [{"key": "physical", "before": 1000, "after": 1100, "percent": 10.0}]})
        self.assertIn(("physical", 10), [(p["kind"], p.get("percent")) for p in s["gains"]])

    def test_only_what_the_build_uses(self):
        tone = lambda new, *focus: answer(new, focus=list(focus))["tone"]  # noqa: E731
        ring = item("Rings", "20% increased Cast Speed")
        self.assertEqual((tone(ring, "attacks"), tone(ring, "spells"), tone(ring)), ("none", "better", "better"))
        staff = poeitem.parse("Item Class: Quarterstaves\nRarity: Rare\nX\nWrapped Quarterstaff\n--------\nPhysical Damage: 10-20\nCritical Hit Chance: 10.00%\nAttacks per Second: 1.40\n--------\nItem Level: 30\n")
        self.assertEqual((tone(staff, "attacks"), tone(staff, "spells"), tone(staff)), ("better", "none", "better"))
        self.assertEqual((tone(staff, "minions"), tone(staff, "minions", "attacks"), tone(staff, "minions", "totems")), ("none", "better", "better"), "minions do not hit with the weapon")
        extra = item("Quarterstaves", "Gain 33% of Damage as Extra Physical Damage")  # of all damage, also of attacks
        self.assertEqual((tone(extra, "attacks"), tone(extra, "spells"), tone(extra)), ("better",) * 3)
        self.assertEqual((tone(extra, "minions"), tone(extra, "minions", "attacks"), tone(extra, "minions", "totems")), ("none", "better", "better"), "minions do not get the extra damage of the character")
        self.assertEqual(answer(extra, {"skills": [skill("Slam", hit=20)], "defence": []})["gains"][0]["kind"], "damage")
        self.assertEqual(len(answer(extra, {"skills": [skill("Slam", hit=20)], "defence": []})["gains"]), 1, "it is part of the calculated damage")

    def test_the_best_ring_and_never_one_that_cannot_be_worn(self):
        good, bad = item("Rings", "+80 to maximum Life", name="Good"), item("Rings", "+3 to Dexterity", name="Bad")
        self.assertEqual(compared(item("Rings", "+60 to maximum Life"), ring1=good, ring2=bad)["best"], "ring2")
        helmet = item("Helmets", needs="Requires: Level 20, 53 Dex")
        self.assertEqual(compared(item("Rings", "+60 to maximum Life"), ring1=good, ring2=bad, helmet=helmet)["best"], "ring1", "the helmet needs the other one")

    def test_another_kind_of_charm(self):
        charm = lambda base, effect: poeitem.parse(f"Item Class: Charms\nRarity: Normal\n{base}\n--------\nLasts 3 Seconds\nConsumes 20 of 40 Charges on use\n{effect}\n--------\nRequires: Level 5\n--------\nItem Level: 30\n")  # noqa: E731
        s = answer(charm("Topaz Charm", "+25% to Lightning Resistance"), charm1=charm("Antidote Charm", "Grants Immunity to Poison"))
        self.assertEqual((s["tone"], s["effect"], s["effect_before"]), ("effect", "+25% to Lightning Resistance", "Grants Immunity to Poison"))

    def test_a_flask_for_an_empty_slot(self):
        """Its duration and its charges cost nothing if there was no flask before."""
        flask = lambda recovers, more="": poeitem.parse(f"Item Class: Life Flasks\nRarity: Normal\nColossal Life Flask\n--------\n{recovers}\nConsumes 10 of 75 Charges on use\n--------\nItem Level: 30\n{more}")  # noqa: E731
        s = answer(flask("Recovers 450 Life over 4 Seconds"))
        self.assertEqual((s["tone"], s["losses"], [p["key"] for p in s["gains"]]), ("better", [], ["quantity", "per_s", "uses", "max"]))
        charm = poeitem.parse("Item Class: Charms\nRarity: Normal\nRuby Charm\n--------\nLasts 4 Seconds\nConsumes 20 of 40 Charges on use\n+25% to Fire Resistance\n--------\nItem Level: 30\n")
        self.assertEqual((answer(charm)["tone"], answer(charm)["losses"]), ("better", []))
        slow, fast = flask("Recovers 450 Life over 4 Seconds"), flask("Recovers 450 Life over 2 Seconds")
        self.assertEqual([p["key"] for p in answer(slow, flask1=fast)["losses"]], ["per_s", "duration"], "with one it counts")

    def test_a_flask_that_works_at_once(self):
        """It has no duration, but how much it recovers still counts: “Seething” halves it."""
        flask = lambda name, *lines: poeitem.parse(f"Item Class: Life Flasks\nRarity: Magic\n{name}Colossal Life Flask\n--------\n{lines[0]}\nConsumes 10 of 75 Charges on use\n--------\nItem Level: 60\n--------\n" + "\n".join(lines[1:]))  # noqa: E731,E501
        normal, seething = flask("", "Recovers 920 Life over 3 Seconds"), flask("Seething ", "Recovers 460 (augmented) Life instantly", "50% reduced Amount Recovered", "Instant Recovery")
        for new, old, more, less in ((seething, normal, "instant", "quantity"), (normal, seething, "quantity", "instant")):
            s = answer(new, flask1=old)
            self.assertEqual((s["tone"], [p["key"] for p in s["gains"]], [p["key"] for p in s["losses"]]), ("mixed", [more], [less]))
        both = poeitem.flask_values(flask("Bubbling ", "Recovers 644 Life over 3 Seconds\nRecovers 276 Life instantly", "30% of Recovery applied Instantly"))
        self.assertEqual((both["quantity"], both["duration"], both["instant"]), (920, 3, 30))

    def test_what_the_app_cannot_read_is_no_zero(self):
        flask = lambda recovers: poeitem.parse(f"Item Class: Life Flasks\nRarity: Normal\nColossal Life Flask\n--------\n{recovers}\nConsumes 10 of 75 Charges on use\n--------\nItem Level: 30\n")  # noqa: E731
        known, unknown = flask("Recovers 450 Life over 4 Seconds"), flask("Recovers 450 Life in a way nobody has seen yet")
        self.assertEqual((compared(unknown, flask1=known)["variants"][0]["deltas"], compared(known, flask1=unknown)["variants"][0]["deltas"]), ([], []))

    def test_nothing_to_compare(self):
        for c in (None, {"category": "other", "notes": [], "variants": []}):
            item_summary.add(c, 3, POOL)


if __name__ == "__main__":
    unittest.main()
