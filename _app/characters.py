# -*- coding: utf-8 -*-
"""Profile: ein Ordner pro Charakter neben _app (z. B. „Druid“). Die Liste steht in armory-profiles.json im selben
Ordner. Ein neues Profil bekommt die allgemeinen Teile von knowledge.md und patch-status.md des bisherigen Profils
(Mechanik, Crafting-Regeln, Vorlieben), aber keinen Build: den richtet die Einrichtung ein.
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import translation

VORLAGE = Path(__file__).resolve().parent / "templates"
INDEX_NAME = "armory-profiles.json"
EINSTELLUNGEN = "armory-settings.json"
GESPERRT = {"_app", "_tools", "docs", "patchnotes", "archiv", "archive"}
# Bis Dezember 2026 hießen die Dateien deutsch. Vorhandene Profile ziehen beim Start einmal um (umbenennen).
ALTE_NAMEN = {"ausruestung.txt": "gear.txt", "verlauf.md": "history.md", "ziele.json": "goals.json", "patch-stand.md": "patch-status.md",
              "patch-stand.json": "patch-status.json", "wissen.md": "knowledge.md", "lager.json": "stash.json",
              "passivbaum.json": "passive-tree.json", "aufbewahrt.json": "kept.json", "suchen.json": "search-strings.json", "Build.txt": "guide.txt",
              "tode.json": "deaths.json", "guide-ausruestung.json": "guide-gear.json", "ki-verlauf.md": "ai-history.md", "archiv": "archive", "bilder": "images",
              "archive/sicherung": "archive/backups", "archive/backups/taeglich": "archive/backups/daily", "archive/vor der App": "archive/before the app", "images/characterfenster.png": "images/character-panel.png",
              "charakter.json": "character.json"}  # zuletzt: Solange es nur die alte Datei gibt, ist der Umzug nicht fertig


def _lies_json(p: Path, standard):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return standard


def _schreib_json(p: Path, d) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def wissen_vorlage() -> Path:
    """Allgemeines Wissen für neue Profile in der eingestellten Sprache, sonst Englisch."""
    p = VORLAGE / f"knowledge.{translation.code()}.md"
    return p if p.exists() else VORLAGE / f"knowledge.{translation.STANDARD}.md"


def _umziehen(alt: Path, neu: Path) -> bool:
    """Umbenennen, ohne je etwas zu überschreiben. Ist eine Datei gerade gesperrt, wird sie kopiert und die alte bleibt liegen."""
    if not alt.exists() or neu.exists():
        return False
    try:
        alt.rename(neu)
    except OSError:
        (shutil.copytree if alt.is_dir() else shutil.copy2)(alt, neu)
    return True


def einstellungen_umbenennen(basis: Path) -> None:
    _umziehen(basis / "armory-einstellungen.json", basis / EINSTELLUNGEN)
    _umziehen(basis / "armory-profile.json", basis / INDEX_NAME)


def umbenennen(ordner: Path) -> int:
    """Profil mit den früheren deutschen Dateinamen umstellen. Vorher kommt eine Kopie aller Dateien nach archive/backups."""
    if not (ordner / "charakter.json").exists() or (ordner / "character.json").exists():
        return 0
    inhalt = [p for p in ordner.iterdir() if p.is_file()]
    n = sum(_umziehen(ordner / alt, ordner / neu) for alt, neu in ALTE_NAMEN.items() if "/" in neu or "." not in neu)  # erst die Ordner
    sicherung = ordner / "archive" / "backups" / f"before-rename_{datetime.now():%Y-%m-%d_%H%M%S}"
    sicherung.mkdir(parents=True, exist_ok=True)
    for p in inhalt:
        shutil.copy2(p, sicherung / p.name)
    return n + sum(_umziehen(ordner / alt, ordner / neu) for alt, neu in ALTE_NAMEN.items() if "/" not in neu and "." in neu)


def index(basis: Path) -> dict:
    return _lies_json(basis / INDEX_NAME, {"aktiv": None, "profile": []})


def index_schreiben(basis: Path, d: dict) -> None:
    _schreib_json(basis / INDEX_NAME, d)


def einrichten(basis: Path, ordner: str | None) -> Path:
    """Beim Start: Liste laden (alte Installation: Charakter-Ordner übernehmen), aktives Profil bestimmen."""
    einstellungen_umbenennen(basis)
    for o in basis.iterdir():
        if o.is_dir() and o.name not in GESPERRT and (n := umbenennen(o)):
            translation.melden(f"Profil {o.name}: {n} Dateien und Ordner haben jetzt englische Namen, Sicherung in archive/backups.")
    d = index(basis)
    bekannt = {p["ordner"] for p in d["profile"]}
    if not d["profile"]:  # erste Nutzung mit Profilen: vorhandene Charakter-Ordner übernehmen
        for o in sorted(basis.iterdir()):
            if o.is_dir() and o.name not in GESPERRT and (o / "character.json").exists():
                d["profile"].append({"ordner": o.name, "erstellt": _jetzt()})
        bekannt = {p["ordner"] for p in d["profile"]}
    if ordner:
        p = Path(ordner).resolve()
        if p.parent != basis.resolve():
            raise SystemExit(translation.ls(f"--folder muss direkt in {basis} liegen."))
        if p.name not in bekannt:
            d["profile"].append({"ordner": p.name, "erstellt": _jetzt()})
        d["aktiv"] = p.name
    if not d["profile"]:  # ganz neue Installation: leeres Profil, die Einrichtung füllt es
        neu = anlegen(basis, translation.wort("Neuer Charakter"), None)
        d["profile"].append({"ordner": neu.name, "erstellt": _jetzt()})
        d["aktiv"] = neu.name
    if d.get("aktiv") not in {p["ordner"] for p in d["profile"]} or not (basis / d["aktiv"]).is_dir():
        d["aktiv"] = next((p["ordner"] for p in d["profile"] if (basis / p["ordner"]).is_dir()), None)
    if not d["aktiv"]:
        raise SystemExit(translation.ls("Kein Charakter-Ordner gefunden."))
    index_schreiben(basis, d)
    return basis / d["aktiv"]


def liste(basis: Path) -> list[dict]:
    d = index(basis)
    out = []
    for p in d["profile"]:
        o = basis / p["ordner"]
        if not o.is_dir():
            continue
        c = _lies_json(o / "character.json", {})
        out.append({"ordner": p["ordner"], "name": c.get("name") or p["ordner"], "klasse": c.get("klasse", ""),
                    "level": c.get("level"), "aktiv": p["ordner"] == d.get("aktiv")})
    return out


def ordner_fuer_name(basis: Path, name: str) -> str:
    roh = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().rstrip(".") or "Charakter"
    kandidat, n = roh, 2
    while kandidat.lower() in {g.lower() for g in GESPERRT} or (basis / kandidat).exists():
        kandidat, n = f"{roh} {n}", n + 1
    return kandidat


def wissen_allgemein(text: str) -> str:
    """knowledge.md ohne Build-Abschnitte und ohne Sätze, die nur zum alten Build gehören."""
    teile = re.split(r"(?m)^(?=## )", text)
    kopf = "".join(re.split(r"(?m)^(?=## )", wissen_vorlage().read_text(encoding="utf-8"))[:2])  # Überschrift und leerer Build-Abschnitt
    allgemein = [t for t in teile[1:] if not re.match(r"## Build\b", t)]
    rumpf = "".join(allgemein)
    for alt, neu in [(r"\s*\(für diesen Build nutzlos\)", ""), (r"Raxx' Händler-Regex steht in Build\.txt\.", "Händler-Regex aus dem Guide stehen in den Such-Strings."),
                     (r"Entscheidet manchmal anders als empfohlen \(z\. B\. [^)]*\), das ist in Ordnung\.", "Entscheidet manchmal anders als empfohlen, das ist in Ordnung."),
                     (r"Weiße Items und Angriffswaffen nur kurz abhandeln\.", "Weiße Items und für den Build unpassende Items nur kurz abhandeln.")]:
        rumpf = re.sub(alt, neu, rumpf)
    return kopf + rumpf.strip() + "\n"


def wissen_build_setzen(text: str, abschnitt: str) -> str:
    """Ersetzt alle Build-Abschnitte durch den neuen (vor dem ersten anderen Abschnitt)."""
    teile = re.split(r"(?m)^(?=## )", text)
    kopf, rest = teile[0], [t for t in teile[1:] if not re.match(r"## Build\b", t)]
    return kopf.rstrip() + "\n\n" + abschnitt.strip() + "\n\n" + "".join(rest).strip() + "\n"


def patch_allgemein(text: str) -> str:
    """patch-status.md ohne den Abschnitt für den alten Build."""
    teile = re.split(r"(?m)^(?=## )", text)
    if not teile[0].strip():
        return ""
    rest = [t for t in teile[1:] if not t.startswith(tuple(f"## {x}" for x in translation.in_allen_sprachen("Für den Build")))]
    kopf = "\n".join(z for z in teile[0].splitlines() if not re.search(r"Raxx|Guide|für den Build", z))
    w = translation.wort
    return (kopf.rstrip() + f"\n\n## {w('Für den Build')}\n- {w('Noch nicht für diesen Build ausgewertet; die nächste Patch-Auswertung ergänzt das.')}\n\n"
            + "".join(rest).strip() + "\n")


def anlegen(basis: Path, name: str, quelle: Path | None) -> Path:
    """Neuen Charakter-Ordner anlegen. quelle = bisheriges Profil (für allgemeines Wissen und Patch-Stand)."""
    ziel = basis / ordner_fuer_name(basis, name)
    ziel.mkdir(parents=True)
    wissen = (quelle / "knowledge.md") if quelle else None
    if wissen and wissen.exists():
        (ziel / "knowledge.md").write_text(wissen_allgemein(wissen.read_text(encoding="utf-8")), encoding="utf-8")
    else:
        shutil.copy2(wissen_vorlage(), ziel / "knowledge.md")
    if quelle and (quelle / "patch-status.md").exists():
        (ziel / "patch-status.md").write_text(patch_allgemein((quelle / "patch-status.md").read_text(encoding="utf-8")), encoding="utf-8")
        if (quelle / "patch-status.json").exists():
            shutil.copy2(quelle / "patch-status.json", ziel / "patch-status.json")
    quests = _lies_json(VORLAGE / "quests.json", [])
    malus = _lies_json(quelle / "character.json", {}) if quelle else {}
    char = {"name": "", "klasse": "", "level": 1, "akt": 1, "basis_attribute": {},
            "sonstige_resi": {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}, "relevante_waffen": [],
            "charm_slots_extra": 0, "resi_malus": malus.get("resi_malus") or {"1": 0, "2": -10, "3": -20, "4": -30, "5": -40, "6": -50, "7": -60},
            "resi_malus_bestaetigt": malus.get("resi_malus_bestaetigt") or [], "quests": quests,
            "modus": {"handel": True, "hardcore": False}, "einrichtung": {"start": _jetzt()}}
    _schreib_json(ziel / "character.json", char)
    w = translation.wort
    (ziel / "history.md").write_text(f"# {w('Verlauf')}\n\n{w('Diese Datei schreibt die App (neueste Einträge oben).')}\n\n"
                                     f"- {datetime.now():%Y-%m-%d %H:%M} (App) {w('Charakter angelegt.')}\n", encoding="utf-8")
    return ziel


def _jetzt() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
