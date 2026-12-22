# -*- coding: utf-8 -*-
"""How far the app is with everything it loads and calculates in the background, for the bar in the page.

A run begins with the start of the app or with whatever changes later. Its parts can run at the same time, each says itself how far it is.
"""
from __future__ import annotations

import threading
import time

# (id, what the page calls it, how much of the bar it gets). A part gets the same share whether there is much to do for it or not:
# nobody knows that before it begins, and a bar that goes back says less than one that moves unevenly. The calculations take most of the time
BAR = [("tree", "Passive Tree", 2), ("language", "Texts of your game", 2), ("images", "Images", 2), ("quests", "Quests", 1),
       ("patch", "Patch notes", 1), ("game_data", "Game data", 3), ("calculations", "Calculations", 20)]
STEPS = ("Your character", "Loot", "Passive Tree", "Skills", "What to look for", "Crafting")  # of the calculations, one after the other
QUIET_S = 3  # later runs are often over at once, the bar would only flash
OPEN = ("waiting", "working")


class Loading:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.parts: dict[str, dict] = {}
        self.since, self.runs = 0.0, 0

    def plan(self, *ids: str) -> None:
        """These parts are going to be done. As long as others are not finished they belong to the same run."""
        if not ids:
            return
        with self.lock:
            if not self._running():
                self.parts, self.since, self.runs = {}, time.monotonic(), self.runs + 1
            for i in ids:
                self.parts[i] = {"state": "waiting", "finished": 0, "total": 0, "text": "", "note": ""}

    def step(self, id_: str, finished: int = 0, total: int = 0, text: str = "") -> None:
        """total: 0 as long as nobody knows how much it is. Without a plan() before it nothing is shown."""
        with self.lock:
            if (p := self.parts.get(id_)) and p["state"] in OPEN:
                p.update(state="working", finished=max(0, min(finished, total)), total=total, text=text)

    def done(self, id_: str, failed: bool = False, note: str = "") -> None:
        """The first one counts: what has failed stays failed. note: what the player should know when everything is over."""
        with self.lock:
            if (p := self.parts.get(id_)) and p["state"] in OPEN:
                p.update(state="failed" if failed else "done", text="", note=note)

    def _running(self) -> bool:
        return any(p["state"] in OPEN for p in self.parts.values())

    def running(self) -> bool:
        """Whether the page should show it."""
        with self.lock:
            return self._running() and (self.runs <= 1 or time.monotonic() - self.since >= QUIET_S)

    def shown(self) -> dict:
        """{"running", "parts": [{"id", "name", "weight", "state", "finished", "total", "text", "note"}]} in a fixed order"""
        running = self.running()
        with self.lock:
            return {"running": running, "parts": [{"id": i, "name": name, "weight": weight, **self.parts[i]} for i, name, weight in BAR if i in self.parts]}
