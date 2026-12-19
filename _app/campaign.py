# -*- coding: utf-8 -*-
"""Campaign: quest rewards per area from the copied guide (guide.txt), act from the town,
search strings from the guide."""
from __future__ import annotations

import re

# Town → act (towns according to poe2wiki; the Ziggurat Refuge is the epilogue = endgame)
TOWN_ACT = {"Clearfell Encampment": 1, "The Ardura Caravan": 2, "Ziggurat Encampment": 3, "Kingsmarch": 4,
            "The Hideaway": 5, "All That Remains": 6, "The Ziggurat Refuge": 7}


# Guides list some quests twice, under the boss and under the name of the quest: {surplus name: stays as}
DOUBLE_IN_GUIDE = {"Tribal Medicine": "Great White One"}


def quests_from_guide(text: str) -> list[dict]:
    """Section “Quest Rewards” of the guide: lines “area — quest”, followed by the reward(s)."""
    i = text.find("Quest Rewards")
    if i < 0:
        return []
    j = text.find("How it Plays", i)
    out, act, current = [], None, None
    for z in text[i:j if j > 0 else None].splitlines():
        z = z.strip()
        m = re.fullmatch(r"Act (\d+)", z)
        if m:
            act, current = int(m.group(1)), None
            continue
        if act is None or not z:
            continue
        if " — " in z:
            area, quest = (s.strip() for s in z.split(" — ", 1))
            current = {"act": act, "area": area, "quest": quest, "reward": []}
            out.append(current)
        elif current is not None:
            current["reward"].append(z)
    for q in out:
        q["reward"] = ", ".join(q["reward"])
    names = {q["quest"] for q in out}
    return [q for q in out if DOUBLE_IN_GUIDE.get(q["quest"]) not in names]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def merge_quests(existing: list[dict], guide: list[dict]) -> tuple[list[dict], bool]:
    """Keeps known quests (with their values for resistances, Spirit, Life) and adds the area;
    appends those that are missing from the guide. Order as in the guide. Returns (list, changed)."""
    out = [dict(q) for q in existing]
    changed = False
    rank = {}
    for n, g in enumerate(guide):
        hit = next((q for q in out if q.get("act") == g["act"] and g["quest"].lower() in q["name"].lower()), None)
        if hit is None:
            hit = {"id": _slug(g["quest"]), "act": g["act"], "name": f"{g['quest']} ({g['area']})",
                   "reward": g["reward"], "done": False, "from_guide": True}
            while any(q["id"] == hit["id"] for q in out):
                hit["id"] += "-2"
            out.append(hit)
            changed = True
        if hit.get("area") != g["area"]:
            hit["area"] = g["area"]
            changed = True
        rank[hit["id"]] = n
    in_order = sorted(out, key=lambda q: (q.get("act", 99), rank.get(q["id"], 999)))
    return in_order, changed or [q["id"] for q in in_order] != [q["id"] for q in existing]


# Ascendancy trials (poe2wiki “Ascendancy class”, “Trial of the Sekhemas”, “Trial of Chaos”): 4 stages with 2 points each.
# Stages 1 and 2 in the campaign (the first trial, then the other one), 3 and 4 in the endgame.
TRIALS = [
    {"id": "trial-1", "act": 2, "area": "Trial of the Sekhemas", "kind": "trial",
     "name": "Ascension 1: Trial of the Sekhemas (Balbala's Barya from the Traitor's Passage) or Trial of Chaos in Act 3",
     "reward": "2 ascendancy points"},
    {"id": "trial-2", "act": 3, "area": "The Temple of Chaos", "kind": "trial",
     "name": "Ascension 2: the other trial, e.g. Trial of Chaos (Chimeral Inscribed Ultimatum from Xyclucian in the Chimeral Wetlands)",
     "reward": "2 ascendancy points"},
    {"id": "trial-3", "act": 7, "area": None, "kind": "trial",
     "name": "Ascension 3: Trial of Chaos with 7 rooms (from level 55) or Trial of the Sekhemas from area level 60",
     "reward": "2 ascendancy points"},
    {"id": "trial-4", "act": 7, "area": None, "kind": "trial",
     "name": "Ascension 4: Trial of Chaos with 10 rooms (from level 65) or Trial of the Sekhemas from area level 75",
     "reward": "2 ascendancy points"},
]


def add_trials(quests: list[dict], asc_points: int) -> tuple[list[dict], bool]:
    """Adds the trials and marks them as done based on the allocated ascendancy points (never resets them)."""
    out = [dict(q) for q in quests]
    changed = False
    for i, a in enumerate(TRIALS, 1):
        q = next((x for x in out if x["id"] == a["id"]), None)
        if q is None:
            q = {**a, "done": False}
            out.append(q)
            changed = True
        if asc_points >= 2 * i and not q.get("done"):
            q["done"] = True
            changed = True
    if changed:
        out.sort(key=lambda q: q.get("act", 99))  # stable: the order within the act stays
    return out, changed


def area_act(area: str, quests: list[dict]) -> int | None:
    """Act of an area: a town or a quest area from the guide."""
    if area in TOWN_ACT:
        return TOWN_ACT[area]
    return next((q["act"] for q in quests if q.get("area") == area), None)


def regex_from_guide(text: str) -> list[str]:
    """Lines “Regex: …” from the guide (search for vendors)."""
    return [m.group(1).strip() for m in re.finditer(r"^Regex:\s*(.+)$", text, re.M)]


# --- Images for the quest rewards ---------------------------------------------------------------------
# (word in the name of the quest, quest item that gives the reward). Only reliable matches (poe2db “Quest”).
QUEST_IMAGES = [
    ("Beira", "Head of the Winter Wolf"), ("King in the Mists", "Gembloom Skull"), ("Candlemass", "Candlemass' Essence"),
    ("Medallion", "Kabala Clan Relic"), ("Venom Draught", "Venom Draught of Stone"), ("Blackjaw", "Burning Heart"),
    ("Ignagduk", "Gemrot Skull"), ("Great White One", "Kaom's Lesson"), ("Tawhoa", "Lightning Tattoo of Tawhoa"),
    ("Tasalio", "Cold Tattoo of Tasalio"), ("Ngamahu", "Fire Tattoo of Ngamahu"), ("Source of the Blight", "Gemcrust Skull"),
    ("Trial of the Sekhemas", "Balbala's Barya"), ("Trial of Chaos", "Chimeral Inscribed Ultimatum")]
BOOK = "Book of Specialisation"  # gives the passive points


def quest_images(quests: list[dict]) -> dict[str, str]:
    """Quest ID → name of the image. If a name mentions two trials, the one mentioned first counts."""
    out = {}
    for q in quests:
        hit = sorted((q["name"].find(w), b) for w, b in QUEST_IMAGES if w in q["name"])
        if hit:
            out[q["id"]] = hit[0][1]
        elif "Passive Skill Points" in (q.get("reward") or ""):
            out[q["id"]] = BOOK
    return out
