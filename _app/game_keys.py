"""The keys that open a window in the game, so that the overlay can make room for it.

Windows only tells whether a key is down, the game gets it as always. The app asks for nothing but the keys of the windows you have chosen,
only while the game is in front and only if you have switched this on. Nothing is stored. Which key opens what is in the settings file of the game."""
from __future__ import annotations

import ctypes
import os
import re
import threading

# The windows of the game and what they are called in its settings file
WINDOWS = {
    "inventory": ("open_inventory_panel",),
    "character": ("open_character_panel",),
    "skills": ("open_skill_panel",),
    "passives": ("open_passive_skills_panel", "open_atlas_passives_screen"),
    "world": ("open_world_panel",),
    "map": ("open_map",),
}
CLOSE = "close_panels"
CTRL, ALT, ESC = 0x11, 0x12, 0x1B
NAMES = {8: "Backspace", 9: "Tab", 13: "Enter", 20: "Caps Lock", 27: "Esc", 32: "Space", 33: "Page Up", 34: "Page Down", 35: "End", 36: "Home",
         37: "Left", 38: "Up", 39: "Right", 40: "Down", 45: "Insert", 46: "Delete", 4: "Mouse 3", 5: "Mouse 4", 6: "Mouse 5"}

Key = tuple[int, bool]  # the key as Windows counts it, and whether Ctrl belongs to it


def bindings(text: str) -> dict[str, list[Key]]:
    """Which keys open and close the windows, from the settings file of the game. Keys the app does not understand are left out."""
    text = text.replace("\r", "")
    mode = re.search(r"^user_input_mode=(\w+)", text, re.M)
    section = "WASD_ACTION_KEYS" if mode and mode[1].lower() == "wasd" else "ACTION_KEYS"
    found = re.search(rf"^\[{section}\]\n(.*?)(?=^\[|\Z)", text, re.M | re.S)
    values = dict(line.split("=", 1) for line in (found[1] if found else "").split("\n") if "=" in line)

    def keys(*names: str) -> list[Key]:
        out = []
        for name in names:
            # “85” is U, “85 2” is Ctrl+U, 0 is no key. Other second numbers are not known
            if (m := re.fullmatch(r"(\d+)(?: (\d+))?", values.get(name, "").strip())) and 0 < int(m[1]) < 256 and m[2] in (None, "0", "2"):
                out.append((int(m[1]), m[2] == "2"))
        return out
    result = {window: keys(*names) for window, names in WINDOWS.items()}
    return {**result, "close": [*keys(CLOSE), (ESC, False)]} if any(result.values()) else {}


def key_name(key: Key) -> str:
    code, ctrl = key
    if 48 <= code <= 57 or 65 <= code <= 90:
        name = chr(code)
    elif 112 <= code <= 135:
        name = f"F{code - 111}"
    elif 96 <= code <= 105:
        name = f"Num {code - 96}"
    else:
        name = NAMES.get(code) or _name_on_keyboard(code) or f"#{code}"
    return f"Ctrl+{name}" if ctrl else name


def _name_on_keyboard(code: int) -> str:
    """What is printed on the key, for example Ö."""
    if os.name != "nt":
        return ""
    u = ctypes.windll.user32
    text = ctypes.create_unicode_buffer(32)
    return text.value if u.GetKeyNameTextW(u.MapVirtualKeyW(code, 0) << 16, text, 32) else ""


def state(code: int) -> int:
    """0x8000: the key is down. 1: it has been pressed since the last question, so that a quick press is not missed."""
    return ctypes.windll.user32.GetAsyncKeyState(code) & 0x8001 if os.name == "nt" else 0


class Room:
    """Whether the overlay has to make room at the moment. The game does not say whether a window is open, so the app follows the keys: the key of
    a window opens it, the same key closes it, and Esc, “close all” or a new area close everything."""

    def __init__(self, ask=state):
        self.ask, self.down, self.known = ask, set(), set()
        self.away, self.window, self.count = False, None, 0
        self.changed = threading.Condition()

    def _set(self, away: bool, window: str | None = None) -> None:
        with self.changed:
            self.window = window
            if away != self.away:
                self.away, self.count = away, self.count + 1
                self.changed.notify_all()

    def everything_closed(self) -> None:
        self._set(False)

    def pause(self) -> None:
        """The game is not in front. What is pressed until it is again does not count."""
        self.known = set()

    def look(self, keys: dict[str, list[Key]], chosen: tuple[str, ...]) -> None:
        """One look at the keys of the chosen windows, and at the ones that close them while the overlay is away."""
        wanted = {code: [] for window in chosen for code, _ in keys.get(window, [])}
        for window in chosen:
            for code, ctrl in keys.get(window, []):
                wanted[code].append((window, ctrl))
        if self.away:
            for code, ctrl in keys.get("close", []):
                wanted.setdefault(code, []).append(("close", ctrl))
        pressed = []
        for code in wanted:
            s = self.ask(code)
            if s and code not in self.down and code in self.known:  # the first answer also tells about a press long ago
                pressed.append(code)
            (self.down.add if s & 0x8000 else self.down.discard)(code)
        self.known = set(wanted)
        for code in pressed:
            ctrl, alt = bool(self.ask(CTRL) & 0x8000), bool(self.ask(ALT) & 0x8000)
            window = next((w for w, c in wanted[code] if c == ctrl), None)
            if alt or not window:  # Ctrl+Alt+C copies an item, it does not open the character
                continue
            if window == "close" or self.away and window == self.window:
                self._set(False)
            else:
                self._set(True, window)

    def wait(self, seen: int, seconds: float) -> dict:
        """Answers as soon as something has changed since the count the overlay knows."""
        with self.changed:
            self.changed.wait_for(lambda: self.count != seen, seconds)
            return {"away": self.away, "count": self.count}
