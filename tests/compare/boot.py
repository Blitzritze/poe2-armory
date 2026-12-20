"""Runs a server.py with a fixed clock, fixed random numbers and cached downloads, so that two versions of the app see the same world.

    python boot.py <server.py> <clock file> <cache folder> <online|offline> [arguments for server.py]

The clock file contains "2026-12-18 12:00:00" and may change while the app runs. Online: a page that is not in the cache is
downloaded once and kept; when the loop that loads the game data goes to sleep for hours, everything is there and "<clock file>.done" appears.
Offline: a page that is not in the cache counts as unreachable. Only the standard library is replaced, nothing of the app.
"""
import datetime
import hashlib
import io
import json
import os
import re
import runpy
import secrets
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

server, clock_file, cache, mode = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
real_datetime, real_strftime, real_urlopen, real_sleep = datetime.datetime, time.strftime, urllib.request.urlopen, time.sleep
counter = iter(range(10 ** 9))


def now() -> datetime.datetime:
    for _ in range(50):
        try:
            return FixedDatetime.strptime(clock_file.read_text().strip(), "%Y-%m-%d %H:%M:%S")
        except (OSError, ValueError):  # being rewritten right now
            real_sleep(.01)
    raise RuntimeError(f"no time in {clock_file}")


class FixedDatetime(real_datetime):
    @classmethod
    def now(cls, tz=None):
        return now()


def sleep(seconds: float) -> None:
    if mode == "online" and 2 * 3600 < seconds < 24 * 3600:  # the search for updates sleeps a whole day and says nothing about the game data
        clock_file.with_name(clock_file.name + ".done").touch()
    if seconds == 2:  # only the loop that reads the game log waits this long: tell the scenario that it has finished another round
        with open(clock_file.with_name(clock_file.name + ".rounds"), "a") as f:
            f.write(".")
    if seconds == .5 or mode == "online" and seconds <= 1:
        return  # the pauses between two pages: real downloads pause in urlopen
    real_sleep(seconds * .2 if .2 < seconds <= 5 else seconds)


class Answer(io.BytesIO):
    def __init__(self, body: bytes, headers: dict, url: str):
        super().__init__(body)
        self.headers, self.url, self.status, self.code = headers, url, 200, 200


def urlopen(request, *args, **kwargs):
    url = request if isinstance(request, str) else request.full_url
    if re.match(r"https?://(127\.0\.0\.1|localhost)[:/]", url):
        return real_urlopen(request, *args, **kwargs)
    entry = cache / hashlib.sha1(url.encode()).hexdigest()
    if not entry.with_suffix(".json").exists():
        if mode != "online":
            raise urllib.error.URLError("offline (not in the cache of the comparison)")
        cache.mkdir(parents=True, exist_ok=True)
        real_sleep(.5)
        try:
            with real_urlopen(request, *args, **kwargs) as r:
                body, info = r.read(), {"url": url, "status": 200, "headers": dict(r.headers.items())}
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            body, info = b"", {"url": url, "status": 404, "headers": {}}
        entry.with_suffix(".body").write_bytes(body)
        tmp = entry.with_suffix(f".{os.getpid()}.{time.monotonic_ns()}")
        tmp.write_text(json.dumps(info), encoding="utf-8")
        tmp.replace(entry.with_suffix(".json"))
    info = json.loads(entry.with_suffix(".json").read_text(encoding="utf-8"))
    if info["status"] != 200:
        raise urllib.error.HTTPError(url, info["status"], "Not Found", {}, None)
    return Answer(entry.with_suffix(".body").read_bytes(), info["headers"], url)


datetime.datetime = FixedDatetime
time.strftime = lambda fmt, t=None: real_strftime(fmt, t) if t is not None else now().strftime(fmt)
time.sleep = sleep
urllib.request.urlopen = urlopen
secrets.token_hex = lambda n=32: (hashlib.sha256(str(next(counter)).encode()).hexdigest() * (n // 32 + 1))[:2 * n]
sys.argv = [str(server), *sys.argv[5:]]
sys.path.insert(0, str(server.parent))
os.chdir(server.parent)
runpy.run_path(str(server), run_name="__main__")
