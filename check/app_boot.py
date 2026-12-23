"""app_boot.py <_app folder> <run folder> <offline|online|hang|refuse> [arguments of server.py]: the app as app.py starts it.
Answers of websites come from .work/compare/cache, copies of the game from <run>/clip/*.txt, and <run>/ctl is a socket through which a check can look into the running program."""
import sys
sys.path.pop(0)  # check/numbers.py would be taken for the module of Python
import importlib.util, json, os, signal, socket, threading, time, traceback, urllib.error, urllib.request  # noqa: E402, E401
from pathlib import Path  # noqa: E402
app, run, net = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
here = Path(__file__).resolve().parent
cover = None
if os.environ.get("ARMORY_COVER"):
    import coverage
    cover = coverage.Coverage(data_file=os.environ["ARMORY_COVER"], data_suffix=True, source=[str(app)], concurrency="thread", messages=False)
    cover.start()
spec = importlib.util.spec_from_file_location("netcache", here / "netcache.py")
netcache = importlib.util.module_from_spec(spec); spec.loader.exec_module(netcache)
cache = here.parent / ".work/compare/cache"
if net in ("offline", "online"):
    netcache.install(cache, net)
else:
    local = urllib.request.urlopen
    def urlopen(request, *a, **k):
        url = request if isinstance(request, str) else request.full_url
        if "127.0.0.1" in url or "localhost" in url:
            return local(request, *a, **k)
        netcache.asked.append((url, False))
        if net == "hang":
            time.sleep(k.get("timeout") or 60)
            raise TimeoutError("timed out")
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    urllib.request.urlopen = urlopen
sys.argv = [str(app / "server.py"), *sys.argv[4:]]
sys.path.insert(0, str(app))
os.chdir(app)
import game_language, poeitem, server  # noqa: E402, E401


def save_cover(*_):
    if cover:
        cover.stop(); cover.save()


def end(*_):
    save_cover(); os._exit(0)


def clipboard():
    """What logger_loop() does after it has read a text in Windows."""
    folder = run / "clip"
    while True:
        time.sleep(.05)
        for f in sorted(folder.glob("*.txt")):
            text = f.read_bytes().decode("utf-8"); f.unlink()
            try:
                code = game_language.code_of(text)
                if code == "en":
                    server.set_language_of_game("en"); server.take_item(poeitem.parse(text), text)
                elif code:
                    server.STATUS["translating"] += 1; server.FOREIGN.put((code, text))
                else:
                    server.translation.report("clipboard: no item")
            except Exception as e:  # noqa: BLE001
                server.translation.report(f"ERROR while saving: {e}")
            (run / "copied").write_text(f.stem)


def control():
    s = socket.socket(socket.AF_UNIX); (run / "ctl").unlink(missing_ok=True)
    s.bind(str(run / "ctl")); s.listen(8)
    names = {"server": server, "poeitem": poeitem, "netcache": netcache, "time": time, "json": json, "os": os, "Path": Path}
    while True:
        c, _ = s.accept()
        with c, c.makefile("rwb") as f:
            code = json.loads(f.readline())
            try:
                if code == "__save_cover__":
                    save_cover(); r = None
                    if cover: cover.start()
                else:
                    *before, last = code.strip().split("\n")
                    if before: exec("\n".join(before), names)  # noqa: S102
                    try: r = eval(last, names)  # noqa: S307
                    except SyntaxError: exec(last, names); r = None  # noqa: S102
                out = {"r": json.loads(json.dumps(r, default=str))}
            except Exception:  # noqa: BLE001
                out = {"e": traceback.format_exc()}
            f.write(json.dumps(out).encode() + b"\n"); f.flush()


server.STATUS["logger"] = True
for f in (server.foreign_loop, clipboard, control):
    threading.Thread(target=f, daemon=True).start()
signal.signal(signal.SIGTERM, end)
try:
    server.main()
finally:
    save_cover()
