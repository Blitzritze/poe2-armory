# -*- coding: utf-8 -*-
"""Campaign: quest rewards per area from the copied guide (guide.txt), act from the town,
search strings from the guide."""
from __future__ import annotations

import re

# Town → act (towns according to poe2wiki; the Ziggurat Refuge is the epilogue = endgame)
STADT_AKT = {"Clearfell Encampment": 1, "The Ardura Caravan": 2, "Ziggurat Encampment": 3, "Kingsmarch": 4,
             "The Hideaway": 5, "All That Remains": 6, "The Ziggurat Refuge": 7}


# Guides list some quests twice, under the boss and under the name of the quest: {surplus name: stays as}
DOPPELT_IM_GUIDE = {"Tribal Medicine": "Great White One"}


def quests_aus_guide(text: str) -> list[dict]:
    """Section “Quest Rewards” of the guide: lines “area — quest”, followed by the reward(s)."""
    i = text.find("Quest Rewards")
    if i < 0:
        return []
    j = text.find("How it Plays", i)
    out, akt, aktuell = [], None, None
    for z in text[i:j if j > 0 else None].splitlines():
        z = z.strip()
        m = re.fullmatch(r"Act (\d+)", z)
        if m:
            akt, aktuell = int(m.group(1)), None
            continue
        if akt is None or not z:
            continue
        if " — " in z:
            gebiet, quest = (s.strip() for s in z.split(" — ", 1))
            aktuell = {"akt": akt, "gebiet": gebiet, "quest": quest, "belohnung": []}
            out.append(aktuell)
        elif aktuell is not None:
            aktuell["belohnung"].append(z)
    for q in out:
        q["belohnung"] = ", ".join(q["belohnung"])
    namen = {q["quest"] for q in out}
    return [q for q in out if DOPPELT_IM_GUIDE.get(q["quest"]) not in namen]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def quests_zusammenfuehren(vorhanden: list[dict], guide: list[dict]) -> tuple[list[dict], bool]:
    """Keeps known quests (with their values for resistances, Spirit, Life) and adds the area;
    appends those that are missing from the guide. Order as in the guide. Returns (list, changed)."""
    out = [dict(q) for q in vorhanden]
    geaendert = False
    rang = {}
    for n, g in enumerate(guide):
        treffer = next((q for q in out if q.get("akt") == g["akt"] and g["quest"].lower() in q["name"].lower()), None)
        if treffer is None:
            treffer = {"id": _slug(g["quest"]), "akt": g["akt"], "name": f"{g['quest']} ({g['gebiet']})",
                       "belohnung": g["belohnung"], "erledigt": False, "aus_guide": True}
            while any(q["id"] == treffer["id"] for q in out):
                treffer["id"] += "-2"
            out.append(treffer)
            geaendert = True
        if treffer.get("gebiet") != g["gebiet"]:
            treffer["gebiet"] = g["gebiet"]
            geaendert = True
        rang[treffer["id"]] = n
    sortiert = sorted(out, key=lambda q: (q.get("akt", 99), rang.get(q["id"], 999)))
    return sortiert, geaendert or [q["id"] for q in sortiert] != [q["id"] for q in vorhanden]


# Ascendancy trials (poe2wiki “Ascendancy class”, “Trial of the Sekhemas”, “Trial of Chaos”): 4 stages with 2 points each.
# Stages 1 and 2 in the campaign (the first trial, then the other one), 3 and 4 in the endgame.
AUFSTIEG = [
    {"id": "aufstieg-1", "akt": 2, "gebiet": "Trial of the Sekhemas", "art": "aufstieg",
     "name": "Aufstieg 1: Trial of the Sekhemas (Balbala's Barya aus dem Traitor's Passage) oder Trial of Chaos in Akt 3",
     "belohnung": "2 Aszendenz-Punkte"},
    {"id": "aufstieg-2", "akt": 3, "gebiet": "The Temple of Chaos", "art": "aufstieg",
     "name": "Aufstieg 2: die andere Prüfung, z. B. Trial of Chaos (Chimeral Inscribed Ultimatum von Xyclucian in den Chimeral Wetlands)",
     "belohnung": "2 Aszendenz-Punkte"},
    {"id": "aufstieg-3", "akt": 7, "gebiet": None, "art": "aufstieg",
     "name": "Aufstieg 3: Trial of Chaos mit 7 Räumen (ab Level 55) oder Trial of the Sekhemas ab Gebietsstufe 60",
     "belohnung": "2 Aszendenz-Punkte"},
    {"id": "aufstieg-4", "akt": 7, "gebiet": None, "art": "aufstieg",
     "name": "Aufstieg 4: Trial of Chaos mit 10 Räumen (ab Level 65) oder Trial of the Sekhemas ab Gebietsstufe 75",
     "belohnung": "2 Aszendenz-Punkte"},
]


def aufstieg_ergaenzen(quests: list[dict], asz_punkte: int) -> tuple[list[dict], bool]:
    """Adds the trials and marks them as done based on the allocated ascendancy points (never resets them)."""
    out = [dict(q) for q in quests]
    geaendert = False
    for i, a in enumerate(AUFSTIEG, 1):
        q = next((x for x in out if x["id"] == a["id"]), None)
        if q is None:
            q = {**a, "erledigt": False}
            out.append(q)
            geaendert = True
        if asz_punkte >= 2 * i and not q.get("erledigt"):
            q["erledigt"] = True
            geaendert = True
    if geaendert:
        out.sort(key=lambda q: q.get("akt", 99))  # stable: the order within the act stays
    return out, geaendert


def gebiet_akt(gebiet: str, quests: list[dict]) -> int | None:
    """Act of an area: a town or a quest area from the guide."""
    if gebiet in STADT_AKT:
        return STADT_AKT[gebiet]
    return next((q["akt"] for q in quests if q.get("gebiet") == gebiet), None)


def regex_aus_guide(text: str) -> list[str]:
    """Lines “Regex: …” from the guide (search for vendors)."""
    return [m.group(1).strip() for m in re.finditer(r"^Regex:\s*(.+)$", text, re.M)]


# --- Images for the quest rewards ---------------------------------------------------------------------
# (word in the name of the quest, quest item that gives the reward). Only reliable matches (poe2db “Quest”).
QUEST_BILDER = [
    ("Beira", "Head of the Winter Wolf"), ("King in the Mists", "Gembloom Skull"), ("Candlemass", "Candlemass' Essence"),
    ("Medallion", "Kabala Clan Relic"), ("Venom Draught", "Venom Draught of Stone"), ("Blackjaw", "Burning Heart"),
    ("Ignagduk", "Gemrot Skull"), ("Great White One", "Kaom's Lesson"), ("Tawhoa", "Lightning Tattoo of Tawhoa"),
    ("Tasalio", "Cold Tattoo of Tasalio"), ("Ngamahu", "Fire Tattoo of Ngamahu"), ("Source of the Blight", "Gemcrust Skull"),
    ("Trial of the Sekhemas", "Balbala's Barya"), ("Trial of Chaos", "Chimeral Inscribed Ultimatum")]
BUCH = "Book of Specialisation"  # gives the passive points


def quest_bilder(quests: list[dict]) -> dict[str, str]:
    """Quest ID → name of the image. If a name mentions two trials, the one mentioned first counts."""
    out = {}
    for q in quests:
        treffer = sorted((q["name"].find(w), b) for w, b in QUEST_BILDER if w in q["name"])
        if treffer:
            out[q["id"]] = treffer[0][1]
        elif "Passive Skill Points" in (q.get("belohnung") or ""):
            out[q["id"]] = BUCH
    return out
