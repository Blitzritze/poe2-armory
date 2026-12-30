# -*- coding: utf-8 -*-
"""Profiles: one folder per character next to _app (e.g. “Druid”). The list is in armory-profiles.json in the same
folder. A new profile gets the general parts of knowledge.md and patch-status.md of the previous profile
(mechanics, crafting rules, preferences), but no build: the setup takes care of that.
"""
from __future__ import annotations

import ctypes
import functools
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

import translation

TEMPLATES = Path(__file__).resolve().parent / "templates"
INDEX_NAME = "armory-profiles.json"
SETTINGS = "armory-settings.json"
RESERVED = {"_app", "_tools", "docs", "patchnotes", "archiv", "archive"}
DEVICES = re.compile(r"(?:con|prn|aux|nul|(?:com|lpt)[0-9¹²³])(?:\..*)?", re.I)  # Windows keeps these names for devices, but a character can be called Con
# Until December 2026 the files had German names. Existing profiles are moved once at the start (rename_files).
OLD_NAMES = {"ausruestung.txt": "gear.txt", "verlauf.md": "history.md", "ziele.json": "goals.json", "patch-stand.md": "patch-status.md",
             "patch-stand.json": "patch-status.json", "wissen.md": "knowledge.md", "lager.json": "stash.json",
             "passivbaum.json": "passive-tree.json", "aufbewahrt.json": "kept.json", "suchen.json": "search-strings.json", "Build.txt": "guide.txt",
             "tode.json": "deaths.json", "guide-ausruestung.json": "guide-gear.json", "ki-verlauf.md": "ai-history.md", "archiv": "archive", "bilder": "images",
             "archive/sicherung": "archive/backups", "archive/backups/taeglich": "archive/backups/daily", "archive/vor der App": "archive/before the app", "images/characterfenster.png": "images/character-panel.png",
             "charakter.json": "character.json"}  # last: as long as only the old file exists, the move is not finished


# --- Fields of the data files ------------------------------------------------------------------------------
# They had German names until December 2026 as well. A rule is {old name: new name} or {old name: (new name, rule for the content)};
# [rule] applies to every entry of a list or of an object with free names; a function converts a value.

def _words(**new):
    return lambda v: new.get(v, v) if isinstance(v, str) else v


def _trial(v):
    return v.replace("aufstieg-", "trial-", 1) if isinstance(v, str) else v


_FOCUS = _words(zauber="spells", angriffe="attacks", physisch="physical", feuer="fire", kaelte="cold", blitz="lightning", flueche="curses")
_QUEST = {"id": ("id", _trial), "akt": "act", "belohnung": "reward", "erledigt": "done", "gebiet": "area", "leben": "life", "aus_guide": "from_guide",
          "art": ("kind", _words(aufstieg="trial"))}
_TREE = {"knoten": ("nodes", [_words(haupt="main")]), "attribute": "attributes", "geaendert": "changed", "quelle": "source", "bearbeitet": "edited"}
_GUIDE = {"hinweise": "notes", "quelle": "source", "stand": "status", "slots": ("slots", [{"werte": "values"}])}
_GEMS = {"erfasst": "recorded", "supports": ("supports", [{"erfasst": "recorded"}])}
FIELDS = {
    "character.json": {
        "klasse": "class", "akt": "act", "basis_attribute": "base_attributes", "sonstige_resi": "other_resi", "relevante_waffen": "relevant_weapons",
        "resi_malus": "resi_penalty", "resi_malus_bestaetigt": "resi_penalty_confirmed", "quests": ("quests", [_QUEST]), "modus": ("mode", {"handel": "trade"}),
        "abgleich": ("sync", {"zeit": "time", "akt_ort": "place_act", "leben": "life", "leben_aus_ausruestung": "life_from_gear",
                              "ausruestung_bei_abgleich": "gear_at_sync", "quest_bei_abgleich": "quest_at_sync", "resi_ungekappt": "resi_uncapped", "ort": "place"}),
        "build": ("build", {"schwerpunkte": ("focus", [_FOCUS]), "schluesselwoerter": "keywords", "stand": "status", "unsicher": "unsure"}),
        "einrichtung": ("setup", {"spaeter": "later", "bestaetigt": ("confirmed", {"charakter": "character", "ausruestung": "gear", "charakterfenster": "character_panel",
                                                                                "baum": "tree", "lager": "stash"})})},
    "goals.json": {"ziele": ("goals", [{"erledigt": "done", "erstellt": "created", "erledigt_am": "done_at"}])},
    "kept.json": {"items": ("items", [{"zeit": "time", "gefunden": "found", "haendler": "vendor", "grund": "reason"}])},
    "stash.json": {"aktualisiert": "updated", "hinweis": "note",
                   "items": ("items", [{"anzahl": "amount", "klasse": "class", "geschaetzt": "estimated", "aktualisiert": "updated"}])},
    "skills.json": {"skills": ("skills", [_GEMS]), "waffe": ("weapon", _GEMS), "geaendert": "changed"},
    "search-strings.json": {"strings": ("strings", [{"quelle": "source", "erklaerung": "explanation", "erstellt": "created", "wunsch": "wish"}])},
    "deaths.json": {"tode": ("deaths", [{"zeit": "time", "gebiet": "area", "akt": "act"}])},
    "maps.json": {"laeufe": ("runs", [{"stufe": "level", "ende": "end", "sekunden": "seconds", "tode": "deaths", "szene": "scene"}]), "aktiv": "active",
                  "drin_seit": "inside_since", "log_bis": "log_until"},
    "endgame.json": {"checkliste": ("checklist", [{"warum": "why", "wichtig": "important", "erledigt": "done", "als_ziel": "as_goal"}]), "stand": "status"},
    "guide-gear.json": {"akte": ("acts", [_GUIDE])},
    "guide-gems.json": {"akte": ("acts", [_GUIDE])},
    "patch-status.json": {"stand": "status", "stand_text": "status_text", "ausgewertet_dateien": "evaluated_files", "geprueft": "checked"},
    "passive-tree.json": {"ist": ("current", _TREE), "ziel": ("target", _TREE), "ziele": ("targets", [_TREE]), "endziel": ("final_target", _words(ende="final"))},
}
SETTINGS_FIELDS = {
    "armory-settings.json": {
        "modell": "model", "sprache": "language",
        "ki": ("ai", {"anbieter": ("provider", _words(eigener="own")), "modelle": ("models", {"eigener": "own"}), "kontext": "context", "eigene_url": "own_url",
                      "tests": ("tests", [{"zeit": "time", "bestanden": "passed", "gesamt": "total", "sekunden": "seconds", "kontext": "context",
                                           "punkte": ("points", [{"sekunden": "seconds"}])}])})},
    "armory-profiles.json": {"aktiv": "active", "profile": ("profiles", [{"ordner": "folder", "erstellt": "created"}])},
}


def _convert(x, rule):
    """x with the new names. Unknown fields stay; if the new name exists already, the old field stays as it is."""
    if callable(rule):
        return rule(x)
    if isinstance(rule, list):
        return [_convert(v, rule[0]) for v in x] if isinstance(x, list) else {k: _convert(v, rule[0]) for k, v in x.items()} if isinstance(x, dict) else x
    if not isinstance(x, dict):
        return x
    out = {}
    for k, v in x.items():
        new, below = rule[k] if isinstance(rule.get(k), tuple) else (rule.get(k, k), None)
        if new != k and new in x:
            out[k] = v
        else:
            out[new] = _convert(v, below) if below else v
    return out


def convert_fields(folder: Path, rules: dict, backup: Path) -> int:
    """Gives the fields of the data files their English names. Every file is replaced in one step, so an interrupted conversion goes on
    at the next start. Before the first change the old files are copied to the backup folder."""
    changed = {}
    for name, rule in rules.items():
        old = _read_json(folder / name, None)
        new = _convert(old, rule)
        if name == "armory-settings.json" and isinstance((new or {}).get("ai"), dict) and isinstance(new["ai"].get("tests"), dict):
            new["ai"]["tests"] = {k.replace("eigener/", "own/", 1) if k.startswith("eigener/") else k: v for k, v in new["ai"]["tests"].items()}
        if new != old:
            changed[name] = new
    if changed:
        backup.mkdir(parents=True, exist_ok=True)
        for p in folder.iterdir():
            if p.is_file() and (p.name in changed or rules is FIELDS) and not (backup / p.name).exists():
                shutil.copy2(p, backup / p.name)
        for name, new in changed.items():
            _write_json(folder / name, new)
    return len(changed)


def _read_json(p: Path, standard):
    try:
        return json.loads(translation.read_text(p))
    except (FileNotFoundError, json.JSONDecodeError):
        return standard


# What has to be in a file if it is there: {} an object, [{}] a list of objects. With anything else in its place the app does not start
SHAPES = {
    "character.json": {"base_attributes": {}, "other_resi": {}, "resi_penalty": {}, "quests": [{}]},
    "skills.json": {"skills": [{}], "weapon": {}},
    "guide-gems.json": {"acts": {}},
    "kept.json": {"items": [{}]},
    "stash.json": {"items": {}},
    SETTINGS: {"ai": {}},
    INDEX_NAME: {"profiles": [{"folder": ""}]},
}


def _fits(x, shape) -> bool:
    if not isinstance(x, type(shape)):
        return False
    if isinstance(shape, dict):
        return all(k not in x or _fits(x[k], below) for k, below in shape.items())
    return not isinstance(shape, list) or all(_fits(v, shape[0]) for v in x)


def _readable(p: Path) -> bool:
    try:
        d = json.loads(translation.read_text(p))
        if p.name in SHAPES:  # with the names of today, a file from an earlier version is not damaged
            return _fits(_convert(d, {**FIELDS, **SETTINGS_FIELDS}.get(p.name, {})), SHAPES[p.name])
        return isinstance(d, dict if p.name in FIELDS else (dict, list))
    except (ValueError, RecursionError):
        return False


REPAIRED: list[dict] = []  # damaged files that were found at the start, until the player has read it: {"character", "file", "backup": time of its content or None}


def repair(folder: Path, base: bool = False) -> list[dict]:
    """Data files that nobody can read any more, for example after a power failure. They are put aside, and the newest backup that can be read takes their place.
    Without a backup they are gone from the app, but still in the folder. base: the settings and the list of the characters, their backups are with those of the characters."""
    out = []
    for p in [folder / SETTINGS, folder / INDEX_NAME] if base else sorted(folder.glob("*.json")):
        try:
            if not p.is_file() or _readable(p):
                continue
            shutil.copy2(p, p.with_name(f"{p.name}.damaged-{datetime.now():%Y-%m-%d_%H%M%S}"))  # first, so that nothing is lost if this is interrupted as well
            # A copy keeps the time of its content, no matter if it is from the daily backup or from the one before an update
            backups = "*/archive/backups" if base else "archive/backups"
            copies = sorted([x for place in (f"{backups}/*", f"{backups}/daily/*", *(["armory-backup_*"] if base else [])) for x in folder.glob(f"{place}/{p.name}")], key=lambda x: x.stat().st_mtime, reverse=True)
            good = next((x for x in copies if _readable(x)), None)
            if good:
                translation.save(p, translation.read_text(good))
            else:
                p.unlink()
            out.append({"character": "" if base else folder.name, "file": p.name, "backup": f"{datetime.fromtimestamp(good.stat().st_mtime):%Y-%m-%d %H:%M}" if good else None})
        except OSError as e:  # locked or no space: as it was, next time again
            translation.report(f"{p.name} is damaged and could not be repaired: {e}")
    return out


def _write_json(p: Path, d) -> None:
    translation.save(p, json.dumps(d, ensure_ascii=False, indent=2))


def knowledge_template(code: str | None = None) -> Path:
    """General knowledge for new profiles in this or the selected language, otherwise in English."""
    p = TEMPLATES / f"knowledge.{code or translation.code()}.md"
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


def rename_settings(base: Path) -> list[dict]:
    """Settings and list of the characters: the file names of today, whole, and with the field names of today. Returns what was damaged."""
    _move(base / "armory-einstellungen.json", base / SETTINGS)
    _move(base / "armory-profile.json", base / INDEX_NAME)
    damaged = repair(base, base=True)
    convert_fields(base, SETTINGS_FIELDS, base / f"armory-backup_{datetime.now():%Y-%m-%d_%H%M%S}")
    return damaged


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
    """The list of the character folders, every one only once: a folder that was deleted by hand stays in it, and a new character can get the same name."""
    d = _read_json(base / INDEX_NAME, {"active": None, "profiles": []})
    d["profiles"] = list({os.path.normcase(p["folder"]): p for p in d.get("profiles", []) if p.get("folder")}.values())
    return d


def write_index(base: Path, d: dict) -> None:
    _write_json(base / INDEX_NAME, d)


def set_up(base: Path, folder: str | None, damaged: list[dict] | None = None) -> Path:
    """At the start: load the list (old installation: take over the character folders), find the active profile. damaged: what rename_settings() found, if it has already run."""
    damaged = rename_settings(base) if damaged is None else damaged
    for o in base.iterdir():
        if o.is_dir() and o.name not in RESERVED and (n := rename_files(o)):
            translation.report(f"Profile {o.name}: {n} files and folders now have English names, backup in archive/backups.")
    REPAIRED[:] = damaged + [x for o in sorted(base.iterdir()) if o.is_dir() and o.name not in RESERVED and (o / "character.json").exists() for x in repair(o)]
    for o in base.iterdir():
        if o.is_dir() and o.name not in RESERVED and translation.exists(o / "character.json"):
            if n := convert_fields(o, FIELDS, o / "archive" / "backups" / f"before-english-fields_{datetime.now():%Y-%m-%d_%H%M%S}"):
                translation.report(f"Profile {o.name}: {n} files now have English field names, backup in archive/backups.")
    d = index(base)
    before = json.dumps(d)
    known = {p["folder"] for p in d["profiles"]}
    here = lambda: [p["folder"] for p in d["profiles"] if (base / p["folder"]).is_dir()]  # noqa: E731
    # First use with profiles, every folder of the list was renamed or deleted by hand, or the list is an older one from a backup: take over the character folders that are there
    if not here() or any(x["file"] == INDEX_NAME for x in damaged):
        for o in sorted(base.iterdir()):
            if o.is_dir() and o.name not in RESERVED and o.name not in {*known, *d.get("deleted", [])} and translation.exists(o / "character.json"):
                d["profiles"].append({"folder": o.name, "created": _now()})
        known = {p["folder"] for p in d["profiles"]}
    if folder:
        p = Path(folder).resolve()
        if p.parent != base.resolve():
            raise SystemExit(translation.ls(f"--folder must be directly inside {base}."))
        if p.name not in known:
            d["profiles"].append({"folder": p.name, "created": _now()})
        d["active"] = p.name
    if not here():  # nothing at all, for example a brand-new installation: an empty profile, the setup fills it
        new = create(base, translation.word("New character"), None)
        d["profiles"].append({"folder": new.name, "created": _now()})
        d["active"] = new.name
    if d.get("active") not in here():
        d["active"] = here()[0]
    if json.dumps(d) != before or not (base / INDEX_NAME).exists():  # on a full disk the app starts as long as nothing has to be written
        write_index(base, d)
    return base / d["active"]


def recycle(folder: Path) -> None:
    """Moves a folder to the recycle bin of Windows. Elsewhere it goes to “_deleted” next to the character folders."""
    if sys.platform != "win32":
        target = folder.parent / "_deleted" / f"{folder.name}_{datetime.now():%Y-%m-%d_%H%M%S}"
        target.parent.mkdir(exist_ok=True)
        shutil.move(folder, target)
        return

    class Operation(ctypes.Structure):  # SHFILEOPSTRUCTW
        _fields_ = [("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p), ("pTo", ctypes.c_wchar_p), ("fFlags", ctypes.c_ushort),
                    ("fAnyOperationsAborted", ctypes.c_int), ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_wchar_p)]
    # Delete with undo, without questions. Only if Windows could not put it into the recycle bin (too big, switched off) it still asks
    flags = 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000  # ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI, WANTNUKEWARNING
    op = Operation(None, 3, str(folder.resolve()) + "\0", None, flags, 0, None, None)  # ends with two zeros: one path
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if result or op.fAnyOperationsAborted or folder.exists():
        raise RuntimeError(f"The folder could not be moved to the recycle bin ({result}). Please close programs that use it and try again.")


def delete(base: Path, folder: str) -> None:
    """Deletes a profile. The list remembers the folder: if you put it back from the recycle bin, the character is there again."""
    recycle(base / folder)
    d = index(base)
    d["profiles"] = [p for p in d["profiles"] if p["folder"] != folder]
    d["deleted"] = [f for f in d.get("deleted", []) if f != folder] + [folder]
    write_index(base, d)


def profiles(base: Path) -> list[dict]:
    d = index(base)
    if back := [f for f in d.get("deleted", []) if (base / f / "character.json").exists()]:
        known = {p["folder"] for p in d["profiles"]}
        d["profiles"] += [{"folder": f, "created": _now()} for f in back if f not in known]
        d["deleted"] = [f for f in d["deleted"] if f not in back]
        write_index(base, d)
    out = []
    for p in d["profiles"]:
        o = base / p["folder"]
        if not o.is_dir():
            continue
        c = _read_json(o / "character.json", {})
        out.append({"folder": p["folder"], "name": c.get("name") or p["folder"], "class": c.get("class", ""),
                    "level": c.get("level"), "active": p["folder"] == d.get("active")})
    return out


def folders(base: Path) -> list[str]:
    """The character folders that are there, in the list or not."""
    if not base.is_dir():
        return []
    return [o.name for o in sorted(base.iterdir()) if not o.name.startswith(("_", ".")) and o.name not in RESERVED and any((o / n).is_file() for n in ("character.json", "charakter.json"))]


def found(base: Path) -> list[dict]:
    """Character folders that are in no list, for example copied by hand from another PC. They are only shown: it can be a copy somebody made to be safe, and then items could go to the
    wrong one. twice: a character of the list has the same name."""
    d = index(base)
    known = {os.path.normcase(f) for f in (*(p["folder"] for p in d["profiles"]), *d.get("deleted", []))}
    names, out = None, []
    for folder in folders(base):
        if os.path.normcase(folder) in known:
            continue
        o = base / folder
        try:
            c = _convert(_read_json(next(p for n in ("character.json", "charakter.json") if (p := o / n).is_file()), {}), FIELDS["character.json"])
        except (OSError, ValueError, StopIteration):  # damaged ones are repaired when they are added
            c = {}
        c = c if isinstance(c, dict) else {}
        names = names if names is not None else {x["name"] for x in profiles(base)}
        name = str(c.get("name") or o.name)
        out.append({"folder": o.name, "name": name, "class": c.get("class", ""), "level": c.get("level"), "twice": name in names})
    return out


def add(base: Path, folder: str) -> None:
    """A folder that was found comes into the list, up to date like all others at the start."""
    if folder not in {x["folder"] for x in found(base)}:
        raise RuntimeError("Profile not found.")
    rename_files(base / folder)
    REPAIRED.extend(repair(base / folder))
    convert_fields(base / folder, FIELDS, base / folder / "archive" / "backups" / f"before-english-fields_{datetime.now():%Y-%m-%d_%H%M%S}")
    d = index(base)
    d["profiles"].append({"folder": folder, "created": _now()})
    write_index(base, d)


def folder_for_name(base: Path, name: str) -> str:
    raw = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().rstrip(".") or translation.word("Character")
    raw = f"_{raw}" if DEVICES.fullmatch(raw) else raw
    candidate, n = raw, 2
    while candidate.lower() in {g.lower() for g in RESERVED} or (base / candidate).exists():
        candidate, n = f"{raw} {n}", n + 1
    return candidate


@functools.lru_cache(maxsize=1)
def _knowledge_lines() -> dict[str, int | None]:
    """Every line of the templates in every language, also as it was in older versions, and its number. None: the app does not need this rule any more. The templates have the same lines in the same order."""
    lines = {z: i for p in TEMPLATES.glob("knowledge.*.md") for i, z in enumerate(p.read_text(encoding="utf-8").splitlines()) if z}
    return {**{old: lines.get(now) for old, now in _read_json(TEMPLATES / "knowledge-old.json", {}).items() if now in lines or not now}, **lines}


def knowledge_shown(text: str, code: str | None = None) -> str:
    """knowledge.md with the rules of the app in this or the selected language and in their current version, for example if the profile was created in another language. What the player or the
    AI wrote stays as it is, and so does the file."""
    now, known = knowledge_template(code).read_text(encoding="utf-8").splitlines(), _knowledge_lines()
    return "\n".join(now[known[z]] if known.get(z, len(now)) < len(now) else z for z in text.replace("\r\n", "\n").split("\n") if known.get(z, 0) is not None)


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
    return knowledge_shown(header + body.strip() + "\n")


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
    rest = [t for t in parts[1:] if not t.startswith(tuple(f"## {x}" for x in translation.in_all_languages("For the build")))]
    header = "\n".join(z for z in parts[0].splitlines() if not re.search(r"Raxx|Guide|für den Build", z))
    w = translation.word
    return (header.rstrip() + f"\n\n## {w('For the build')}\n- {w('Not evaluated for this build yet; the next patch evaluation adds it.')}\n\n"
            + "".join(rest).strip() + "\n")


def create(base: Path, name: str, source: Path | None, values: dict | None = None) -> Path:
    """Creates a new character folder. source = previous profile (for general knowledge and patch status), values = what is already known about the character."""
    target = base / folder_for_name(base, name)
    target.mkdir(parents=True)
    try:
        _fill(target, source, values or {})
    except OSError:  # for example a full disk: half a character would take the name
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target


def _fill(target: Path, source: Path | None, values: dict) -> None:
    knowledge = (source / "knowledge.md") if source else None
    if knowledge and knowledge.exists():
        (target / "knowledge.md").write_text(knowledge_general(translation.read_text(knowledge)), encoding="utf-8")
    else:
        shutil.copy2(knowledge_template(), target / "knowledge.md")
    if source and (source / "patch-status.md").exists():
        (target / "patch-status.md").write_text(patch_general(translation.read_text(source / "patch-status.md")), encoding="utf-8")
        if (source / "patch-status.json").exists():
            shutil.copy2(source / "patch-status.json", target / "patch-status.json")
    quests = [q for q in _read_json(TEMPLATES / "quests.json", []) if not q.get("gone")]
    penalty = _read_json(source / "character.json", {}) if source else {}
    char = {"name": "", "class": "", "level": 1, "act": 1, "base_attributes": {},
            "other_resi": {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}, "relevant_weapons": [],
            "resi_penalty": penalty.get("resi_penalty") or {"1": 0, "2": -10, "3": -20, "4": -30, "5": -40, "6": -50, "7": -60},
            "resi_penalty_confirmed": penalty.get("resi_penalty_confirmed") or [], "quests": quests,
            "mode": {"trade": True, "hardcore": False}, "setup": {"start": _now()}, **values}
    _write_json(target / "character.json", char)
    w = translation.word
    (target / "history.md").write_text(f"# {w('History')}\n\n{w('The app writes this file (newest entries at the top).')}\n\n"
                                       f"- {datetime.now():%Y-%m-%d %H:%M} (App) {w('Character created.')}\n", encoding="utf-8")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
