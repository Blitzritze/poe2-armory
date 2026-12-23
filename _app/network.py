# -*- coding: utf-8 -*-
"""Opens the pages the app loads data from. If they do not answer at all, whoever comes next does not wait as well: dozens of files one after the other would take many minutes."""
from __future__ import annotations

import contextlib
import http.client
import threading
import time
import urllib.error
import urllib.request
import zlib
from urllib.parse import urlsplit

SILENT = 2      # so many times in a row without an answer, then this host is left alone
SILENT_ALL = 3  # the same for all of them together, then it is the network
PAUSE_S = 60    # after that one is tried again
SLOW_S = 5      # an error after a longer time counts as well, for example if the name of a host is not found

_LOCK = threading.Lock()
_NO_ANSWER: dict[str, tuple[int, float]] = {}  # {host, "" for all: (times in a row, when it was the last time)}


def _waiting(host: str) -> bool:
    """Whether this host is left alone right now."""
    with _LOCK:
        return any(n >= most and time.monotonic() - last < PAUSE_S for n, last, most in ((*_NO_ANSWER.get(host, (0, 0.0)), SILENT), (*_NO_ANSWER.get("", (0, 0.0)), SILENT_ALL)))


@contextlib.contextmanager
def urlopen(request: urllib.request.Request, timeout: float):
    """Like urllib.request.urlopen(), but OSError at once if there was no answer again and again a moment ago."""
    host = urlsplit(request.full_url).hostname or ""
    if _waiting(host):
        raise OSError(f"{host} does not answer")
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            yield r
    except urllib.error.HTTPError:  # it does answer
        _forget(host)
        raise
    except OSError as e:
        if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError) or time.monotonic() - start > SLOW_S:
            with _LOCK:
                for k in (host, ""):
                    _NO_ANSWER[k] = _NO_ANSWER.get(k, (0, 0.0))[0] + 1, time.monotonic()
        raise
    except (http.client.HTTPException, EOFError, zlib.error) as e:  # only a part has arrived. In Python this is no OSError, and that is what everybody who loads a page expects
        raise OSError(f"{host}: the connection broke off: {e}") from e
    _forget(host)


def _forget(host: str) -> None:
    with _LOCK:
        for k in (host, ""):
            _NO_ANSWER.pop(k, None)
