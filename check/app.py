"""An app of its own for a check: with App("name") as a: a.get("/api/state") …
A copy of _app as it is in the working folder, with the data of 1.0.0c, its own characters and its own home folder. No program of an AI and no website is
in reach, unless a check asks for the ones of tests/compare/fake_ai.py. Everything is in .work/run/<name>, the coverage of the code in .work/cover."""
import json, os, re, shutil, socket, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
WORK, DEMO = ROOT / ".work", ROOT / "tests/demo/Briarwen"
DATA = WORK / "data-1.0.0c"
SKIP = shutil.ignore_patterns("__pycache__", "node_modules", "game-data", "tree-data", "icons", "path-of-building", "example-profile", "patchnotes")
sys.path.insert(0, str(ROOT / "tests/compare"))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


class App:
    """characters: "demo", "empty" (as after the installation), or {folder name: folder to copy}. ai: None (program not there), "off" (declined) or "fake" (tests/compare/fake_ai.py)."""
    def __init__(self, name, characters="demo", settings=None, net="offline", ai=None, pob=False, data=DATA, icons=True, cover=True, args=(), source=ROOT / "_app", env=None, start=True, language="en"):
        self.name, self.net, self.cover, self.args, self.env = name, net, cover, list(args), env or {}
        self.d = WORK / "run" / name
        if self.d.exists(): shutil.rmtree(self.d)
        self.app, self.base, self.clip, self.log_file = self.d / "app/_app", self.d / "base", self.d / "clip", self.d / "Client.txt"
        for x in (self.app.parent, self.base, self.clip, self.d / "home/Pictures/Screenshots", self.d / "tmp", self.d / "bin"): x.mkdir(parents=True)
        shutil.copytree(source, self.app, ignore=SKIP)
        for x in (("game-data", "tree-data") if data else ()): shutil.copytree(Path(data) / x, self.app / x)
        if icons and (WORK / "app/_app/icons").exists(): shutil.copytree(WORK / "app/_app/icons", self.app / "icons")
        if characters != "empty":
            folders = {"Briarwen": DEMO} if characters == "demo" else characters
            for n, f in folders.items(): shutil.copytree(f, self.base / n)
            first = next(iter(folders))
            (self.base / "armory-profiles.json").write_text(json.dumps({"active": first, "profiles": [{"folder": n, "created": "2026-12-01 10:00:00"} for n in folders]}), encoding="utf-8")
        s = {"language": language, "introduction": {"answered": True}} if characters != "empty" else {"language": language}
        self.ai = None
        if ai == "off": s["ai"] = {"declined": True}
        if ai == "fake":
            import fake_ai
            self.ai_port = free_port(); self.ai = fake_ai.FakeAI(self.ai_port); fake_ai.programs(self.d / "bin", self.ai_port)
            s["ai"] = json.loads((ROOT / "tests/demo/armory-settings.json").read_text(encoding="utf-8")).get("ai", {})
            self.env["OLLAMA_HOST"] = f"127.0.0.1:{self.ai_port}"
        if pob: s["path_of_building"] = {"on": True, "folder": str(WORK / "pob")}
        s.update(settings or {})
        (self.base / "armory-settings.json").write_text(json.dumps(s), encoding="utf-8")
        self.log_file.write_text("2026/12/18 08:00:00 1 a [INFO Client 1] [SCENE] Set Source [Azak Bog]\n", encoding="utf-8")
        self.p, self.token = None, None
        if start: self.start()

    def __enter__(self): return self
    def __exit__(self, *_): self.stop()

    def start(self, args=()):
        self.port = free_port(); self.url = f"http://127.0.0.1:{self.port}"
        env = {"PATH": f"{self.d / 'bin'}:/usr/bin:/bin", "HOME": str(self.d / "home"), "TMPDIR": str(self.d / "tmp"), "LANG": "C.UTF-8", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "TZ": "Europe/Berlin", **self.env}
        python = "/usr/bin/python3"
        if self.cover:
            (WORK / "cover").mkdir(exist_ok=True)
            env["ARMORY_COVER"], python = str(WORK / "cover" / f"py-{self.name}"), str(WORK / "venv/bin/python")
        self.p = subprocess.Popen([python, "-u", "-X", "utf8", str(Path(__file__).with_name("app_boot.py")), str(self.app), str(self.d), self.net, "--no-logger", "--no-overlay", "--no-browser", "--port", str(self.port),
                                   "--base", str(self.base), "--game-log", str(self.log_file), *self.args, *args], stdout=open(self.d / "server.log", "a"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, cwd=self.app)
        end = time.monotonic() + 60
        while time.monotonic() < end:
            try:
                page = urllib.request.urlopen(self.url + "/", timeout=5).read().decode()
                self.token = re.search(r'window\.TOKEN = "([^"]+)"', page)[1]
                return self
            except (OSError, TypeError):
                if self.p.poll() is not None: break
                time.sleep(.1)
        raise RuntimeError(f"the app does not start: {self.output()[-3000:]}")

    def stop(self):
        if self.p and self.p.poll() is None:
            self.p.terminate()  # only the process this check has started
            try: self.p.wait(15)
            except subprocess.TimeoutExpired: self.p.kill(); self.p.wait()
        if self.ai: self.ai.close(); self.ai = None

    def restart(self, args=()):
        ai, self.ai = self.ai, None
        self.stop(); self.ai = ai
        return self.start(args)

    def output(self): return (self.d / "server.log").read_text(encoding="utf-8", errors="replace")

    def raw(self, method, path, body=None, headers=None, timeout=90):
        """(status, headers, bytes), also for an error"""
        r = urllib.request.Request(self.url + path, body, headers or {}, method=method)
        try:
            with urllib.request.urlopen(r, timeout=timeout) as a: return a.status, dict(a.headers), a.read()
        except urllib.error.HTTPError as e: return e.code, dict(e.headers), e.read()

    def get(self, path, headers=None, timeout=90):
        code, _, b = self.raw("GET", path, None, headers, timeout)
        if code != 200: raise AppError(code, b)
        return json.loads(b)

    def post(self, path, data, headers=None, timeout=120):
        code, _, b = self.raw("POST", path, json.dumps(data).encode(), {"Content-Type": "application/json", "X-Token": self.token, **(headers or {})}, timeout)
        if code != 200: raise AppError(code, b)
        return json.loads(b)

    def run(self, code):
        """Runs Python inside the app and returns the value of the last line."""
        with socket.socket(socket.AF_UNIX) as s:
            here = os.open(self.d, os.O_RDONLY)  # the path of a socket may only have 107 characters
            try: s.connect(f"/proc/self/fd/{here}/ctl")
            finally: os.close(here)
            with s.makefile("rwb") as f:
                f.write(json.dumps(code).encode() + b"\n"); f.flush(); r = json.loads(f.readline())
        if "e" in r: raise RuntimeError(r["e"])
        return r["r"]

    def copy(self, text, wait=10):
        """Copies an item in the game."""
        self.n = getattr(self, "n", 0) + 1
        tmp = self.clip / f"{self.n:06}.tmp"; tmp.write_bytes(text.replace("\r\n", "\n").replace("\n", "\r\n").encode()); tmp.rename(tmp.with_suffix(".txt"))
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if (self.d / "copied").exists() and (self.d / "copied").read_text() >= f"{self.n:06}" and not self.run("server.STATUS['translating']"): return
            time.sleep(.03)
        raise TimeoutError("the copied text is not read")

    def game(self, *lines, wait=True, when=None, client=4242):
        """Writes lines into the log of the game and waits until the app has read them."""
        with open(self.log_file, "a", encoding="utf-8") as f:
            for z in lines: f.write(f"{when or datetime.now():%Y/%m/%d %H:%M:%S} {int(time.monotonic() * 1000)} cff945b9 [INFO Client {client}] {z}\n")
        if wait: time.sleep(4.5)

    def file(self, name, character=None):
        f = self.base / (character or json.loads((self.base / "armory-profiles.json").read_text(encoding="utf-8"))["active"]) / name
        t = f.read_text(encoding="utf-8") if f.exists() else None
        return json.loads(t) if t and name.endswith(".json") else t


class AppError(RuntimeError):
    def __init__(self, code, body):
        self.code, text = code, body.decode("utf-8", "replace")
        try: self.text = json.loads(text).get("error") or text
        except ValueError: self.text = text
        super().__init__(f"{code}: {self.text[:400]}")


class Report:
    """Counts what was right and collects what was not. A check ends with report.end()."""
    def __init__(self, name): self.name, self.n, self.bad = name, 0, []
    def __call__(self, ok, what, *more):
        self.n += 1
        if not ok: self.bad.append(what); print("  WRONG", what, *more, flush=True)
        return ok
    def equal(self, a, b, what): return self(a == b, f"{what}: {json.dumps(a, ensure_ascii=False, default=str)[:300]} instead of {json.dumps(b, ensure_ascii=False, default=str)[:300]}")
    def refused(self, call, what, words=""):
        try: r = call()
        except AppError as e: return self(e.code < 500 or bool(words) and words in e.text, f"{what}: {e}") and self(not words or words in e.text, f"{what}: another message: {e.text[:200]}")
        return self(False, f"{what}: was accepted: {str(r)[:200]}")
    def end(self): print(f"{self.name}: {self.n} checks, {len(self.bad)} wrong"); return 1 if self.bad else 0
