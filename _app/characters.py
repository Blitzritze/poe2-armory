# -*- coding: utf-8 -*-
"""Profiles: one folder per character next to _app (e.g. “Druid”). The list is in armory-profiles.json in the same
folder. A new profile gets the general parts of knowledge.md and patch-status.md of the previous profile
(mechanics, crafting rules, preferences), but no build: the setup takes care of that.
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import translation

TEMPLATES = Path(__file__).resolve().parent / "templates"
INDEX_NAME = "armory-profiles.json"
SETTINGS = "armory-settings.json"
RESERVED = {"_app", "_tools", "docs", "patchnotes", "archiv", "archive"}
# Until December 2026 the files had German names. Existing profiles are moved once at the start (umbenennen).
OLD_NAMES = {"ausruestung.txt": "gear.txt", "verlauf.md": "history.md", "ziele.json": "goals.json", "patch-stand.md": "patch-status.md",
             "patch-stand.json": "patch-status.json", "wissen.md": "knowledge.md", "lager.json": "stash.json",
             "passivbaum.json": "passive-tree.json", "aufbewahrt.json": "kept.json", "suchen.json": "search-strings.json", "Build.txt": "guide.txt",
             "tode.json": "deaths.json", "guide-ausruestung.json": "guide-gear.json", "ki-verlauf.md": "ai-history.md", "archiv": "archive", "bilder": "images",
             "archive/sicherung": "archive/backups", "archive/backups/taeglich": "archive/backups/daily", "archive/vor der App": "archive/before the app", "images/characterfenster.png": "images/character-panel.png",
             "charakter.json": "character.json"}  # last: as long as only the old file exists, the move is not finished


def _read_json(p: Path, standard):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return standard


def _write_json(p: Path, d) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def knowledge_template() -> Path:
    """General knowledge for new profiles in the selected language, otherwise in English."""
    p = TEMPLATES / f"knowledge.{translation.code()}.md"
    return p if p.exists() else TEMPLATES / f"knowledge.{translation.DEFAULT}.md"


def _move(old: Path, new: Path) -> bool:
    """Renames without ever overwriting anything. If a file is locked right now, it is copied and the old one stays."""
    if not old.exists() or new.exists():
        return False
    try:
        old.rename(new)
    except OSError:
        (shutil.copytree if old.is_dir() else shutil.copy2)(old, new)
    return True


def rename_settings(base: Path) -> None:
    _move(base / "armory-einstellungen.json", base / SETTINGS)
    _move(base / "armory-profile.json", base / INDEX_NAME)


def rename_files(folder: Path) -> int:
    """Moves a profile with the former German file names. First a copy of all files goes to archive/backups."""
    if not (folder / "charakter.json").exists() or (folder / "character.json").exists():
        return 0
    content = [p for p in folder.iterdir() if p.is_file()]
    n = sum(_move(folder / old, folder / new) for old, new in OLD_NAMES.items() if "/" in new or "." not in new)  # the folders first
    backup = folder / "archive" / "backups" / f"before-rename_{datetime.now():%Y-%m-%d_%H%M%S}"
    backup.mkdir(parents=True, exist_ok=True)
    for p in content:
        shutil.copy2(p, backup / p.name)
    return n + sum(_move(folder / old, folder / new) for old, new in OLD_NAMES.items() if "/" not in new and "." in new)


def index(base: Path) -> dict:
    return _read_json(base / INDEX_NAME, {"aktiv": None, "profile": []})


def write_index(base: Path, d: dict) -> None:
    _write_json(base / INDEX_NAME, d)


def set_up(base: Path, folder: str | None) -> Path:
    """At the start: load the list (old installation: take over the character folders), find the active profile."""
    rename_settings(base)
    for o in base.iterdir():
        if o.is_dir() and o.name not in RESERVED and (n := rename_files(o)):
            translation.report(f"Profil {o.name}: {n} Dateien und Ordner haben jetzt englische Namen, Sicherung in archive/backups.")
    d = index(base)
    known = {p["ordner"] for p in d["profile"]}
    if not d["profile"]:  # first use with profiles: take over existing character folders
        for o in sorted(base.iterdir()):
            if o.is_dir() and o.name not in RESERVED and (o / "character.json").exists():
                d["profile"].append({"ordner": o.name, "erstellt": _now()})
        known = {p["ordner"] for p in d["profile"]}
    if folder:
        p = Path(folder).resolve()
        if p.parent != base.resolve():
            raise SystemExit(translation.ls(f"--folder muss direkt in {base} liegen."))
        if p.name not in known:
            d["profile"].append({"ordner": p.name, "erstellt": _now()})
        d["aktiv"] = p.name
    if not d["profile"]:  # brand-new installation: an empty profile, the setup fills it
        new = create(base, translation.word("Neuer Charakter"), None)
        d["profile"].append({"ordner": new.name, "erstellt": _now()})
        d["aktiv"] = new.name
    if d.get("aktiv") not in {p["ordner"] for p in d["profile"]} or not (base / d["aktiv"]).is_dir():
        d["aktiv"] = next((p["ordner"] for p in d["profile"] if (base / p["ordner"]).is_dir()), None)
    if not d["aktiv"]:
        raise SystemExit(translation.ls("Kein Charakter-Ordner gefunden."))
    write_index(base, d)
    return base / d["aktiv"]


def profiles(base: Path) -> list[dict]:
    d = index(base)
    out = []
    for p in d["profile"]:
        o = base / p["ordner"]
        if not o.is_dir():
            continue
        c = _read_json(o / "character.json", {})
        out.append({"ordner": p["ordner"], "name": c.get("name") or p["ordner"], "klasse": c.get("klasse", ""),
                    "level": c.get("level"), "aktiv": p["ordner"] == d.get("aktiv")})
    return out


def folder_for_name(base: Path, name: str) -> str:
    raw = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().rstrip(".") or "Charakter"
    candidate, n = raw, 2
    while candidate.lower() in {g.lower() for g in RESERVED} or (base / candidate).exists():
        candidate, n = f"{raw} {n}", n + 1
    return candidate


def knowledge_general(text: str) -> str:
    """knowledge.md without the build sections and without sentences that only belong to the old build."""
    parts = re.split(r"(?m)^(?=## )", text)
    header = "".join(re.split(r"(?m)^(?=## )", knowledge_template().read_text(encoding="utf-8"))[:2])  # heading and empty build section
    general = [t for t in parts[1:] if not re.match(r"## Build\b", t)]
    body = "".join(general)
    for old, new in [(r"\s*\(für diesen Build nutzlos\)", ""), (r"Raxx' Händler-Regex steht in Build\.txt\.", "Händler-Regex aus dem Guide stehen in den Such-Strings."),
                     (r"Entscheidet manchmal anders als empfohlen \(z\. B\. [^)]*\), das ist in Ordnung\.", "Entscheidet manchmal anders als empfohlen, das ist in Ordnung."),
                     (r"Weiße Items und Angriffswaffen nur kurz abhandeln\.", "Weiße Items und für den Build unpassende Items nur kurz abhandeln.")]:
        body = re.sub(old, new, body)
    return header + body.strip() + "\n"


def set_knowledge_build(text: str, section: str) -> str:
    """Replaces all build sections with the new one (before the first other section)."""
    parts = re.split(r"(?m)^(?=## )", text)
    header, rest = parts[0], [t for t in parts[1:] if not re.match(r"## Build\b", t)]
    return header.rstrip() + "\n\n" + section.strip() + "\n\n" + "".join(rest).strip() + "\n"


def patch_general(text: str) -> str:
    """patch-status.md without the section for the old build."""
    parts = re.split(r"(?m)^(?=## )", text)
    if not parts[0].strip():
        return ""
    rest = [t for t in parts[1:] if not t.startswith(tuple(f"## {x}" for x in translation.in_all_languages("Für den Build")))]
    header = "\n".join(z for z in parts[0].splitlines() if not re.search(r"Raxx|Guide|für den Build", z))
    w = translation.word
    return (header.rstrip() + f"\n\n## {w('Für den Build')}\n- {w('Noch nicht für diesen Build ausgewertet; die nächste Patch-Auswertung ergänzt das.')}\n\n"
            + "".join(rest).strip() + "\n")


def create(base: Path, name: str, source: Path | None) -> Path:
    """Creates a new character folder. quelle = previous profile (for general knowledge and patch status)."""
    target = base / folder_for_name(base, name)
    target.mkdir(parents=True)
    knowledge = (source / "knowledge.md") if source else None
    if knowledge and knowledge.exists():
        (target / "knowledge.md").write_text(knowledge_general(knowledge.read_text(encoding="utf-8")), encoding="utf-8")
    else:
        shutil.copy2(knowledge_template(), target / "knowledge.md")
    if source and (source / "patch-status.md").exists():
        (target / "patch-status.md").write_text(patch_general((source / "patch-status.md").read_text(encoding="utf-8")), encoding="utf-8")
        if (source / "patch-status.json").exists():
            shutil.copy2(source / "patch-status.json", target / "patch-status.json")
    quests = _read_json(TEMPLATES / "quests.json", [])
    penalty = _read_json(source / "character.json", {}) if source else {}
    char = {"name": "", "klasse": "", "level": 1, "akt": 1, "basis_attribute": {},
            "sonstige_resi": {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}, "relevante_waffen": [],
            "charm_slots_extra": 0, "resi_malus": penalty.get("resi_malus") or {"1": 0, "2": -10, "3": -20, "4": -30, "5": -40, "6": -50, "7": -60},
            "resi_malus_bestaetigt": penalty.get("resi_malus_bestaetigt") or [], "quests": quests,
            "modus": {"handel": True, "hardcore": False}, "einrichtung": {"start": _now()}}
    _write_json(target / "character.json", char)
    w = translation.word
    (target / "history.md").write_text(f"# {w('Verlauf')}\n\n{w('Diese Datei schreibt die App (neueste Einträge oben).')}\n\n"
                                       f"- {datetime.now():%Y-%m-%d %H:%M} (App) {w('Charakter angelegt.')}\n", encoding="utf-8")
    return target


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
