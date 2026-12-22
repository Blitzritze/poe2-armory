# -*- coding: utf-8 -*-
"""What can be made of an item with the currency in the stash, without an AI.

The rules are the texts of the game on the currency itself. For every step the module says what is certain, what is left to chance and what can be lost.
How likely a modifier is, is not known and not said. What a modifier is worth for the character, Path of Building 2 calculates (server.py)."""
from __future__ import annotations

import re

import gamedata
import wanted

KINDS = ("prefix", "suffix")
MOST = {"Magic": 1, "Rare": wanted.MOST_AFFIXES}  # prefixes and suffixes each
# Minimum Modifier Level of the normal, the Greater and the Perfect one. The game does not allow them on items below this level
LEVELS = {"Orb of Transmutation": (0, 44, 70), "Orb of Augmentation": (0, 44, 70), "Regal Orb": (0, 35, 50), "Exalted Orb": (0, 35, 50), "Chaos Orb": (0, 35, 50)}
OMENS = {  # what an omen does with the next orb: (orb, "prefix" or "suffix" if only this kind, otherwise what else)
    "Omen of Sinistral Alchemy": ("Orb of Alchemy", "most prefixes"), "Omen of Dextral Alchemy": ("Orb of Alchemy", "most suffixes"),
    "Omen of Sinistral Coronation": ("Regal Orb", "prefix"), "Omen of Dextral Coronation": ("Regal Orb", "suffix"),
    "Omen of Sinistral Exaltation": ("Exalted Orb", "prefix"), "Omen of Dextral Exaltation": ("Exalted Orb", "suffix"), "Omen of Greater Exaltation": ("Exalted Orb", "two"),
    "Omen of Sinistral Erasure": ("Chaos Orb", "removes prefix"), "Omen of Dextral Erasure": ("Chaos Orb", "removes suffix"), "Omen of Whittling": ("Chaos Orb", "removes lowest"),
    "Omen of Sinistral Annulment": ("Orb of Annulment", "removes prefix"), "Omen of Dextral Annulment": ("Orb of Annulment", "removes suffix"), "Omen of Greater Annulment": ("Orb of Annulment", "takes two"),
    "Omen of Sinistral Crystallisation": ("Essence", "removes prefix"), "Omen of Dextral Crystallisation": ("Essence", "removes suffix"),
    "Omen of Sinistral Necromancy": ("Desecration", "prefix"), "Omen of Dextral Necromancy": ("Desecration", "suffix"),
    "Omen of Chance": ("Orb of Chance", "not destroyed"), "Omen of the Ancients": ("Orb of Chance", "any unique"), "Omen of Corruption": ("Vaal Orb", "always changes"),
    "Omen of the Blessed": ("Divine Orb", "only implicit"), "Omen of Sanctification": ("Divine Orb", "sanctify"),
}
LEAST_TO_FRACTURE = 4  # modifiers that can be fractured
JEWELLERY = ("Amulets", "Rings")
# Materials of the castles: they raise a modifier of your choice by one tier, up to this item level
UPGRADES, UPGRADE_UP_TO = {"weapon": ("Sanguar Resin", "Crimson Copper"), "armour": ("Sanguar Thread", "Crimson Leather"), "jewellery": ("Sanguar Oil", "Crimson Silver")}, 35
# These replace a modifier of your choice by a random one: normal, Greater and Perfect Forgemark
FORGEMARKS = {"weapon": ("Crimson Iron", "Sanguine Iron", "Sovereign Iron"), "armour": ("Scarlet Hide", "Incurable Hide", "Undying Hide"), "jewellery": ("Vermilion Gold", "Auric Gold", "Eternal Gold")}
FORGEMARK_LEVELS = (0, 35, 50)
LOCKED = {"Corrupted", "Twice Corrupted", "Mirrored", "Unidentified", "Sanctified"}
TWO_SOCKETS = {"Body Armours", "Staves", "Quarterstaves", "Bows", "Crossbows", "Talismans", "Two Hand Maces", "Two Hand Swords", "Two Hand Axes"}
NO_ARTIFICER = {"Sceptres"}  # the orb names martial weapons, wands, staves and armour


def place(class_: str) -> str | None:
    """Which castle material belongs to this type of item. The game counts quivers with the weapons and belts with the armour."""
    if class_ in JEWELLERY:
        return "jewellery"
    if class_ == "Belts" or class_ in gamedata.ARMOUR or class_ in gamedata.BASES_COMPARED:
        return "armour"
    return None if class_ in wanted.SKIPPED else "weapon"


def loose(text: str) -> str:
    """The item without the values in its header, because the modifiers are in them. Path of Building 2 calculates them again."""
    return re.sub(r"(?:-{8}\n)+(?=-{8}(?:\n|$))", "", "\n".join(z for z in text.replace("\r\n", "\n").strip().split("\n") if z.startswith("Quality (") or not wanted._LOCAL.match(z)))


def without(text: str, n: int) -> str:
    """The item without its prefix or suffix number n."""
    out, i, gone = [], -1, False
    for z in text.split("\n"):
        if z.startswith("{"):
            block = bool(wanted._BLOCK.match(z)) and "Unique" not in z
            i += block
            gone = block and i == n
        elif z.startswith("----"):
            gone = False
        if not gone:
            out.append(z)
    return re.sub(r"(?:-{8}\n)+(?=-{8}(?:\n|$))", "", "\n".join(out)).strip()


def with_rune(text: str, line: str) -> str:
    return text + wanted._LINE + "\n".join(f"{wanted.middle(z)} (rune)" for z in line.split(" / "))


def affixes(item: dict) -> list[dict]:
    return [m for m in item["mods"] if m["kind"] in KINDS]


def can_come(item: dict, kinds: list[str], groups: set[str], orbs: list[dict]) -> list[dict]:
    """Every modifier that the item can still get, in the order of the data: its best tier, and as "weakest" the one that comes with bad luck.

    orbs: a Minimum Modifier Level takes the weaker tiers away, but never the best one, so no modifier is excluded by it."""
    level, least, tiers = item.get("ilvl") or 0, min((o["least"] for o in orbs), default=0), {}
    for e in map(_entry, gamedata.data()["pages"][gamedata.page_for(item)]["normal"]):
        if e["level"] <= level:
            tiers.setdefault((e["kind"], tuple(e["groups"]), gamedata._template(e["text"])), []).append(e)
    out = []
    for m in wanted.possible(item, level):
        if m["kind"] in kinds and not groups & set(m["groups"]):
            low = min((e for e in tiers[(m["kind"], tuple(m["groups"]), gamedata._template(m["text"]))] if e["level"] >= min(least, m["level"])), key=lambda e: e["level"])
            out.append({**m, "weakest": low["text"] if low["text"] != m["text"] else ""})
    return out


def _entry(e: list) -> dict:
    return {"kind": "prefix" if e[1] == 1 else "suffix", "name": e[0], "groups": e[3], "text": e[4], "level": e[2]}


def raised(item: dict) -> list[dict]:
    """Every modifier that has a higher tier: [{"n": which prefix or suffix, "old", and the modifier one tier above}]"""
    order, out = gamedata._index(gamedata.page_for(item))["order"], []
    for n, m in enumerate(affixes(item)):
        info = m.get("info")
        if m["flags"] or not info or not info["fits"] or info["tier"] == 1:
            continue
        same = order[(1 if m["kind"] == "prefix" else 2, tuple(info["groups"]), gamedata._template(gamedata._mod_text(m)))]
        tiers = sorted({e[2] for e in same}, reverse=True)
        out.append({"n": n, "old": " / ".join(m["lines"]), **_entry(next(e for e in same if e[2] == tiers[info["tier"] - 2]))})
    return out


def _step(do: str, sort: str, orbs: list[dict], **more) -> dict:
    return {"do": do, "sort": sort, "orbs": orbs, "kinds": [], "mods": [], "loses": [], "omens": [], **more}


def _sorted(found: list[dict]) -> list[dict]:
    return sorted(found, key=lambda s: ("sure", "open", "loses", "ruin").index(s["sort"]))


def steps(item: dict | None, stash: dict) -> list[dict]:
    """[{"do", "sort": "sure" | "open" | "loses" | "ruin", "orbs": [{"name", "amount", "least"}], "kinds", "mods", "loses", "omens"}]

    sure: the result is known. open: it is random, but nothing is lost. loses: it can get worse, mostly because a modifier can go.
    ruin: afterwards the item can be gone or can never be changed again.
    mods: what can come, or exactly what comes with sort “sure” and with an essence. loses: numbers of the prefixes and suffixes that can go."""
    page = gamedata.page_for(item) if item else None
    if not page or item["rarity"] not in ("Normal", "Magic", "Rare") or LOCKED & set(item["flags"]) or item["class"] in wanted.SKIPPED:
        return []
    gamedata.enrich(item)
    has = {n: v["amount"] for n, v in stash.items() if (v.get("amount") or 0) > 0}
    data, own, level, rarity = gamedata.data()["pages"][page], affixes(item), item.get("ilvl") or 0, item["rarity"]
    count = {k: sum(m["kind"] == k for m in own) for k in KINDS}
    unnamed = rarity != "Normal" and item.get("open_affixes") is None  # copied without Alt: prefixes and suffixes are not known
    groups = {g for m in own for g in ((m.get("info") or {}).get("groups") or [])}
    free = lambda most: [k for k in KINDS if count[k] < most]  # noqa: E731
    everything, fractured = [n for n, m in enumerate(own) if "fractured" not in m["flags"]], any("fractured" in m["flags"] for m in own) or "Fractured Item" in item["flags"]
    out: list[dict] = []

    def orbs(base: str, levels: tuple = (0,)) -> list[dict]:
        names = (base, f"Greater {base}", f"Perfect {base}")[:len(levels)]
        return [{"name": n, "amount": has[n], "least": low} for n, low in zip(names, levels) if n in has and low <= level]

    def omens(orb: str, kinds: list[str]) -> list[dict]:
        """Those that change something: “only a suffix” does not, if nothing else has room or can go."""
        can_go = {own[n]["kind"] for n in everything}
        return [{"name": n, "amount": has[n], "does": does} for n, (o, does) in OMENS.items() if o == orb and n in has
                and (len(kinds) > 1 if does in KINDS else len(can_go) > 1 if does.startswith("removes ") else sum(MOST["Rare"] - count[k] for k in kinds) > 1 if does == "two" else True)]

    def given(part: str) -> dict[str, list[dict]]:
        """What every essence or alloy in the stash gives this item. Some have several, for example one of the three attributes."""
        found: dict[str, list[dict]] = {}
        for e in data[part]:
            if e[0] in has and not groups & set(e[3]) and e[4] not in [m["text"] for m in found.get(e[0], [])]:  # “Strength, Dexterity or Intelligence” is there three times
                found.setdefault(e[0], []).append(_entry(e))
        return found

    def add(do: str, sort: str, found: list[dict], **more) -> None:
        if found:
            out.append(_step(do, sort, found, **more))

    def come(do: str, sort: str, orb: str, kinds: list[str], taken: set | None = None, **more) -> None:
        """A step that adds random modifiers."""
        found = orbs(orb, LEVELS.get(orb, (0,)))
        add(do, sort, found, kinds=kinds, mods=can_come(item, kinds, groups if taken is None else taken, found), omens=omens(orb, kinds), **more)

    # --- what is certain
    runes = [{"kind": "rune", "name": n, "groups": [], "text": text, "level": 0, "amount": has[n]} for n, text in data["sockets"] if n in has]
    more_sockets = bool(data["sockets"]) and "Artificer's Orb" in has and item["class"] not in NO_ARTIFICER and (item.get("sockets") or 0) < (2 if item["class"] in TWO_SOCKETS else 1)
    if runes and not item["runes"] and (item.get("sockets") or more_sockets):  # equal runes are one line on the item, so with one of them nobody knows whether there is room
        out.append(_step("rune", "sure", [], mods=runes, first="" if item.get("sockets") else "Artificer's Orb"))
    if more_sockets:
        add("socket", "sure", orbs("Artificer's Orb"))
    if rarity == "Normal":
        add("chance", "ruin", orbs("Orb of Chance"), omens=omens("Orb of Chance", [*KINDS]))
    add("vaal", "ruin", orbs("Vaal Orb"), omens=omens("Vaal Orb", [*KINDS]))
    if unnamed:
        return _sorted(out)
    unknown = any(not m.get("info") for m in own)  # it could have a group that the app does not see
    where = place(item["class"])
    if rarity == "Magic":
        for name, mods in given("essence").items():
            add("essence", "sure", orbs(name), mods=mods, unsure=unknown)
    if where and rarity in ("Magic", "Rare") and level <= UPGRADE_UP_TO and not fractured:
        found = [{"name": n, "amount": has[n], "least": 0} for n in UPGRADES[where] if n in has]
        if up := raised(item) if found else []:
            add("upgrade", "sure", found, mods=up)

    # --- random, nothing is lost
    if rarity == "Normal":
        come("transmute", "open", "Orb of Transmutation", [*KINDS])
        come("alchemy", "open", "Orb of Alchemy", [*KINDS])
    if rarity == "Magic":
        if kinds := free(MOST["Magic"]):
            come("augment", "open", "Orb of Augmentation", kinds)
        come("regal", "open", "Regal Orb", [*KINDS])
        come("alchemy", "loses", "Orb of Alchemy", [*KINDS], set(), loses=everything)
    if rarity == "Rare":
        kinds = free(MOST["Rare"])
        if kinds:
            come("exalt", "open", "Exalted Orb", kinds)
        bone = gamedata.desecration(item, has, data["desecrated"], groups)
        bones = [{"name": b["name"], "amount": b["amount"], "least": gamedata.ANCIENT_FROM if b["name"].startswith("Ancient") else 0} for b in (bone or {}).get("bones", []) if b["usable"]]
        if bones:
            special = [{**_entry(e), "special": True} for e in data["desecrated"] if e[2] <= level and not groups & set(e[3])]
            some = kinds or [*KINDS]
            add("desecrate", "open" if kinds else "loses", bones, kinds=some, mods=[m for m in special if m["kind"] in some] + can_come(item, some, groups, bones), loses=[] if kinds else everything,
                omens=omens("Desecration", some))

        # --- a modifier can be lost
        for name, mods in given("perfect").items():
            full = {k for k in KINDS if count[k] >= MOST["Rare"] and all(m["kind"] == k for m in mods)}  # then only one of the same kind can make room
            add("perfect", "loses", orbs(name), mods=mods, loses=[n for n in everything if not full or own[n]["kind"] in full], omens=omens("Essence", [*KINDS]), unsure=unknown)
        if where and not fractured and everything:
            found = [{"name": n, "amount": has[n], "least": low} for n, low in zip(FORGEMARKS[where], FORGEMARK_LEVELS) if n in has and low <= level]
            add("forgemark", "loses", found, loses=everything, choose=True)
        if everything:
            come("chaos", "loses", "Chaos Orb", [*KINDS], loses=everything)
        if not fractured and sum("desecrated" not in m["flags"] for m in own) >= LEAST_TO_FRACTURE:
            add("fracture", "loses", orbs("Fracturing Orb"))
    if everything:
        add("annul", "loses", orbs("Orb of Annulment"), loses=everything, omens=omens("Orb of Annulment", [*KINDS]))
    if own:
        add("divine", "loses", orbs("Divine Orb"), omens=[o for o in omens("Divine Orb", [*KINDS]) if o["does"] != "sanctify" or rarity == "Rare"])
    return _sorted(out)


def short(found: list[dict]) -> dict | None:
    """For the line that opens the steps: {"names": the currency, "runes": how many different ones}"""
    names = list(dict.fromkeys(o["name"] for s in found for o in s["orbs"]))
    return {"names": names, "runes": sum(len(s["mods"]) for s in found if s["do"] == "rune")} if found else None


def way(item: dict, stash: dict) -> list[dict]:
    """What it takes from here to six modifiers without losing one: [{"name", "need", "has"}]"""
    gamedata.enrich(item)
    if item["rarity"] not in ("Normal", "Magic", "Rare") or LOCKED & set(item["flags"]) or item["class"] in wanted.SKIPPED or item["rarity"] != "Normal" and item.get("open_affixes") is None:
        return []
    n = len(affixes(item))
    need = {"Orb of Transmutation": 1, "Orb of Augmentation": 1, "Regal Orb": 1, "Exalted Orb": 3}
    if item["rarity"] != "Normal":
        need["Orb of Transmutation"] = 0
        need["Orb of Augmentation"] = max(0, 2 - n) if item["rarity"] == "Magic" else 0
    if item["rarity"] == "Rare":
        need.update({"Regal Orb": 0, "Exalted Orb": max(0, 2 * MOST["Rare"] - n)})
    usable = lambda o: [x for x, low in zip((o, f"Greater {o}", f"Perfect {o}"), LEVELS[o]) if low <= (item.get("ilvl") or 0)]  # noqa: E731
    return [{"name": o, "need": k, "has": sum((stash.get(x) or {}).get("amount") or 0 for x in usable(o))} for o, k in need.items() if k]
