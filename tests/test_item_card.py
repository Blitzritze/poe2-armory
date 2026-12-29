"""The card on top of the game after copying an item. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import item_card  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402

CHAR = {"level": 40, "act": 3, "base_attributes": {"str": 50, "dex": 50, "int": 50}, "quests": []}


def item(cls: str, *mods: str, name: str = "X", extra: str = "") -> dict:
    return poeitem.parse(f"Item Class: {cls}\nRarity: Rare\n{name}\nBase\n--------\n{extra}Requires: Level 20\n--------\nItem Level: 30\n--------\n" + "\n".join(mods) + "\n")


def card(new: dict, focus=(), **worn) -> dict:
    return item_card.content(new, poeitem.compare(new, worn, CHAR), 3, focus=focus)


class Card(unittest.TestCase):
    def test_better_and_worse(self):
        c = card(item("Boots", "+50 to maximum Life", "10% increased Movement Speed"), boots=item("Boots", "25% increased Movement Speed", "+30% to Fire Resistance", name="Old"))
        v = c["variants"][0]
        self.assertEqual([(r["label"], r["good"]) for r in v["rows"]], [("Life (incl. 2× Str)", True), ("Movement Speed", False)])
        self.assertEqual((v["old_name"], v["better"], v["worse"]), ("Old", 1, 2))
        self.assertEqual(v["resi"], [{"element": "fire", "now": [10, -20], "next": [0, -30]}])

    def test_a_resistance_above_the_limit_changes_nothing(self):
        worn = {"gloves": item("Gloves", "+75% to Fire Resistance"), "helmet": item("Helmets", "+75% to Fire Resistance"), "boots": item("Boots", "+10% to Fire Resistance")}
        self.assertEqual(card(item("Boots"), **worn)["variants"][0]["resi"], [])

    def test_spells_only_if_the_build_uses_them(self):
        new = item("Wands", "40% increased Spell Damage", "10% increased Cast Speed")
        labels = lambda focus: [r["label"] for r in card(new, focus)["variants"][0]["rows"]]  # noqa: E731
        self.assertEqual((len(labels(["spells"])), len(labels([])), labels(["attacks"])), (2, 2, []))
        new = item("Bows", "Gain 20% of Damage as Extra Fire Damage", "Gain 15% of Damage as Extra Chaos Damage")
        self.assertEqual(labels(["attacks"]), ["Extra Fire", "Extra Chaos"], "of all damage, also of attacks")
        self.assertEqual((labels(["minions"]), len(labels(["minions", "attacks"])), len(labels(["minions", "spells"]))), ([], 2, 2), "minions do not get it")
        mace = item("One Hand Maces", extra="Physical Damage: 10-20\nAttacks per Second: 1.40\n--------\n")
        self.assertEqual([r["label"] for f in (["minions"], ["minions", "attacks"]) for r in card(mace, f)["variants"][0]["rows"]], ["Total weapon DPS", "Attacks per second"], "minions do not hit with it")
        staff = item("Staves", "40% increased Spell Damage", extra="Physical Damage: 20-40\nAttacks per Second: 1.20\n--------\n")
        self.assertEqual([len(labels) for labels in ([r["label"] for r in card(staff, f)["variants"][0]["rows"]] for f in (["spells"], ["spells", "totems"], ["spells", "attacks"]))], [1, 1, 3], "nor do spells")

    def test_warnings_and_both_rings(self):
        c = card(item("Rings"), ring1=item("Rings", "+30 to Dexterity"), boots=poeitem.parse(
            "Item Class: Boots\nRarity: Rare\nB\nBase\n--------\nRequires: Level 20, 70 Dex\n--------\nItem Level: 30\n--------\n+1 to maximum Life\n"))
        self.assertEqual([v["slot_label"] for v in c["variants"]], ["Ring 1", "Ring 2"])
        self.assertEqual([len(v["warnings"]) for v in c["variants"]], [1, 0])
        self.assertEqual(c["warnings"], c["variants"][0]["warnings"])

    def test_waystone(self):
        w = {"tier": 8, "verdict": "dangerous", "mods": [{"text": "a", "level": "red", "unknown": False}, {"text": "b", "level": None, "unknown": False}, {"text": "c", "level": "yellow", "unknown": False}]}
        self.assertEqual(item_card.content(item("Waystones"), None, 3, waystone=w)["waystone"], {"tier": 8, "verdict": "dangerous", "red": ["a"], "yellow": ["c"], "unknown": []})


class Server(unittest.TestCase):
    def show(self, it: dict, words: dict | None = None, **kw) -> dict:
        z, d = {"equip": {}, "char": CHAR, "calculated": {"act": 3}}, words and mock.Mock(shown=lambda t: words.get(t, t))
        with mock.patch.multiple(server, state=lambda: z, dictionary=lambda: d, focus=lambda: [], read_stash=lambda: {"items": {"Exalted Orb": {"amount": 2}}}), \
                mock.patch.dict(server.CARD, {"id": 4, "content": None}):
            server.show_card(it, **kw)
            return dict(server.CARD)

    def test_a_new_card(self):
        c = self.show(item("Boots"), vendor=True)
        self.assertEqual((c["id"], c["content"]["tag"], len(c["content"]["variants"])), (5, "Vendor item", 1))

    def test_a_market_offer_you_cannot_pay(self):
        it = item("Boots")
        it["price"] = {"quantity": 5, "name": "Exalted Orb", "short": "exalted", "kind": "b/o"}
        c = self.show(it)["content"]
        self.assertEqual((c["tag"], c["notes"][0]), ("Market · 5 Exalted Orb", "You have 2 Exalted Orb, that is not enough."))
        self.assertEqual(self.show(it, {"Exalted Orb": "Erhabene Sphäre"})["content"]["tag"], "Market · 5 Erhabene Sphäre", "as it is called in the game")

    def test_a_market_offer_in_a_currency_you_never_copied(self):
        """It counted as “you have none”, and the AI was told that you cannot pay."""
        it = item("Boots")
        it["price"] = {"quantity": 5, "name": "Divine Orb", "short": "divine", "kind": "b/o"}
        self.assertNotIn("not enough", " ".join(self.show(it)["content"]["notes"]))
        for entry, has, affordable, words in (({}, None, None, "unknown, the player has not copied it"), ({"Divine Orb": {"amount": 0}}, 0, False, "NOT affordable")):
            with mock.patch.object(server, "read_stash", lambda: {"items": entry}):
                m = server.market_info(it)
            self.assertEqual((m["has"], m["affordable"]), (has, affordable))
            self.assertIn(words, server.market_text(m))

    def test_a_waystone_with_a_modifier_nobody_knows(self):
        w = server.endgame.waystone_check({"text": "Waystone Tier: 5\nMonsters dance for 5 seconds\nPlayers have 20% less Cooldown Recovery Rate"}, [])
        shown = server.item_card.content(item("Boots"), None, 7, waystone=w)["waystone"]
        self.assertEqual((shown["verdict"], shown["yellow"], shown["unknown"]), ("caution", ["Players have 20% less Cooldown Recovery Rate"], ["Monsters dance for 5 seconds"]))
        self.assertIn("NOT RATED, the app does not know it: Monsters dance for 5 seconds", server.waystone_text(w))

    def test_the_class_in_a_remark(self):
        """“Bows: not a weapon for your build according to the guide.” stood in English above an item called “Bögen”."""
        with mock.patch.dict(CHAR, {"relevant_weapons": ["Wands"]}):
            c = self.show(item("Bows"), {"Bows": "Bögen"})["content"]
        self.assertEqual((c["class"], c["notes"]), ("Bögen", ["Bögen: not a weapon for your build according to the guide."]))

    def test_modes_only_say_where_it_went(self):
        c = self.show(item("Boots"), target="Gear: Boots", compared=False)["content"]
        self.assertEqual((c["target"], c["variants"]), ("Gear: Boots", []))

    def test_an_error_never_stops_the_logger(self):
        with mock.patch.object(server, "state", side_effect=RuntimeError("x")), mock.patch.object(server.translation, "report", lambda *a: None):
            server.show_card(item("Boots"))


if __name__ == "__main__":
    unittest.main()
