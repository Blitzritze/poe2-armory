# -*- coding: utf-8 -*-
"""Does everything work on this PC? A list of points with advice, and a text for a bug report that contains nothing private.

The server collects the facts (self_test_facts). Here they only become sentences, so every case can be tested without a game."""
from __future__ import annotations

import re

MANY = 12  # so many of the last error messages go into the report


def point(name: str, ok: bool | None, result: str, advice: str = "") -> dict:
    """ok: True works, False does not work, None nothing to say (for example no AI chosen)."""
    return {"name": name, "ok": ok, "result": result, "advice": advice}


def game(f: dict) -> list[dict]:
    log = point("Game log", True, f"Found. Last entry: {f['log']}.") if f["log"] else \
        point("Game log", False, "Not found.", 'Start the game once. If it is installed in an unusual folder, start the app like this in a command prompt in its folder: "Start Armory.cmd" --game-log "D:\\Games\\Path of Exile 2\\logs\\Client.txt"')
    if not f["logger"]:
        items = point("Copying items", False, "The app does not watch the clipboard.", "Restart the app: tray icon → “Quit Armory”, then “Start Armory.cmd”.")
    elif f["last_item"]:
        items = point("Copying items", True, f"Works. Last item: {f['last_item']}.")
    else:
        items = point("Copying items", None, "Ready, but nothing has been copied since the start.",
                      "Point at an item in the game and press Ctrl+Alt+C. If nothing appears and the game runs as administrator, start the app as administrator too.")
    return [log, point("Language of the game", True, f"{f['game_language']}"), items]


def overlay(f: dict) -> dict:
    o = f["overlay"]
    if not o["installed"]:
        return point("Overlay", False, "Not installed.", "Run Install.cmd once, or use the complete package from the download page.")
    if not o["running"]:
        return point("Overlay", False, "Installed, but not running.", "Restart the app. If the tray icon is missing again, an antivirus program may be blocking electron.exe.")
    if o["taken"]:
        return point("Overlay", False, f"Running, but another program uses the key {o['key']}.", "Choose another key in the overlay under ⚙. You can open the overlay with the tray icon.")
    return point("Overlay", True, f"Running, key {o['key']}.", "" if o["game_seen"] else "If it does not appear in the game, switch the game to Windowed or Windowed Fullscreen.")


def data(f: dict) -> list[dict]:
    if f["data_running"]:
        mods = point("Game data", None, "Being downloaded right now.")
    elif not f["data_checked"]:
        mods = point("Game data", False, "Not downloaded yet." if not f["data_error"] else f"Not downloaded: {f['data_error']}",
                     "The app was started with --offline." if f["offline"] else "Is poe2db.tw reachable in your browser? The app tries again every six hours and at the start.")
    else:
        mods = point("Game data", True, f"Last checked: {f['data_checked']}.", f"The last attempt failed, the app uses the last loaded data: {f['data_error']}" if f["data_error"] else "")
    nodes = point("Passive tree", True, f"{f['tree']} nodes.") if f["tree"] else \
        point("Passive tree", None, "Not downloaded yet.", "The app downloads it by itself, once it has a connection.")
    return [mods, nodes]


def files(f: dict) -> dict:
    if f["writable"]:
        return point("Folder of the app", True, "Can be written.")
    return point("Folder of the app", False, "Cannot be written, so nothing is saved.",
                 "Move the app to a folder of your own, for example in Documents, and not to “Program Files”. A virus scanner with protected folders can also block it.")


def ai(f: dict) -> dict:
    a = f["ai"]
    if not a["chosen"]:
        return point("AI", None, "None chosen. Everything that needs no AI works.")
    if a["missing"]:
        return point("AI", False, f"{a['name']} · {a['missing']}", "Settings → AI → Provider and model shows what to do.")
    return point("AI", True, f"{a['name']} is ready.")


def check(f: dict) -> list[dict]:
    return [*game(f), overlay(f), *data(f), files(f), ai(f)]


# --- The text for a bug report --------------------------------------------------------------------

def _any_slash(path: str) -> str:
    """A folder as it can appear in messages: with \\, with \\\\ (Python shows it like this) or with /."""
    return r"[\\/]+".join(re.escape(p) for p in re.split(r"[\\/]+", path.rstrip("\\/")) if p)


# A path begins like this, and in “C:\Users\O'Brien\James' games” the ' is no quotation mark: a letter or another folder follows
_PATH, _APOSTROPHE = r"(?:[A-Za-z]:[\\/]|[\\/]{2,}(?=\w)|<folder>[\\/])", r"'(?=\w|[^'\"\n:<>|*?]*[\\/])"
_USERS, _DONE = "users|benutzer|home", "\0"


def _quoted(m: re.Match) -> str:
    """Of a path in quotation marks only the last name stays, that of the file."""
    *_, folder, last = re.split(r"[\\/]+", m[2])
    return f"{m[1]}{_DONE}/{'<name>' if last and folder.lower() in _USERS.split('|') else last}"


def clean(text: str, folders: list[str], names: list[str]) -> str:
    """Takes out everything that says who or where somebody is. Better one word too many than one too few."""
    t = text
    for f in sorted({f for f in folders if len(f) > 3}, key=len, reverse=True):
        t = re.sub(_any_slash(f), "<folder>", t, flags=re.I)
    t = re.sub(r"(?i)\bfile:[\\/]+(?![a-z]:)[^\s\"'<>]*/", "<folder>/", t)
    # “C:\My “old” games\x.txt”: a mark with another folder behind it belongs to the name of a folder, and one in the middle of a word does not begin anything
    t = re.sub(rf"""(?<![^\s(\[{{=,;:])(["“„«])({_PATH}(?:[^"”“»\n]|[”“»](?=[^"\n:<>|*?]*[\\/]))*)""", _quoted, t)
    t = re.sub(rf"""(?<!\w)(')({_PATH}(?:[^'\n]|{_APOSTROPHE})*)""", _quoted, t)
    t = re.sub(rf"""(?i)([\\/]+(?:{_USERS})[\\/]+)(?:(?!\b[a-z]:[\\/])[^\\/:*?"'<>|\n{_DONE}]|{_APOSTROPHE})+""", r"\1<name>", t)
    # Without quotation marks the folders can contain spaces: everything up to the last slash belongs to the path
    t = re.sub(rf"""(?:\b[A-Za-z]:[\\/]+|(?<![\w:.\\/])[\\/]{{2,}}(?=\w)|<folder>[\\/]+)(?:(?:<name>|[^\\/\n"<>|:*?{_DONE}])*[\\/]+)*""", "<folder>/", t)
    t = t.replace(_DONE, "<folder>")
    t = re.sub(r"(?<![\w:/<>.])/(?:home|Users|mnt|media)/(?:[^/\s]+/)*", "<folder>/", t)
    t = re.sub(r"(https?://)[^\s/@]*@", r"\1", t)
    t = re.sub(r"(https?://[^\s?\"']+)\?[^\s\"')]*", r"\1", t)
    t = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "<address>", t)
    t = re.sub(r"\b(?!127\.0\.0\.1\b)\d{1,3}(?:\.\d{1,3}){3}\b", "<address>", t)
    t = re.sub(r"(?i)\b(?:(?:sk|pk)-[\w-]{8,}|(?:key|bearer|token)\s*[:=]?\s*(?=[\w.-]*\d)[\w.-]{8,})", "<key>", t)
    t = re.sub(r"\b(?=[A-Za-z_-]*\d)(?=[\d_-]*[A-Za-z])[\w-]{32,}\b", "<key>", t)
    for n in sorted({n.strip() for n in names if n and len(n.strip()) > 1}, key=len, reverse=True):
        t = re.sub(rf"(?<!\w){re.escape(n)}(?!\w)", "<name>", t, flags=re.I)
    return t


def end_of(output: str, most: int = 400) -> str:
    """The last lines of what another program has said, only whole ones: from half a path clean() could not take out the name of the user."""
    lines, size = [], 0
    for z in reversed(output.strip().splitlines()):
        size += len(z) + 1
        if lines and size > most + 1:
            break
        lines.insert(0, z)
    return "\n".join(lines)[:most]


def text(f: dict, points: list[dict], messages: list[str], folders: list[str], names: list[str]) -> str:
    """In English in every language of the app, because it is read on GitHub. Messages of the page and of the server are cleaned, the rest is ours."""
    mark = {True: "ok  ", False: "FAIL", None: "--  "}
    lines = [f"PoE 2 Armory {f['version']} ({f['kind']}) | {f['system']} | Python {f['python']} | Electron {f['overlay']['version'] or '-'}",
             f"App: {f['language']} | Game: {f['game_language']} | AI: {f['ai']['provider'] or '-'} | Game window: {f['window']} | Administrator: {'yes' if f['admin'] else 'no'} | Offline: {'yes' if f['offline'] else 'no'}", ""]
    lines += [f"{mark[p['ok']]} {p['name']}: {p['result']}" for p in points]
    lines += ["", "Last messages:" if messages else "No error messages."]
    return "\n".join([clean("\n".join(lines), folders, names), *(clean(m, folders, names)[:400] for m in messages[-MANY:])])  # half a name would not be recognised
