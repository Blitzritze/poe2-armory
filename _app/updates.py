# -*- coding: utf-8 -*-
"""Updates: is there a newer version on GitHub, what has changed, and installing it after a click.

What happens on “Update now”:
1. The new version is downloaded to _update and checked against its checksums.
2. Every file that is about to change is copied to _update\\backup. Character folders, settings and downloaded data are never touched.
3. The new files are put in place. Python and Electron (_programs) are only replaced if their version has changed, next to the old ones.
4. A small program (this file, as a copy) waits until the app has quit and starts the new version. If it does not answer, the old files come
   back and the old version starts again.
If the PC is switched off during step 3, the next start puts the old files back. If that happens during step 4, nobody waits for the new version any more:
if it does not run at the next start either, the start after it puts the old files back. See repair().

Only the standard library, because step 4 and repair() run without the rest of the app.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.client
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

VERSION = "1.21.0"
REPOSITORY = "Blitzritze/poe2-armory"
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
MANIFEST = "manifest.json"  # in _app of a package: which files belong to the app
PROGRAMS = "_programs"      # Python and Electron of a package, one folder per set of versions
WORK = "_update"            # download, backup and state, next to _app
ROOTS = ("_app/", "docs/")  # only there and directly in the main folder does an update write
SECTIONS = ("Important", "New", "Changed", "Fixed", "Known issues")
LAST = ("_app/updates.py", "_app/server.py")  # replaced after all others: as long as something is missing, the old server.py starts and can put everything back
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


def read_all_changes(text: str) -> list[list]:
    """docs/changes/1.17.0.md → [["AI", ["Read a verdict …"]], …], without the commits (tools/all_changes.py writes it)."""
    areas = []
    for block in re.split(r"(?m)^## ", text.replace("\r", ""))[1:]:
        title, _, lines = block.partition("\n")
        if items := [re.sub(r" \([0-9a-f]{7,}\)$", "", z[2:].strip()) for z in lines.split("\n") if z.startswith("- ")]:
            areas.append([re.sub(r" \(\d+\)$", "", title.strip()), items])
    return areas


def changes(logs: dict[str, str], language: str, after: str, until: str, everything: dict[str, str] | None = None) -> list[dict]:
    """All versions after the installed one, in the language of the app. A version that is not translated is in English.
    everything: the complete list of a version, always in English, for “See more”."""
    own = {v["version"]: v for v in read_changelog(logs.get(language) or "")}
    return [{**own.get(v["version"], v), "all": read_all_changes((everything or {}).get(v["version"]) or "")}
            for v in read_changelog(logs.get("en") or "") if version_key(after) < version_key(v["version"]) <= version_key(until)]


def all_changes(base: Path) -> dict[str, str]:
    """{"1.17.0": text of docs/changes/1.17.0.md}. Versions before have no such list."""
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted((base / "docs" / "changes").glob("*.md"))}


# --- Looking for a new version ---------------------------------------------------------------------

class Damaged(OSError):
    said = True  # trouble.text() leaves its sentence as it is. This file does not import other files of the app, repair() needs it before they are complete


def fetch(url: str) -> bytes:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return r.read()
    except http.client.HTTPException as e:  # only a part has arrived, in Python this is no OSError
        raise Damaged("The download is damaged. Please try again.") from e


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


def _copy(source: Path, target: Path) -> None:
    """The copy is really on the disk afterwards, also if the PC is switched off right now."""
    with open(target, "wb") as f:
        f.write(source.read_bytes())
        f.flush()
        os.fsync(f.fileno())


def _put(source: Path, target: Path) -> None:
    """Replaces a file in one step. A virus scanner can hold on to it for a moment."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".update")
    for attempt in range(10):
        try:
            _copy(source, tmp)
            os.replace(tmp, target)
            return
        except OSError as e:
            if attempt == 9 or not isinstance(e, PermissionError):
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.3)


def _use(base: Path, programs: str) -> None:
    """Names the programs the starter takes. In one step: with an empty file nothing would start any more, not even what puts everything back."""
    new = base / WORK / "current.txt"
    new.write_text(programs + "\n", encoding="ascii")
    _put(new, base / PROGRAMS / "current.txt")


def _patiently(job, *arguments):
    """The open page reads the state all the time, and Windows does not replace a file while it is read. This file works without the others of the app, so it has its own."""
    until = time.monotonic() + 3
    while True:
        try:
            return job(*arguments)
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(.01)


def _state(base: Path, **kw) -> dict:
    """What the update has done so far. Written before each step, so that it can always be undone. {} if there was no update, but an error if the file cannot be read:
    what has to be undone stands in it, so nobody may go on as if there was nothing."""
    p = base / WORK / "state.json"
    try:
        known = json.loads(_patiently(p.read_bytes))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        known = {}
    if kw:
        known.update(kw)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".new")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(known, indent=1))
            f.flush()
            os.fsync(f.fileno())
        _patiently(tmp.replace, p)
    return known


def _glance(base: Path) -> dict:
    """The same for those who look again soon anyway, like the open page: without waiting, and {} if the file is in use."""
    try:
        return json.loads((base / WORK / "state.json").read_bytes())
    except (OSError, ValueError):
        return {}


@contextlib.contextmanager
def _alone(base: Path, patience: float = 120):
    """Only one process changes the files. The lock ends with the process, also if it is killed or the PC is switched off."""
    (base / WORK).mkdir(exist_ok=True)
    with open(base / WORK / "lock", "a+b") as f:
        end = time.monotonic() + patience
        while True:
            try:
                f.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as e:
                if time.monotonic() > end:
                    raise RuntimeError("Another Armory is changing the files of the app right now.") from e
                time.sleep(.2)
        yield


def put_in_place(base: Path, root: Path) -> None:
    """Backup, then the new files. If anything goes wrong, everything is as before."""
    with _alone(base):
        _put_in_place(base, root)


def _put_in_place(base: Path, root: Path) -> None:
    if _not_confirmed(_state(base)):  # it runs, or nobody could have asked for the next version. With a backup that is only half there nothing may go back
        _state(base, step="done", message="")
    backup = base / WORK / "backup"
    shutil.rmtree(backup, ignore_errors=True)
    new = json.loads((root / "_app" / MANIFEST).read_text(encoding="utf-8"))
    try:
        old = json.loads((base / "_app" / MANIFEST).read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError):
        old = {}  # started from the code: nothing is deleted
    files = [*(f for f in new["files"] if f not in LAST), f"_app/{MANIFEST}", *(f for f in LAST if f in new["files"])]
    gone = [f for f in old if f not in new["files"] and allowed(f) and (base / f).is_file()]
    added = [f for f in files if not (base / f).exists()]
    for f in [x for x in files if (base / x).exists()] + gone:
        (backup / f).parent.mkdir(parents=True, exist_ok=True)
        _copy(base / f, backup / f)
    before = current_programs(base)
    _state(base, step="replacing", **{"from": VERSION, "to": new["version"]}, added=added, gone=gone, programs=before, seen=False)
    try:
        programs = root / PROGRAMS / new["programs"]
        if before and before != new["programs"]:
            target = base / PROGRAMS / new["programs"]
            if not programs.is_dir() and not target.is_dir():
                raise RuntimeError("The package does not contain the new programs.")
            if programs.is_dir():
                shutil.rmtree(target, ignore_errors=True)
                if target.exists():  # the app runs with these programs since an update was interrupted
                    raise RuntimeError("Some files are in use. Please quit the app, start it again and repeat the update.")
                shutil.move(programs, target)
        for f in files:
            _put(root / f, base / f)
        if before and before != new["programs"]:  # last: until then the old Python starts
            _use(base, new["programs"])
        for f in gone:
            (base / f).unlink(missing_ok=True)
        _state(base, step="replaced")
    except (OSError, RuntimeError):
        _restore(base, "interrupted", seen=True)  # the player is told why, and can try it again at once
        raise


def restore(base: Path) -> None:
    """Puts everything back as it was before the update. Not if the new version has said by now that it runs: at its next start it removes what the old one needs."""
    with _alone(base):
        if _state(base).get("step") != "done":
            _restore(base)


def undo(base: Path, placed: bool = False) -> None:
    """The old files come back if there is a mixture, because one of them was in use when they should have come back before, or if the new ones are `placed` already."""
    steps = ("replacing", "restoring", "replaced") if placed else ("replacing", "restoring")
    if _state(base).get("step") in steps:
        with _alone(base):
            if _state(base).get("step") in steps:
                _restore(base, "interrupted", seen=True)


def give_up(base: Path, placed: bool) -> None:
    """The update ended with an error that the player is told, and the app goes on running. So it needs its old files.
    `placed`: it has put the new ones in place. The state alone does not say so: “replaced” can also be left from an update long ago, and its old files are those of another version."""
    with contextlib.suppress(OSError, RuntimeError):  # then the next try or the next start goes on with it
        undo(base, placed)
    discard(base)


def _restore(base: Path, then: str = "restored", **known) -> None:
    s, backup = _state(base), base / WORK / "backup"
    old = s.get("programs")
    old = old if old and (base / PROGRAMS / old).is_dir() else None  # better the new ones than none, then nothing would start any more
    new_ones = old and current_programs(base) != old  # the next start needs a Python that runs, and the new one is perhaps the reason for all this
    # back: are old files among the new ones? If all are new later on, somebody has unpacked them by hand, see repair()
    going_back = {"step": "restoring", "then": then, "back": not _complete(base, s.get("to"))}
    with contextlib.suppress(OSError):  # first of all, so that the next start goes on with it. On a full disk there is only room for it after the next line
        _state(base, **going_back)
        if new_ones:
            _use(base, old)
    discard(base)
    _state(base, **going_back)
    with contextlib.suppress(OSError):
        if new_ones:
            _use(base, old)
    first = [backup / f for f in LAST[::-1]]  # with these the next start can go on if this is interrupted as well
    for p in first:
        if p.is_file():
            _put(p, base / p.relative_to(backup))
    with contextlib.suppress(OSError):
        _state(base, back=True)
    for p in sorted(backup.rglob("*")):
        if p.is_file() and p not in first:
            _put(p, base / p.relative_to(backup))
    for f in s.get("added") or []:
        if allowed(f) and not (backup / f).exists():
            for name in (f, f + ".update"):  # the second one if the PC was switched off while it was being written, see _put()
                (base / name).unlink(missing_ok=True)
    if old:
        _use(base, old)
    _state(base, step=then, **known)


def _complete(base: Path, version: str | None) -> bool:
    """Is every file of this version in its place?"""
    try:
        new = json.loads((base / "_app" / MANIFEST).read_text(encoding="utf-8"))
        return new["version"] == version and current_programs(base) in (None, new["programs"]) and all(sha256(base / f) == h for f, h in new["files"].items())
    except (OSError, ValueError, KeyError):
        return False


def _refused(base: Path) -> bool:
    """Has the starter, or the shortcut for starting with Windows, taken the Python from before the update, and does the new one not start?"""
    name = current_programs(base)
    if not name or (base / PROGRAMS).resolve() not in Path(sys.executable).resolve().parents or (base / PROGRAMS / name).resolve() in Path(sys.executable).resolve().parents:
        return False
    try:
        return subprocess.run([str(python_of(base)), "-c", ""], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, creationflags=NO_WINDOW).returncode != 0
    except subprocess.TimeoutExpired:
        return False  # only slow
    except OSError:
        return True


def _written(base: Path) -> list[int]:
    """When the last files of the update were written. Unpacking them by hand gives them the time they have in the package."""
    return [(base / f).stat().st_mtime_ns if (base / f).exists() else 0 for f in LAST]


def _first_start(base: Path) -> None:
    _state(base, step="starting", since=time.time(), pid=os.getpid(), written=_written(base))


def _found(base: Path) -> dict:
    """The state, also if a virus scanner or a backup has it open for longer. Only if there is a mixture of two versions the app waits up to a minute more, the old one comes back then."""
    until = time.monotonic() + 60
    while True:
        try:
            return _state(base)
        except OSError:
            if time.monotonic() > until or _complete(base, VERSION):
                raise


def repair(base: Path) -> str | None:
    """At every start, before the rest of the app is loaded: was the PC switched off while an update replaced the files? Then there is a mixture of two versions.
    Everything goes back to the old one, and the update is offered again. If only the last step was missing, it is made up for.
    The same if the new version has been started before and did not get as far as it_runs(): if somebody still waited for it, the old one would be back by now.
    → “restart”: this process has loaded files that have been replaced. “busy”: another process is at it. Otherwise None."""
    try:
        found = _found(base)
        if found.get("step") in ("replacing", "restoring", "replaced", "starting") and VERSION not in (found.get("from", VERSION), found.get("to")):
            _patiently((base / WORK / "state.json").unlink)  # somebody has unpacked another version over it by hand, so nothing of that update is needed any more
            return None
        if found.get("step") not in ("replacing", "restoring") and not _not_confirmed(found):
            return None
        loaded = lambda: ([p.read_bytes() if (p := base / f).exists() else None for f in LAST], current_programs(base))  # noqa: E731
        before = loaded()
        with _alone(base):
            s = _state(base)
            if s.get("step") == found.get("step") != "restoring" and _refused(base):  # without the PC being switched off, wait_and_start() would have noticed it
                _restore(base)
                return "restart"
            mixed = s.get("step") == "replacing" or s.get("step") == "restoring" and s.get("back", True)  # up to 1.15.0 it did not say so
            if mixed and _complete(base, s.get("to")):  # “restoring”: somebody has unpacked the new version over the mixture by hand
                for f in s.get("gone") or []:
                    if allowed(f):
                        (base / f).unlink(missing_ok=True)
                _first_start(base)  # nobody has seen it run yet
            elif s.get("step") in ("replacing", "restoring"):
                _restore(base, s.get("then", "interrupted") if s["step"] == "restoring" else "interrupted")
            elif found["step"] in ("replacing", "restoring"):
                return "busy"  # it was not interrupted, another Armory was just installing it and goes on by itself
            elif s.get("step") == "replaced":  # this is the first start of the new version
                _first_start(base)
            elif s.get("step") == "starting" and abs(time.time() - s.get("since", 0)) > START_S:  # before that, the first start can still be on its way
                if s.get("written", now := _written(base)) != now and _complete(base, s.get("to")):  # somebody has unpacked the same version again
                    _first_start(base)
                else:
                    _restore(base, "interrupted")
        return "restart" if loaded() != before else None
    except (OSError, RuntimeError):
        return None  # the next start tries it again


def _not_confirmed(s: dict) -> bool:
    """The new files are in place, but nobody has said yet that they run. If it is the old version that runs now, somebody has unpacked it over them: nothing goes back then."""
    return s.get("step") in ("replaced", "starting") and s.get("to") == VERSION


def just_replaced(base: Path) -> bool:
    """Is this the first start of a new version?"""
    return _not_confirmed(_glance(base))


def not_counted(base: Path) -> None:
    """This process was the first start of the new version and has ended by itself, not with an error: no free port, an option it does not know, another Armory is running, or the
    player has quit it at once. That does not show that the version is broken, so the next start is its first one."""
    with contextlib.suppress(OSError, RuntimeError):
        if _state(base).get("pid") == os.getpid():
            with _alone(base, 5):
                if (s := _state(base)).get("step") == "starting" and s.get("pid") == os.getpid() and _not_confirmed(s):
                    _state(base, step="replaced")


def wait_for_first(base: Path) -> str | None:
    """Another process is at the first start of the new version right now, for example the one an update has just started. If this one took its port, that would look like a crash, and
    the old version would come back. So it waits. → “runs”, “back” (the old one comes back, whoever has waited for the new one starts it), or None: this is the first start itself"""
    end, waited, gone = time.monotonic() + START_S, False, 0.0
    while time.monotonic() < end:
        if s := _glance(base):
            if s.get("step") != "starting":
                return {"done": "runs", "restoring": "back", "restored": "back", "interrupted": "back"}.get(s.get("step")) if waited else None
            if s.get("pid") in (None, os.getpid()) or not 0 <= time.time() - s.get("since", 0) < START_S:
                return None
            if not _alive(s["pid"]):  # if somebody waits for it, the old files come back in a moment
                gone = gone or time.monotonic()
                if not waited or time.monotonic() - gone > 5:
                    return None
        waited = True
        time.sleep(.3)
    return None


def it_runs(base: Path) -> None:
    """The new version runs, so the update is done. The small program that waits for it says so, and the app itself too, because the PC can have been switched off meanwhile."""
    with contextlib.suppress(OSError, RuntimeError):
        if _not_confirmed(_state(base)):
            with _alone(base, 5):
                if _not_confirmed(_state(base)):
                    with contextlib.suppress(OSError):
                        _state(base, step="done", message="")
                        return
                    discard(base)  # the disk is full, and what was loaded is no longer needed
                    _state(base, step="done", message="")


def start_again(base: Path) -> None:
    """Ends this process and starts the app with the files that are there now."""
    window = not Path(sys.executable).stem.lower().endswith("w")
    p = subprocess.Popen([str(python_of(base, window)), "-X", "utf8", str(base / "_app/server.py"), *sys.argv[1:]])  # in the same folder as now: a path like “--base characters” counts from there
    sys.exit(p.wait() if window else 0)  # the console window belongs to this process


def discard(base: Path) -> None:
    """What an update has loaded. As long as it is there, a full disk stays full: the app could not save anything, and the old files could not be put back."""
    for p in (base / WORK / "new", base / WORK / "download"):
        shutil.rmtree(p, ignore_errors=True)


def tidy_up(base: Path) -> None:
    """After a successful start: the download and programs that are no longer used, also if the app was quit while it was still loading."""
    try:
        s = _state(base)
    except OSError:  # nobody knows what is still needed to go back
        return
    if kind(base) == "git" or not (base / WORK).is_dir() or s.get("step") in ("replacing", "restoring") or _not_confirmed(s):
        return
    discard(base)
    names = {f"_app/{MANIFEST}", f"{PROGRAMS}/current.txt", *(f for f in s.get("added") or [] if allowed(f))}
    for m in (base / "_app" / MANIFEST, base / WORK / "backup" / "_app" / MANIFEST):
        with contextlib.suppress(OSError, ValueError, KeyError):
            names.update(f for f in json.loads(m.read_text(encoding="utf-8"))["files"] if allowed(f))
    for f in names:
        (base / (f + ".update")).unlink(missing_ok=True)  # the PC was switched off while it was being written, see _put()
    if now := current_programs(base):
        for p in (base / PROGRAMS).iterdir():
            if p.is_dir() and p.name != now and p.resolve() not in Path(sys.executable).resolve().parents:
                shutil.rmtree(p, ignore_errors=True)


# --- Starting the new version ----------------------------------------------------------------------

def restart(base: Path, port: int, version: str, args: list[str]) -> None:
    """Starts the small program that waits for the end of the app and then starts the new version."""
    helper = base / WORK / "restart.py"
    shutil.copyfile(Path(__file__), helper)
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([sys.executable, "-X", "utf8", str(helper), str(base), str(port), version, str(os.getpid()), *args], env={**os.environ, "ARMORY_STARTED_IN": os.getcwd()},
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
    python, programs = python_of(base), current_programs(base)
    if programs and base / PROGRAMS / programs not in python.parents:  # another one would do for now, but the starter finds none the next time
        raise FileNotFoundError(str(base / PROGRAMS / programs))
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    # A path like “--base characters” counts from the folder in which the app was started. Up to 1.15.0 restart() does not say which one it is, and the app was always started in _app again
    folder = os.environ.get("ARMORY_STARTED_IN") or str(base / "_app")
    return subprocess.Popen([str(python), "-X", "utf8", str(base / "_app/server.py"), *args], cwd=folder, stdin=subprocess.DEVNULL,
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
    args = [*args, "--port", str(port)]  # the page and this program look for it there. If another program had the usual port when the app started, it can be free again by now
    try:
        p = _start(base, args)
    except OSError:  # Windows refuses it, or a virus scanner has moved the new Python away: like a version that ends at once
        p = None
    left = patience
    while p and left > 0:
        since = time.time()
        if _answers(port) == version or _glance(base).get("step") == "done":  # the app says so itself, also if it had to take another port
            it_runs(base)
            return True
        if p.poll() is not None:
            break
        time.sleep(0.5)
        left -= min(max(time.time() - since, .5), 5)  # the time the PC was asleep does not count
    if p:
        _stop(p)
    for wait in (0, 3, 10, 30):  # another program can have a file open, and nobody else brings the app back
        time.sleep(wait)
        with contextlib.suppress(OSError, RuntimeError):
            restore(base)
            break
    _start(base, args)  # in any case: at its start it tries the same once more
    return False


def result(base: Path) -> dict | None:
    """For the app after a restart: {"ok", "interrupted", "from", "to"} once, then None."""
    s = _glance(base)
    if s.get("step") not in ("done", "restored", "interrupted") or s.get("seen"):
        return None
    return {"ok": s["step"] == "done", "interrupted": s["step"] == "interrupted", "from": s.get("from"), "to": s.get("to")}


def failed(base: Path) -> str | None:
    """The version that did not start. It is not offered again on its own."""
    s = _glance(base)
    return s.get("to") if s.get("step") == "restored" else None


def mark_seen(base: Path) -> None:
    if _glance(base):
        _state(base, seen=True)


if __name__ == "__main__":
    wait_and_start(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4]), sys.argv[5:])
