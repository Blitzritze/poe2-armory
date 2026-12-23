"""netcache.install(folder, mode): urllib answers from a folder. Same format as tests/compare/boot.py, so that all tools share one download.
online: what is missing is loaded once and kept, with a pause for every host. offline: what is missing counts as unreachable."""
import hashlib, io, json, os, re, threading, time, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import urlsplit

real = urllib.request.urlopen
PAUSE = 0.6
_locks, _last, _guard = {}, {}, threading.Lock()
asked = []  # (url, from the folder?)


class Answer(io.BytesIO):
    def __init__(self, body, headers, url):
        super().__init__(body)
        self.headers, self.url, self.status, self.code = headers, url, 200, 200
    def geturl(self): return self.url
    def info(self): return self.headers
    def getcode(self): return 200


def install(folder, mode="offline"):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    def urlopen(request, *a, **k):
        url = request if isinstance(request, str) else request.full_url
        if re.match(r"https?://(127\.0\.0\.1|localhost)[:/]", url):
            return real(request, *a, **k)
        entry = folder / hashlib.sha1(url.encode()).hexdigest()
        there = entry.with_suffix(".json").exists()
        asked.append((url, there))
        if not there:
            if mode != "online":
                raise urllib.error.URLError("offline (not in the folder)")
            host = urlsplit(url).hostname
            with _guard:
                lock = _locks.setdefault(host, threading.Lock())
            with lock:  # one after the other for every host, with a pause
                time.sleep(max(0, _last.get(host, 0) + PAUSE - time.monotonic()))
                try:
                    with real(request, *a, **k) as r:
                        body, info = r.read(), {"url": url, "status": 200, "headers": dict(r.headers.items())}
                except urllib.error.HTTPError as e:
                    if e.code != 404:
                        raise
                    body, info = b"", {"url": url, "status": 404, "headers": {}}
                finally:
                    _last[host] = time.monotonic()
            entry.with_suffix(".body").write_bytes(body)
            tmp = entry.with_suffix(f".{os.getpid()}.{time.monotonic_ns()}")
            tmp.write_text(json.dumps(info), encoding="utf-8")
            tmp.replace(entry.with_suffix(".json"))
        info = json.loads(entry.with_suffix(".json").read_text(encoding="utf-8"))
        if info["status"] != 200:
            raise urllib.error.HTTPError(url, info["status"], "Not Found", {}, None)
        return Answer(entry.with_suffix(".body").read_bytes(), info["headers"], url)
    urllib.request.urlopen = urlopen
