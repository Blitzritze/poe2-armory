# -*- coding: utf-8 -*-
"""Search strings for the search field of the game, put together by clicking. No AI.

There is no list of patterns in here: the modifiers come from the game data, their words in the language of the game from its dictionary, and the
shortest text that no other line of an item contains is worked out each time. So new modifiers after a patch work without an update of the app.

The game looks at the lines of an item one by one, upper and lower case are the same. Terms in quotation marks must all be found, inside a term
regular expressions apply, and ! in front turns a term around. It looks at the detailed text, the same that is copied, so a value can have its range
behind it: “+35(31-35)% to Fire Resistance”. The numbers of the range must not be taken for the value."""
from __future__ import annotations

import functools
import itertools
import re
import time

import game_language
import gamedata

LIMIT = 250
RARITIES = ("Normal", "Magic", "Rare", "Unique")
KINDS = ("normal", "essence", "perfect", "desecrated", "corrupted", "upgraded", "bloodmark", "otherworldly", *gamedata.OPENED)  # every kind there is in the data
PROPERTIES = ("Requires: Level #, # Str, # Dex, # Int", "Sockets: S S S", "Quality: #%", "Armour: #", "Evasion Rating: #", "Energy Shield: #", "Block chance: #%", "Spirit: #",
              "Physical Damage: #-#", "Fire Damage: #-#", "Cold Damage: #-#", "Lightning Damage: #-#", "Chaos Damage: #-#", "Critical Hit Chance: #%",
              "Attacks per Second: #", "Reload Time: #", "Corrupted", "Mirrored", "Unidentified", "Grants Skill: Level #", "Stack Size: #/#", "Runic Ward: #",
              "Fractured Item", "Sanctified", "Unmodifiable", "Twice Corrupted", "Throw Time: # Sec", "Detonation Type: Proximity", "Detonation Type: Manual",
              "Recovers # Life over # Seconds", "Recovers # Mana over # Seconds", "Lasts # Seconds", "Consumes # of # Charges on use", "Currently has # Charges")
# What flasks, charms and jewels explain about themselves. In other languages the texts of the game do not have it
HELP = ("Right click to drink. Can only hold charges while in belt. Refill at Wells or by killing monsters.",
        "Used automatically when condition is met. Can only hold charges while in belt. Refill at Wells or by killing monsters.",
        "Place into an allocated Jewel Socket on the Passive Skill Tree. Right click to remove from the Socket.")
# The line of an item has another name for these skills than the skill itself. In other languages they are in the texts of the game
CALLED_DIFFERENTLY = ("Spirits of Ngamahu", "Compose Requiem", "Load Graven Stakes", "Grasp of Darkness", "Poison Pustule", "Moonbeam")
TAGS = ("Attribute", "Mana", "Caster", "Gem", "Elemental", "Fire", "Cold", "Lightning", "Chaos", "Physical", "Life", "Speed", "Critical", "Ailment", "Damage", "Curse",
        "Minion", "Resistance", "Attack", "Defences", "Aura", "Charm", "Flask", "Energy Shield", "Armour", "Evasion")
ENOUGH = 4  # of a text next to a value: items also have lines that are not in the game data, for example those of uniques
SHORTEST = 5  # shorter pieces are often part of a random name of a rare item
_VALUE = re.compile(r"\(-?\d+(?:\.\d+)?--?\d+(?:\.\d+)?\)|\d+(?:\.\d+)?")
_SPECIAL = re.compile(r"[.()\[\]{}*?^$|\\]")


# --- What there is ------------------------------------------------------------------------------------

def class_of(page: str) -> str:
    """Boots_dex_int → Boots, Ruby → Jewels."""
    name = re.sub(r"(?:_(?:str|dex|int))+$", "", page).replace("_", " ")
    name = gamedata.OWN_LISTS.get(name, name)
    return "Jewels" if re.search(r"Ruby|Emerald|Sapphire|Diamond", name) else name


def classes() -> list[str]:
    return list(dict.fromkeys(class_of(p) for p in gamedata.data().get("pages") or {}))


def _ends(value: str) -> tuple[float, float]:
    n = [float(x) for x in re.findall(r"(?<!\d)-?\d+(?:\.\d+)?", value)]
    return min(n), max(n)


def _lines(pages: dict) -> list[tuple[str, str]]:
    """(page, line of a modifier) of everything that can be on an item."""
    out = [(p, z) for p, d in pages.items() for k in KINDS for m in d.get(k, []) for z in m[-1].split(" / ")]
    return out + [(p, z) for p, rows in (gamedata.data().get("bases") or {}).items() for b in rows if len(b) > 4 for i in b[4] for z in i.split(" / ")]


@functools.lru_cache(maxsize=4)
def _everything(stamp: str) -> dict[str, dict]:
    """Template of a modifier → {"classes", "from", "to", "whole"}. # stands for a value, a number that is always the same stays in the text."""
    found: dict[str, list] = {}
    for page, z in _lines(gamedata.data().get("pages") or {}):
        if "[" in z or z.startswith("local "):  # names of the developers, no text of the game
            continue
        found.setdefault(_VALUE.sub("#", z), []).append((class_of(page), _VALUE.findall(z)))
    out = {}
    for t, entries in found.items():
        values = list(zip(*(v for _, v in entries)))
        # “within 2m” is part of the text, if there are other numbers in front of it
        fixed = [i > 0 and len(set(v)) == 1 and "-" not in v[0] for i, v in enumerate(values)]
        parts = t.split("#")
        text = "".join(p + ("" if i >= len(values) else values[i][0] if fixed[i] else "#") for i, p in enumerate(parts))
        rolled = [v for v, f in zip(values, fixed) if not f]
        main = rolled[1 if "# to #" in text and len(rolled) > 1 else 0] if rolled else ()  # “10 to 25”: the higher one counts
        ends = [_ends(v) for v in main]
        out[text] = {"classes": sorted({c for c, _ in entries}), "from": min((a for a, _ in ends), default=None), "to": max((b for _, b in ends), default=None),
                     "whole": all(float(x).is_integer() for e in ends for x in e)}
        if main and "# to #" in text and len(rolled) > 1:
            out[text]["first"] = max(b for _, b in map(_ends, rolled[0]))
    for t, m in list(out.items()):  # “(30--50)% reduced”: an item says “30% reduced” or “50% increased”, so these are two lines to look for
        word = next((x for x in OPPOSITE if f"#% {x} " in t), None)
        if word and m["from"] < 0 < m["to"]:
            other = out.setdefault(t.replace(f"#% {word} ", f"#% {OPPOSITE[word]} "), {**m, "classes": [], "to": 0})
            other.update(classes=sorted({*other["classes"], *m["classes"]}), **{"from": 1, "to": max(other["to"], -m["from"])})
            m["from"] = 1
    return out


OPPOSITE = {"reduced": "increased", "increased": "reduced", "less": "more", "more": "less"}


def _searched(text: str) -> str:
    """Some texts have two lines in other languages, and the search of the game looks at each one alone. The one with the value says more."""
    lines = text.split("\n")
    return next((z for z in lines if "#" in z), lines[0])


def _whole() -> list[str]:
    """Lines that can belong together, for example “Notable Passive Skills in Radius” or “Hit equal to #% of Damage dealt”."""
    data = gamedata.data()
    texts = {m[-1] for d in (data.get("pages") or {}).values() for k in KINDS for m in d.get(k, [])} | {i for rows in (data.get("bases") or {}).values() for b in rows if len(b) > 4 for i in b[4]}
    rows = [t.split(" / ") for t in sorted(texts) if " / " in t]
    return list(dict.fromkeys(_VALUE.sub("#", "\n".join(z[a:b])) for z in rows for a in range(len(z)) for b in range(a + 2, len(z) + 1)))


def everything() -> dict[str, dict]:
    d = gamedata.data()
    return _everything(f"{d.get('loaded')}{len(d.get('pages') or {})}")


def modifiers(wanted: list[str] = ()) -> dict[str, dict]:
    """The modifiers that can be on these classes of items, the most common ones first."""
    chosen = {t: m for t, m in everything().items() if not wanted or set(m["classes"]) & set(wanted)}
    return dict(sorted(chosen.items(), key=lambda x: (-len(set(x[1]["classes"]) & set(wanted or x[1]["classes"])), len(x[0]))))


# --- The words of the game -------------------------------------------------------------------------------

class Words:
    """How the game writes the lines of an item. d: dictionary of its language, None for English."""

    def __init__(self, d=None):
        self.d = d
        w = d.words if d else {}
        label = lambda k, english: re.sub(r"\s+", " ", w.get(k) or english)  # noqa: E731
        self.class_label, self.rarity_label, self.level_label = label("ITEM_CLASS", "Item Class: "), label("RARITY", "Rarity: "), label("ITEM_LEVEL", "Item Level: ")
        self.skill_label = label("GRANTS_SKILL", "Grants Skill: ")

    def item_class(self, name: str) -> str:
        return self.class_label + (self.d.local_classes.get(name, name) if self.d else name)

    def rarity(self, name: str) -> str:
        return self.rarity_label + ((self.d.words.get(f"RARITY_{name.upper()}") if self.d else None) or name)

    def known(self, t: str) -> bool:
        """Has the game a text for it in this language? Some lines are in English there as well."""
        return not self.d or self.modifier(t) != t or bool(self.d.to_local.options(t))

    @functools.lru_cache(maxsize=4000)  # noqa: B019 - there is one of these for each language
    def modifier(self, t: str) -> str:
        line, info = self.d.local(t) if self.d else t, everything().get(t) or {}
        if self.d and line == t and (skills := self.skill(t)):
            return next((z for _, z in skills if ("#" in z) == ("#" in t)), skills[0][1])
        if self.d and line == t and "#" in t and info.get("from") == info.get("to"):  # “Gain 1 Tailwind …”: some texts only exist with this number
            fixed = t.replace("#", f"{info.get('to') or 0:g}", 1)
            return local if (local := self.d.local(fixed)) != fixed else t
        return line

    @functools.lru_cache(maxsize=4000)  # noqa: B019
    def wordings(self, t: str) -> list[str]:
        """Every line the game can write for a modifier, in small letters. Usually one, but in German “Armour, Evasion and Energy Shield” is “…, Ausweichen und …” and
        “…, Ausweichwert und …”."""
        return list(dict.fromkeys(map(_searched, self.texts(t))))

    def texts(self, t: str) -> list[str]:
        """The same with every line of a text that has more than one."""
        return [x.lower() for x in (self.modifier(t), *(self.d.to_local.options(t) if self.d else ()), *(z for _, z in self.skill(t) if "#" in t and "#" in z))]

    @functools.lru_cache(maxsize=4000)  # noqa: B019
    def highest(self, t: str, wanted: tuple[str, ...] = ()) -> float:
        """The highest value a line with these words can have on items of these classes. In Korean leech reads the same on a ring and on a weapon, but on a weapon it goes up to
        20%: a search for “from 3%” that only looks for one digit would not find it."""
        mine = set(self.wordings(t))
        return max((x.get("to") or 1 for u, x in {**modifiers(wanted), t: everything().get(t)}.items() if x and (u == t or mine.intersection(self.wordings(u)))), default=1)

    @functools.cached_property
    def values(self) -> dict[str, tuple[str, str]]:
        """{modifier: (a line for each value it can have, a line for each number of digits)} in small letters, first as “+12% to”, then with the range, “+12(0-0)% to”."""
        out = {}
        for t in filter(self.known, everything()):
            line = _searched(self.modifier(t)).lower()
            top, two, every, few = max(1, int(everything()[t]["to"] or 1)), "# to #" in t and line.count("#") == 2, [], []
            for first, behind in (("1", ""), ("1(1-1)", "(0-0)")) if "#" in line else ():
                front, _, back = (line.replace("#", first, 1) if two else line).partition("#")
                lines = [f"{front}{v}{behind}{back.replace('#', '1')}" for v in range(1, top + 1)]
                every, few = every + lines, few + [lines[10 ** k - 1] for k in range(len(str(top)))]
            out[t] = "\n".join(every or [line]), "\n".join(few or [line])
        return out

    @functools.cached_property
    def numbered(self) -> dict[str, str]:
        """{modifier: every line it can be on, with numbers of up to three digits}, also if no item has that much: “1..%”."""
        return {t: "\n".join(map(_with_digits, (*self.wordings(t), *(z.lower() for _, z in self.skill(t))))) for t in filter(self.known, everything())}

    @functools.cached_property
    def labels(self) -> str:
        """A line for everything else a click can stand for: every class, every rarity and the item level."""
        return "\n".join(x.lower() for x in (*map(self.item_class, classes()), *map(self.rarity, RARITIES), f"{self.level_label}10"))

    @functools.cached_property
    def names_of_items(self) -> list[tuple[frozenset, str]]:
        """(classes, text) of what stands in the name of an item or as its skill: base types, in English the words of magic items, in other languages the unique items."""
        kinds = frozenset(classes())
        out = [(frozenset([class_of(p)]), self.d.shown(b[0]) if self.d else b[0]) for p, rows in (gamedata.data().get("bases") or {}).items() for b in rows]
        if self.d:
            out += [(kinds, x[0]) for x in getattr(self.d, "every_name", ()) if x[2] == "UNIQUE"]
        else:
            out += [(frozenset([class_of(p)]), m[0]) for p, d in (gamedata.data().get("pages") or {}).items() for m in d.get("normal", [])]
        out += [(kinds, x.replace("#", "10")) for x in self.lines_of_skills]
        return [(c, x.lower()) for c, x in dict.fromkeys(out)]

    @functools.lru_cache(maxsize=4000)  # noqa: B019
    def shown_as(self, t: str) -> list[list[list[str]]]:
        """For each value a modifier can have, every way the game can write it: with and without the range behind the value, and in each of its wordings. A way is a list of lines."""
        texts, two = [x.split("\n") for x in self.texts(t)], "# to #" in t
        info = everything().get(t) or {}
        top, most = max(1, int(info.get("to") or 1)) if any("#" in z for x in texts for z in x) else 1, int(info.get("first") or 1)
        put = lambda z, n, behind: re.sub("#", lambda m: (n.pop(0) if n else "1") + behind, z)  # noqa: E731
        return [[[put(z, [first, f"{v}"] if two and z.count("#") == 2 else [f"{v}"], behind) for z in x] for x in texts for behind in ("", "(0-0)")]
                for v in range(1, top + 1) for first in (dict.fromkeys(("1", f"{min(most, v // 2) or 1}", f"{min(most, v)}")) if two else ("1",))]

    @functools.lru_cache(maxsize=400)  # noqa: B019
    def skill(self, t: str) -> list[tuple[str, str]]:
        """“Grants Skill: Discipline” → [(name of the skill, a line an item can have for it)], nothing for any other modifier. The data of a wand or a sceptre do not say
        that it shows the level of its skill as well: “Grants Skill: Level # Discipline”. A shield or a spear really shows none."""
        if not (m := re.match(r"Grants Skill: (?:Level # )?(.+)", t)):
            return []
        found = self.d.granted(m[1]) if self.d else [(m[1], f"Grants Skill: Level # {m[1]}")]
        return list(dict.fromkeys(found + [(n, x.replace("@", n)) for n in dict.fromkeys(n for n, _ in found) for x in (*self.skill_lines, self.skill_label + "@")]))

    @functools.cached_property
    def bases(self) -> list[str]:
        """The names of all base types."""
        return [self.d.shown(b[0]) if self.d else b[0] for rows in (gamedata.data().get("bases") or {}).values() for b in rows]

    @functools.cached_property
    def names(self) -> tuple[set[str], set[str]]:
        """How the words of a magic item can end and how the next ones can begin, “Focused” and “Montante of Skill”. Only in English: how other languages put them together is not known."""
        if self.d:
            return set(), set()
        affixes = {(m[1], m[0].lower()) for p in (gamedata.data().get("pages") or {}).values() for m in p.get("normal", [])}
        bases, before, after = {b.lower() for b in self.bases}, {n for kind, n in affixes if kind == 1}, {n for kind, n in affixes if kind == 2}
        return {f"^{x}"[i:] for x in before | bases for i in range(len(x) + 2)}, {f"{x}$"[:i] for x in after | bases for i in range(len(x) + 2)}

    def in_a_name(self, piece: str) -> bool:
        """“ed mo” of “increased Movement Speed” is also in “Focused Montante”."""
        ends, starts = self.names
        return any(piece[:m.start()] in ends and piece[m.end():] in starts for m in re.finditer(" ", piece))

    @functools.cached_property
    def skill_names(self) -> dict[str, list[str]]:
        """{skill: its names in the language of the game} of everything that can be on an item. The lists have no line “Grants Skill: …” for most skills of unique items, only their name."""
        names = [n for i, n in (gamedata._read("names.json", {}).get("gems") or {}).items() if i.startswith("SkillGem")]
        return {n: list(dict.fromkeys([self.d.shown(n) if self.d else n, *(x for x, _ in (self.d.granted(n) if self.d else ()))])) for n in names}

    @functools.cached_property
    def lines_of_skills(self) -> list[str]:
        """Every line “Grants Skill: …” an item can have, also those of unique items."""
        lines = [x.replace("@", n) for x in dict.fromkeys((*self.skill_lines, self.skill_label + "@")) for n in dict.fromkeys(z for own in self.skill_names.values() for z in own)]
        return lines + ([x[0] for x in self.d.data.get("stats", ()) if x[1].startswith("Grants Skill: ")] if self.d else [self.skill_lines[0].replace("@", x) for x in CALLED_DIFFERENTLY if self.skill_lines])

    @functools.cached_property
    def gems(self) -> list[tuple[str, str]]:
        """(name of a skill, a line with its level) of every skill, as the texts of the game have them"""
        return [x for n in self.skill_names for x in self.d.granted(n)] if self.d else [(n, f"Grants Skill: Level # {n}") for n in self.skill_names]

    @functools.cached_property
    def skill_lines(self) -> list[str]:
        """The line of a skill, @ stands for its name. In some languages there are two, “Level # @” and “@ Level #”: the sources do not agree, and for many skills only one
        of them is known."""
        return list(dict.fromkeys(z.replace(n, "@") for n, z in self.gems))

    @functools.lru_cache(maxsize=40)  # noqa: B019
    def parts(self, wanted: tuple[str, ...]) -> list[tuple[str, str, str, str]]:
        """Of each of these lines: itself, the text in front of its last value, behind its first one, and the two characters in front of that one."""
        out = []
        for z in self.lines(wanted):
            line = f"^{z}$"
            numbers = list(re.finditer(r"#|\d+", line))
            out.append((z, line[:numbers[-1].start()], line[numbers[0].end():], line[max(0, numbers[0].start() - 2):numbers[0].start()]) if numbers else (z, "", "", ""))
        return out

    @functools.lru_cache(maxsize=40)  # noqa: B019
    def lines(self, wanted: tuple[str, ...] = ()) -> list[str]:
        """Every line an item of these classes can have, in small letters. A search must only find the one that is meant."""
        skills = [x for own in self.skill_names.values() for x in own] + self.lines_of_skills
        affixes = [m[0] for p in (gamedata.data().get("pages") or {}).values() for m in p.get("normal", [])]
        own = [self.item_class(c) for c in classes()] + [self.rarity(r) for r in RARITIES] + [self.level_label + "#"]
        # The line above a modifier: { Fractured Suffix Modifier "of Skill" (Tier: 5) — Attack, Speed }
        tags = list(self.d.data["tags"] if self.d else TAGS)
        kinds, states = ([re.sub(r"[:：«»]", "", self.d.words.get(k) or x).strip() if self.d else x for k, x in z] for z in (game_language.KINDS, game_language.STATES))
        own += [f"— {x}" for x in tags] + kinds + states + [f"{x} {y}" for x in states for y in kinds]
        own.append(f'{{ {" ".join(states + kinds)} "" ({self.d.words.get("TIER") if self.d else "Tier:"} #) — {", ".join(f"{x}, {y}" for x in tags for y in tags if x != y)} }}')
        if self.d:  # some texts are only known as a whole, and every language breaks them somewhere else
            own += [z for t in _whole() for x in self.d.to_local.options(t) for z in x.split("\n")]
        mine = [z for t in modifiers(wanted) for x in self.texts(t) for z in x.split("\n")]
        return list(dict.fromkeys(x.lower() for x in own + mine + self.bases + skills + self.properties + ([] if self.d else [*HELP, *affixes])))

    @functools.cached_property
    def properties(self) -> list[str]:
        """The other lines of an item, between its name and its modifiers."""
        if not self.d:
            return list(PROPERTIES)
        w, out = self.d.words, []
        for x in PROPERTIES:
            label, _, rest = x.partition(": ")
            local = self.d.local_labels.get(label) if rest else None
            for form in (0, -1):  # “22 Dexterity” and “22 Dex”
                short = {"Level": w.get("LEVEL"), **{a: (w.get(a.upper()) or [a])[form] for a in ("Str", "Dex", "Int")}}
                out.append(f"{local}{'' if local.endswith('：') else ' '}" + re.sub("Level|Str|Dex|Int", lambda m: short[m[0]] or m[0], rest) if local else self.d.shown(x))  # noqa: B023 - used right here
        return list(dict.fromkeys(out))


# --- Numbers ---------------------------------------------------------------------------------------------

def at_least(n: int, digits: int = 0) -> str:
    """A regular expression for every whole number from n on, up to `digits` digits: 35 → 3[5-9]|[4-9]\\d."""
    s = str(max(0, int(n)))
    digits = max(digits, len(s))
    span = lambda a: "\\d" if a == 0 else "9" if a == 9 else f"[{a}-9]"  # noqa: E731
    many = lambda k: "\\d" * k  # noqa: E731
    out = []
    if int(s) <= 1:
        return "\\d"
    same = s.rstrip("0") or "0"  # 30 → everything that starts with 3 to 9
    for i in range(len(same) - 1, -1, -1):
        a = int(same[i]) + (0 if i == len(same) - 1 else 1)
        if a <= 9:
            out.append(same[:i] + span(a) + many(len(s) - i - 1))
    if digits > len(s):
        out.append("\\d" * (len(s) + 1))
    return "|".join(out)


def _escape(text: str) -> str:
    return _SPECIAL.sub(".", text).replace("+", "\\+")  # one character for one, the game has very little room


def _ways(text: str) -> list[str]:
    """“a|b(c|d)” → ["a", "b(c|d)"]"""
    out, depth = [""], 0
    for x in re.findall(r"\\.|\[(?:\\.|[^\]\\])*\]|.", text):  # what is in [ ] or behind \ has no special meaning
        depth += (x == "(") - (x == ")")
        if x == "|" and not depth:
            out.append("")
        else:
            out[-1] += x
    return out


def join(options: list[str]) -> str:
    """a|b|c, with what they have in common in front of the bracket: % to (fire|cold)."""
    options = list(dict.fromkeys(way for o in options for way in _ways(o)))  # “1.*a|a.*1” and “1.*b|b.*1” only look as if they had the beginning and the end in common
    if len(options) < 2:
        return options[0] if options else ""
    plain = "|".join(options)
    start = options[0]
    while start and not all(o.startswith(start) for o in options):
        start = start[:-1]
    while start and not _complete(start):
        start = start[:-1]
    rest = [o[len(start):] for o in options]
    end = rest[0]
    while end and not (all(o.endswith(end) and len(o) > len(end) for o in rest) and _complete(end)):
        end = end[1:]
    short = f"{start}({'|'.join(o[:len(o) - len(end)] for o in rest)}){end}" if start + end and all(rest) else plain
    return min(plain, short, key=len)


def _complete(part: str) -> bool:
    """Can stand outside of the bracket: nothing in it is cut apart."""
    if part.count("[") != part.count("]") or re.match(r"[^\[]*\]", part) or part.endswith("\\") or re.match(r"[*+?]", part):
        return False
    bare = re.sub(r"\\.|\[[^\]]*\]", "", part)  # what is in [ ] or behind \ has no special meaning
    return bare.count("(") == bare.count(")") and not re.match(r"[^(]*\)", bare) and "|" not in re.sub(r"\([^()]*\)", "", bare)


# --- One line of an item ------------------------------------------------------------------------------------

def _pieces(text: str, shortest: int, values: bool = False):
    """Every piece of a text, the short ones first, without values unless they are allowed. ^ and $ are the beginning and the end of the line."""
    for size in range(shortest, len(text) + 1):
        found = [text[i:i + size] for i in range(len(text) - size + 1)]
        yield from sorted({p for p in found if (values or "#" not in p) and len(p.strip(" ^$")) > 1}, key=lambda p: (p[0] == " " or p[-1] == " ", p[0] == "^" or p[-1] == "$", text.index(p)))


def _regex(piece: str) -> str:
    head, tail = piece.startswith("^"), piece.endswith("$")
    return ("^" if head else "") + _escape(piece[head:len(piece) - tail]).replace("#", "\\d") + ("$" if tail else "")


def _found(piece: str, lines: str) -> bool:
    """Would the expression for this piece also find one of these lines? # in them can be any number, and what has a special meaning stands for any character."""
    head, tail = piece.startswith("^"), piece.endswith("$")
    bare = piece[head:len(piece) - tail]
    if not re.search(r"[\d#]", bare) and not _SPECIAL.search(bare):
        return piece in lines
    parts = ("[\\d#]" if x == "#" else f"(?:{x}|#)" if x.isdigit() else "[^^$\n]" if _SPECIAL.match(x) else re.escape(x) for x in re.findall(r"\d+|\D", bare))
    return bool(re.search(("\\^" if head else "") + "".join(parts) + ("\\$" if tail else ""), lines))


def modifier(words: Words, t: str, least: float | None = None, same: frozenset[str] = frozenset(), wanted: tuple[str, ...] = ()) -> str | None:
    """The shortest expression for a modifier with at least this value. same: lines that may be found as well (the others of the same group).
    None if every expression would also find another line."""
    first, *more = words.wordings(t)
    same = same.union([first, *more], *(x.split("\n") for x in words.texts(t)))
    if (not least or "#" not in t) and (skills := words.skill(t)):
        return _skill(words, [(n.lower(), z.lower()) for n, z in skills], words.lines(wanted), same)
    if (out := _line(words, t, first, least, same, wanted)) and more:
        top = str(int(max((everything().get(t) or {}).get("to") or 1, least or 1)))
        out = join([out, *(x for z in more if not re.search(out, z.replace("#", top)) and (x := _line(words, t, z, least, same, wanted)))])
    return out


def _line(words: Words, t: str, low: str, least: float | None, same: frozenset[str], wanted: tuple[str, ...]) -> str | None:
    """The expression for one line of a modifier."""
    bare = re.sub(r"\d+", "#", low)  # “볼트 1개 추가 장전” is “볼트 #개 추가 장전” with a certain value, so that one may be found
    line, others = f"^{low}$", [x for x in words.parts(wanted) if x[0] not in same and re.sub(r"\d+", "#", x[0]) != bare]
    places, info = [m.start() for m in re.finditer("#", line)], everything().get(t) or {}
    if not least or least <= 0 or not places:
        everywhere = "\n".join(f"^{z}$" for z, *_ in others)
        if piece := next((p for p in _pieces(line, min(SHORTEST, len(line))) if not _found(p, everywhere) and not words.in_a_name(p)), None):
            return _regex(piece)
        if not places:
            return None
        number, whole = "\\d", True  # any value
    else:
        whole = info.get("whole", True)
        number = at_least(int(-(-least // 1)) if whole else int(least), len(str(int(words.highest(t, wanted) if info.get("to") else least))))
    # The last digits are enough for a number. If the sign in front of it counts as well, all of them have to fit
    signed = number + "+" if number.endswith("\\d") else number
    if number == "\\d" and whole and not info.get("whole", True):
        signed = "[\\d.,]+"
    number, signed = (f"({x})" if "|" in x else x for x in (number, signed))
    at = places[1] if len(places) == 2 and "# to #" in t else places[0]
    before, after = line[:at], line[at + 1:]
    # Right behind the value comes its range or the text. Inside of the range a number is followed by - or )
    stop = "" if not whole else "(\\(|$)" if after[0] == "$" else f"[({after[0] if after[0] not in ']-' else ''}]"
    # With 1.5 the 5 alone is not the value, so what is in front of it counts as well. ^ and + also help if another line ends with the same words
    signs = [x for x in ("^", "+", "^+", "^-") if before.endswith(x)]
    guards = (["", *signs] if whole else signs[-1:] or [before[-1]])
    options, behind = [], after[1:] if whole else after
    for guard in guards:
        rows = [x for x in others if x[3] and x[3].endswith(guard if guard in signs else "")]
        front, sign = before[:len(before) - len(guard)], _regex(guard) if guard.startswith("^") else _escape(guard)
        value = f"{sign}{signed if guard else number}{stop}"
        tails = "\n".join(x[2] for x in rows)
        if piece := next((p for p in _pieces(behind, ENOUGH) if not _found(p, tails)), None):  # a piece behind the value
            options.append(f"{value}.*{_regex(piece)}")
        if len(front) > 1:  # or in front of it
            heads = _heads(x[1] for x in rows)
            if "#" not in front and (piece := next((p for p in _pieces(front, ENOUGH) if not _found(p, heads)), None)):
                options.append(f"{_regex(piece)}.*{value}")
            if not options:
                options += _both(front, behind, rows, lambda a, p: f"{_regex(a)}.*{value}.*{_regex(p)}")  # noqa: B023 - used right here
    if not options:
        guard = "" if whole else _regex(guards[0]) if guards[0].startswith("^") else _escape(guards[0])
        return (_next_to_it(line, [at], others, f"{guard}{number}" + ("" if whole else "[.\\d]*") + "(\\(.*\\))?", len(before) - (0 if whole else len(guards[0])))
                or _in_front(before, after, others, signed, stop, int(max(words.highest(t, wanted), least or 1)))
                # “#% de vie régénérée …” next to “# de vie régénérée …” and “… octroient également #% de vie régénérée …”
                or (_next_to_it(line, [at], [x for x in others if x[3] == "^"], f"^{signed}" + ("" if whole else "[.\\d]*") + "(\\(.*\\))?", 0) if before == "^" else None))
    return min(options, key=len)


def _skill(words: Words, skills: list[tuple[str, str]], lines: list[str], same: set[str]) -> str | None:
    """The skill of an item. Its level can be in front of its name, behind it or missing, so a piece of the name is best. If another skill has the same word in its name,
    “Blink” and “Sand Blink”, each line needs a piece of its own."""
    others, out = "\n".join(f"^{z}$" for z in lines if z not in same.union(*skills)), []
    for name in dict.fromkeys(n for n, _ in skills):
        mine = [f"^{z}$" for n, z in skills if n == name]  # “賦予技能: 等級 # 釋放” and “賦予技能：釋放”: the blank is only in one of them
        if piece := next((p for p in _pieces(f" {name}", min(SHORTEST, len(name) + 1)) if all(p in z for z in mine) and not _found(p, others) and not words.in_a_name(p)), None):
            out.append(_regex(piece))
            continue
        for line in mine:
            if not (piece := next((p for p in _pieces(line, len(name), True) if name in p and not _found(p, others)), None)):
                return None
            out.append(_regex(piece).replace("\\d", "\\d+"))
    return join(out)


def _heads(texts) -> str:
    """What is in front of a value, with the value: its first digit can belong to the piece in front of it and the rest to the value."""
    return "\n".join(f"{x}#" for x in texts)


def _before(front: str, heads: str) -> str | None:
    """The shortest piece in front of a value that is not in these lines. Another value can only be at its end, because in the game its range comes behind it."""
    first = [front[:k] for k in (2, 3)] if front[:1] == "^" else []  # “^+”: at the beginning of a line a single character can be enough
    return next((a for a in itertools.chain(_pieces(front, 2, True), first) if "#" not in a[:-1] and not _found(a, heads)), None)


def _both(front: str, behind: str, rows: list, text) -> list[str]:
    """A piece in front of the value and one behind it, if neither of them is enough."""
    best = None
    for p in _pieces(behind, 2):
        if best and len(p) + 2 >= best[0] or len(p) > 30:
            break
        a = _before(front, _heads(x[1] for x in rows if _found(p, x[2])))
        if a and (not best or len(a) + len(p) < best[0]):
            best = (len(a) + len(p), a, p)
    return [text(*best[1:])] if best else []


def _next_to_it(line: str, places: list[int], others: list, value: str, front: int | None = None) -> str | None:
    """For “+# a la destreza” next to “+# a la fuerza y a la destreza”: only the text directly behind the value is different."""
    lines = [f"^{re.sub(chr(92) + 'd+', '#', x[0])}$" for x in others]
    best = None
    for at in places:
        after, before = line[at + 1:], line[:at if front is None else front]
        for k in range(min(2, len(after)), len(after) + 1):
            piece = after[:k]
            if "#" in piece or best and k >= len(best):
                break
            shown = "#" + re.sub(r"\d+", "#", piece)
            heads = [z[:z.rindex(shown)] for z in lines if shown in z]
            if not heads:
                text = value + _regex(piece)
            else:
                a = _before(before, _heads(heads))
                text = a and f"{_regex(a)}.*{value}{_regex(piece)}"
            if text and (not best or len(text) < len(best)):
                best = text
    return best


def _in_front(before: str, after: str, others: list, number: str, stop: str, top: int) -> str | None:
    """If no piece is enough, the text directly in front of the value, as much of it as it takes: “방어도 #% 증가” next to “방어도 및 회피 #% 증가”. If that is not enough
    either, a piece behind it, “… also grant #% increased Armour” next to “… also grant Break #% increased Armour”, or all that is behind it."""
    lines = "\n".join(x[0].replace("#", n) for x in others for n in (f"{top}", f"{top}(1-{top})"))
    for value, behind in ((number + stop, after[1:] if stop else after), (f"{number}(\\(.*\\))?{_regex(after)}", "")):
        head = ""
        for k in range(2, len(before) + 1):
            if "#" in before[-k:]:
                break
            head = _regex(before[-k:]) + value
            if not re.search(head, lines, re.M):
                return head
        rest = "\n".join(lines[m.end():].partition("\n")[0] + "$" for m in re.finditer(head, lines, re.M)) if head and behind else ""
        if rest and (piece := next((p for p in _pieces(behind, 2) if not _found(p, rest)), None)):
            return f"{head}.*{_regex(piece)}"
    return None


def _labelled(words: Words, label: str, chosen: list[str]) -> str:
    """“Item Class: Rings” and “Item Class: Belts” → s: (ri|be)"""
    chosen_low = [c.lower() for c in chosen]
    others = [z for z in words.lines() if z not in chosen_low]
    best = None
    for k in range(2, len(label) + 1):
        head, parts = label[-k:].lower(), []
        for c in chosen_low:
            rest = c[len(label):]
            parts.append(next((head + rest[:n] for n in range(1, len(rest) + 1) if not any(head + rest[:n] in z for z in others)), head + rest + "$"))
        text = join([_regex(p) for p in parts])
        best = text if best is None or len(text) < len(best) else best
    return best


# --- The whole search ---------------------------------------------------------------------------------------

def build(choice: dict, words: Words) -> dict:
    """The search string for what has been clicked.

    choice: {"classes": […], "rarities": […], "level": least item level, "rows": [{"mods": [{"text", "min"}], "not": bool}], "rest": [terms to keep]}.
    Every row has to fit, inside a row one modifier is enough. → {"string", "length", "unknown": modifiers without words in this language,
    "unclear": modifiers that cannot be told apart from another one, "also": other skills with the same name, "low": [{"text", "to"}], modifiers that never
    reach 1, with their highest value: their number is left out}"""
    terms, unknown, unclear, also, low, wanted = [], [], [], [], [], tuple(c for c in classes() if c in (choice.get("classes") or []))
    if chosen := [r for r in RARITIES if r in (choice.get("rarities") or [])]:
        if len(chosen) < len(RARITIES):
            terms.append(_labelled(words, words.rarity_label, [words.rarity(r) for r in chosen]))
    if wanted:
        terms.append(_labelled(words, words.class_label, [words.item_class(c) for c in wanted]))
    if level := int(choice.get("level") or 0):
        label = words.level_label.lower()
        others = [z for z in words.lines() if not z.startswith(label)]
        k = next(k for k in range(2, len(label) + 1) if k == len(label) or not any(label[-k:] + "#" in z for z in others))
        number = at_least(level, 2)
        terms.append(_escape(label[-k:]) + (f"({number})" if "|" in number else number))
    out = [f'"{t}"' for t in terms if t]
    for row in choice.get("rows") or []:
        text, *more = _row(row, words, wanted)
        unknown, unclear, also, low = unknown + more[0], unclear + more[1], also + more[2], low + more[3]
        if text:
            out.append(f'"{text}"' if not row.get("not") else f'"!({text})"' if not _complete(text) else f'"!{text}"')
    string = " ".join(out + [str(t) for t in choice.get("rest") or []])
    return {"string": string, "length": len(string), "limit": LIMIT, "unknown": list(dict.fromkeys(unknown)), "unclear": list(dict.fromkeys(unclear)), "also": list(dict.fromkeys(also)), "low": low}


def _row(row: dict, words: Words, wanted: tuple[str, ...]) -> tuple[str, list[str], list[str], list[str], list[dict]]:
    """(expression, modifiers without words in this language, modifiers that cannot be told apart from another one, other skills it finds, modifiers that never reach 1)"""
    mods = [m for m in row.get("mods") or [] if m.get("text") in everything()]
    unknown = [m["text"] for m in mods if not words.known(m["text"])]
    mods = [m for m in mods if words.known(m["text"])]
    # “Charms gain 0.35 charges per Second”: an expression for “from 1” would find every value
    low = [{"text": m["text"], "to": top} for m in mods if m.get("min") and "#" in m["text"] and (top := words.highest(m["text"], wanted)) < 1]
    mods = [{**m, "min": None} if any(x["text"] == m["text"] for x in low) else m for m in mods]
    same = frozenset(z for m in mods for z in words.wordings(m["text"])) if len({m.get("min") or 0 for m in mods}) == 1 else frozenset()
    found = [(m["text"], modifier(words, m["text"], m.get("min"), same, wanted)) for m in mods]
    text = join([p for _, p in found if p])
    return text, unknown, [t for t, p in found if not p], _same_name(text, [t for t, _ in found if words.skill(t)], words), low


def _same_name(text: str, skills: list[str], words: Words) -> list[str]:
    """In Chinese “Conduit” and “Lightning Conduit” are both “導雷”, so nobody can only look for one of them."""
    if not text or not skills:
        return []
    rx, chosen = re.compile(text, re.I), {re.sub(r"^Grants Skill: (?:Level # )?", "", t) for t in skills}
    lines = [x.replace("#", "11") for x in (*words.skill_lines, words.skill_label + "@")]
    return [f"{own[0]} ({n})" if own[0] != n else n for n, own in words.skill_names.items() if n not in chosen and any(rx.search(x.replace("@", z).lower()) for z in own for x in lines)]


# --- Going on with a search that is already there -----------------------------------------------------------

MOST = 12  # a term that finds more modifiers than this says too little to show them one by one
SECONDS = .3  # for one term
ALL_TERMS = 2
WAYS = 500_000  # through one expression. With more of them it gets the beginnings of the texts first
_TOKEN = re.compile(r"\\.|\[\^?\]?(?:\\.|[^\]\\])*\]|\(\?:|[*+?]|\{[\d,]*\}|.")


class TooSlow(Exception):
    pass


class NotShown(Exception):
    """This term finds something that no click can stand for."""


def _explodes(pattern: str) -> bool:
    """Is there a repeated group with a choice inside, for example “(.*)*” or “(a|b)+”? Or does it look at what comes later?"""
    groups: list[bool] = []  # those that are open: is there a choice inside?
    for x, repeated in re.findall(r"(\\.|\[\^?\]?(?:\\.|[^\]\\])*\]|\(\?<?[=!]|\((?:\?:)?|\)|[*+?{|])([*+{]?)", pattern):
        if x.startswith("(?") and x != "(?:":
            return True
        if x.startswith("("):
            groups.append(False)
        elif x == ")" and groups and groups.pop() and repeated:
            return True
        if x in "*+?{|" or repeated:
            groups = [True] * len(groups)
    return False


def _ways_through(pattern: str) -> int:
    """How many ways there can be through a line of 100 letters, at most."""
    groups = [[0, 1]]  # those that are open: the sum of the alternatives before, the product of this one
    times = lambda x: 100 if x in ("*", "+") or x.endswith(",}") else 2 if x == "?" else 100 if "," in x else 1  # noqa: E731
    for x in _TOKEN.findall(pattern):
        if x in ("(", "(?:"):
            groups.append([0, 1])
        elif x == ")" and len(groups) > 1:
            groups[-2][1] *= sum(groups.pop())
        elif x == "|":
            groups[-1] = [sum(groups[-1]), 1]
        elif x in ("*", "+", "?") or x[0] == "{" and len(x) > 1:
            groups[-1][1] *= times(x)
    return sum(groups[0])


def _alternatives(pattern: str) -> list[str]:
    """The expression with a single way through it, once for each: “ring|to (fire|cold) res” → “ring”, “to (fire) res”, “to (cold) res”."""
    tokens = _TOKEN.findall(pattern)
    parts, there = [[0, len(tokens), None, 0]], [0]  # every part between “(”, “|” and “)”: start, end, the part around its group, group. there: the open ones
    for i, x in enumerate(tokens):
        if x == "|":
            part = parts[there[-1]]
            part[1], there[-1] = i, len(parts)
            parts.append([i + 1, len(tokens), *part[2:]])
        elif x in ("(", "(?:"):
            parts.append([i + 1, 0, there[-1], len(parts)])
            there.append(len(parts) - 1)
        elif x == ")":
            parts[there.pop()][1] = i
    out = []
    for n, part in enumerate(parts):
        left, at = set(range(len(tokens))), n if sum(p[3] == part[3] for p in parts) > 1 else None
        if at is None:
            continue
        while at is not None:  # without the other parts of its group, and of all groups around it
            for k, p in enumerate(parts):
                if k != at and p[3] == parts[at][3]:
                    left -= set(range(p[0] - (k > at), p[1] + (k < at)))
            at = parts[at][2]
        out.append("".join(tokens[i] for i in sorted(left)))
    return out or [pattern]


def _any_number(pattern: str) -> str | None:
    """The same expression for all numbers: “[3-9]\\d[.\\d]*% to” → “\\d+% to”. None if it has something like “[^0-4]”."""
    out, number = [], False
    for x in _TOKEN.findall(pattern):
        if x.isdigit() or x == "\\d" or re.fullmatch(r"\[(?=.*(?:\d|\\d))(?:[\d.,-]|\\d)+\]", x):
            out.append("" if number else "\\d+")
            number = True
        elif x[0] == "[" and re.search(r"\d|\\[dDwW]", x):
            return None
        elif number and (x in ("*", "+", "?") or x[0] == "{"):
            if out[-1] and (x in "*?" or x.startswith("{0")):
                out[-1] = "\\d*"
        else:
            number = False
            out.append(x)
    return "".join(out)


class Limited:
    """An expression with a time limit. Some would keep the app busy forever, for example “.*.*.*.*.*.*x”. A single search cannot be interrupted, but they
    need longer for every letter more. So they get the beginnings of the texts first, one letter more each time."""

    def __init__(self, pattern: str, texts: list[str], end: float):
        self.rx, self.end = re.compile(pattern, re.I), min(time.thread_time() + SECONDS, end)
        loose = _any_number(pattern)
        self.any_number = loose is not None
        self.loose = re.compile(re.sub(r"^(\.\*)+", "", loose if self.any_number else pattern), re.I | re.M)  # “.*ring” finds the same lines as “ring”, but needs much longer
        self.one_by_one = bool(re.search(r"\[\^|\\[ADWZ]", pattern))  # “[^:]*” would go on into the next lines
        if _explodes(pattern):
            raise TooSlow
        if _ways_through(pattern) > WAYS:
            for x in texts:
                for n in range(len(x)):
                    self.search(x[:n + 1])

    def search(self, text: str) -> re.Match | None:
        return self._in_time(self.rx.search(text))

    def _in_time(self, found: re.Match | None) -> re.Match | None:
        if time.thread_time() > self.end:
            raise TooSlow
        return found

    def might_find(self, lines: str) -> bool:
        """Whether it finds one of these lines if their numbers were different ones, except for “[^0-4]”. That is quick to say, and most of them it does not find."""
        return any(self._in_time(self.loose.search(x)) for x in (lines.split("\n") if self.one_by_one else (lines,)))


def read(string: str, words: Words) -> dict:
    """The other way round: what does this search find? → choice as for build(). What cannot be shown by clicking stays as it is in “rest”, also if the string of the click would
    find other items than the term."""
    choice: dict = {"classes": [], "rarities": [], "level": 0, "rows": [], "rest": []}
    level = [f"{words.level_label}{n}".lower() for n in range(1, 100)]
    kinds, rarities, bases = {c: words.item_class(c).lower() for c in classes()}, {x: words.rarity(x).lower() for x in RARITIES}, [x.lower() for x in words.bases]
    properties = [x.lower().replace("#", "50") for x in words.properties]
    texts = sorted({*level[-1:], *properties, *kinds.values(), *rarities.values(), *(few.rpartition("\n")[2] for _, few in words.values.values())}, key=len)
    end, read_from = time.thread_time() + ALL_TERMS, {}  # what each click was read from
    for quoted, bare in re.findall(r'"([^"]*)"|(\S+)', string or ""):
        term, whole = quoted or bare, f'"{quoted}"' if quoted else bare
        no = term.startswith("!")
        if not term.lstrip("!"):
            continue
        try:
            rx = Limited(term.lstrip("!").lower() if "\\" not in term else term.lstrip("!"), texts, end)
            other = any(rx.search(x) for x in properties)  # also finds something that is no modifier
            in_classes = [c for c, z in kinds.items() if rx.search(z)]
            in_rarities = [x for x, z in rarities.items() if rx.search(z)]
            levels = [n for n, z in enumerate(level, 1) if rx.search(z)]
            mods = [m for t, z in words.values.items() if (m := _finds(rx, *z, t))]
            if "|" in term and (term.count("|") > 99 or not all(_is_shown(Limited(x, [], rx.end), words, [] if in_classes or in_rarities or levels else mods) for x in _alternatives(term.lstrip("!")))):
                raise NotShown  # “rare|mageblood”: what no click can stand for would be gone
            # “rarity: rare|movement speed” finds more than rare items: a click only stands for the whole term if everything else it finds has the same words, like “ring” in “Iron Ring”
            found = {m[0] for z in (*properties, *bases, *level, *kinds.values(), *rarities.values()) if (m := rx.search(z))}
            only = lambda those, also=(): all(any(x in z for z in those) for x in (*found, *also))  # noqa: B023, E731 - used right away
            found_mods = {m.pop("found") for m in mods}
        except (re.error, OverflowError, RecursionError, TooSlow, NotShown):
            choice["rest"].append(whole)
            continue
        if in_rarities and not in_classes and not no and not choice["rarities"] and len(in_rarities) < len(RARITIES) and only([rarities[x] for x in in_rarities], found_mods):
            choice["rarities"], read_from["rarities"] = in_rarities, (whole, rx)
        elif in_classes and not no and not choice["classes"] and len(in_classes) < len(classes()) and len(mods) <= 2 * MOST and only([kinds[c] for c in in_classes], found_mods):
            choice["classes"], read_from["classes"] = in_classes, (whole, rx)
        elif levels and levels == list(range(levels[0], 100)) and not no and not mods and not choice["level"] and only(level):
            choice["level"], read_from["level"] = levels[0], (whole, rx)
        elif 0 < len(mods) <= MOST and not other and not (in_classes or in_rarities or levels) and only([_searched(words.modifier(m["text"])).lower() for m in mods]):  # “rarity” is on every item, and !rare means no rare items at all
            read_from[len(choice["rows"])] = whole, rx
            choice["rows"].append({"mods": mods, "not": no})
        else:
            choice["rest"].append(whole)
    left = ALL_TERMS
    def certain(what: str | int, pattern: str, wanted: tuple[str, ...] = ()) -> bool:  # noqa: E306
        nonlocal left
        whole, rx = read_from[what]
        rx.end = (start := time.thread_time()) + min(SECONDS, left)
        try:
            if pattern and _the_same(rx, Limited(pattern, [], rx.end), words, wanted):
                return True
        except TooSlow:
            pass
        finally:
            left -= time.thread_time() - start
        choice["rest"].append(whole)
        return False

    for what in ("classes", "rarities", "level"):
        if choice[what] and not certain(what, build({what: choice[what]}, words)["string"].strip('"')):
            choice[what] = 0 if what == "level" else []
    wanted, rows = tuple(c for c in classes() if c in choice["classes"]), choice["rows"]
    there = modifiers(wanted)
    for row in rows if wanted else ():  # a modifier that these items cannot have was not meant
        row["mods"] = [m for m in row["mods"] if m["text"] in there] or row["mods"]
    choice["rows"] = [row for i, row in enumerate(rows) if not (found := _row(row, words, wanted))[1] + found[2] and certain(i, found[0], wanted)]
    return choice


def _the_same(old: "Limited", new: "Limited", words: Words, wanted: tuple[str, ...]) -> bool:
    """Whether both expressions find the same items of these classes. Each line of an item counts, so “ask” does not only stand for “Item Class: Flasks” if a modifier has the word as well."""
    kinds = {c: words.item_class(c).lower() for c in classes() if not wanted or c in wanted}
    every = [*(words.rarity(x).lower() for x in RARITIES), *(f"{words.level_label}{n}".lower() for n in range(1, 101)), *(x.lower().replace("#", n) for x in words.properties for n in ("10", "50")),
             *(["", *kinds.values()] if len(kinds) > 1 else [])]
    if any(bool(old.search(x)) != bool(new.search(x)) for x in every):
        return False
    always = {c for c, x in kinds.items() if old.search(x) and new.search(x)}  # its class is enough, no matter what else such an item has
    for of, x in words.names_of_items:
        if of & kinds.keys() - always and bool(old.search(x)) != bool(new.search(x)):
            return False
    known = everything()
    for t, lines in words.numbered.items():
        if set(known[t].get("classes") or kinds) & kinds.keys() <= always or not (old.might_find(lines) or new.might_find(lines)):
            continue
        for ways in words.shown_as(t):  # nobody knows in which way it is written, so a click has to find all of them
            here = [any(new.search(z) for z in way) for way in ways]
            if not (all(here) if any(old.search(z) for way in ways for z in way) else not any(here)):
                return False
    return True


def _with_digits(line: str) -> str:
    return "\n".join(line.replace("#", n) for n in (("1", "10", "100", "100(0-0)") if "#" in line else ("",)))


def _is_shown(rx: Limited, words: Words, mods: list[dict]) -> bool:
    """Whether the clicks for a search stand for this part of it as well. mods: the modifiers they show, none if they show a class, a rarity or the item level. No item
    has “1..% to fire res”: next to “to maximum life” it would be gone without a word, but in “([1-9]..|[34].)% to fire res” the other half shows the same modifier."""
    return any(rx.might_find(words.numbered[m["text"]]) for m in mods) if mods else rx.might_find(words.labels)


def _finds(rx: Limited, every: str, few: str, t: str) -> dict | None:
    """{"text", "min", "found"} if the expression finds this modifier, min is the least value it accepts, found the part of the line that it finds. every, few: Words.values"""
    if rx.any_number and not rx.might_find(few):
        return None
    lines = every.split("\n")
    if len(lines) == 1:
        return {"text": t, "min": None, "found": m[0]} if (m := rx.search(every)) else None
    half = len(lines) // 2
    for shown in (lines[:half], lines[half:]):  # perhaps it only finds values with a range
        if found := rx.search(shown[-1]):
            fits = [bool(rx.search(z)) for z in shown]
            least = fits.index(True)
            if not all(fits[least:]):  # “[13]\d”: a click stands for every value from the least one on
                raise NotShown
            return {"text": t, "min": least + 1 if least else None, "found": found[0]}
    if any(rx.search(z) for z in lines):  # “2\d”, or “[+][3-9][0-9] to” finds +99, but not +100
        raise NotShown
    return None


# --- Suggestions ----------------------------------------------------------------------------------------------

RESISTANCE = {"fire": "+#% to Fire Resistance", "cold": "+#% to Cold Resistance", "lightning": "+#% to Lightning Resistance"}
SPELL = ("+# to Level of all Spell Skills", "#% increased Spell Damage", "#% increased Cast Speed")
ATTACK = ("#% increased Physical Damage", "Adds # to # Physical Damage", "#% increased Attack Speed")
LEVELS = {"physical": "+# to Level of all Physical Spell Skills", "fire": "+# to Level of all Fire Spell Skills", "cold": "+# to Level of all Cold Spell Skills",
          "lightning": "+# to Level of all Lightning Spell Skills", "chaos": "+# to Level of all Chaos Spell Skills", "minions": "+# to Level of all Minion Skills"}
SHIELDS = ("Tower Shields", "Crest Shields", "Targes", "Bucklers")
BY_SLOT = {"Helmet": ["Helmets"], "Body Armour": ["Body Armours"], "Gloves": ["Gloves"], "Boots": ["Boots"], "Belt": ["Belts"], "Amulet": ["Amulets"], "Ring": ["Rings"],
           "Life Flask": ["Life Flasks"], "Mana Flask": ["Mana Flasks"], "Charm": ["Charms"]}


def template(line: str) -> str | None:
    """“+21% to Fire Resistance” → the modifier in the game data, None if there is none."""
    t = _VALUE.sub("#", line.strip())
    return t if t in everything() else None


def suggestions(missing: list[str], weapons: list[str], focus: list[str], speed: int, guide: list[dict]) -> list[dict]:
    """[{"name", "choice"}] from what the app knows: missing resistances, weapons and focus of the build, movement speed of the boots, gear of the guide."""
    there, all_classes = everything(), classes()
    row = lambda texts, least=None: {"mods": [{"text": t, "min": least} for t in texts if t in there], "not": False}  # noqa: E731
    out: list[dict] = []

    def idea(name: str, kinds: list[str], rows: list[dict], guide: bool = False) -> None:
        if all(r["mods"] for r in rows):
            out.append({"name": name, "guide": guide, "choice": {"classes": kinds, "rarities": ["Magic", "Rare"], "rows": rows}})

    if lines := [RESISTANCE[e] for e in missing if e in RESISTANCE]:
        idea("Resistances you need", ["Rings", "Amulets", "Belts", "Helmets", "Gloves", "Boots", "Body Armours"], [row(lines)])
    weapons = [w for x in weapons for w in (SHIELDS if x == "Shields" else (x,)) if w in all_classes]
    weapon_only = [w for w in weapons if w not in SHIELDS and w != "Quivers"]
    wanted = [LEVELS[f] for f in focus if f in LEVELS] if "spells" in focus or "minions" in focus else []
    wanted += list(SPELL if "spells" in focus else ATTACK if "attacks" in focus or weapon_only and "minions" not in focus else ())
    if weapon_only:
        idea("Weapon for your build", weapon_only, [row(wanted)])
    if speed < 30:
        idea("Faster boots", ["Boots"], [row(["#% increased Movement Speed"], speed + 5)])
    for g in guide:
        slot, lines = re.sub(r" \d$", "", g["slot"]), list(dict.fromkeys(t for v in g.get("values") or [] if (t := template(v))))
        kinds = BY_SLOT.get(slot) or [class_of(p) for p, rows in (gamedata.data().get("bases") or {}).items() if any(b[0] == g.get("item") for b in rows)][:1]
        if kinds and lines and not any(x["choice"]["classes"] == kinds and x["guide"] for x in out):
            idea(f"Guide: {slot}", kinds, [row(lines)], True)
    return out
