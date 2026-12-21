"""Looks for texts that do not fit: cut off, on top of each other, sticking out of their box or needing more lines than in German.

    python layout.py                     every language of the app, compared with German
    python layout.py --lang fr,es        only these
    python layout.py --lang fr --shots shots    also saves a screenshot of every view
    python layout.py --self-test         makes a few German texts too long: they must be reported

Opens every tab, the setup, the design panel, the dialogs and the quest tracker with tests/demo, in both designs, in the browser and in the
overlay, in several widths. What German reports as well is not new. Every language is checked twice, next to an English game and next to a
game in the same language. Needs the same packages as compare.py, see README.md. Exit code 1 if something does not fit.
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import compare
from scenario import HERE, TABS, Overlay, Run, sync_playwright

sys.path.insert(0, str(HERE.parent.parent / "_app"))
import game_language  # noqa: E402
import poeitem  # noqa: E402

BROWSER, OVERLAY, TRACKER = (1120, 1366, 1700, 2560), (900, 1180, 1700), (340,)
MODEL = "de"
WORSE = 12  # pixels more than in German: then it is reported although German has the same place
# Texts of the self-test that cannot be broken into lines: a tab, a label of the character panel, a button in a dialog
TOO_LONG = {"Loot": "Beutestückeübersicht mit allem", "Life": "Lebensenergievorratsanzeige", "Cancel": "Vorgangsofortabbrechenundallesunverändertlassenwieesvorherwarundbleibt"}

RING = poeitem.parse("Item Class: Rings\nRarity: Rare\nDoom Hold\nSapphire Ring\n--------\nRequires: Level 12\n--------\nItem Level: 20\n--------\n{ Prefix Modifier }\n+24 to maximum Life")
# Answers of the server that need downloads or a newer version of the app
ANSWERS = {
    "/api/pob-code": {
        "sets": {k: [{"id": "1", "title": "Maps", "active": True}, {"id": "2", "title": "", "active": False}] for k in ("item_set", "skill_set", "tree")}, "chosen": {"item_set": "1", "skill_set": "1", "tree": "1"},
        "items": [{"slot": "weapon2", "label": "Weapon (set 2)", "title": "Doom Hold", "item": RING, "unread": [], "problem": None, "now": "Behemoth Post", "same": False},
                  {"slot": "flask1", "label": "Life Flask", "title": "Dizzying Colossal Life Flask of the Verdant", "item": RING, "unread": [], "problem": None, "now": "Compact Colossal Mana Flask of the Plentiful", "same": False},
                  {"slot": "ring1", "label": "Ring 1", "title": "Maelström Nail", "no_tier": True, "item": RING, "unread": ["+(10-20) to maximum Life"], "problem": None, "now": None, "same": False},
                  {"slot": "body", "label": "Body Armour", "title": "Grim Shroud", "item": RING, "unread": [], "problem": None, "now": "Grim Shroud", "same": True},
                  {"slot": "weapon", "label": "Weapon", "title": "Thunder Pole", "item": None, "unread": [], "now": "Behemoth Post", "same": False,
                   "problem": "This kind of weapon has elemental damage of its own, and the code does not say how much. Copy this item in the game."}],
        "missing": [{"label": "Offhand (set 2)", "now": "Pale Lantern"}], "skills": [{"name": "Entangle", "level": 10, "quality": 0, "supports": ["Rapid Casting I", "Magnified Area I"], "now": True, "same": False},
                                                                                   {"name": "Thunderstorm", "level": 9, "quality": 0, "supports": [], "now": False, "same": False}],
        "weapon_supports": ["Zenith II"], "missing_skills": ["Attrition"], "passives": {"amount": 49, "now": 53, "same": False},
        "values": {"rows": [{"key": k, "value": v, "now": n} for k, v, n in (("str", 48, 41), ("dex", 59, 59), ("int", 61, 61), ("life", 976, 914), ("es", 86, 86), ("mana", 378, 366), ("spirit", 60, 60),
                                                                             ("fire", 76, 64), ("cold", 75, 75), ("lightning", 75, 83), ("chaos", 7, 7))], "same": False, "armour": 208, "evasion": 255,
                   "problem": "A flask or charm is switched on in Path of Building 2, so they are higher than in the game. Switch it off there, then generate and copy the code again."},
        "quests": [{"name": "Beira of the Rotten Pack (Clearfell)", "reward": "+10% Cold", "same": False}, {"name": "Medallion (Valley of the Titans)", "reward": "+1 charm slot, 30% increased Charm Effect Duration", "same": False}],
        "open_quests": ["The Crowbell", "Una's Hut", "Kabala, Constrictor Queen", "The Molten Vault"],
        "who": {"level": 44, "class": "Druid", "ascendancy": "Oracle", "act": 3, "now": {"level": 40, "class": "Druid", "ascendancy": "Oracle"}},
        "infos": ["The app does not record jewels. Left out: 2", "The code does not say which attribute the attribute nodes give (4 in this tree)."]},
    "/api/update": {"available": "9.9.9", "version": "1.0.1", "kind": "source", "size": 9e7, "at_start": True, "changes": [{"version": "9.9.9", "date": "2026-12-18", "text": "A text.", "sections": [
        [name, ["One"]] for name in ("Important", "New", "Changed", "Fixed", "Known issues")]}]},
    "/api/build-file": {"give_way": True, "builds": [{
        "name": "Spirit of the forest", "author": "Somebody", "ascendancy": "Oracle", "target": target, "description": "A text.", "tree": {"amount": 40, "notables": ["Heart of Oak"]},
        "skills": [{"skill": "Entangle", "supports": ["Rapid Casting I"], "levels": [1, 40]}], "gear": [{"slot": "Body Armour", "item": "Vaal Cuirass", "values": ["Life"], "optional": ["Spirit"], "levels": [40, 100]}],
        "now": {"tree": {"amount": 38, "source": "pasted image from 2026-12-18"}, "skills": {"amount": 1, "same": True}, "gear": None},
        "infos": ["Unknown gems, skipped: Nothing", "There is no passive tree in this file. Use a screenshot of the guide for it."]} for target in ("4", "level:40")]},
}
# Dialogs, opened with the functions of the page: the same ones as with the buttons
DIALOGS = {
    "question": "askYesNo(L`Move all ${12} items to the archive?`, L('Archive', 'button'))",
    "text": "askText(L('Name of your own target, e.g. “Endgame budget” or “Endgame expensive”:'))",
    "name": "askWithName(L`Really delete “${'Briarwen'}”?`, 'Briarwen', L('Delete'))",
    "delete a character": "deleteCharacter()",
    "screenshot": "chooseScreenshot(L('It should show the whole character panel of the game.'))",
    "build files": "chooseBuildFiles()",
    "build file": "previewBuildFiles([{ name: 'a.build' }, { name: 'b.build' }])",
    "export code": "choosePobCode()",
    "export code, preview": "api('/api/pob-code', { action: 'check' }).then(r => previewPobCode('x', r))",
    "equip": "(d => askEquip(d, d.comparison.variants[0].slot))(drops.find(d => d.comparison?.variants?.length))",
    "update": "showUpdate()",
    "what is new": "showChangelog()",
    "self-test": "showSelfTest({})",
}

COVERED = """() => {
  const found = [];
  for (const e of document.querySelectorAll('.tab.active :is(button, input, select, summary, a)')) {
    if (!e.checkVisibility() || e.disabled) continue;
    e.scrollIntoView({ block: 'center' });
    const r = e.getBoundingClientRect(), top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (r.width < 2 || !top || e.contains(top) || top.contains(e) || [...(e.labels || [])].some(l => l.contains(top)) || !top.closest('.tab.active')) continue;
    found.push(`${e.id || e.innerText || e.className} cannot be clicked, ${top.className || top.id || top.tagName} is on top of it`);
  }
  scrollTo(0, 0);
  return found;
}"""


class Layout(Run):
    """One language: opens everything and measures it in every width."""

    def check(self, shots: Path | None) -> dict:
        self.found, self.shots = {}, shots
        self.start()
        with sync_playwright() as pw:
            self.browser = pw.chromium.launch(executable_path=self.browser_path or None, args=["--disable-dev-shm-usage"])
            self.overlay = Overlay(self.app / "_app" / "overlay" / "main.js", self.port)
            for kind, path, widths in (("browser", "/", BROWSER), ("overlay", "/?overlay=1", OVERLAY)):
                for theme in ("modern", "classic"):
                    self.open(f"{path}{'&' if '?' in path else '?'}design={theme}", bridge=kind == "overlay", width=1420)
                    self.settle()
                    self.page.add_script_tag(path=str(HERE / "fit.js"))
                    self.views(f"{kind} {theme}", widths, kind == "overlay")
                    self.page.context.close()
            for theme in ("modern", "classic"):
                self.open("/static/tracker.html", bridge=True, width=340)
                self.page.evaluate("t => localStorage.setItem('armory-design', JSON.stringify({ theme: t, palette: 'sapphire' }))", theme)
                self.page.reload()
                self.settle()
                self.page.add_script_tag(path=str(HERE / "fit.js"))
                self.measure(f"tracker {theme}", "quests", TRACKER)
                self.page.context.close()
            self.overlay.close()
            self.browser.close()
        self.stop()
        self.ai.close()
        return self.found

    def measure(self, where: str, view: str, widths: tuple, area: str = "") -> None:
        for w in widths:
            self.page.set_viewport_size({"width": w, "height": 900 if w > 400 else 600})
            self.page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
            self.found[f"{where} | {view} | {w}"] = self.page.evaluate("a => window.__fit(a)", area)
            if self.shots and (w in (1366, 1180) or w == 340):
                name = re.sub(r"[^\w-]+", "-", f"{where} {view} {w}")
                self.page.screenshot(path=str(self.shots / f"{name}.png"), full_page="overlay" not in where, timeout=60000)

    def clickable(self, where: str, view: str, widths: tuple) -> None:
        """Nothing invisible may lie on top of a button or a field."""
        for w in widths:
            self.page.set_viewport_size({"width": w, "height": 900})
            for x in self.page.evaluate(COVERED):
                raise RuntimeError(f"{where}, {view}, {w} px: {x}")

    def js(self, code: str) -> None:
        self.page.evaluate(f"() => {{ {code}; }}")
        self.settle_open()

    def settle_open(self) -> None:
        """Like settle(), but a dialog stays open."""
        end = time.monotonic() + 30
        self.go()
        while time.monotonic() < end and not self.page.evaluate("window.__rest()"):
            time.sleep(.04)
        self.page.evaluate("window.__rest()")

    def views(self, where: str, widths: tuple, overlay: bool) -> None:
        for tab in ("character", "campaign", "endgame", "skills", "tree", "stash", "loot", "advisor", "archive"):
            self.js(f"showTab('{tab}')")
            self.page.evaluate("document.querySelectorAll('main details:not([open])').forEach(d => { d.open = true; })")
            self.settle_open()
            self.measure(where, tab, widths)
            self.clickable(where, tab, widths)
            if tab == "campaign":
                self.js("openBuilder({ classes: ['Rings', 'Boots'], rarities: ['Rare'], level: 60, rows: [{ mods: [{ text: '+#% to Fire Resistance', min: 25 }, { text: '+# to maximum Life', min: null }], not: false }], rest: ['\"abc\"'] })")
                self.measure(where, "search builder", widths, "#search-builder")
                self.js("closeBuilder()")
            if tab == "stash":
                self.js("$('#stash-view').click()")
                self.measure(where, "stash as list", widths)
            if tab == "skills":
                self.js("SKILLS.gem_mode = true; SKILLS.target = { id: SKILLS.groups[1]?.id, name: SKILLS.groups[1]?.name }; renderSkills()")
                self.measure(where, "skills, gem mode", widths)
            if tab == "advisor":
                for p in self.page.evaluate("AI.d.list.map(x => x.id)"):
                    self.js(f"AI.shown = '{p}'; renderAi()")
                    self.measure(where, f"advisor, AI {p}", widths, "#ai-window")
        self.js("showTab('character')")
        self.js("gearMode(true)")
        self.page.wait_for_function("S.status.gear_mode && !document.querySelector('#gear-switch').hidden")
        self.measure(where, "character, overwriting the gear", widths)
        self.js("gearMode(false)")
        self.page.wait_for_function("!S.status.gear_mode")
        if overlay:
            self.js("$('#ov-settings').click()")
            self.measure(where, "overlay settings", widths, "#ov-panel")
            self.js("$('#ov-settings').click()")
        else:
            self.js("$('#design-button').click()")
            self.measure(where, "design panel", widths, "#design-panel")
            self.js("document.getElementById('design-panel').hidden = true")
        self.page.evaluate("answers => { const real = api; api = async (path, ...more) => answers[path] || real(path, ...more); }", ANSWERS)
        for name, call in DIALOGS.items():
            self.js(call)
            with contextlib.suppress(Exception):
                self.page.wait_for_selector("dialog[open]", timeout=4000)
            if not self.page.locator("dialog[open]").count():
                raise RuntimeError(f"the dialog “{name}” does not open ({where})")
            self.settle_open()
            self.measure(where, f"dialog: {name}", widths, "dialog[open]")
            self.page.evaluate("document.querySelectorAll('dialog').forEach(d => d.remove())")
        for fresh in (False, True):
            self.js(f"openSetup(0, {str(fresh).lower()})")
            for i in range(3 if fresh else 11):
                self.js(f"setupGo({i})")
                self.page.evaluate("document.querySelectorAll('#setup details:not([open])').forEach(d => { d.open = true; })")
                self.measure(where, f"setup{' of a new character' if fresh else ''}, page {i + 1}", widths, "#setup")
            self.js("SETUP.new = false; $('#setup').hidden = true; document.body.classList.remove('setup-open')")


def news(found: dict, model: dict) -> dict:
    """{(kind, place): {"text", "where": [views], "by"}} for everything German does not have."""
    out: dict = {}
    for view, r in found.items():
        known = {}
        for kind, place, _, by in model.get(view, {}).get("problems", []):
            known[kind, place] = max(by, known.get((kind, place), 0))
        items = [(kind, place, text, by) for kind, place, text, by in r["problems"] if by > known.get((kind, place), -WORSE) + WORSE]
        lines = model.get(view, {}).get("lines", {})
        items += [("more lines than in German" if place != "the header" else "higher than in German", place, f"{lines[place]} → {n}", n - lines[place])
                  for place, n in r["lines"].items() if place in lines and n > lines[place]]
        for kind, place, text, by in items:
            e = out.setdefault((kind, re.sub(r":\d+", "", place)), {"text": text, "where": [], "by": 0})
            e["where"].append(view)
            if by > e["by"]:
                e.update(by=by, text=text)
    return out


def places(views: list[str]) -> str:
    """“browser modern 1120, 1366: character, loot; overlay …”"""
    out: dict = {}
    for v in dict.fromkeys(views):
        where, view, width = v.split(" | ")
        out.setdefault(where, ({}, {}))
        out[where][0][width] = out[where][1][view] = None
    return "; ".join(f"{where} {', '.join(sorted(widths, key=int))}: {', '.join(list(names)[:4])}{f' … {len(names)} views' if len(names) > 4 else ''}" for where, (widths, names) in out.items())


def prepare(app: Path, work: Path, code: str) -> None:
    """Lets the app load the texts of the game in this language, with the pages from the cache."""
    folder = work / f"load-game-{code}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    compare.prepare_profile(folder / "base", HERE.parent / "demo", "en")
    settings = folder / "base" / "armory-settings.json"
    settings.write_text(json.dumps({**json.loads(settings.read_text(encoding="utf-8")), "game_language": code}), encoding="utf-8")
    (folder / "clock").write_text("2026-12-18 12:00:00")
    words, tree = (app / "_app" / "game-data" / f"{name}-{code}.json" for name in ("language", "tree"))
    with open(folder / "log", "w") as log:
        p = subprocess.Popen([sys.executable, str(HERE / "boot.py"), str(app / "_app" / "server.py"), str(folder / "clock"), str(work / "cache"), "online", "--base", str(folder / "base"),
                              "--port", str(compare.free_ports(1)[0]), "--no-browser", "--no-logger", "--no-overlay", "--game-log", str(HERE.parent / "client.txt")], stdout=log, stderr=log)
        try:
            for _ in range(600):  # the app loads one text after the other: everything is there when it has written nothing new for a while
                time.sleep(1)
                if words.exists() and tree.exists() and time.time() - words.stat().st_mtime > 15:
                    return
        finally:
            p.kill()
            p.wait()
    raise SystemExit(f"The texts of the game in “{code}” could not be loaded, see {folder / 'log'}")


def run(app: Path, work: Path, code: str, game: bool, port: int, browser: str, shots: Path | None, change: dict | None = None) -> dict:
    """game: the game runs in the same language. change: other texts for the self-test."""
    folder = work / f"run-layout-{code}{'-game' if game else ''}{'-changed' if change else ''}"
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(app, folder / "app", symlinks=True)
    if change:
        p = folder / "app" / "_app" / "static" / "languages" / f"{code}.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        assert set(change) <= set(d["texts"]), "the self-test uses texts that do not exist any more"
        d["texts"].update(change)
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    r = Layout(folder / "app", folder, HERE.parent / "demo", "en", port, {}, browser)
    settings = r.base / "armory-settings.json"
    settings.write_text(json.dumps({**json.loads(settings.read_text(encoding="utf-8")), "language": code, "game_language": code if game else "en"}), encoding="utf-8")
    if shots:
        shots = shots / f"{code}{'-game' if game else ''}"
        shots.mkdir(parents=True, exist_ok=True)
    try:
        return r.check(shots)
    finally:
        if getattr(r, "server", None) and r.server.poll() is None:
            r.server.kill()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lang", help="default: every language except English and German")
    ap.add_argument("--game", choices=("both", "yes", "no"), default="both", help="next to a game in the same language (yes), an English one (no) or both")
    ap.add_argument("--work", default=str(Path(tempfile.gettempdir()) / "armory-compare"), help="folder for downloads and results, the same one as for compare.py")
    ap.add_argument("--shots", help="folder for screenshots")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    work = Path(a.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    found = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/*headless*shell")))
    browser = os.environ.get("COMPARE_BROWSER") or (found[-1] if found else "")
    shots = Path(a.shots).resolve() if a.shots else None

    # The app with its downloads. The texts of the game stay, everything else is the working folder
    app, keep = work / "layout" / "app", work / "layout-data"
    data = app / "_app" / "game-data"
    if data.exists():
        keep.mkdir(exist_ok=True)
        for p in [*data.glob("language-*.json"), *data.glob("tree-*.json")]:
            shutil.copy2(p, keep / p.name)
    compare.checkout(None, app)
    compare.load_data(app, work, HERE.parent / "demo")
    for p in keep.glob("*.json") if keep.exists() else ():
        shutil.copy2(p, data / p.name)

    languages = a.lang.split(",") if a.lang else sorted(p.stem for p in (app / "_app" / "static" / "languages").glob("*.json") if p.stem != MODEL)
    if a.self_test:
        languages = []
    ports, total = iter(compare.free_ports(60)), 0  # a port that was just in use stays blocked for a while
    for game in (False, True) if a.game == "both" else (a.game == "yes",):
        todo = [c for c in languages if not game or c in game_language.LANGUAGES]
        if game:
            for c in (MODEL, *todo):
                if not (data / f"tree-{c}.json").exists():
                    prepare(app, work, c)
        model = run(app, work, MODEL, game, next(ports), browser, shots)
        jobs = [(c, None) for c in todo] + ([(MODEL, TOO_LONG)] if a.self_test else [])
        for c, change in jobs:
            result = news(run(app, work, c, game, next(ports), browser, shots, change), model)
            print(f"\n[{c}{', game in the same language' if game else ''}] {len(result)} place(s) where something does not fit")
            for (kind, place), e in sorted(result.items(), key=lambda x: (x[0][0], -len(x[1]["where"]))):
                print(f"  {kind}: “{e['text']}” ({e['by']}) in {place}\n      {places(e['where'])}")
            total += len(result)
            if change:
                missing = [k for k, v in change.items() if not any(v[:20] in e["text"] or v in e["text"] for e in result.values())]
                print("The self-test found every text that is too long." if not missing else f"NOT FOUND: {missing}")
                total = len(missing)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
