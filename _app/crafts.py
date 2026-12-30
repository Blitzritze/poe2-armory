# -*- coding: utf-8 -*-
"""What can be made of an item with the currency in the stash, without an AI.

The rules are the texts of the game on the currency itself. For every step the module says what is certain, what is left to chance and what can be lost.
The game does not say how likely a modifier is. Players estimate it, and the chances here come from these estimates (gamedata.py). What a modifier is worth for the character, Path of Building 2 calculates (server.py)."""
from __future__ import annotations

import functools
import itertools
import math
import re
from collections.abc import Callable

import gamedata
import pob_code
import poeitem
import wanted

KINDS = ("prefix", "suffix")
# Minimum Modifier Level of the normal, the Greater and the Perfect one. The game does not allow them on items below this level
LEVELS = {"Orb of Transmutation": (0, 44, 70), "Orb of Augmentation": (0, 44, 70), "Regal Orb": (0, 35, 50), "Exalted Orb": (0, 35, 50), "Chaos Orb": (0, 35, 50)}
LORDS = {"Omen of the Sovereign": "Ulaman", "Omen of the Liege": "Amanamu", "Omen of the Blackblooded": "Kurgal"}  # whose modifiers they bring, only on weapons and jewellery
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
    "Omen of Light": ("Orb of Annulment", "removes desecrated"), "Omen of Homogenising Coronation": ("Regal Orb", "same type"), "Omen of Homogenising Exaltation": ("Exalted Orb", "same type"),
    "Omen of Catalysing Exaltation": ("Exalted Orb", "uses quality"), "Omen of Abyssal Echoes": ("Desecration", "choose again"), "Omen of Putrefaction": ("Desecration", "replaces all"),
    **dict.fromkeys(LORDS, ("Desecration", "lord")),
}
OMEN_SAYS = {  # for the AI, where the word above is not enough
    "same type": "the new modifier has the same type as one the item already has", "uses quality": "uses up the catalyst quality, and modifiers of its type get more likely", "choose again": "the three can be drawn again once",
    "replaces all": "replaces every modifier with up to six unrevealed ones and corrupts the item", "replaces prefix": "removes a random prefix and adds a prefix", "replaces suffix": "removes a random suffix and adds a suffix",
}
LEAST_TO_FRACTURE = 4  # modifiers that can be fractured
NOT_ESTIMATED = 1  # this weight stands in the data if nobody has estimated a modifier yet
NOTICEABLE = .5  # per cent, the page calls everything below this “hardly”
_NUMBER = re.compile(r"\(?(\d+(?:\.\d+)?)(?:-(\d+(?:\.\d+)?)\))?")
JEWELLERY = ("Amulets", "Rings")
# Materials of the castles: they raise a modifier of your choice by one tier, up to this item level
UPGRADES, UPGRADE_UP_TO = {"weapon": "Sanguar Resin", "armour": "Sanguar Thread", "jewellery": "Sanguar Oil"}, 35
# These replace a modifier of your choice by a random one: normal, Greater and Perfect Forgemark
FORGEMARKS = {"weapon": ("Crimson Iron", "Sanguine Iron", "Sovereign Iron"), "armour": ("Scarlet Hide", "Incurable Hide", "Undying Hide"), "jewellery": ("Vermilion Gold", "Auric Gold", "Eternal Gold")}
FORGEMARK_LEVELS = (0, 35, 50)
SACRIFICES = {"Kopec": "armour", "Yaomac": "weapon", "Kamasa": "jewellery"}  # “…'s Orb of Sacrifice”: for which items. The fourth one is for jewels
SACRIFICE = {**dict.fromkeys(("Rings", "Amulets", "Belts"), "jewellery"), "Quivers": "weapon"}  # here belts are jewellery
CATALYSTS = {f"{name} Catalyst": word for name, word in pob_code.CATALYST.items()}  # each one makes the modifiers of one type stronger, on rings and amulets
DEFENCE = {"Defence", "Defences", "Armour", "Evasion", "Energy Shield"}  # one catalyst for all of them
MOST_QUALITY = 20
_QUALITY = re.compile(r"(?m)^Quality \((\w+) Modifiers\): \+(\d+)%.*$")
_MORE_QUALITY = re.compile(r"^\+(\d+)% to Maximum Quality$")
BENCH = "Forged in Blood"  # the quest that gives the Reforging Bench
CORRUPTED = {"Corrupted", "Twice Corrupted"}  # runes still go into a free socket
LOCKED = {*CORRUPTED, "Mirrored", "Unidentified", "Sanctified"}
TWO_SOCKETS = {"Body Armours", "Staves", "Quarterstaves", "Bows", "Crossbows", "Talismans", "Traps", "Two Hand Maces", "Two Hand Swords", "Two Hand Axes"}
NO_ARTIFICER = {"Sceptres"}  # the orb names martial weapons, wands, staves and armour


# For the AI, always English: what a step does, and the rules behind steps(). Whoever changes a rule there changes it here as well
SAYS = {
    "rune": "rune for an empty socket", "quality": "makes the modifiers of one type stronger", "socket": "adds a socket for a rune", "essence": "makes it Rare and adds exactly this, keeps the rest", "upgrade": "raises a modifier of your choice by one tier, then the item is fractured",
    "transmute": "makes it Magic with a random modifier", "augment": "adds a random modifier", "regal": "makes it Rare and adds a random modifier, keeps the rest", "alchemy": "makes it Rare with four random modifiers, only a fractured one stays",
    "exalt": "adds a random modifier", "desecrate": "adds a modifier, you choose one of three", "perfect": "removes a random modifier and adds exactly this", "forgemark": "replaces a modifier of your choice with a random one of the same kind, then the item is fractured",
    "chaos": "removes a random modifier and adds a random one", "annul": "removes a random modifier", "divine": "rolls the values again within their ranges", "fracture": "locks a random modifier for good",
    "bloodmark": "replaces a suffix of your choice with one of these, which nothing else brings, then the item is reforged", "sacrifice": "raises the corruption enchantment to this and removes a random modifier",
    "cultivate": "replaces up to 2 modifiers of a corrupted Vaal Unique, any other Unique becomes a random corrupted one of the same class", "architect": "changes a corrupted item unpredictably or destroys it",
    "chance": "makes it Unique or destroys it", "vaal": "corrupts it, nobody knows how likely each result is",
}
SORTS = {"sure": "certain", "open": "nothing is lost", "loses": "can get worse", "ruin": "can ruin the item"}
RULES = f"""What the currency does (rules of the app from the texts of the game):
- Orb of Transmutation: Normal → Magic with 1 modifier. Orb of Augmentation: adds 1 to a Magic item. Magic has at most 1 prefix and 1 suffix, so the missing kind is certain to come.
- Regal Orb: Magic → Rare, keeps what it has and adds 1. Exalted Orb: adds 1 to a Rare item. Rare has at most {wanted.MOST_AFFIXES} prefixes and {wanted.MOST_AFFIXES} suffixes, unless a line of the item changes that (“+1 Suffix Modifier allowed”); if one kind is full, the other one is certain to come.
- Orb of Alchemy: Normal or Magic → Rare with 4 new modifiers, the old ones are lost. Only a fractured one stays and is one of the 4.
- Chaos Orb: removes a random modifier and adds a random one. Orb of Annulment: removes a random one. Divine Orb: rolls the values again within their ranges. Fracturing Orb: locks a random modifier for good, needs at least {LEAST_TO_FRACTURE}. A fractured modifier never goes.
- Greater and Perfect orbs only bring modifiers from level {LEVELS["Exalted Orb"][1]} and {LEVELS["Exalted Orb"][2]} on (Transmutation and Augmentation: {LEVELS["Orb of Transmutation"][1]} and {LEVELS["Orb of Transmutation"][2]}). They do not work on an item with a lower item level.
- Essences: only on Magic, make it Rare and add their modifier. Perfect essences: only on Rare, remove a random modifier and add theirs. Neither works if the item has a modifier of the same group.
- Desecration with a bone: only on Rare, once per item, you choose 1 of 3 modifiers at the Well of Souls. Without room a random modifier goes. If an omen asks for a prefix and only suffixes have room, a prefix goes, and the other way round. Gnawed bones work up to item level {gamedata.GNAWED_UP_TO}, Ancient ones bring modifiers from level {gamedata.ANCIENT_FROM} on and do not work on an item with a lower item level. Only an Altered Collarbone can also bring an otherworldly modifier.
- A few runes say “Can roll … modifiers”: as long as such a rune is in the item, random modifiers can also be these.
- Castle materials at the Reforging Bench (quest “{BENCH}” in Act 1): {", ".join(UPGRADES.values())} raise a modifier of your choice by one tier, up to item level {UPGRADE_UP_TO}. Forgemarks replace a modifier of your choice with a random normal one, a prefix with a prefix and a suffix with a suffix. Each material marks one modifier. The item can be reforged once, so all of them have to be marked before that, then these modifiers are fractured.
- Bloodvials work like Forgemarks, but only for one suffix of an item. They bring modifiers that nothing else brings, from item level 65 on.
- Artificer's Orb: adds a socket. Two-handed weapons and body armours can have 2 that way, other armour and one-handed weapons 1. Runes can be replaced, but not taken out.
- Catalysts: only on Rings and Amulets. They add quality that makes the modifiers of one type stronger, up to {MOST_QUALITY}%, more only if the item says so. Another type replaces the quality. The app does not know how much a single catalyst adds.
- Orb of Chance: Normal → Unique, or the item is destroyed. Vaal Orb: corrupts the item, hardly anything can be changed afterwards except runes in its sockets, and nobody knows how likely each result is.
- Corrupted items: a rune still goes into a free socket. {", ".join(f"{x}'s" for x in SACRIFICES)} Orb of Sacrifice (armour, weapons and quivers, jewellery and belts): only Rare, raises the corruption enchantment and removes a random modifier. Architect's Orb: changes the item unpredictably or destroys it.
- Unique items: runes, Artificer's Orb, Divine Orb, Vaal Orb. Vaal Cultivation Orb: replaces up to 2 modifiers of a corrupted Vaal Unique, any other Unique becomes a random corrupted one of the same class.
- “Crafting with the stash” at an item lists everything in the stash that works on it now, as far as the app knows. What is missing there does not work or is unknown to the app. The app does not check fluxes, the quality of weapons and armour, replacing a rune, flasks, charms, jewels and items copied without Alt."""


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


_ALL = re.compile(r"^(\d+)(?:\([^)]*\))?% increased effect of Socketed Augment Items\b", re.M)
_KIND = re.compile(r"^(\d+)(?:\([^)]*\))?% increased effect of Socketed (Runes|Soul Cores)\b", re.M)
_RUNE = re.compile(r"^(.+) \(rune\)$", re.M)
# “+4 to Stun Threshold per 10 maximum Runic Ward”: only the first number grows with the effect. A duration does if it is the only one. Compared with Path of Building 2 for all runes
_GROWS = re.compile(r"(?<![\d.\[])" + "".join(rf"(?<!\b{z} )" for z in ("per", "every", "Every", "for", "past", "within", "spending", "maximum of", "Weapons is", "to fire")) + r"\d+(?:\.\d+)?")
_LASTS = re.compile(r"(?<=\bfor )\d+(?:\.\d+)?(?= seconds?\b)")
_AS_ANOTHER = re.compile(r"gains bonuses from Socketed (?:Items|Soul Cores) as though")
_MOST_QUALITY = re.compile(r"^(?:\+\d+% to Maximum Quality|Maximum Quality is \d+%)", re.M)
_QUALITY_OF_GEAR = re.compile(r"^(Quality: \+)(\d+)%", re.M)


def _times(line: str, by: float, whole=math.floor) -> str:
    """The values of a rune with more effect, rounded down like in the game. Back again with math.ceil."""
    def one(m: re.Match) -> str:
        digits = len(m[0].partition(".")[2])
        return f"{whole(round(float(m[0]) * by * 10 ** digits, 6)) / 10 ** digits:.{digits}f}"
    return (_GROWS if _GROWS.search(line) else _LASTS).sub(one, line)


def _more(text: str, kind: str | None = None) -> float:
    """1.6 with “60% increased effect of Socketed Augment Items”. kind: “Runes” or “Soul Cores”, some uniques only have more effect for one of them"""
    return 1 + (sum(map(int, _ALL.findall(text))) + sum(int(n) for n, which in _KIND.findall(text) if which == kind)) / 100


def rune_here(text: str, name: str, line: str) -> str:
    """What this rune or soul core gives in exactly this item: “+14% to Fire Resistance” is 22% with “60% increased effect of Socketed Augment Items”."""
    more = _more(text, gamedata.socket_kind(name))
    return line if more == 1 or "effect of Socketed" in line else " / ".join(_times(z, more) for z in line.split(" / "))


def with_rune(text: str, name: str, line: str) -> str:
    """The game shows a rune with everything that increases its effect."""
    return text + wanted._LINE + "\n".join(f"{z} (rune)" for z in rune_here(text, name, " / ".join(map(wanted.middle, line.split(" / ")))).split(" / "))


def with_effect(text: str, before: str) -> str | None:
    """The item after a step. If its effect on the runes has come or gone, they have other values.
    None if only runes or only soul cores have more effect, and it is not clear which of them a line is from."""
    kinds = (None, "Runes", "Soul Cores")
    old, now = ({k: _more(t, k) for k in kinds} for t in (before, text))
    if old == now:
        return text
    if len(set(old.values())) == len(set(now.values())) == 1:
        return _RUNE.sub(lambda m: f"{_times(_times(m[1], 1 / old[None], math.ceil), now[None])} (rune)", text)
    item = poeitem.parse(before) or {}
    page, lines = gamedata.page_for(item), {}
    if not page:
        return None
    for line in set(_RUNE.findall(text)):
        if "effect of Socketed" not in line:
            fits = _sums(line, {n: z for n, z in gamedata.runes_for(page).items() if gamedata.goes_in(before, n)}, item["sockets"], old, now)
            if len(fits) != 1:
                return None
            lines[line] = fits.pop()
    return _RUNE.sub(lambda m: f"{lines.get(m[1], m[1])} (rune)", text)


def _sums(line: str, runes: dict[str, str], sockets: int, old: dict, now: dict) -> set[str]:
    """What this line of the runes would be with another effect. The game adds up what several give, so there can be more than one answer. Empty: no known rune gives it.
    runes: {name: text}, all that go into the item.
    old, now: {kind: how much more it has}"""
    numbers = lambda z: [float(x) for x in gamedata._NUMBER.findall(z)]  # noqa: E731
    known = {(tuple(numbers(_times(z, old[kind]))), tuple(numbers(_times(z, now[kind])))) for name, text in runes.items()
             for kind in [gamedata.socket_kind(name)] for z in text.split(" / ") if gamedata._template(z) == gamedata._template(line)}
    out = set()
    for k in range(1, sockets + 1):
        for some in itertools.combinations_with_replacement(sorted(known), k):
            if [round(sum(x), 3) for x in zip(*(a for a, _ in some))] == numbers(line):
                then = iter([f"{round(sum(x), 3):g}" for x in zip(*(b for _, b in some))])
                out.add(gamedata._NUMBER.sub(lambda _: next(then), line))  # noqa: B023 - used right away
    return out


def bare(text: str, item: dict) -> tuple[str, bool]:
    """(wanted.bare(), whether that is all). What the item adds to its quality and to its runes belongs to its modifiers. False: something of it is still in there, so its modifiers do more than
    a comparison with the bare item says.

    A rare item has sockets for at most three or four. What the runes of a unique with more of them, or one that counts as two types, would do in another item is not known."""
    out = wanted.bare(text)
    if _MOST_QUALITY.search(text) and item["rarity"] == "Unique":
        out = _QUALITY_OF_GEAR.sub(lambda m: f"{m[1]}{min(int(m[2]), MOST_QUALITY)}%", out)
    if not item["runes"]:
        return out, True
    if (page := gamedata.page_for(item)) and not gamedata.data()["pages"][page].get("sockets"):  # only this unique belt has sockets
        return re.sub(r"(?:-{8}\n)+(?=-{8}(?:\n|$))", "", _RUNE.sub("", out).replace("\n\n", "\n")).strip(), True
    changed = with_effect(out, text)
    return changed or out, bool(changed) and not _AS_ANOTHER.search(text) and item["sockets"] <= (4 if item["class"] in TWO_SOCKETS else 3)


def with_quality(text: str, word: str, percent: int) -> str:
    """The ring or amulet with this quality from a catalyst, instead of the one it has."""
    lines = [re.sub(r"\s*[—,]\s*\d+% Increased(?= *\}$)", "", z) for z in text.split("\n") if not _QUALITY.match(z)]  # the share that the game writes above a modifier
    at = next((k for k, z in enumerate(lines) if z.startswith("----")), len(lines))
    lines[at:at] = ["--------", f"Quality ({word} Modifiers): +{percent}% (augmented)"]
    return re.sub(r"(?:-{8}\n)+(?=-{8}(?:\n|$))", "", "\n".join(lines))


def with_enchantment(text: str, old: str, new: str) -> str:
    """The item with another enchantment in the place of this one."""
    lines = [wanted.middle(z) for z in new.split(" / ")]
    at = next((k for k, z in enumerate(text.split("\n")) if z.strip() == old.split(" / ")[0]), None)
    if at is None:
        return text
    rows = text.split("\n")
    rows[at:at + len(old.split(" / "))] = lines
    return "\n".join(rows)


def corruption(item: dict) -> dict | None:
    """The modifier the corruption has given it, and what an Orb of Sacrifice makes of it: {"old", "mods"}. mods is empty if nobody knows that. None without one: an amulet can also have an anointed passive."""
    page = gamedata.data()["pages"][gamedata.page_for(item)]
    fits = lambda e, m: len(z := e[4].split(" / ")) == len(m["lines"]) and all(gamedata._in_range(a, poeitem.clean(b)) for a, b in zip(z, m["lines"]))  # noqa: E731
    for m in item["mods"]:
        if m["kind"] not in (*KINDS, "implicit") and (e := next((e for e in page["corrupted"] if fits(e, m)), None)):
            better = [x for x in page.get("upgraded") or [] if gamedata._template(x[4]) == gamedata._template(e[4])]  # the same line with higher values
            return {"old": (old := " / ".join(m["lines"])), "mods": [{**_entry(x), "kind": "enchant", "old": old} for x in better[:1]]}
    return None


def catalysts(item: dict, has: dict) -> list[dict]:
    """What the catalysts of the stash make of the modifiers, with the full quality: [{"name", "amount", "word", "percent", "old", "text"}]"""
    if item["class"] not in ("Rings", "Amulets"):
        return []
    most = MOST_QUALITY + sum(int(x[1]) for m in item["mods"] for z in m["lines"] if (x := _MORE_QUALITY.match(poeitem.clean(z))))
    there, found = _QUALITY.search(item["text"]), []
    for name, word in CATALYSTS.items():
        if name not in has or there and there[1] == word and int(there[2]) >= most:
            continue
        old, new = [], []
        for m in item["mods"]:
            if (DEFENCE if word == "Defence" else {word}) & {z.strip() for z in re.split("[—,]", m["tags"])}:
                for now, z in zip(poeitem.counted({"mods": [m]}), m["lines"]):
                    then = poeitem.clean(poeitem.stronger(z, most))
                    if not z.startswith("(") and then != poeitem.clean(now):
                        old.append(poeitem.clean(now))
                        new.append(then)
        if new:
            found.append({"kind": "quality", "groups": [], "level": 0, "name": name, "amount": has[name], "word": word, "percent": most, "old": " / ".join(old), "text": " / ".join(new)})
    return found


def affixes(item: dict) -> list[dict]:
    return [m for m in item["mods"] if m["kind"] in KINDS]


def _needs(m: dict) -> set[str]:
    """What the item must not have yet, so that this modifier can come: its groups, and marks such as “no_fire_spell_mods”."""
    return {*(m.get("groups") or []), *(m.get("marks") or [[], []])[0]}


def _takes(m: dict) -> set[str]:
    """What the item has with this modifier: its groups, and the marks it brings."""
    return {*(m.get("groups") or []), *(m.get("marks") or [[], []])[1]}


def pool(item: dict, kinds: list[str], taken: set[str], least: int = 0) -> list[dict]:
    """Every tier of every modifier that a random step can add: [{"kind", "name", "groups", "text", "level", "weight"}]. weight: None if the data has none.

    least: a Minimum Modifier Level takes the weaker tiers away, but never the best one, so no modifier is excluded by it."""
    page, level, found = gamedata.data()["pages"][gamedata.page_for(item)], item.get("ilvl") or 0, {}
    entries = [(*x, "normal") for x in itertools.zip_longest(page["normal"], page.get("weights") or [], page.get("marks") or [])]
    for part in gamedata.opened(item):  # nobody has estimated what a rune opens, so the others only get a chance from … to …
        entries += [(e, NOT_ESTIMATED, [], part) for e in page.get(part) or []]
    for e, w, marks, part in entries:
        m = {**_entry(e), "marks": marks or []}
        if m["level"] <= level and m["kind"] in kinds and not taken & _needs(m):
            found.setdefault((m["kind"], tuple(m["groups"]), gamedata._template(m["text"]), part), []).append({**m, "weight": w, **({"opened": part} if part != "normal" else {})})
    return [t for tiers in found.values() for t in tiers if t["level"] >= min(least, max(x["level"] for x in tiers))]


def heaviest(item: dict) -> int:
    """The largest weight of this kind of item. A modifier that nobody has estimated yet comes somewhere between never and as often as this one."""
    return max(gamedata.data()["pages"][gamedata.page_for(item)].get("weights") or [0])


def chances(tiers: list[dict], top: int) -> list[tuple[float, float]] | None:
    """How likely one draw brings each of these tiers: (at least, at most). Both are the same if all weights are estimated. Prefixes and suffixes are in one pool."""
    if not tiers or any(t["weight"] is None for t in tiers) or top <= NOT_ESTIMATED:
        return None
    known = sum(t["weight"] for t in tiers if t["weight"] > NOT_ESTIMATED)
    all_ = known + top * sum(t["weight"] <= NOT_ESTIMATED for t in tiers)
    return [(t["weight"] / all_, t["weight"] / known) if t["weight"] > NOT_ESTIMATED else (0, top / (known + top)) for t in tiers]


def together(draw: list[tuple[float, float]], inside: list[bool]) -> tuple[float, float]:
    """How likely one draw brings any of these tiers. draw: chances() of all tiers, inside: whether it is one of these.

    Adding up “at most” would be too much: a weight that nobody has estimated cannot be the largest for one tier and nothing for the next one at the same time.
    If these have the weight w and u that are not estimated, the most is (w + u·top) / (known + u·top). A simulation with random weights never leaves the range and reaches both ends."""
    w = sum(c[1] for c, i in zip(draw, inside) if i and c[0])  # as a share of everything that is estimated, like all numbers here
    here, others = (sum(not c[0] for c, i in zip(draw, inside) if i == which) for which in (True, False))
    if not here + others:
        return w, w
    if (most := next(c[1] for c in draw if not c[0])) >= 1:  # nothing that can come is estimated
        return float(not others), float(here > 0)
    each = most / (1 - most)
    return w / (1 + others * each), (w + here * each) / (1 + here * each)


def one_draw(tiers: list[dict], top: int) -> tuple[list[tuple[float, float]] | None, Callable]:
    """(chances(), how likely several of the tiers are together)"""
    return (draw := chances(tiers, top)), lambda inside: together(draw, inside)


def four_draws(tiers: list[dict], top: int, room: dict[str, int], new: int) -> tuple[list[tuple[float, float]] | None, Callable]:
    """The same for an Orb of Alchemy: how likely a tier is among the new ones. One group only comes once and a kind only as often as there is room."""
    def world(unknown: Callable[[int], int]) -> list[float]:
        """If the tiers that nobody has estimated had these weights"""
        return _drawn(tuple((t["kind"], frozenset(_needs(t)), frozenset(_takes(t)), t["weight"] if t["weight"] > NOT_ESTIMATED else unknown(n)) for n, t in enumerate(tiers)), tuple(room.items()), new)

    def several(inside: list[bool]) -> tuple[float, float]:
        """The least if all others are as heavy as possible and these are nothing, the most the other way round."""
        found = [sum(c for c, i in zip(world(lambda n, most=most: top if inside[n] == most else 0), inside) if i) for most in (False, True)]
        return min(found), max(found)
    if chances(tiers, top) is None:
        return None, several
    return [(min(x), max(x)) for x in zip(world(lambda n: 0), world(lambda n: top))], several


@functools.lru_cache(maxsize=256)  # it takes a moment, and the page asks again and again while it waits for the numbers
def _drawn(tiers: tuple[tuple[str, frozenset, frozenset, int], ...], places: tuple[tuple[str, int], ...], new: int) -> list[float]:
    """One draw after the other, for everything that can be there already: {what has been drawn, as bits: [how likely, what can no longer come, the weight of the rest]}"""
    room, same = dict(places), {}
    for n, (*alike, w) in enumerate(tiers):
        if w:
            same.setdefault(tuple(alike), []).append((n, w))
    chance = [0.0] * len(tiers)
    if not same:
        return chance
    weights, bits = [sum(w for _, w in x) for x in same.values()], range(len(same))
    kinds = {k: sum(1 << b for b, (kind, *_) in zip(bits, same) if kind == k) for k in room}
    out = [1 << b | sum(1 << c for c, (_, needs, _) in zip(bits, same) if needs & takes) for b, (_, _, takes) in zip(bits, same)]  # what one of them rules out
    weigh = lambda x: sum(weights[b] for b in bits if x >> b & 1)  # noqa: E731
    full = sum(kinds[k] for k in room if room[k] < 1)
    states, got = {0: [1.0, full, weigh(~full)]}, [0.0] * len(weights)
    for left in range(new - 1, -1, -1):
        after: dict[int, list] = {}
        for there, (likely, gone, rest) in states.items():
            for b in bits:
                if gone >> b & 1:
                    continue
                now, then = likely * weights[b] / rest, there | 1 << b
                got[b] += now
                if not left:
                    continue
                if then in after:
                    after[then][0] += now
                else:
                    kind = next(k for k in room if kinds[k] >> b & 1)
                    more = gone | out[b] | (kinds[kind] if bin(then & kinds[kind]).count("1") >= room[kind] else 0)
                    after[then] = [now, more, rest - weigh(more & ~gone)]
        states = {k: x for k, x in after.items() if x[2] > 0}
    for likely, whole, entries in zip(got, weights, same.values()):
        for n, w in entries:
            chance[n] = likely * w / whole
    return chance


def span(texts: list[str]) -> str:
    """One line for several tiers: “+(6-10) to Strength” and “+(21-25) to Strength” are “+(6-25) to Strength”."""
    for same in (texts, [gamedata._counted(t) for t in texts]):  # only “an additional bolt” and “2 additional bolts” become “(1-2) additional bolts”
        numbers = [[(a, b or a) for a, b in _NUMBER.findall(t)] for t in same]
        if len({len(n) for n in numbers}) == 1:
            ends = iter([(min((x for pair in place for x in pair), key=float), max((x for pair in place for x in pair), key=float)) for place in zip(*numbers)])
            return _NUMBER.sub(lambda _: (lambda e: e[0] if e[0] == e[1] else f"({e[0]}-{e[1]})")(next(ends)), same[0])  # noqa: B023 - used right away
    return texts[0]


def by_modifier(item: dict, tiers: list[dict], chance: list | None = None, several: Callable | None = None) -> list[dict]:
    """The tiers of a pool below their modifiers, the best tier first: [{the best tier, "span", "chance", "tiers": [{…, "tier", "chance", "estimated"}]}]

    chance: of every tier. several: how likely some of them are together, as in one_draw()"""
    order, out = gamedata._index(gamedata.page_for(item))["order"], {}
    for at, (t, c) in enumerate(zip(tiers, chance or [None] * len(tiers))):
        key = (1 if t["kind"] == "prefix" else 2, tuple(t["groups"]), gamedata._template(t["text"]), t.get("opened", "normal"))
        levels = sorted({e[2] for e in order.get(key, [])}, reverse=True)
        out.setdefault((*key, t.get("n")), []).append({**{k: v for k, v in t.items() if k not in ("weight", "marks")}, "chance": c, "estimated": (t["weight"] or 0) > NOT_ESTIMATED, "at": at,
                                                       "tier": levels.index(t["level"]) + 1 if t["level"] in levels else None})
    found = []
    for same in out.values():
        its = {t.pop("at") for t in same}
        same.sort(key=lambda t: -t["level"])
        found.append({**{k: same[0][k] for k in ("kind", "name", "groups", "text", "level", "n") if k in same[0]}, "span": span([t["text"] for t in same]), "tiers": same,
                      "chance": [*several([k in its for k in range(len(tiers))])] if chance else None, "estimated": any(t["estimated"] for t in same)})
    return found


def outcome(step: dict, lost: dict[int, float], only: list[int] | None = None, omen: str = "") -> dict | None:
    """How likely the item is noticeably better or worse after a random step: {"helps", "worse", "beats"}, each (at least, at most). None if there are no chances.

    lost: what is missing without a prefix or suffix. Every one that can go is equally likely. What comes and what goes are added up, that is not exact.
    only: an omen narrows down what can go. omen: the name of one that only lets one kind come."""
    gone, tiers = step["loses"] if only is None else only, [t for m in step["mods"] for t in m.get("tiers") or [m]]
    draws: list[tuple[float, list]] = []  # (how likely it is this draw, [(the chance, value, better than the worn one)])
    if step["do"] in ("annul", "perfect") or step["do"] == "sacrifice" and step["mods"]:
        draws = [(1, [((1 / len(gone), 1 / len(gone)), sum(m.get("value") or 0 for m in step["mods"]) + lost.get(n, 0), False) for n in gone])]
    elif step["do"] == "chaos":
        draws = [(1 / len(gone), [(c, (t.get("value") or 0) + (0 if "n" in t else lost.get(n, 0)), False) for t in tiers if (c := (t.get("after") or {}).get(n))]) for n in gone]
    elif step["do"] in ("transmute", "augment", "regal", "exalt"):
        draws = [(1, [(c, t.get("value") or 0, bool(t.get("better"))) for t in tiers if (c := (t.get("with") or {}).get(omen) if omen else t.get("chance"))])]
    if not any(d for _, d in draws):
        return None

    def share(which) -> list[float]:
        found = [(part, together([e[0] for e in d], [which(e) for e in d])) for part, d in draws if d]
        return [sum(part * c[k] for part, c in found) for k in (0, 1)]
    return {"helps": share(lambda e: e[1] >= NOTICEABLE), "worse": share(lambda e: e[1] <= -NOTICEABLE), "beats": share(lambda e: e[2])}


def _lord(name: str) -> str | None:
    """“Kurgal's”, “of Kurgal” → “Kurgal”: whose modifier it is"""
    return next((x for x in LORDS.values() if x in name), None)


def _entry(e: list) -> dict:
    return {"kind": "prefix" if e[1] == 1 else "suffix", "name": e[0], "groups": e[3], "text": e[4], "level": e[2]}


def _tiers(item: dict, m: dict) -> list[list]:
    """The tiers of a modifier on the item as they are in the data, the best one first. Empty if it is not known."""
    info = m.get("info")
    if not info or not info["fits"]:
        return []
    key = (1 if m["kind"] == "prefix" else 2, tuple(info["groups"]), gamedata._template(gamedata._mod_text(m)), info.get("opened", "normal"))
    same = gamedata._index(gamedata.page_for(item))["order"].get(key, [])  # nothing if a patch has reworded it since, or if a line below it is in no list
    return [next(e for e in same if e[2] == level) for level in sorted({e[2] for e in same}, reverse=True)]


def _level(item: dict, m: dict) -> int | None:
    """The level of a modifier on the item, None if it is not known."""
    if tiers := _tiers(item, m):
        return tiers[m["info"]["tier"] - 1][2]
    if "desecrated" not in m["flags"]:
        return None
    text = gamedata._mod_text(m)  # those of the Abyssal Lords have a list of their own
    found = {e[2] for e in gamedata.data()["pages"][gamedata.page_for(item)].get("desecrated") or [] if (e[0], e[1], gamedata._template(e[4])) == (m.get("name"), 1 if m["kind"] == "prefix" else 2, gamedata._template(text))}
    return found.pop() if len(found) == 1 else None


def raised(item: dict) -> list[dict]:
    """Every modifier that has a higher tier: [{"n": which prefix or suffix, "old", and the modifier one tier above}]"""
    return [{"n": n, "old": " / ".join(m["lines"]), **_entry(tiers[m["info"]["tier"] - 2])} for n, m in enumerate(affixes(item))
            if not m["flags"] and (tiers := _tiers(item, m)) and m["info"]["tier"] > 1]


def _step(do: str, sort: str, orbs: list[dict], **more) -> dict:
    return {"do": do, "sort": sort, "orbs": orbs, "kinds": [], "mods": [], "loses": [], "omens": [], **more}


def _sorted(found: list[dict]) -> list[dict]:
    return sorted(found, key=lambda s: ("sure", "open", "loses", "ruin").index(s["sort"]))


def steps(item: dict | None, stash: dict, what_comes: bool = True) -> list[dict]:
    """[{"do", "sort": "sure" | "open" | "loses" | "ruin", "orbs": [{"name", "amount", "least"}], "kinds", "mods", "loses", "omens"}]

    sure: the result is known. open: it is random, but nothing is lost. loses: it can get worse, mostly because a modifier can go.
    ruin: afterwards the item can be gone or can never be changed again.
    mods: what can come, or exactly what comes with sort “sure” and with an essence. loses: numbers of the prefixes and suffixes that can go.
    what_comes: False leaves out the random modifiers and their chances. That is enough for short() and much faster."""
    page = gamedata.page_for(item) if item else None
    locked = LOCKED & set(item["flags"]) if item else set()
    if not page or item["rarity"] not in ("Normal", "Magic", "Rare", "Unique") or locked - CORRUPTED or item["class"] in wanted.SKIPPED:
        return []
    gamedata.enrich(item)
    has = {n: v["amount"] for n, v in stash.items() if (v.get("amount") or 0) > 0}
    data, own, level, rarity = gamedata.data()["pages"][page], affixes(item), item.get("ilvl") or 0, item["rarity"]
    count = {k: sum(m["kind"] == k for m in own) for k in KINDS}
    unnamed = rarity != "Normal" and item.get("open_affixes") is None  # copied without Alt: prefixes and suffixes are not known
    groups = {g for m in own for g in (m.get("groups") or [])}
    base = gamedata.marks_of(item) if what_comes and any(data.get("marks") or []) else set()
    limit = {r: gamedata.most_affixes(item, r) for r in ("Magic", "Rare")}
    free = lambda r: [k for k in KINDS if count[k] < limit[r][k]]  # noqa: E731
    everything, fractured = [n for n, m in enumerate(own) if "fractured" not in m["flags"]], any("fractured" in m["flags"] for m in own) or "Fractured Item" in item["flags"]
    out: list[dict] = []
    top = heaviest(item)

    def orbs(base: str, levels: tuple = (0,)) -> list[dict]:
        names = (base, f"Greater {base}", f"Perfect {base}")[:len(levels)]
        return [{"name": n, "amount": has[n], "least": low} for n, low in zip(names, levels) if n in has and low <= level]

    def draw(kinds: list[str], taken: set[str], least: int = 0) -> list[dict]:
        return pool(item, kinds, taken, least) if what_comes else []

    def omens(orb: str, kinds: list[str], gone: list[int] = everything) -> list[dict]:
        """Those that change something: “only a suffix” does not, if nothing else has room or can go. gone: numbers of the prefixes and suffixes that can go."""
        level_of = {n: _level(item, own[n]) for n in gone}
        levels = {low or -1 - n for n, low in level_of.items()}  # one that is not known counts as another level
        # Neither the text of the omen nor poe2db or Path of Building say whether a desecrated modifier counts for “lowest level”
        unsure = any("desecrated" in own[n]["flags"] and (not low or low <= min(filter(None, level_of.values()))) for n, low in level_of.items())
        bone = sum("desecrated" in own[n]["flags"] for n in gone)
        changes = {**dict.fromkeys(KINDS, len(kinds) > 1), "removes desecrated": 0 < bone < len(gone), "same type": bool(own), "uses quality": bool(re.search(r"(?m)^Quality \(", item["text"])), "two": sum(limit["Rare"][k] - count[k] for k in kinds) > 1, "takes two": len(gone) > 1, "removes lowest": len(levels) > 1 or unsure and len(gone) > 1,
                   **dict.fromkeys(("removes prefix", "removes suffix"), len({own[n]["kind"] for n in gone}) > 1)}
        return [{"name": n, "amount": has[n], "does": does, **({"unsure": True} if unsure and does == "removes lowest" else {})} for n, (o, does) in OMENS.items() if o == orb and n in has and changes.get(does, True)]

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

    def come(do: str, sort: str, orb: str, kinds: list[str], taken: set | None = None, likely=one_draw, **more) -> None:
        """A step that adds random modifiers, one for each orb: a greater one has other chances."""
        if not kinds:  # some amulets have no place for one as long as they are magic
            return
        for o in orbs(orb, LEVELS.get(orb, (0,))):
            tiers, fits = draw(kinds, base.union(*map(_takes, own)) if taken is None else taken, o["least"]), omens(orb, kinds)
            for t in tiers:
                t["with"] = {}
            for omen in (x for x in fits if x["does"] in KINDS):
                some = [t for t in tiers if t["kind"] == omen["does"]]
                for t, c in zip(some, chances(some, top) or []):
                    t["with"][omen["name"]] = c
            add(do, sort, [o], kinds=kinds, mods=by_modifier(item, tiers, *likely(tiers, top)), omens=fits, **more)

    def alchemy() -> None:
        """Four modifiers. A fractured one is locked, so it stays and is one of them."""
        stay = [m for m in own if "fractured" in m["flags"]]
        room = {k: n - sum(m["kind"] == k for m in stay) for k, n in limit["Rare"].items()}
        come("alchemy", "loses" if everything else "open", "Orb of Alchemy", [k for k in KINDS if room[k] > 0], base.union(*map(_takes, stay)),
             lambda tiers, top: four_draws(tiers, top, room, 4 - len(stay)), loses=everything, stays=bool(stay))

    def after_one(least: int, special: list[dict] | tuple = (), swapped: bool = False) -> list[dict]:
        """What can come if one of the own modifiers goes first. Its place is free then, and its group as well, so it can come back with another tier: "n" is its number.
        "after": {the one that goes: the chance}. special: what can come besides the pool, without chances. swapped: a prefix comes for a prefix, and a suffix for a suffix."""
        found: dict[tuple, dict] = {}
        for n in everything:
            rest = [m for k, m in enumerate(own) if k != n]
            kept, its = base.union(*map(_takes, rest)), set(own[n].get("groups") or [])
            room = [own[n]["kind"]] if swapped else [k for k in KINDS if sum(m["kind"] == k for m in rest) < limit["Rare"][k]]
            tiers = [m for m in special if m["kind"] in room and not kept & set(m["groups"])] + draw(room, kept, least)
            for t, c in zip(tiers, chances(tiers, top) or [None] * len(tiers)):
                again = {"n": n} if its & set(t["groups"]) else {}
                found.setdefault((t["name"], t["text"], t["level"], *again.values()), {**t, **again, "after": {}})["after"][n] = c
        return list(found.values())

    def swap() -> None:
        """One step for each Chaos Orb, because a greater one has other chances."""
        for o in orbs("Chaos Orb", LEVELS["Chaos Orb"]):
            tiers = after_one(o["least"])
            known = all(c for t in tiers for c in t["after"].values())
            draws = [[(n, t["after"][k]) for n, t in enumerate(tiers) if k in t["after"]] for k in everything]

            def several(inside: list[bool], draws=draws) -> tuple[float, float]:
                found = [together([c for _, c in d], [inside[n] for n, _ in d]) for d in draws if d]
                return sum(c[0] for c in found) / len(everything), sum(c[1] for c in found) / len(everything)
            add("chaos", "loses", [o], kinds=[*KINDS], loses=everything, omens=omens("Chaos Orb", [*KINDS]),
                mods=by_modifier(item, tiers, [[sum(c[k] for c in t["after"].values()) / len(everything) for k in (0, 1)] for t in tiers] if known else None, several))

    # --- what is certain
    runes = [{"kind": "rune", "groups": [], "level": 0, **r} for r in gamedata.fitting_runes(item, stash)]
    more_sockets = not locked and bool(data["sockets"]) and "Artificer's Orb" in has and item["class"] not in NO_ARTIFICER and (item.get("sockets") or 0) < (2 if item["class"] in TWO_SOCKETS else 1)
    least, most = gamedata.free_sockets(item)
    if runes and (most or more_sockets):
        out.append(_step("rune", "sure", [], mods=runes, first="" if most else "Artificer's Orb", maybe=most > 0 == least))
    where = place(item["class"])
    changing = {m["kind"] for m in item["mods"] if m["kind"] in (*KINDS, "implicit", "unique") and "fractured" not in m["flags"] and wanted._RANGE.search(" ".join(m["lines"]))}

    def divine() -> None:
        """The game shows a range behind every value that can change."""
        if changing:
            add("divine", "loses", orbs("Divine Orb"), omens=[o for o in omens("Divine Orb", [*KINDS]) if (rarity == "Rare" if o["does"] == "sanctify" else "implicit" in changing and len(changing) > 1)])
    if locked == {"Corrupted"}:  # whether they also work on one that was corrupted twice the game does not say
        if rarity == "Rare" and (everything or unnamed) and (has_one := corruption(item)):
            for lord in (x for x, kind in SACRIFICES.items() if kind == SACRIFICE.get(item["class"], where)):
                add("sacrifice", "loses", orbs(f"{lord}'s Orb of Sacrifice"), mods=has_one["mods"], loses=everything, old=has_one["old"])
        add("architect", "ruin", orbs("Architect's Orb"))
    if rarity == "Unique" and "Twice Corrupted" not in locked:
        add("cultivate", "ruin", orbs("Vaal Cultivation Orb"))
    if locked:
        return _sorted(out)
    if more_sockets:
        add("socket", "sure", orbs("Artificer's Orb"))
    if rarity == "Normal":
        add("chance", "ruin", orbs("Orb of Chance"), omens=omens("Orb of Chance", [*KINDS]))
    add("vaal", "ruin", orbs("Vaal Orb"), omens=omens("Vaal Orb", [*KINDS]))
    if unnamed or rarity == "Unique":
        if rarity == "Unique":
            divine()
        return _sorted(out)
    if stronger := catalysts(item, has):
        out.append(_step("quality", "sure", [], mods=stronger, percent=stronger[0]["percent"], replaces=bool(_QUALITY.search(item["text"]))))
    unknown = any(m.get("groups") is None for m in own)  # it could have a group that the app does not see
    if rarity == "Magic":
        for name, mods in given("essence").items():
            add("essence", "sure", orbs(name), mods=mods, unsure=unknown)
    if where and rarity in ("Magic", "Rare") and level <= UPGRADE_UP_TO and not fractured:
        name = UPGRADES[where]
        found = [{"name": name, "amount": has[name], "least": 0}] if name in has else []
        if up := raised(item) if found else []:
            add("upgrade", "sure", found, mods=up)

    # --- random, nothing is lost
    if rarity == "Normal":
        come("transmute", "open", "Orb of Transmutation", free("Magic"))
        alchemy()
    if rarity == "Magic":
        come("augment", "open", "Orb of Augmentation", free("Magic"))
        come("regal", "open", "Regal Orb", free("Rare"))
        alchemy()
    if rarity == "Rare":
        kinds = free("Rare")
        if kinds:
            come("exalt", "open", "Exalted Orb", kinds)
        all_bones = [{**b, "least": gamedata.ANCIENT_FROM if b["name"].startswith("Ancient") else 0, "other": b["name"].startswith("Altered")} for b in gamedata.bones_for(item, has)] if kinds or everything else []  # with six fractured modifiers nothing can come or go
        for least, other in sorted({(b["least"], b["other"]) for b in all_bones}):  # an Ancient bone does not bring the weak tiers and only an Altered one the otherworldly modifiers, so each is a step of its own
            bones = [{k: v for k, v in b.items() if k != "other"} for b in all_bones if (b["least"], b["other"]) == (least, other)]
            special = [{**_entry(e), "special": True, "lord": _lord(e[0]), "weight": None} for e in [*data["desecrated"], *(other and data.get("otherworldly") or [])] if e[2] <= level]
            if kinds:
                tiers = [m for m in special if m["kind"] in kinds and not groups & set(m["groups"])] + draw(kinds, base.union(*map(_takes, own)), least)
            else:
                tiers = after_one(least, special)
            fits = omens("Desecration", kinds or [*KINDS])
            fits = [{**o, "lord": LORDS[o["name"]]} if o["does"] == "lord" else o for o in fits
                    if o["does"] != "lord" or where in ("weapon", "jewellery") and item["class"] != "Quivers" and any(t.get("lord") == LORDS[o["name"]] for t in tiers)]
            if not kinds and len({own[n]["kind"] for n in everything}) < 2:  # everything of the other kind is fractured and stays
                fits = [o for o in fits if o["does"] not in KINDS]
            if len(kinds) == 1 and any(own[n]["kind"] not in kinds for n in everything):  # the omen for the full side makes room there
                fits += [{"name": n, "amount": has[n], "does": f"replaces {does}"} for n, (o, does) in OMENS.items() if o == "Desecration" and does in KINDS and does not in kinds and n in has]
            add("desecrate", "open" if kinds else "loses", bones, kinds=kinds or [*KINDS], loses=[] if kinds else everything, omens=fits,
                mods=[{k: v for k, v in t.items() if k not in ("weight", "after")} for t in tiers if t.get("special")] + by_modifier(item, [t for t in tiers if not t.get("special")]))

        # --- a modifier can be lost
        for name, mods in given("perfect").items():
            its_kinds = {_entry(e)["kind"] for e in data["perfect"] if e[0] == name and not groups & set(e[3])}  # the Essence of the Abyss can be both
            full = {k for k in KINDS if count[k] >= limit["Rare"][k] and its_kinds == {k}}  # then only one of the same kind can make room
            if gone := [n for n in everything if not full or own[n]["kind"] in full]:
                add("perfect", "loses", orbs(name), mods=mods, loses=gone, omens=omens("Essence", [*KINDS], gone), unsure=unknown)
        if where and not fractured and everything:
            for o in ({"name": n, "amount": has[n], "least": low} for n, low in zip(FORGEMARKS[where], FORGEMARK_LEVELS) if n in has and low <= level):
                add("forgemark", "loses", [o], loses=everything, choose=True, mods=by_modifier(item, after_one(o["least"], swapped=True)))
            for who in gamedata.BLOOD.values():  # like a Forgemark, but only for a suffix
                own_groups = lambda n: {g for k, m in enumerate(own) if k != n for g in (m.get("groups") or [])}  # noqa: E731
                gone = [n for n in everything if own[n]["kind"] == "suffix"]
                mods = [_entry(e) for e in data.get("bloodmark") or [] if who in e[0].split(", ") and e[2] <= level and any(not own_groups(n) & set(e[3]) for n in gone)]
                if gone and mods:
                    add("bloodmark", "loses", orbs(f"Bloodvial of {who}"), mods=mods, loses=gone, choose=True)
        if everything:
            swap()
        if not fractured and sum("desecrated" not in m["flags"] for m in own) >= LEAST_TO_FRACTURE:
            add("fracture", "loses", orbs("Fracturing Orb"), among=sum("desecrated" not in m["flags"] for m in own))
    if everything:
        add("annul", "loses", orbs("Orb of Annulment"), loses=everything, omens=omens("Orb of Annulment", [*KINDS]))
    divine()
    return _sorted(out)


def short(found: list[dict]) -> dict | None:
    """For the line that opens the steps: {"names": the currency, "runes" and "catalysts": how many different ones}"""
    names = list(dict.fromkeys(o["name"] for s in found for o in s["orbs"]))
    return {"names": names, **{k: sum(len(s["mods"]) for s in found if s["do"] == do) for k, do in (("runes", "rune"), ("catalysts", "quality"))}} if found else None


def places(item: dict, rarity: str = "Rare") -> int:
    """How many prefixes and suffixes fit on the item: mostly six on a rare one."""
    return sum(gamedata.most_affixes(item, rarity).values())


def way(item: dict, stash: dict) -> list[dict]:
    """What it takes from here until every place for a modifier is taken, without losing one: [{"name", "need", "has"}]"""
    gamedata.enrich(item)
    if item["rarity"] not in ("Normal", "Magic", "Rare") or LOCKED & set(item["flags"]) or item["class"] in wanted.SKIPPED or item["rarity"] != "Normal" and item.get("open_affixes") is None:
        return []
    normal, magic, rare = item["rarity"] == "Normal", places(item, "Magic"), places(item, "Rare")
    if normal and not magic:  # a few amulets have no place for a modifier as long as they are magic
        return []
    n = 1 if normal else len(affixes(item))  # an Orb of Transmutation brings the first one
    need = {"Orb of Transmutation": int(normal), "Orb of Augmentation": 0, "Regal Orb": 0, "Exalted Orb": max(0, rare - n)}
    if item["rarity"] != "Rare":
        need.update({"Orb of Augmentation": max(0, magic - n), "Regal Orb": 1, "Exalted Orb": max(0, rare - max(n, magic) - 1)})
    usable = lambda o: [x for x, low in zip((o, f"Greater {o}", f"Perfect {o}"), LEVELS[o]) if low <= (item.get("ilvl") or 0)]  # noqa: E731
    return [{"name": o, "need": k, "has": sum((stash.get(x) or {}).get("amount") or 0 for x in usable(o))} for o, k in need.items() if k]
