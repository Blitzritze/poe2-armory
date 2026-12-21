# -*- coding: utf-8 -*-
"""Updates: is there a newer version on GitHub, what has changed, and installing it after a click.

What happens on “Update now”:
1. The new version is downloaded to _update and checked against its checksums.
2. Every file that is about to change is copied to _update\\backup. Character folders, settings and downloaded data are never touched.
3. The new files are put in place. Python and Electron (_programs) are only replaced if their version has changed, next to the old ones.
4. A small program (this file, as a copy) waits until the app has quit and starts the new version. If it does not answer, the old files come
   back and the old version starts again.

Only the standard library, because step 4 runs without the rest of the app.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

VERSION = "1.12.0"
REPOSITORY = "Blitzritze/poe2-armory"
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
MANIFEST = "manifest.json"  # in _app of a package: which files belong to the app
PROGRAMS = "_programs"      # Python and Electron of a package, one folder per set of versions
WORK = "_update"            # download, backup and state, next to _app
ROOTS = ("_app/", "docs/")  # only there and directly in the main folder does an update write
SECTIONS = ("Important", "New", "Changed", "Fixed", "Known issues")
START_S = 90                # so long the new version has time to answer
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def version_key(version: str) -> tuple:
    """“1.10.2” → (1, 10, 2). Anything else, also “1.0.0-beta”, is no released version."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(map(int, m.groups())) if m else ()


def programs_id(runtime: dict) -> str:
    """Short name for the versions of Python, its packages and Electron."""
    return hashlib.sha256(json.dumps(runtime, sort_keys=True).encode()).hexdigest()[:10]


def kind(base: Path) -> str:
    """“git” (cloned, Git takes care of the files), “package” (with Python and Electron) or “source” (the code with the Python of the PC)."""
    if (base / ".git").exists():
        return "git"
    return "package" if (base / PROGRAMS / "current.txt").exists() else "source"


def current_programs(base: Path) -> str | None:
    try:
        return (base / PROGRAMS / "current.txt").read_text(encoding="ascii").strip() or None
    except OSError:
        return None


def python_of(base: Path, window: bool = False) -> Path:
    """The Python the app starts with, without a console window unless asked for."""
    name = "python.exe" if window else "pythonw.exe"
    own = base / PROGRAMS / (current_programs(base) or "-") / "python" / name
    return own if own.exists() else Path(sys.executable).with_name(name) if os.name == "nt" else Path(sys.executable)


# --- What has changed ------------------------------------------------------------------------------

def read_changelog(text: str) -> list[dict]:
    """CHANGELOG.md → [{"version", "date", "text", "sections": [["New", ["…"]], …]}, …], newest first."""
    out: list[dict] = []
    for block in re.split(r"(?m)^## ", text.replace("\r", ""))[1:]:
        head, _, body = block.partition("\n")
        m = re.match(r"(\d+\.\d+\.\d+)(?:\s*\((.*?)\))?", head)
        if not m:
            continue
        intro, *parts = re.split(r"(?m)^### ", body)
        sections = []
        for p in parts:
            title, _, lines = p.partition("\n")
            items = [re.sub(r"\s*\n\s+", " ", re.split(r"\n\s*\n", x)[0]).strip() for x in re.split(r"(?m)^[-*] ", lines)[1:]]
            if title.strip() in SECTIONS and items:
                sections.append([title.strip(), items])
        out.append({"version": m[1], "date": m[2] or "", "text": intro.strip(), "sections": sorted(sections, key=lambda s: SECTIONS.index(s[0]))})
    return out


def changes(logs: dict[str, str], language: str, after: str, until: str) -> list[dict]:
    """All versions after the installed one, in the language of the app. A version that is not translated is in English."""
    own = {v["version"]: v for v in read_changelog(logs.get(language) or "")}
    return [own.get(v["version"], v) for v in read_changelog(logs.get("en") or "") if version_key(after) < version_key(v["version"]) <= version_key(until)]


# --- Looking for a new version ---------------------------------------------------------------------

def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read()


def look(installed: str = VERSION, source=fetch) -> dict | None:
    """The newest released version, None if you have it already. {"version", "page", "info": update.json, "files": {name: address}}"""
    try:
        releases = json.loads(source(RELEASES + "?per_page=20"))
    except urllib.error.HTTPError as e:
        if e.code == 404:  # nothing published
            return None
        raise
    new = [r for r in releases if not r.get("draft") and not r.get("prerelease") and version_key(r.get("tag_name")) > version_key(installed)]
    for r in sorted(new, key=lambda r: version_key(r["tag_name"]), reverse=True):
        files = {a["name"]: a["browser_download_url"] for a in r.get("assets") or []}
        if "update.json" not in files:
            continue  # its package is still being built
        info = json.loads(source(files["update.json"]))
        if version_key(info["version"]) == version_key(r["tag_name"]) and all(info[k]["name"] in files for k in ("app", "full")):
            return {"version": info["version"], "page": r.get("html_url") or "", "info": info, "files": files}
    return None


def download_kind(base: Path, info: dict) -> str:
    """Only the app, or everything if it needs other versions of Python or Electron."""
    return "full" if kind(base) == "package" and current_programs(base) != info["programs"] else "app"


# --- Installing ------------------------------------------------------------------------------------

def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def download(url: str, target: Path, entry: dict, progress=lambda percent: None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    done, size = 0, int(entry["size"])
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r, open(target, "wb") as f:
        while block := r.read(1 << 18):
            done += len(block)
            if done > size:
                break
            f.write(block)
            progress(min(99, done * 100 // size))
    if done != size or sha256(target) != entry["sha256"]:
        target.unlink(missing_ok=True)
        raise RuntimeError("The download is damaged. Please try again.")


def allowed(name: str) -> bool:
    """Only files of the app: no way out of the folder, no settings, no character folder."""
    parts = name.split("/")
    return not re.search(r'[\\:*?"<>|\x00-\x1f]', name) and not any(p in ("", ".", "..") for p in parts) and (len(parts) == 1 or name.startswith(ROOTS))


def unpack(archive: Path, folder: Path) -> Path:
    """Unpacks a package and compares every file with its list. Returns the main folder of the package."""
    shutil.rmtree(folder, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        for n in z.namelist():
            inside = n.partition("/")[2]
            if n.endswith("/") or not inside:
                continue
            if not allowed(inside) and not re.fullmatch(rf"{PROGRAMS}/[\w. ()+/-]+", inside) or ".." in n.split("/"):
                raise RuntimeError(f"Unexpected file in the package: {n}")
            z.extract(n, folder)
    root = next(p for p in folder.iterdir() if p.is_dir())
    manifest = json.loads((root / "_app" / MANIFEST).read_text(encoding="utf-8"))
    wrong = [f for f, h in manifest["files"].items() if not allowed(f) or not (root / f).is_file() or sha256(root / f) != h]
    if wrong or "_app/server.py" not in manifest["files"]:
        raise RuntimeError(f"The package is incomplete: {', '.join(wrong[:3]) or 'server.py'}")
    return root


def _put(source: Path, target: Path) -> None:
    """Replaces a file in one step. A virus scanner can hold on to it for a moment."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".update")
    for attempt in range(10):
        try:
            shutil.copyfile(source, tmp)
            os.replace(tmp, target)
            return
        except PermissionError:
            if attempt == 9:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.3)


def _state(base: Path, **kw) -> dict:
    """What the update has done so far. Written before each step, so that it can always be undone."""
    p = base / WORK / "state.json"
    try:
        known = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    if kw:
        known.update(kw)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".new")
        tmp.write_text(json.dumps(known, indent=1), encoding="utf-8")
        tmp.replace(p)
    return known


def put_in_place(base: Path, root: Path) -> None:
    """Backup, then the new files. If anything goes wrong, everything is as before."""
    backup = base / WORK / "backup"
    shutil.rmtree(backup, ignore_errors=True)
    new = json.loads((root / "_app" / MANIFEST).read_text(encoding="utf-8"))
    try:
        old = json.loads((base / "_app" / MANIFEST).read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError):
        old = {}  # started from the code: nothing is deleted
    files = [*new["files"], f"_app/{MANIFEST}"]
    gone = [f for f in old if f not in new["files"] and allowed(f) and (base / f).is_file()]
    added = [f for f in files if not (base / f).exists()]
    for f in [x for x in files if (base / x).exists()] + gone:
        (backup / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(base / f, backup / f)
    before = current_programs(base)
    _state(base, step="replacing", **{"from": VERSION, "to": new["version"]}, added=added, programs=before, seen=False)
    try:
        programs = root / PROGRAMS / new["programs"]
        if before and before != new["programs"]:
            target = base / PROGRAMS / new["programs"]
            if not programs.is_dir() and not target.is_dir():
                raise RuntimeError("The package does not contain the new programs.")
            if programs.is_dir():
                shutil.rmtree(target, ignore_errors=True)
                shutil.move(programs, target)
            (base / PROGRAMS / "current.txt").write_text(new["programs"] + "\n", encoding="ascii")
        for f in files:
            _put(root / f, base / f)
        for f in gone:
            (base / f).unlink(missing_ok=True)
    except (OSError, RuntimeError):
        restore(base)
        raise
    _state(base, step="replaced")


def restore(base: Path) -> None:
    """Puts everything back as it was before the update."""
    s, backup = _state(base), base / WORK / "backup"
    for p in sorted(backup.rglob("*")):
        if p.is_file():
            _put(p, base / p.relative_to(backup))
    for f in s.get("added") or []:
        if allowed(f) and not (backup / f).exists():
            (base / f).unlink(missing_ok=True)
    if s.get("programs"):
        (base / PROGRAMS / "current.txt").write_text(s["programs"] + "\n", encoding="ascii")
    _state(base, step="restored")


def tidy_up(base: Path) -> None:
    """After a successful start: the download and programs that are no longer used."""
    if kind(base) == "git" or not (base / WORK).is_dir() or _state(base).get("step") not in ("done", "restored"):
        return
    for p in (base / WORK / "new", base / WORK / "download"):
        shutil.rmtree(p, ignore_errors=True)
    if now := current_programs(base):
        for p in (base / PROGRAMS).iterdir():
            if p.is_dir() and p.name != now:
                shutil.rmtree(p, ignore_errors=True)


# --- Starting the new version ----------------------------------------------------------------------

def restart(base: Path, port: int, version: str, args: list[str]) -> None:
    """Starts the small program that waits for the end of the app and then starts the new version."""
    helper = base / WORK / "restart.py"
    shutil.copyfile(Path(__file__), helper)
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([sys.executable, "-X", "utf8", str(helper), str(base), str(port), version, str(os.getpid()), *args], cwd=str(base),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)


def _alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW).stdout
    return f'"{pid}"' in (out or "")


def _answers(port: int) -> str | None:
    """Version of the app that runs on this port."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=3) as r:
            return json.loads(r.read()).get("version")
    except (OSError, ValueError):
        return None


def _start(base: Path, args: list[str]) -> subprocess.Popen:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen([str(python_of(base)), "-X", "utf8", "server.py", *args], cwd=str(base / "_app"), stdin=subprocess.DEVNULL,
                            stdout=None if os.name == "nt" else subprocess.DEVNULL, stderr=None if os.name == "nt" else subprocess.DEVNULL, creationflags=flags, close_fds=True)


def _stop(p: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    else:
        p.kill()
    try:
        p.wait(15)
    except subprocess.TimeoutExpired:
        pass


def wait_and_start(base: Path, port: int, version: str, old_pid: int, args: list[str], patience: float = START_S) -> bool:
    """Runs as its own process. True if the new version answers, otherwise the old one is back."""
    end = time.time() + 40
    while _alive(old_pid) and time.time() < end:
        time.sleep(0.3)
    p = _start(base, args)
    end = time.time() + patience
    while time.time() < end:
        if _answers(port) == version:
            _state(base, step="done", message="")
            return True
        if p.poll() is not None:
            break
        time.sleep(0.5)
    _stop(p)
    restore(base)
    _start(base, args)
    return False


def result(base: Path) -> dict | None:
    """For the app after a restart: {"ok", "from", "to"} once, then None."""
    s = _state(base)
    if s.get("step") not in ("done", "restored") or s.get("seen"):
        return None
    return {"ok": s["step"] == "done", "from": s.get("from"), "to": s.get("to")}


def failed(base: Path) -> str | None:
    """The version that did not start. It is not offered again on its own."""
    s = _state(base)
    return s.get("to") if s.get("step") == "restored" else None


def mark_seen(base: Path) -> None:
    if _state(base):
        _state(base, seen=True)


if __name__ == "__main__":
    wait_and_start(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4]), sys.argv[5:])
