"""Rules that have to be true for whatever comes in, tried with made-up input by Hypothesis: items, export codes, build files and the passive tree.
Run: python -m unittest discover tests. With more examples: ARMORY_EXAMPLES=2000 python -m unittest tests.test_properties

The input is made of real parts and then damaged. Pure random text would be refused in the first line and test nothing.
If a rule fails, Hypothesis prints the smallest example. Take it over as a normal test next to the others of that part, and then fix the app."""
import base64
import collections
import functools
import itertools
import json
import os
import sys
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

try:
    import hypothesis
except ImportError:
    if os.environ.get("CI"):
        raise  # before a release nothing may be left out without a word
    raise unittest.SkipTest("Hypothesis is not installed: python -m pip install -r tests/requirements.txt") from None
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st
from hypothesis.configuration import set_hypothesis_home_dir
from hypothesis.database import DirectoryBasedExampleDatabase

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import build_file  # noqa: E402
import game_language  # noqa: E402
import pob_code  # noqa: E402
import poeitem  # noqa: E402
import tree  # noqa: E402

set_hypothesis_home_dir(ROOT / ".hypothesis")  # ignored by git, wherever the tests are started
COMMON = {"max_examples": int(os.environ.get("ARMORY_EXAMPLES") or 200), "deadline": None, "suppress_health_check": [HealthCheck.too_slow, HealthCheck.data_too_large, HealthCheck.filter_too_much]}
settings.register_profile("armory", **COMMON, database=DirectoryBasedExampleDatabase(ROOT / ".hypothesis" / "examples"))
settings.register_profile("armory-ci", **COMMON, derandomize=True, database=None)  # a release always sees the same examples
RULES = settings.get_profile("armory-ci" if os.environ.get("CI") else "armory")

read_json = lambda name: json.loads((ROOT / "tests" / name).read_text(encoding="utf-8"))  # noqa: E731
GERMAN, CODES = read_json("german-items.json"), read_json("pob-codes.json")
TEXTS = set(json.loads((ROOT / "_app" / "static" / "languages" / "de.json").read_text(encoding="utf-8"))["server"])  # everything the app says to players

often = lambda x, *others: st.one_of(*[x] * 4, *others)  # noqa: E731 - mostly what belongs there, sometimes something else
some = lambda x, most=4: st.lists(x, max_size=most)  # noqa: E731
pick = st.sampled_from
pick_long = lambda x: st.integers(0, len(x) - 1).map(lambda i: x[i])  # noqa: E731 - the same for long texts: Hypothesis would write all of them into its messages


# --- Damage -------------------------------------------------------------------------------------------

BITS = ["", " ", "\n", "-", "--------", "{", "}", "(", ")", ":", "%", "+", "1", "0", "-1", "9" * 9, "9" * 400, "1.5", "1,5", ".", ",", "/", '"', "—", "–", "\u00a0", "\ufeff", "٣", "²", "½", "力", "ß", "\x00", "<", ">", "&", "#"]


@st.composite
def damaged(draw, whole, by: str = "\n", most: int = 4):
    """The text with parts missing, twice, swapped or changed, or cut off."""
    parts = draw(whole).split(by)
    for _ in range(draw(st.integers(0, most))):
        if not parts:
            break
        i, j = (draw(st.integers(0, len(parts) - 1)) for _ in range(2))
        what = draw(pick(["missing", "twice", "swapped", "cut", "bit", "bit", "end"]))
        if what == "missing":
            del parts[i]
        elif what == "twice":
            parts.insert(j, parts[i])
        elif what == "swapped":
            parts[i], parts[j] = parts[j], parts[i]
        elif what == "end":
            parts = parts[:i + 1]
        else:
            at = draw(st.integers(0, len(parts[i])))
            parts[i] = parts[i][:at] + ("" if what == "cut" else draw(pick(BITS)) + parts[i][at + draw(st.integers(0, 2)):])
    return by.join(parts)


# --- Items --------------------------------------------------------------------------------------------

CLASSES = [*sorted(poeitem.SLOT_FOR_CLASS), *sorted(poeitem.TWO_HANDED | poeitem.PAIRS | poeitem.CASTER | {"Spears"}), "Stackable Currency", "Skill Gems", "Jewels"]
number = st.one_of(st.integers(0, 40), st.integers(0, 3000), pick([0, 1, 100, 4_000_000_000])).map(str)
amount = often(number, st.tuples(number, pick(".,"), st.integers(0, 99)).map(lambda x: f"{x[0]}{x[1]}{x[2]}"))
rolled = st.tuples(pick(["", "+", "-", "+", ""]), amount, st.one_of(st.just(""), st.tuples(pick(["", "-"]), amount, pick(["", "-"]), amount).map(lambda x: f"({x[0]}{x[1]}-{x[2]}{x[3]})"))).map("".join)
MODS = ["{} to maximum Life", "{} to maximum Mana", "{}% to Fire Resistance", "{}% to all Elemental Resistances", "{}% to Cold and Chaos Resistances", "{} to Strength", "{} to all Attributes",
        "{} to Dexterity and Intelligence", "{} to Spirit", "{}% increased Movement Speed", "{}% reduced Movement Speed", "{} to Level of all Spell Skills", "{}% increased Spell Damage",
        "Gain {}% of Damage as Extra Cold Damage", "{} Life Regeneration per second", "Has {} Charm Slots", "{} to maximum Energy Shield", "{} to Armour", "{} to Evasion Rating",
        "{}% to all Maximum Elemental Resistances", "{}% to Maximum Fire Resistance", "Adds {} to {} Physical Damage", "Adds {} to {} Fire Damage to Attacks", "{}% increased Physical Damage",
        "{}% increased Armour and Evasion", "{}% increased Energy Shield", "{}% increased Attack Speed", "{} to Accuracy Rating", "{} to Physical Damage", "{}% increased Block chance",
        "{}% less Mana Cost", "{}% chance to Poison on Hit for {} seconds", "{}% increased Damage per {} Strength", "Equipment has {}% reduced Attribute Requirements",
        "Skill Gems have no Attribute Requirements", "Allocates Endless Blizzard", "Has no Attribute Requirements", "{}% increased Duration — Unscalable Value",
        "Recovers {} Life over {} Seconds", "Recovers {} Mana instantly", "Consumes {} of {} Charges on use", "Currently has {} Charges", "Lasts {} Seconds", "Gains {} Charges per Second",
        "{}% of Recovery applied Instantly", "Used when you become Frozen", "Grants Immunity to Freeze", "{}% reduced Amount Recovered", "(Explanations are in brackets)", "Attacks cost Life instead."]
PROPERTIES = ["Armour: {}", "Evasion Rating: {}", "Energy Shield: {}", "Block chance: {}%", "Spirit: {}", "Quality: {}%", "Quality (Life Modifiers): {}%", "Physical Damage: {}-{}", "Fire Damage: {}-{}",
              "Elemental Damage: {}-{}, {}-{}", "Chaos Damage: {}-{}", "Critical Hit Chance: {}%", "Attacks per Second: {}", "Reload Time: {}", "Stack Size: {}/{}", "Level: {}"]
NAMES = ["Behemoth Post", "Kraken Circle", "Cerulean Sombre Gloves of Triumph", "Druidic Staff", "Pearl Ring", "Stone Charm", "Ultimate Life Flask", "Divine Orb", "Giant's Blood"]


def filled(patterns: list[str], values=rolled):
    """One of the lines with numbers in it, sometimes marked as the game does."""
    return st.tuples(pick(patterns), st.lists(values, min_size=4, max_size=4), often(st.just(""), pick([" (augmented)", " (rune)", " (enchant)", " (implicit)", " (crafted)"]))).map(lambda x: x[0].format(*x[1]) + x[2])


header = st.tuples(pick(["", "Fractured ", "Desecrated ", "Crafted "]), pick(["Implicit Modifier", "Prefix Modifier", "Suffix Modifier", "Unique Modifier", "Enhancement", "Prefix Modifier"]),
                   pick(["", ' "Cerulean"', ' "of Triumph"']), st.one_of(st.just(""), number.map(" (Tier: {})".format)), pick(["", " — Life", " — Life, Attribute  — 20% Increased", " — Mana — 7% Increased"])).map(
    lambda x: "{ " + "".join(x) + " }")
mod = st.tuples(header, st.lists(filled(MODS), min_size=1, max_size=2)).map(lambda x: "\n".join([x[0], *x[1]]))
needs = st.tuples(number, *[st.one_of(st.just(""), number)] * 3).map(lambda x: f"Requires: Level {x[0]}" + "".join(f", {n} {a}" for n, a in zip(x[1:], ("Str", "Dex", "Int")) if n))
note = st.tuples(pick(["~b/o", "~price", "~b/o", "~price", "~B/O", "~b/o ", "b/o", "~"]), st.one_of(amount, st.tuples(amount, number).map("/".join)), pick(["exalted", "divine", "chaos", "Mirror of Kalandra", "gold", ""])).map(" ".join)


@st.composite
def whole_item(draw):
    """A text as the game copies it, with Ctrl+C or with Ctrl+Alt+C."""
    rarity = draw(pick(["Normal", "Magic", "Rare", "Rare", "Unique", "Currency", "Gem"]))
    sections = [[f"Item Class: {draw(pick(CLASSES))}", f"Rarity: {rarity}", *draw(st.lists(pick(NAMES), min_size=1, max_size=2))], draw(some(filled(PROPERTIES, amount))),
                [draw(needs)] if draw(st.booleans()) else [], [f"Sockets: {'S ' * draw(st.integers(0, 6))}"] if draw(st.booleans()) else [], [f"Item Level: {draw(number)}"],
                draw(some(filled(MODS).map("{} (rune)".format), 2)), ["Grants Skill: Level 7 Crushing Earth"] if draw(st.booleans()) else [],
                draw(some(mod if draw(st.booleans()) else filled(MODS), 6)), draw(some(pick([*sorted(poeitem._FLAG_LINES), "Unidentified (Tier 3)"]), 2)), [f"Note: {draw(note)}"] if draw(st.booleans()) else []]
    return f"\n{poeitem.SEP}\n".join("\n".join(s) for s in sections if s)


real_item = pick_long([*read_json("items.json"), *itertools.chain(*GERMAN["items"])]).map(lambda x: x.replace("\r\n", "\n"))
item_text = damaged(st.one_of(whole_item(), whole_item(), whole_item(), real_item))
char = st.fixed_dictionaries({"level": st.integers(1, 100), "act": st.integers(1, 7)}, optional={
    "base_attributes": st.fixed_dictionaries({a: st.integers(0, 400) for a in poeitem.ATTRS}), "sync": st.fixed_dictionaries({"life": st.integers(1, 5000), "life_from_gear": st.integers(0, 3000), "level": st.integers(1, 100)}),
    "relevant_weapons": some(pick(CLASSES)), "charm_slots": st.integers(1, 6), "quests": st.just([{"id": "beira", "name": "Beira", "done": True, "resi": {"cold": 10}}])})


class Items(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dictionary = game_language.Dictionary(GERMAN["dictionary"])
        in_english = lambda text: game_language.english(text, dictionary, None)["text"] if game_language.code_of(text) == "de" else None  # noqa: E731 - as in server.py
        p = mock.patch.multiple(poeitem, to_english=in_english, short_forms=dict, allocated=set, passive_lines=tuple, charm_passives=lambda: ({"Endless Blizzard": 1}, []))  # server.py sets them for the character
        p.start()
        cls.addClassCleanup(p.stop)

    @settings(RULES)
    @given(item_text)
    def test_any_text_can_be_read(self, text):
        item = poeitem.parse(text)
        event("item: " + ("no" if item is None else "with modifiers" if item["mods"] else "without headers" if item["other"] else "yes"))
        if item is None:
            return
        for work in (poeitem.values, poeitem.more_stats, poeitem.effects, poeitem.base_values, poeitem.flask_values, poeitem.charm_values, poeitem.stack_amount, poeitem.category_of):
            json.dumps(work(item), allow_nan=False)  # the page can read it
        self.assertGreaterEqual((item["price"] or {"quantity": 0})["quantity"], 0)

    @settings(RULES)
    @given(st.dictionaries(pick(poeitem.WORN_SLOTS), item_text, max_size=5), item_text, char, st.sets(pick(["Giant's Blood", "Way of the Stonefist", "Manifold Master", "Adaptive Capability", "Lord of the Wilds"]), max_size=2))
    def test_any_item_can_be_compared(self, worn, text, char, allocated):
        equip, item = {slot: poeitem.parse(t) for slot, t in worn.items()}, poeitem.parse(text)
        event(f"item: {item is not None}, worn: {sum(x is not None for x in equip.values())}")
        with mock.patch.object(poeitem, "allocated", lambda: allocated):
            poeitem.total(equip)
            json.dumps(poeitem.calculate(equip, char), allow_nan=False)
            poeitem.other_sets(equip, char)
            if item:
                comparison = poeitem.compare(item, equip, char)
                event("compared as " + comparison["category"])
                others = [(x, "Stash") for x in equip.values() if x]
                poeitem.comparison_text(item, comparison, poeitem.pairs(item, equip, char, others))

    @settings(RULES)
    @given(item_text)
    def test_stored_and_read_again(self, text):
        """Windows ends a line with two characters, and what is kept is written into a file."""
        item = poeitem.parse(text)
        event(f"item: {item is not None}")
        self.assertEqual(poeitem.parse(text.replace("\n", "\r\n")), item)
        self.assertEqual(poeitem.parse(json.loads(json.dumps(text))), item)
        self.assertEqual(json.loads(json.dumps(item)), item)

    @settings(RULES)
    @given(damaged(note, " ", 2))
    def test_price(self, text):
        price = poeitem.read_price(text)
        event(f"price: {price is not None}")
        if price is not None:
            self.assertGreaterEqual(price["quantity"], 0)
            self.assertLess(price["quantity"], float("inf"))


# --- Export codes ---------------------------------------------------------------------------------------

def pack(xml: str, level: int = 9) -> str:
    return base64.urlsafe_b64encode(zlib.compress(xml.encode("utf-8"), level)).decode()


XML = [pob_code.unpack(x["code"]) for x in CODES["characters"].values()]
ROWS = sorted({row for x in XML for row in x.split("\n") if len(row) < 300})
at = lambda name, values: st.one_of(st.just(""), values.map(lambda v: f' {name}="{v}"'), values.map(lambda v: f' {name}="{v}"'))  # noqa: E731
code_number = often(st.integers(-2, 120).map(str), pick(["", "x", "1.5", "-", "9" * 9, "9" * 30, "nil", "٣", "²"]))
gem = st.tuples(at("gemId", pick([f"Metadata/Items/Gems/{x}" for x in CODES["gems"]])), at("nameSpec", pick(["Entangle", "Not a Gem", ""])), at("level", code_number), at("quality", code_number),
                at("enabled", pick(["true", "false"]))).map(lambda x: f"<Gem{''.join(x)}/>")
code_rows = ["Rarity: RARE", "Rarity: MAGIC", "Rarity: UNIQUE", *list(CODES["bases"])[::3], "Implicits: 0", "Implicits: 1", "Implicits: 2", "Item Level: 40", "LevelReq: 20", "Quality: 20", "Sockets: S S", "{range:0.5}+(10-20) to maximum Life",
             "{prefix}{range:x}+(1-2) to Strength", "{variant:1,2}{enchant}Allocates Something", "Selected Variant: 1", "{rune}+(5-3)% to Fire Resistance", "Corrupted", "Base Type Id: x", "Consumes 10 of 75 Charges on use"]


@st.composite
def made_build(draw):
    """The XML of a build, made of small parts."""
    items = "".join(f'<Item id="{n + 1}">' + "\n".join(["", *draw(pick([["Rarity: RARE", "Loop of Tests", "Topaz Ring", "Implicits: 0"], ["Rarity: MAGIC", "Ultimate Life Flask", "Implicits: 0"], []])),
                                                        *draw(some(st.one_of(pick(code_rows), pick_long(ROWS)), 8))]).replace("<", "") + "</Item>" for n in range(draw(st.integers(0, 4))))
    slots = "".join(f'<Slot name="{name}" itemId="{draw(st.integers(0, 5))}"/>' for name in draw(st.lists(pick([*pob_code.SLOTS, "Ring 9"]), max_size=6, unique=True)))
    groups = "".join(f"<Skill{draw(at('source', pick(['Item:1:x', ''])))}>{''.join(draw(some(gem)))}</Skill>" for _ in range(draw(st.integers(0, 3))))
    points = draw(some(st.integers(1, 60_000), 8).map(lambda x: ",".join(map(str, x))))
    stats = "".join(f'<PlayerStat stat="{k}" value="{draw(code_number)}"/>' for k in draw(some(pick([*pob_code.PANEL.values(), "FireResist", "ReqStr"]))))
    head = draw(at("level", code_number)) + draw(at("className", pick(["Druid", "Witch", "^1Druid", ""]))) + draw(at("ascendClassName", pick(["Oracle", "None"])))
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<PathOfBuilding2>\n<Build{head}>{stats}</Build>\n<Tree{draw(at("activeSpec", code_number))}>\n<Spec{draw(at("treeVersion", pick(["1_0", "x"])))} nodes="{points}">'
            f'<WeaponSet1 nodes="{points[:9]}"/><Overrides><AttributeOverride strNodes="{points[:20]}"/></Overrides></Spec>\n</Tree>\n<Skills{draw(at("activeSkillSet", code_number))}>\n<SkillSet id="1">{groups}</SkillSet>\n</Skills>\n'
            f'<Items{draw(at("activeItemSet", code_number))}>\n{items}\n<ItemSet id="1">{slots}</ItemSet>\n</Items>\n<Config><Input name="resistancePenalty"{draw(at("number", code_number))}/></Config>\n</PathOfBuilding2>')


any_build = st.one_of(damaged(made_build(), "\n", 2), damaged(made_build(), '"', 2), damaged(pick_long(XML), "\n"), made_build())


class ExportCodes(unittest.TestCase):
    def only_our_errors(self, work):
        """The result, or None if the app has said why not. Every sentence is one that is translated."""
        begin = time.monotonic()
        try:
            return work()
        except RuntimeError as e:
            self.assertIn(str(e), TEXTS)
            event(f"refused: {e}")
        finally:
            self.assertLess(time.monotonic() - begin, 20, "it takes too long")

    @settings(RULES)
    @given(st.one_of(any_build, st.text(st.characters(codec="utf-8"))).map("<PathOfBuilding2>{}".format), st.integers(0, 9))
    def test_packed_and_unpacked(self, xml, level):
        """Of a build: less than 16 characters are no code on purpose."""
        self.assertEqual(pob_code.unpack(pack(xml, level)), xml)

    @settings(RULES)
    @given(any_build)
    def test_what_is_in_a_build(self, xml):
        """Whatever the content is, the app can go on with it: what does not make sense in there is left out."""
        code = self.only_our_errors(lambda: pob_code.read(pack(xml, 1)))
        if code is None:
            return
        event("read")
        self.assertIn(code["level"], range(101))
        pob_code.is_empty(code), pob_code.panel(code), pob_code.gem_needs(code, []), pob_code.base_names(code)
        for x in code["item_sets"] or [{"slots": {}}]:
            worn, _ = pob_code.gear(code, x, CODES["bases"])
            event(f"items: {sum(bool(i['text']) for i in worn.values())} of {len(worn)}")
        for x in code["skill_sets"]:
            pob_code.gem_ids(x), pob_code.skills(code, x, CODES["gems"] if isinstance(CODES["gems"], dict) else {g: g for g in CODES["gems"]}, "1")
        for x in code["trees"]:
            pob_code.passives(x), pob_code.quests(x), pob_code.jewels(code, x)

    @settings(RULES)
    @given(st.one_of(any_build.map(functools.partial(pack, level=1)), pick_long([x["code"] for x in CODES["characters"].values()])).flatmap(lambda x: damaged(st.just(x), x[len(x) // 2:][:3] or "A")))
    def test_a_damaged_code(self, code):
        event("read" if self.only_our_errors(lambda: pob_code.read(code)) else "not read")


# --- Build files ------------------------------------------------------------------------------------------

# 1 start - 2 - 3 (attribute) - 4 (notable) - 5 - 6 (attribute), 7 start of the other class, 8 start of the ascendancy - 9
KINDS = {"1": "start", "2": "normal", "3": "attribute", "4": "notable", "5": "normal", "6": "attribute", "7": "start", "8": "asc-start", "9": "notable"}
TREE = {"format": tree.FORMAT, "classes": [{"name": "Druid", "start": "1", "ascendancies": [{"id": "Druid1", "name": "Oracle", "start": "8"}]}, {"name": "Witch", "start": "7", "ascendancies": []}],
        "nodes": {k: {"x": 0, "y": 0, "n": f"Node {k}", "t": t, "s": [], **({"a": "Druid1"} if k in "89" else {})} for k, t in KINDS.items()},
        "edges": [["1", "2"], ["2", "3"], ["3", "4"], ["4", "5"], ["5", "6"], ["8", "9"]]}
GEMS = {"SkillGemEntangle": "Entangle", "SkillGemCastOnCritical": "Cast on Critical", "SupportGemConduction": "Shock"}
BASES = {"Voltaic Staff", "Withered Wand", "Stone Charm"}

anything = st.recursive(st.one_of(st.none(), st.booleans(), st.integers(), st.floats(), st.text(max_size=5)), lambda x: st.one_of(st.lists(x, max_size=3), st.dictionaries(st.text(max_size=5), x, max_size=3)), max_leaves=5)
level = often(st.integers(0, 100), st.integers(0, 100).map(float), pick([None, True, -5, 101, 1e9, float("nan"), float("inf"), "31"]))
hint = st.lists(pick(["Voltaic Staff", "Withered Wand of the Spark", "1. +12% to Fire Resistance", "2) Life", "", "", "Stat Priority", "-----", "Notes", "Required:", "Optional:", "<red>{Strength} is recommended", "{", "Allocate Intelligence",
                      "<rgb(255, 0,0)>{Attribute} is recommended", "Allocation Step #12", "Allocation Step #٣", "Rarity: RARE", "力量", "Next node: x"]), max_size=7).map("\n".join)
interval = {"level_interval": often(st.lists(level, min_size=2, max_size=2), level, anything), "additional_text": often(hint, anything)}


def entry(key: str, ids, **more):
    """An object with an id and what else can be in it, or only the id."""
    return often(st.fixed_dictionaries({key: often(ids, anything)}, optional={**interval, **more}), ids, anything)


def entries(x):
    return often(st.lists(x, min_size=1, max_size=5), anything)


gem_id = pick([f"Metadata/Items/{x}/{g}" for x in ("Gem", "Gems") for g in (*GEMS, "SkillGemNew")])
passive = entry("id", pick([*(f"id{k}" for k in "234569" * 3 + "178"), "QuestFlag1", "new"]), weapon_set=often(st.integers(0, 3), anything))
build_dict = st.fixed_dictionaries({"passives": often(st.lists(passive, min_size=2, max_size=9), entries(passive))}, optional={
    "name": pick(["31-40 - Guide", "Act 3", ""]), "ascendancy": often(st.just("Druid1"), anything), "skills": entries(entry("id", gem_id, support_skills=entries(entry("id", gem_id)))),
    "inventory_slots": entries(entry("inventory_id", pick([*build_file.SLOTS, "Tail1"]), slot_x=often(st.integers(-1, 8), anything), unique_name=often(st.just("Mageblood"), anything)))})
file_name = pick(["31-40 - Guide", "65+ - Guide", "lvl 1-14", "Level 5 - 100 x", "10-15 Div", "٣-٤", "Acts 5 & 6", ""])
span = st.tuples(st.integers(0, 100), st.integers(0, 100)).map(sorted)
stage = st.tuples(span, pick(tree.KINDS)).map(lambda x: [*x[0], x[1]])


class BuildFiles(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.multiple(tree, _COMPACT=TREE, _GRAPH=None, _OWN=(None, {})), mock.patch.object(tree, "node_ids", lambda: {f"id{k}": k for k in KINDS})):
            p.start()
            self.addCleanup(p.stop)

    @settings(RULES)
    @given(often(build_dict.map(json.dumps), damaged(build_dict.map(json.dumps), ",", 1), anything.map(json.dumps)), file_name)
    def test_any_file(self, text, name):
        try:
            d = build_file.load(text)
        except RuntimeError as e:
            self.assertIn(str(e), TEXTS)
            return event("refused")
        event("read")
        build_file.gem_ids(d), build_file.start_level(d, name)
        found = [x for part in (build_file.skills(d, GEMS)[0], build_file.gear(d, BASES)) for x in part]
        class_, asc = build_file.class_of(d, TREE["classes"][0])
        t = build_file.passives(d, class_, asc)
        event(f"passives: {len(t['nodes']) if t else None}, skills and gear: {bool(found)}")
        for x in found:
            self.assertLessEqual(*(x.get("levels") or (0, 0)), "from the lower to the higher level")
        for k, kind in t["nodes"].items() if t else ():
            if k in t["levels"]:
                self.assertEqual(kind, tree.at_level(t, max(b for _, b, _ in t["levels"][k]))[0].get(k))

    @settings(RULES)
    @given(st.lists(stage, min_size=1, max_size=8))
    def test_merge(self, stages):
        merged = build_file.merge(json.loads(json.dumps(stages)))
        event(f"ranges less: {len(stages) - len(merged)}")
        sets_at = lambda ranges, n: {kind for a, b, kind in ranges if a <= n <= b}  # noqa: E731
        for n in range(102):
            self.assertEqual(sets_at(merged, n), sets_at(stages, n), n)
        for (a, b, kind), (c, d, other) in itertools.combinations(sorted(merged), 2):
            self.assertFalse(kind == other and c <= b + 1 and a <= d + 1, merged)

    @settings(RULES)
    @given(st.lists(stage, min_size=1, max_size=8))
    def test_in_the_end(self, stages):
        end = max(b for _, b, _ in stages)
        event(f"sets at the end: {len({kind for _, b, kind in stages if b == end})}")
        for ranges in (stages, build_file.merge(json.loads(json.dumps(stages)))):
            self.assertEqual({"k": build_file.in_the_end(ranges)}, tree.at_level({"nodes": {"k": "main"}, "levels": {"k": ranges}}, end)[0])


# --- Passive tree -------------------------------------------------------------------------------------------

@st.composite
def made_tree(draw, most: int, ascendancy: bool = False):
    """Passives that hang on the start, with some rings: {"nodes", "edges"}. Some are only there while others are allocated."""
    names = "abcdefghijklmnopqrstuvwxyz"[:draw(st.integers(3, most))]
    edges = [["start" if not i else draw(often(pick(names[max(0, i - 3):i]), st.just("start"))), k] for i, k in enumerate(names)]
    edges += draw(some(st.lists(pick(["start", *names]), min_size=2, max_size=2, unique=True), 4))
    nodes = {"start": {"t": "start"}, **{k: {"t": "normal"} for k in names}}
    for k in sorted(draw(st.sets(pick(names), max_size=2))):  # the order of a set is another one at every start, then a release would not see the same examples
        nodes[k]["u"] = draw(st.lists(pick([x for x in names if x != k]), min_size=1, max_size=2, unique=True))
    for k in sorted(draw(st.sets(pick(names), max_size=3))) if ascendancy else ():
        nodes[k]["a"] = "Druid1"
    for k in sorted(draw(st.sets(pick(names), max_size=1))) if ascendancy else ():
        nodes[k]["t"] = "asc-start"
    return {"nodes": nodes, "edges": edges}


def in_tree(d: dict):
    return mock.patch.multiple(tree, _COMPACT=d, _GRAPH=None, _OWN=(None, {}))


class PassiveTree(unittest.TestCase):
    @settings(RULES)
    @given(made_tree(20, True), st.data())
    def test_shortest(self, d, data):
        """Against a simple search. As its description says: an ascendancy is only reached inside of it, nothing goes through a start, and a passive that is not there yet is no way."""
        K, beside = d["nodes"], collections.defaultdict(set)
        for x, y in d["edges"]:
            beside[x].add(y), beside[y].add(x)
        current, goal, reach = data.draw(st.sets(pick(sorted(K)), max_size=3)), data.draw(pick(sorted(K.keys() - {"start"})[::-1])), data.draw(st.integers(1, 9))
        current -= {goal}
        part = {k for k in K if K[k].get("a") == K[goal].get("a")}
        open_ = {k for k in part if (k == goal or K[k]["t"] == "normal") and current.issuperset(K[k].get("u", ()))}
        far, reached = 0, (current | {"start"}) & part
        while goal not in reached and far < reach:
            far, reached = far + 1, reached | {y for x in reached for y in beside[x] if y in open_}
        with in_tree(d):
            way = tree.shortest(current, {"start"}, goal, reach)
        event(f"points: {None if way is None else len(way)}")
        self.assertEqual(None if way is None else len(way), far if goal in reached else None)
        for x, y in zip(way or (), (way or ())[1:]):
            self.assertIn(y, beside[x])
        if way:
            self.assertEqual(way[-1], goal)
            self.assertTrue(beside[way[0]] & (current | {"start"}) & part, "it begins at what you have")

    @settings(RULES)
    @given(made_tree(11), st.data())
    def test_cheapest(self, d, data):
        """Against trying out everything, within its limits: only passives that may go, `need` points and at most `more` above, what stays keeps its connection (behind a point of one weapon set
        there are only points of the same set), and nothing stays that needs a passive that is gone. Some passives cost no point."""
        names, edges = [k for k in d["nodes"] if k != "start"], d["edges"]
        kinds = {k: data.draw(often(st.just("main"), pick(["set1", "set2"]))) for k in names}
        for k in sorted(data.draw(st.sets(pick(names), max_size=2))):
            d["nodes"][k]["f"] = 1
        cost = {k: data.draw(st.integers(0 if "f" in d["nodes"][k] else -1, 12)) / 2 for k in names}  # one that is free gives no point back, so it is never taken back on its own, whatever that is worth
        need, more = data.draw(st.integers(1, 4)), data.draw(st.integers(0, 2))

        def held(nodes: set) -> set:
            """What of these is connected with the start."""
            seen, new = {"start"}, {"start"}
            while new:
                new = {y for a, b in edges for x, y in ((a, b), (b, a)) if x in new and y in nodes and y not in seen and kinds.get(x, "main") in ("main", kinds.get(y, "main"))}
                seen |= new
            return seen - {"start"}
        whole = held(set(names))
        free = {k for k in sorted(whole) if data.draw(often(st.just(True), st.just(False)))}
        there = {k: set(u) for k in whole if whole.issuperset(u := d["nodes"][k].get("u", ()))}  # others are there although what they need is not: nobody knows why, so that says nothing about them
        points = lambda x: sum("f" not in d["nodes"][k] for k in x)  # noqa: E731
        fits = [x for n in range(len(free) + 1) for x in map(set, itertools.combinations(sorted(free), n))
                if need <= points(x) <= need + more and held(whole - x) == whole - x and not any(u & x for k, u in there.items() if k not in x)]
        with in_tree(d):
            loss = {g: sum(cost[k] for k in g) for g in tree.branches(whole, {"start"}, free, need + more, kinds)}
            found = tree.cheapest(whole, {"start"}, loss, need, more, kinds)
        event(f"possible: {bool(fits)}")
        self.assertEqual(found is None, not fits)
        if fits:
            gone = set().union(*found)
            self.assertIn(gone, fits)
            self.assertAlmostEqual(sum(cost[k] for k in gone), min(sum(cost[k] for k in x) for x in fits))


if __name__ == "__main__":
    print(f"Hypothesis {hypothesis.__version__}, {RULES.max_examples} examples for each rule")
    unittest.main()
