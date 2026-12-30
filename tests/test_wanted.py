"""What to look for: the modifiers that would help most. Run: python -m unittest discover tests"""
import json
import random
import re
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app"), str(ROOT / "tests")]
import gamedata  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402
import wanted  # noqa: E402
import test_page  # noqa: E402
from test_pob_calc import WithApp  # noqa: E402

GLOVES = next(d["text"] for d in json.loads((ROOT / "tests/demo/Briarwen/kept.json").read_text(encoding="utf-8"))["items"] if "Entropy Vise" in d["text"])
RINGS = [["Virile", 1, 1, ["IncreasedLife"], "+(10-19) to maximum Life"], ["Robust", 1, 40, ["IncreasedLife"], "+(80-99) to maximum Life"], ["Vigorous", 1, 60, ["IncreasedLife"], "+(100-119) to maximum Life"],
         ["Mixed", 1, 10, ["Mana"], "(5-8)% increased Mana / +(10-13) to maximum Mana"], ["of the Fox", 2, 5, ["FireResistance"], "+(6-10)% to Fire Resistance"]]


def effect(hit=0, fire=0, name="Entangle", **other):
    return {"skills": [{"name": name, "minion": False, "set": 1, "hit": hit, "speed": 0, "over_time": None}],
            "defence": [{"key": "fire", "before": 100, "after": 100 + fire, "percent": fire}] if fire else [], "other": [{"key": k, "percent": v} for k, v in other.items()]}


def row(kind, group, **kw):
    return {"kind": kind, "groups": [group], "text": group, "effect": effect(**kw)}


class Item(unittest.TestCase):
    def test_only_the_modifiers_are_gone(self):
        text = wanted.bare(GLOVES)
        before, after = poeitem.parse(GLOVES), poeitem.parse(text)
        self.assertEqual([m for m in after["mods"] if m["kind"] in ("prefix", "suffix")], [])
        self.assertEqual([after[k] for k in ("class", "name", "base", "ilvl", "sockets", "requirements")], [before[k] for k in ("class", "name", "base", "ilvl", "sockets", "requirements")])
        self.assertNotIn("Armour: ", text, "it was the value with the modifiers")
        self.assertNotIn("--------\n--------", text)

    def test_quality_implicit_modifiers_and_runes_stay(self):
        lines = ["Item Class: Rings", "Rarity: Rare", "Test Loop", "Ruby Ring", "--------", "Quality (Life Modifiers): +20% (augmented)", "--------", "Item Level: 80", "--------", "{ Implicit Modifier — Elemental, Fire, Resistance }",
                 "+25(20-30)% to Fire Resistance", "--------", '{ Prefix Modifier "Virile" (Tier: 1) — Life }', "+100(100-119) to maximum Life", "(a remark of the game)", '{ Desecrated Suffix Modifier "of the Ice" (Tier: 2) — Cold }',
                 "+36(31-35)% to Cold Resistance", "--------", "Corrupted"]
        self.assertEqual(wanted.bare("\r\n".join(lines)).split("\n"), [*lines[:11], "--------", "Corrupted"])

    def test_a_unique_becomes_a_rare_one_of_its_base(self):
        text = wanted.bare("Item Class: Amulets\nRarity: Unique\nSurefooted Sigil\nPearlescent Amulet\n--------\nItem Level: 40\n--------\n{ Unique Modifier — Life }\n+50(40-60) to maximum Life\n--------\nA story.")
        self.assertIn("Rarity: Rare\nSurefooted Sigil\nPearlescent Amulet", text)
        self.assertNotIn("maximum Life", text)

    def test_the_middle_of_a_range(self):
        for text, shown in (("(31-35)% increased Cast Speed", "33% increased Cast Speed"), ("+(38-41) to Spirit", "+40 to Spirit"), ("Regenerate (1.5-2.5) Life per second", "Regenerate 2.0 Life per second"),
                            ("Adds (1-3) to (5-7) Fire Damage", "Adds 2 to 6 Fire Damage"), ("+2 to Level of all Spell Skills", "+2 to Level of all Spell Skills")):
            with self.subTest(text):
                self.assertEqual(wanted.middle(text), shown)

    def test_one_modifier_is_put_on(self):
        text = wanted.with_modifier(wanted.bare(GLOVES), {"kind": "prefix", "name": "Mixed", "text": RINGS[3][4]})
        mods = [m for m in poeitem.parse(text)["mods"] if m["kind"] == "prefix"]
        self.assertEqual((len(mods), mods[0]["name"], mods[0]["lines"]), (1, "Mixed", ["6% increased Mana", "+12 to maximum Mana"]))


class Modifiers(unittest.TestCase):
    def possible(self, level, cls="Rings"):
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Rings": {"normal": RINGS}, "Charms": {"normal": RINGS}}}):
            return [(m["kind"], m["name"]) for m in wanted.possible({"class": cls}, level)]

    def test_the_best_tier_at_this_level(self):
        self.assertEqual(self.possible(44), [("prefix", "Robust"), ("prefix", "Mixed"), ("suffix", "of the Fox")])
        self.assertEqual(self.possible(4), [("prefix", "Virile")])
        self.assertEqual(self.possible(80)[0], ("prefix", "Vigorous"))

    def test_nothing_for_other_items(self):
        self.assertEqual((self.possible(44, "Charms"), self.possible(44, "Belts")), ([], []))


    def test_what_the_item_has(self):
        """The same group is not the same modifier: a staff with levels for physical spells has none for all spells, and it cannot get them as well."""
        mod = lambda text, kind="prefix", groups=("Levels",): {"kind": kind, "lines": [text], "groups": groups and kind != "implicit" and list(groups)}  # noqa: E731
        own, groups = wanted.worn({"mods": [mod("+2 to Level of all Physical Spell Skills"), mod("+5 to Strength", "implicit"), mod("Unknown", groups=None)]})
        key = lambda text: (("Levels",), gamedata._template(text))  # noqa: E731
        self.assertEqual(own.get(key("+3 to Level of all Physical Spell Skills")), "+2 to Level of all Physical Spell Skills")
        self.assertNotIn(key("+2 to Level of all Spell Skills"), own)
        self.assertEqual(groups, {"Levels"})


class Best(unittest.TestCase):
    def test_what_it_is_worth(self):
        e = effect(hit=20, fire=10, mana=20)
        self.assertEqual([round(wanted.value(e, c), 1) for c in ("", "survive", "Entangle", "Other")], [25, 2, 20, 0])

    def test_spirit_is_not_above_everything(self):
        """It only helps with another persistent skill. In the passive tree it keeps its weight."""
        self.assertLess(wanted.value(effect(spirit=67)), wanted.value(effect(hit=10)))
        self.assertGreater(wanted.value(effect(spirit=67)), wanted.LEAST)
        self.assertGreater(wanted.pob_calc.worth(effect(spirit=67)), 30)

    def test_three_of_each_kind_and_one_of_a_group(self):
        rows = [row("prefix", g, hit=h) for g, h in (("a", 10), ("a", 9), ("b", 8), ("c", 7), ("d", 6))] + [row("suffix", "e", hit=5), row("suffix", "f", hit=-5)]
        self.assertEqual(wanted.slot(rows, effect(hit=12), ["", "survive"])["best"], {"": 30.0, "survive": 0})

    def test_only_what_helps(self):
        s = wanted.slot([row("prefix", "a", hit=.1), row("prefix", "b", fire=10), row("suffix", "c", hit=30)], effect(hit=12), ["", "survive", "Entangle"])
        self.assertEqual([r["groups"] for r in s["rows"]], [["c"], ["b"]])
        self.assertEqual(s["own"], {"": 12, "survive": 0, "Entangle": 12})


class MissingMost(unittest.TestCase):
    def first(self, on_top, choice="", taken=()):
        """Rows a, b, c … with these values alone. on_top: what they do on top of the worn items."""
        rows, asked = [{**row("prefix", g, hit=h), "taken": g in taken} for g, h in (("a", 30), ("b", 20), ("c", 10), ("d", .2))], []
        wanted.slot(rows, effect(), ["", "survive"])

        def answer(n):
            asked.append(rows[n]["groups"][0])
            return on_top[asked[-1]]
        found, known = wanted.missing_most(rows, choice, answer)
        return found and (rows[found["row"]]["groups"][0], found["effect"]), known, "".join(asked)

    def test_what_is_full_already_is_left_out(self):
        self.assertEqual(self.first({"a": effect(hit=0), "b": effect(hit=18), "c": effect(hit=9)}), (("b", effect(hit=18)), True, "ab"), "c cannot be more, so nobody asks")
        self.assertEqual(self.first({"a": effect(hit=4), "b": effect(hit=6), "c": effect(hit=9)})[0][0], "c", "a little is still missing, but something else helps more")
        self.assertEqual(self.first({"a": {}, "b": effect(hit=20)})[0][0], "b", "it cannot be calculated")

    def test_not_what_the_item_has(self):
        self.assertEqual(self.first({"b": effect(hit=20)}, taken="a")[0][0], "b")
        self.assertEqual(self.first({}, taken="abc"), (None, True, ""))

    def test_nothing_helps(self):
        self.assertEqual(self.first(dict.fromkeys("abc", effect(hit=.1))), (None, True, "abc"))
        self.assertEqual(self.first({}, "survive"), (None, True, ""))

    def test_as_long_as_it_calculates(self):
        self.assertEqual(self.first({"a": None}), (None, False, "a"))
        self.assertEqual(self.first({"a": effect(hit=1), "b": None}), (None, False, "ab"), "never one that is replaced a moment later")


class Answer(WithApp):
    def ready(self, question):
        end = time.monotonic() + 10
        while (r := question())["pending"] and time.monotonic() < end:
            time.sleep(.01)
        return r

    def test_every_slot(self):
        server.pob_action({"action": "on", "on": True})
        self.finished()
        page = {"normal": RINGS}
        with mock.patch.object(gamedata, "data", lambda: {"pages": {"Rings": page, "Belts": page}}), mock.patch.object(gamedata, "enrich", lambda item: {"mods": [{"kind": "prefix", "lines": ["6% increased Mana", "+12 to maximum Mana"], "info": {"groups": ["Mana"]}}]}), \
                mock.patch.object(server.search_builder, "template", lambda text: None):
            first = server.pob_wanted()
            self.assertGreater(first["pending"], 0, "it never waits")
            r = self.ready(server.pob_wanted)
        self.assertEqual({s["slot"] for s in r["slots"]}, {s for s, i in server.read_gear()[0].items() if i and i["class"] in ("Rings", "Belts")})
        self.assertEqual([s["name"] for s in r["skills"]], ["Entangle"])
        for s in r["slots"]:
            self.assertEqual(set(s["best"]), {"", "survive", "Entangle"})
            self.assertEqual([(bool(x["have"]), x["taken"]) for x in s["rows"]], [(x["groups"] == ["Mana"],) * 2 for x in s["rows"]])
            self.assertEqual(set(s["first"]), {"", "survive", "Entangle"})
            self.assertFalse(any(s["rows"][f["row"]]["taken"] for f in s["first"].values() if f))

    def test_gloves_with_way_of_the_stonefist(self):
        """Their modifiers are changed while you wear them, so nothing that is made for gloves can be compared with them. The page says why they are missing."""
        text = "Item Class: Gloves\nRarity: Rare\nTest Fist\nStocky Mitts\n--------\nItem Level: 80"
        known, mod = {"problems": [], "stats": {}, "sets": {}, "stats_of": {}}, {"kind": "prefix", "name": "Teal", "groups": ["Mana"], "text": "+(20-29) to maximum Mana", "level": 1}
        for passives, asks, left_out in ((set(), True, None), ({"Way of the Stonefist"}, False, poeitem.CHANGED_GLOVES)):
            asked = []
            with mock.patch.object(server, "pob_more", lambda: ("asked", known, {"pob": {}, "pending": 0})), mock.patch.object(server, "pob_choices", lambda *_: []), \
                    mock.patch.object(server, "read_gear", lambda: ({"gloves": poeitem.parse(text)}, {"gloves": text})), mock.patch.object(wanted, "possible", lambda item, level: [mod]), \
                    mock.patch.object(gamedata, "data", lambda: {"pages": {"Gloves": {}}}), mock.patch.object(poeitem, "allocated", lambda: passives), mock.patch.object(server.CALCULATOR, "more", lambda *a, base="": asked.append(a)):
                r = server.pob_wanted()
            self.assertEqual((bool(asked), r.get("left_out")), (asks, left_out))

    def test_what_the_item_adds_to_its_runes_belongs_to_its_modifiers(self):
        """“60% increased effect of Socketed Augment Items” makes 14% of a rune 22%. The bare item has the 14% again."""
        text = "\n".join(["Item Class: Boots", "Rarity: Rare", "Test Stride", "Rough Greaves", "--------", "Sockets: S S", "--------", "+22% to Cold Resistance (rune)", "--------",
                          '{ Prefix Modifier "Virile" (Tier: 1) }', "+15 to maximum Life", '{ Suffix Modifier "of Horror" (Tier: 1) }', "60% increased effect of Socketed Augment Items"])
        known, asked = {"problems": [], "stats": {}, "sets": {}, "stats_of": {}}, []
        mod = {"kind": "prefix", "name": "Teal", "groups": ["Mana"], "text": "+(20-29) to maximum Mana", "level": 1}
        with mock.patch.object(server, "pob_more", lambda: ("asked", known, {"pob": {}, "pending": 0})), mock.patch.object(server, "pob_choices", lambda *_: []), mock.patch.object(gamedata, "data", lambda: {"pages": {"x": {}}}), \
                mock.patch.object(server, "read_gear", lambda: ({"boots": poeitem.parse(text)}, {"boots": text})), mock.patch.object(wanted, "possible", lambda item, level: [mod]), \
                mock.patch.object(server.CALCULATOR, "more", lambda asked_, kind, what, base="": asked.append(poeitem.parse(what[1]))):
            server.pob_wanted()
        self.assertEqual([([z for m in i["mods"] for z in m["lines"]], i["runes"]) for i in asked], [([], ["+14% to Cold Resistance"]), (["+24 to maximum Mana"], ["+14% to Cold Resistance"])])

    def test_a_higher_limit_helps_with_the_rest_of_the_item(self):
        """The ring itself fills the resistance up. Without its modifiers a higher limit changes nothing, so it is not in the list, but it is the only thing that helps against the next death."""
        ring = 'Item Class: Rings\nRarity: Rare\nTest Loop\nRuby Ring\n--------\nItem Level: 80\n--------\n{ Suffix Modifier "of the Volcano" (Tier: 1) — Elemental, Fire, Resistance }\n+45(41-45)% to Fire Resistance'
        page = {"normal": [["of the Fox", 2, 5, ["FireResistance"], "+(6-10)% to Fire Resistance"], ["of the Magma", 2, 5, ["MaximumFireResist"], "+2% to Maximum Fire Resistance"], ["of Rage", 2, 5, ["MaximumRage"], "+2 to Maximum Rage"]]}
        server.set_slots({"ring1": ring})
        real = self.process.ask

        def ask(p, command, *arguments):
            r, text = real(p, command, *arguments), arguments[2] if command == "item" and arguments[1] == "Ring 1" else ring
            fire, limit = (start + sum(int(x) for x in re.findall(pattern, text)) for start, pattern in ((40, r"\+(\d+)\S*% to Fire"), (75, r"\+(\d+)% to Maximum Fire")))
            return {**r, "stats": {**p.stats, "FireMaximumHitTaken": 1000 / (1 - min(fire, limit) / 100)}} if "stats" in r else r

        def helps():
            help_, more = server.death_help("fire")
            return {**more, "mods": help_["mods"]}
        with mock.patch.object(self.process, "ask", ask), mock.patch.object(gamedata, "data", lambda: {"pages": {"Rings": page}}), mock.patch.object(gamedata, "enrich", lambda item: {"mods": []}), \
                mock.patch.object(server.search_builder, "template", lambda text: None):
            server.pob_action({"action": "on", "on": True})
            self.finished()
            self.assertEqual(self.ready(helps)["mods"], [{"text": "+2% to Maximum Fire Resistance", "slots": ["Ring 1"], "percent": 8.7}])
            one = next(s for s in server.pob_wanted()["slots"] if s["slot"] == "ring1")
        self.assertEqual([[r["groups"] for r in one[k]] for k in ("rows", "limits")], [[["FireResistance"]], [["MaximumFireResist"]]])
        self.assertEqual((one["rows"][0]["value"]["survive"], one["first"]["survive"]), (3.1, None), "the resistance is full, so it is not what is missing")

    def test_switched_off(self):
        self.assertEqual(server.pob_wanted(), {"pob": None, "pending": 0})


class SmallEffects(test_page.Page):
    def test_what_does_not_help_has_no_number(self):
        """The page counted Mana more than the server does, the best skill instead of the average, and nothing that gets worse. So “Damage +0.3%” stood in grey next to a modifier that does not help."""
        rng, keys = random.Random(1), ("mana", "mana_regen", "spirit", "move", "evade", "deflect", "block")
        cases = [[[[rng.randint(0, 4), rng.choice((0, 0, rng.randint(-4, 4)))] for _ in range(rng.randint(0, 4))], rng.randint(0, 3), *(rng.choice((0, 0, 0, 0, 0, rng.randint(-4, 6))) for _ in keys)] for _ in range(250)]
        words = self.run_page("wanted.js", test_page.PathOfBuilding.WORDS, test_page.PathOfBuilding.HERE + """
            const [skills, hits, ...more] = [given[0], ...given.slice(1).map(x => x / 10)], keys = ['mana', 'mana_regen', 'spirit', 'move', 'evade', 'deflect', 'block'];
            const other = more.map((x, i) => ({ key: keys[i], [i < 4 ? 'percent' : 'points']: x })).filter(o => more[keys.indexOf(o.key)]);
            return wantedShort({ skills: skills.map(([hit, cost], i) => ({ name: 'A' + i, hit: hit / 10, cost: cost / 10, speed: 0, minion: false })), defence: Array(5).fill({ percent: hits }), other }, '');""", *cases)
        helps = 0
        for (skills, hits, *more), shown in zip(cases, words):
            other = [{"key": k, "percent" if i < 4 else "points": x / 10} for i, (k, x) in enumerate(zip(keys, more)) if x]
            worth = wanted.value({"skills": [{"name": f"A{i}", "minion": False, "hit": hit / 10, "cost": cost / 10, "speed": 0, "over_time": None} for i, (hit, cost) in enumerate(skills)], "defence": [{"percent": hits / 10}] * 5, "other": other})
            helps += round(worth, 1) >= .5
            self.assertEqual(bool(shown), round(worth, 1) >= .5 or max(more) >= 5, (worth, skills, hits, more, shown))  # a whole percent always has a number
        self.assertTrue(60 < helps < 190, helps)


if __name__ == "__main__":
    unittest.main()
