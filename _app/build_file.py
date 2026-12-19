"""Build files (*.build) of the game's build planner: https://www.pathofexile.com/developer/docs/game#buildplanner

Guide sites offer them for download. They contain the ids of the passives and gems and a hint for every inventory slot, so no AI is needed.
The format is marked as experimental. Whatever is missing, unknown or looks different is skipped and reported, nothing is guessed.
"""
from __future__ import annotations

import json
import re

import tree

MAX_SIZE = 2_000_000
PARTS = ("passives", "skills", "inventory_slots")
SLOTS = {"Weapon1": ["Weapon"], "Offhand1": ["Offhand"], "Weapon2": ["Weapon (set 2)"], "Offhand2": ["Offhand (set 2)"], "Helm1": ["Helmet"],
         "BodyArmour1": ["Body Armour"], "Gloves1": ["Gloves"], "Boots1": ["Boots"], "Amulet1": ["Amulet"], "Belt1": ["Belt"], "Ring1": ["Ring 1"],
         "Ring2": ["Ring 2"], "Flask1": ["Life Flask", "Mana Flask"], "Charm1": ["Charm 1", "Charm 2", "Charm 3"]}  # several: by slot_x


def load(text: str) -> dict:
    try:
        d = json.loads(text.lstrip("\ufeff")) if len(text) <= MAX_SIZE else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or not any(isinstance(d.get(k), list) and d[k] for k in PARTS):
        raise RuntimeError("This is not a build file of the game (*.build).")
    return d


def plain(text, length: int = 400) -> str:
    """Text without the markup of the game: “<m>{<red>{Important}}” → “Important”."""
    t = re.sub(r"<[^<>{}\n]{1,40}>(?=\{)", "", text if isinstance(text, str) else "")
    return re.sub(r"[ \t]+", " ", re.sub(r"[{}\r]", "", t)).strip()[:length]


def levels(x: dict) -> list[int] | None:
    """[from, to], None if it always applies. The format also allows a single number: from this level on."""
    v = x.get("level_interval")
    v = [n for n in (v if isinstance(v, list) else [v]) if isinstance(n, int) and not isinstance(n, bool)][:2]
    if not v:
        return None
    a, b = v[0], v[1] if len(v) == 2 else 100
    return [a, b] if a > 1 or b < 100 else None


def applies(interval: list[int] | None, level: int | None) -> bool:
    return not interval or level is None or interval[0] <= level <= interval[1]


def entries(d: dict, key: str) -> list[dict]:
    """An entry is either an object or only the id."""
    v = d.get(key)
    return [{"id": x} if isinstance(x, str) else x for x in (v if isinstance(v, list) else []) if isinstance(x, (str, dict))]


# --- Passive tree -------------------------------------------------------------------------------

def passives(d: dict, class_: dict | None, asc: dict | None) -> dict | None:
    """Target tree: nodes with their weapon set, level ranges and notes of the guide."""
    K, ids = tree.compact()["nodes"], tree.node_ids()
    found, unknown = [], []
    for x in entries(d, "passives"):
        k = ids.get(str(x.get("id")))
        if k in K:
            found.append((k, x))
        else:
            unknown.append(str(x.get("id"))[:60])
    if not found and not unknown:
        return None
    # mobalytics adds a second list at the end: every attribute node somebody ever chose an attribute for, also those that are not allocated
    # any more. It starts with the first node that is there twice. Only what comes before is the tree.
    first = next((i for i, (k, _) in enumerate(found) if k in {o for o, _ in found[:i]}), None)
    leftover = 0
    if first is not None and all(K[k]["t"] == "attribute" for k, _ in found[first:]):
        leftover = len({k for k, _ in found[first:]} - {k for k, _ in found[:first]})
        found = found[:first]
    nodes, ranges, notes = {}, {}, {}
    for k, x in found:
        if K[k]["t"] in ("start", "asc-start"):
            continue
        ws = x.get("weapon_set")
        kind = f"set{ws}" if ws in (1, 2) and not K[k].get("a") else "main"
        nodes[k] = kind if nodes.get(k, kind) == kind else "main"  # in both sets: the same as a main point
        if levels(x):
            ranges[k] = levels(x)
        if plain(x.get("additional_text")):
            notes[k] = plain(x["additional_text"])
    loose = set(nodes) - tree.connected_nodes(set(nodes), class_["start"], asc["start"] if asc else None) if class_ else set()
    return {"nodes": nodes, "levels": ranges, "notes": notes, "leftover": leftover, "unknown": unknown, "loose": sorted(K[k]["n"] for k in loose),
            "attributes": sum(K[k]["t"] == "attribute" for k in nodes)}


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

def gear(d: dict) -> list[dict]:
    """The format has no fields for bases and mods, only the name of a unique and free text. Guides write the item into the first line
    and the mods below it as a numbered list. Any other text is taken over line by line."""
    out = []
    for x in entries(d, "inventory_slots"):
        key = str(x.get("inventory_id"))
        names = SLOTS.get(key, [key[:30]])
        nr = x.get("slot_x") if isinstance(x.get("slot_x"), int) else 0
        rows = [r.strip() for r in plain(x.get("additional_text"), 1500).split("\n") if r.strip()]
        item = plain(x.get("unique_name"), 80)
        e = {"slot": names[nr] if 0 <= nr < len(names) else f"{names[0]} {nr + 1}"}
        if item:
            e["unique"] = True
            rows = [r for r in rows if r != item]
        elif len(rows) == 1 and len(rows[0]) <= 60 or len(rows) > 1 and re.match(r"1[.)]\s", rows[1]):
            item = rows.pop(0)
        e.update(item=item, values=[re.sub(r"^\d{1,2}[.)]\s+", "", r) for r in rows][:12])
        if levels(x):
            e["levels"] = levels(x)
        if item or rows:
            out.append(e)
    return out


# --- What the file is for -------------------------------------------------------------------------

def target_keys(*names: str) -> list[str] | None:
    """Acts in the name of the build or the file, “Acts 5 & 6” → ["5", "6"]. ["final"] for the endgame, None if the name does not say it."""
    for n in names:
        if m := re.search(r"\bacts?[\s_]*([1-6])(?:\s*(&|\+|,|/|and|-|–|to)\s*(?:act\s*)?([1-6]))?(?!\d)", n, re.I):
            a, b = int(m[1]), int(m[3] or m[1])
            return [str(k) for k in (range(a, b + 1) if m[2] in ("-", "–", "to") else sorted({a, b}))]
        if re.search(r"\b(?:endgame|end game|maps|mapping|final)\b", n, re.I):
            return ["final"]
    return None


def span(interval: list[int] | None) -> str:
    return "" if not interval else f" (from level {interval[0]})" if interval[1] >= 100 else f" (level {interval[0]}-{interval[1]})"


def as_text(builds: list[dict]) -> str:
    """The content as text, for the summary of the build by the AI in the setup. builds: as made by read_build_file() in server.py"""
    K, out = tree.compact()["nodes"], []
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
                    (f" - {'; '.join(g['values'])}" if g["values"] else "") for g in b["gear"]]
        if b["tree"]:
            big = sorted({K[k]["n"] for k in b["tree"]["nodes"] if K[k]["t"] in ("notable", "keystone")})
            out.append("## Passive tree\nNotables and keystones: " + (", ".join(big) or "none"))
        out.append("")
    return "\n".join(out).strip()
