"""Copied item texts with lines that are rare in the game, or that another player has written: price notes, mods of corruption, nonsense."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import endgame  # noqa: E402
import pob_code  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402

RING = """Item Class: Rings
Rarity: Rare
Grim Turn
Sapphire Ring
--------
Requires: Level 30
--------
Item Level: 60
--------"""


def ring(*lines):
    return poeitem.parse("\n".join([RING, *lines]))


class PriceNotes(unittest.TestCase):
    """The seller writes the note, so anything can be in it."""

    def test_prices(self):
        self.assertEqual(ring("+10 to Strength", "--------", "Note: ~b/o 1/2 divine")["price"]["quantity"], 0.5)
        self.assertEqual(ring("+10 to Strength", "--------", "Note: ~price 12 exalted")["price"]["name"], "Exalted Orb")

    def test_a_division_by_zero_is_no_price(self):
        item = ring("+10 to Strength", "--------", "Note: ~b/o 1/0 divine")
        self.assertEqual((item["name"], item["price"]), ("Grim Turn", None))

    def test_a_number_without_end_is_no_price(self):
        """As “Infinity” in the answer of the server it would keep the page from showing the loot."""
        for note in (f"~b/o {'9' * 400} divine", f"~b/o 1/{'9' * 5000} divine", f"~price {'9' * 400}.5 divine"):
            self.assertIsNone(poeitem.read_price(note), note[:20])
        self.assertEqual(poeitem.read_price("~b/o 0.3333333333333333 divine")["quantity"], .333)


class LongGaps(unittest.TestCase):
    def test_hundreds_of_spaces_do_not_stop_the_app(self):
        """In a process of its own: a regular expression that never ends cannot be interrupted."""
        gap = " " * 400
        program = (f"import sys; sys.path.insert(0, {str(ROOT / '_app')!r}); import poeitem; "
                   f"i = poeitem.parse(sys.stdin.read()); print(i['mods'][0]['name'], i['mods'][0]['lines'], len(i['mods']))")
        text = "\n".join([RING, "{" + gap + 'Prefix Modifier "Stout"' + gap + "}", "+10" + gap + "to Strength", "{" + gap + "Suffix Modifier" + gap + "x"])
        r = subprocess.run([sys.executable, "-B", "-c", program], input=text, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.stdout.strip(), "Stout ['+10 to Strength', '{ Suffix Modifier x'] 1", r.stderr)


class StoredItems(unittest.TestCase):
    def test_a_wand_from_a_portuguese_game(self):
        """Until 1.12.1 the app kept the plus sign of the Portuguese text. These items are still there."""
        for line in ("34(32-37)% more Spell Damage", "+34(32-37)% more Spell Damage"):
            wand = poeitem.parse(RING.replace("Rings", "Wands").replace("Sapphire Ring", "Withered Wand") + "\n{ Prefix Modifier }\n" + line)
            self.assertEqual(poeitem.values(wand).get("spell_more"), 34, line)


class Unidentified(unittest.TestCase):
    def test_with_a_tier(self):
        """The better ones say how good they are: “Unidentified (Tier 3)”. That is no modifier, and nothing can be crafted on them either."""
        for line in ("Unidentified", "Unidentified (Tier 3)"):
            with self.subTest(line):
                item = ring(line)
                self.assertEqual((item["flags"], item["other"], poeitem.more_stats(item)), (["Unidentified"], [], {}))
                waystone = poeitem.parse(f"Item Class: Waystones\nRarity: Rare\nWaystone (Tier 5)\n--------\nItem Level: 70\n--------\n{line}")
                self.assertEqual(endgame.waystone_check(waystone, [])["mods"], [])

    def test_path_of_building_is_not_asked(self):
        """It would compare your ring with an empty one."""
        for line, slots in (("Unidentified (Tier 3)", []), ("+50 to maximum Life", ["ring1", "ring2"])):
            item, asked = ring(line), []
            comparison = poeitem.compare(item, {}, {"level": 40, "act": 3, "base_attributes": {}, "quests": []})
            with mock.patch.object(server.CALCULATOR, "item", lambda of, slot, *_: asked.append(slot)), mock.patch.object(server, "is_example", lambda: False):
                server.pob_for(item, item["text"], comparison, {}, mock.Mock(gear={}))
            self.assertEqual(asked, slots, line)


class WithoutAlt(unittest.TestCase):
    def test_where_a_modifier_comes_from(self):
        """A copy without Alt writes it behind the line: “+14% to Cold and Lightning Resistances (implicit)”. These lines were not counted."""
        plain = lambda end: poeitem.parse(RING + "\n+15% to Fire Resistance (implicit)\n--------\n+50 to maximum Life" + end)  # noqa: E731
        for end in ("", " (fractured)", " (desecrated)", " (crafted)"):
            self.assertEqual({k: v for k, v in poeitem.values(plain(end)).items() if v}, {"res_fire": 15, "life": 50}, end)


class Enhancements(unittest.TestCase):
    """The game calls the mods of corruption and other enchantments “Enhancement”, not “Modifier”."""
    LIFE = ('{ Prefix Modifier "Stout" (Tier: 5) — Life }', "+50(40-59) to maximum Life")

    def test_they_count_like_every_other_mod(self):
        for header in ("{ Corruption Enhancement — Elemental, Fire, Resistance }", "{ Corruption Enhancement }", "{ Enhancement }", "{ Enchant Modifier }"):
            item = ring(header, "+15(10-20)% to Fire Resistance", "--------", *self.LIFE, "--------", "Corrupted")
            self.assertEqual({k: v for k, v in poeitem.values(item).items() if v}, {"res_fire": 15, "life": 50}, header)
            self.assertEqual([(m["kind"], m["lines"]) for m in item["mods"]],
                             [("enchant" if "Enhancement" in header else "mod", ["+15(10-20)% to Fire Resistance"]), ("prefix", ["+50(40-59) to maximum Life"])], header)
            self.assertEqual(item["other"], [], header)

    def test_totals_and_comparison(self):
        worn = ring("{ Corruption Enhancement — Elemental, Fire, Resistance }", "+15(10-20)% to Fire Resistance", "--------", *self.LIFE, "--------", "Corrupted")
        equip = {"ring1": worn, "ring2": worn}
        self.assertEqual(poeitem.total(equip)["res_fire"], 30)
        r = poeitem.compare(ring(*self.LIFE), equip, {"level": 40, "act": 4, "quests": [], "base": {}, "other_resi": {}})
        for v in r["variants"]:
            self.assertEqual({x["element"]: x["after"] - x["before"] for x in v["resi"] if x["act"] == 4 and x["after"] != x["before"]}, {"fire": -15}, v["slot"])

    def test_charm_slots(self):
        belt = poeitem.parse(RING.replace("Rings", "Belts").replace("Sapphire Ring", "Rawhide Belt") + "\n{ Corruption Enhancement }\n+1 Charm Slot")
        amulet = poeitem.parse(RING.replace("Rings", "Amulets").replace("Sapphire Ring", "Stellar Amulet") + "\n{ Enhancement }\nAllocates Hunter's Talisman")
        with mock.patch.object(poeitem, "charm_passives", lambda: ({"Hunter's Talisman": 1}, [])):
            self.assertEqual(poeitem.charm_count({"belt": belt, "amulet": amulet}, {})["count"], 2)

    def test_the_same_item_from_an_export_code(self):
        copied = ring("{ Corruption Enhancement — Elemental, Fire, Resistance }", "+15(10-20)% to Fire Resistance", "--------", *self.LIFE, "--------", "Corrupted")
        from_code = ring("{ Enchant Modifier }", "+15% to Fire Resistance (enchant)", "--------", "{ Prefix Modifier }", "+50 to maximum Life", "--------", "Corrupted")
        self.assertTrue(pob_code.alike(copied, from_code))

    def test_a_crafted_item_is_still_the_same(self):
        """A new anointment replaces the old one, so the old item does not need to have the same."""
        def amulet(allocates, *mods):
            return "\n".join([RING.replace("Rings", "Amulets").replace("Sapphire Ring", "Stellar Amulet"), "{ Enhancement }", f"Allocates {allocates}", "--------", *self.LIFE, *mods])
        old, new = amulet("Alpha"), amulet("Beta", '{ Suffix Modifier "of the Fox" (Tier: 5) }', "+12(10-14) to Dexterity")
        drop = {"time": "2026-12-20 12:00:00", "text": new}
        self.assertIsNotNone(server.craft_origin(drop, {}, [{"time": "2026-12-20 11:00:00", "text": old}]))
        self.assertIsNotNone(server.craft_origin(drop, {"amulet": poeitem.parse(old)}, []))
        # Somebody has changed the time in drops.txt: it cannot be compared with the archive, but the loot stays readable
        drop["time"] = "yesterday"
        self.assertIsNone(server.craft_origin(drop, {}, [{"time": "2026-12-20 11:00:00", "text": old}]))
        self.assertEqual(server.craft_origin(drop, {"amulet": poeitem.parse(old)}, [])["kind"], "equipped")


class Catalysts(unittest.TestCase):
    """With a catalyst the game writes the share above a modifier, and below it the value without that. Path of Building 2 counts it like this."""
    def values(self, line, percent, more="", name="Life"):
        return poeitem.values(ring(f'{{ Prefix Modifier "Virile" (Tier: 1) — {name}  — {percent}% Increased }}', line, *([more] if more else [])))

    def test_the_share_counts(self):
        self.assertEqual(self.values("+110(110-119) to maximum Life", 19)["life"], 130)
        self.assertEqual(self.values("+97(85-99) to maximum Life", 19)["life"], 115)
        self.assertEqual(self.values("+100 to maximum Life", 20)["life"], 120)
        self.assertEqual(self.values("+31(30-35)% to Fire Resistance", 20, name="Elemental, Fire, Resistance")["res_fire"], 37)
        item = ring('{ Suffix Modifier "of Nirvana" (Tier: 3) — Mana  — 20% Increased }', "38(35-39)% increased Mana Regeneration Rate", '{ Prefix Modifier "Virile" (Tier: 1) — Life }', "+100 to maximum Life")
        self.assertEqual((poeitem.more_stats(item), poeitem.values(item)["life"]), ({"#% increased Mana Regeneration Rate": [45.0]}, 100), "only where the game writes it")
        self.assertEqual(poeitem.counted(ring("{ Implicit Modifier — Life, 20% Increased }", "3.4(3-4) Life Regeneration per second"))[0], "4.0 Life Regeneration per second", "decimals stay")

    def test_what_does_not_grow(self):
        item = ring("{ Unique Modifier — Life  — 20% Increased }", "10% of Damage is taken from Mana before Life — Unscalable Value", "(An explanation with 5 metres)")
        self.assertEqual(poeitem.counted(item), ["10% of Damage is taken from Mana before Life — Unscalable Value", "(An explanation with 5 metres)"])


class Lines(unittest.TestCase):
    """Which values of a comparison a line belongs to."""
    def changes(self, cls, *lines, values=""):
        item = poeitem.parse(f"Item Class: {cls}\nRarity: Rare\nX\nBase\n--------\n{values}Requires: Level 5\n--------\nItem Level: 80\n--------\n" + "\n".join(lines))
        v = poeitem.compare(item, {}, {"level": 40, "act": 3, "base_attributes": {"str": 50, "dex": 50, "int": 50}, "quests": []})["variants"][0]
        return {d["label"]: d["after"] for d in v["deltas"]}, {m["label"]: m["after"] for m in v["more"]}

    def test_every_extra_damage(self):
        """A perfect essence gives a weapon Physical Damage, an Abyssal bone gives a staff Chaos Damage."""
        for e in ("Fire", "Cold", "Lightning", "Chaos", "Physical"):
            self.assertEqual(self.changes("Quarterstaves", f"Gain 33% of Damage as Extra {e} Damage"), ({f"Extra {e}": 33}, {}))

    def test_local_only_if_it_is_the_whole_line(self):
        self.assertEqual(self.changes("Gloves", "25% increased Armour", "Break 40% increased Armour"), ({}, {"Break x% increased Armour": [40]}))
        allies, hindered = "Allies in your Presence have 14% increased Attack Speed", "Enemies Hindered by you take 6% increased Physical Damage"
        self.assertEqual(self.changes("Sceptres", allies, "14% increased Attack Speed")[1], {"Allies in your Presence have x% increased Attack Speed": [14], "x% increased Attack Speed (local to the weapon)": [14]})
        self.assertEqual(self.changes("Wands", hindered)[1], {"Enemies Hindered by you take x% increased Physical Damage": [6]})
        self.assertEqual(self.changes("Bows", "12% reduced Attack Speed", "+80 to Accuracy Rating", "+1.5% to Critical Hit Chance", "Adds 4 to 9 Fire Damage")[1],
                         {"x% increased Attack Speed (local to the weapon)": [-12], "x to Accuracy Rating (local to the weapon)": [80], "x% to Critical Hit Chance (local to the weapon)": [1.5], "Adds x to x Fire Damage (local to the weapon)": [4, 9]})

    def test_spirit_of_a_sceptre(self):
        """The Spirit in the head of the item has it already. The same words in the passive tree are about the whole character."""
        self.assertEqual(self.changes("Sceptres", "45% increased Spirit", values="Spirit: 145 (augmented)\n--------\n"), ({"Spirit": 145}, {"x% increased Spirit (local to the weapon)": [45]}))
        self.assertEqual(self.changes("Bows", "25% reduced Spirit (rune)")[1], {"x% increased Spirit": [-25]}, "of the character")
        self.assertEqual(self.changes("Sceptres", "6% increased Spirit Reservation Efficiency of Skills")[1], {"x% increased Spirit Reservation Efficiency of Skills": [6]})

    def test_runic_ward(self):
        """A base value of armour like Energy Shield, and a modifier of weapons, rings and amulets."""
        self.assertEqual(self.changes("Gloves", "25% increased Runic Ward", values="Energy Shield: 20\nRunic Ward: 141 (augmented)\n--------\n"), ({"Energy Shield": 20, "Runic Ward": 141}, {}))
        self.assertEqual(self.changes("Rings", "+40 to maximum Runic Ward"), ({"Runic Ward": 40}, {}))
        self.assertEqual(self.changes("Bows", "+40 to maximum Runic Ward"), ({"Runic Ward": 40}, {}))
        self.assertEqual(self.changes("Amulets", "12% increased maximum Runic Ward"), ({}, {"x% increased maximum Runic Ward": [12]}))

    def test_slower_casting_counts_in_the_same_row(self):
        self.assertEqual(self.changes("Gloves", "10% reduced Cast Speed"), ({"Cast Speed": -10}, {}))


class WhatTheBaseHas(unittest.TestCase):
    def test_one_number_where_two_belong(self):
        """No modifier of the game says “+5 to Physical Damage”. If one does some day, it is not known what the base has without it, but the rest goes on."""
        item = ring("+5 to Physical Damage", "Adds 1 to 2 Physical Damage", "--------", "Physical Damage: 5-9", "Armour: 30", "+10 to Armour")
        self.assertEqual(poeitem.base_values(item), {"Physical Damage": [4.0, 7.0], "Armour": [20.0]})


class OlderPanel(unittest.TestCase):
    """Until 1.12.1 the app did not know these mods. Whatever they gave became part of the base when the character panel was read, and must not count twice now."""
    LIFE = RING.replace("Sapphire", "Ruby").replace("Rings", "Belts") + '\n{ Prefix Modifier "Virile" (Tier: 1) — Life  — 20% Increased }\n+100(100-109) to maximum Life'
    PANEL = {"level": 40, "place_act": 4, "life": 900, "es": 100, "mana": 300, "spirit": 100, "str": 100, "dex": 60, "int": 120,
             "resi_uncapped": {"fire": 40, "cold": 30, "lightning": 20, "chaos": 0}}
    FIRE = RING + "\n{ Corruption Enhancement — Elemental, Fire, Resistance }\n+15(10-20)% to Fire Resistance\n--------\nCorrupted"
    COLD = RING + "\n{ Enchant Modifier }\n+5% to Cold Resistance (enchant)"  # as from an export code, these have always counted
    STRENGTH = RING.replace("Rings", "Amulets").replace("Sapphire Ring", "Jade Amulet") + "\n{ Corruption Enhancement — Attribute }\n+20(15-25) to Strength\n{ Corruption Enhancement — Defences }\n+30(20-30) to maximum Energy Shield\n--------\nCorrupted"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        shutil.copytree(ROOT / "tests" / "demo", tmp.name, dirs_exist_ok=True)
        p = mock.patch.multiple(server, BASE=Path(tmp.name), C=server.Paths(Path(tmp.name) / "Briarwen"), OFFLINE=True, datetime=mock.Mock(wraps=server.datetime))
        p.start()
        self.addCleanup(p.stop)
        self.clock = server.datetime(2026, 12, 1, 12, 0, 0)
        self.later()
        server.write_json(server.C.character, {**server.read_char(), "act": 4})

    def later(self, seconds: int = 60):
        self.clock += timedelta(seconds=seconds)
        server.datetime.now.side_effect = lambda *a: self.clock

    def wear(self, **slots):
        self.later()
        server.set_slots(slots)

    def read_by_an_older_version(self):
        self.later()
        total = poeitem.total
        with mock.patch.object(poeitem, "total", lambda equip: total({s: it and {**it, "mods": [{**m, "tags": ""} for m in it["mods"] if m["kind"] != "enchant"]} for s, it in equip.items()})):
            server.sync_character(self.PANEL)
        char = server.read_char()
        char["sync"].pop("enchants")
        server.write_json(server.C.character, char)

    def values(self):
        c = server.state()["calculated"]
        return c["resi"]["fire"]["uncapped"], c["resi"]["cold"]["uncapped"], c["attributes"]["str"], c["life_estimated"], c["es_estimated"]

    def test_nothing_changes_with_the_update(self):
        self.wear(ring1=self.FIRE, ring2=self.COLD, amulet=self.STRENGTH, belt=self.LIFE)
        server.sync_character(self.PANEL)
        self.assertEqual(self.values(), (40, 30, 100, 900, 100), "read with this version")
        self.read_by_an_older_version()
        worn = server.read_gear()[0]
        self.assertEqual([self.values(), self.values()], [(40, 30, 100, 900, 100)] * 2, "read with an older one")
        self.assertEqual(server.read_gear()[0], worn)
        self.wear(ring1="", ring2="", amulet="", belt="")
        self.assertEqual(self.values(), (25, 25, 80, 740, 70), "two Life for each Strength, and 120 of the belt")
        server.sync_character(self.PANEL)
        self.assertEqual(self.values(), (40, 30, 100, 900, 100), "read again")

    def test_mana_from_intelligence_and_levels(self):
        self.wear(amulet="")
        server.sync_character(self.PANEL)
        mana = lambda: server.state()["calculated"]["mana_estimated"]  # noqa: E731
        self.assertEqual(mana(), 300)
        self.wear(amulet=RING.replace("Rings", "Amulets").replace("Sapphire Ring", "Lapis Amulet") + "\n{ Suffix Modifier \"of the Student\" (Tier: 5) }\n+15(13-16) to Intelligence")
        self.assertEqual(mana(), 330)
        server.write_json(server.C.character, {**server.read_char(), "level": 42})
        self.assertEqual(mana(), 338)

    def test_gear_that_was_changed_after_the_panel_was_read(self):
        """What counts is what was worn on that day, not what is worn when the update is installed."""
        with self.subTest("put on since then"):
            self.wear(ring1=RING, amulet="")
            self.read_by_an_older_version()
            self.wear(ring1=self.FIRE, amulet=self.STRENGTH)
            self.assertEqual(self.values(), (55, 30, 120, 940, 130))
            self.wear(ring1=RING, amulet="")
            self.assertEqual(self.values(), (40, 30, 100, 900, 100))
        with self.subTest("taken off since then"):
            self.wear(ring1=self.FIRE, amulet=self.STRENGTH)
            self.read_by_an_older_version()
            self.wear(ring1=RING)
            server.set_slots({"amulet": ""})  # in the same second, as a shield with a two-handed weapon
            self.assertEqual(self.values(), (25, 30, 80, 860, 70))
            for _ in range(35):  # only the last 30 copies are kept
                self.wear(ring1=RING)
            self.assertEqual(self.values(), (25, 30, 80, 860, 70))


if __name__ == "__main__":
    unittest.main()
