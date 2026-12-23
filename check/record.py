"""record.py <raw folder> <data folder>: everything the app loads for the demo character in every language of the game, once, with its own functions."""
import collections, json, shutil, sys, tempfile, time
from pathlib import Path
from urllib.parse import urlsplit
ROOT = Path(__file__).resolve().parents[1]
raw, data = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
app = ROOT / ".work/rec/_app"
shutil.rmtree(app.parent, ignore_errors=True)
shutil.copytree(ROOT / "_app", app, ignore=shutil.ignore_patterns("__pycache__", "game-data", "tree-data", "icons", "path-of-building", "example-profile"))
shutil.copytree(ROOT / ".work/data-1.0.0c/tree-data", app / "tree-data")
sys.path[:0] = [str(app), str(Path(__file__).parent)]
import netcache
netcache.install(raw, "online")
import ai, gamedata, game_language, images, quests, server
T = Path(tempfile.mkdtemp(dir=ROOT / ".work/tmp"))
shutil.copytree(ROOT / "tests/demo/Briarwen", T / "Briarwen")
ai.settings_file = lambda: T / "armory-settings.json"
(T / "armory-settings.json").write_text('{"language": "en"}')
(T / "armory-profiles.json").write_text(json.dumps({"active": "Briarwen", "profiles": [{"folder": "Briarwen", "created": ""}]}))
server.BASE, server.C, server.OFFLINE, server.GAME_LOG = T, server.Paths(T / "Briarwen"), False, None
gamedata.PAUSE_S = images.PAUSE_S = 0  # netcache pauses
def say(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
server.check_patch(); say("patch", json.dumps(server.patch_status()))
server.load_game_data("by hand"); say("game data", {k: gamedata.status().get(k) for k in ("patch", "pages", "checked", "failed", "unreadable")})
gamedata.names([]); gamedata.areas(load=True); gamedata.monsters(load=True); gamedata.charm_effects(); say("names, areas, monsters, charms")
if not images.catalog()["items"]:
    say("catalog, not read:", images.load_catalog())
say("quests en", len(quests.load("en")))
for code in game_language.LANGUAGES:
    server._GAME.update(code=code, areas={})
    server.prepare_language(pause=0)
    d = game_language.stored(code)
    say(code, "quests", len(quests.load(code)), "names", len(d.data["names"]), "stats", len(d.data["stats"]), "pages", len(d.data["pages"]), "gems", len(d.data["gems"]), "places", len(d.data.get("places") or {}), "tree", bool(server.tree_texts()))
data.mkdir(parents=True, exist_ok=True)
for f in gamedata.DIR.iterdir():
    if not (data / f.name).exists() or f.name.startswith(("names", "areas", "charms", "monsters")):
        shutil.copy2(f, data / f.name)
hosts = collections.Counter((urlsplit(u).hostname, "folder" if there else "loaded") for u, there in netcache.asked)
say("requests", dict(hosts)); say("done")
shutil.rmtree(T)
