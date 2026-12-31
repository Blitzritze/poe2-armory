"""Writes the complete list of what has changed in a version, made out of the titles of the commits.

    python _app/tools/all_changes.py            the version in updates.py, everything since the tag before
    python _app/tools/all_changes.py 1.17.0     a version that has a tag already

CHANGELOG.md sums a version up for players. This list goes with it: into the release on GitHub, and into the app behind “See more”.
Run it right before the release commit. It only counts what players get: feat, fix and perf, not tests or documents.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "_app"))
import updates  # noqa: E402

NEW = "New"
AREAS = {"ai": "AI", "tree": "Passive tree", "search": "Search strings", "import": "Build files and export codes", "update": "Updates", "app": "The app itself", "pob": "Path of Building 2",
         "data": "Game data and saving", "market": "Loot", "death": "What killed me?", "deaths": "What killed me?", "ui": "Design", "i18n": "Languages", "language": "Languages", "numbers": "Damage",
         "gems": "Skills", "profiles": "Characters", "example": "Introduction", "advisor": "AI", "self-test": "Self-test", "server": "The app itself"}
AREA = re.compile(r"(feat|fix|perf)(?:\(([^)]+)\))?!?: (.+)")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout


def grouped(commits: list[tuple[str, str]]) -> list[tuple[str, list[str]]]:
    """[(short hash, title)] → [("New", ["Compare Runic Ward (420c8a8)"]), ("AI", […]), …], the areas with the most changes first."""
    areas: dict[str, list[str]] = {}
    for commit, title in commits:
        if not (m := AREA.fullmatch(title)):
            continue
        kind, scope, text = m.groups()
        area = NEW if kind == "feat" else AREAS.get(scope or "app") or scope.replace("-", " ").capitalize()
        areas.setdefault(area, []).append(f"{text[0].upper()}{text[1:]} ({commit})")
    return sorted(areas.items(), key=lambda a: (a[0] != NEW, -len(a[1]), a[0]))


def main() -> None:
    version = sys.argv[1] if len(sys.argv) > 1 else updates.VERSION
    tags = sorted((t for t in git("tag", "--list", "v*").split()), key=lambda t: updates.version_key(t))
    before = [t for t in tags if updates.version_key(t) < updates.version_key(version)][-1]
    until = f"v{version}" if f"v{version}" in tags else "HEAD"
    log = git("log", "--no-merges", "--full-history", "--abbrev=7", "--format=%h%x09%s", f"{before}..{until}", "--", "_app", ":(exclude)_app/tools", "*.cmd")
    areas = grouped([tuple(z.split("\t", 1)) for z in log.splitlines()])
    amount = sum(len(z) for _, z in areas)
    if not amount:
        sys.exit(f"Nothing for players between {before} and {until}.")
    target = ROOT / "docs" / "changes" / f"{version}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"# All changes in {version}\n\nEvery single change since {before[1:]}. [CHANGELOG.md](../../CHANGELOG.md) sums them up.\n"
                      + "".join(f"\n## {area} ({len(lines)})\n\n" + "".join(f"- {z}\n" for z in lines) for area, lines in areas), encoding="utf-8", newline="\n")
    print(f"{target.relative_to(ROOT)}: {amount} changes since {before}")


if __name__ == "__main__":
    main()
