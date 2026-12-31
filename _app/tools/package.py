# -*- coding: utf-8 -*-
"""Builds what players download: a folder with everything inside, so that nothing has to be installed.

    python tools/package.py <output folder> [--parts <folder for downloads>]

Result, for version 1.2.3:
    PoE2-Armory-1.2.3.zip       everything: the app, Python with the packages for tree screenshots, and Electron for the overlay
    PoE2-Armory-1.2.3-app.zip   only the app, for updates when the programs have not changed
    update.json                 what the update button reads: version, programs, sizes and checksums
    SHA256SUMS.txt

The programs (runtime.json) have fixed versions and checksums, a download that differs stops the build. Only files that are in Git get into
the package, so character folders, settings and downloaded game content can never end up in it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
APP = ROOT / "_app"
NAME = "PoE 2 Armory"  # folder inside the package
LEFT_OUT = ("tests/", ".github/", ".gitignore", ".gitattributes", "CONTRIBUTING.md", "CLAUDE.md", "ruff.toml", "Install.cmd", "docs/images/")  # nobody needs them for playing
LOCALES = {"en-US", "en-GB", "de", "fr", "es", "es-419", "pt-BR", "ru", "th", "ko", "ja", "zh-TW", "zh-CN"}  # of Electron, the languages of the game
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
sys.path.insert(0, str(APP))
import updates  # noqa: E402


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def part(entry: dict, folder: Path) -> Path:
    """Downloads a program once and checks it."""
    target = folder / entry["url"].rsplit("/", 1)[1]
    if not target.exists() or sha256(target) != entry["sha256"]:
        print("Loading", entry["url"])
        with urllib.request.urlopen(urllib.request.Request(entry["url"], headers=UA), timeout=120) as r, open(target, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
    if sha256(target) != entry["sha256"]:
        sys.exit(f"Wrong checksum: {target.name}. Nothing was built.")
    return target


def app_files() -> list[str]:
    """Everything that is in Git and that a player needs. The two files that can repair an interrupted update come first: up to 1.12.1 the app replaces its files in this order.
    Later versions replace these two last, whatever the order is here."""
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    files = sorted(f for f in out.split("\0") if f and not f.startswith(LEFT_OUT) and (ROOT / f).is_file())
    return [*updates.LAST, *(f for f in files if f not in updates.LAST)]


def build_programs(folder: Path, runtime: dict, parts: Path) -> None:
    """Python, its packages and Electron, each with its licence."""
    python, licences = folder / "python", folder / "licences"
    licences.mkdir(parents=True)
    with zipfile.ZipFile(part(runtime["python"], parts)) as z:
        z.extractall(python)
    shutil.copy(python / "LICENSE.txt", licences / "Python.txt")
    packages = python / "Lib" / "site-packages"
    for entry in runtime["packages"]:
        with zipfile.ZipFile(part(entry, parts)) as z:
            for n in z.namelist():
                # the tests and the header files of the packages are a quarter of their size
                if not any(x in n for x in ("/tests/", "/include/")) and not n.endswith((".pyi", ".lib", ".a")):
                    z.extract(n, packages)
                if "/licenses/" in n and not n.endswith("/") and n.count("/") <= 3:
                    (licences / f"{entry['name']} {Path(n).name}").write_bytes(z.read(n))
    # This file decides where Python looks for modules. Nothing on the PC of the player gets mixed in
    pth = next(python.glob("python*._pth"))
    pth.write_text("\n".join([pth.name.replace("._pth", ".zip"), ".", "Lib\\site-packages", "..\\..\\..\\_app"]) + "\n", encoding="utf-8")
    with zipfile.ZipFile(part(runtime["electron"], parts)) as z:
        for n in z.namelist():
            if not n.startswith("locales/") or Path(n).stem in LOCALES:
                z.extract(n, folder / "electron")
    # does it work? Only here on Windows, the programs are for Windows
    if sys.platform == "win32":
        subprocess.run([str(python / "python.exe"), "-I", "-B", "-c", "import numpy, PIL.Image, PIL.ImageDraw, ssl, ctypes; numpy.fft.rfft2(numpy.ones((4, 4)))"], check=True)
    for n in ("LICENSE", "LICENSES.chromium.html"):
        shutil.copy(folder / "electron" / n, licences / f"Electron {n}")


def pack(target: Path, folder: Path) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                z.write(p, f"{folder.name}/{p.relative_to(folder).as_posix()}")


def release_notes(version: dict, everything: str, package: str) -> str:
    """The text of the release on GitHub: first what matters, then every single change. GitHub makes links out of the commits."""
    areas = re.split(r"(?m)^(?=## )", everything.replace("\r", ""))[1:]
    amount = sum(z.startswith("- ") for a in areas for z in a.split("\n"))
    return "\n\n".join(z for z in [version["text"], *(f"### {n}\n" + "\n".join(f"- {z}" for z in items) for n, items in version["sections"]),
                                   f"**Download:** `{package}`, unpack it and run `Start Armory.cmd`. The other files are for the update button.",
                                   f"## All changes ({amount})", *(f"#{a.strip()}" for a in areas)] if z).strip() + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("output", type=Path)
    ap.add_argument("--parts", type=Path, help="keeps the downloads for the next build")
    args = ap.parse_args()
    version, out = updates.VERSION, args.output.resolve()
    parts = (args.parts or out / "parts").resolve()
    work = out / "work"
    shutil.rmtree(work, ignore_errors=True)
    parts.mkdir(parents=True, exist_ok=True)
    folder = work / NAME
    runtime = json.loads((APP / "tools" / "runtime.json").read_text(encoding="utf-8"))
    programs = updates.programs_id(runtime)

    files = app_files()
    for f in files:
        (folder / f).parent.mkdir(parents=True, exist_ok=True)
        data = (ROOT / f).read_bytes()
        if not f.endswith((".png", ".webp", ".gif")):  # the same line ends, wherever it is built. Windows needs its own for .cmd
            data = data.replace(b"\r\n", b"\n")
            data = data.replace(b"\n", b"\r\n") if f.endswith(".cmd") else data
        (folder / f).write_bytes(data)
    manifest = {"version": version, "programs": programs, "files": {f: sha256(folder / f) for f in files}}
    (folder / "_app" / updates.MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    small = out / f"PoE2-Armory-{version}-app.zip"
    pack(small, folder)

    build_programs(folder / updates.PROGRAMS / programs, runtime, parts)
    (folder / updates.PROGRAMS / "current.txt").write_text(programs + "\n", encoding="ascii")
    big = out / f"PoE2-Armory-{version}.zip"
    pack(big, folder)

    logs = {p.stem.partition(".")[2] or "en": p.read_text(encoding="utf-8") for p in ROOT.glob("CHANGELOG*.md")}
    if not any(v["version"] == version for v in updates.read_changelog(logs["en"])):
        sys.exit(f"CHANGELOG.md has no entry for {version}.")
    if version not in (everything := updates.all_changes(ROOT)):
        sys.exit(f"docs/changes/{version}.md is missing. Run python _app/tools/all_changes.py before the release commit.")
    info = {"version": version, "programs": programs, "changelog": logs, "all_changes": everything,
            **{kind: {"name": p.name, "size": p.stat().st_size, "sha256": sha256(p)} for kind, p in (("app", small), ("full", big))}}
    (out / "update.json").write_text(json.dumps(info, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "SHA256SUMS.txt").write_text("".join(f"{info[k]['sha256']}  {info[k]['name']}\n" for k in ("app", "full")), encoding="ascii", newline="\n")  # sha256sum -c fails with the line ends of Windows
    notes = next(v for v in updates.read_changelog(logs["en"]) if v["version"] == version)  # text of the release on GitHub
    (out / "notes.md").write_text(release_notes(notes, everything[version], big.name), encoding="utf-8")
    for p in (small, big):
        print(f"{p.name}: {p.stat().st_size / 1e6:.1f} MB")
    print(f"{len(files)} files of the app, programs {programs}, unpacked {sum(p.stat().st_size for p in folder.rglob('*') if p.is_file()) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
