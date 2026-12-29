"""numbers.py <folder of Path of Building 2> <result.json> [<expected.json>]

Starts a copy of the app with a copy of the demo character, lets Path of Building 2 calculate and writes down every number.
With a third file it prints what is different. windows.json is the result with the installed program on Windows."""
import hashlib, json, shutil, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".work"


def short(name: str) -> str:
    """The recommended supports come from poe2db.tw, their list does not belong into the repository."""
    return hashlib.sha256(name.encode()).hexdigest()[:8]


def app() -> Path:
    """A copy, so the settings and downloads do not end up in the clone. The downloads stay for the next run."""
    target = WORK / "app"
    for d in ("_app", "tests"):
        shutil.copytree(ROOT / d, target / d, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
    if not (target / "_app/tree-data/compact.json").exists():  # the app loads it when the tree is opened for the first time
        subprocess.run([sys.executable, "-X", "utf8", "-c", "import tree; tree.ensure('Druid'); tree.compact()"], cwd=target / "_app", check=True)
    return target


def main(pob: str, out: str, expected: str = "") -> None:
    base, tmp = app(), Path(tempfile.mkdtemp()).resolve()
    folder = tmp / "Briarwen"
    shutil.copytree(ROOT / "tests/demo/Briarwen", folder)
    sys.path.insert(0, str(ROOT / "_app"))
    import poeitem
    texts = [x if isinstance(x, str) else x["text"] for x in json.loads((ROOT / "tests/items.json").read_text(encoding="utf-8"))]
    kept = json.loads((folder / "kept.json").read_text(encoding="utf-8"))["items"]
    texts = list(dict.fromkeys([k["text"] for k in kept] + [t for t in texts if poeitem.parse(t)]))
    (folder / "kept.json").write_text(json.dumps({"items": [{"id": str(i), "time": "2026-12-20 10:00:00", "text": t} for i, t in enumerate(texts)]}), encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = open(tmp / "log.txt", "w", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-u", "-X", "utf8", "server.py", "--no-logger", "--no-overlay", "--no-browser", "--port", str(port), "--folder", str(folder), "--game-log", str(tmp / "none.txt")],
                         cwd=base / "_app", stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    get = lambda u: json.loads(urllib.request.urlopen(url + u, timeout=60).read())  # noqa: E731

    def until(u: str, done, seconds: float = 240):
        end = time.monotonic() + seconds
        while not done(r := get(u)):
            if time.monotonic() > end:
                raise SystemExit(f"{u} took more than {seconds} s: {json.dumps(r)[:600]}")
            time.sleep(.4)
        return r

    try:
        for _ in range(150):
            try:
                get("/api/version")
                break
            except OSError:
                time.sleep(.2)
        token = urllib.request.urlopen(url + "/", timeout=20).read().decode().split('window.TOKEN = "')[1].split('"')[0]

        def post(u: str, d: dict):
            return json.loads(urllib.request.urlopen(urllib.request.Request(url + u, json.dumps(d).encode(), {"Content-Type": "application/json", "X-Token": token}), timeout=60).read())

        # The first start loads the game data in the background, a few pages of poe2db.tw. Without them there are fewer supports
        until("/api/loading", lambda r: not [x for x in r["parts"] if x["id"] in ("tree", "patch", "game_data") and x["state"] in ("waiting", "working")], 900)
        want = {s["name"] for s in json.loads((folder / "skills.json").read_text(encoding="utf-8"))["skills"]}
        sys.path.insert(0, str(base / "_app"))
        import gamedata
        gamedata.DIR = base / "_app/game-data"
        end = time.monotonic() + 120
        while (left := gamedata.supports_missing(sorted(want))) and time.monotonic() < end:
            time.sleep(1)
        if left:
            print("no supports for", left)
        started = time.monotonic()
        post("/api/pob-calc", {"action": "folder", "folder": pob})
        post("/api/pob-calc", {"action": "on", "on": True})
        result = {}
        for enemy in ("None", "Pinnacle"):
            post("/api/pob-calc", {"action": "enemy", "enemy": enemy})
            s = until("/api/pob-calc", lambda r: not r["checking"])
            if not s["ok"]:
                raise SystemExit(f"Not usable: {s['problems']} {s.get('notes')}")
            loot = until("/api/drops", lambda r: "pending" not in json.dumps(r["kept"]))
            tree = until("/api/pob-calc/tree", lambda r: not r.get("pending"))
            supports = until("/api/pob-calc/skills", lambda r: not r.get("pending"))
            result[enemy] = {"version": s["version"], "hits": s["hits"], "skills": s["skills"],
                             "items": {f"{k['item']['name']} as {v['slot']}": v.get("pob") for k in loot["kept"] if k.get("item") for v in (k["comparison"] or {}).get("variants", [])},
                             "tree": {x["id"]: {"-".join(w["way"]): w["effect"] for w in x["ways"]} for x in tree["near"]}, "next": {k: x["effect"] for k, x in tree["next"].items()}, "supports": {k: {"own": x["own"], "others": {short(o["name"]): o["effect"] for o in x["others"]}} for k, x in (supports.get("skills") or {}).items()}}
        Path(out).write_text(json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(f"{time.monotonic() - started:.0f} s, version {s['version']}, {len(texts)} items, {len(tree['near'])} passives")
    finally:
        p.kill()
        p.wait()
        log.close()
        if sys.exc_info()[0]:
            print((tmp / "log.txt").read_text(encoding="utf-8", errors="replace")[-1500:])
        shutil.rmtree(tmp, ignore_errors=True)
    if expected:
        a, b = (dict(flat(json.loads(Path(f).read_text(encoding="utf-8")))) for f in (expected, out))
        different = [(k, a.get(k), b.get(k)) for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)]
        print(f"{len(a)} values, {len(different)} different")
        parts: dict[str, int] = {}
        for k, *_ in different:
            parts["/".join(k.split("/")[:3])] = parts.get("/".join(k.split("/")[:3]), 0) + 1
        print(parts)
        for d in different[:25]:
            print("  ", *d)


def flat(x, path: str = ""):
    if isinstance(x, (dict, list)):
        for k, v in x.items() if isinstance(x, dict) else enumerate(x):
            yield from flat(v, f"{path}/{k}")
    else:
        yield path, x


if __name__ == "__main__":  # Python has a module of this name, and whoever needs it (fractions, for example) must not start the whole program
    main(*sys.argv[1:])
