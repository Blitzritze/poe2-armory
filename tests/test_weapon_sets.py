"""Two weapons, weapon sets and what goes into which hand. Run: python -m unittest discover tests"""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import ai  # noqa: E402
import game_language  # noqa: E402
import item_card  # noqa: E402
import item_summary  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402

CHAR = {"level": 40, "act": 3, "base_attributes": {"str": 50, "dex": 50, "int": 50}, "quests": []}


def item(cls: str, name: str = "X", damage: str = "10-20", needs: str = "Level 20", mod: str = "+10 to maximum Life", base: str = "Base") -> dict:
    values = f"Physical Damage: {damage}\nCritical Hit Chance: 5.00%\nAttacks per Second: 1.00\n" if poeitem.slot_type(cls) == "weapon" and cls not in ("Staves", "Wands", "Sceptres") else ""
    return poeitem.parse(f"Item Class: {cls}\nRarity: Rare\n{name}\n{base}\n--------\n{values}--------\nRequires: {needs}\n--------\nItem Level: 30\n--------\n{mod}\n")


SWORD, BOW, MACE2 = "One Hand Swords", "Bows", "Two Hand Maces"


class Sets(unittest.TestCase):
    def where(self, new: dict, names=(), **equip) -> tuple[list[str], list[str]]:
        with mock.patch.object(poeitem, "allocated", lambda: set(names)):
            v = poeitem.compare(new, equip, CHAR)
        self.also = [x["slot"] for x in v["variants"] if x.get("also")]
        return [x["slot"] for x in v["variants"] if not x.get("also")], v["other_slots"]

    def test_one_weapon_as_before(self):
        self.assertEqual(self.where(item("Staves"), weapon=item("Staves")), (["weapon"], ["weapon2"]))
        self.assertEqual(self.where(item("Targes"), weapon=item("Maces", "M"), offhand=item("Targes"))[0], ["offhand"])

    def test_two_weapons_at_once(self):
        self.assertEqual(self.where(item(SWORD), weapon=item(SWORD), offhand=item(SWORD))[0], ["weapon", "offhand"])
        self.assertEqual(self.where(item(SWORD), weapon=item(SWORD))[0], ["weapon", "offhand"])  # the other hand is empty
        self.assertEqual(self.where(item(SWORD), weapon=item(SWORD), offhand=item("Targes"))[0], ["weapon"])
        self.assertEqual(self.where(item("Daggers"), weapon=item(SWORD))[0], ["weapon", "offhand"], "they can be different ones")
        self.assertEqual(self.where(item("Flails"), weapon=item("Spears"))[0], ["weapon", "offhand"])
        self.assertEqual(self.where(item("Spears"), weapon=item("Spears"))[0], ["weapon"])  # these only go into the main hand
        self.assertEqual(self.where(item(SWORD), weapon=item("Wands"))[0], ["weapon"])
        self.assertEqual(self.where(item(SWORD), weapon=item(MACE2))[0], ["weapon"])
        self.assertEqual(self.where(item(SWORD), ["Giant's Blood"], weapon=item(MACE2))[0], ["weapon", "offhand"])

    def test_passives_that_allow_something_next_to_a_two_handed_weapon(self):
        """The app said “Not possible”, although the passive allows exactly this."""
        for name, main, off in (("Arcane Archery", BOW, "Wands"), ("Lord of the Wilds", "Talismans", "Sceptres"), ("Instruments of Power", "Staves", "Foci")):
            for have in (True, False):
                with self.subTest(name, have=have), mock.patch.object(poeitem, "allocated", lambda: {name} if have else set()):
                    worn, new = {"weapon": item(main)}, item(off)
                    self.assertEqual(poeitem.hands(new, worn), ["offhand"] if have else [] if off == "Foci" else ["weapon"])
                    self.assertEqual(bool(poeitem.no_place(new, worn, 1, "offhand")), off == "Foci" and not have)
                    kept = poeitem.with_item({"weapon": item("Wands"), "offhand": new}, "weapon", item(main))["offhand"]
                    self.assertEqual(kept is new, have, "it stays in the other hand")
        with mock.patch.object(poeitem, "allocated", lambda: {"Lord of the Wilds", "Arcane Archery"}):
            self.assertEqual(poeitem.hands({**item("Sceptres"), "rarity": "Unique"}, {"weapon": item("Talismans")}), ["weapon"], "only one that is not unique")
            self.assertEqual(poeitem.hands(item("Quivers"), {"weapon": item(BOW)}), ["offhand"], "and a quiver as before")

    def test_sceptres_go_into_either_hand_but_not_into_both(self):
        self.assertEqual(self.where(item("Sceptres"), weapon=item("Wands"), offhand=item("Sceptres"))[0], ["offhand"])
        self.assertEqual(self.where(item("Sceptres"), weapon=item("Sceptres"))[0], ["weapon"])

    def test_a_weapon_belongs_to_the_set_with_the_same_kind(self):
        worn = {"weapon": item(SWORD), "offhand": item(SWORD), "weapon2": item(BOW), "offhand2": item("Quivers")}
        self.assertEqual(self.where(item(BOW), **worn)[0], ["weapon2"])
        self.assertEqual(self.where(item("Quivers"), **worn)[0], ["offhand2"])
        self.assertEqual(self.where(item("Wands"), **worn)[0], ["weapon", "weapon2"])  # fits none, so you see both

    def test_it_is_also_compared_with_everything_else_it_could_replace(self):
        worn = {"weapon": item("Wands"), "offhand": item("Foci"), "weapon2": item("Wands"), "offhand2": item("Targes")}
        self.assertEqual(self.where(item("Targes"), **worn), (["offhand2"], []))
        self.assertEqual(self.also, ["offhand"])  # the focus of the other set
        self.assertEqual(self.where(item("Foci"), **worn)[0], ["offhand"])
        self.assertEqual(self.also, ["offhand2"])
        self.where(item(SWORD), weapon=item(SWORD), offhand=item("Targes"))
        self.assertEqual(self.also, ["offhand"])  # a second sword instead of the shield
        self.where(item("Sceptres"), weapon=item("Wands"), offhand=item("Foci"))
        self.assertEqual(self.also, ["offhand"])
        self.where(item("Sceptres"), weapon=item("Wands"), offhand=item("Sceptres"))
        self.assertEqual(self.also, [])  # not a sceptre in both hands
        self.where(item("Wands"), weapon=item("Wands"), offhand=item("Foci"), weapon2=item("Staves"))
        self.assertEqual(self.also, ["weapon2"])
        self.where(item("Targes"), weapon=item("Staves"), weapon2=item("Wands"), offhand2=item("Targes"))
        self.assertEqual(self.also, [])  # nothing fits next to a staff

    def test_a_set_that_only_the_guide_names(self):
        """Set 1 with two maces, set 2 with a mace and a shield, and the second set has not been recorded yet."""
        worn, plan = {"weapon": item("One Hand Maces", "A"), "offhand": item("One Hand Maces", "B")}, {**CHAR, "_guide_sets": [2]}
        slots = lambda new, char: [(x["slot"], x["old_name"], bool(x.get("also"))) for x in poeitem.compare(new, worn, char)["variants"]]  # noqa: E731
        self.assertEqual(slots(item("Targes"), CHAR), [("offhand", "B", False)])
        self.assertEqual(slots(item("Targes"), plan), [("offhand", "B", False), ("offhand2", None, False)])
        self.assertEqual(slots(item("One Hand Maces"), plan), [("weapon", "A", False), ("offhand", "B", False), ("weapon2", None, True)])

    def test_which_sets_the_guide_wants(self):
        gear = {"acts": {"3": {"slots": [{"slot": "Weapon", "item": "Mace"}, {"slot": "Offhand (set 2)", "item": "Shield", "levels": [25, 100]}]}}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "C", server.Paths(Path(d))):
            server.write_json(server.C.character, {"level": 40, "act": 3})
            self.assertEqual(server.guide_sets({"level": 40, "act": 3}), [])  # no guide
            server.write_json(server.C.guide_gear, gear)
            self.assertEqual(server.guide_sets({"level": 40, "act": 3}), [2])
            self.assertEqual(server.guide_sets({"level": 20, "act": 3}), [])  # only later
            server.write_json(server.C.guide_gear, {"acts": "broken"})
            self.assertEqual(server.guide_sets({"level": 40, "act": 3}), [])

    def test_weapons_that_are_not_for_the_build_only_show_their_own_place(self):
        worn = {"weapon": item("Wands"), "offhand": item("Foci"), "weapon2": item("Staves")}
        v = poeitem.compare(item(SWORD), worn, {**CHAR, "relevant_weapons": ["Wands", "Staves"]})
        self.assertFalse([x for x in v["variants"] if x.get("also")])

    def test_no_shield_next_to_a_two_handed_weapon(self):
        """The game does not allow it, and Path of Building 2 has no numbers for it."""
        staff, wand, bow = item("Staves"), item("Wands"), item(BOW)
        for new, worn, impossible in (("Targes", staff, True), ("Foci", staff, True), ("Quivers", staff, True), ("Targes", bow, True), ("Quivers", bow, False), ("Targes", wand, False), ("Targes", None, False)):
            worn = {"weapon": worn} if worn else {}
            v = poeitem.compare(item(new), worn, CHAR)
            with self.subTest(new, **worn):
                self.assertEqual([bool(x.get("impossible")) for x in v["variants"]], [impossible])
                self.assertEqual(bool(poeitem.no_place(item(new), worn, 1, "offhand")), impossible)
                self.assertEqual("Equip" in ai.allowed_verdicts(poeitem.comparison_text(item(new), v)), not impossible, "neither does the AI")
                said = [*v["notes"], *(w for x in v["variants"] for w in x["warnings"])]
                self.assertEqual(sum("two-handed" in w or "with a bow" in w for w in said), int(impossible or new == "Quivers"), "it is said once")
        self.assertEqual(poeitem.compare(item("Targes"), {"weapon": staff}, CHAR)["other_slots"], ["offhand2"], "in the other weapon set it is possible")
        for cl in ("Staves", "Quarterstaves", "Bows", "Crossbows", "Talismans", "Traps", MACE2, "Two Hand Swords", "Two Hand Axes"):  # every class of the game that needs both hands
            self.assertTrue(poeitem.no_place(item("Targes"), {"weapon": item(cl)}, 1, "offhand"), cl)
            self.assertIsNone(poeitem.with_item({"weapon": wand, "offhand": item("Targes")}, "weapon", item(cl))["offhand"], cl)
        self.assertEqual(poeitem.no_place(staff, {"weapon": wand}, 1, "weapon"), "")
        together = poeitem.pairs(item("Targes"), {"weapon": staff}, CHAR, [(wand, "kept item")])
        self.assertIn("Equip", ai.allowed_verdicts(poeitem.comparison_text(item("Targes"), poeitem.compare(item("Targes"), {"weapon": staff}, CHAR), together)), "with a wand it is possible")
        page = (Path(poeitem.__file__).parent / "static/app.js").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"'([^']+)'", re.search(r"const TWO_HANDED = \[(.*?)\]", page)[1])), poeitem.TWO_HANDED, "the page shows the weapon in both hands")
        self.assertEqual(page.count("va.impossible") + page.count("best.impossible"), 3, "no button in the loot and at the kept items")

    def test_a_pair_instead_of_a_two_handed_weapon(self):
        char, staff = {**CHAR, "relevant_weapons": ["Staves", "Wands"]}, {"weapon": item("Staves", "Old Staff", mod="+30% to Fire Resistance")}
        wand, shield = item("Wands", "New Wand", mod="+10% to Fire Resistance"), item("Crest Shields", "Kept Shield", mod="+50 to maximum Life")
        for a, b in ((wand, shield), (shield, wand)):
            p = poeitem.pairs(a, staff, char, [(b, "kept item"), (item("Helmets"), "kept item"), (item(SWORD), "kept item"), (item("Staves"), "kept item")])
            self.assertEqual([(x["with"], x["slot_label"], x["old_name"]) for x in p], [(b["name"], "Weapon", "Old Staff")])
            self.assertEqual({d["key"]: d["delta"] for d in p[0]["deltas"]}["life_eq"], 50)
            self.assertEqual([(r["uncapped_after"] - r["uncapped_before"]) for r in p[0]["resi"]], [-20, -20])
        self.assertEqual(poeitem.pairs(shield, staff, char, []), [])
        self.assertIsNone(poeitem.pairs(item("Quivers"), staff, char, []))
        self.assertIsNone(poeitem.pairs(item("Rings"), staff, char, []))
        self.assertIsNone(poeitem.pairs(shield, {"weapon": wand}, char, []))  # no two-handed weapon, nothing to say
        two = poeitem.pairs(shield, {"weapon": wand, "weapon2": staff["weapon"]}, char, [(wand, "kept item")])
        self.assertEqual([x["slot_label"] for x in two], ["Weapon (set 2)"])

    def test_the_ai_gets_all_of_it(self):
        worn, shield = {"weapon": item("Staves", "Old Staff"), "weapon2": item("Wands", "W"), "offhand2": item("Foci", "Old Focus")}, item("Crest Shields", "New Shield")
        t = poeitem.comparison_text(shield, poeitem.compare(shield, worn, CHAR), poeitem.pairs(shield, worn, CHAR, [(item("Wands", "Kept Wand"), "kept item")]))
        self.assertIn("Instead of Offhand (set 2) (Old Focus):", t)
        self.assertIn("As a pair with “Kept Wand” (kept item) instead of Weapon (Old Staff), both have to be equipped:", t)
        self.assertIsNone(poeitem.pairs(shield, worn, CHAR, []))  # it fits into set 2
        alone = {"weapon": worn["weapon"]}
        self.assertIn("no partner", poeitem.comparison_text(shield, poeitem.compare(shield, alone, CHAR), poeitem.pairs(shield, alone, CHAR, [])))
        self.assertNotIn("pair", poeitem.comparison_text(shield, poeitem.compare(shield, worn, CHAR)))

    def test_a_pair_without_a_trap_may_be_equipped(self):
        block = "## Item 1: X\nInstead of Offhand (empty):\n  WARNING: Requires 90 Str, you would only have 50.\n"
        self.assertNotIn("Equip", ai.allowed_verdicts(block))
        self.assertIn("Equip", ai.allowed_verdicts(block + "As a pair with “Y” (kept item) instead of Weapon (Z), both have to be equipped:\n  Mana: 1 -> 2 (+1)\n"))

    def test_every_kind_of_shield(self):
        for cls in ("Tower Shields", "Crest Shields", "Targes", "Bucklers"):
            self.assertEqual(poeitem.slot_type(cls), "offhand", cls)
            v = poeitem.compare(item(cls, mod="+40 to maximum Life"), {"weapon": item(SWORD), "offhand": item("Bucklers")}, CHAR)
            self.assertEqual((v["category"], v["variants"][0]["slot"], v["variants"][0]["deltas"][0]["delta"]), ("gear", "offhand", 30), cls)
        worn = {"weapon": item("Wands"), "offhand": item("Foci"), "weapon2": item(SWORD), "offhand2": item("Tower Shields")}
        self.assertEqual(self.where(item("Targes"), **worn)[0], ["offhand2"])  # a shield belongs to the set with a shield, whatever its kind

    def test_every_item_class_of_the_game_has_its_place(self):
        """What the game data calls a class, without jewels. A new class after a patch shows up here."""
        for cls in game_language.CLASS_OF_KIND.values():
            if cls not in ("Skill Gems", "Support Gems", "Stackable Currency", "Augment", "Omen", "Waystones", "Jewels"):
                self.assertNotEqual(poeitem.slot_type(cls), "other", cls)

    def test_passives_that_change_the_rules(self):
        worn = {"weapon": item(MACE2), "offhand": item(MACE2)}
        self.assertEqual(self.where(item(MACE2), **worn)[0], ["weapon"])
        self.assertEqual(self.where(item(MACE2), ["Giant's Blood"], **worn)[0], ["weapon", "offhand"])
        self.assertIn("weapon3", self.where(item(BOW), ["Manifold Master"], **worn)[1])
        self.assertNotIn("weapon3", self.where(item(BOW), **worn)[1])
        with mock.patch.object(poeitem, "allocated", lambda: {"Giant's Blood"}):
            r = {x["attr"]: x["needs"] for x in poeitem.calculate({"weapon": item(MACE2, needs="Level 20, 30 Str")}, CHAR)["requirements"]}
        self.assertEqual(r, {"level": 20, "str": 90})

    def test_life_from_strength_is_named_as_it_counts(self):
        """With Giant's Blood 10 Strength give 10 Life, and next to it stood “incl. 2× Str”. In a question to the AI as well."""
        for names, label, life in ((set(), "Life (incl. 2× Str)", 20), ({"Giant's Blood"}, "Life (incl. 1× Str)", 10)):
            with mock.patch.object(poeitem, "allocated", lambda: names):  # noqa: B023 - used right away
                d = poeitem.compare(item("Gloves", mod="+10 to Strength"), {}, CHAR)["variants"][0]["deltas"][0]
            self.assertEqual((d["key"], d["label"], d["delta"]), ("life_eq", label, life))

    def test_passives_that_lift_requirements(self):
        """“Ignore Attribute Requirements to equip Gloves” and “Attribute Requirements of Gems can be satisfied by your highest Attribute”"""
        char = {**CHAR, "base_attributes": {"str": 50, "dex": 90, "int": 50}, "_gems": [{"name": "Entangle", "requirements": {"level": 10, "int": 80}}]}
        gloves = item("Gloves", needs="Level 41, 80 Str")
        missing = lambda *names: self.missing(names, {"gloves": gloves}, char)  # noqa: E731
        self.assertEqual(missing(), {("gloves", "level"), ("gloves", "str"), ("gem", "int")})
        self.assertEqual(missing("Way of the Stonefist"), {("gloves", "level"), ("gem", "int")})
        self.assertEqual(missing("Adaptive Capability"), {("gloves", "level"), ("gloves", "str")})
        with mock.patch.object(poeitem, "allocated", lambda: {"Way of the Stonefist"}):
            self.assertEqual(poeitem.compare(item("Gloves", needs="Level 20, 80 Str"), {}, char)["variants"][0]["warnings"], [])
            self.assertEqual(len(poeitem.compare(item("Boots", needs="Level 20, 80 Str"), {}, char)["variants"][0]["warnings"]), 1)

    def test_gloves_with_the_way_of_the_stonefist(self):
        """The text of worn gloves has the changed modifiers, the one of others the original ones. Every number of the comparison was wrong."""
        worn = {"gloves": item("Gloves", "Worn", mod="+90 to maximum Life", base="Fists of Stone"), "boots": item("Boots", mod="+5 to maximum Life")}
        with mock.patch.object(poeitem, "allocated", lambda: {"Way of the Stonefist"}):
            for new, tone in ((item("Gloves", needs="Level 20, 80 Str"), "unknown"), (item("Gloves", needs="Level 60"), "blocked")):
                v = poeitem.compare(new, worn, CHAR)
                self.assertIn(poeitem.CHANGED_GLOVES, v["notes"])
                va = v["variants"][0]
                self.assertEqual((va["deltas"], va["resi"], va["more"], len(va["warnings"])), ([], [], [], int(tone == "blocked")))
                item_summary.add(v, 3, 1000)
                self.assertEqual((va["summary"]["tone"], va["summary"]["gains"], va["summary"]["losses"]), (tone, [], []))
                self.assertIn(f"Note: {poeitem.CHANGED_GLOVES}", poeitem.comparison_text(new, v))
                self.assertTrue(item_card.content(new, v, 3)["variants"][0]["incomparable"])
                server.pob_for(new, new["text"], v, worn, mock.Mock())
                self.assertNotIn("pob", va, "Path of Building 2 would compare the same two texts")
            self.assertEqual(poeitem.compare(item("Boots"), worn, CHAR)["variants"][0]["deltas"][0]["delta"], 5, "everything else as before")
        self.assertEqual(poeitem.compare(item("Gloves"), worn, CHAR)["notes"], [])

    def missing(self, names, equip: dict, char: dict) -> set:
        with mock.patch.object(poeitem, "allocated", lambda: set(names)):
            return {(x["slot"], x["attr"]) for x in poeitem.calculate(equip, char)["requirements"] if not x["ok"]}

    def test_two_weapons_count_as_their_average(self):
        one, two = item(SWORD, damage="10-20"), item(SWORD, damage="30-40")
        self.assertEqual([poeitem.total({"weapon": a, "offhand": b})["dps"] for a, b in ((one, None), (one, two), (one, item("Targes")))], [15, 25, 15])

    def test_the_comparison_stays_within_the_set(self):
        worn = {"weapon": item(SWORD, mod="+30% to Fire Resistance"), "weapon2": item(BOW, "Old", damage="10-10"), "offhand2": item("Quivers", mod="+20 to maximum Life")}
        v = poeitem.compare(item(BOW, damage="20-20"), worn, CHAR)["variants"][0]
        d = {x["key"]: (x["before"], x["after"]) for x in v["deltas"]}
        self.assertEqual((v["slot_label"], v["old_name"], d.get("dps"), v["resi"]), ("Weapon (set 2)", "Old", (10, 20), []))
        self.assertNotIn("life_eq", d)  # the quiver stays

    def test_requirements_in_the_other_set(self):
        worn = {"weapon": item(SWORD, mod="+20 to Dexterity"), "boots": item("Boots", needs="Level 20, 65 Dex"), "weapon2": item(BOW, needs="Level 20, 80 Dex")}
        x = poeitem.other_sets(worn, CHAR)[0]
        self.assertEqual([(m["slot"], m["needs"], m["has"]) for m in x["missing"]], [("weapon2", 80, 50), ("boots", 65, 50)])
        self.assertEqual(poeitem.other_sets({"weapon": item(SWORD)}, CHAR), [])
        char = {**CHAR, "_gems": [{"name": n, "requirements": {"dex": need}} for n, need in (("Snipe", 60), ("Barrage", 90))]}
        x = poeitem.other_sets({"weapon": item(SWORD, mod="+20 to Dexterity"), "weapon2": item(BOW)}, char)[0]
        self.assertEqual([(m["name"], m["needs"], m["has"]) for m in x["missing"]], [("Snipe", 60, 50)])  # Barrage cannot be used in the first set either


class Setup(unittest.TestCase):
    def record(self, *items: dict, confirmed: bool = False) -> dict:
        equip: dict = {}
        self.addCleanup(server.gear_mode, False)
        server.gear_mode(True, setup=True)
        with mock.patch.object(server, "read_gear", lambda: (equip, {})), mock.patch.object(server, "read_char", lambda: {"setup": {"confirmed": {"gear": confirmed}}}):
            for it in items:
                equip[server.setup_slot(it)] = it
        return {k: v["name"] for k, v in equip.items()}

    def test_every_copied_weapon_finds_its_place(self):
        self.assertEqual(self.record(item(SWORD, "a"), item(SWORD, "b"), item(BOW, "c"), item("Quivers", "d")), {"weapon": "a", "offhand": "b", "weapon2": "c", "offhand2": "d"})
        self.assertEqual(self.record(item("Staves", "a"), item("Wands", "b"), item("Foci", "c")), {"weapon": "a", "weapon2": "b", "offhand2": "c"})
        self.assertEqual(self.record(item(BOW, "a"), item(BOW, "b")), {"weapon": "a", "weapon2": "b"})

    def test_later_a_better_weapon_replaces_the_old_one(self):
        self.assertEqual(self.record(item("Staves", "a"), item("Staves", "b"), confirmed=True), {"weapon": "b"})


class Requirements(unittest.TestCase):
    """What the app says about wearing something."""
    def warnings(self, new: dict, char: dict, *lines: str, **equip) -> tuple[list[str], list[str]]:
        with mock.patch.object(poeitem, "passive_lines", lambda: lines):
            v = poeitem.compare(new, equip, char)
        return v["variants"][0]["warnings"], [b["attr"] for b in v["variants"][0]["blocked"]]

    def test_passives_that_lower_them(self):
        """“You cannot wear it” was wrong with such a passive. No source says whether the text of the item has it already, so the app says what it is about."""
        less, martial = "Equipment and Skill Gems have 4% reduced Attribute Requirements", "Martial Weapons have 20% reduced Attribute Requirements"
        sword, helmet = (item(c, needs="Level 20, 52 Str") for c in (SWORD, "Helmets"))
        self.assertEqual(self.warnings(helmet, CHAR), (["Requires 52 Str, you would only have 50."], ["str"]))
        said = "Requires 52 Str, you would have 50. Something of yours lowers requirements by {}%, so it should fit."
        self.assertEqual(self.warnings(helmet, CHAR, less), ([said.format(4)], []))
        self.assertEqual(self.warnings(helmet, CHAR, martial)[1], ["str"], "a helmet is no weapon")
        self.assertEqual(self.warnings(sword, CHAR, less, martial), ([said.format(24)], []))
        self.assertEqual(self.warnings(item("Helmets", needs="Level 20, 60 Str"), CHAR, less)[1], ["str"], "4% are not enough")
        self.assertEqual(self.warnings(helmet, CHAR, amulet=item("Amulets", mod=less)), ([said.format(4)], []), "also from another item")
        gem = {**CHAR, "_gems": [{"name": "Spark", "requirements": {"int": 52}}]}
        for line, fine in ((less, True), ("Skill Gems have no Attribute Requirements", True), ("Equipment has no Attribute Requirements", False), (martial, False)):
            with mock.patch.object(poeitem, "passive_lines", lambda: (line,)):
                self.assertEqual(poeitem.calculate({}, gem)["requirements"][0]["ok"], fine, line)

    def test_without_the_character_panel(self):
        """Only the attributes of the gear are known then: nearly every item was too heavy, and the AI heard it as a fact."""
        new = {"level": 40, "act": 3, "base_attributes": {}, "quests": [], "_gems": [{"name": "Spark", "requirements": {"int": 52}}]}
        helmet = item("Helmets", needs="Level 20, 52 Str")
        self.assertEqual(self.warnings(helmet, new), ([], []))
        self.assertIn(poeitem.NOT_CHECKED, poeitem.compare(helmet, {}, new)["notes"])
        self.assertNotIn(poeitem.NOT_CHECKED, poeitem.compare(item("Helmets"), {}, new)["notes"], "it only needs a level")
        self.assertNotIn(poeitem.NOT_CHECKED, poeitem.compare(helmet, {}, CHAR)["notes"])
        self.assertEqual(self.warnings(item("Helmets", needs="Level 60, 52 Str"), new)[1], ["level"], "the level is known")
        c = poeitem.calculate({"helmet": helmet}, new)
        self.assertEqual([(r["slot"], r["attr"]) for r in c["requirements"]], [("helmet", "level")])
        z = {"char": new, "calculated": c, "equip": {}}
        with mock.patch.object(server, "focus", lambda: []):
            self.assertIn("Attributes: unknown", server.char_text(z))

    def test_a_higher_maximum_of_a_resistance(self):
        """The app always stopped at 75%."""
        char = {**CHAR, "other_resi": {"fire": 120, "cold": 120, "chaos": 40}}
        resi = lambda *lines, **equip: {e: x["value"] for e, x in poeitem.calculate(equip, char)["resi"].items()} if not lines else self.with_lines(lines, char, equip)  # noqa: E731
        self.assertEqual(resi(), {"fire": 75, "cold": 75, "lightning": -20, "chaos": 40})
        self.assertEqual(resi(ring1=item("Rings", mod="+2% to Maximum Fire Resistance"), amulet=item("Amulets", mod="+1% to all Maximum Elemental Resistances")), {"fire": 78, "cold": 76, "lightning": -20, "chaos": 40})
        self.assertEqual(resi("+1% to all Maximum Elemental Resistances", "+1% to Maximum Cold Resistance"), {"fire": 76, "cold": 77, "lightning": -20, "chaos": 40})
        self.assertEqual(resi("+1% to Maximum Cold Resistance while Shapeshifted", "Minions have +5% to all Maximum Elemental Resistances", "Totems gain +2% to all Maximum Elemental Resistances")["cold"], 75, "not always, or not yours")
        self.assertEqual(resi("+40% to Maximum Fire Resistance")["fire"], 90, "nothing goes above 90%")
        shown = poeitem.compare(item("Rings", mod="+2% to Maximum Fire Resistance"), {}, char)["variants"][0]
        self.assertIn(("fire", 75, 77, 100, 100), [tuple(r[k] for k in ("element", "before", "after", "uncapped_before", "uncapped_after")) for r in shown["resi"] if r["act"] == 3])
        self.assertTrue(any("maximum Fire" in m["label"].replace("Maximum", "maximum") for m in shown["more"]), "it still stands in the list, also for somebody who is not there yet")

    def with_lines(self, lines, char, equip):
        with mock.patch.object(poeitem, "passive_lines", lambda: lines):
            return {e: x["value"] for e, x in poeitem.calculate(equip, char)["resi"].items()}


if __name__ == "__main__":
    unittest.main()
