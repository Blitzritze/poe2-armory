"""One run of the comparison: starts an app, operates it like a player and records everything that is visible.

The app is a black box. Controls are found by their visible text, tooltip or position, never by id, class or data attribute.
German labels come from the language file of the base version, so the steps below are written in English only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import traceback
import urllib.request
import zlib
from pathlib import Path

from playwright.sync_api import sync_playwright

import fake_ai
import items

HERE = Path(__file__).resolve().parent
TABS = ["Character", "Campaign", "Endgame", "Skills", "Passive Tree", "Stash", "Loot", "Advisor", "Archive", "Settings"]
START = "2026-12-18 12:00:00"
# Controls with a new label since the base version, in English and German
RENAMED = {"Read latest screenshot": ["Read screenshot", "Screenshot einlesen"]}


# Reading a tree screenshot takes long and needs a lot of memory: one at a time, and the same script with the same image only once
READER = """#!{python}
import fcntl, hashlib, subprocess, sys
from pathlib import Path
cache = Path({str_cache})
cache.mkdir(exist_ok=True)
files = [a for a in sys.argv[1:] if Path(a).is_file()]
out = cache / hashlib.sha256(b"".join(Path(a).read_bytes() for a in files) + sys.argv[-1].encode()).hexdigest()
with open(cache / "lock", "w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    if not out.exists():
        r = subprocess.run([sys.executable, *sys.argv[1:]], capture_output=True)
        if r.returncode:
            sys.exit(r.stderr.decode()[-2000:])
        out.write_bytes(r.stdout)
sys.stdout.buffer.write(out.read_bytes())
""".replace("{str_cache}", "{cache!r}")


def png(width: int, height: int, colour: tuple) -> bytes:
    raw = b"".join(b"\0" + bytes(colour) * width for _ in range(height))
    part = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw)) + part(b"IEND", b"")


def prepare_profile(base: Path, profile: Path, lang: str) -> None:
    """A copy of tests/demo with loot, old answers in both languages and an archive."""
    shutil.copytree(profile, base)
    c = base / "Briarwen"
    settings = json.loads((base / "armory-settings.json").read_text(encoding="utf-8"))
    (base / "armory-settings.json").write_text(json.dumps({k: lang if v == "en" else v for k, v in settings.items()}), encoding="utf-8")
    copied = [(f"11:{20 + i}:00", "", t) for i, t in enumerate(json.loads((HERE.parent / "items.json").read_text(encoding="utf-8")))] + items.EXTRA
    (c / "drops.txt").write_bytes("".join(f"===== 2026-12-18 {t}{v} =====\r\n" + x.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n\r\n" for t, v, x in copied).encode("utf-8"))
    with open(c / "ai-history.md", "a", encoding="utf-8") as f:
        f.write(items.HISTORY)
    with open(c / "history.md", "a", encoding="utf-8") as f:  # entries from before a change of the language
        f.write("- 2026-12-16 10:00 (App) Level 38 erreicht (laut Spiel-Log)\n- 2026-12-16 09:00 (App) Gale League als Stiefel angelegt, Old Spur abgelegt.\n")
    (c / "archive" / "before the app").mkdir(parents=True, exist_ok=True)
    (c / "archive" / "2026-12-18_app.txt").write_bytes(f"===== 2026-12-18 10:00:00 =====\r\n{items.OLD_BOOTS}\r\n\r\n===== 2026-12-18 10:05:00 · angelegt (Helm) =====\r\n{items.PLAIN}\r\n\r\n".encode())
    (c / "archive" / "before the app" / "old notes.txt").write_text("Notes from before.\n", encoding="utf-8")


class Overlay:
    """The overlay program in electron.js."""

    def __init__(self, main: Path, port: int):
        self.p = subprocess.Popen(["node", str(HERE / "electron.js"), str(main), str(port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.n, self.seen = 0, []

    def do(self, cmd: str, **more):
        self.n += 1
        self.p.stdin.write(json.dumps({"id": self.n, "cmd": cmd, **more}) + "\n")
        self.p.stdin.flush()
        for line in self.p.stdout:
            if line.startswith('{"id"'):
                r = json.loads(line)
                if r["error"]:
                    self.seen.append("ERROR " + r["error"].splitlines()[0])
                return r["result"]
        self.seen.append("ERROR the overlay program has ended")
        return None

    def log(self) -> list[str]:
        self.seen += self.do("log") or []
        return self.seen

    def close(self) -> None:
        self.p.stdin.close()
        self.p.wait(10)


class Run:
    def __init__(self, app: Path, work: Path, profile: Path, lang: str, port: int, labels: dict, browser: str | None):
        self.app, self.work, self.lang, self.port, self.labels, self.browser_path = app, work, lang, port, labels, browser
        self.ai_port, self.ports = port + 1, [port]
        self.base, self.clock, self.game_log = work / "base", work / "clock", work / "Client.txt"
        self.record: dict = {"steps": [], "styles": {}}
        self.notes: list[str] = []
        self.answers: list = []
        self.minute, self.since, self.opened = 0, time.monotonic(), False
        self.page = None
        self.prepare(profile)
        self.ai = fake_ai.FakeAI(self.ai_port)
        fake_ai.programs(work / "bin", self.ai_port)

    # --- Preparation ------------------------------------------------------------------------------------------------

    def prepare(self, profile: Path) -> None:
        prepare_profile(self.base, profile, self.lang)
        c = self.base / "Briarwen"
        shots = self.work / "home" / "Pictures" / "Screenshots"
        shots.mkdir(parents=True)
        self.shot(shots / "shot.png", png(40, 30, (90, 60, 30)), 1797580000)
        self.shot(c / "panel.png", png(50, 30, (30, 60, 90)), 1797580000)
        (self.app / "patchnotes").mkdir(exist_ok=True)
        (self.app / "patchnotes" / "1.0.2 Patch Notes.md").write_text("# 1.0.2\n- Entangle deals more damage.\n- Something about towers.\n", encoding="utf-8")
        shutil.copy2(HERE.parent / "client.txt", self.game_log)
        self.clock.write_text(START)
        try:
            import numpy, PIL  # noqa: F401, E401 - only for reading tree screenshots
            exe = self.app / "_app" / ".venv" / "Scripts" / "python.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text(READER.format(python=sys.executable, cache=str(self.work.parent / "trees")), encoding="utf-8")
            exe.chmod(0o755)
        except ImportError:
            print("numpy or Pillow is missing: tree screenshots are not compared")

    @staticmethod
    def shot(p: Path, data: bytes, when: int) -> None:
        p.write_bytes(data)
        os.utime(p, (when, when))

    # --- Server -----------------------------------------------------------------------------------------------------

    def start(self) -> None:
        env = {"PATH": f"{self.work / 'bin'}:/usr/bin:/bin", "HOME": str(self.work / "home"), "TZ": "Europe/Berlin", "LANG": "C.UTF-8", "PYTHONUNBUFFERED": "1",
               "PYTHONDONTWRITEBYTECODE": "1", "OLLAMA_HOST": f"127.0.0.1:{self.ai_port}", "LOCALAPPDATA": str(self.work / "home" / "AppData"), "PYTHONUTF8": "1"}
        self.out = open(self.work / "server.log", "a", encoding="utf-8")
        self.server = subprocess.Popen([sys.executable, str(HERE / "boot.py"), str(self.app / "_app" / "server.py"), str(self.clock), str(self.work.parent / "cache"), "offline",
                                        "--base", str(self.base), "--port", str(self.port), "--no-browser", "--no-logger", "--no-overlay", "--offline", "--game-log", str(self.game_log)],
                                       stdout=self.out, stderr=subprocess.STDOUT, env=env)
        for _ in range(600):  # several runs at a time can make the start slow
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=2).read()
                return
            except OSError:
                if self.server.poll() is not None:
                    break
                time.sleep(.1)
        raise RuntimeError("the server does not start:\n" + (self.work / "server.log").read_text(encoding="utf-8")[-3000:])

    def stop(self) -> None:
        if self.server.poll() is None:
            self.server.terminate()
        self.server.wait(10)
        self.out.close()

    # --- Browser ----------------------------------------------------------------------------------------------------

    def open(self, path: str, bridge: bool = False, width: int = 1600):
        ctx = self.browser.new_context(viewport={"width": width, "height": 1300}, locale="en-GB", timezone_id="Europe/Berlin", permissions=["clipboard-read", "clipboard-write"])
        ctx.add_init_script(path=str(HERE / "page.js"))
        page = ctx.new_page()
        page.set_default_timeout(5000)
        if bridge:  # the real preload script, connected to the real main.js
            page.expose_function("__ipc", lambda channel, args: self.overlay.do("ipc", channel=channel, args=args))
            source = (self.app / "_app" / "overlay" / ("tracker-preload.js" if "tracker" in path else "preload.js")).read_text(encoding="utf-8")
            page.add_init_script("(() => { const on = {}; window.__fire = c => (on[c] || []).forEach(f => f({})); (require => {" + source + "})(() => ({"
                                 "contextBridge: { exposeInMainWorld: (n, a) => { window[n] = a; } }, ipcRenderer: { invoke: (c, ...a) => window.__ipc(c, a), send: (c, ...a) => window.__ipc(c, a),"
                                 "on: (c, f) => { (on[c] = on[c] || []).push(f); } } })); })();")
        page.on("pageerror", lambda e: self.notes.append(f"JavaScript error: {e}"))
        page.on("console", lambda m: self.notes.append(f"console: {m.text}") if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.on("dialog", self.dialog)
        ctx.route(re.compile(r"^https?://(?!127\.0\.0\.1)"), lambda r: r.fulfill(body=""))
        page.goto(f"http://127.0.0.1:{self.port}{path}{'&' if '?' in path else '?'}holiday=none")  # whatever day it is
        self.page = page
        return page

    def dialog(self, d) -> None:
        self.notes.append(f"{d.type}: {d.message}" + (f" [{d.default_value}]" if d.default_value else ""))
        a = self.answers.pop(0) if self.answers else True
        d.dismiss() if a is False else d.accept(a if isinstance(a, str) else d.default_value or "")

    def own_dialog(self) -> bool:
        """Answers an open <dialog> of the page like one of the browser and writes it down in the same way."""
        d = self.page.locator("dialog[open]")
        if not d.count():
            return False
        field, buttons = d.locator("input:not([type=file])"), d.locator("button:enabled").locator("visible=true")
        kind = "prompt" if field.count() else "confirm" if buttons.count() > 1 else "alert"
        value = field.input_value() if field.count() else ""
        self.notes.append(f"{kind}: {d.locator('p').first.inner_text()}" + (f" [{value}]" if value else ""))
        a = self.answers.pop(0) if self.answers else True
        if isinstance(a, str) and field.count():
            field.fill(a)
        buttons.nth(1 if a is False and buttons.count() > 1 else 0).click()
        return True

    def settle(self, updates: bool = True) -> None:
        if updates:
            self.go()
        end = time.monotonic() + 90
        while time.monotonic() < end:
            try:
                if self.page.evaluate("window.__rest ? window.__rest() : false"):
                    if not self.own_dialog():
                        return
                    self.go()
            except Exception:  # noqa: BLE001, S110 - the page is being loaded again
                pass
            time.sleep(.04)
        self.notes.append("the page does not come to rest")

    def go(self) -> None:
        """Lets the page update itself again."""
        try:
            self.page.evaluate("window.__go && window.__go()")
        except Exception:  # noqa: BLE001, S110 - the page is being loaded again
            pass

    # --- Recording --------------------------------------------------------------------------------------------------

    def clean(self, s: str) -> str:
        s = s.replace(str(self.app), "<app>").replace(str(self.work), "<work>").replace(f":{self.ai_port}", ":<ai>")
        for p in self.ports:
            s = s.replace(f":{p}", ":<port>").replace(f"={p}", "=<port>")
        s = re.sub(r"/tmp/armory-ai-\w+", "<tmp>", s)
        return re.sub(r"(?<=[·,] )\d+(?:[.,]\d+)? s\b", "<n> s", s)

    def see(self, name: str, looks: bool = False) -> None:
        self.settle()
        while self.opened and self.open_visible():  # from here on without updates
            self.settle(updates=False)
        self.opened = False
        r = self.page.evaluate("l => window.__look(l)", looks)
        self.notes += [f"opened: {u}" for u in self.page.evaluate("window.__opened.splice(0)")]
        styles = []
        for at, box, *style in r["looks"]:
            keys = []
            for s in style:
                s = self.clean(s)
                k = hashlib.blake2b(s.encode(), digest_size=6).hexdigest()
                self.record["styles"][k] = s
                keys.append(k)
            styles.append([at, box, *keys])
        self.record.setdefault("seconds", {})[name] = round(time.monotonic() - self.since, 1)
        self.since = time.monotonic()
        self.record["steps"].append({"name": name, "text": [self.clean(t) for t in r["text"]], "looks": styles, "wide": sorted(set(map(self.clean, r["wide"]))),
                                     "notes": list(dict.fromkeys(map(self.clean, self.notes)))})
        self.notes = []

    def step(self, name: str, *actions, looks: bool = False) -> None:
        """Runs the actions one after the other, then records the page. The clock moves on by a minute."""
        self.minute += 1
        self.clock.write_text(f"2026-12-18 {12 + self.minute // 60:02d}:{self.minute % 60:02d}:00")
        for a in actions:
            try:
                a()
            except Exception as e:  # noqa: BLE001 - a missing control must not end the whole run
                self.notes.append(f"ACTION FAILED: {str(e).splitlines()[0][:200]}")
                if os.environ.get("COMPARE_DEBUG"):
                    traceback.print_exc()
        self.see(name, looks)

    # --- Actions ----------------------------------------------------------------------------------------------------

    def label(self, english: str, *values) -> list[str]:
        out = ([english] if self.lang == "en" else self.labels.get(english) or [english]) + RENAMED.get(english, [])
        for i, v in enumerate(values):
            out = [x.replace(f"{{{i}}}", str(v)) for x in out]
        return out

    def find(self, english: str, *values, nth: int = 0, start: bool = False, tags: str | None = None, inside=None, raw: bool = False):
        opt = {"start": start, **({"tags": tags} if tags else {})}
        labels = [english] if raw else self.label(english, *values)
        el = self.page.evaluate_handle("([l, n, o, i]) => window.__find(l, n, { ...o, inside: i })", [labels, nth, opt, inside]).as_element()
        if not el:  # it can be folded up in one of the versions
            el = self.page.evaluate_handle("([l, n, o, i]) => { const e = window.__find(l, n, { ...o, inside: i || document.querySelector('.tab.active'), folded: true }); if (e) window.__unfold(e); return e; }",
                                           [labels, nth, opt, inside]).as_element()
            self.settle()
        if not el:
            raise LookupError(f"no control “{english}” (number {nth + 1})")
        return el

    def click(self, english: str, *values, **kw):
        def do():
            for attempt in range(5):
                try:
                    el = self.find(english, *values, **kw)
                    el.click(timeout=2500)
                    break
                except LookupError:
                    raise
                except Exception:  # noqa: BLE001 - drawn anew in the same moment
                    if attempt == 4:
                        raise
            self.settle()
        return do

    def tab(self, english: str):
        return self.click(english, tags="header nav button")

    def at(self, selector: str, nth: int = 0):
        """Clicks a control by what it does, for the ones that have another name or place in one of the versions. Opens what it is folded in."""
        def do():
            el = self.page.locator(selector).nth(nth).element_handle(timeout=2500)
            el.evaluate("e => window.__unfold(e)")
            self.settle()
            self.page.locator(selector).nth(nth).click(timeout=2500)
            self.settle()
        return do

    def has_settings(self) -> bool:
        """Since 1.9.0 there is a tab for everything that was in a panel at the top right and in the advisor before."""
        return self.page.evaluate("!!document.querySelector('#tab-settings')")

    def tabs(self, steps: int = 1) -> list[str]:
        """The tabs of this version. For a missing one the clock moves on by as many steps as it takes, so that both versions write the same times."""
        there = [t for t in TABS if t != "Settings" or self.has_settings()]
        self.minute += steps * (len(TABS) - len(there))
        return there

    def settings(self, english: str = ""):
        """To the settings: the tab, or the place where they were before. english: that tab, without it the panel."""
        def do():
            if self.has_settings():
                self.tab("Settings")()
            elif english:
                self.tab(english)()
            else:
                self.page.locator("#design-button, #ov-settings").locator("visible=true").first.click()
                self.settle()
        return do

    def equip(self, nth: int, bought: bool = False):
        """The n-th button that equips an item from the loot, the same one in both versions."""
        def do():
            d = self.page.evaluate("([n, bought]) => drops.slice().reverse().filter(d => d.item && !d.waystone && !!(d.vendor || d.market) === bought).flatMap(d => (d.comparison?.variants || []).filter(v => !v.also).map(v => [d.id, v.slot]))[n]",
                                   [nth, bought])
            self.at(f'[data-action="equip"][data-id="{d[0]}"][data-slot="{d[1]}"]')()
        return do

    def value(self, field: str, text: str):
        """A field of the character panel."""
        def do():
            if self.page.locator("#char-edit").count() and not self.page.evaluate("charEditing"):
                self.at("#char-edit")()
            self.page.locator(f'[data-field="{field}"]').fill(text)
            self.settle()
        return do

    def fill(self, english: str, text: str, key: str = "", **kw):
        def do():
            el = self.find(english, tags="input, textarea", **kw)
            el.fill(text)
            if key:
                el.press(key)
            self.settle()
        return do

    def fill_at(self, selector: str, nth: int, text: str):
        def do():
            el = self.page.locator(selector).locator("visible=true").nth(nth)
            el.fill(text)
            el.dispatch_event("change")
            self.settle()
        return do

    def choose(self, nth: int, option: int | str, area: str = "main"):
        """Selects an option of the n-th visible choice, by position or by its text."""
        def do():
            el = self.page.locator(f"{area} select").locator("visible=true").nth(nth)
            if isinstance(option, str):
                labels = [o for o in el.locator("option").all_inner_texts() if any(x.lower() in o.lower() for x in self.label(option))]
                el.select_option(label=labels[0])
            else:
                el.select_option(index=option if option >= 0 else el.locator("option").count() + option)
            self.settle()
        return do

    def tick(self, nth: int, area: str = "main"):
        """Clicks the n-th visible check box."""
        def do():
            self.page.locator(f"{area} input[type=checkbox]").locator("visible=true").nth(nth).click()
            self.settle()
        return do

    def reloads(self, action):
        """An action after which the page loads itself again."""
        def do():
            self.go()
            with self.page.expect_event("load", timeout=15000):
                action()
            self.settle()
        return do

    def say(self, *answers):
        return lambda: self.answers.extend(answers)

    def refresh(self) -> None:
        """The page has to update itself once more before it counts as at rest, e.g. because the clock has moved on."""
        self.page.evaluate("window.__stale()")

    def open_all(self) -> None:
        self.opened = True  # see() repeats it, because an update can close sections again
        for _ in range(9):  # closed sections can contain further ones
            if not self.open_visible():
                break
            self.settle()

    def open_visible(self) -> int:
        return self.page.evaluate("() => { const d = [...document.querySelectorAll('main details:not([open])')].filter(x => x.checkVisibility()); d.forEach(x => { x.open = true; }); return d.length; }")

    def close_all(self) -> None:
        self.page.evaluate("document.querySelectorAll('main details[open]').forEach(x => { x.open = false; })")

    def paste_image(self, data: bytes = png(20, 20, (200, 50, 50))) -> None:
        self.page.evaluate("b => { const d = new DataTransfer(); d.items.add(new File([new Uint8Array(b)], 'x.png', { type: 'image/png' })); "
                           "document.body.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); }", list(data))
        time.sleep(.2)
        self.settle()

    def hover_images(self, name: str, limit: int = 40) -> None:
        """Tooltips: the element right after <main>, for every picture on the page."""
        out = []
        for el in self.page.locator("main img").locator("visible=true").element_handles()[:limit]:
            try:
                el.scroll_into_view_if_needed()
                el.hover(force=True, timeout=2000)
                out.append(self.clean(self.page.evaluate("document.querySelector('main').nextElementSibling.innerText").replace("\n", " / ")))
            except Exception as e:  # noqa: BLE001
                out.append(f"no tooltip: {str(e).splitlines()[0][:80]}")
        self.page.mouse.move(2, 2)
        self.record["steps"].append({"name": name, "text": out, "looks": [], "wide": [], "notes": self.notes})
        self.notes = []

    def game(self, *lines: str):
        def do():
            with open(self.game_log, "a", encoding="utf-8") as f:
                for x in lines:
                    f.write(items.CLIENT_LINE.format(time=self.clock.read_text()[11:], text=x))
            rounds = self.work / "clock.rounds"
            before, end = rounds.stat().st_size, time.monotonic() + 30
            while rounds.stat().st_size < before + 2:  # one round can be running already, the next one certainly reads the new lines
                if time.monotonic() > end:
                    raise RuntimeError("the app does not read the game log")
                time.sleep(.02)
            self.refresh()
            self.settle()
        return do

    def wait_for(self, *parts: str):
        def do():
            self.go()
            for _ in range(300):
                if any(p in self.page.evaluate("document.body.innerText") for p in parts):
                    return self.settle()
                time.sleep(.1)
            raise LookupError(f"“{parts[0]}” does not appear")
        return do

    def wait_enabled(self, english: str):
        def do():
            self.go()
            for _ in range(600):
                if self.find(english).is_enabled():
                    return self.settle()
                time.sleep(.1)
            raise LookupError(f"“{english}” stays disabled")
        return do

    # --- The steps --------------------------------------------------------------------------------------------------

    def all_views(self, kind: str) -> None:
        for theme in ("Modern", "Classic"):
            self.step(f"{kind}, {theme}: choose the theme", self.settings(), self.at(f'[data-dw-theme="{theme.lower()}"] >> visible=true'), looks=True)
            self.page.mouse.click(3, 700)
            if kind != "browser" and not self.has_settings():
                self.settings()()
            for t in self.tabs(2):
                self.step(f"{kind}, {theme}: {t}", self.tab(t), looks=True)
                self.step(f"{kind}, {theme}: {t}, everything open", self.open_all, looks=True)
                self.close_all()

    def play(self) -> None:
        self.start()
        with sync_playwright() as pw:
            self.browser = pw.chromium.launch(executable_path=self.browser_path, args=["--disable-dev-shm-usage"])
            self.overlay = Overlay(self.app / "_app" / "overlay" / "main.js", self.port)
            only = os.environ.get("COMPARE_PARTS", "").split(",")
            self.open("/")
            for part in (self.views, self.character, self.loot, self.stash, self.skills, self.tree, self.campaign, self.endgame, self.advisor, self.archive, self.setup,
                         self.overlay_program, self.languages, self.quit, self.restart):
                if only[0] and part.__name__ not in only:
                    continue
                try:
                    part()
                except Exception as e:  # noqa: BLE001
                    self.notes.append(f"PART FAILED: {part.__name__}: {str(e).splitlines()[0][:300]}")
                    if os.environ.get("COMPARE_DEBUG"):
                        traceback.print_exc()
            self.record["overlay"] = sorted({self.clean(x) for x in self.overlay.log()})
            self.overlay.close()
            self.browser.close()
        self.stop()
        self.ai.close()
        if self.notes:
            self.record["steps"].append({"name": "end", "text": [], "looks": [], "wide": [], "notes": self.notes})
        self.record["requests"] = json.loads(self.clean(json.dumps(self.ai.requests, ensure_ascii=False)))
        self.record["log"] = sorted({self.clean(x.rstrip()) for x in (self.work / "server.log").read_text(encoding="utf-8").splitlines() if x.strip() and "offline (not in the cache" not in x})
        self.record["files"] = {p.relative_to(self.work).as_posix(): self.clean(p.read_text(encoding="utf-8", errors="replace")) for root in (self.base,) for p in sorted(root.rglob("*"))
                                if p.is_file() and p.suffix in (".json", ".md", ".txt")}
        tests = self.record["files"]["base/armory-settings.json"]  # how many seconds a suitability test took
        self.record["files"]["base/armory-settings.json"] = re.sub(r'("(?:sekunden|seconds)": )\d+', r"\g<1>0", tests)
        s = self.app / "_app" / "overlay" / "settings.json"
        self.record["files"]["overlay settings"] = s.read_text(encoding="utf-8") if s.exists() else "none"

    def views(self) -> None:
        self.step("start", looks=True)
        self.main = self.page
        self.all_views("browser")
        self.open("/?overlay=1", bridge=True, width=1420)
        self.step("overlay: start", looks=True)
        self.all_views("overlay")
        self.page.context.close()
        self.page = self.main
        self.step("theme back to modern", self.settings(), self.at('[data-dw-theme="modern"] >> visible=true'))
        for colour in ("Amber", "Emerald", "Amethyst", "Ruby", "Ice", "Graphite", "Sapphire"):
            self.step(f"accent colour {colour}", self.click(colour, tags="button"), looks=colour in ("Amber", "Ruby"))
        self.page.keyboard.press("Escape")

    def character(self) -> None:
        self.tab("Character")()
        self.hover_images("character: item tooltips")
        self.step("character: open an item in the wiki", lambda: self.page.locator("main img").locator("visible=true").nth(1).click())
        self.step("character: change values", self.value("level", "41"), self.value("life", "950"), self.value("cold", "99"), looks=True)
        self.step("character: reset", self.at("#char-reset"))
        self.step("character: read the screenshot", self.click("Read screenshot"))
        self.step("character: apply", self.click("Apply"))
        self.step("character: other act", self.choose(0, 3))
        self.step("character: act back", self.choose(0, 2))
        self.step("character: gear of the guide", self.click("Read guide screenshot"))
        self.step("character: gear of the guide, pasted", self.paste_image)
        self.open_all()
        self.see("character: everything open after the changes")

    def loot(self) -> None:
        self.tab("Loot")()
        self.hover_images("loot: tooltips", 8)
        for i in range(0, 19, 3):
            self.step(f"loot: ask about item {i + 1}", self.click("Ask AI", nth=i))
        self.step("loot: check all", self.click("Check all with AI"))
        self.step("loot: check everything again", self.click("Re-check everything"))
        self.step("loot: check the kept items", self.click("Check kept items"))
        self.step("loot: it is a drop", self.at('[data-action="source"][data-vendor=""]'))
        self.step("loot: it is a vendor item", self.at('[data-action="source"][data-vendor="1"]'))
        self.step("loot: keep", self.at('[data-action="keep"]', 2))
        self.step("loot: buy and keep", self.click("Bought: keep"))
        self.step("loot: equip, but cancel", self.say(False), self.equip(0))
        self.step("loot: equip", self.equip(1))
        self.step("loot: buy and equip", self.equip(0, True))
        self.step("loot: archive one", self.click("Archive", tags="main button"))
        kept = self.page.evaluate("(a => a && [a.id, a.comparison.variants[0].slot])(kept.slice().reverse().find(a => a.comparison?.variants?.length))")
        self.step("loot: equip a kept item", self.at(f'[data-kept="equip"][data-id="{kept[0]}"][data-slot="{kept[1]}"]'))
        self.step("loot: remove a kept item", self.at('[data-kept="remove"]'))
        self.open_all()
        self.see("loot: everything open after the changes")
        self.step("loot: archive all, but cancel", self.say(False), self.click("Archive all"))
        self.step("loot: archive all", self.click("Archive all"))
        self.step("loot: check everything without drops", self.click("Re-check everything"))

    def stash(self) -> None:
        self.tab("Stash")()
        first = "main section button"
        names = [x for x in self.page.locator(first).locator("visible=true").all_inner_texts() if x.strip()]
        for i, _n in enumerate(names[:-1]):
            self.step(f"stash: tab {i + 1}", lambda i=i: self.page.locator(first).locator("visible=true").nth(i).click(), looks=True)
            for j in range(4):  # groups with a second row of tabs
                more = self.page.locator(first).locator("visible=true")
                if more.count() > len(names) + j:
                    self.step(f"stash: tab {i + 1}.{j + 1}", lambda j=j: more.nth(len(names) - 1 + j).click(), looks=True)
        self.page.locator(first).locator("visible=true").nth(0).click()
        self.hover_images("stash: tooltips", 30)
        self.step("stash: change an amount", self.say("7"), lambda: self.page.locator("main section img").locator("visible=true").nth(0).click())
        self.step("stash: change nothing", self.say(False), lambda: self.page.locator("main section img").locator("visible=true").nth(1).click())
        self.step("stash: as list", self.click("As list"), looks=True)
        self.step("stash: change an amount in the list", self.fill_at("main input[type=number], main input[data-stash]", 2, "33"))
        self.step("stash: as stash", lambda: self.page.mouse.click(5, 5), self.click("As stash"))
        self.step("stash mode on", lambda: self.page.locator("header label").locator("visible=true").nth(0).click())
        self.step("stash mode off", lambda: self.page.locator("header label").locator("visible=true").nth(0).click())

    def skills(self) -> None:
        self.tab("Skills")()
        self.hover_images("skills: tooltips", 40)
        self.step("skills: Gem mode", self.click("Turn on Gem mode"), looks=True)
        self.step("skills: record supports", self.at('[data-sk="target"]', 1), looks=True)
        self.step("skills: Gem mode off", self.click("Turn off Gem mode"))
        self.step("skills: remove a support", self.at('[data-sk="remove_support"]'))
        self.step("skills: remove a skill, but cancel", self.say(False), self.at('[data-sk="delete"]'))
        self.step("skills: remove a skill", self.at('[data-sk="delete"]', 3))
        self.step("skills: compare with the guide", self.click("Compare with guide"))
        self.step("skills: read the guide", self.click("Read guide screenshot"))
        self.step("skills: read the guide, pasted", self.paste_image)
        self.step("skills: everything open", self.open_all)

    def tree(self) -> None:
        self.tab("Passive Tree")()
        self.settle()
        canvas = self.page.locator("main canvas")
        box = canvas.bounding_box()
        tips = []

        def tips_of(name: str) -> None:
            tips.clear()
            for y in range(1, 12, 2):
                for x in range(2, 20, 2):
                    self.page.mouse.move(box["x"] + box["width"] * x / 20, box["y"] + box["height"] * y / 12)
                    t = self.page.evaluate("(e => e.style.display === 'none' ? '' : e.innerText)(document.querySelector('main').nextElementSibling)").replace("\n", " / ")
                    if t:
                        tips.append(f"{x},{y} {t}")
            self.record["steps"].append({"name": name, "text": list(tips), "looks": [], "wide": [], "notes": []})
        tips_of("tree: tooltips")
        for v in ("Current", "Target", "Comparison"):
            self.step(f"tree: view {v}", self.click(v, tags="main button"))
        self.step("tree: search", self.fill("Search nodes …", "spell damage"))
        self.step("tree: search off", self.fill("Search nodes …", ""))
        self.step("tree: edit", self.click("Edit current"), self.click("Weapon set 1", tags="main button"), looks=True)
        tips_of("tree: tooltips while editing")
        # The same nodes in both versions, wherever they are on the screen
        nodes = self.page.evaluate("""() => { const has = treeOf('current').nodes, ids = Object.keys(TREE.K).filter(k => TREE.pos.get(k)).sort();
          return { new: ids.filter(k => !has[k] && !TREE.K[k].a && ['normal', 'notable'].includes(TREE.K[k].t) && pathTo('current', k).length === 2).slice(0, 4), attributes: ids.filter(k => has[k] && TREE.K[k].t === 'attribute').slice(0, 3) }; }""")

        def node(k: str, button: str = "left"):
            def do():
                x, y = self.page.evaluate("k => { centreOn(k); return toView(...TREE.pos.get(k), size()); }", k)
                self.settle()
                self.page.mouse.click(box["x"] + x, box["y"] + y, button=button)
                self.settle()
            return do
        for n, k in enumerate(nodes["new"]):
            self.step(f"tree: click on node {n + 1}", node(k))
        self.step("tree: choose an attribute", *(node(k, "right") for k in nodes["attributes"]))
        self.step("tree: undo", self.click("↶ Undo"))
        self.step("tree: edit off", self.at("#tree-edit-open" if self.has_settings() else '[data-edit="current"]'), self.click("Fit"))
        self.step("tree: take the next point", lambda: self.page.locator("main aside button", has_text="✓").first.click())
        for o in range(1, 8):
            self.step(f"tree: target {o}", self.choose(0, o))
        self.step("tree: own target, but cancel", self.say(False), self.choose(0, -1))
        self.step("tree: own target as a copy", self.say("Cheap <b>endgame</b>", True), self.choose(0, -1))
        self.step("tree: use as final target", self.click("Use as final target"))
        self.step("tree: rename", self.say("Very cheap"), self.click("Rename"))
        self.step("tree: empty own target", self.say("Empty one", False), self.choose(0, -1))
        self.step("tree: delete", self.at('[data-target-action="delete"]'))
        self.step("tree: automatic target", self.choose(0, 0))
        self.step("tree: screenshot without a tree", self.at('[data-screenshot="current"]'))
        self.step("tree: view for the screenshot", self.click("Current", tags="main button"))
        middle = {"x": box["x"] + box["width"] * .25, "y": box["y"] + box["height"] * .25, "width": box["width"] * .5, "height": box["height"] * .5}
        picture = self.page.screenshot(clip=middle)  # only the middle: recognising a tree takes long
        self.step("tree: paste an image and discard it", lambda: self.paste_image(picture), self.click("Discard", tags="main button"))
        self.step("tree: paste an image as the target", lambda: self.paste_image(picture), self.click("Target", tags="main aside button"))
        self.step("tree: paste an image as the current tree", lambda: self.paste_image(picture), self.click("Current", tags="main aside button"))
        self.step("tree: undo the image", self.click("↶ Undo"))

    def campaign(self) -> None:
        self.tab("Campaign")()
        self.step("campaign: an area with a reward", self.game("[SCENE] Set Source [The Azak Bog]"), looks=True)
        self.step("campaign: level 42", self.game(": Briarwen (Druid) is now level 42", "@From Somebody: hello", "#Other: : Briarwen has been slain."))
        self.step("campaign: died", self.game(": Briarwen has been slain."))
        self.step("campaign: take the point", self.click("✓ taken"))
        self.step("campaign: search string by AI", self.fill("What are you looking for? E.g. “rings with lightning res and life”", "rings with life"), self.click("Create with AI"))
        self.open_all()
        self.step("campaign: own search string", self.fill("Name", "My <i>own</i>"), self.fill('e.g. "Rings" "Lightning Res"', '"Boots"'), self.click("Save", tags="main button"))
        self.step("campaign: copy", self.click("Copy", tags="main button"))
        self.notes.append("clipboard: " + self.page.evaluate("navigator.clipboard.readText()"))
        self.step("campaign: delete, but cancel", self.say(False), self.at('[data-search="delete"]'))
        self.step("campaign: delete", self.at('[data-search="delete"]', 1))
        quests = self.page.evaluate("S.char.quests.filter(q => q.act >= S.calculated.act).map(q => q.id)")
        self.step("campaign: tick off a quest", *(self.at(f'#quests input[data-quest="{quests[n]}"]') for n in (-1, 4)))
        self.step("campaign: vendor speaks", self.game("[SCENE] Set Source [Ziggurat Encampment]", "Servi: Welcome back."))
        self.step("campaign: next act", self.game("[SCENE] Set Source [Kingsmarch]"), looks=True)

    def endgame(self) -> None:
        self.tab("Endgame")()
        self.step("endgame: checklist", self.click("Create checklist with AI"), looks=True)
        self.step("endgame: tick off", self.tick(0))
        self.step("endgame: make it a goal", self.click("→ Goal"))
        self.step("endgame: remove, but cancel", self.say(False), self.click("Remove entry"))
        self.step("endgame: remove", self.click("Remove entry", nth=1))
        self.step("endgame: search string", self.click("Search string: waystones without dangerous mods"))
        self.step("endgame: in a map", self.game('Generating level 66 area "MapBurialBog" with seed 12345', "[SCENE] Set Source [Burial Bog]"), self.tab("Campaign"), self.tab("Endgame"), looks=True)
        self.step("endgame: died in the map", self.game(": Briarwen has been slain."), self.tab("Campaign"), self.tab("Endgame"))
        self.step("endgame: back in the hideout", self.game('Generating level 1 area "HideoutFelled" with seed 1', "[SCENE] Set Source [Felled Hideout]"), self.tab("Campaign"), self.tab("Endgame"))
        self.step("endgame: second map", self.game('Generating level 70 area "MapAlpineRidge" with seed 777', "[SCENE] Set Source [Alpine Ridge]"), self.tab("Campaign"), self.tab("Endgame"))

    def advisor(self) -> None:
        self.tab("Advisor")()
        self.step("advisor: question", self.fill("Ask the AI something about your character, e.g. “What should I do before Act 4?” (Ctrl+Enter)", "Which ring is better, A oder B?"), self.click("Ask"), looks=True)
        self.step("advisor: check everything", self.click("Re-check everything"))
        self.step("advisor: new goal", self.fill("New goal, e.g. “get a Topaz Charm”", "Get <b>boots</b>, Weg oder Stiefel", "Enter"))
        self.step("advisor: goal done", self.tick(0))
        self.step("advisor: delete a goal", self.at("[data-goal-delete]"))
        self.step("advisor: patch notes, check", self.settings("Advisor"), self.click("Check now"))
        self.step("advisor: patch notes, evaluate", self.click("Evaluate with AI"))
        self.step("advisor: check the game data", self.click("Check game data"), self.wait_enabled("Check game data"))
        self.step("advisor: game data, report", self.open_all)
        self.close_all()
        self.step("advisor: AI settings", lambda: self.page.evaluate("document.querySelector('#ai-settings').open = true"), looks=True)
        for i in range(7):
            self.step(f"advisor: provider {i + 1}", self.choose(0, i), looks=True)
        port = self.ai_port
        self.step("advisor: subscription", self.choose(0, 1), self.choose(1, 1), self.click("Use {0}", "ChatGPT"))
        self.ask("subscription ChatGPT")
        self.step("advisor: Gemini", self.choose(0, 2), self.choose(1, 1), self.click("Use {0}", "Google Gemini"))
        self.ask("subscription Gemini")
        self.step("advisor: Mistral", self.choose(0, 3), self.click("Use {0}", "Mistral"))
        self.ask("subscription Mistral")
        self.step("advisor: sign in", self.click("Sign in to {0}", "Mistral"))
        self.step("advisor: key on Linux", self.choose(0, 4), self.click("Save", tags="main button"), self.fill_at("main input[type=password]", 0, "sk-1234567890"), self.click("Save", tags="main button"))
        self.step("advisor: Ollama", self.choose(0, 5), self.choose(1, 1))
        self.step("advisor: Ollama, use", self.click("Use {0}", "Ollama"))
        self.ask("Ollama")
        self.step("advisor: Ollama, download", self.fill("another model, e.g. gemma4:e4b", "small:1b"), self.click("Download", tags="main button"), self.wait_for("small:1b is ready", "small:1b ist bereit"),
                  self.click("Provider and model"), self.click("Provider and model"))  # the page only loads the list again by itself if it saw the download running
        own = self.label("Own server (e.g. LM Studio)")[0].split(" (")[0]
        self.step("advisor: own server, wrong address", self.choose(0, 6), self.fill_at("main input:not([type])", 0, "ftp://nothing"))
        self.step("advisor: own server", self.fill_at("main input:not([type])", 0, f"http://127.0.0.1:{port}/v1/"))
        self.step("advisor: own server, models", self.click("Load models"))
        self.step("advisor: own server, model", self.fill_at("main input[list]", 0, "fake-12b"), self.choose(1, 3))
        self.step("advisor: own server, use", self.click("Use {0}", own), looks=True)
        self.ask("own server, much room")
        self.step("advisor: own server, little room", self.choose(1, 0))
        self.ask("own server, little room")
        self.step("advisor: suitability test", self.click("Suitability test"), self.click("Test {0}", "fake-12b"), self.wait_for("of 6 passed", "von 6 bestanden"), looks=True)
        self.step("advisor: model that refuses an extra", self.click("Provider and model"), self.click("Provider and model"), self.fill_at("main input[list]", 0, "fake-70b"))
        self.every_feature()
        self.step("advisor: back to Claude", self.settings("Advisor"), self.choose(0, 0), self.click("Use {0}", "Claude"))
        self.step("advisor: suitability test of Claude", self.click("Test {0}", "Opus 5.5"), self.wait_for("of 6 passed", "von 6 bestanden"))
        self.close_all()

    def ask(self, name: str) -> None:
        self.step(f"ask: {name}", self.tab("Advisor"), self.fill("Ask the AI something about your character, e.g. “What should I do before Act 4?” (Ctrl+Enter)", f"Question for {name}?"), self.click("Ask"))
        self.settings("Advisor")()

    def every_feature(self) -> None:
        """All AI features once more, now with the own server."""
        with open(self.base / "Briarwen" / "drops.txt", "ab") as f:
            for t, v, x in items.EXTRA[:4] + items.EXTRA[-2:]:
                f.write(f"===== 2026-12-18 {t}{v} =====\r\n{x}\r\n\r\n".replace("11:", "13:").encode("utf-8"))
        self.step("own server: new loot", self.tab("Loot"), self.go, lambda: time.sleep(1.2))
        self.step("own server: one item", self.click("Ask AI"))
        self.step("own server: all items", self.click("Check all with AI"))
        self.step("own server: kept items", self.click("Check kept items"))
        self.step("own server: skills", self.tab("Skills"), self.click("Compare with guide"))
        self.step("own server: gems of the guide", self.click("Read guide screenshot"))
        self.step("own server: gear of the guide", self.tab("Character"), self.click("Read guide screenshot"))
        self.step("own server: character panel", self.click("Read screenshot"))
        self.step("own server: checklist", self.tab("Endgame"), self.click("Create checklist with AI"))
        self.step("own server: search string", self.tab("Campaign"), self.fill("What are you looking for? E.g. “rings with lightning res and life”", "boots"), self.click("Create with AI"))

    def archive(self) -> None:
        self.tab("Archive")()
        self.open_all()
        files = self.page.locator("main aside button").locator("visible=true").count()
        for i in range(files):
            self.step(f"archive: file {i + 1}", lambda i=i: self.page.locator("main aside button").locator("visible=true").nth(i).click(), looks=i == 0)

    def setup(self) -> None:
        self.tab("Skills")()
        for _ in range(8):  # the button for the setup only shows up while something is missing
            if not self.page.locator('[data-sk="delete"]').count():
                break
            self.at('[data-sk="delete"]')()
        dialog = "body > div"
        self.step("setup: open", lambda: self.page.locator("header button").locator("visible=true").nth(0).click(), looks=True)
        nav = f"{dialog} nav button"
        n = self.page.locator(nav).locator("visible=true").count()
        for i in range(n):
            title = self.page.locator(nav).locator("visible=true").nth(i).locator("span").nth(1).inner_text()
            self.step(f"setup: page {title}", lambda i=i: self.page.locator(nav).locator("visible=true").nth(i).click(), looks=True)

        def page(english: str):  # by name: the two versions can have a different number of pages
            exact = re.compile(f"^({'|'.join(map(re.escape, self.label(english)))})$")
            return lambda: (self.page.locator(nav).filter(has=self.page.locator("span", has_text=exact)).first.click(), self.settle())
        fields = f"{dialog} input[type=number]"
        self.step("setup: save the character", page("Character"), self.click("Save", tags="body > div button"))
        self.step("setup: build without input", page("Build"), lambda: self.page.locator(f"{dialog} details").evaluate_all("d => d.forEach(x => { x.open = true; })"), self.click("Evaluate with AI", tags="body > div button"))
        self.step("setup: build", self.fill("Paste the copied guide here …", "Guide text. Act 3\nRegex: \"a|b\"\n" + "Entangle first, then life. " * 12), self.click("Evaluate with AI", tags="body > div button"), looks=True)
        code = re.compile("|".join(map(re.escape, self.label("Read export code"))))  # exists since 1.6.0 and comes before the button of the gear mode
        self.step("setup: gear mode off and on", page("Gear"), lambda: self.page.locator(f"{dialog} button").locator("visible=true").filter(has_not_text=code).nth(n).click())
        self.step("setup: clear a slot", self.say(True), self.click("Clear slot", nth=2))
        self.step("setup: everything recorded", self.click("Everything recorded"))
        self.step("setup: read the screenshot", page("Character panel"), self.click("Read latest screenshot", tags=f"{dialog} button"))
        self.step("setup: apply", self.fill_at(fields, 0, "43"), self.click("Apply", tags="body > div button"))
        self.step("setup: quests", page("Quest rewards"), lambda: self.page.locator(f"{dialog} input[type=checkbox]").locator("visible=true").nth(12).click())
        self.step("setup: all quests before this act", self.click("Tick off everything before Act {0}", 4))
        self.step("setup: to the tree tab", page("Passive Tree"), self.click("Do it now in the {0} tab", self.label("Passive Tree")[0]))
        self.step("new character", self.choose(0, "＋", "header"), looks=True)
        self.step("new character: form", page("Character"), looks=True)
        self.step("new character: no name", self.click("Create character"))
        self.step("new character: create", lambda: self.page.locator(f"{dialog} input").locator("visible=true").nth(0).fill("Thornling"), self.choose(0, 1, dialog), self.choose(1, 1, dialog),
                  self.fill_at(fields, 0, "3"), self.click("SSF", tags="body > div label"), self.reloads(lambda: self.page.locator(f"{dialog} button", has_text=self.label("Create character")[0]).click()), looks=True)
        self.step("new character: later", self.click("Continue later"))
        for t in self.tabs():
            self.step(f"new character: {t}", self.tab(t), self.open_all)
        self.close_all()
        self.step("new character: same name again", self.choose(0, "＋", "header"), page("Character"), lambda: self.page.locator(f"{dialog} input").locator("visible=true").nth(0).fill("Briarwen"), self.click("Create character"))
        self.step("new character: cancel", self.click("Cancel"))
        self.step("game switches the profile", self.reloads(self.game(": Briarwen (Druid) is now level 44")))
        self.step("switch the profile by hand", self.reloads(self.choose(0, 1, "header")))
        self.step("and back", self.reloads(self.choose(0, 0, "header")))

    def overlay_program(self) -> None:
        """The overlay page with its window controls, then tray, hotkey, notifications and the quest tracker."""
        self.main = self.page
        self.open("/?overlay=1", bridge=True, width=1420)
        self.settle()  # its introduction opens by itself and lies over the tabs
        self.step("overlay: settings", self.settings(), looks=True)
        self.step("overlay: opacity", lambda: self.page.locator("#ov-opacity").fill("0.7"))
        for name in ("answers", "autostart", "answers", "tracker", "card", "tracker", "card"):
            self.step(f"overlay: switch {name}", self.at(f"label:has(#ov-{name})"))
        for name, keys in (("cancel", ["Escape"]), ("letter", ["a"]), ("F8", ["F8"]), ("F9", ["F9"]), ("F3", ["F3"]), ("combination", ["Control", "Alt+k"])):
            def press(keys=keys):
                self.page.locator("#ov-hotkey").click()
                for k in keys:
                    self.page.keyboard.press("Control+Alt+k" if k == "Alt+k" else k)
            self.step(f"overlay: hotkey, {name}", press)
        self.step("overlay: pin", self.click("Pin: overlay stays open even when you click into the game"), looks=True)
        self.step("overlay: unpin", self.click("Pinned: stays open even when you click into the game"))
        self.step("overlay: reset the window", self.click("Reset size and position"))
        self.step("overlay: open in the browser", self.click("Open in browser"))
        self.step("overlay: close with Esc", lambda: self.page.keyboard.press("Escape"))
        o = self.overlay
        for i in (0, 1, 2, 3, 4):
            o.do("tray", index=i)
        o.do("tray", index=1), o.do("tray", index=2)
        o.do("front", value=True)
        time.sleep(1.5)
        for lines in (["[SCENE] Set Source [Halls of the Dead]"], [": Briarwen (Druid) is now level 45"], ["[SCENE] Set Source [The Hideaway]"], [": Briarwen has been slain."]):
            self.game(*lines)()
            time.sleep(1)
        o.do("key"), o.do("key")
        o.do("front", value=False)
        time.sleep(.6)
        self.open("/static/tracker.html", bridge=True, width=360)
        self.step("tracker", self.refresh, looks=True)
        self.step("tracker: tick off", self.tick(0, "body"), self.refresh)
        self.step("tracker: collapse", lambda: self.page.locator("button").nth(0).click(), self.refresh, looks=True)
        self.step("tracker: open", lambda: self.page.locator("button").nth(0).click(), self.refresh)
        self.step("tracker: in a map", self.game('Generating level 71 area "MapCrypt" with seed 9', "[SCENE] Set Source [Crypt]", ": Briarwen has been slain."), lambda: time.sleep(.8), self.refresh, looks=True)
        self.step("tracker: close", lambda: self.page.locator("button").nth(1).click(), self.refresh)
        self.page.context.close()
        self.page = self.main

    def languages(self) -> None:
        other, back = ("Deutsch", "English") if self.lang == "en" else ("English", "Deutsch")
        self.lang_before = self.lang
        self.page.reload()
        self.settle()
        for name in (other, back):
            self.settings()()
            self.reloads(lambda: self.page.locator("button", has_text=re.compile(f"^{name}$")).locator("visible=true").first.click())()
            self.lang = {"Deutsch": "de", "English": "en"}[name]
            for t in self.tabs():
                self.step(f"switched to {name}: {t}", self.tab(t), self.open_all)
            self.close_all()

    def quit(self) -> None:
        self.step("quit", self.settings(), self.click("Quit Armory"), lambda: self.server.wait(15),
                  self.wait_for("No connection to the app", "Keine Verbindung zur App"))

    def restart(self) -> None:
        """The same folder once more: the app must read everything it wrote. On another port, the old one is still blocked."""
        self.port += 4
        self.ports.append(self.port)
        self.start()
        self.open("/")
        for t in self.tabs():
            self.step(f"after the restart: {t}", self.tab(t), self.open_all)


if __name__ == "__main__":
    app, work, profile, lang, port, labels, browser, out = sys.argv[1:]
    run = Run(Path(app), Path(work), Path(profile), lang, int(port), json.loads(Path(labels).read_text(encoding="utf-8")), browser or None)
    try:
        run.play()
    finally:
        if getattr(run, "server", None) and run.server.poll() is None:
            run.server.kill()
    Path(out).write_text(json.dumps(run.record, ensure_ascii=False), encoding="utf-8")
