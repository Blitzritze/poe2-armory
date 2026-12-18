# -*- coding: utf-8 -*-
"""Endgame: Waystone-Check (gefährliche Map-Mods für diesen Build) und Map-Tracker (aus dem Spiel-Log).

Die Regeln sind eine Einschätzung der App. Regeln mit Schwerpunkten gelten nur, wenn der Build des Profils diese
Schwerpunkte hat (aus der Einrichtung, z. B. „crit“). Claude bewertet genauer.
"""
from __future__ import annotations

import re
from datetime import datetime

# (Muster, Stufe, Grund[, Schwerpunkte]). Stufe: rot = gefährlich für diesen Build, gelb = aufpassen
# Nach den echten Waystone-Mods von 1.0 (poe2db); die regelmäßige Prüfung meldet, wenn eine Regel auf keinen Mod mehr passt.
WAYSTONE_REGELN = [
    (r"less Recovery Rate of Life and Energy Shield|reduced Recovery Rate|cannot Regenerate|cannot Recharge",
     "rot", "weniger Erholung von Leben/ES"),
    (r"maximum Player Resistances|maximum .*Resistances?", "rot", "niedrigere maximale Resistenzen"),
    (r"Cursed with (Elemental Weakness|Vulnerability|Despair)", "rot", "Fluch auf dir (Resis/Verteidigung sinken)"),
    (r"reduced Extra Damage from Critical Hits", "rot",
     "Gegner nehmen weniger Crit-Schaden (dein Build setzt auf Crits)", {"crit"}),
    (r"increased Ailment Threshold", "rot", "Gegner schwerer mit Ailments zu treffen (dein Build braucht sie)", {"ailments", "dot"}),
    (r"Monsters are Armoured", "rot", "Gegner reduzieren physischen Schaden (dein Hauptschaden)", {"physisch"}),
    (r"Damage as Extra", "gelb", "Gegner machen zusätzlichen Elementar-/Chaos-Schaden"),
    (r"increased Monster Damage", "gelb", "Gegner machen mehr Schaden"),
    (r"increased Attack, Cast and Movement Speed|Monsters have .*(Attack|Cast|Movement) Speed", "gelb", "Gegner sind schneller"),
    (r"Monsters have .*(Critical Hit Chance|Critical Damage Bonus)", "gelb", "Gegner critten öfter/härter"),
    (r"Monster Damage Penetrates", "gelb", "Gegner durchdringen deine Resistenzen"),
    (r"Monster Elemental Resistances", "gelb", "Gegner haben mehr Resistenzen", {"feuer", "kaelte", "blitz"}),
    (r"patches of .*Ground", "gelb", "schädlicher Boden"),
    (r"additional Projectiles", "gelb", "zusätzliche Projektile"),
    (r"less effect of Curses on Monsters", "gelb", "Flüche wirken schwächer auf Gegner", {"flueche"}),
    (r"Cursed with", "gelb", "Fluch auf dir (langsamer oder weniger Schaden)"),
    (r"more Monster Life|maximum Life as Extra", "gelb", "Gegner haben mehr Leben/ES"),
    (r"Elemental Ailment Application|chance to (Poison|inflict Bleeding) on Hit", "gelb", "Gegner verursachen leichter Ailments"),
    (r"reduced Flask Charges", "gelb", "Flasks laden langsamer"),
]
WAYSTONE_BONI = ("Item Quantity", "Item Rarity", "Monster Pack Size", "Rare Monsters", "Magic Monsters",
                 "Waystone Drop Chance", "Revives Available", "Waystone Tier")


def regeln(schwerpunkte: list[str] | None = None) -> list[tuple]:
    """Regeln, die für diesen Build gelten. Ohne Schwerpunkte (Build noch nicht eingerichtet) gelten alle."""
    sp = set(schwerpunkte or [])
    return [r for r in WAYSTONE_REGELN if len(r) < 4 or not sp or sp & r[3]]


def ist_waystone(item: dict | None) -> bool:
    return bool(item) and "Waystone" in (item.get("klasse") or "")


def waystone_check(item: dict, schwerpunkte: list[str] | None = None) -> dict:
    """Tier, Boni und alle Zeilen mit Einschätzung. Liest den ganzen Text, damit es mit Strg+C und Strg+Alt+C klappt."""
    text = (item.get("text") or "").replace("\r\n", "\n")
    tier = None
    m = re.search(r"Waystone Tier:\s*(\d+)|\(Tier (\d+)\)", text)
    if m:
        tier = int(m.group(1) or m.group(2))
    boni, mods = {}, []
    zeilen = text.split("\n")
    for z in zeilen:
        z = re.sub(r"\s*\((augmented|implicit|rune|desecrated|fractured|crafted|enchant)\)$", "", z.strip())
        if not z or z.startswith(("Item Class", "Rarity", "--------", "{", "Item Level", "Requires", "Waystone (")):
            continue
        b = re.match(r"^(" + "|".join(WAYSTONE_BONI) + r"):\s*(.+)$", z)
        if b:
            boni[b.group(1)] = b.group(2)
            continue
        if (not re.search(r"\d|Monsters|Players|Area|Map", z) or z in (item.get("name"), item.get("basis"))
                or z.endswith(".") or z in ("Corrupted", "Unidentified")):
            continue
        stufe, grund = None, None
        for r in regeln(schwerpunkte):
            if re.search(r[0], z, re.I):
                stufe, grund = r[1], r[2]
                break
        mods.append({"text": z, "stufe": stufe, "grund": grund})
    rot = sum(1 for x in mods if x["stufe"] == "rot")
    gelb = sum(1 for x in mods if x["stufe"] == "gelb")
    urteil = "gefährlich" if rot else "vorsicht" if gelb >= 2 else "ok"
    return {"tier": tier, "boni": boni, "mods": mods, "rot": rot, "gelb": gelb, "urteil": urteil}


def waystone_kurz(w: dict) -> str:
    """Einzeiler für die Einblendung über dem Spiel."""
    gruende = list(dict.fromkeys(x["grund"] for x in w["mods"] if x["stufe"] == "rot"))
    if gruende:
        return f"{w['rot']} gefährlich: " + " · ".join(gruende)
    if w["gelb"]:
        return f"{w['gelb']}× aufpassen: " + " · ".join(dict.fromkeys(x["grund"] for x in w["mods"] if x["stufe"] == "gelb"))
    return "Keine gefährlichen Mods für deinen Build erkannt."


# --- Map-Tracker -----------------------------------------------------------------------------------

def ist_map(area_id: str) -> bool:
    """Map-Gebiete haben im Log Kennungen wie „MapBurialBog“ (Kampagne: „G3_6_1“, Versteck: „Hideout…“)."""
    return bool(re.match(r"^Map[A-Z_]", area_id or ""))


def neue_map(d: dict, area_id: str, stufe: int, zeit: str, seed: str = "") -> dict:
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", area_id[3:]).replace("_", " ").strip()
    lauf = {"id": area_id, "seed": seed, "name": name, "stufe": stufe, "start": zeit, "ende": zeit, "sekunden": 0,
            "tode": 0, "items": []}
    d.setdefault("laeufe", []).append(lauf)
    d["laeufe"] = d["laeufe"][-500:]
    d["aktiv"] = True
    d["drin_seit"] = zeit
    return lauf


def _sek(a: str, b: str) -> int:
    f = "%Y-%m-%d %H:%M:%S"
    try:
        return max(0, int((datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds()))
    except ValueError:
        return 0


def verlassen(d: dict, zeit: str) -> None:
    """Map verlassen (Versteck, Stadt, andere Map): Zeit in der Map gutschreiben."""
    if d.get("drin_seit") and d.get("laeufe"):
        lauf = d["laeufe"][-1]
        lauf["sekunden"] += min(_sek(d["drin_seit"], zeit), 3 * 3600)
        lauf["ende"] = zeit
    d["drin_seit"] = None


def betreten(d: dict, zeit: str) -> None:
    """Zurück in die laufende Map (z. B. Portal aus dem Versteck)."""
    if d.get("laeufe") and d.get("aktiv") and not d.get("drin_seit"):
        d["drin_seit"] = zeit


def ist_laufende(d: dict, area_id: str, seed: str) -> bool:
    """Gleiche Map mit gleichem Seed = dieselbe Instanz (Rückkehr per Portal), kein neuer Lauf."""
    l = d.get("laeufe") or []
    return bool(l) and d.get("aktiv") and l[-1]["id"] == area_id and l[-1].get("seed") == seed


def statistik(d: dict, heute: str) -> dict:
    l = [x for x in d.get("laeufe", []) if x["start"].startswith(heute)]
    n = len(l)
    fertig = [x["sekunden"] for x in l if x["sekunden"] > 0 and not (d.get("drin_seit") and x is d["laeufe"][-1])]
    return {"heute": n, "schnitt_s": int(sum(fertig) / len(fertig)) if fertig else 0,
            "tode": sum(x["tode"] for x in l), "items": sum(len(x["items"]) for x in l),
            "gesamt": len(d.get("laeufe", []))}
