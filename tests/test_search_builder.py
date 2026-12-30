"""Search strings by clicking, without an AI. The data are a small part of real ones. Run: python -m unittest discover tests"""
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import gamedata  # noqa: E402
import search_builder as sb  # noqa: E402
import server  # noqa: E402

FIRE, COLD, LIFE, SPEED = "+#% to Fire Resistance", "+#% to Cold Resistance", "+# to maximum Life", "#% increased Movement Speed"
REGEN, PHYS, SPELL = "# Life Regeneration per second", "Adds # to # Physical Damage", "#% increased Spell Damage"


def mod(*lines: str) -> list:
    return [["of X", 2, 1, ["X"], z] for z in lines]


DATA = {"loaded": "test", "pages": {
    "Rings": {"normal": mod("+(6-10)% to Fire Resistance", "+(41-45)% to Fire Resistance", "+(6-45)% to Cold Resistance", "+(10-119) to maximum Life", "(1-33.5) Life Regeneration per second",
                            "+(5-18)% to all Elemental Resistances", "Adds (1-4) to (5-9) Physical Damage to Attacks")},
    "Boots_int": {"normal": mod("10% increased Movement Speed", "35% increased Movement Speed", "+(6-45)% to Fire Resistance", "+(10-119) to maximum Life")},
    "Wands": {"normal": mod("(35-119)% increased Spell Damage", "(10-20)% increased Spell Damage while on Full Energy Shield", "+(1-5) to Level of all Spell Skills")},
    "Bows": {"normal": mod("Adds (1-30) to (5-55) Physical Damage", "Adds (1-30) to (5-55) Fire Damage", "(40-179)% increased Physical Damage", "Projectiles deal 20% increased Damage against Enemies within 2m")},
    "Ruby": {"normal": mod("Notable Passive Skills in Radius also grant (1-2)% increased Movement Speed", "local jewel effect base radius [1-2]")}},
    "bases": {"Rings": [["Ruby Ring", 8, [], {}, ["+(20-30)% to Fire Resistance"]], ["Iron Ring", 1, [], {}, []]]}}

NAMES = {"gems": {"SkillGemLightningBolt": "Lightning Bolt", "SupportGemFirePenetration": "Fire Penetration"}}


def finds(string: str, *lines: str) -> bool:
    """As the game does it: every term has to be found in one of the lines, with ! in none."""
    for term in re.findall(r'"([^"]*)"', string):
        if any(re.search(term.lstrip("!"), z, re.I) for z in lines) == term.startswith("!"):
            return False
    return True


class Other:
    """Stands in for the words of a game in another language."""
    words, data, local_classes, local_labels, known = {}, {"tags": {}}, {}, {}, {}  # noqa: RUF012

    def __init__(self, **texts):
        self.to_local = self
        for name, value in texts.items():
            setattr(self, name, value)

    def options(self, t): return x if isinstance(x := self.known.get(t, []), list) else [x]  # noqa: E704
    def local(self, t): return next(iter(self.options(t)), t)  # noqa: E704
    def shown(self, t): return t  # noqa: E704
    def granted(self, skill): return [(z.split(": ")[1].replace(" Stufe #", ""), z) for x in ("Level # ", "") for z in self.options(f"Grants Skill: {x}{skill}")]  # noqa: E704


class Builder(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(gamedata, "data", lambda: DATA), mock.patch.object(gamedata, "_read", lambda name, default: NAMES if name == "names.json" else default)):
            p.start()
            self.addCleanup(p.stop)
        self.words = sb.Words()

    def build(self, *rows, **choice) -> str:
        rows = [{"mods": [{"text": t, "min": least} for t, least in r], "not": False} for r in rows]
        return sb.build({"rows": rows, **choice}, self.words)["string"]

    def test_numbers(self):
        for n in (2, 5, 9, 10, 11, 25, 30, 99, 100, 101, 125, 199, 250):
            rx = re.compile(rf"(?:{sb.at_least(n, 3)})%")
            self.assertEqual([v for v in range(0, 1000) if bool(rx.search(f"{v}%")) != (v >= n)], [], n)

    def test_what_there_is(self):
        everything = sb.everything()
        self.assertEqual((everything[FIRE]["from"], everything[FIRE]["to"], everything[FIRE]["classes"]), (6, 45, ["Boots", "Rings"]))
        self.assertEqual(everything[PHYS]["to"], 55)  # the higher one of the two
        self.assertFalse(everything[REGEN]["whole"])
        self.assertFalse([t for t in everything if "[" in t])  # no names of the developers
        self.assertIn("Projectiles deal #% increased Damage against Enemies within 2m", everything)  # the 2 is always the same
        self.assertEqual(sb.classes(), ["Rings", "Boots", "Wands", "Bows", "Jewels"])

    def test_what_only_a_bloodvial_or_an_altar_brings(self):
        """The data have seven kinds of modifiers. Two came later: those of Bloodvials, and enchantments that a sacrifice has raised"""
        crit, cull = "Critical Strikes have Culling Strike", "Culling Strike"
        wands = {"normal": mod(cull, "(10-50)% increased Damage"), "bloodmark": mod(crit), "upgraded": mod("(120-180)% increased Damage")}
        with mock.patch.dict(DATA, pages={"Wands": wands}, loaded="every kind"):
            self.assertEqual({t: (m["from"], m["to"]) for t, m in sb.everything().items() if t != "+#% to Fire Resistance"}, {cull: (None, None), crit: (None, None), "#% increased Damage": (10, 180)})
            self.assertTrue(finds(self.build([(crit, None)]), "Rarity: Rare", crit))
            s = self.build([(cull, None)])
            self.assertEqual([finds(s, "Rarity: Rare", z) for z in (cull, crit)], [True, False], s)
            s = self.build([("#% increased Damage", 45)])
            self.assertEqual([finds(s, "Rarity: Rare", z) for z in ("47(10-50)% increased Damage", "44(10-50)% increased Damage", "120(120-180)% increased Damage")], [True, False, True], s)

    def test_a_modifier_with_both_signs(self):
        """“(30--50)% reduced” of a Bloodvial: the item says “30% reduced” or “50% increased”, so a search has to say which of them"""
        less, more = (f"Curse Skills have #% {x} Skill Effect Duration" for x in ("reduced", "increased"))
        helmets = {"normal": mod("(5-20)% increased Skill Effect Duration"), "bloodmark": mod(less.replace("#", "(30--50)"))}
        with mock.patch.dict(DATA, pages={"Helmets_int": helmets}, loaded="signs"):
            self.assertEqual({t: (m["from"], m["to"], m["classes"]) for t, m in sb.everything().items() if t.startswith("Curse")}, {less: (1, 30, ["Helmets"]), more: (1, 50, ["Helmets"])})
            for t, other in ((less, more), (more, less)):
                for least in (None, 25):
                    s = self.build([(t, least)])
                    self.assertEqual([finds(s, "Rarity: Rare", z.replace("#", n)) for z, n in ((t, "28(30--50)"), (t, "12"), (other, "28(30--50)"))], [True, not least, False], s)
                    self.assertEqual([[(m["text"], m["min"]) for m in r["mods"]] for r in sb.read(s, self.words)["rows"]], [[(t, least)]], s)

    def test_items_rarity_and_level(self):
        s = self.build(classes=["Rings", "Boots"], rarities=["Magic", "Rare"], level=65)
        ring = ("Item Class: Rings", "Rarity: Rare", "Doom Hold", "Item Level: 70")
        self.assertTrue(finds(s, *ring))
        for i, other in ((0, "Item Class: Wands"), (1, "Rarity: Unique"), (3, "Item Level: 64")):
            self.assertFalse(finds(s, *ring[:i], other, *ring[i + 1:]), other)
        self.assertEqual(self.build(rarities=list(sb.RARITIES)), "")

    def test_a_least_value(self):
        for t, least, good, bad in ((FIRE, 25, ("+25% to Fire Resistance", "+41(41-45)% to Fire Resistance", "+25(21-25)% to Fire Resistance"),
                                     ("+24% to Fire Resistance", "+22(21-25)% to Fire Resistance", "+9(6-10)% to Fire Resistance", "+30% to Cold Resistance", "+30(26-30)% to Cold Resistance")),
                                    (LIFE, 90, ("+90 to maximum Life", "+119(100-119) to maximum Life"), ("+89 to maximum Life", "+85(85-99) to maximum Life", "+9 to maximum Life")),
                                    (REGEN, 3, ("3 Life Regeneration per second", "3.2 Life Regeneration per second", "12.1(9.1-13) Life Regeneration per second"),
                                     ("2.9 Life Regeneration per second", "1.5(1-3.5) Life Regeneration per second")),
                                    (PHYS, 20, ("Adds 5 to 20 Physical Damage", "Adds 12(10-14) to 31(25-40) Physical Damage"),
                                     ("Adds 5(3-7) to 12(9-25) Physical Damage", "Adds 5 to 30 Fire Damage"))):
            s = self.build([(t, least)])
            for z in good:
                self.assertTrue(finds(s, z), f"{s} {z}")
            for z in bad:
                self.assertFalse(finds(s, z), f"{s} {z}")

    def test_a_modifier_that_never_reaches_1(self):
        """“From 1” found every value, and nothing said so."""
        charges, foes = "Charms gain # charges per Second", "Enemies in your Storms have #% to all Elemental Resistances"
        with mock.patch.dict(DATA["pages"], {"Belts": {"normal": mod("Charms gain (0.08-0.58) charges per Second", "Enemies in your Storms have (-25--15)% to all Elemental Resistances")}}), mock.patch.dict(DATA, loaded="low"):
            words = sb.Words()
            for t, top in ((charges, .58), (foes, -15)):
                r = sb.build({"rows": [{"mods": [{"text": t, "min": 1}]}]}, words)
                self.assertEqual((r["low"], r["string"]), ([{"text": t, "to": top}], sb.build({"rows": [{"mods": [{"text": t}]}]}, words)["string"]))
            self.assertEqual(sb.build({"rows": [{"mods": [{"text": charges}, {"text": REGEN, "min": 2}]}]}, words)["low"], [])

    def test_the_higher_one_of_two_numbers(self):
        """“1 to 60”: the higher one says how good a modifier is, in every line like this and not only in “Adds # to #”."""
        allies, thorns = "Allies in your Presence deal # to # added Attack Lightning Damage", "# to # Physical Thorns damage"
        more = {"Sceptres": {"normal": mod("Allies in your Presence deal (1-4) to (12-71) added Attack Lightning Damage")}, "Belts": {"normal": mod("(1-9) to (3-16) Physical Thorns damage")}}
        with mock.patch.dict(DATA, pages={**DATA["pages"], **more}, loaded="two numbers"):
            self.assertEqual([(sb.everything()[t]["from"], sb.everything()[t]["to"]) for t in (allies, thorns)], [(12, 71), (3, 16)])
            self.words = sb.Words()
            s = self.build([(allies, 5)])
            for z in ("1 to 60", "1(1-4) to 60(45-71)", "3(1-4) to 12(12-19)"):
                self.assertTrue(finds(s, f"Allies in your Presence deal {z} added Attack Lightning Damage"), (s, z))
            self.assertFalse(finds(s, "Allies in your Presence deal 1 to 4 added Attack Lightning Damage"), s)
            self.assertEqual(sb.read(s, self.words)["rows"], [{"mods": [{"text": allies, "min": 5}], "not": False}])

    def test_no_other_modifier(self):
        s = self.build([(SPELL, None)])
        self.assertTrue(finds(s, "40% increased Spell Damage"))
        self.assertFalse(finds(s, "15% increased Spell Damage while on Full Energy Shield"))
        s = self.build([(SPEED, 20)])
        self.assertTrue(finds(s, "25% increased Movement Speed"))
        self.assertFalse(finds(s, "Notable Passive Skills in Radius also grant 22% increased Movement Speed"))
        self.assertLess(len(self.build([(SPEED, 20)], classes=["Boots"])), len(s) + 12)  # with boots only their modifiers matter

    def test_every_modifier_can_be_found(self):
        for t, info in sb.everything().items():
            for least in (None, info["to"]):
                r = sb.build({"rows": [{"mods": [{"text": t, "min": least}]}]}, self.words)
                for value in ("{}", "{}(1-999)"):  # with and without its range
                    shown = [value.format(1 if t.startswith("Adds") and i == 0 else f"{least or 1:g}") for i in range(t.count("#"))]
                    line = re.sub("#", lambda m, left=shown: left.pop(0), t)  # noqa: B023 - used right here
                    self.assertTrue(r["unclear"] or finds(r["string"], line), (t, least, r["string"], line))

    def test_one_of_several_and_without(self):
        s = self.build([(FIRE, 30), (COLD, 30)], [(LIFE, None)])
        self.assertTrue(finds(s, "+31% to Cold Resistance", "+20 to maximum Life"))
        self.assertFalse(finds(s, "+31% to Cold Resistance"))
        self.assertFalse(finds(s, "+29% to Cold Resistance", "+20 to maximum Life"))
        self.assertIn('"!(', sb.build({"rows": [{"mods": [{"text": LIFE, "min": None}, {"text": REGEN, "min": None}], "not": True}]}, self.words)["string"])  # the ! is for all of it
        s = sb.build({"rows": [{"mods": [{"text": LIFE, "min": None}], "not": True}]}, self.words)["string"]
        self.assertTrue(finds(s, "+31% to Cold Resistance"))
        self.assertFalse(finds(s, "+20 to maximum Life"))

    def test_the_name_of_a_magic_item(self):
        """“ed at” of “increased Attack Speed” is also in “Focused Atlatl”: the end of one name and the beginning of the next. So is “age o” in “Carnage of Skill”, and “and b” of “Sand Blink” in “Grand Blade”."""
        pages = {**DATA["pages"], "Spears": {"normal": [["Focused", 1, 1, ["X"], "+(5-9) to Accuracy Rating"], ["Grand", 1, 1, ["X"], "+(5-9) to Strength"], ["of Skill", 2, 1, ["X"], "(5-9)% increased Attack Speed"], *mod("Gain (1-5) Rage on Melee Hit")]}}
        bases = {"Spears": [["Atlatl", 1, [], {}, []], ["Carnage", 1, [], {}, []], ["Blade", 1, [], {}, ["Grants Skill: Level 9 Sand Blink"]]]}
        with mock.patch.dict(DATA, pages=pages, bases=bases, loaded="names"):
            words = sb.Words()
            for text in ("#% increased Attack Speed", "Gain # Rage on Melee Hit", "Grants Skill: Level # Sand Blink"):
                s = sb.build({"rows": [{"mods": [{"text": text, "min": None}], "not": False}]}, words)["string"]
                self.assertEqual([finds(s, x) for x in (text.replace("#", "9"), "Focused Atlatl", "Focused Carnage of Skill", "Grand Blade")], [True, False, False, False], s)

    def test_reading_what_was_built(self):
        choice = {"classes": ["Rings", "Boots"], "rarities": ["Rare"], "level": 60, "rest": ["abc"],
                  "rows": [{"mods": [{"text": FIRE, "min": 25}, {"text": COLD, "min": 25}], "not": False}, {"mods": [{"text": LIFE, "min": None}], "not": True}]}
        s = sb.build(choice, self.words)["string"]
        self.assertEqual(sb.read(s, self.words), choice)
        self.assertEqual(sb.build(sb.read(s, self.words), self.words)["string"], s)

    def test_reading_a_foreign_string(self):
        c = sb.read(r'"y: (r|m)" "s: (ri|boo)" "!corrupted" "\d.+i" "fire res|cold res" "(broken"', self.words)
        self.assertEqual((c["rarities"], c["classes"]), (["Magic", "Rare"], ["Rings", "Boots"]))
        self.assertEqual([m["text"] for m in c["rows"][0]["mods"]], [FIRE, COLD])
        self.assertIn('"!corrupted"', c["rest"])
        self.assertIn('"(broken"', c["rest"])

    def test_items_that_are_not_wanted(self):
        """“!rare” became “no modifier about rare monsters”, and the new string found the rare items that were not wanted."""
        mods = [*DATA["pages"]["Bows"]["normal"], *mod("Projectiles deal 20% increased Damage against Rare Enemies", "Offerings have (10-20)% increased Maximum Life")]
        with mock.patch.dict(DATA["pages"], {"Bows": {"normal": mods}}), mock.patch.dict(DATA, loaded="more"):
            for term in ("!rare", '"!rarity: rare"', "!rings"):
                c = sb.read(f'{term} "fire res"', sb.Words())
                self.assertEqual((c["rest"], [[m["text"] for m in r["mods"]] for r in c["rows"]]), ([term], [[FIRE]]))
            self.assertEqual([r["not"] for r in sb.read('"!offerings have"', sb.Words())["rows"]], [True])

    def test_a_string_that_would_keep_the_app_busy_forever(self):
        """Every letter more takes twice as long, or one repetition after the other. In a process of its own: a single search cannot be interrupted."""
        program = ("import sys, test_search_builder as t; from unittest import mock\n"
                   "with mock.patch.object(t.gamedata, 'data', lambda: t.DATA): print(t.sb.read(sys.argv[1], t.sb.Words()))")
        for term in (r'"(.*)*x!"', r'"!(\w+\s?)+~"', '"(?:a|b|.*){2,}~"', '".*.*.*.*.*.*.*.*x!"', '"(.*)?(.*)?(.*)?(.*)?(.*)?(.*)?x!"', '"' + "[a-z ]*" * 9 + '~"', '"a{99999999999}"', '"' + "(" * 400 + "a" + ")" * 400 + '"',
                     '"notable(.*)*~"', '"notable.*.*.*.*.*.*.*.*~"', '"notable(.?){40}~"', '"notable' + "(.|a)" * 40 + '~"', '"notable(?=.*skills)(.|a)*~"'):  # only a long text has the first word
            r = subprocess.run([sys.executable, "-B", "-c", program, f'{term} "fire res"'], cwd=Path(__file__).parent, capture_output=True, text=True, timeout=10)
            self.assertIn(f"'rest': {[term]!r}", r.stdout, r.stderr)
            self.assertIn(FIRE, r.stdout)

    def test_many_of_them(self):
        """The limit is for the whole string."""
        start = time.thread_time()
        self.assertEqual(len(sb.read(" ".join(["notable.*.*.*.*.*.*.*.*~"] * 38), sb.Words())["rest"]), 38)
        self.assertLess(time.thread_time() - start, 2 * sb.ALL_TERMS)

    def test_a_harmless_repetition_is_shown(self):
        for term in (r'"(\d)+% to fire res"', '"to fire (res)+"', r'"\d\(.*\)*% to fire"', r'"\d+.*\d*.*% to fire res"'):
            c = sb.read(term, sb.Words())
            self.assertEqual(([[m["text"] for m in x["mods"]] for x in c["rows"]], c["rest"]), ([[FIRE]], []), term)

    def test_reading_one_thing_or_another(self):
        """Websites put everything a vendor should have into one term. Only the first kind of it was shown, and the rest was gone without a word."""
        for term in ("(ement speed|y: ra|to fire res)", "y: rare|ement speed", "item class: rings|to fire res", "item class: rings|rarity: rare", "ement speed|y: rare", "class: ri|ruby r", "item level: ([4-9]\\d)|y: rare"):
            self.assertEqual(sb.read(f'"{term}"', self.words), {"classes": [], "rarities": [], "level": 0, "rows": [], "rest": [f'"{term}"']}, term)
        for term, kind, there in (("ring", "classes", ["Rings"]), ("(ring|wand)", "classes", ["Rings", "Wands"]), ("y: (rare|magic)", "rarities", ["Magic", "Rare"]), ("item level: [4-9]\\d", "level", 40)):
            c = sb.read(f'"{term}"', self.words)
            self.assertEqual((c[kind], c["rest"]), (there, []), term)  # “Iron Ring” is no other word than “ring”

    def test_reading_a_word_that_every_item_has(self):
        """The game finds every item with “rarity”. It was shown as “increased Rarity of Items found”, and the new string only found items with this modifier."""
        with mock.patch.dict(DATA, pages={**DATA["pages"], "Amulets": {"normal": mod("(10-20)% increased Rarity of Items found")}}, loaded="rarity"):
            words = sb.Words()
            self.assertEqual((c := sb.read('"rarity"', words))["rest"], ['"rarity"'], c)
            self.assertEqual([[m["text"] for m in r["mods"]] for r in sb.read('"rarity of"', words)["rows"]], [["#% increased Rarity of Items found"]])

    def test_the_string_that_comes_out_finds_the_same(self):
        """A click only stood for some of the items: “fire” of a modifier was also in “Firestaff”, a piece of the second line was not on the items that only have this line, and “6 to” is the first
        of two numbers."""
        pages = {**DATA["pages"], "Staves": {"normal": mod("(10-20)% increased Rarity of Items found", "Bears roar / (5-9)% increased Cast Speed", "(5-9)% increased Cast Speed", "Adds (1-6) to (7-19) Chaos Damage")}}
        bases = {**DATA["bases"], "Staves": [["Rarity Staff", 1, [], {}, []], ["Speedy Twig", 1, [], {}, []]]}
        with mock.patch.dict(DATA, pages=pages, bases=bases, loaded="same"):
            words = sb.Words()
            for term, clicks in (("rarity of", 1), ("speed", 0), ("ed cast", 1), ("ovement s", 1), ("adds 6 to", 0), (r"adds \d to \d+ ch", 1), ("ds 1 to", 0), ("ing", 0), ("rings", 1), ("y staff", 0)):
                c = sb.read(f'"{term}"', words)
                self.assertEqual((len(c["rows"]) + len(c["classes"]) > 0, c["rest"]), (True, []) if clicks else (False, [f'"{term}"']), term)
            items = [["Item Class: " + sb.class_of(p), "Rarity: Rare", b[0]] for p, rows in bases.items() for b in rows]
            items += [["Item Class: " + sb.class_of(p), "Rarity: Rare", *re.sub(r"\(([\d.]+)-([\d.]+)\)", lambda m, n=n: m[n], m[-1]).split(" / ")] for p, d in pages.items() for m in d["normal"] if "[" not in m[-1] for n in (1, 2)]
            pieces, clicked = sorted({z[i:i + k].lower() for x in items for z in x for k in (4, 7, 11) for i in range(0, len(z) - k + 1, 3)}), 0
            for piece in pieces:
                term = f'"{re.escape(piece).replace(chr(92) + " ", " ")}"'
                c = sb.read(term, words)
                clicked += not c["rest"]
                out = sb.build(c, words)["string"]
                self.assertEqual([finds(out, *x) for x in items], [finds(term, *x) for x in items], f"{term} → {out}")
            self.assertGreater(clicked, len(pieces) / 5)

    def test_reading_a_number_with_an_upper_end(self):
        """This term finds +30 to +99, so it is no least value for a modifier that goes up to +119. Only those with fewer digits were shown."""
        with mock.patch.dict(DATA, pages={**DATA["pages"], "Amulets": {"normal": mod("+(30-61) to Spirit")}}, loaded="spirit"):
            words = sb.Words()
            for term, there in ((r"\+[3-9]\d to", None), (r"\+[3-9]\d to s", ["+# to Spirit"]), (r"\d\d to (max|sp)", [LIFE, "+# to Spirit"]), (r"\+[3-9]\d[( ].*to max", None)):
                c = sb.read(f'"{term}"', words)
                self.assertEqual(([m["text"] for r in c["rows"] for m in r["mods"]], c["rest"]), (there, []) if there else ([], [f'"{term}"']), term)

    def test_reading_an_exact_number(self):
        """“+18 to” finds nothing with +19. Only the modifier that ends at 18 was shown, as “from 18”, and the others were gone."""
        with mock.patch.dict(DATA, pages={**DATA["pages"], "Amulets": {"normal": mod("+(9-18) to Spirit")}}, loaded="exact"):
            words = sb.Words()
            for term, there in ((r"\+18 to", None), (r"\+18 to s", ["+# to Spirit"]), (r"\+17 to s", None)):
                c = sb.read(f'"{term}"', words)
                self.assertEqual(([m["text"] for r in c["rows"] for m in r["mods"]], c["rest"]), (there, []) if there else ([], [f'"{term}"']), term)

    def test_reading_a_span_of_numbers(self):
        """“2\\d” finds +20 to +29. Only the modifier that ends there was shown, and a click also stands for the values between “9\\d” and “11\\d”."""
        with mock.patch.dict(DATA, pages={**DATA["pages"], "Amulets": {"normal": mod("+(9-27) to Spirit", "+(11-650) to Accuracy Rating")}}, loaded="span"):
            words = sb.Words()
            for term, there in ((r"\+2\d to", None), (r"\+2\d to s", ("+# to Spirit", 20)), (r"\+(9|11)\d to max", None), (r"\+(9|1\d)\d to max", (LIFE, 90)), (r"\+4\d to acc", None)):
                c = sb.read(f'"{term}"', words)
                self.assertEqual(([(m["text"], m["min"]) for r in c["rows"] for m in r["mods"]], c["rest"]), ([there], []) if there else ([], [f'"{term}"']), term)
            for least in (330, 501, 649):  # every value is tried, not only every second one
                s = sb.build({"rows": [{"mods": [{"text": "+# to Accuracy Rating", "min": least}], "not": False}]}, words)["string"]
                self.assertEqual(sb.read(s, words)["rows"][0]["mods"][0]["min"], least)

    def test_reading_something_no_click_can_stand_for(self):
        """The app does not know the names of unique items. “rare|mageblood” became “rare”, and the new string found the belt no longer."""
        for term in ("y: rare|mageblood", "s: ring|astramentis", "(to fire res|to cold res|ventor)", r"ement speed|quality: \+20", "to max|(fire|xyz) res", "!(to max|mageblood)"):
            self.assertEqual(sb.read(f'"{term}"', self.words), {"classes": [], "rarities": [], "level": 0, "rows": [], "rest": [f'"{term}"']}, term)
        c = sb.read(r'"([3-9]\d|\d\d\d)% to (fire|cold) res"', self.words)  # a number no item has is only a number
        self.assertEqual(([(m["text"], m["min"]) for m in c["rows"][0]["mods"]], c["rest"]), ([(FIRE, 30), (COLD, 30)], []))
        for term in ("y: rare|mage[^0-9]lood", r"to max|quality: \+[1-2]0[^0]"):  # a sign that may be everything but a certain number says nothing about the word around it
            self.assertEqual(sb.read(f'"{term}"', self.words)["rest"], [f'"{term}"'], term)

    def test_reading_a_number_that_no_item_has(self):
        """“1..% to fire res” finds nothing, because no item has that much. Next to something else it was gone without a word."""
        for term in ("to maximum life|1..% to fire res", r"to maximum life|[89]\d% to fire res", "(6.|7.)% to cold res|ement speed"):
            self.assertEqual(sb.read(f'"{term}"', self.words), {"classes": [], "rarities": [], "level": 0, "rows": [], "rest": [f'"{term}"']}, term)
        c = sb.read('"([1-9]..|[34].)% to fire res"', self.words)  # here the click for the other half stands for it as well
        self.assertEqual(([(m["text"], m["min"]) for r in c["rows"] for m in r["mods"]], c["rest"]), ([(FIRE, 30)], []))
        with mock.patch.dict(DATA, pages={**DATA["pages"], "Amulets": {"normal": mod("(10-20)% increased Damage during any Flask Effect")}}, loaded="during"):
            c = sb.read(r'"ring|[6-9]\d% increased damage"', sb.Words())  # “during” has the word of the class in it, but only the class is shown
            self.assertEqual((c["classes"], c["rest"]), ([], [r'"ring|[6-9]\d% increased damage"']))
        german = sb.Words(Other(known={LIFE: "+# zu maximalem Leben", FIRE: ["+#% zu Feuerwiderstand", "+#% zu Widerstand gegen Feuer"]}))
        for term, there in (("lem leben|gen feuer", None), ("lem leben|feuerw", [FIRE, LIFE]), ("feuerw|gen feuer", [FIRE])):  # only the first of two spellings is ever shown
            c = sb.read(f'"{term}"', german)
            self.assertEqual(([m["text"] for r in c["rows"] for m in r["mods"]], c["rest"]), (there, []) if there else ([], [f'"{term}"']), term)

    def test_reading_numbers_of_three_digits(self):
        """The part “1..” found none of the lines a click can stand for, because their numbers had two digits. So the whole term stayed as it was."""
        for term, there in ((r"([6-9].|1..)% increased physical", ("#% increased Physical Damage", 60)), (r"([1-9]..|[89].) to maximum life", (LIFE, 80)), (r"([2-9]\d|1\d\d)[.\d]* life reg", ("# Life Regeneration per second", 20))):
            c = sb.read(f'"{term}"', self.words)
            self.assertEqual(([(m["text"], m["min"]) for r in c["rows"] for m in r["mods"]], c["rest"]), ([there], []), term)

    def test_another_language(self):
        class German(Other):
            words = {"ITEM_CLASS": "Gegenstandsklasse: ", "RARITY": "Seltenheit: ", "ITEM_LEVEL": "Gegenstandsstufe: ", "RARITY_RARE": "Selten"}
            local_classes, data = {"Rings": "Ringe"}, {"tags": {"Feuer": "Fire"}}
            known = {FIRE: "+#% zu Feuerwiderstand", COLD: "+#% zu Kältewiderstand", SPEED: "#% erhöhte Bewegungsgeschwindigkeit", REGEN: REGEN}  # noqa: RUF012
        w = sb.Words(German())
        r = sb.build({"classes": ["Rings"], "rarities": ["Rare"], "rows": [{"mods": [{"text": FIRE, "min": 30}]}, {"mods": [{"text": LIFE, "min": None}]}]}, w)
        self.assertTrue(finds(r["string"], "Gegenstandsklasse: Ringe", "Seltenheit: Selten", "+30% zu Feuerwiderstand"))
        self.assertFalse(finds(r["string"], "Gegenstandsklasse: Ringe", "Seltenheit: Selten", "+30% zu Kältewiderstand"))
        self.assertEqual(r["unknown"], [LIFE])  # never an English word in a German search
        r = sb.build({"rows": [{"mods": [{"text": REGEN, "min": None}]}]}, w)
        self.assertEqual((finds(r["string"], "12.5 Life Regeneration per second"), r["unknown"]), (True, []))  # but the game has a few lines in English there, too

    def test_the_other_lines_in_another_language(self):
        class German(Other):
            words = {"ITEM_CLASS": "Gegenstandsklasse: ", "RARITY": "Seltenheit: ", "ITEM_LEVEL": "Gegenstandsstufe: ", "LEVEL": "Stufe", "STR": ["Stärke", "Str"], "DEX": ["Geschick", "Ges"], "INT": ["Intelligenz", "Int"]}
            local_labels = {"Physical Damage": "Physischer Schaden:", "Requires": "Erfordert:"}  # noqa: RUF012
            known = {"#% increased Physical Damage": "#% mehr physischer Schaden", LIFE: "# erfordert"}  # noqa: RUF012
        w = sb.Words(German())
        self.assertIn("Physischer Schaden: #-#", w.properties)
        self.assertIn("Erfordert: Stufe #, # Str, # Ges, # Int", w.properties)
        self.assertNotIn("Physical Damage: #-#", w.properties)
        # every weapon has its damage and its level in the same words as these modifiers
        for t, line in (("#% increased Physical Damage", "15(10-19)% mehr physischer Schaden"), (LIFE, "50(41-55) erfordert")):
            s = sb.build({"rows": [{"mods": [{"text": t, "min": None}]}]}, w)["string"]
            self.assertTrue(finds(s, line), s)
            self.assertFalse(finds(s, "Physischer Schaden: 12-24", "Erfordert: Stufe 28, 60 Str"), s)

    def test_the_skill_of_an_item(self):
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(("Lightning Bolts deal #% increased Damage", "#% increased Damage"))):
            s = sb.modifier(sb.Words(), "Lightning Bolts deal #% increased Damage")
        self.assertTrue(re.search(s, "Lightning Bolts deal 12% increased Damage", re.I), s)
        self.assertFalse(re.search(s, "Grants Skill: Level 9 Lightning Bolt", re.I), s)

    def test_the_skill_that_a_weapon_grants(self):
        """The data of a sceptre say “Grants Skill: Discipline”, but the item shows a level: “Grants Skill: Level 12 Discipline”. In other languages it can stand behind the name."""
        bases = {"Sceptres": ["Grants Skill: Discipline"], "Amulets": ["Grants Skill: Level 11 Blink"], "Spears": ["Grants Skill: Spear Throw"], "Wands": ["Grants Skill: Bone Blast"]}
        gems = {f"SkillGem{n.replace(' ', '')}": n for n in ("Discipline", "Blink", "Sand Blink", "Spear Throw", "Bone Blast", "Lightning Bolt")}
        discipline, blink, throw, blast = "Grants Skill: Discipline", "Grants Skill: Level # Blink", "Grants Skill: Spear Throw", "Grants Skill: Bone Blast"
        with mock.patch.dict(DATA, bases={p: [[f"Base of {p}", 1, [], {}, i]] for p, i in bases.items()}, loaded="skills"), mock.patch.dict(NAMES, gems=gems):
            for t, right, wrong in ((discipline, "Grants Skill: Level 12 Discipline", "Grants Skill: Level 9 Lightning Bolt"), (blink, "Grants Skill: Level 11 Blink", "Grants Skill: Level 7 Sand Blink"),
                                    (throw, "Grants Skill: Spear Throw", "Grants Skill: Level 9 Lightning Bolt")):
                s = sb.build({"rows": [{"mods": [{"text": t}]}]}, sb.Words())["string"]
                self.assertEqual((finds(s, right), finds(s, wrong)), (True, False), s)
                self.assertEqual([m["text"] for r in sb.read(s, sb.Words())["rows"] for m in r["mods"]], [t], s)  # it comes back as the click it was made of
            s = sb.build({"rows": [{"mods": [{"text": blink, "min": 12}]}]}, sb.Words())["string"]
            self.assertEqual([finds(s, f"Grants Skill: Level {n} Blink") for n in (9, 11, 12, 20)], [False, False, True, True], s)

            words = sb.Words(Other(known={"Grants Skill: Level # Discipline": "Gewährt: Disziplin Stufe #", "Grants Skill: Level # Blink": "Gewährt: Blinzeln Stufe #",
                                          "Grants Skill: Level # Sand Blink": "Gewährt: Sandblinzeln Stufe #", "Grants Skill: Spear Throw": "Gewährt: Speerwurf"}))
            words.skill_label = "Gewährt: "
            r = sb.build({"rows": [{"mods": [{"text": t}]} for t in (discipline, blink, throw, blast)]}, words)
            self.assertEqual(r["unknown"], [blast])  # no source has a name for it
            self.assertEqual(words.modifier(discipline), "Gewährt: Disziplin")
            for t, right in ((discipline, "Gewährt: Disziplin Stufe 12"), (discipline, "Gewährt: Stufe 12 Disziplin"), (blink, "Gewährt: Blinzeln Stufe 11"), (throw, "Gewährt: Speerwurf")):
                s = sb.build({"rows": [{"mods": [{"text": t}]}]}, words)["string"]
                self.assertTrue(finds(s, right), (s, right))
                self.assertFalse(finds(s, "Gewährt: Sandblinzeln Stufe 7"), s)

    def test_the_skills_of_unique_items(self):
        """“Spirits of Solerai” also found “Spirits of Ngamahu”. The data have the skill of a unique item only as “Spirit of Ngamahu”, and in other languages only its name, not the line."""
        solerai, conduit = "Grants Skill: Level # Spirits of Solerai", "Grants Skill: Conduit"
        gems = {f"SkillGem{n.replace(' ', '')}": n for n in ("Spirits of Solerai", "Spirit of Ngamahu", "Conduit", "Conduit of the Stormy Seas", "Lightning Conduit", "Skeletal Warrior")}
        bases = {"Amulets": [["Amulet", 1, [], {}, ["Grants Skill: Level 11 Spirits of Solerai"]]], "Wands": [["Wand", 1, [], {}, ["Grants Skill: Conduit"]]], "Sceptres": [["Rattling Sceptre", 1, [], {}, ["Grants Skill: Skeletal Warrior"]]]}
        with mock.patch.dict(DATA, bases=bases, loaded="unique skills"), mock.patch.dict(NAMES, gems=gems):
            one = lambda t, words: sb.build({"rows": [{"mods": [{"text": t}]}]}, words)  # noqa: E731
            r = one(solerai, sb.Words())
            self.assertEqual((finds(r["string"], "Grants Skill: Level 11 Spirits of Solerai"), finds(r["string"], "Grants Skill: Level 11 Spirits of Ngamahu"), r["also"]), (True, False, []))
            r = one(conduit, sb.Words())
            self.assertEqual([finds(r["string"], f"Grants Skill: {x}") for x in ("Level 9 Conduit", "Conduit", "Level 9 Lightning Conduit", "Conduit of the Stormy Seas")], [True, True, False, False], r)
            self.assertTrue(finds(one("Grants Skill: Skeletal Warrior", sb.Words())["string"], "Grants Skill: Level 4 Skeletal Warrior Minion"), "the same skill")

            chinese = Other(known={"Grants Skill: Level # Conduit": "賦予技能: 等級 # 導雷", solerai: "賦予技能: 等級 # 索拉萊之魂"})
            chinese.shown = lambda t: {"Lightning Conduit": "導雷", "Spirit of Ngamahu": "索拉馬乎之魂"}.get(t, t)
            chinese.granted = lambda skill: [(z.split("# ")[1], z) for z in chinese.options(f"Grants Skill: Level # {skill}")]
            words = sb.Words(chinese)
            words.skill_label = "賦予技能: "
            self.assertFalse(finds(one(solerai, words)["string"], "賦予技能: 等級 11 索拉馬乎之魂"))
            self.assertEqual(one(conduit, words)["also"], ["導雷 (Lightning Conduit)"], "nobody can only look for one of them, so the page says it")

    def test_the_level_of_a_skill_on_either_side_of_its_name(self):
        """The sources do not agree where another language writes it, and for many skills only one of the lines is known."""
        t, line = "Grants Skill: Level # Lightning Arrow", "Gewährt Fertigkeit: {}".format
        both = {"Lightning Arrow": [("Blitzpfeil", line("Stufe # Blitzpfeil")), ("Blitzpfeil", line("Blitzpfeil Stufe #"))], "Lightning Bolt": [("Blitzschlag", line("Blitzschlag Stufe #"))]}
        words = sb.Words(Other(granted=lambda skill: both.get(skill, []), known={t: [z for _, z in both["Lightning Arrow"]]}))
        with mock.patch.dict(NAMES["gems"], SkillGemLightningArrow="Lightning Arrow"), mock.patch.object(sb, "modifiers", lambda wanted=(): {t: {}}), \
                mock.patch.object(sb, "everything", lambda: {t: {"whole": True, "from": 1, "to": 20}}):
            s = sb.modifier(words, t, 3)
            shown = sb.read(f'"{s}"', words)
        for z, want in (("Stufe 14 Blitzpfeil", True), ("Blitzpfeil Stufe 14", True), ("Stufe 2 Blitzpfeil", False), ("Stufe 14 Blitzschlag", False), ("Blitzschlag Stufe 14", False)):
            self.assertEqual(bool(re.search(s, line(z), re.I)), want, (s, z))
        self.assertEqual([m["text"] for r in shown["rows"] for m in r["mods"]], [t], s)

    def test_a_sharp_s(self):
        """“Todesstoß” became “esstoss$”, which is on no item."""
        known = {"Culling Strike": "Todesstoß", "Culling Strike against Unique Enemies": "Todesstoß gegen einzigartige Gegner"}
        words = sb.Words(Other(known=known))
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(known)), mock.patch.object(sb, "everything", lambda: {t: {"whole": True, "from": 1, "to": 9} for t in known}):
            s = sb.modifier(words, "Culling Strike")
        self.assertEqual([bool(re.search(s, z, re.I)) for z in known.values()], [True, False], s)

    def test_a_skill_behind_a_wide_colon(self):
        """In Chinese “賦予技能: 等級 # 釋放” and “賦予技能：釋放”. The expression began with the blank."""
        t, rows = "Grants Skill: Level # Unleash", [("釋放", "賦予技能: 等級 # 釋放"), ("釋放", "賦予技能：釋放")]
        words = sb.Words(Other(granted=lambda skill: rows if skill == "Unleash" else [], known={t: [z for _, z in rows]}))
        with mock.patch.dict(NAMES["gems"], SkillGemUnleash="Unleash"), mock.patch.object(sb, "modifiers", lambda wanted=(): {t: {}}), mock.patch.object(sb, "everything", lambda: {t: {"whole": True, "from": 1, "to": 20}}):
            s = sb.modifier(words, t)
        self.assertEqual([bool(re.search(s, z)) for z in ("賦予技能: 等級 11 釋放", "賦予技能：釋放", "賦予技能：分解")], [True, True, False], s)

    def test_one_of_two_skills_with_the_level_on_either_side(self):
        line, skills = "Gewährt Fertigkeit: {}".format, {"Discipline": "Disziplin", "Malice": "Bosheit"}
        both = {n: [(z, line(f"Stufe # {z}")), (z, line(f"{z} Stufe #"))] for n, z in skills.items()}
        rows = {f"Grants Skill: Level # {n}": {"whole": True, "from": 1, "to": 20} for n in skills}
        words = sb.Words(Other(granted=lambda skill: both.get(skill, []), known={t: [z for _, z in both[t.split("# ")[1]]] for t in rows}))
        with mock.patch.dict(NAMES["gems"], {f"SkillGem{n}": n for n in skills}), mock.patch.object(sb, "modifiers", lambda wanted=(): rows), mock.patch.object(sb, "everything", lambda: rows):
            s = sb.build({"rows": [{"mods": [{"text": t, "min": 11} for t in rows]}]}, words)["string"]
        for name in skills.values():
            for n, want in ((11, True), (19, True), (4, False)):
                self.assertEqual([finds(s, line(z)) for z in (f"Stufe {n} {name}", f"{name} Stufe {n}")], [want, want], (s, n))

    def test_what_several_expressions_have_in_common(self):
        for options, text in ((["% to fire", "% to cold"], "% to (fire|cold)"), (["1.*a|a.*1", "1.*b|b.*1"], "1.*a|a.*1|1.*b|b.*1"), (["(1|2)% to fire|x", "(1|2)% to cold"], "(1|2)% to fire|x|(1|2)% to cold"),
                              (["a\\|bc", "a\\|bd"], "a\\|b(c|d)"), (["[|(]% to fire", "[|(]% to cold"], "[|(]% to (fire|cold)"), (["a|b"], "a|b"), ([], "")):
            with self.subTest(options):
                self.assertEqual(sb.join(options), text)

    def not_in(self, t: str, right: str, *wrong: str, words=None, others: tuple = ()):
        """The search for this modifier finds this line of an item and none of the other ones."""
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys((t, *others))):
            s = sb.modifier(words or sb.Words(), t)
        self.assertEqual([z for z in (right, *wrong) if s and re.search(s, z, re.I)], [right], s)

    def test_what_every_flask_and_jewel_says(self):
        for t, line in (("Life over time", "Recovers 788 (augmented) Life over 4 Seconds"), ("Charges on use", "Consumes 10 of 75 Charges on use"), ("Currently", "Currently has 75 Charges"),
                        ("Hold charges", "Right click to drink. Can only hold charges while in belt. Refill at Wells or by killing monsters."), ("Lasts", "Lasts 3 Seconds"),
                        ("Place into", "Place into an allocated Jewel Socket on the Passive Skill Tree. Right click to remove from the Socket."), ("Used automatically", "Used automatically when condition is met."),
                        ("Runic Ward", "Runic Ward: 550"), ("Item", "Fractured Item"), ("Modifiable", "Unmodifiable"), ("Throw Time", "Throw Time: 0.80 Sec"), ("Proximity", "Detonation Type: Proximity")):
            with self.subTest(t):
                self.not_in(t, t, line)

    def test_what_stands_above_a_modifier(self):
        above = '{ Fractured Suffix Modifier "of Skill" (Tier: 5) — Attack, Speed }'
        self.not_in("Block, Speed and Life", "Block, Speed and Life", above, "{ Prefix Modifier — Life, Speed }")
        self.not_in("#% increased Surrounded Area", "12% increased Surrounded Area", above)
        lines = ("Fix # Life lost", "Fix # Mana", "Gain # Life lost")
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(lines)), mock.patch.object(sb, "everything", lambda: {lines[0]: {"whole": False, "from": 1, "to": 9.5}}):
            s = sb.modifier(sb.Words(), lines[0], 3)
        self.assertEqual([bool(re.search(s, z, re.I)) for z in ("Fix 3.5(1-9.5) Life lost", '{ Prefix Modifier "Vampiric" (Tier: 3) — Life, Attack }')], [True, False], s)
        german = Other(data={"tags": {"Mana": "Mana", "Angriff": "Attack"}}, known={"Mana, Life": "Mana, Leben"}, words={"SUFFIX": "Suffix-Modifikator", "FRACTURED": "Brüchig"})
        self.not_in("Mana, Life", "Mana, Leben", "{ Präfix — Mana, Angriff }", "{ Präfix — Angriff, Mana }", words=sb.Words(german))

    def test_a_modifier_with_two_texts(self):
        """The texts of the game have two German lines for this one, both are in use."""
        t, first, second = "#% increased Armour, Evasion and Energy Shield", "#% erhöhte Rüstung, Ausweichen und Energieschild", "#% erhöhte Rüstung, Ausweichwert und Energieschild"
        words = sb.Words(Other(known={t: [first, second], "#% increased Armour": "#% erhöhte Rüstung", COLD: ["+#% zu Kältewiderstand", "+#% Widerstand gegen Kälte"], LIFE: "+# zu Kälte"}))
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys((t, "#% increased Armour", COLD, LIFE))), mock.patch.object(sb, "everything", lambda: {t: {"whole": True, "from": 6, "to": 100}}):
            for least in (None, 30):
                s = sb.modifier(words, t, least)
                for z in (first, second):
                    self.assertEqual([bool(re.search(s, z.replace("#", n), re.I)) for n in ("12(6-20)", "45(41-50)", "100")], [not least, True, True], (s, z))
                self.assertFalse(re.search(s, "45(41-50)% erhöhte Rüstung", re.I), s)
            s = sb.modifier(words, LIFE)  # and no other search finds the second line of a modifier
            self.assertEqual([bool(re.search(s, z, re.I)) for z in ("+12 zu Kälte", "+12% zu Kältewiderstand", "+12% Widerstand gegen Kälte")], [True, False, False], s)

    def test_a_modifier_of_several_lines(self):
        """Every language breaks it somewhere else, so its lines are only known together."""
        both, bleeding = "Hits with this Weapon inflict Corrupted Blood on / Hit equal to (21-37)% of Damage dealt", "Hits with this Weapon inflict Bleeding"
        words = sb.Words(Other(known={"Hits with this Weapon inflict Corrupted Blood on\nHit equal to #% of Damage dealt": "Treffer mit dieser Waffe verursachen bei Treffer\nverderbtes Blut in Höhe von #%",
                                      bleeding: "Treffer mit dieser Waffe verursachen Blutung", "Corrupted Blood cannot be inflicted on you": "Verderbtes Blut kann nicht verursacht werden"}))
        lines = ("Treffer mit dieser Waffe verursachen bei Treffer", "verderbtes Blut in Höhe von 27(21-37)%")
        with mock.patch.dict(DATA, bases={"Daggers": [["Ritual Dagger", 78, [], {}, [both]]]}, loaded="lines"):
            self.not_in(bleeding, "Treffer mit dieser Waffe verursachen Blutung", *lines, words=words)
            self.not_in("Corrupted Blood cannot be inflicted on you", "Verderbtes Blut kann nicht verursacht werden", *lines, words=words)

    def test_a_modifier_with_a_line_break_in_another_language(self):
        """The game looks at every line of an item alone. An expression over both lines finds nothing, so only the line with the value counts."""
        t, local = "Ambushing Hits inflict Corrupted Blood equal to #% of Damage", ["매복 명중이 명중 시 준 피해의", "#%와 동일한 타락한 피 유발"]
        bleeding, words = "Ambushing Hits inflict Bleeding", sb.Words(Other(known={t: "\n".join(local), "Ambushing Hits inflict Bleeding": "매복 명중이 명중 시 출혈 유발"}))
        with mock.patch.dict(DATA, pages={"Helmets_int": {"normal": mod(bleeding), "bloodmark": mod(t.replace("#", "(30-50)"))}}, loaded="break"):
            for least in (None, 40):
                s = sb.build({"rows": [{"mods": [{"text": t, "min": least}]}]}, words)["string"]
                self.assertEqual([finds(s, local[0], local[1].replace("#", n)) for n in ("42(30-50)", "31(30-50)")], [True, not least], s)
                self.assertFalse(finds(s, "매복 명중이 명중 시 출혈 유발"), s)
                self.assertEqual([[(m["text"], m["min"]) for m in r["mods"]] for r in sb.read(s, words)["rows"]], [[(t, least)]], s)
            s = sb.build({"rows": [{"mods": [{"text": bleeding, "min": None}]}]}, words)["string"]
            self.assertFalse(finds(s, local[0], local[1].replace("#", "42(30-50)")), s)  # its other line is still one that must not be found

    def test_a_text_that_only_exists_with_its_number(self):
        t = "Gain # Tailwind after expending a total of 10 Combo"
        german = Other(known={t.replace("#", "1"): "Erhaltet 1 Rückenwind, nachdem ihr 10 Kombo verbraucht habt", "Gain # Tailwind when you Dodge": "Erhaltet # Rückenwind beim Ausweichen"})
        with mock.patch.object(sb, "everything", lambda: {t: {"whole": True, "from": 1, "to": 3}}):
            self.assertFalse(sb.Words(german).known(t))  # with another number it could be another text
        with mock.patch.object(sb, "everything", lambda: {t: {"whole": True, "from": 1, "to": 1}}):
            self.not_in(t, "Erhaltet 1 Rückenwind, nachdem ihr 10 Kombo verbraucht habt", "Erhaltet 1 Rückenwind beim Ausweichen", words=sb.Words(german), others=("Gain # Tailwind when you Dodge",))

    def test_a_value_at_the_end_of_the_line(self):
        """In Korean and Thai the value stands behind the text, and nothing has to follow it."""
        words = sb.Words(Other(known={"+# to Strength": "힘 +#", "+# to all Strength": "모든 힘 +#"}))
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(("+# to Strength", "+# to all Strength"))):
            s = sb.modifier(words, "+# to Strength")
        self.assertEqual([bool(re.search(s, z)) for z in ("힘 +10", "힘 +10(8-12)", "모든 힘 +10", "모든 힘 +10(8-12)")], [True, True, False, False], s)

    def test_lines_that_are_nearly_the_same(self):
        """In some languages a line is so short, or so much like another one, that only the text directly next to its value or the end of the line makes the difference."""
        cases = (  # the line that is meant, then others
            ("+#%火焰抗性", "+#%最大火焰抗性", "傷害穿透#%火焰抗性", "召喚物+#%火焰抗性"),
            ("방어도 #% 증가", "방어도 및 회피 #% 증가", "장착한 갑옷으로 얻는 방어도 #% 증가", "방어도 #% 감소"),
            ("เพิ่มความเสียหาย #%", "เพิ่มความเสียหาย #% ขณะที่คุณมี โทเทม", "เพิ่มความเสียหาย เวท #%", "เพิ่มความเสียหาย โจมตี #%"),
            ("Small Skills in Radius also grant #% increased Armour", "Small Skills in Radius also grant Break #% increased Armour", "Small Skills in Radius also grant #% increased Life",
             "Notable Skills in Radius also grant #% increased Armour", "#% increased Armour"),
            ("-# Prefix Modifier allowed", "+# Prefix Modifier allowed", "-# Prefix Modifiers allowed", "-# Suffix Modifier allowed"),
            ("#% de vie régénérée par seconde", "# de vie régénérée par seconde", "Les talents octroient également #% de vie régénérée par seconde"),
            ("撲殺", "撲殺傳奇敵人", "撲殺弱者"))
        for line, *others in cases:
            # known as “mine”, “other 0”, …: only the words of the language count
            words = sb.Words(Other(known={"mine #": line, **{f"other {n} #": z for n, z in enumerate(others)}}))
            for least in (None, 30, 150) if "#" in line else (None,):  # 150 is more than there is: then nothing may be found
                with self.subTest(line, least=least), mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(words.d.known)), \
                        mock.patch.object(sb, "everything", lambda: {"mine #": {"whole": True, "from": 1, "to": 100}}):
                    s = sb.modifier(words, "mine #", least)
                    self.assertIsNotNone(s)
                    for value in ("7", "7(5-40)", "42", "42(31-50)", "100(1-100)", "150", "160(101-200)"):
                        self.assertEqual(bool(re.search(s, line.replace("#", value), re.I)), not least or int(value.partition("(")[0]) >= least, (s, value))
                        self.assertEqual([z for z in others if re.search(s, z.replace("#", value), re.I)], [], (s, value))

    def test_the_same_line_with_a_certain_number(self):
        """English has “Loads an additional bolt” and “Loads # additional bolts”. In Korean that is one line, so a search for it may find both."""
        words = sb.Words(Other(known={"Loads an additional bolt": "볼트 1개 추가 장전", "Loads # additional bolts": "볼트 #개 추가 장전", "Loads # additional arrows": "화살 #개 추가 장전"}))
        for t in ("Loads an additional bolt", "Loads # additional bolts"):
            self.not_in(t, "볼트 1개 추가 장전", "화살 1개 추가 장전", words=words, others=tuple(words.d.known))

    def test_two_modifiers_with_the_same_words(self):
        """English has “Leech #% …” on rings and “Leeches #% …” on weapons, in Korean both are the same line. The one on weapons has two digits."""
        ring, weapon, line = "Leech #% of Physical Attack Damage as Life", "Leeches #% of Physical Damage as Life", "물리 공격 피해의 #%를 생명력으로 흡수"
        both = {ring: {"whole": False, "from": 3, "to": 9.9, "classes": ["Rings"]}, weapon: {"whole": False, "from": 6, "to": 20, "classes": ["Bows"]}}
        with mock.patch.object(sb, "everything", lambda: both):
            words = sb.Words(Other(known={ring: line, weapon: line}))
            for t in both:
                s = sb.modifier(words, t, 4)
                self.assertEqual([bool(re.search(s, line.replace("#", n))) for n in ("3.5(3-4.9)", "4(3-4.9)", "9.9", "12.5(10-15)", "20")], [False, True, True, True, True], (t, s))
                self.assertEqual({m["text"]: m["min"] for m in sb.read(f'"{s}"', words)["rows"][0]["mods"]}, {ring: 4, weapon: 4})
            self.assertFalse(re.search(sb.modifier(words, ring, 4, wanted=("Rings",)), line.replace("#", "12")))  # there is none on a ring, so the shorter expression is enough

    def test_a_number_of_the_text_can_be_the_value_of_another_line(self):
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(("Also: 1 bolt", "Arrows also: # shots", "Also: a bolt"))), mock.patch.object(sb.Words, "properties", []):
            s = sb.modifier(sb.Words(), "Also: 1 bolt")
        self.assertTrue(re.search(s, "Also: 1 bolt", re.I), s)
        self.assertFalse(re.search(s, "Arrows also: 1 shots", re.I), s)

    def test_two_values_in_another_language(self):
        french = Other(known={"Adds # to # Fire Damage": "Ajoute # à # Dégâts de Feu", "#% as Fire Damage": "Ajoute #% des Dégâts de Feu"})
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(("Adds # to # Fire Damage", "#% as Fire Damage"))), mock.patch.object(sb.Words, "properties", []):
            s = sb.modifier(sb.Words(french), "Adds # to # Fire Damage")
        self.assertEqual([bool(re.search(s, z, re.I)) for z in ("Ajoute 12(10-15) à 23(20-30) Dégâts de Feu", "Ajoute 12(10-15)% des Dégâts de Feu")], [True, False], s)

    def test_a_dot_of_the_text_stands_for_every_character(self):
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(("Gain rage.", "Gain rage", "Rages"))), mock.patch.object(sb.Words, "properties", []):
            s = sb.modifier(sb.Words(), "Gain rage.")
        self.assertEqual([bool(re.search(s, z, re.I)) for z in ("Gain rage.", "Gain rage", "Rages")], [True, False, False], s)

    def test_any_value_behind_a_sign(self):
        """If only the sign in front of the value makes the difference, the value can still have several digits."""
        with mock.patch.object(sb, "modifiers", lambda wanted=(): dict.fromkeys(("+# Life", "Gain # Life"))), mock.patch.object(sb.Words, "properties", []):
            s = sb.modifier(sb.Words(), "+# Life")
            for line in ("+7 Life", "+7(5-9) Life", "+12 Life", "+118(103-127) Life"):
                self.assertTrue(re.search(s, line, re.I), (s, line))
            self.assertFalse(re.search(s, "Gain 12(10-15) Life", re.I), s)
            with mock.patch.object(sb, "everything", lambda: {"+# Life": {"whole": True, "to": 150}}):
                s = sb.modifier(sb.Words(), "+# Life", 7)
            self.assertEqual([bool(re.search(s, f"+{n}(1-150) Life", re.I)) for n in (6, 7, 12, 118)], [False, True, True, True], s)
            with mock.patch.object(sb, "everything", lambda: {"+# Life": {"whole": False}}):
                s = sb.modifier(sb.Words(), "+# Life")
            for line in ("+7 Life", "+12.5(10.5-13) Life", "+3,75 Life"):
                self.assertTrue(re.search(s, line, re.I), (s, line))

    def test_suggestions(self):
        s = {x["name"]: x["choice"] for x in sb.suggestions(["cold"], ["Wands", "Shields"], ["spells"], 10, [{"slot": "Ring 1", "values": ["+21% to Fire Resistance", "something else"]}])}
        self.assertEqual(list(s), ["Resistances you need", "Weapon for your build", "Faster boots", "Guide: Ring"])
        self.assertEqual([m["text"] for m in s["Resistances you need"]["rows"][0]["mods"]], [COLD])
        self.assertEqual(s["Weapon for your build"]["classes"], ["Wands"])
        self.assertEqual(s["Faster boots"]["rows"][0]["mods"], [{"text": SPEED, "min": 15}])
        self.assertEqual(s["Guide: Ring"]["rows"][0]["mods"], [{"text": FIRE, "min": None}])
        self.assertEqual(sb.suggestions([], [], [], 35, []), [])


class Server(unittest.TestCase):
    def test_names_of_gems_count_at_once(self):
        """They come with the first build that is read in, and by then the app has made search strings already."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gamedata, "DIR", Path(folder)), mock.patch.object(gamedata, "data", lambda: DATA), mock.patch.object(server, "language_of_game", lambda: "en"):
            before = server.search_words()
            self.assertNotIn("lightning bolt", before.lines())
            self.assertIs(server.search_words(), before, "nothing new")
            gamedata._write("names.json", NAMES)
            self.assertIn("lightning bolt", server.search_words().lines())

    def test_a_long_string_stays_whole(self):
        """It was cut after 250 characters without a word, in the middle of a term. That is more than the search field takes, but the player has to decide what to leave out."""
        web, long = server.SingleServer(("127.0.0.1", 0), server.Handler), " ".join(f'"abc{n:03}"' for n in range(40))
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)

        def post(to="searches", **data):
            request = urllib.request.Request(f"http://127.0.0.1:{web.server_address[1]}/api/{to}", json.dumps(data).encode(), {"X-Token": server.TOKEN})
            with urllib.request.urlopen(request, timeout=10) as r:
                return json.load(r)
        with (tempfile.TemporaryDirectory() as folder, mock.patch.object(server, "C", server.Paths(Path(folder))), mock.patch.object(server, "language_of_game", lambda: "en"),
              mock.patch.dict(server.STATUS, port=web.server_address[1]), mock.patch.object(server, "ask_ai", lambda *a, **k: {"answer": json.dumps({"name": "x", "string": long})}),
              mock.patch.object(server, "context", lambda *a: ""), mock.patch.object(gamedata, "data", lambda: DATA), mock.patch.object(server, "search_words", lambda *a: sb.Words())):
            mine = post(action="new", name="Mine", string=long)["strings"][0]
            self.assertEqual(mine["string"], long)
            self.assertEqual(post(action="change", id=mine["id"], string=long + ' "d"')["strings"][0]["string"], long + ' "d"')
            self.assertEqual(" ".join(post("search/read", string=f"{long} {long} {long}")["choice"]["rest"]), f"{long} {long} {long}", "also to go on with it")
            gone = post(action="change", id="deleted", name="Mine again", string='"rings"')["strings"]
            self.assertEqual([(s["name"], s["string"]) for s in gone], [("Mine again", '"rings"'), ("Mine", long + ' "d"')], "another window has deleted it. It said “Unknown action.” and the search was gone")
            self.assertEqual(post(action="new", name="n" * 90, string="a")["strings"][0]["name"], "n" * 79 + "…", "the names the app makes up can be longer than the field")
            self.assertEqual((r := server.ai_search("everything"))["new"]["string"], long)
            self.assertEqual(r["length"], len(long))

    def test_every_part_stays(self):
        """The page showed all parts that cannot be clicked, but the string only had the first 20 of them, and 300 characters of each."""
        parts = [f'"abc{n:03}"' for n in range(40)] + ['"' + "|".join(f"zq{n}x" for n in range(60)) + '"']
        self.assertEqual(server.search_choice({"rest": parts})["rest"], parts)
        rows = [{"mods": [{"text": f"#% to {n} {k}", "min": None} for k in range(25)], "not": True} for n in range(30)]
        self.assertEqual(server.search_choice({"rows": rows})["rows"], rows)


class Page(unittest.TestCase):
    def test_no_field_that_means_something_else(self):
        """The page takes “names”, “in_game” and “game_language” of every answer as the words of the game: 15% became “Helmets%” because of a list called names."""
        source = (Path(server.__file__)).read_text(encoding="utf-8")
        for f in ("search_options", "self_test_answer", "steps"):
            body = re.search(rf"(?ms)^def {f}\(.*?(?=^def )", source)[0]
            self.assertFalse(re.findall(r'[{,]\s*"(?:names|in_game|game_language|error)":', body), f)


if __name__ == "__main__":
    unittest.main()
