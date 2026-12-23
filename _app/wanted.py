# -*- coding: utf-8 -*-
"""What to look for: which modifiers would help this character most, slot by slot.

Every modifier that can drop at the level of the character is put on the item that is worn, but without its other modifiers, and Path of Building 2 calculates what that changes.
So all of them are compared under the same conditions, including those the item already has. What is missing most is calculated again on top of everything that is worn. How likely a modifier is, is not known and not said."""
from __future__ import annotations

import re

import gamedata
import pob_calc

MOST_AFFIXES = 3           # prefixes and suffixes each on a rare item
SPIRIT = .1                # for one percent. Less than in pob_calc.worth(): more of it only helps with another persistent skill, but a passive with Spirit in use must not look cheap
LEAST = .5                 # less is not worth a line, see pob_calc.worth()
SKIPPED = ("Charms", "Life Flasks", "Mana Flasks", "Jewels")  # nothing of it is in the numbers of the character
_BLOCK = re.compile(r"^\{ (?:\w+ )*(?:Prefix|Suffix|Unique) Modifier\b")
_LOCAL = re.compile(r"^(?:Quality \(|Armour: |Evasion Rating: |Energy Shield: |Block Chance: |Physical Damage: |Elemental Damage: |Fire Damage: |Cold Damage: |Lightning Damage: |Chaos Damage: "
                    r"|Critical Hit Chance: |Attacks per Second: |Spirit: |Reload Time: )")
LIMIT = re.compile(r"^Maximum\w*Resist")  # the group of a modifier: MaximumFireResist, MaximumChaosResistance, MaximumResistances
_RANGE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_LINE = "\n--------\n"


def bare(text: str) -> str:
    """The item without prefixes and suffixes, also of a unique. Base, quality, implicit modifiers and runes stay. The values in the header go, because the modifiers are in them."""
    out, inside = [], False
    for z in text.replace("\r\n", "\n").strip().split("\n"):
        if _BLOCK.match(z):
            inside = True
        elif z.startswith(("{", "----")):
            inside = False
        if not inside and not (_LOCAL.match(z) and not z.startswith("Quality (")):
            out.append(z)
    text = re.sub(r"^Rarity: Unique$", "Rarity: Rare", "\n".join(out), flags=re.M)
    return re.sub(r"(?:-{8}\n)+(?=-{8}(?:\n|$))", "", text).strip()


def middle(text: str) -> str:
    """“(31-35)% increased Cast Speed” → “33% increased Cast Speed”"""
    def one(m: re.Match) -> str:
        digits = max(len(x.partition(".")[2]) for x in m.groups())
        return f"{(float(m[1]) + float(m[2])) / 2:.{digits}f}"
    return _RANGE.sub(one, text)


def possible(item: dict, level: int) -> list[dict]:
    """The best tier of every modifier that a drop at this level can have: [{"kind", "name", "groups", "text", "level"}]"""
    page, best = gamedata.page_for(item), {}
    if not page or item.get("class") in SKIPPED:
        return []
    for name, kind, needs, groups, text in gamedata.data()["pages"][page]["normal"]:
        key = (kind, tuple(groups), gamedata._template(text))
        if needs <= level and (key not in best or needs >= best[key]["level"]):
            best[key] = {"kind": "prefix" if kind == 1 else "suffix", "name": name, "groups": groups, "text": text, "level": needs}
    return list(best.values())


def worn(item: dict) -> tuple[dict, set[str]]:
    """What the item has already: ({(groups, modifier without its values): text}, all its groups). It cannot get a second modifier of a group.

    item: as it comes from gamedata.enrich()"""
    own, groups = {}, set()
    for m in item["mods"]:
        if m["kind"] in ("prefix", "suffix") and (info := m.get("info")):
            own[(tuple(info["groups"]), gamedata._template(gamedata._mod_text(m)))] = " / ".join(m["lines"])
            groups |= set(info["groups"])
    return own, groups


def with_modifier(base: str, mod: dict) -> str:
    """The bare item with this one modifier, in the middle of its range."""
    head = f"{{ {mod['kind'].title()} Modifier \"{mod['name']}\" }}\n"
    return base + _LINE + head + "\n".join(middle(x) for x in mod["text"].split(" / "))


def value(effect: dict, choice: str = "") -> float:
    """What it is worth for this choice, in percent: "" everything, "survive" the largest hits, otherwise the damage of the skill with this name."""
    if not choice:
        return pob_calc.worth(effect) - sum((o.get("percent") or 0) * (pob_calc.WORTH_CHARACTER["spirit"] - SPIRIT) for o in effect["other"] if o["key"] == "spirit")
    if choice == "survive":
        return sum(d["percent"] or 0 for d in effect["defence"]) / len(pob_calc.HITS)
    return pob_calc.total(next((s for s in effect["skills"] if s["name"] == choice and "hit" in s), None))


def best_together(rows: list[dict], choice: str = "") -> float:
    """What the best three prefixes and suffixes are worth together. An item has only one modifier of a group."""
    total = 0.0
    for kind in ("prefix", "suffix"):
        used, n = set(), 0
        for r in sorted((r for r in rows if r["kind"] == kind), key=lambda r: -r["value"][choice]):
            if n < MOST_AFFIXES and r["value"][choice] > 0 and not used & set(r["groups"]):
                used |= set(r["groups"])
                total, n = total + r["value"][choice], n + 1
    return total


def missing_most(rows: list[dict], choice: str, on_top) -> tuple[dict | None, bool]:
    """The modifier that would help most on top of everything that is worn now: ({"row": its number, "effect"} or None, False as long as it is not known).

    rows: of slot(). Their values are for the item without its own modifiers. With these a resistance can be full already, and more of it brings nothing.
    on_top(number of a row): what it changes then, None as long as that is not calculated"""
    best, most = None, 0.0
    for n in sorted((n for n, r in enumerate(rows) if not r["taken"] and r["value"][choice] >= LEAST), key=lambda n: -rows[n]["value"][choice]):
        if rows[n]["value"][choice] <= most:  # hardly any modifier does more next to others than alone
            break
        effect = on_top(n)
        if effect is None:
            return None, False
        if effect and (worth := round(value(effect, choice), 1)) >= LEAST and worth > most:
            best, most = {"row": n, "effect": effect}, worth
    return best, True


def slot(rows: list[dict], own: dict, choices: list[str]) -> dict:
    """{"rows", "own", "best", "limits"}. rows: possible() with "effect". own: what the modifiers of the worn item do. Both numbers for every choice, and only rows that help with one of them.
    limits: rows with a higher maximum of a resistance that help with none. That can be different next to the other modifiers, if these fill the resistance up."""
    for r in rows:
        r["value"] = {c: round(value(r["effect"], c), 1) for c in choices}
    return {"rows": sorted((r for r in rows if max(r["value"].values()) >= LEAST), key=lambda r: -r["value"][""]), "own": {c: round(value(own, c), 1) for c in choices},
            "best": {c: round(best_together(rows, c), 1) for c in choices}, "limits": [r for r in rows if max(r["value"].values()) < LEAST and any(LIMIT.match(g) for g in r["groups"])]}
