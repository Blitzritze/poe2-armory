"""What to do next: fixed rules without an AI. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import next_steps  # noqa: E402
import poeitem  # noqa: E402

GOOD = {"level": 40, "sockets": 1, "runes": 1, "unique": False, "fits": "", "craft": ""}


def facts(**kw) -> dict:
    full = dict.fromkeys(("fire", "cold", "lightning"), 75)
    return {"level": 40, "act": 3, "resi": dict(full), "resi_next": dict(full), "resi_help": {}, "gear": {s: dict(GOOD) for s in next_steps.NEEDED}, "label": poeitem.SLOT_LABEL,
            "requirements": [], "charm_slots": 2, "charms": 2, "free_points": 0, "next_point": "", "quests": [], "guide_gems": [], **kw}


def gear(**changed) -> dict:
    return {s: {**GOOD, **changed.get(s, {})} for s in next_steps.NEEDED}


class Steps(unittest.TestCase):
    def ids(self, later=None, **kw) -> list[str]:
        return [s["id"] for s in next_steps.find(facts(**kw), later)]

    def test_nothing_to_do(self):
        self.assertEqual(self.ids(), [])

    def test_the_most_important_comes_first(self):
        quest = {"id": "king", "act": 1, "name": "The King in the Mists", "reward": "+30 Spirit", "area": "Freythorn"}
        need = {"slot": "boots", "label": "Boots", "attr": "dex", "needs": 65, "has": 50, "ok": False}
        self.assertEqual(self.ids(requirements=[need], quests=[quest, {**quest, "id": "other", "act": 3}], free_points=2, resi={"fire": 30, "cold": 75, "lightning": 75}),
                         ["needs-boots-dex", "resi-fire", "points", "quest-king", "quest-other"])

    def test_at_most_five_and_two_quests(self):
        quests = [{"id": str(n), "act": 3, "name": "N", "reward": "R", "area": ""} for n in range(6)]
        self.assertEqual(self.ids(quests=quests), ["quest-0", "quest-1"])
        self.assertEqual(len(self.ids(quests=quests, gear={"weapon": GOOD})), 5)

    def test_resistances(self):
        s = next_steps.find(facts(resi={"fire": 60, "cold": 20, "lightning": 70}, resi_help={"cold": ("You have kept “X”: as Ring 1 it gives 12% more.", "loot")}))
        self.assertEqual([x["id"] for x in s], ["resi-cold", "resi-fire"])
        self.assertEqual((s[0]["title"], s[0]["reason"], s[0]["tab"]), ("Cold Resistance is at 20%, the goal is 75%", "You have kept “X”: as Ring 1 it gives 12% more.", "loot"))
        self.assertEqual(self.ids(resi_next={"fire": 65, "cold": 75, "lightning": 75}), ["resi-next-fire"])
        self.assertEqual(self.ids(act=7, resi_next={"fire": 65, "cold": 75, "lightning": 75}), [])  # there is no next act

    def test_resistances_at_the_beginning(self):
        none = {"fire": 0, "cold": 0, "lightning": 0}
        self.assertEqual(self.ids(gear={}, resi=none, resi_next=none), [])  # no gear known, so the resistances are not known either
        self.assertEqual(self.ids(act=1, level=8, resi=none, resi_next=none, free_points=1, gear=gear(**{s: {"level": 5} for s in next_steps.NEEDED})),
                         ["points", "resi-fire", "resi-cold"])  # in the first act they matter less

    def test_old_gear(self):
        self.assertEqual(self.ids(gear=gear(weapon={"level": 31}, body={"level": 25}, belt={"level": 1})), ["old-weapon"])  # rings, amulets and belts do not get old
        self.assertEqual(self.ids(gear=gear(body={"level": 24}, boots={"level": 10, "unique": True})), ["old-body"])

    def test_sockets_and_magic_items(self):
        s = next_steps.find(facts(gear=gear(helmet={"runes": 0, "fits": "Desert Rune"}, boots={"runes": 0, "sockets": 2}, gloves={"craft": "Regal Orb"})))
        self.assertEqual([(x["title"], x["reason"]) for x in s], [("Helmet: an empty socket", "From your stash: Desert Rune."), ("Gloves: only magic", "Regal Orb from your stash makes it rare."),
                                                                 ("Boots: 2 empty sockets", "Any rune is better than none.")])

    def test_empty_slots(self):
        worn = gear()
        del worn["belt"]
        self.assertEqual(self.ids(gear=worn, charms=0), ["empty-belt", "charm"])
        self.assertEqual(self.ids(gear={}), [])  # nothing recorded yet: that is the setup

    def test_put_off(self):
        kw = {"free_points": 1, "gear": gear(weapon={"level": 20})}
        self.assertEqual(self.ids(**kw), ["points", "old-weapon"])
        self.assertEqual(self.ids({"points": [39, 3]}, **kw), ["old-weapon"])
        self.assertEqual(self.ids({"points": [38, 3]}, **kw), ["points", "old-weapon"])  # two levels later
        self.assertEqual(self.ids({"points": [40, 2]}, **kw), ["points", "old-weapon"])  # another act
        self.assertEqual(next_steps.hidden(facts(**kw), {"points": [40, 3], "charm": [40, 3]}), {"points"})  # the second one would not be shown anyway


if __name__ == "__main__":
    unittest.main()
