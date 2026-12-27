"""Runs two versions of the app on the same data, operates both in the same way and reports every visible difference.

    python compare.py                      base version against the working folder, in English and German
    python compare.py --lang en            only one language
    python compare.py --self-test          change a label and a calculated value on purpose: both must be reported
    python compare.py --new <commit>       another version instead of the working folder: a commit or a folder that contains _app

Compared are visible texts, form values, tooltips, dialogs, size and look of every element, elements that are wider than their
container, JavaScript errors, every request to the AI, the log, the files of the profile and what the overlay program does.
Needs Node.js, and the packages from requirements.txt. Exit code 1 if there is a difference.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import difflib
import functools
import glob
import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from scenario import prepare_profile

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
BASE = "26163b2"  # the first commit of the branch english-codebase: the last version with German code
# Two halves that do not depend on each other, to use more than one processor
HALVES = {"1": "views,character,loot,stash,skills,tree", "2": "campaign,endgame,advisor,archive,setup,overlay_program,languages,quit,restart"}
PROPERTIES = re.findall(r"'([\w-]+)'", (HERE / "page.js").read_text(encoding="utf-8").split("const PROPERTIES = [", 1)[1].split("];", 1)[0])


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=REPO, check=True, capture_output=True).stdout


def checkout(ref: str | None, target: Path) -> None:
    """A version of the app in its own folder; None = the working folder with all changes."""
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    if ref and (Path(ref) / "_app").is_dir():
        shutil.copytree(ref, target, dirs_exist_ok=True)
        return
    if ref:
        subprocess.run(["tar", "-x", "-C", str(target)], input=git("archive", ref), check=True)
        return
    for name in git("ls-files", "-co", "--exclude-standard", "-z").decode().split("\0"):
        if name and (REPO / name).is_file():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / name, target / name)


def load_data(app: Path, work: Path, profile: Path) -> None:
    """Lets the app download its images and data. Pages come from the cache, so both versions get the same ones."""
    folder = work / f"load-{app.parent.name}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    prepare_profile(folder / "base", profile, "en")
    for _ in range(2):  # the pictures of the recommended supports are only known after the first round
        load_once(app, work, folder)
    if not list((app / "_app" / "tree-data").glob("*.json")):
        raise SystemExit(f"{app} has no data, the comparison would be worthless")


def load_once(app: Path, work: Path, folder: Path) -> None:
    port = free_ports(1)[0]
    (folder / "clock").write_text("2026-12-18 12:00:00")
    (folder / "clock.done").unlink(missing_ok=True)
    log = open(folder / "log", "a")
    p = subprocess.Popen([sys.executable, str(HERE / "boot.py"), str(app / "_app" / "server.py"), str(folder / "clock"), str(work / "cache"), "online", "--base", str(folder / "base"),
                          "--port", str(port), "--no-browser", "--no-logger", "--no-overlay", "--game-log", str(HERE.parent / "client.txt")], stdout=log, stderr=log)
    try:
        for _ in range(9000):
            if (folder / "clock.done").exists():
                return
            if p.poll() is not None:
                break
            time.sleep(.1)
        raise SystemExit(f"The data could not be loaded, see {folder / 'log'}")
    finally:
        p.kill()
        p.wait()


def labels() -> dict:
    """English label → the German ones, from the language file of the base version and, for everything newer, of this one."""
    d = json.loads(git("show", f"{BASE}:_app/static/languages/en.json"))
    out: dict = {}
    for part in ("texte", "server"):
        for german, english in d[part].items():
            plain = [re.sub(r"<[^>]+>", "", x) for x in (english, german)]
            out.setdefault(plain[0], []).append(plain[1])
    d = json.loads((REPO / "_app/static/languages/de.json").read_text(encoding="utf-8"))
    for part in ("texts", "server"):
        for english, german in d[part].items():
            if isinstance(german, str) and english not in out:
                out[english] = [german]
    return out


def workers() -> int:
    """As many runs at a time as processors and memory allow: one browser needs about 900 MB."""
    try:
        free = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text()).group(1)) / 900_000
    except (OSError, AttributeError):
        free = 2
    return max(1, int(min((os.cpu_count() or 2) + 1, free)))


def free_ports(n: int) -> list[int]:
    """Starts of n blocks with ten free ports each: other programs may use some of them."""
    out: list[int] = []
    for start in range(8800, 9800, 10):
        try:
            for port in range(start, start + 10):
                with socket.socket() as s:
                    s.bind(("127.0.0.1", port))
        except OSError:
            continue
        out.append(start)
        if len(out) == n:
            return out
    raise SystemExit("There are not enough free ports between 8800 and 9800.")


def run(version: str, part: str, port: int, work: Path, profile: Path, browser: str) -> dict:
    """part: "en1" = first half in English."""
    out, folder, lang = work / f"{version}-{part}.json", work / f"run-{version}-{part}", part[:-1]
    app = folder / "app"
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(work / version / "app", app, symlinks=True)
    r = subprocess.run([sys.executable, str(HERE / "scenario.py"), str(app), str(folder), str(profile), lang, str(port), str(work / "labels.json"), browser, str(out)],
                       capture_output=True, text=True, env={**os.environ, "COMPARE_PARTS": HALVES[part[-1]]})
    if r.returncode or r.stderr:
        print(f"--- {version}, {part}:\n{r.stdout[-1500:]}{r.stderr[-4000:]}")
    if r.returncode:
        raise SystemExit(1)
    return json.loads(out.read_text(encoding="utf-8"))


# Fixed values in the data files that have an English name now
RENAMED = {"haupt": "main", "ende": "final", "aufstieg": "trial", "eigener": "own", "zauber": "spells", "angriffe": "attacks", "physisch": "physical", "feuer": "fire",
           "kaelte": "cold", "blitz": "lightning", "flueche": "curses", "klassisch": "classic", "saphir": "sapphire", "bernstein": "amber", "rubin": "ruby"}

# Header lines in gear.txt
HEADERS = {"waffe:": "weapon:", "kopf:": "helmet:", "brust:": "body:", "amulett:": "amulet:", "hände:": "gloves:", "füße:": "boots:", "gürtel:": "belt:",
           "leben flask:": "life flask:", "gold:": "gold:"}


def read_english(app: Path):
    """Texts that the base version stored in German, in English: the function ls() of the base version itself."""
    spec = importlib.util.spec_from_file_location("base_translation", app / "_app" / "translation.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    (getattr(module, "activate", None) or module.aktivieren)("en")
    return functools.cache(lambda text: module.ls(text) if len(text) < 300 and "\n" not in text else text)


def values(x, english) -> list:
    """The values of a JSON file without its field names, so that a renamed field or a text stored in English is no difference."""
    if isinstance(x, dict):
        return [values(v, english) for v in x.values()]
    if isinstance(x, str):
        return RENAMED.get(x) or re.sub(r"^aufstieg-(?=\d$)", "trial-", english(x))
    return [values(v, english) for v in x] if isinstance(x, list) else x


def lines(a: list[str], b: list[str]) -> list[str]:
    return [x for x in difflib.unified_diff(a, b, lineterm="", n=1) if not x.startswith(("---", "+++", "@@"))]


def compare(a: dict, b: dict, lang: str, show: int, english) -> int:
    """Prints the differences and returns how many there are."""
    found = 0

    def report(where: str, what: list[str]) -> None:
        nonlocal found
        found += 1
        if found <= show:
            print(f"\n[{lang}] {where}")
            for x in what[:30]:
                print("   " + x[:400])
            if len(what) > 30:
                print(f"   … {len(what) - 30} more lines")
    names = [s["name"] for s in a["steps"]]
    if names != [s["name"] for s in b["steps"]]:
        report("the steps are not the same", lines(names, [s["name"] for s in b["steps"]]))
    other = {s["name"]: s for s in b["steps"]}
    for s in a["steps"]:
        t = other.get(s["name"])
        if not t:
            continue
        for key in ("text", "notes"):
            if s[key] != t[key]:
                report(f"{s['name']}: {'visible text' if key == 'text' else 'dialogs and errors'}", lines(s[key], t[key]))
        if new := [x for x in t["wide"] if x not in s["wide"]]:
            report(f"{s['name']}: wider than the container", new)
        if s["looks"] != t["looks"] and s["text"] == t["text"]:
            out = [f"{len(s['looks'])} elements, now {len(t['looks'])}"] if len(s["looks"]) != len(t["looks"]) else []
            for x, y in zip(s["looks"], t["looks"]):
                if x != y:
                    why = [] if x[1] == y[1] else [f"position {x[1]} → {y[1]}"]
                    for k, m in zip(x[2:], y[2:]):
                        if k != m:
                            why += [f"{p}: {v} → {w}" for p, v, w in zip(PROPERTIES, a["styles"][k].split("|"), b["styles"][m].split("|")) if v != w]
                    out.append(f"{x[0][-70:]}: {'; '.join(why)[:300] or 'different'}")
            report(f"{s['name']}: look", out)
    for key, title in (("log", "log of the server"), ("overlay", "overlay program")):
        if a[key] != b[key]:
            report(title, lines(a[key], b[key]))
    for i, (x, y) in enumerate(zip(a["requests"], b["requests"])):
        if x != y:
            flat = lambda r: json.dumps(r, ensure_ascii=False, indent=1).replace("\\n", "\n").splitlines()  # noqa: E731
            report(f"request {i + 1} to the AI ({x['kind']})", lines(flat(x), flat(y)))
    if len(a["requests"]) != len(b["requests"]):
        report("requests to the AI", [f"{len(a['requests'])}, now {len(b['requests'])}"])
    fa, fb = a["files"], b["files"]
    if lost := sorted(set(fa) - set(fb)):
        report("files that are missing now", lost)
    for name in sorted(set(fa) & set(fb)):
        if fa[name] != fb[name]:
            x, y = fa[name], fb[name]
            try:
                x, y = (json.dumps(values(json.loads(t), english), ensure_ascii=False, indent=1) for t in (x, y))
            except ValueError:
                x, y = ("\n".join(HEADERS.get(z.lower(), z) for z in t.split("\n")) for t in (x, y))
            if x != y:
                report(f"file {name}", lines(x.splitlines(), y.splitlines()))
    return found


def sabotage(app: Path) -> None:
    """Two deliberate mistakes, described so that they survive every rename."""
    page, items = app / "_app" / "static" / "index.html", app / "_app" / "poeitem.py"
    for p, old, new in ((page, r"PoE 2 Armory</span>", "PoE 2 Armoury</span>"), (items, r"\+ ([^+]+) \* (\w+)\.get\(\"str\", 0\)", r'+ 3 * \2.get("str", 0)')):
        text, n = re.subn(old, new, p.read_text(encoding="utf-8"), count=1)
        assert n == 1, f"nothing to change in {p.name}"
        p.write_text(text, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default=BASE, help=f"version to compare with (default: {BASE})")
    ap.add_argument("--new", help="commit or folder to check (default: the working folder)")
    ap.add_argument("--lang", default="en,de")
    ap.add_argument("--work", default=str(Path(tempfile.gettempdir()) / "armory-compare"), help="folder for downloads and results; keep it to save time")
    ap.add_argument("--profile", choices=("old", "new"), default="old", help="which tests/demo the new version gets: the one of the base version or the current one")
    ap.add_argument("--show", type=int, default=25, help="how many differences to print")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    work = Path(a.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    parts = [x + h for x in a.lang.split(",") for h in HALVES]
    found = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/*headless*shell")))
    browser = os.environ.get("COMPARE_BROWSER") or (found[-1] if found else "")
    (work / "labels.json").write_text(json.dumps(labels()), encoding="utf-8")

    # The result of the base version stays valid until the base or the comparison itself changes
    tools = hashlib.sha256(b"".join(p.read_bytes() for p in sorted([*HERE.glob("*.py"), *HERE.glob("*.js"), HERE.parent / "items.json", HERE.parent / "client.txt"]) if p.name != "compare.py"))
    stamp = f"{git('rev-parse', a.base).decode().strip()} {tools.hexdigest()}"
    known = work / "base.stamp"
    done = json.loads(known.read_text()) if known.exists() else {}
    todo = [x for x in parts if done.get(x) != stamp or not (work / f"base-{x}.json").exists()]
    old = work / "base" / "app" / "tests" / "demo"
    if not (work / "base" / "data.done").exists():
        checkout(a.base, work / "base" / "app")
        load_data(work / "base" / "app", work, old)
        (work / "base" / "data.done").touch()
    checkout(a.new, work / "new" / "app")
    if a.self_test:
        sabotage(work / "new" / "app")
    load_data(work / "new" / "app", work, old)
    profile = old if a.profile == "old" else work / "new" / "app" / "tests" / "demo"
    jobs = [("base", x) for x in todo] + [("new", x) for x in parts]
    with concurrent.futures.ThreadPoolExecutor(workers()) as pool:
        results = dict(zip(jobs, pool.map(lambda j: run(*j[0], j[1], work, old if j[0][0] == "base" else profile, browser), zip(jobs, free_ports(len(jobs))))))
    if todo:
        known.write_text(json.dumps({**done, **{x: stamp for x in todo}}))
    n, english = 0, read_english(work / "base" / "app")
    for x in parts:
        base = results.get(("base", x)) or json.loads((work / f"base-{x}.json").read_text(encoding="utf-8"))
        new = results[("new", x)]
        failed = [f"{s['name']}: {t}" for s in base["steps"] for t in s["notes"] if "FAILED" in t]
        if failed:
            print(f"[{x}] Steps that do not work in the base version, the scenario needs a correction:\n   " + "\n   ".join(failed))
        print(f"[{x}] {len(base['steps'])} steps, {sum(len(s['text']) for s in base['steps'])} texts, {sum(len(s['looks']) for s in base['steps'])} looks, {len(base['requests'])} requests to the AI")
        n += compare(base, new, x, a.show, english)
    print(f"\n{n} difference(s)." if n else "\nNo difference.")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
