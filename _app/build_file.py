"""Build files (*.build) of the game's build planner: https://www.pathofexile.com/developer/docs/game#buildplanner

Guide sites offer them for download. They contain the ids of the passives and gems and a hint for every inventory slot, so no AI is needed.
The format is marked as experimental. Whatever is missing, unknown or looks different is skipped and reported, nothing is guessed.
"""
from __future__ import annotations

import json
import os.path
import re
import unicodedata

import tree

MAX_SIZE = 2_000_000
PARTS = ("passives", "skills", "inventory_slots")
CHARMS = [f"Charm {n}" for n in range(1, 7)]
# Several names: by slot_x. Charms are in Charm1 (mobalytics), behind the flasks (Path of Building) or in Trinket1 (Maxroll)
SLOTS = {"Weapon1": ["Weapon"], "Offhand1": ["Offhand"], "Weapon2": ["Weapon (set 2)"], "Offhand2": ["Offhand (set 2)"],
         "Weapon3": ["Weapon (set 3)"], "Offhand3": ["Offhand (set 3)"], "Helm1": ["Helmet"],
         "BodyArmour1": ["Body Armour"], "Gloves1": ["Gloves"], "Boots1": ["Boots"], "Amulet1": ["Amulet"], "Belt1": ["Belt"], "Ring1": ["Ring 1"],
         "Ring2": ["Ring 2"], "Ring3": ["Ring 3"], "Flask1": ["Life Flask", "Mana Flask", *CHARMS], "Flask2": ["Mana Flask"], "Charm1": CHARMS,
         "Trinket1": ["Charm 1", "Charm 2", *CHARMS]}
CAMPAIGN = ["1", "2", "3", "4", "5", "6"]
# Attribute nodes: the format has no field for the attribute, the guides write it into the text in their own language, with the words of the game. Thai has the English ones. In Asian
# languages nothing stands between the words: {words with an end}, {found anywhere}. “힘” alone is a part of other words, so only a particle can follow
ATTRIBUTES = {"str": ("strength|stärke|force|fuerza|força|сил(?:а|ы|е|у|ой)", "筋力|力量|(?<![가-힣])힘(?=(?:을|이|은|의|에|도|과|및|으로)?(?![가-힣]))"),
              "dex": ("dexterity|geschick|dextérité|destreza|ловкост(?:ь|и|ью)", "器用|敏捷|민첩"),
              "int": ("intelligence|intelligenz|inteligencia|inteligência|интеллект(?:а|у|е|ом)?", "知性|智慧|지능")}
_LETTER = "a-zà-öø-ÿа-яё"


def load(text: str) -> dict:
    try:
        d = json.loads(text.lstrip("\ufeff")) if len(text) <= MAX_SIZE else None
    except (ValueError, RecursionError):  # the second one: thousands of brackets inside each other
        d = None
    if not isinstance(d, dict) or not any(isinstance(d.get(k), list) and d[k] for k in PARTS):
        raise RuntimeError("This is not a build file of the game (*.build).")
    return d


def plain(text, length: int = 400) -> str:
    """Text without the markup of the game: “<m>{<red>{Important}}” → “Important”."""
    t = re.sub(r"<[^<>{}\n]{1,40}>(?=\{)", "", text if isinstance(text, str) else "")
    return re.sub(r"[ \t]+", " ", re.sub(r"[{}\r]", "", t)).strip()[:length]


def whole(x) -> int | None:
    """The number of a field. Some programs write every number with a point: 31.0."""
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e6 else None


def levels(x: dict) -> list[int] | None:
    """[from, to], None if it always applies. The format also allows a single number: from this level on."""
    v = x.get("level_interval")
    v = [n for n in map(whole, v if isinstance(v, list) else [v]) if n is not None][:2]
    if not v:
        return None
    a, b = sorted(v) if len(v) == 2 else (v[0], max(100, v[0]))
    return [a, b] if a > 1 or b < 100 else None


def applies(interval: list[int] | None, level: int | None) -> bool:
    return not interval or level is None or interval[0] <= level <= interval[1]


def entries(d: dict, key: str) -> list[dict]:
    """An entry is either an object or only the id."""
    v = d.get(key)
    return [{"id": x} if isinstance(x, str) else x for x in (v if isinstance(v, list) else []) if isinstance(x, (str, dict))]


# --- Passive tree -------------------------------------------------------------------------------

def attribute(text: str) -> str | None:
    """Attribute that the text of an attribute node recommends: “Allocate Strength” (Path of Building), “<red>{Strength +5 is recommended}” (GGG).
    Maxroll only writes “Attribute is recommended”, the colour says which one: red, green or blue as everywhere in the game."""
    if m := re.search(r"<rgb\((\d{1,3}),\s*(\d{1,3}),\s*(\d{1,3})\)>\{Attribute\}\s*is recommended", text):
        colour = [int(x) for x in m.groups()]
        return ("str", "dex", "int")[colour.index(max(colour))]
    found = [a for a, words in ATTRIBUTES.items() if re.search(rf"(?<![{_LETTER}])(?:{words[0]})(?![{_LETTER}])|{words[1]}", plain(text), re.I)]
    return found[0] if len(found) == 1 else None


def merge(stages: list[list]) -> list[list]:
    """[[from, to, weapon set]], ranges of the same set that follow each other without a gap become one."""
    out, last = [], {}
    for a, b, kind in sorted(stages):
        if kind in last and a <= last[kind][1] + 1:
            last[kind][1] = max(b, last[kind][1])
        else:
            last[kind] = [a, b, kind]
            out.append(last[kind])
    return out


def in_the_end(stages: list[list]) -> str:
    """The weapon set at the last level. In both sets at once is the same as a main point."""
    end = max(b for _, b, _ in stages)
    kinds = {kind for _, b, kind in stages if b == end}
    return kinds.pop() if len(kinds) == 1 else "main"


def class_of(d: dict, own: dict | None) -> tuple[dict | None, dict | None]:
    """Class and ascendancy of a build. Without an ascendancy it is the class whose start the tree is connected to, your own class first."""
    classes, id_ = tree.compact()["classes"], str(d.get("ascendancy") or "")
    for c in classes:
        for a in c["ascendancies"]:
            if a["id"] == id_:
                return c, a
    nodes = {tree.node_ids().get(str(x.get("id"))) for x in entries(d, "passives")} & set(tree.compact()["nodes"])
    connected = lambda c: len(tree.connected_nodes(nodes, c["start"], None))  # noqa: E731
    best = max([*([own] if own else []), *classes], key=connected, default=None)  # the first one of equal ones
    return (best if nodes and connected(best) else own), None


def passives(d: dict, class_: dict | None, asc: dict | None) -> dict | None:
    """Target tree: nodes with their weapon set, level ranges, order and notes of the guide."""
    K, ids = tree.passives(class_, asc), tree.node_ids()
    found, unknown = [], []
    for x in entries(d, "passives"):
        id_ = str(x.get("id"))
        k = ids.get(id_)
        if k in K:
            found.append((k, x))
        elif not id_.startswith(("QuestFlag", "DeliriumAnoint")):  # rewards of quests and notables that only exist on amulets are not part of the tree
            unknown.append(id_[:60])
    if not found and not unknown:
        return None
    # mobalytics adds a second list at the end: every attribute node somebody ever chose an attribute for, also those that are not allocated
    # any more. These entries only have an id. The list starts with the first node that was there before. Only what comes before is the tree.
    end = len(found)
    while end and K[found[end - 1][0]]["t"] == "attribute" and set(found[end - 1][1]) == {"id"}:
        end -= 1
    before = {k for k, _ in found[:end]}
    for i in range(end, len(found)):
        if found[i][0] in before:
            leftover = len({k for k, _ in found[i:]} - before)
            found = found[:i]
            break
        before.add(found[i][0])
    else:
        leftover = 0
    stages, notes, steps, attributes, third = {}, {}, {}, {}, set()
    for k, x in found:
        if K[k]["t"] in ("start", "asc-start"):
            continue
        ws, text = whole(x.get("weapon_set")) if not K[k].get("a") else 0, x.get("additional_text") if isinstance(x.get("additional_text"), str) else ""
        if ws == 3:  # the app only knows points of two sets
            third.add(k)
            continue
        kind = f"set{ws}" if ws in (1, 2) else "main"
        stages.setdefault(k, []).append([*(levels(x) or [0, 100]), kind])  # some guides have one entry for each part of the campaign
        if K[k]["t"] == "attribute" and attribute(text):
            attributes[k] = attribute(text)
        if m := re.search(r"Allocation Step #(\d{1,5})", text):  # Maxroll: the order, with the name of the next node
            steps[k] = int(m[1])
        rows = [r for r in plain(text).split("\n") if not re.match(r"Allocation Step #|- ?Next node:|Option:$|.*\bis recommended$|Allocate \w+$", r.strip())]
        if note := "\n".join(rows).strip():
            notes[k] = note
    ranges, nodes = {}, {}
    for k, s in stages.items():
        s = merge(s)
        nodes[k] = in_the_end(s)
        if any(a > 1 or b < 100 for a, b, _ in s):
            ranges[k] = s
    loose = set(nodes) - tree.connected_nodes(set(nodes), class_["start"], asc["start"] if asc else None) if class_ else set()
    # One or two notables far away from the tree: you get them from an amulet, not with points
    instilled = sorted(K[k]["n"] for k in loose) if 0 < len(loose) <= 2 < len(nodes) and all(K[k]["t"] == "notable" for k in loose) else []
    if instilled:
        nodes, loose = {k: v for k, v in nodes.items() if k not in loose}, set()
    return {"nodes": nodes, "attributes": attributes, "levels": ranges, "steps": [[0, 100, steps]] if steps else [], "notes": notes, "leftover": leftover, "third": len(third - set(stages)),
            "unknown": list(dict.fromkeys(unknown)), "loose": sorted(K[k]["n"] for k in loose), "instilled": instilled,
            "notables": sorted({K[k]["n"] for k in nodes if K[k]["t"] in ("notable", "keystone")}),
            "open_attributes": sum(K[k]["t"] == "attribute" and k not in attributes for k in nodes)}


# --- Gems ---------------------------------------------------------------------------------------

def gem_ids(d: dict) -> list[str]:
    return [str(y.get("id")) for x in entries(d, "skills") for y in [x, *entries(x, "support_skills")]]


def skills(d: dict, names: dict[str, str]) -> tuple[list[dict], list[str]]:
    """Skills with their supports and the ids without a known name. names: {end of the id: name}; the same gem is found under Gem/ and Gems/."""
    out, unknown = [], []

    def name(x: dict) -> str | None:
        short = str(x.get("id")).rsplit("/", 1)[-1]
        if short not in names:
            unknown.append(short[:60])
        return names.get(short)
    for x in entries(d, "skills"):
        n = name(x)
        if not n:
            continue
        e = {"skill": n, "supports": []}
        for y in entries(x, "support_skills"):
            s = name(y)
            if not s:
                continue
            if str(y["id"]).rsplit("/", 1)[-1].startswith("SkillGem"):  # a skill inside a meta gem such as Cast on Critical
                e.setdefault("contains", []).append({"skill": s, **({"levels": levels(y)} if levels(y) else {})})
                continue
            e["supports"].append(s)
            if levels(y):
                e.setdefault("support_levels", {})[s] = levels(y)
        if levels(x):
            e["levels"] = levels(x)
        if plain(x.get("additional_text")):
            e["note"] = plain(x["additional_text"])
        out.append(e)
    return out, list(dict.fromkeys(unknown))


# --- Gear ---------------------------------------------------------------------------------------

MOST_WORDS = 8  # of the name of a base. The longest one has four


def is_item(row: str, bases: set[str]) -> bool:
    """“Withered Wand”, “Crone Knife (Dex/Int Base)” or a magic item such as “Withered Wand of the Spark”"""
    name = re.sub(r"\s*\(.*?\)$", "", row)
    words = name.split()
    return name in bases or not re.search(r"[\d%:]", row) and any(" ".join(words[i:j]) in bases for i in range(len(words)) for j in range(i + 2, min(len(words), i + MOST_WORDS) + 1))


def item_text(text: str, bases: set[str]) -> tuple[str, list[str], list[str], str]:
    """Item, wanted mods, optional mods and note. The format has no fields for them, so every site writes its own kind of text:
    mobalytics  base, numbered mods, an empty line, notes
    Maxroll     base, “Stat Priority” (sometimes with “Required:” and “Optional:”) and “Notes” with a line of dashes below
    Path of Building  name, base, an empty line, mods without numbers"""
    rows = [r.strip().removesuffix(" (local)") for r in text.split("\n")]
    rows = [r for r in rows if not re.match(r"(?:Rarity|Item Level|Quality|LevelReq|Implicits|Sockets): ?", r)]  # text of an item from Path of Building
    while rows and not rows[0]:
        rows.pop(0)
    item, filled = "", [i for i, r in enumerate(rows) if r][:4]
    known = next((i for i in filled if is_item(rows[i], bases)), None)
    if known is not None:
        item = ", ".join(r for r in rows[:known + 1] if r and ":" not in r)
        rows = rows[known + 1:]
    elif len(rows) > 1 and len(rows[0]) <= 60 and (not rows[1] or re.match(r"1[.)]\s", rows[1])):
        item = rows.pop(0)
    values, optional, notes = [], [], []
    part, numbered = values, False
    for i, r in enumerate(rows):
        following = rows[i + 1] if i + 1 < len(rows) else ""
        if re.fullmatch(r"-{4,}", following):  # a headline
            part = notes if re.match(r"notes?\b|hinweise", r, re.I) else values
        elif re.fullmatch(r"-{4,}", r):
            continue
        elif r in ("Required:", "Optional:"):
            part = values if r == "Required:" else optional
        elif not r:
            part = notes if numbered and part is values else part
        else:
            m = re.match(r"\d{1,2}[.)]\s+(.*)", r)
            numbered = numbered or bool(m)
            part.append(m[1] if m else r)
    return item, values[:14], optional[:10], "\n".join(notes)[:600]


def gear(d: dict, bases: set[str] = frozenset()) -> list[dict]:
    """What the guide wants in each slot. bases: names of all item bases, to tell an item from a mod."""
    out = []
    for x in entries(d, "inventory_slots"):
        key = str(x.get("inventory_id"))
        names = SLOTS.get(key, [key[:30]])
        nr = whole(x.get("slot_x")) or 0
        unique = plain(x.get("unique_name"), 80)
        item, values, optional, note = item_text(plain(x.get("additional_text"), 2500), bases)
        e = {"slot": names[nr] if 0 <= nr < len(names) else f"{names[0]} {nr + 1}"}
        if unique:
            e["unique"] = True
            if item and unique not in item and not is_item(item, bases):  # its base is clear anyway
                values.insert(0, item)
            item = unique
        e.update(item=item, values=values)
        if optional:
            e["optional"] = optional
        if note:
            e["note"] = note
        if levels(x):
            e["levels"] = levels(x)
        if item or values or note:
            out.append(e)
    return out


def current(slots: list[dict], level: int) -> list[dict]:
    """What applies to each slot at this level. If nothing does yet, what comes next."""
    slots = [{**s, "slot": SLOTS[s["slot"]][0]} if s.get("slot") in SLOTS else s for s in slots]  # until 1.16.0 the third weapon set was stored as “Weapon3”
    there = {s["slot"] for s in slots if applies(s.get("levels"), level)}
    coming = {}
    for s in slots:
        if s["slot"] not in there and s["levels"][0] > level:
            coming[s["slot"]] = min(s["levels"][0], coming.get(s["slot"], 999))
    return [s for s in slots if applies(s.get("levels"), level) or s["slot"] in coming and s["levels"][0] == coming[s["slot"]]]


# --- What the file is for -------------------------------------------------------------------------

def target_keys(*names: str) -> list[str] | None:
    """What the name of the build or the file says: “Acts 5 & 6” → ["5", "6"], “Akt 1–2” → ["1", "2"], ["final"] for the endgame, all acts for
    the campaign. None if it does not say anything."""
    act = r"(?:(?<![^\W_])(?:act[eo]?s?|akte?|atos?|акты?|perde(?:ler)?)|アクト|액트|บท(?:ที่)?|องก์(?:ที่)?|章節|章节)"
    after = r"\s*(?:章|幕|막|\.?\s*perde(?![^\W_]))"  # “第3章”, “3막”, “3. Perde”
    until, and_ = "-|–|~|〜|to|bis|à|a|hasta|até|по|ile|から|至|到|부터|ถึง", "&|\\+|,|/|and|und|et|y|e|и|ve|と|、|・|和|與|与|及|와|과|และ"
    for n in names:
        n = re.sub(r"[一二三四五六](?=\s*[章幕])", lambda m: str("一二三四五六".index(m[0]) + 1), unicodedata.normalize("NFKC", n))  # also makes “１” to “1”
        if m := (re.search(rf"{act}[\s_-]*([1-6])(?:\s*(?:{and_}|({until}))\s*(?:{act}\s*)?([1-6])(?!\d|[\s-]*h(?:and(?:ed)?)?(?![^\W_])))?(?!\d|\.\d)", n, re.I)
                 or re.search(rf"(?<![\d.])([1-6])(?:(?:{after}|\.)?\s*(?:{and_}|({until}))\s*[第제]?\s*([1-6]))?{after}", n, re.I)):
            a, b = int(m[1]), int(m[3] or m[1])
            return [str(k) for k in (range(a, b + 1) if m[2] else sorted({a, b}))]
        if re.search(r"\b(?:end[ -]?game|maps|mapping|final)\b|エンドゲーム|엔드\s?게임|เอนด์เกม|終局|终局", n, re.I):
            return ["final"]
        if re.search(r"\b(?:campaign|level+ing|kampagne|campagne|campaña|campanha|кампания|hik[âa]ye)\b|キャンペーン|캠페인|เนื้อเรื่อง|劇情|剧情", n, re.I):
            return CAMPAIGN
    return None


_LEVEL = r"(?:lvl|level|lv|stufe)\.?"
# At the beginning of a name: “31-40 - Guide”. Without the word “level” only if nothing or a separator follows: “50+ Million DPS” and “10-15 Div Budget” are
# no levels, and in the name of a file a single “-” or “_” can stand for the space
_SEPARATOR = r"(?=\s*(?:$|[–—|:·•,;()\[\]])|[\s_]+-|-[\s_-])"
_LEVELS = re.compile(rf"\W*({_LEVEL}\s*)?(?P<a>\d{{1,2}})\s*(?:[-–]\s*(?P<b>\d{{1,3}})(?![\d.])|\+)(?(1)|{_SEPARATOR})", re.I)


def start_level(d: dict, *names: str) -> int | None:
    """First level a file is made for, if it is a part of a build: “31-40 - Guide”, “65+ - Guide”, “lvl 1-14” or a tree that only applies from level 55."""
    for n in names:
        m = _LEVELS.match(n) or re.search(rf"\b{_LEVEL}\s*(?P<a>\d{{1,2}})\s*[-–]\s*(?P<b>\d{{1,3}})(?![\d.])", n, re.I)
        if m and int(m["a"]) < int(m["b"] or 100) <= 100 and (int(m["a"]) > 1 or int(m["b"] or 100) < 100):
            return max(1, int(m["a"]))
    starts = [(levels(x) or [0])[0] for x in entries(d, "passives")]
    return min(starts) if starts and min(starts) > 1 else None


CAMPAIGN_LEVEL = 50  # a part that starts below belongs to the campaign


def suggest(files: list[tuple[dict, str, str]]) -> list[str]:
    """Target for each file (content, name of the build, name of the file): "3", "5,6", "final", "level:31" (part of a build that changes with
    your level), "new" (a target of its own) or "skip". Every target only once."""
    named = [target_keys(title, name) for _, title, name in files]
    acts = [k if k and k != CAMPAIGN and k != ["final"] else None for k in named]
    start = [None if a else start_level(d, title, name) for a, (d, title, name) in zip(acts, files)]
    if any(start):  # the part for the beginning often only says “Campaign” or “Early”, its tree applies from level 1
        for i, (d, _, _) in enumerate(files):
            from_one = any("level_interval" in x for x in entries(d, "passives"))
            if not acts[i] and not start[i] and (named[i] == CAMPAIGN or named[i] is None and from_one):
                start[i] = 1
    out, taken = [""] * len(files), set()

    def take(i: int, target: str, needs: set[str]) -> None:
        free = not needs & taken
        out[i] = target if free else "new" if entries(files[i][0], "passives") else "skip"
        taken.update(needs if free else ())
    for i in sorted((i for i, a in enumerate(acts) if a), key=lambda i: len(acts[i])):  # “Act 1” before “Acts 1–2”
        take(i, ",".join(acts[i]), set(acts[i]))
    if taken:
        taken.add("acts")
    for i, s in enumerate(start):
        if s:
            take(i, f"level:{s}", {f"level:{s}"} | ({"acts"} if s < CAMPAIGN_LEVEL and "acts" in taken else set()))
    if any(x.startswith("level:") for x in out):
        taken.update(["final"] + (CAMPAIGN if min(s for s in start if s) < CAMPAIGN_LEVEL else []))
    for i in sorted((i for i, x in enumerate(out) if not x), key=lambda i: named[i] is None):  # files that say it before those that do not
        take(i, ",".join(named[i] or ["final"]), set(named[i] or ["final"]))
    return out


def within(interval: list[int] | None, a: int, b: int) -> list[int] | None:
    lo, hi = max(a, (interval or [0, 100])[0]), min(b, (interval or [0, 100])[1])
    return [lo, hi] if lo <= hi else None


def combine(parts: list[tuple[int, dict]], level: int) -> dict:
    """Makes one build from the parts for different levels. Each applies until the next one starts. level: your current level"""
    parts = sorted(parts, key=lambda p: p[0])

    def spans(starts: list[int | None]) -> list[tuple[int, int] | None]:
        """Range of each part: until the next one that has something. None: there is nothing in this file."""
        return [None if a is None else (0 if a <= 1 else a, min((b for b in starts[i + 1:] if b is not None), default=101) - 1) for i, a in enumerate(starts)]
    names = [_LEVELS.sub("", b["name"], count=1) if _LEVELS.match(b["name"]) else b["name"] for _, b in parts]
    common = max(os.path.commonprefix(names), os.path.commonprefix([n[::-1] for n in names])[::-1], key=len).strip(" -–·|(")
    out = {**parts[0][1], "name": common if len(common) > 5 else names[0], "skills": [], "gear": [], "tree": None}
    for part in ("skills", "gear"):  # can start later than the tree: until then the part before applies
        starts = [max(a, min((x.get("levels") or [0])[0] for x in b[part])) if b[part] else None for a, b in parts]
        for (_, b), span_ in zip(parts, spans(starts)):
            if span_:
                out[part] += [{**x, "levels": within(x.get("levels"), *span_)} for x in b[part] if within(x.get("levels"), *span_)]
    stages, steps, notes, attributes = {}, [], {}, {}
    for (_, b), span_ in zip(parts, spans([a if b["tree"] else None for a, b in parts])):
        if not span_:
            continue
        (a, end), t = span_, b["tree"]
        for k, kind in t["nodes"].items():
            stages.setdefault(k, []).extend([*w, x] for lo, hi, x in t["levels"].get(k) or [[0, 100, kind]] if (w := within([lo, hi], a, end)))
        steps += [[a, end, s] for _, _, s in t["steps"]]
        notes.update(t["notes"])
        attributes = {**attributes, **t["attributes"]} if a <= level else {**t["attributes"], **attributes}  # what applies now goes first
    stages = {k: merge(s) for k, s in stages.items() if s}
    if stages:
        out["tree"] = {"nodes": {k: in_the_end(s) for k, s in stages.items()}, "levels": {k: s for k, s in stages.items() if s != [[0, 100, s[0][2]]]}, "steps": steps, "notes": notes,
                       "attributes": attributes}
    return out


def span(interval: list[int] | None) -> str:
    return "" if not interval else f" (from level {interval[0]})" if interval[1] >= 100 else f" (level {interval[0]}-{interval[1]})"


def as_text(builds: list[dict]) -> str:
    """The content as text, for the summary of the build by the AI in the setup. builds: as made by read_build_file() in server.py"""
    out = []
    for b in builds:
        out.append(f"# {b['name']}" + (f" by {b['author']}" if b["author"] else "") + (f" ({b['ascendancy']})" if b["ascendancy"] else ""))
        if b["description"]:
            out.append(b["description"])
        if b["skills"]:
            out.append("## Skills")
            out += [f"- {s['skill']}{span(s.get('levels'))}" + (f" with {', '.join(c['skill'] for c in s['contains'])}" if s.get("contains") else "") +
                    (f": {', '.join(s['supports'])}" if s["supports"] else "") + (f". {s['note']}" if s.get("note") else "") for s in b["skills"]]
        if b["gear"]:
            out.append("## Gear")
            out += [f"- {g['slot']}{span(g.get('levels'))}: {g['item'] or '?'}" + (" (unique)" if g.get("unique") else "") +
                    (f" - {'; '.join(g['values'])}" if g["values"] else "") +
                    (f"; optional: {'; '.join(g['optional'])}" if g.get("optional") else "") +
                    (f" ({' '.join(g['note'].split())})" if g.get("note") else "") for g in b["gear"]]
        if b["tree"]:
            out.append("## Passive tree\nNotables and keystones: " + (", ".join(b["tree"]["notables"]) or "none"))
        out.append("")
    return "\n".join(out).strip()
