# -*- coding: utf-8 -*-
"""Errors in plain words. What Python, Windows or a website says about them is for the log, with translation.report() or translation.problem()."""
from __future__ import annotations

import errno
import http.client
import re
import ssl
import urllib.error

NAMES = {"raw.githubusercontent.com": "GitHub", "api.github.com": "GitHub", "repoe-fork.github.io": "GitHub", "github.com": "GitHub"}
FULL = (errno.ENOSPC, errno.EDQUOT)
FULL_WINDOWS = (39, 112)  # ERROR_HANDLE_DISK_FULL, ERROR_DISK_FULL
MISTAKE = "The app made a mistake. Please try it again. If it happens again, the self-test in the settings shows the details."


class Said(OSError):
    """An error of the network that already has a sentence for the player."""
    said = True


def no_answer(e: Exception, site: str) -> str | None:
    """There was no answer at all. None: it is something else."""
    cause = e.reason if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError) and isinstance(e.reason, Exception) else e
    if isinstance(cause, TimeoutError) or isinstance(e, urllib.error.HTTPError) and e.code in (408, 504):
        return f"{site} did not answer in time. Please try again in a moment."
    if isinstance(cause, OSError) and not isinstance(cause, (urllib.error.HTTPError, ssl.SSLError)):
        return f"The app cannot reach {site}. Is there an internet connection?"
    return None


def of_the_disk(e: Exception) -> bool:
    return isinstance(e, OSError) and e.errno is not None and not isinstance(e, (urllib.error.URLError, ssl.SSLError, ConnectionError, TimeoutError)) and e.errno not in (errno.ENETUNREACH, errno.EHOSTUNREACH)


def text(e: BaseException, site: str = "") -> str:
    """One sentence for the player. site: where the app wanted to load something, if network.urlopen() has not noted it."""
    if isinstance(e, RuntimeError) or getattr(e, "said", False):  # these are ours
        return str(e)
    if of_the_disk(e):
        name = re.split(r"[\\/]", str(e.filename or ""))[-1].removesuffix(".tmp")  # without the folder, there can be the name of the user in it
        if e.errno in FULL or getattr(e, "winerror", None) in FULL_WINDOWS:
            return "The disk is full. Make some room, then try it again."
        if not name:
            return "The app could not read or write a file."
        if isinstance(e, PermissionError):
            return f"The app cannot use the file “{name}” right now. Does another program have it open?"
        if isinstance(e, FileNotFoundError):
            return f"The file “{name}” is not there any more."
        return f"The app could not read or write the file “{name}”."
    host = getattr(e, "host", "")
    if not (site := NAMES.get(host, host) or site):
        return "The app could not read or write a file." if isinstance(e, OSError) else MISTAKE
    if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 429, 451):
        return f"{site} does not let the app in at the moment. Please try again later."
    if isinstance(e, (OSError, http.client.HTTPException, ValueError, LookupError, EOFError)):
        return no_answer(e, site) or f"{site} gave an answer the app did not expect. Please try again later."
    return MISTAKE
