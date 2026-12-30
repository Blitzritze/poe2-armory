"""Images for items, gems, skills and classes: download once, keep locally.

Sources: poe2db.tw (items and skill icons, via a catalog “name → image” from a few overview pages) and
poe2wiki.net (gems, portraits and everything that is missing there). The images belong to Grinding Gear Games and are not
shipped with the app: every installation downloads them itself, every image only once.

Names: “Lesser Storm Rune” = inventory image, “Entangle|skill” = square skill icon, “Oracle|portrait” = portrait.
"""
from __future__ import annotations

import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

import network
import translation

DIR = Path(__file__).resolve().parent / "icons"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
WIKI_API = "https://www.poe2wiki.net/w/api.php"
POE2DB = "https://poe2db.tw/us/"
CDN = "https://cdn.poe2db.tw/image/"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
SEARCH_AGAIN_DAYS = 14   # images that were not found are looked for again after this many days
PAUSE_S = 0.5          # between two overview pages
WIKI_BATCH = 50        # the wiki accepts this many titles in one request
PORTRAIT_PX = 200
# Overview pages in addition to the pages that the game data loads anyway (bases and uniques per item type)
OVERVIEWS = ("Stackable_Currency", "Augment", "Omen", "Essence", "Skill_Gems", "Unique_item", "Waystones", "Map_Fragments",
             "Tablet", "Incubators", "Splinter", "Vault_Keys", "Catalysts", "Liquid_Emotions", "Jewels", "Quest")

_INDEX_LOCK = threading.RLock()      # only protects the index, never held during a download
_NETWORK = threading.BoundedSemaphore(4)  # at most four downloads at a time, display and preloading together
_WIKI = threading.Lock()               # search requests to the wiki one by one
_RUNNING: dict[str, threading.Lock] = {}
LATER = b"GIF89a\1\0\1\0\x80\0\0\0\0\0\xff\xff\xff!\xf9\4\1\0\0\0\0,\0\0\0\0\1\0\1\0\0\2\2D\1\0;"  # a single transparent point: ask again
_index: dict | None = None
_saved = 0.0
_catalog: dict | None = None


def _now() -> str:
    return datetime.now().strftime(TIME_FORMAT)


def _read(p: Path, default: dict) -> dict:
    try:
        d = json.loads(translation.read_bytes(p))
    except (FileNotFoundError, ValueError):
        return default
    return d if isinstance(d, dict) else default  # damaged: load it again


def _write(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    translation.save(p, json.dumps(data, ensure_ascii=False, indent=1))


# --- Index: what is already there --------------------------------------------------------------------

def index() -> dict:
    global _index
    with _INDEX_LOCK:
        if _index is None:
            old = {"datei": "file", "zeit": "time", "quelle": "source"}  # names until December 2026: the images stay, nobody has to load them again
            _index = {n: {old.get(k, k): v for k, v in e.items()} for n, e in _read(DIR / "index.json", {}).items() if isinstance(e, dict)}
        return _index


def save() -> None:
    global _saved
    with _INDEX_LOCK:
        _write(DIR / "index.json", index())
        _saved = time.monotonic()


def _remember(name: str, file: str | None, source: str | None, at_once: bool = True) -> None:
    with _INDEX_LOCK:
        index()[name] = {"file": file, "time": _now(), "v": 2, "source": source if file else None}
        if at_once or time.monotonic() - _saved > 2:
            save()


def existing(name: str) -> Path | None:
    with _INDEX_LOCK:
        e = index().get(name)
    p = DIR / e["file"] if e and e.get("file") else None
    return p if p and p.is_file() else None


def _does_not_exist(name: str) -> bool:
    """Already looked for in vain, and that was not too long ago."""
    with _INDEX_LOCK:
        e = index().get(name)
    try:
        return bool(e) and not e.get("file") and e.get("v") == 2 and \
            datetime.strptime(e["time"], TIME_FORMAT) > datetime.now() - timedelta(days=SEARCH_AGAIN_DAYS)
    except (KeyError, ValueError):
        return False


# --- Catalog: name → address of the image ---------------------------------------------------------------

def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def evaluate_page(text: str) -> dict:
    """All images of a poe2db page with their name: {"items": {…}, "skills": {…}}.

    Gems are left out on purpose: poe2db only shows them as a round disc, the wiki shows them as in the game."""
    items, skills = {}, {}
    for target, path in re.findall(r'<a [^>]*href="([^"]+)"[^>]*>\s*<img[^>]+src="https://cdn\.poe2db\.tw/image/([\w/\-]+\.(?:webp|png))"', text):
        n = norm(urllib.parse.unquote(html.unescape(target.split("/")[-1])))
        small = path.lower()
        if not n:
            continue
        if small.startswith("art/2ditems/"):
            items.setdefault(n, path)
        elif small.startswith("art/2dart/skillicons/") and "/support/" not in small and "/passives/" not in small:
            if n not in skills or ("/4k/" in small and "/4k/" not in skills[n]):  # the large version is sharper
                skills[n] = path
    return {"items": items, "skills": skills}


def catalog() -> dict:
    global _catalog
    if _catalog is None:
        d = _read(DIR / "catalog.json", {})
        _catalog = {**d, **{k: d[k] if isinstance(d.get(k), dict) else {} for k in ("items", "skills")}}
    return _catalog


def add_to_catalog(evaluations: list[dict]) -> None:
    """Takes in results of evaluate_page() and saves the catalog."""
    global _catalog
    v = catalog()
    new = {"time": _now(), "items": dict(v["items"]), "skills": dict(v["skills"])}
    for a in evaluations:
        for kind in ("items", "skills"):
            new[kind].update(a[kind])
    _write(DIR / "catalog.json", new)
    _catalog = new


def load_catalog(progress=lambda i, n: None) -> list[str]:
    """Loads the overview pages one after the other. Returns the pages that could not be read, the rest still counts."""
    found, errors = [], []
    for i, s in enumerate(OVERVIEWS, 1):
        progress(i, len(OVERVIEWS))
        time.sleep(PAUSE_S)
        try:
            found.append(evaluate_page(_text(POE2DB + s)))
        except (OSError, ValueError) as e:
            errors.append(f"{s}: {e}")
    if found:
        add_to_catalog(found)
    return errors


# --- Downloading --------------------------------------------------------------------------------------

OFFLINE = False  # --offline


def _get(url: str, timeout: int = 20) -> bytes:
    if OFFLINE:
        raise OSError("offline")
    with network.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read(8_000_000)


def _text(url: str) -> str:
    return _get(url).decode("utf-8", "replace")


def _download(url: str, file: str) -> str:
    if not url.startswith((CDN, "https://www.poe2wiki.net/")):
        raise ValueError(f"unexpected image address {url[:80]}")
    with _NETWORK:
        raw = _get(url)
    if not (raw[:8] == b"\x89PNG\r\n\x1a\n" or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")):
        raise ValueError("no image received")
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / f"{file}.{threading.get_ident()}.tmp"
    tmp.write_bytes(raw)
    translation.patiently(tmp.replace, DIR / file)
    return file


def _from_catalog(name: str) -> str | None:
    """Path of the image according to the catalog."""
    v = catalog()
    if name.endswith("|skill"):
        return v["skills"].get(norm(name[:-6]))
    return None if "|" in name else v["items"].get(norm(name))


def _cdn_file(path: str) -> str:
    return "p2_" + re.sub(r"(?i)^art/2d(items|art)/", "", path).replace("/", "_")


_ROMAN = re.compile(r"\s+(?:I|II|III|IV|V)$")


def _titles(name: str) -> list[str]:
    """File titles in the wiki in order of priority. Support tiers often only have an image for tier I (“Zenith II” →
    “Zenith I”), some names are used twice (“Shock” → “Shock (support gem)”)."""
    name, _, kind = name.partition("|")
    if kind == "portrait":
        return [f"File:{n} portrait.png" for n in dict.fromkeys((name, name.replace(" at ", "-at-")))]  # “Master-at-Arms”
    b = _ROMAN.sub("", name)
    names = [name, f"{b} I", b, f"{name} (support gem)", f"{b} (support gem)", f"{name} (skill gem)"]
    return [f"File:{n} {'skill' if kind == 'skill' else 'inventory'} icon.png" for n in dict.fromkeys(names)]


def wiki_addresses(names: list[str]) -> dict[str, str]:
    """Image addresses for many names, up to 50 titles per request. First the main title, then the variants for the rest."""
    out: dict[str, str] = {}

    def ask(pairs: list[tuple[str, str]], width: int | None) -> None:
        for i in range(0, len(pairs), WIKI_BATCH):
            part = pairs[i:i + WIKI_BATCH]
            q = {"action": "query", "titles": "|".join(dict.fromkeys(t for _, t in part)), "prop": "imageinfo", "iiprop": "url",
                 "format": "json", "formatversion": "2"}
            if width:
                q["iiurlwidth"] = str(width)
            with _WIKI:
                answer = json.loads(_get(f"{WIKI_API}?{urllib.parse.urlencode(q)}"))["query"]
            renamed = {x["from"]: x["to"] for x in answer.get("normalized", [])}
            url = {p["title"]: p["imageinfo"][0].get("thumburl") or p["imageinfo"][0]["url"]
                   for p in answer.get("pages", []) if p.get("imageinfo")}
            for n, t in part:  # order = priority
                if n not in out and url.get(renamed.get(t, t)):
                    out[n] = url[renamed.get(t, t)]

    for width, group in ((PORTRAIT_PX, [n for n in names if n.endswith("|portrait")]),
                         (None, [n for n in names if not n.endswith("|portrait")])):
        ask([(n, _titles(n)[0]) for n in group], width)
        ask([(n, t) for n in group if n not in out for t in _titles(n)[1:]], width)
    return out


def _wiki_file(name: str, url: str) -> str:
    """File name for the local image; thumbnails are called “200px-X.png”."""
    d = re.sub(r"^\d+px-", "", urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[1]))
    return d if re.fullmatch(r"[\w\-. '()&,!]+\.(?:png|webp)", d) else "w_" + norm(name) + ".png"


def _poe2db_single(name: str) -> str | None:
    """Last attempt: the own page of the name on poe2db (main image, for skills the first skill icon)."""
    if name.endswith("|portrait"):
        return None
    skill = name.endswith("|skill")
    n = name[:-6] if skill else name
    try:
        t = _text(POE2DB + urllib.parse.quote(n.replace("'", "").replace(" ", "_"), safe="_()"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    m = re.search(r'src="https://cdn\.poe2db\.tw/image/(Art/2DArt/SkillIcons/(?!Support/)[\w/\-]+\.(?:webp|png))"', t) if skill else \
        re.search(r'<meta property="og:image" content="https://cdn\.poe2db\.tw/image/([\w/\-]+\.(?:webp|png))"', t)
    return m.group(1) if m else None


def fetch(name: str) -> Path | None:
    """Gets an image: local, catalog, wiki, single page. None = does not exist. Network errors are not remembered."""
    with _INDEX_LOCK:
        lock = _RUNNING.setdefault(name, threading.Lock())
    with lock:  # never the same image twice at the same time
        p = existing(name)
        if p or _does_not_exist(name):
            return p
        path = _from_catalog(name)
        if path:
            try:
                _remember(name, _download(CDN + path, _cdn_file(path)), "poe2db")
                return existing(name)
            except (urllib.error.HTTPError, ValueError):
                pass  # the catalog is out of date: normal search
        url = wiki_addresses([name]).get(name)
        if url:
            _remember(name, _download(url, _wiki_file(name, url)), "wiki")
            return existing(name)
        path = _poe2db_single(name)
        _remember(name, _download(CDN + path, _cdn_file(path)) if path else None, "poe2db")
        return existing(name)


# --- For the page ------------------------------------------------------------------------------------------
# A browser opens only six connections to the app, and the page needs them for everything else too. So only two questions wait until
# their image is there, the others are told to ask again. Meanwhile all of them are loaded, in the order in which they were asked for.

WAIT_S = 5    # so long a question waits at most
FORGET_S = 8  # what nobody has asked for again after this time is not on the page any more. What has failed is tried again
RETRY_S = (30, 60, 120, 300, 900, 1800, 3600)  # after a failure one of the images is tried again after these times, to see whether the source answers again
_WAITING = threading.BoundedSemaphore(2)
_JOBS: dict[tuple, "_Job"] = {}
_JOBS_LOCK = threading.Lock()
_workers = 0
_FAILED: dict[tuple, None] = {}
_again, _looking = 0, False


def again() -> int:
    """Changes when an image could be loaded after others had failed: then it is worth asking for those once more."""
    return _again


def _noted(names: tuple, failed: bool) -> None:
    global _again, _looking
    with _JOBS_LOCK:
        if failed:
            _FAILED.pop(names, None)
            _FAILED[names] = None  # at the end: the next time it is the turn of another one
            if _looking:
                return
            _looking = True
        elif not _FAILED:
            return
        else:
            _FAILED.pop(names, None)
            for n in [n for n, j in _JOBS.items() if j.state == "finished" and not j.path]:  # otherwise the page would still get the old answer
                del _JOBS[n]
            _again += 1
            return
    threading.Thread(target=_look_again, daemon=True).start()


def _look_again() -> None:
    """Not without an end: if nothing works after the last time, the next page that needs an image begins anew."""
    global _looking
    before = _again
    for wait in RETRY_S:
        time.sleep(wait)
        with _JOBS_LOCK:
            names = next(iter(_FAILED), None) if before == _again else None
        if not names:
            break
        with suppress(Exception):
            _first(names)
    with _JOBS_LOCK:
        _looking = False


class Later(Exception):
    """It is being loaded. Ask again."""


class _Job:
    def __init__(self) -> None:
        self.state, self.since, self.path, self.done = "waiting", time.monotonic(), None, threading.Event()


def _forget() -> None:
    for names in [n for n, j in _JOBS.items() if j.state != "running" and time.monotonic() - j.since > FORGET_S]:
        del _JOBS[names]


def _first(names: tuple) -> Path | None:
    for n in names:
        try:
            p = fetch(n)
        except Exception as e:  # noqa: BLE001 - offline, overloaded, an answer nobody expects …: again later
            if not OFFLINE:
                _noted(names, True)
                translation.report(f"Image for {n} not loaded: {e}")
            return None
        if p:
            break
    _noted(names, False)
    return p


def _work() -> None:
    """One of four threads that load what the page has asked for. It ends when nothing is left."""
    global _workers
    while True:
        with _JOBS_LOCK:
            _forget()
            names = next((n for n, j in _JOBS.items() if j.state == "waiting"), None)
            if not names:
                _workers -= 1
                return
            job, before = _JOBS[names], _again
            job.state = "running"
        with suppress(Exception):  # it could not even be reported. If this thread ended here, it would still count as one of the four
            job.path = _first(names)
        with _JOBS_LOCK:
            job.state, job.since = "finished", time.monotonic()
            if not job.path and before != _again:  # it failed while another one was already there again: no answer to keep
                _JOBS.pop(names, None)
        job.done.set()


def path_for(names: list[str]) -> Path | None:
    """Names in order of priority: the first one with an image wins."""
    global _workers
    for n in names:
        p = existing(n)
        if p:
            return p
    wanted = tuple(names[:3])
    if all(_does_not_exist(n) for n in wanted):
        return None
    with _JOBS_LOCK:
        _forget()
        job = _JOBS.setdefault(wanted, _Job())
        if job.state == "waiting":
            job.since = time.monotonic()
            if _workers < 4:
                threading.Thread(target=_work, daemon=True).start()
                _workers += 1
    if not job.done.is_set():
        if not _WAITING.acquire(blocking=False):
            raise Later
        try:
            if not job.done.wait(WAIT_S):
                raise Later
        finally:
            _WAITING.release()
    return job.path


# --- Preloading -----------------------------------------------------------------------------------------

def missing(names: list[str]) -> list[str]:
    return [n for n in dict.fromkeys(names) if n and not existing(n) and not _does_not_exist(n)]


def preload(names: list[str], progress=lambda i, n: None) -> dict:
    """Downloads all missing images in the given order, three at a time. What fails gets another chance later."""
    remaining = missing(names)
    result = {"total": len(remaining), "loaded": 0, "missing": 0, "errors": 0}
    finished = 0
    count_nodes = threading.Lock()

    def one(n: str, url: str, file: str, source: str) -> None:
        nonlocal finished
        ok = True
        try:
            if not existing(n):
                _remember(n, _download(url, file), source, at_once=False)
        except (OSError, ValueError):
            ok = False
        with count_nodes:
            result["loaded" if ok else "errors"] += 1
            finished += 1
            progress(finished, len(remaining))

    if not remaining:
        return result
    progress(0, len(remaining))
    with ThreadPoolExecutor(3) as pool:
        for i in range(0, len(remaining), WIKI_BATCH):  # in batches, so that the order is roughly kept
            part, jobs, searches = remaining[i:i + WIKI_BATCH], [], []
            for n in part:
                p = _from_catalog(n)
                if p:
                    jobs.append((n, CDN + p, _cdn_file(p), "poe2db"))
                else:
                    searches.append(n)
            try:
                addresses = wiki_addresses(searches) if searches else {}
            except (OSError, ValueError, KeyError) as e:
                translation.report(f"Image search in the wiki skipped: {e}")
                addresses = None
            for n in searches:
                if addresses and n in addresses:
                    jobs.append((n, addresses[n], _wiki_file(n, addresses[n]), "wiki"))
                else:  # on display fetch() still looks at the single page, only portraits never exist there
                    if addresses is not None and n.endswith("|portrait"):
                        _remember(n, None, None, at_once=False)
                    with count_nodes:
                        result["missing" if addresses is not None else "errors"] += 1
                        finished += 1
            list(pool.map(lambda j: one(*j), jobs))
    progress(len(remaining), len(remaining))
    save()
    return result
