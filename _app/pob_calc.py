"""What an item changes, calculated by the Path of Building 2 the player has installed (https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2, MIT).

Nothing of it belongs to the app, and nothing of it is changed: a process of its own (path_of_building/worker.py) reads its program files, without a window
and without the right to write anything. It gets the character the app knows, never the builds of the player. Without it the app works as before.

Its numbers are only shown after checks: from one version to the next the same character has been calculated differently without any message. Everything
the game shows itself has to be the same, every item, gem and passive has to arrive. If something is wrong there is a reason instead of a number.
The damage is the one of the skill window of the game: a hit with full Life and Mana, without an enemy. What an enemy changes is only named if it matters.
"""
from __future__ import annotations

import collections
import contextlib
import ctypes
import functools
import gzip
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zlib
from pathlib import Path

import gamedata
import network
import pob_code
import poeitem
import self_test
import updates

WORKER = Path(__file__).resolve().parent / "path_of_building" / "worker.py"
COPIES = Path(__file__).resolve().parent / "path-of-building"  # copies of two libraries, see libraries()
NEEDED = ("Launch.lua", "manifest.xml", "lua51.dll", "lua-utf8.dll")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BEHIND = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)  # the game comes first
START_S, ANSWER_S, IDLE_S = 60, 10, 600
SETTLED_S = 8  # after an update has written its last file
TRY_AGAIN_S = 30  # after it could not be started
KNOWN_RESULTS = 8000  # a character with a full stash has about 1500
KEPT_CHARACTERS = 4  # in the file: as it is now and as it was before the last changes, or other profiles
SAVE_S, SAVE_BUSY_S = 5, 30  # after the last result, and while it goes on calculating
MORE = ("nodes", "supports", "like")  # questions of the tree, the skills tab and what to look for, items come first
ON_SCREEN_S = 10  # a page asks for what it is waiting for about every second
TOGETHER = 30  # so many modifiers are checked at once whether they have a say in the damage
SHORT_MB = 400  # with less free memory the PC only moves it to and from the disk
NO_MEMORY = "Your PC has too little free memory for Path of Building 2. Close a few programs. The app tries again by itself."
ENEMY_MATTERS = 2  # percentage points between the change in the skill window and the one against the enemy
ENEMIES = ("None", "Boss", "Pinnacle")  # as on its configuration page. The level of normal monsters and bosses is the one of the character
SLOTS = {ours: theirs for theirs, ours in pob_code.SLOTS.items()}
QUESTS = {ours: node for node, ours in pob_code.QUESTS.items()}
CHOSEN = {ours: effect for effect, ours in pob_code.CHOSEN.items()}
IN_GAME = {"life": ("Life", "Life"), "mana": ("Mana", "Mana"), "es": ("Energy Shield", "EnergyShield"), "spirit": ("Spirit", "Spirit"),
           "str": ("Strength", "Str"), "dex": ("Dexterity", "Dex"), "int": ("Intelligence", "Int")}
HITS = {"physical": "PhysicalMaximumHitTaken", **{e: f"{e.title()}MaximumHitTaken" for e in poeitem.ELEMENTS}}
OTHER = {"life": "Life", "es": "EnergyShield", "ward": "Ward", "mana": "Mana", "spirit": "Spirit", "life_regen": "LifeRegenRecovery", "mana_regen": "ManaRegenRecovery", "stun": "StunThreshold",
         "move": "EffectiveMovementSpeedMod"}
CHANCES = {"evade": "EvadeChance", "deflect": "DeflectChance", "block": "EffectiveBlockChance"}
_STATE = re.compile(r"^(Recovers |Consumes |Currently has |Lasts |Right click|Used (?:when|automatically)|Can only|\()")  # of flasks and charms, not a modifier
_TAIL = re.compile(r"\s+—\s+Unscalable Value$")


class Refused(RuntimeError):
    """Path of Building 2 has answered with an error."""


class Gone(RuntimeError):
    """The process has crashed or was ended because it took too long. The next question starts a new one."""


# --- The installation --------------------------------------------------------------------------------

def _installed() -> list[Path]:
    """The folder its installer has entered, then the usual one."""
    found = []
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Path of Building Community (PoE2)") as k:
                    found.append(Path(str(winreg.QueryValueEx(k, "InstallLocation")[0]).strip('" ')))
            except OSError:
                pass
    except ImportError:
        pass
    if os.environ.get("APPDATA"):
        found.append(Path(os.environ["APPDATA"]) / "Path of Building Community (PoE2)")
    return found


def is_installation(folder: Path) -> bool:
    return all((folder / n).is_file() for n in NEEDED)


def find(chosen: str = "") -> Path | None:
    """The folder of Path of Building 2. chosen: entered by the player, for a copy without an installer."""
    if chosen:
        folder = Path(chosen.strip().strip('"'))
        folder = folder.parent if folder.suffix.lower() == ".exe" else folder
        return folder.resolve() if folder.is_absolute() and is_installation(folder) else None
    return next((p.resolve() for p in _installed() if is_installation(p)), None)


def unfinished(folder: Path) -> bool:
    """A fresh installation only has a part of the files and “first.run”. It loads the rest when it is started for the first time. The manifest changes with every update."""
    try:
        return (folder / "first.run").exists() or time.time() - (folder / "manifest.xml").stat().st_mtime < SETTLED_S
    except OSError:
        return True


TESTED = "0.28.1"  # the newest version that has passed all tests of the app
MANIFEST = "https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/master/manifest.xml"  # it looks for its own updates there. Its list of releases can be behind


def _version(manifest: str) -> str:
    m = re.search(r'<Version\b[^>]*\bnumber="([^"]{1,20})"', manifest[:4000])
    return m[1] if m else "?"


def version(folder: Path) -> str:
    return _version((folder / "manifest.xml").read_text(encoding="utf-8", errors="replace"))


def edition(folder: Path) -> tuple | None:
    """Another one after every update, also if the same version is installed once more: the updater replaces the manifest last. None: it is being replaced right now."""
    try:
        there = version(folder)
        with contextlib.suppress(FileNotFoundError):
            return there, (folder / "manifest.xml").stat().st_mtime_ns
        return there, 0
    except OSError:
        return None


def newest() -> str:
    with network.urlopen(urllib.request.Request(MANIFEST, headers=pob_code.UA), timeout=15) as r:
        found = _version(r.read(4000).decode("utf-8", "replace"))
    if not updates.version_key(found):
        page = "manifest.xml"
        raise RuntimeError(f"Page {page} has a different structure now")
    return found


def compare_versions(installed: str, newest_: str) -> dict | None:
    """{"newest", "older": there is a newer one, "tested": whether the app has been tested with the newer of the two}. None if one of them is not known."""
    here, there = updates.version_key(installed), updates.version_key(newest_)
    return {"newest": newest_, "older": here < there, "tested": max(here, there) <= updates.version_key(TESTED)} if here and there else None


def libraries(folder: Path) -> tuple[str, str]:
    """(LuaJIT, search path for lua-utf8) as copies: Windows locks a library that is in use, and the updater of Path of Building 2 would wait for it forever."""
    names = ("lua51.dll", "lua-utf8.dll")
    data = {n: (folder / n).read_bytes() for n in names}
    target = COPIES / hashlib.sha256(b"".join(data.values())).hexdigest()[:16]
    target.mkdir(parents=True, exist_ok=True)
    for n, content in data.items():
        if not (target / n).is_file() or (target / n).read_bytes() != content:
            (target / f"{n}.new").write_bytes(content)
            os.replace(target / f"{n}.new", target / n)
    for old in COPIES.iterdir():
        if old != target and old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
    return str(target / names[0]), str(target / "?.dll")


# --- The process -------------------------------------------------------------------------------------

class Process:
    def __init__(self, folder: Path):
        self.folder, self.process, self.number, self.info = folder, None, 0, {}
        self.lines: queue.Queue = queue.Queue()
        self.errors: list[str] = []

    def start(self) -> dict:
        self.lines, self.errors, self.number = queue.Queue(), [], 0
        self.process = subprocess.Popen([sys.executable, "-X", "utf8", str(WORKER), str(self.folder), *libraries(self.folder)], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", creationflags=NO_WINDOW | BEHIND, cwd=WORKER.parent)
        threading.Thread(target=self._read, args=(self.process, self.lines), daemon=True).start()
        threading.Thread(target=self._read_errors, args=(self.process, self.errors), daemon=True).start()
        try:
            self.info = self._answer(0, START_S)
        except Refused:
            self.stop()  # it ends by itself then, the next question needs a new one
            raise
        return self.info

    def alive(self) -> bool:
        """Somebody can have ended it since the last answer."""
        if self.process and self.process.poll() is not None:
            self._close()
        return bool(self.process)

    @staticmethod
    def _read(process: subprocess.Popen, lines: queue.Queue) -> None:
        with process.stdout:
            for line in process.stdout:
                lines.put(line)
        lines.put(None)

    @staticmethod
    def _read_errors(process: subprocess.Popen, errors: list[str]) -> None:
        with process.stderr:
            errors.extend(process.stderr)

    def _answer(self, number: int, limit: float) -> dict:
        until = time.monotonic() + limit
        while True:
            try:
                line = self.lines.get(timeout=max(.01, until - time.monotonic()))
            except queue.Empty:
                self.stop()
                raise Gone(f"no answer within {limit:g} seconds") from None
            if line is None:
                code = self.process.wait()
                self._close()
                raise Gone(f"the process has ended with code {code}: {self_test.end_of(''.join(self.errors), 300)}")
            d = json.loads(line)
            if d.get("id") == number:
                if "error" in d:
                    raise Refused(str(d["error"]).split("\nstack traceback", 1)[0][:300])
                return d["ok"]

    def ask(self, command: str, *arguments) -> dict:
        if not self.alive():
            self.start()
        self.number += 1
        try:
            self.process.stdin.write(json.dumps({"id": self.number, "command": command, "arguments": [str(a) for a in arguments]}) + "\n")
            self.process.stdin.flush()
        except OSError:
            pass  # it is gone, _answer() says why
        try:
            return self._answer(self.number, ANSWER_S)
        except Refused:
            if command == "load":  # what comes after a refused build is not reliable: other numbers, or errors for every build
                self.stop()
            raise

    def stop(self) -> None:
        if self.process:
            self.process.kill()
            self.process.wait()
            self._close()

    def _close(self) -> None:
        try:
            self.process.stdin.close()
        except OSError:
            pass  # what was still to be written has no reader any more
        self.process = None


# --- The character ------------------------------------------------------------------------------------

def rewards(quests: list[dict]) -> tuple[list[str], list[tuple[str, str]]]:
    """Permanent rewards are passives without a connection: (passives, [(passive, choice)]). A choice that is not known is left out, the check of the values finds it if it matters."""
    done = [(QUESTS[q["id"]], CHOSEN.get(q.get("pick") or "")) for q in quests if q.get("done") and q.get("id") in QUESTS]
    return [n for n, _ in done], [(n, c) for n, c in done if c]


def _text(s) -> str:
    """Only the five entities with a name: the reader of Path of Building 2 drops all others, such as &#x27;"""
    s = str(s)
    for a, b in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ('"', "&quot;"), ("'", "&apos;")):
        s = s.replace(a, b)
    return "".join(c for c in s if c in "\n\t" or c >= " ")


def worn(gear: dict[str, str]) -> dict[str, str]:
    """{slot: text of the item}, with the text of set 1 where the same weapon is used in another set."""
    out = {}
    for slot, text in gear.items():
        text = gear.get(slot.rstrip("23"), "") if text == poeitem.SAME else text
        if text and slot in SLOTS:
            out[slot] = text
    return out


def build(c: dict, gear: dict[str, str], enemy: str) -> str:
    """The character as Path of Building 2 stores it. c: level, penalty (of the act), class {number, name}, ascendancy {id, name}, tree {version, nodes, attributes},
    quests, skills, sync (the values of the character panel, with the penalty at that time), then (character and gear at that time)."""
    ids, items, slots = {}, [], []
    for slot, text in worn(gear).items():  # it reads the long form of the game (Ctrl+Alt+C) itself
        if text not in ids:
            ids[text] = len(ids) + 1
            items.append(f'<Item id="{ids[text]}">\n{_text(text.replace("—", "-"))}\n</Item>')  # in a stored build it does not know the long dash, and a catalyst would do nothing
        slots.append(f'<Slot name="{SLOTS[slot]}" itemId="{ids[text]}"/>')
    nodes, sets = c["tree"]["nodes"], {}
    for k, kind in nodes.items():
        if kind in ("set1", "set2"):
            sets.setdefault(kind[3:], []).append(k)
    at = {a: ",".join(k for k, v in c["tree"]["attributes"].items() if v == a and k in nodes) for a in poeitem.ATTRS}
    given, choices = rewards(c["quests"])
    overrides = f'<AttributeOverride strNodes="{at["str"]}" dexNodes="{at["dex"]}" intNodes="{at["int"]}"/>' + "".join(f'<VariantOverride nodeId="{n}" effectId="{e}"/>' for n, e in choices)
    groups = "".join('<Skill enabled="true" includeInFullDPS="false" mainActiveSkill="1">' + "".join(
        f'<Gem nameSpec="{_text(n)}" level="{int(lv)}" quality="{int(q)}" enabled="true" enableGlobal1="true" enableGlobal2="true" count="1"{' corrupted="true"' if corrupted else ""}/>'
        for n, lv, q, corrupted in [(s["name"], s.get("level") or 1, s.get("quality") or 0, s.get("corrupted")), *((x, 1, 0, False) for x in s["supports"])]) + "</Skill>" for s in c["skills"])
    settings = f'<Input name="resistancePenalty" number="{int(c["penalty"])}"/><Input name="enemyIsBoss" string="{enemy if enemy in ENEMIES else "None"}"/>'
    settings += "".join(f'<Input name="condition{x}" boolean="true"/>' for x in ("FullLife", "FullMana", "HighMana"))  # as when you look at the skill window of the game
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<PathOfBuilding2>\n<Build targetVersion="0_1" viewMode="ITEMS" level="{int(c["level"])}" className="{_text(c["class"]["name"])}" '
            f'ascendClassName="{_text((c["ascendancy"] or {}).get("name", "None"))}" mainSocketGroup="1" characterLevelAutoMode="false"/>\n'
            f'<Tree activeSpec="1"><Spec title="Armory" treeVersion="{_text(c["tree"]["version"])}" classInternalId="{int(c["class"]["number"])}" '
            f'ascendancyInternalId="{_text((c["ascendancy"] or {}).get("id", ""))}" secondaryAscendClassId="0" nodes="{",".join([*nodes, *given])}">'
            + "".join(f'<WeaponSet{n} nodes="{",".join(k)}"/>' for n, k in sorted(sets.items())) + f"<Sockets/><Overrides>{overrides}</Overrides></Spec></Tree>\n"
            f'<Skills activeSkillSet="1"><SkillSet id="1" title="Armory">{groups}</SkillSet></Skills>\n'
            f'<Items activeItemSet="1">\n' + "\n".join(items) + f'\n<ItemSet id="1" title="Armory" weaponSet="1">{"".join(slots)}</ItemSet></Items>\n'
            f'<Config activeConfigSet="1"><ConfigSet id="1" title="Armory">{settings}</ConfigSet></Config>\n</PathOfBuilding2>')


# --- Checks -------------------------------------------------------------------------------------------

def _row(line: str) -> str:
    return _TAIL.sub("", poeitem.clean(line))


def _words(line: str) -> str:
    """A line without its numbers, to find it again: the two programs round and add up differently."""
    return re.sub(r"[+-]?\d+(?:[.,]\d+)?", "#", _row(line)).lower()


def _rounded_apart(text: str, there: dict | None) -> int:
    """With “increased effect of Socketed Augment Items” the game rounds down every rune, the program all with the same stat together. How many of them can make a number larger there by one. That is only if it knows them."""
    runes = (there or {}).get("runes") or []
    if len(runes) < 2 or "effect of Socketed" not in text:
        return 0
    lines = [x for x in there["lines"].get("runeModLines", []) if not x.startswith("Bonded:")]
    page = gamedata.page_for(poeitem.parse(text) or {})  # a rune can have two lines, then there are as many lines as runes although two of them share one
    known = gamedata.runes_for(page) if page else {}
    stats = collections.Counter(k for r in runes for k in {_words(z) for z in known.get(r, r).split(" / ") if not z.startswith("Bonded:")})
    return max(0, len(runes) - len(lines), max(stats.values()) - 1)


WHOLE_ITEM = "the whole item"


def item_problems(text: str, there: dict | None) -> list[str]:
    """What the game says on the item and Path of Building 2 does not have, or has with another number. An older version can lose a whole weapon without a message."""
    item = poeitem.parse(text)
    if not item:
        return []
    if not there or not there.get("base"):
        return [WHOLE_ITEM]
    theirs = [y for lines in there["lines"].values() for x in lines for y in x.split("\n")]
    exact = {x.lower() for x in theirs}
    rows = [x for m in item["mods"] for x in map(_row, m["lines"]) if not _STATE.match(x)]
    bad = [x for x in rows if x.lower() not in exact]
    names = {"Armour": ("armour",), "Evasion Rating": ("evasion",), "Energy Shield": ("energy_shield",), "Critical Hit Chance": ("crit",), "Physical Damage": ("physical_min", "physical_max")}
    runes, more = [z for z in there["lines"].get("runeModLines", []) if not z.startswith("Bonded:")], _rounded_apart(item["text"], there)
    for label, value in item["properties"]:
        if label in names:
            shown, theirs = [poeitem._decimal(x) for x in re.findall(r"\d+(?:[.,]\d+)?", value)[:len(names[label])]], [round(there.get(k) or 0, 2) for k in names[label]]
            if shown != theirs and not (more and _same_base(item, label, shown, theirs, runes)):
                bad.append(f"{label}: {value}")
        elif label == "Attacks per Second" and abs((there.get("attacks") or 0) - poeitem._num(value)) > .011 + more * poeitem._num(value) / 100:  # the game cuts the time of an attack to whole milliseconds
            bad.append(f"{label}: {value}")
    # Equal runes are one line in one of the programs and two in the other, so their numbers are added up
    sums = lambda lines: {k: sum(float(x) for z in lines if _words(z) == k for x in re.findall(r"\d+(?:\.\d+)?", _row(z))) for k in map(_words, lines)}  # noqa: E731
    have = sums(runes)
    bad += [next(_row(z) for z in item["runes"] if _words(z) == k) for k, v in sums(item["runes"]).items() if k in have and not -.005 < have[k] - v < more * k.count("#") * (.1 if v % 1 else 1) + .005]
    return list(dict.fromkeys(bad))


def _same_base(item: dict, label: str, shown: list[float], theirs: list[float], runes: list[str]) -> bool:
    """Whether a value differs only because of the numbers of the runes: without them the base has the same one, both programs show it rounded."""
    here, there = (poeitem.base_values({**item, "runes": r, "properties": [(label, "-".join(map(str, v)))]}).get(label) for r, v in ((item["runes"], shown), (runes, theirs)))
    return bool(here and there) and all(abs(a - b) <= 1 for a, b in zip(here, there))


def lost_runes(text: str, there: dict) -> list[str]:
    """Lines of runes that are on the item and not in Path of Building 2: it loses one of a rune with two lines if there are others next to it. Everything else on the item is right."""
    similar = " / ".join(_words(y) for lines in there["lines"].values() for x in lines for y in x.split("\n"))
    return list(dict.fromkeys(x for x in map(_row, (poeitem.parse(text) or {"runes": []})["runes"]) if not _STATE.match(x) and _words(x) not in similar))


def not_counted(text: str, there: dict) -> list[str]:
    """Lines that Path of Building 2 does not calculate. Not a reason against its numbers, but the player has to see them."""
    return [x[0] for x in there.get("unread", []) if not _STATE.match(x[0])] + lost_runes(text, there)


def missing_parts(c: dict, answer: dict) -> list[str]:
    """Passives, class and ascendancy that Path of Building 2 does not have."""
    given, _ = rewards(c["quests"])
    lost, problems = [k for k in [*c["tree"]["nodes"], *given] if k not in answer["passives"]], []
    if apart := list(dict.fromkeys(name for k, name in c["tree"].get("apart", {}).items() if k in lost)):
        problems.append(f"Behind a point of one weapon set your tree has other points, which the game does not allow: {'; '.join(apart[:5])}. Please correct your tree.")
        lost = [k for k in lost if k not in c["tree"]["apart"]]
    if lost:
        problems.append(f"Path of Building 2 does not know {len(lost)} of your passives.")
    for own, there in ((c["class"], answer.get("class")), (c["ascendancy"], answer.get("ascendancy"))):
        if own and own["name"] != there:
            problems.append(f"Path of Building 2 does not know {own['name']}.")
    return problems


def different(sync: dict, stats: dict, more: int = 0) -> list[str]:
    """Everything the game shows in the character panel and Path of Building 2 calculates differently. more: runes that are rounded in another way there (_rounded_apart), each can make a value one point or one percent larger."""
    pairs, problems = [(label, sync.get(k), stats.get(v)) for k, (label, v) in IN_GAME.items()], []
    pairs += [(f"{e.title()} Resistance", v, stats.get(f"{e.title()}ResistTotal")) for e, v in (sync.get("resi_uncapped") or {}).items()]
    for label, a, b in pairs:
        if a is not None and (not isinstance(b, (int, float)) or not -1 <= b - a <= 1 + more * max(1, a / 100)):
            problems.append(f"{label}: {a} in the game, {round(b) if isinstance(b, (int, float)) else '?'} in Path of Building 2")
    return problems


# --- Results ------------------------------------------------------------------------------------------

def change(before, after) -> float | None:
    """In percent. None if there is nothing to compare."""
    ok = isinstance(before, (int, float)) and isinstance(after, (int, float)) and before > 0
    return round((after / before - 1) * 100, 1) if ok else None


def skill_change(a: dict, b: dict) -> dict | None:
    """What is different for one skill: {"hit", "speed", "over_time"} in percent. "enemy" only if it differs from the hit, "cost" (Mana), "area", "duration",
    "cooldown", "life_cost" and "projectiles" (how many more or less) only if they change. None if the skill does no damage."""
    hit, speed, over_time, enemy = (change(a.get(k), b.get(k)) for k in ("AverageDamage", "Speed", "TotalDot", "EnemyDamage"))
    if hit is None and over_time is None:
        return None
    out = {"hit": hit, "speed": speed, "over_time": over_time if hit is None else None}
    if hit is not None and enemy is not None and abs(enemy - hit) >= ENEMY_MATTERS:  # Armour, resistances, penetration
        out["enemy"] = enemy
    out |= {k: x for k, name in (("cost", "ManaCostRaw"), ("area", "AreaOfEffectMod"), ("duration", "Duration"), ("cooldown", "Cooldown")) if (x := change(a.get(name), b.get(name)))}
    return out | {k: x for k, name in (("life_cost", "LifeCost"), ("projectiles", "ProjectileCount")) if (x := round((b.get(name) or 0) - (a.get(name) or 0), 1))}


def skill_changes(before: dict[int, list[dict]], after: dict[int, list[dict]], only: int | None = None) -> list[dict]:
    """What every skill does with the new item. {weapon set: skills}. A skill belongs to the first set whose weapon it works with. only: the set that has got a new weapon or a passive of its own."""
    out = []
    for i, first in enumerate(next(iter(before.values()), [])):
        n = only or next((k for k in before if not before[k][i]["off"]), next(iter(before)))
        a, b = before[n][i], after[n][i]
        d = {"name": first["name"], "minion": bool(a["minion"] or b["minion"]), "set": n}
        if a["off"] and b["off"]:
            continue
        if a["off"] or b["off"]:
            out.append({**d, "works": not b["off"]})
        elif what := skill_change(a, b):
            out.append({**d, **what})
    return out


def stats_of(d: dict, number: int | None = None) -> dict:
    """Life and defences with this weapon set, otherwise with the first one that is used. What is compared has to have the same weapons."""
    return (d.get("stats_of") or {}).get(number or next(iter(d["sets"]), 1)) or d["stats"]


def largest_hits(stats: dict) -> dict[str, int | None]:
    """{kind of damage: the largest hit that is survived with full Life}. None for somebody who is immune."""
    return {k: round(stats[v]) if isinstance(stats.get(v), (int, float)) else None for k, v in HITS.items()}


def own_skills(sets: dict[int, list[dict]], parts: dict[int, list[dict]]) -> list[dict]:
    """What the skills do now, every part of them as in the skill window of the game, each with the first weapon set it works with. Parts without damage are left out."""
    out = []
    for i, first in enumerate(next(iter(sets.values()), [])):
        n = next((k for k in sets if not sets[k][i]["off"]), None)
        for d in [x for x in parts.get(n, []) if x["name"] == first["name"]] if n else []:
            hit, over_time = d.get("AverageDamage") or 0, d.get("TotalDot") or 0
            if (hit or over_time) and not any(x["name"] == d["name"] and x["part"] == d["part"] for x in out):
                out.append({"name": d["name"], "part": d["part"], "minion": d["minion"], "set": n, "hit": round(hit, 2), "over_time": 0 if hit else round(over_time, 2),
                            "enemy": round(d["EnemyDamage"], 2) if hit and d.get("EnemyDamage") else None})
    return out


def total(e: dict | None) -> float:
    """Damage per hit and hits per second together, in percent."""
    if not e:
        return 0.0
    return e["over_time"] if e.get("over_time") is not None else round(((1 + (e.get("hit") or 0) / 100) * (1 + (e.get("speed") or 0) / 100) - 1) * 100, 1)


def defence_changes(before: dict, after: dict) -> list[dict]:
    """The largest hit of every kind that the character survives. Only what is different."""
    out = [{"key": k, "before": before.get(v), "after": after.get(v)} for k, v in HITS.items()]
    number = lambda x: round(x) if isinstance(x, (int, float)) else None  # noqa: E731 - “inf” for somebody who is immune
    return [{**d, "before": number(d["before"]), "after": number(d["after"]), "percent": change(d["before"], d["after"])} for d in out if number(d["before"]) != number(d["after"])]


def other_changes(before: dict, after: dict) -> list[dict]:
    """What else the whole character gets or loses: "percent", or "points" for a chance."""
    out = [{"key": k, "percent": x} for k, name in OTHER.items() if (x := change(before.get(name), after.get(name)))]
    for o in out:
        if o["key"] == "life_regen":  # +20 is +700% for somebody who has 3. So it is compared with the Life it fills up. With Chaos Inoculation there is only 1
            o["of_life"] = round((after["LifeRegenRecovery"] - before["LifeRegenRecovery"]) / after["Life"] * 100, 2) if (after.get("Life") or 0) > 1 else 0
    out += [{"key": k, "points": x} for k, name in CHANCES.items() if (x := round((after.get(name) or 0) - (before.get(name) or 0), 1))]
    return out


# Everything that can change apart from damage and the largest hits: the words for the AI, the unit, and how much one of it counts next to one percent of damage or of the
# largest hits, when points are compared. A lower cost is better. Every question takes its words from here, and a test compares it with what the page shows (static/wanted.js)
OF_LIFE = 4  # one percent of the Life for each second
FACTS_SKILL = {"projectiles": ("projectiles", "", 10), "area": ("area", "%", .2), "duration": ("duration", "%", .15), "cooldown": ("cooldown", "%", -.5),
               "cost": ("mana cost", "%", -.25), "life_cost": ("life cost", "", -1)}
FACTS_CHARACTER = {"es": ("Energy Shield", "%", 0), "ward": ("Runic Ward", "%", 0), "mana": ("Mana", "%", .15), "spirit": ("Spirit", "%", .5), "life_regen": ("Life regeneration", "%", 0),
                   "mana_regen": ("Mana regeneration", "%", .25), "move": ("movement speed", "%", 1), "evade": ("chance to evade", " points", .7), "deflect": ("chance to deflect", " points", .7),
                   "block": ("chance to block", " points", .7), "stun": ("Stun Threshold", "%", .05)}
WORTH_SKILL, WORTH_CHARACTER = ({k: x[2] for k, x in facts.items()} for facts in (FACTS_SKILL, FACTS_CHARACTER))


def worth(effect: dict, skill: str = "") -> float:
    """One number for everything that is different: damage and the largest hits count fully, the rest a little. skill: the one that matters, otherwise the average of all."""
    skills = [s for s in effect["skills"] if "hit" in s and not s["minion"]]
    skills = [s for s in skills if s["name"] == skill] or skills
    each = [total(s) + sum(s.get(k, 0) * w for k, w in WORTH_SKILL.items()) for s in skills]
    gone = sum(100 if not s["works"] else -100 for s in effect["skills"] if "works" in s)  # a skill that does not work any more
    hits = sum(d["percent"] or 0 for d in effect["defence"]) / len(HITS)
    return (sum(each) / len(each) if each else 0) + hits + sum(o["of_life"] * OF_LIFE if "of_life" in o else (o.get("percent") or o.get("points") or 0) * WORTH_CHARACTER.get(o["key"], 0) for o in effect.get("other", [])) - gone


class Asked:
    """A character with everything its numbers depend on. character["next_penalty"]: the one of the next act, for the numbers there."""

    def __init__(self, folder: Path, character: dict, gear: dict[str, str], enemy: str):
        self.folder, self.character, self.gear, self.enemy = folder, character, gear, enemy
        parts = [str(folder), version(folder), *(json.dumps(character.get(k), sort_keys=True) for k in ("sync", "then", "next_penalty")), build(character, gear, enemy)]
        self.key = hashlib.sha256("\0".join(parts).encode()).hexdigest()


@functools.cache
def _code() -> str:
    """Changes with everything here that has a say in the results. What Path of Building 2 has a say in is in the key of the character."""
    return hashlib.sha256(b"\0".join(p.read_bytes() for p in (Path(__file__), Path(poeitem.__file__), *sorted(WORKER.parent.glob("*.*"))))).hexdigest()


def _as_it_was(d: dict) -> dict:
    """JSON only knows texts as keys, but weapon sets are numbers."""
    return {k: {int(n): x for n, x in v.items()} if k in ("sets", "stats_of", "parts") else v for k, v in d.items()}


def free_memory() -> int | None:
    """In MB, None if the system does not say."""
    try:
        if sys.platform == "win32":
            class Memory(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in ("total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended"))]
            m = Memory(length=ctypes.sizeof(Memory))
            return min(m.free, m.page_free) >> 20 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
        return int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text(encoding="ascii"))[1]) >> 10
    except (OSError, AttributeError, TypeError, ValueError):
        return None


def no_memory(e: Exception) -> bool:
    """Whether this went wrong because the memory is short: the answer takes too long, or the program gets no more."""
    return (isinstance(e, Gone) or "not enough memory" in str(e)) and (free := free_memory()) is not None and free < SHORT_MB


def added(base: str, text: str) -> tuple[str, tuple[float, ...], str] | None:
    """What an item has more than this one, if it is only a modifier below it: (its lines without numbers, the numbers, the piece of text)"""
    if not base or len(text) <= len(base) or not text.startswith(base):
        return None
    lines = " / ".join(z.strip() for z in text[len(base):].split("\n") if z.strip() and not z.startswith(("{", "---")))
    return gamedata._template(lines), gamedata._numbers(lines), text[len(base):]


def _question(x):
    """The same for the part of a key that says what was asked: JSON makes lists of it."""
    return tuple(map(_question, x)) if isinstance(x, list) else x


class Calculator:
    """Answers from what is known already and calculates the rest in the background. on_change is called whenever something new is there.
    file: where the results are kept until the next start, None: nowhere."""

    def __init__(self, on_change=lambda: None, report=lambda text: None):
        self.on_change, self.report = on_change, report
        self.lock = threading.Condition()
        self.results: dict[tuple, dict] = {}
        self.jobs: dict[tuple, tuple] = {}
        self.later: set[tuple] = set()  # jobs nobody is waiting for yet
        self.here = threading.local()
        self.characters: dict[str, dict] = {}
        self.process: Process | None = None
        self.installed, self.loaded, self.thread, self.start_again = None, None, None, False
        self.file: Path | None = None
        self.used: dict[str, None] = {}  # characters, the one that was asked for last is at the end
        self.seen: dict[tuple, float] = {}  # when a page has asked for a job the last time
        self.no_say: dict[tuple, dict[str, tuple[float, ...]]] = {}  # {(character, slot, item): {modifier without its numbers: the highest ones that change no damage}}
        self.guess: dict[tuple[str, str], bool] = {}  # {(character, modifier): whether it has changed damage the last time}, only decides what is tried first
        self.read, self.unsaved, self.saved, self.forgotten = False, False, 0.0, 0

    # Questions of the app: they never wait ----------------------------------------------------------
    def character(self, a: Asked) -> dict | None:
        """{"problems": [...], "version", …} or None while it is still being checked."""
        with self.lock:
            self._use(a)
            known = self.characters.get(a.key)
            if known and time.monotonic() > known.get("again", float("inf")):
                known = self.characters.pop(a.key) and None
            if not known:
                self._want((a.key, None), (a, None, None))
        return known

    def item(self, a: Asked, slot: str, text: str, new_gear: dict | None = None) -> dict | None:
        """What the item changes, or None while it is being calculated. new_gear: everything that is worn with it, needed for weapons."""
        with self.lock:
            self._use(a)
            if (self.characters.get(a.key) or {}).get("problems"):
                return {"refused": True}
            known = self.results.get((a.key, slot, text))
            if not known:
                self._want((a.key, slot, text), (a, (slot, text), new_gear))
        return known

    def more(self, a: Asked, kind: str, what: tuple, urgent: bool = False, base: str = "") -> dict | None:
        """like: (slot, text) of an item with the same base as the worn one. nodes: passives that are allocated together, “1:2” for one that only counts in weapon set 2, or “-1” for one that is taken away, answers {"stats", "sets": {weapon set: skills}}. supports: (place of the skill, candidates), see bridge.lua.
        urgent: the player is looking at it right now. base: for “like”, the same item without the modifier it is about. It saves most of the work, the answer is the same."""
        k = (a.key, kind, what)
        with self.lock:
            self._use(a)
            if (self.characters.get(a.key) or {}).get("problems"):
                return {"refused": True}
            known = self.results.get(k)
            if not known:
                for old in [x for x in self.jobs if x[1] in MORE and x[0] != a.key]:  # for a character that has changed in the meantime
                    self._forget(old)
                self._want(k, (a, (kind, what), None, base))
                if urgent:
                    self.jobs = {k: self.jobs.pop(k), **self.jobs}
        return known

    @contextlib.contextmanager
    def ahead(self):
        """What this thread asks for in the meantime is only calculated when there is nothing else to do. As soon as somebody else asks for the same it is no longer later."""
        self.here.ahead = True
        try:
            yield
        finally:
            self.here.ahead = False

    def not_now(self) -> None:
        """Forgets what is only wanted for later and has not been calculated yet, and what no page is waiting for any more: its item can be gone."""
        with self.lock:
            for k in [k for k in self.jobs if k in self.later or not self._on_screen(k)]:
                self._forget(k)

    def _forget(self, k: tuple) -> None:
        self.jobs.pop(k, None)
        self.later.discard(k)
        self.seen.pop(k, None)

    def _on_screen(self, k: tuple) -> bool:
        """The tabs ask again and again until it is there. The loot only does so when something is new, so its items always count."""
        return k[1] not in MORE or time.monotonic() - self.seen.get(k, 0) < ON_SCREEN_S

    def _next(self) -> tuple:
        shown = next(reversed(self.used), None)  # nobody looks at the numbers of the others, but somebody can still wait for them
        return min(self.jobs, key=lambda x: (x[0] != shown, self._rank(x)))

    def _rank(self, k: tuple) -> int:
        """What comes first: the character, items, the rest, what no page is waiting for any more, and then the same for later."""
        return 0 if k[1] is None else (4 if k in self.later else 1) + (k[1] in MORE) + (k not in self.later and not self._on_screen(k))

    def full(self, a: Asked) -> bool:
        """Whether more results of this character would push out its first ones."""
        with self.lock:
            return sum(k[0] == a.key for d in (self.results, self.jobs) for k in list(d)) > KNOWN_RESULTS * .75

    def waiting(self) -> int:
        """How many calculations are still to be done."""
        with self.lock:
            return len(self.jobs)

    def wait(self, seconds: float) -> None:
        """Until there is a new result, for whoever cannot come back later."""
        with self.lock:
            self.lock.wait(seconds)

    def _want(self, k: tuple, job: tuple) -> None:
        if getattr(self.here, "ahead", False):
            if k not in self.jobs:
                self.later.add(k)
        else:
            self.later.discard(k)
            self.seen[k] = time.monotonic()
        self.jobs.setdefault(k, job)
        if not self.thread or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._work, daemon=True)
            self.thread.start()
        self.lock.notify_all()

    def _use(self, a: Asked) -> None:
        if not self.read:
            self.read = True
            self._open()
        self.used.pop(a.key, None)
        self.used[a.key] = None

    def stop(self) -> None:
        """Ends the process and forgets everything, the file as well."""
        with self.lock:
            if self.file:
                with contextlib.suppress(OSError):
                    self.file.unlink(missing_ok=True)
            self.unsaved, self.forgotten = False, self.forgotten + 1
            self.used.clear()
            for x in (self.jobs, self.later, self.seen, self.no_say, self.guess):
                x.clear()
            self.results.clear()
            self.characters.clear()
            self.start_again = True
            if self.process and (p := self.process.process):
                p.kill()  # ends a calculation that is running, the thread closes the rest

    # Until the next start -----------------------------------------------------------------------------
    def _open(self) -> None:
        """Whatever cannot be read is calculated again."""
        if not self.file or not self.file.is_file():
            return
        try:
            d = json.loads(gzip.decompress(self.file.read_bytes()))
            if d["code"] != _code():
                return
            characters, results = {}, {}
            for key, x in d["characters"].items():
                characters[key] = _as_it_was(x["character"])
                results |= {(key, kind, _question(what)): _as_it_was(r) for kind, what, r in x["results"]}
        except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError, AttributeError):
            return
        self.characters, self.results = characters | self.characters, results | self.results
        self.used = dict.fromkeys(characters) | self.used

    def _save(self) -> None:
        """Without what went wrong: that is tried again after the next start."""
        with self.lock:
            keys = [k for k in self.used if (self.characters.get(k) or {"problems": True})["problems"] == []][-KEPT_CHARACTERS:]
            known, results, forgotten, self.unsaved, self.saved = {k: self.characters[k] for k in keys}, {k: [] for k in keys}, self.forgotten, False, time.monotonic()
            for (key, kind, what), r in self.results.items():
                if key in results and not r.get("problems"):
                    results[key].append((kind, what, r))
        new = self.file.with_name(self.file.name + ".new")
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            # one after the other: the page never has to wait for all of it, and there is never one text with thousands of results in memory
            with gzip.open(new, "wt", 1, encoding="utf-8") as f:
                f.write(f'{{"code": {json.dumps(_code())}, "characters": {{')
                for n, k in enumerate(keys):
                    f.write(f'{", " if n else ""}{json.dumps(k)}: {{"character": {json.dumps(known[k], ensure_ascii=False)}, "results": [')
                    for m, r in enumerate(results[k]):
                        f.write((", " if m else "") + json.dumps(r, ensure_ascii=False))
                    f.write("]}")
                f.write("}}")
            with self.lock:
                if forgotten == self.forgotten:
                    os.replace(new, self.file)
                else:  # it was switched off in the meantime
                    new.unlink()
        except OSError as e:  # the next start calculates it again
            self.report(f"Path of Building 2: {type(e).__name__}: {e}")

    # The background ---------------------------------------------------------------------------------
    def _work(self) -> None:
        while True:
            with self.lock:
                quiet = not self.jobs and not self.lock.wait(SAVE_S if self.unsaved else IDLE_S) and not self.jobs
                save = self.unsaved and (quiet or time.monotonic() - self.saved > SAVE_BUSY_S)
            if save:
                self._save()
                continue
            with self.lock:
                if quiet and not self.jobs:
                    self.thread = None
                    if self.process:
                        self.process.stop()
                    self.process, self.loaded = None, None
                    return
                if not self.jobs:
                    continue
                k = self._next()
                job, again, self.start_again, forgotten = self.jobs[k], self.start_again, False, self.forgotten
            if again and self.process:
                self.process.stop()
                self.process, self.loaded = None, None
            try:
                result = self._calculate(*job, forgotten=forgotten)
                if self._replaced(k, forgotten):
                    continue
            except Exception as e:  # noqa: BLE001 - whatever it is, the page must not wait forever
                self.loaded = None
                if self._replaced(k, forgotten):  # half of the files are from the new one, so an error says nothing
                    continue
                if forgotten != self.forgotten:  # stop() has ended it. The same question can be there again, it gets a new process
                    continue
                short = no_memory(e)
                self.report(NO_MEMORY if short else f"Path of Building 2: {type(e).__name__}: {e}")
                result = {"problems": ["Path of Building 2 could not calculate this."], "detail": str(e)[:200]}
                if short:  # nothing else would work either
                    result = {"problems": [NO_MEMORY], "again": time.monotonic() + TRY_AGAIN_S}
                    if self.process:
                        self.process.stop()
                elif k[0] not in self.characters:  # not even the character: it could not be started
                    result = {"problems": ["Path of Building 2 does not start here. Open it once and check whether it works. The app tries again by itself."], "detail": str(e)[:200],
                              "again": time.monotonic() + TRY_AGAIN_S}
            with self.lock:
                if forgotten != self.forgotten:  # the same for an answer that was there just before stop()
                    continue
                self.later.discard(k)
                self.seen.pop(k, None)
                if self.jobs.pop(k, None) is not None:  # otherwise it was switched off in the meantime
                    if result and "again" in result:  # everything else for this character would fail as well
                        self.jobs = {x: other for x, other in self.jobs.items() if x[0] != k[0]}
                        self.later &= self.jobs.keys()
                        self.seen = {x: t for x, t in self.seen.items() if x in self.jobs}
                        self.characters[k[0]] = result
                    elif k[1] is None:
                        self.characters[k[0]] = result
                    elif result is not None:
                        self.results[k] = result
                    if self.file and not self.unsaved:
                        self.unsaved, self.saved = True, time.monotonic()
                    self._make_room(k[0])
                self.lock.notify_all()
            if k[1] not in MORE or result and "again" in result:
                self.on_change()

    def _replaced(self, k: tuple, forgotten: int) -> bool:
        """Has Path of Building 2 been updated since its process has started? Then “before” can come from the old one and “after” from the new one. All numbers of this
        character go, and the pages ask again."""
        if not self.installed or self.installed[1] == edition(self.installed[0]):
            return False
        if self.process:
            self.process.stop()
        self.process, self.loaded, self.installed = None, None, None
        with self.lock:
            if forgotten == self.forgotten:
                for d in (self.jobs, self.results):
                    for x in [x for x in d if x[0] == k[0]]:
                        d.pop(x)
                        self.later.discard(x)
                        self.seen.pop(x, None)
                self.characters.pop(k[0], None)
                self.unsaved = bool(self.file)
            self.lock.notify_all()
        self.on_change()
        return True

    def _make_room(self, key: str) -> None:
        """Characters nobody has asked for in a long time go first, then the first results of this one."""
        while len(self.results) > KNOWN_RESULTS:
            old = next((k for k in (*dict.fromkeys(k[0] for k in self.results if k[0] not in self.used), *self.used) if k != key and any(x[0] == k for x in self.results)), None)
            if old:
                self.results = {k: r for k, r in self.results.items() if k[0] != old}
            else:
                self.results.pop(next(iter(self.results)))
        self.no_say = {k: x for k, x in self.no_say.items() if k[0] == key}
        self.guess = {k: x for k, x in self.guess.items() if k[0] == key}
        while len(self.characters) > KNOWN_RESULTS:
            self.characters.pop(next(iter(self.characters)))

    def _load(self, folder: Path, xml: str) -> dict:
        """Loads a character unless it is there already. Its answer, with the skills in every weapon set, is kept."""
        installed = (folder, edition(folder))
        if not self.process or self.installed != installed:  # after an update the process would go on calculating with the old one
            if self.process:
                self.process.stop()
            self.process, self.loaded, self.installed = Process(folder), None, installed
        if self.loaded and self.loaded[0] == xml and self.process.alive():
            return self.loaded[1]
        self.loaded = None
        answer = self.process.ask("load", xml)
        if answer.get("items") == []:  # who wears nothing: an empty table of Lua arrives as a list
            answer["items"] = {}
        self.loaded = (xml, answer)
        return answer

    def _calculate(self, asked: Asked, what: tuple | None, new_gear: dict | None, base: str = "", forgotten: int | None = None) -> dict | None:
        folder, c, gear, enemy = asked.folder, asked.character, asked.gear, asked.enemy
        known = self.characters.get(asked.key)
        if not known:
            known = self._check(folder, c, gear, enemy)
            with self.lock:
                if forgotten in (None, self.forgotten):
                    self.characters[asked.key] = known
        if what is None or known["problems"]:
            return known if what is None else {"refused": True}
        if what[0] in MORE:
            self._load(folder, build(c, gear, enemy))
            return {"nodes": lambda x: self._nodes(asked, known, x), "supports": lambda x: self._supports(known, *x), "like": lambda x: self._like(asked.key, known, *x, base)}[what[0]](what[1])
        slot, text = what
        sets, number, against = known["sets"], next((n for n, pair in poeitem.WEAPON_SETS.items() if slot in pair), None), None
        if number:  # another weapon can also change the offhand and the set, so it is loaded like a character of its own
            answer = self._load(folder, build(c, new_gear or {**gear, slot: text}, enemy))
            item = answer["items"].get(SLOTS[slot])
            after = {number: self.process.ask("skills", number)["skills"]}
            before = {number: sets.get(number) or known["empty"]}
            stats = (known["stats"], answer["stats"]) if number == 1 else ({}, {})
            if number == 1 and 1 not in sets:  # empty so far. The page shows the numbers of another set, and nobody fights with bare hands
                against = next(iter(sets))
                before, stats = {1: sets[against]}, (stats_of(known), answer["stats"])
            elif number == next(iter(sets)) != 1:  # the first set is empty, so Life and defences are those of this one
                stats = stats_of(known), self.process.ask("nodes", number, "")["stats"]
            skills = skill_changes(before, after, number)
        else:
            worn = self._load(folder, build(c, gear, enemy))["items"].get(SLOTS[slot]) or {}
            answers = self._with_item(known, slot, text)
            item, after = next(iter(answers.values()))["item"], next(iter(answers.values()))["stats"]
            if item.get("grants") or worn.get("grants"):  # a skill comes or goes with it
                after, first = self._load(folder, build(c, {**gear, slot: text}, enemy))["stats"], next(iter(sets))
                after = after if first == 1 else self.process.ask("nodes", first, "")["stats"]
                answers = {n: self.process.ask("skills", n) for n in sets}
            stats, skills = (stats_of(known), after), skill_changes(sets, {n: a["skills"] for n, a in answers.items()})
        if bad := item_problems(text, item):
            return {"unknown": bad}
        return {"skills": skills, "defence": defence_changes(*stats), "not_counted": not_counted(text, item), **({"against": against} if against else {})}

    def _nodes(self, asked: Asked, known: dict, ids: tuple[str, ...]) -> dict:
        """ids: “123”, “-123” to take it away, “123:2” if it only counts in weapon set 2. An aura of set 2 with it is there in the other sets as well, and one of set 1 does not get it."""
        c = asked.character
        answers = {n: self.process.ask("nodes", n, ",".join(ids)) if ids else {"stats": known["stats_of"].get(n, known["stats"]), "skills": known["sets"][n]} for n in known["sets"]}
        stats, each = next(iter(answers.values()))["stats"], {n: a["stats"] for n, a in answers.items()}
        if any(a.get("grants") for a in answers.values()):  # a skill comes or goes with them
            nodes = {k: s for k, s in c["tree"]["nodes"].items() if f"-{k}" not in ids} | {k: f"set{n}" if n else "main" for k, _, n in (x.partition(":") for x in ids) if not k.startswith("-")}
            c = {**c, "tree": {**c["tree"], "nodes": nodes}}
            loaded = self._load(asked.folder, build(c, asked.gear, asked.enemy))
            if not missing_parts(c, loaded):  # it does not take passives without a connection
                stats, answers = loaded["stats"], {n: self.process.ask("skills", n) for n in known["sets"]}
                each = {n: self.process.ask("nodes", n, "")["stats"] for n in known["sets"]}
        return {"stats": stats, "stats_of": each, "sets": {n: a["skills"] for n, a in answers.items()}}

    def _with_item(self, known: dict, slot: str, text: str, damage: bool = True, stats: bool = True) -> dict[int, dict]:
        """{weapon set: {"stats", "skills", "item"}} with another item in this slot, as far as anybody compares it: a new weapon in its own set, everything else for every skill
        in the first set it works in, see skill_changes(), and Life and defences in the first one. The rest is as it was. damage, stats: False if that is known already."""
        sets, number = known["sets"], next((n for n, pair in poeitem.WEAPON_SETS.items() if slot in pair), None)
        if number in sets:
            parts = {number: list(range(len(sets[number])))}
        elif number:  # nothing is worn in this set yet
            parts = {n: list(range(len(x))) for n, x in sets.items() if number == 1}
        else:
            parts = {n: [] for n in sets}
            for i in range(len(next(iter(sets.values()), []))):
                parts[next((n for n in sets if not sets[n][i]["off"]), next(iter(sets)))].append(i)
            parts = {n: x for n, x in parts.items() if x and damage or n == next(iter(sets))}
        out = {}
        for n, which in parts.items():
            which = which if damage else []
            some = "all" if len(which) == len(sets[n]) else ",".join(str(i + 1) for i in which)
            a = self.process.ask("item", n, SLOTS[slot], text, *(() if stats and some == "all" else (some,) if stats else (some, "bare")))
            out[n] = {**a, "skills": [s if i in which else was for i, (s, was) in enumerate(zip(a["skills"], sets[n]))]}
            if any(s["off"] != was["off"] for s, was in zip(out[n]["skills"], sets[n])) and len(sets) > 1 and not number:  # the item decides whether a skill works, so another set can be the first one now
                return {k: self.process.ask("item", k, SLOTS[slot], text) for k in sets}
        return out

    def _like(self, key: str, known: dict, slot: str, text: str, base: str = "") -> dict:
        """The character with an item of the same base in this slot, so nothing else is taken off. {"stats", "stats_of", "sets", "unknown": lines that are not understood}"""
        plain = self._no_say(key, known, slot, text, base)
        if there := self.results.get((key, "like", (slot, text))):  # it was the one that was tried
            return there
        answers = self._with_item(known, slot, text, damage=plain is None)
        first = next(iter(answers.values()))
        out = {"stats": first["stats"], "stats_of": {**(known.get("stats_of") or {}), **{n: a["stats"] for n, a in answers.items()}}, "sets": plain or {**known["sets"], **{n: a["skills"] for n, a in answers.items()}},
               "unknown": item_problems(text, first["item"]) or lost_runes(text, first["item"])}
        if plain is None and (new := added(base, text)):
            self._learn(key, slot, base, [new], out["sets"] == self._known_like(key, known, slot, base)["sets"])
        return out

    def _known_like(self, key: str, known: dict, slot: str, text: str) -> dict:
        """The answer for this item, calculated if nobody has asked for it yet."""
        k = (key, "like", (slot, text))
        if not self.results.get(k):
            answer = self._like(key, known, slot, text)
            with self.lock:
                self.results[k] = answer
        return self.results[k]

    def _learn(self, key: str, slot: str, base: str, new: list[tuple], same: bool) -> None:
        for lines, numbers, _ in new:
            self.guess[key, lines] = not same
            if same:
                self.no_say.setdefault((key, slot, base), {})[lines] = numbers

    def _no_say(self, key: str, known: dict, slot: str, text: str, base: str) -> dict[int, list[dict]] | None:
        """The skills of the item without this modifier, if it has no say in their damage: Life or a resistance mostly do not. None if it has, or if nobody knows.

        That is not guessed: a modifier belongs here if the damage stays exactly the same with its highest values, so lower ones change nothing either.
        Many of them are tried at once. Only if the damage is another one with all of them together, they are divided until it is known which one it is."""
        if not (new := added(base, text)):
            return None
        quiet = self.no_say.setdefault((key, slot, base), {})
        fits = lambda: (most := quiet.get(new[0])) is not None and len(most) == len(new[1]) and all(a <= b for a, b in zip(new[1], most))  # noqa: E731
        if not fits() and new[0] not in quiet and self.guess.get((key, new[0])) is not True:
            highest: dict[str, tuple] = {}
            with self.lock:
                others = [k[2][1] for k, job in self.jobs.items() if k[0] == key and k[1] == "like" and k[2][0] == slot and job[-1] == base]
            for x in filter(None, (added(base, t) for t in (text, *others))):
                if x[0] not in quiet and self.guess.get((key, x[0])) is not True and (x[0] not in highest or x[1] > highest[x[0]][1]):
                    highest[x[0]] = x
            all_ = list(highest.values())
            for at in range(0, len(all_), TOGETHER):
                self._try(key, known, slot, base, all_[at:at + TOGETHER])
        return self._known_like(key, known, slot, base)["sets"] if fits() else None

    def _try(self, key: str, known: dict, slot: str, base: str, new: list[tuple]) -> None:
        before = self._known_like(key, known, slot, base)["sets"]
        with self.lock:
            if self.jobs and self._next()[1] != "like":  # the player is looking at something else in the meantime, that comes first
                return
        try:
            if len(new) == 1:  # somebody is waiting for exactly this item
                self._learn(key, slot, base, new, self._known_like(key, known, slot, base + new[0][2])["sets"] == before)
                return
            answers = self._with_item(known, slot, base + "".join(x[2] for x in new), stats=False)
            same = all(a["skills"] == before[n] for n, a in answers.items())
        except Refused:  # one of them, and the others have to get their numbers all the same
            if len(new) == 1:
                return
            same = False
        if same:
            self._learn(key, slot, base, new, True)
        else:
            for part in (new[:len(new) // 2], new[len(new) // 2:]):
                self._try(key, known, slot, base, part)

    def _supports(self, known: dict, place: int, names: tuple[str, ...]) -> dict:
        n = next((k for k, skills in known["sets"].items() if place <= len(skills) and not skills[place - 1]["off"]), next(iter(known["sets"])))
        return self.process.ask("supports", n, place, *names)

    def _check(self, folder: Path, c: dict, gear: dict, enemy: str) -> dict:
        """Whether its numbers can be believed for this character. {"problems", "version", "notes", "stats", "sets": {weapon set: skills}}"""
        answer = self._load(folder, build(c, gear, enemy))
        info, texts, problems, notes = self.process.info, worn(gear), [], []
        out = {"version": info.get("version") or version(folder), "problems": problems, "notes": notes, "stats": answer["stats"], "same_since": None}
        if info.get("gone"):
            problems.append(f"This version of Path of Building 2 is too new for the app ({', '.join(info['gone'])}).")
        for slot, text in texts.items():
            there = answer["items"].get(SLOTS[slot])
            if not there and slot in poeitem.CHARM_SLOTS[3:]:
                continue  # it always keeps the first three, and takes off the others above the slots it counts. No number changes, it only counts charms that are switched on
            if bad := item_problems(text, there):
                problems.append(f"{poeitem.SLOT_LABEL[slot]}: Path of Building 2 does not have “{'; '.join(bad[:3])}”.")
        problems += missing_parts(c, answer)
        unknown = {g["name"] for x in answer["groups"] if not x.get("source") for g in x["gems"] if not g["known"]}
        if unknown:
            notes.append(f"Path of Building 2 does not know these gems, they are not counted: {', '.join(sorted(unknown))}.")
        lines = [x for slot, text in texts.items() if not slot.startswith("charm") and (i := answer["items"].get(SLOTS[slot])) and i.get("base") for x in not_counted(text, i)]
        out |= {"gear": lines, "gems": sorted(unknown)}
        if lines:
            notes.append(f"Lines of your gear that Path of Building 2 does not count: {'; '.join(lines[:6])}")
        worn_sets = [n for n, pair in poeitem.WEAPON_SETS.items() if any(s in texts for s in pair)] or [1]
        out["sets"] = {n: self.process.ask("skills", n)["skills"] for n in worn_sets}
        off, empty = [all(x["off"] for x in one) for one in zip(*out["sets"].values())], next((n for n in range(1, (answer.get("sets") or 2) + 1) if n not in worn_sets), None)  # the third one comes with a passive
        if empty and any(off):
            skills = self.process.ask("skills", empty)["skills"]
            if any(nowhere and not x["off"] for nowhere, x in zip(off, skills)):  # a skill for empty hands. Everything else stays with the weapons
                worn_sets.append(empty)
                out["sets"][empty] = skills
        out["parts"] = {n: self.process.ask("parts", n)["parts"] for n in worn_sets}
        out["stats_of"] = {n: self.process.ask("nodes", n, "")["stats"] for n in worn_sets} if worn_sets != [1] else {}  # “stats” are those of set 1
        if (stats_of(out).get("SpiritUnreserved") or 0) < 0:
            notes.append("Your recorded skills need more Spirit than you have. Path of Building 2 counts all of them, also the ones you have switched off.")
        out["ignored"] = self.process.ask("ignored")["lines"] or {}
        if lines := list(dict.fromkeys(x for k in c["tree"]["nodes"] for x in out["ignored"].get(k, []))):
            notes.append(f"Lines of your passives that Path of Building 2 does not count: {'; '.join(lines[:8])}")
        out["empty"] = [{**x, "off": True} for x in next(iter(out["sets"].values()))]
        # The panel can be older than the gear. Then the character as it was at that time is compared, see server.py
        if c["sync"]["penalty"] != c["penalty"]:
            answer = self._load(folder, build({**c, "penalty": c["sync"]["penalty"]}, gear, enemy))
        more = lambda gear, answer: sum(_rounded_apart(text, answer["items"].get(SLOTS[slot])) for slot, text in worn(gear).items())  # noqa: E731
        wrong = different(c["sync"], answer["stats"], more(gear, answer))
        if wrong and c.get("then"):
            then = self._load(folder, build(c["then"]["character"], c["then"]["gear"], enemy))
            out["same_since"], wrong = c["sync"].get("time"), different(c["sync"], then["stats"], more(c["then"]["gear"], then))
        problems += wrong
        if not problems and c.get("next_penalty") is not None:
            out["next"] = self._load(folder, build({**c, "penalty": c["next_penalty"]}, gear, enemy))["stats"]
            if worn_sets[0] != 1:
                out["next"] = self.process.ask("nodes", worn_sets[0], "")["stats"]
        return out
