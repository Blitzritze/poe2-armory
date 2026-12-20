"""Two weapons, weapon sets and what goes into which hand. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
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
        return [x["slot"] for x in v["variants"]], v["other_slots"]

    def test_one_weapon_as_before(self):
        self.assertEqual(self.where(item("Staves"), weapon=item("Staves")), (["weapon"], ["weapon2"]))
        self.assertEqual(self.where(item("Shields"), weapon=item("Maces", "M"), offhand=item("Shields"))[0], ["offhand"])

    def test_two_weapons_of_the_same_kind(self):
        self.assertEqual(self.where(item(SWORD), weapon=item(SWORD), offhand=item(SWORD))[0], ["weapon", "offhand"])
        self.assertEqual(self.where(item(SWORD), weapon=item(SWORD))[0], ["weapon", "offhand"])  # the other hand is empty
        self.assertEqual(self.where(item(SWORD), weapon=item(SWORD), offhand=item("Shields"))[0], ["weapon"])
        self.assertEqual(self.where(item("Daggers"), weapon=item(SWORD))[0], ["weapon"])
        self.assertEqual(self.where(item("Spears"), weapon=item("Spears"))[0], ["weapon"])  # these cannot be used in pairs

    def test_sceptres_go_into_either_hand_but_not_into_both(self):
        self.assertEqual(self.where(item("Sceptres"), weapon=item("Wands"), offhand=item("Sceptres"))[0], ["offhand"])
        self.assertEqual(self.where(item("Sceptres"), weapon=item("Sceptres"))[0], ["weapon"])

    def test_a_weapon_belongs_to_the_set_with_the_same_kind(self):
        worn = {"weapon": item(SWORD), "offhand": item(SWORD), "weapon2": item(BOW), "offhand2": item("Quivers")}
        self.assertEqual(self.where(item(BOW), **worn)[0], ["weapon2"])
        self.assertEqual(self.where(item("Quivers"), **worn)[0], ["offhand2"])
        self.assertEqual(self.where(item("Wands"), **worn)[0], ["weapon", "weapon2"])  # fits none, so you see both

    def test_passives_that_change_the_rules(self):
        worn = {"weapon": item(MACE2), "offhand": item(MACE2)}
        self.assertEqual(self.where(item(MACE2), **worn)[0], ["weapon"])
        self.assertEqual(self.where(item(MACE2), ["Giant's Blood"], **worn)[0], ["weapon", "offhand"])
        self.assertIn("weapon3", self.where(item(BOW), ["Manifold Master"], **worn)[1])
        self.assertNotIn("weapon3", self.where(item(BOW), **worn)[1])
        with mock.patch.object(poeitem, "allocated", lambda: {"Giant's Blood"}):
            r = {x["attr"]: x["needs"] for x in poeitem.calculate({"weapon": item(MACE2, needs="Level 20, 30 Str")}, CHAR)["requirements"]}
        self.assertEqual(r, {"level": 20, "str": 90})

    def test_two_weapons_count_as_their_average(self):
        one, two = item(SWORD, damage="10-20"), item(SWORD, damage="30-40")
        self.assertEqual([poeitem.total({"weapon": a, "offhand": b})["dps"] for a, b in ((one, None), (one, two), (one, item("Shields")))], [15, 25, 15])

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


class Setup(unittest.TestCase):
    def record(self, *items: dict, confirmed: bool = False) -> dict:
        equip: dict = {}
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


if __name__ == "__main__":
    unittest.main()
