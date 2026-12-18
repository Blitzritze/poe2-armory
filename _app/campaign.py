# -*- coding: utf-8 -*-
"""Kampagne: Quest-Belohnungen pro Gebiet aus dem kopierten Guide (Build.txt), Akt aus der Stadt,
Such-Strings aus dem Guide."""
from __future__ import annotations

import re

# Stadt → Akt (Städte laut poe2wiki; die Ziggurat Refuge ist der Epilog = Endgame)
STADT_AKT = {"Clearfell Encampment": 1, "The Ardura Caravan": 2, "Ziggurat Encampment": 3, "Kingsmarch": 4,
             "The Hideaway": 5, "All That Remains": 6, "The Ziggurat Refuge": 7}


# Guides führen manche Quest zweimal, unter dem Boss und unter dem Questnamen: {überzähliger Name: bleibt stehen als}
DOPPELT_IM_GUIDE = {"Tribal Medicine": "Great White One"}


def quests_aus_guide(text: str) -> list[dict]:
    """Abschnitt „Quest Rewards“ des Guides: Zeilen „Gebiet — Quest“, darunter die Belohnung(en)."""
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
    """Bekannte Quests behalten (mit ihren Rechenwerten für Resis, Spirit, Leben), um das Gebiet ergänzen;
    fehlende aus dem Guide anhängen. Reihenfolge wie im Guide. Gibt (Liste, geändert) zurück."""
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


# Aufstiegsprüfungen (poe2wiki „Ascendancy class“, „Trial of the Sekhemas“, „Trial of Chaos“): 4 Stufen à 2 Punkte.
# Stufe 1 und 2 in der Kampagne (die erste Prüfung, dann die andere), 3 und 4 im Endgame.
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
    """Prüfungen ergänzen und anhand der verteilten Aszendenz-Punkte als erledigt markieren (nie zurücksetzen)."""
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
        out.sort(key=lambda q: q.get("akt", 99))  # stabil: Reihenfolge innerhalb des Akts bleibt
    return out, geaendert


def gebiet_akt(gebiet: str, quests: list[dict]) -> int | None:
    """Akt eines Gebiets: Stadt oder Quest-Gebiet aus dem Guide."""
    if gebiet in STADT_AKT:
        return STADT_AKT[gebiet]
    return next((q["akt"] for q in quests if q.get("gebiet") == gebiet), None)


def regex_aus_guide(text: str) -> list[str]:
    """Zeilen „Regex: …“ aus dem Guide (Händler-Suche)."""
    return [m.group(1).strip() for m in re.finditer(r"^Regex:\s*(.+)$", text, re.M)]


# --- Bilder zu den Quest-Belohnungen ------------------------------------------------------------------
# (Wort im Quest-Namen, Quest-Item, das die Belohnung bringt). Nur gesicherte Zuordnungen (poe2db „Quest“).
QUEST_BILDER = [
    ("Beira", "Head of the Winter Wolf"), ("King in the Mists", "Gembloom Skull"), ("Candlemass", "Candlemass' Essence"),
    ("Medallion", "Kabala Clan Relic"), ("Venom Draught", "Venom Draught of Stone"), ("Blackjaw", "Burning Heart"),
    ("Ignagduk", "Gemrot Skull"), ("Great White One", "Kaom's Lesson"), ("Tawhoa", "Lightning Tattoo of Tawhoa"),
    ("Tasalio", "Cold Tattoo of Tasalio"), ("Ngamahu", "Fire Tattoo of Ngamahu"), ("Source of the Blight", "Gemcrust Skull"),
    ("Trial of the Sekhemas", "Balbala's Barya"), ("Trial of Chaos", "Chimeral Inscribed Ultimatum")]
BUCH = "Book of Specialisation"  # bringt die Passivpunkte


def quest_bilder(quests: list[dict]) -> dict[str, str]:
    """Quest-ID → Name des Bildes. Nennt ein Name zwei Prüfungen, zählt die zuerst genannte."""
    out = {}
    for q in quests:
        treffer = sorted((q["name"].find(w), b) for w, b in QUEST_BILDER if w in q["name"])
        if treffer:
            out[q["id"]] = treffer[0][1]
        elif "Passive Skill Points" in (q.get("belohnung") or ""):
            out[q["id"]] = BUCH
    return out
