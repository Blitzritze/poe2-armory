"""All quests of the game with their rewards, from the quest page of poe2db.tw (CC BY-NC-SA 3.0, game content © GGG).

The page is loaded once and kept on this PC, for a game in another language also in that language. The link of a quest is the same in both. The permanent rewards (resistances, Spirit, passive points …) are in templates/quests.json, see campaign.py.
"""
from __future__ import annotations

import re
import threading
import urllib.error
from datetime import datetime, timedelta

import game_language
import gamedata
import translation
import trouble

PAGE = "Quest"
DAYS = 14       # a patch can add quests
FORMAT = 3      # of the stored list. A new number loads it again, the old one stays in use until then
ENDGAME = 7     # the act of everything behind the campaign. The page says “Map” there instead of a number, or “Act 7”
KINDS = {"Normal": "main", "Important": "main", "Optional": "side"}  # the others are no quests of the log
PICTURES = "rewardbook|rewardspiritdraught|rewardcraftingbench"  # a card names these only with a picture. The others show what kind of thing the reward is
AGAIN = timedelta(hours=6)  # after an attempt that did not work, like the game data
_LOCK = threading.Lock()
_RENEWING: set[str] = set()
_FAILED: dict[str, dict] = {}  # {language: {"time", "error"}} of the last attempt


def _section(page: str, next_one: bool = False) -> str:
    """The table with the rewards, or the part behind it with the quests: its name is different in every language."""
    panes = re.split(r'(?=id="[^"]*" class="tab-pane)', page)
    i = next((n for n, p in enumerate(panes) if p.startswith('id="QuestRewards"')), None)
    return "" if i is None or i + next_one >= len(panes) else panes[i + next_one]


def _items(cell: str) -> list[str]:
    """“Uncut Skill Gem Level 5(iLv15), Ruby Charm (iLv11)” → the names without the level of the item. Names can contain commas,
    so only a comma before the next link or number separates two of them."""
    cell = re.sub(r'<img[^>]*data-bs-title="(.*?)(?:&lt;|<|")[^>]*>', r"\1<br>", cell)  # a workbench is only a picture with an explanation
    return [z for x in re.split(r"<br\s*/?>|\s*[,、，]\s*(?=<a |\d)", cell) if (z := re.sub(r"\s*\(iLv\d+\)", "", gamedata.plain(x)).strip())]


def _address(part: str) -> str:
    """The link to the page of a quest. It is the same in every language."""
    m = re.search(r'<a class="Quest"[^>]*href="([^"]+)"', part)
    return m[1] if m else ""


def _cards(page: str) -> list[dict]:
    out = []
    for s in _section(page, True).split('<div class="col">')[1:]:
        names = [x for x in (gamedata.plain(z) for z in re.findall(r'<a class="Quest"[^>]*>(.*?)</a>', s, re.S)) if x]
        properties = [x for x in re.findall(r'<div class="property">(.*?)</div>', s, re.S) if not re.match(r"\s*Id\s*[:：]", x)]  # “Id: RitualGroupLeague7”, on the page since December 2026
        text = " ".join(gamedata.plain(z) for z in re.findall(r'<div class="implicitMod">(.*?)</div>', s, re.S)).strip(" /")  # some start with a new line
        reward = next((re.sub(r"^[^:：<]*[:：]", "", z) for z in properties[2:]), "")
        pictures = re.findall(rf'<img[^>]*alt="(?:{PICTURES})"[^>]*>', "".join(properties[3:]))
        act = gamedata.plain(properties[1]) if len(properties) > 1 else ""
        out.append({"address": _address(s), "name": names[-1] if names else "", "kind": gamedata.plain(properties[0]) if properties else "",
                    "act": int(m[1]) if (m := re.search(r"(\d+)", act)) else ENDGAME if act else 0, "map": bool(act) and not m,
                    "text": "" if "{0}" in text else text, "rewards": _items(reward), "pictures": _items("".join(pictures))})
    return out


def _rows(page: str) -> list[dict]:
    """The table with the rewards. Unlike the cards it names everything you can choose from."""
    out = []
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", _section(page), re.S):
        z = re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)
        if len(z) == 2:
            m = re.search(r"(\d+)\D*$", gamedata.plain(z[0]))
            out.append({"address": _address(z[0]), "act": int(m[1]) if m else 0, "rewards": _items(z[1])})
    return out


def _pairs(english: list[dict], local: list[dict]) -> list[tuple[dict, dict]]:
    """Every entry with its translation. A page can lack some, and some quests are listed twice."""
    waiting: dict = {}
    for x in local:
        waiting.setdefault((x["address"], x["act"]), []).append(x)
    return [(x, w.pop(0) if (w := waiting.get((x["address"], x["act"]))) else x) for x in english]


def _same(english: list[str], local: list[str]) -> list[list[str]]:
    return [[a, b] for a, b in zip(english, local if len(local) == len(english) else english)]


def read(english: str, local: str | None = None) -> list[dict]:
    """[{"id", "act", "kind", "name", "text", "rewards": [[what you get or can choose from], …]}], names as in the game."""
    cards, rows = _cards(english), _rows(english)
    if len(cards) < 60 or len(rows) < 25:
        raise ValueError("The quest list has a different structure now")
    table = _pairs(rows, _rows(local) if local else rows)
    gold = re.search(r'/rewardgold[^>]*data-bs-title="([^"&]+)', local or "")  # “100 Gold” stands there in English
    out: dict[str, dict] = {}
    for c, own in _pairs(cards, _cards(local) if local else cards):
        kind = KINDS.get(c["kind"])
        if not kind or not c["act"] or not c["name"] or "[DNT]" in c["name"] or c["map"] and not c["rewards"] + c["pictures"]:
            continue  # on a map a lot counts as a quest, “Powerful Foe” for example
        rewards, mine = [], _same(c["rewards"], own["rewards"])
        pictures = [x for x in _same(c["pictures"], own["pictures"]) if x[0] not in c["rewards"]]
        if gold:
            mine = [[a, b.replace("Gold", gold[1]) if re.fullmatch(r"[\d,.]+ Gold", b) else b] for a, b in mine]
        n = next((i for i, (x, _) in enumerate(table) if (x["address"], x["act"]) == (c["address"], c["act"])), None) if mine else None
        if n is None:
            rewards = [[x] for x in mine + pictures]
        else:
            x, y = table.pop(n)
            amounts = {re.sub(r" x\d+$", "", a): [a, b] for a, b in mine if re.search(r" x\d+$", a)}  # “Verisium x30”, in the table only “Verisium”
            for pair in (amounts.get(z[0], z) for z in _same(x["rewards"], y["rewards"])):
                # The card names what everybody gets and the first of several to choose from. The others follow it in the table
                if pair[0] in c["rewards"] or not rewards:
                    rewards.append([pair])
                elif pair not in rewards[-1]:
                    rewards[-1].append(pair)
            there = {a for group in rewards for a, _ in group}
            rewards = [[x] for x in mine if x[0] not in there and re.match(r"[\d,.]+ |.*Unlock$", x[0])] + [[x] for x in pictures] + rewards  # gold, points, workbenches
        key = re.sub(r"[^a-z0-9]+", "-", c["name"].lower()).strip("-") + f"-{c['act']}"
        if old := out.get(key):  # listed twice, once without a reward
            old["rewards"] += [x for x in rewards if x not in old["rewards"]]
            old["text"] = old["text"] or own["text"]
        else:
            out[key] = {"id": key, "act": c["act"], "kind": kind, "english": c["name"], "name": own["name"] or c["name"], "text": own["text"], "rewards": rewards}
    return sorted(out.values(), key=lambda q: q["act"])  # stable: the order of the page within an act


def _get(code: str, source) -> dict:
    english = source(f"{game_language.DB_URL}us/{PAGE}")
    local = source(f"{game_language.DB_URL}{game_language.LANGUAGES[code]['db']}/{PAGE}") if code in game_language.LANGUAGES else None
    return {"format": FORMAT, "time": datetime.now().strftime(gamedata.TIME_FORMAT), "quests": read(english, local)}


def _renew(code: str, source) -> None:
    new = None
    try:
        new = _get(code, source)
        error = ""
    except Exception as e:  # noqa: BLE001 - the stored list stays in use, and the page says so
        translation.problem(e, "Quests")
        error = trouble.text(e, "poe2db.tw")
    with _LOCK:
        try:
            if new:
                gamedata._write(f"quests-{code}.json", new)
        except OSError as e:
            error = trouble.text(e)
        _FAILED.pop(code, None)
        if error:
            _FAILED[code] = {"time": datetime.now().strftime(gamedata.TIME_FORMAT), "error": error}
        _RENEWING.discard(code)


def load(code: str, offline: bool = False, source=game_language._fetch) -> dict:
    """{"quests", "time": when they were loaded, "renewing", "failed": {"time", "error"} or None}. code: language of the game.
    Only the first time somebody has to wait for it. Later the stored list is there at once, and an old one is loaded again in the background."""
    with _LOCK:
        d = gamedata._read(f"quests-{code}.json", {})
        old = d.get("format") != FORMAT or (datetime.now() - datetime.strptime(d["time"], gamedata.TIME_FORMAT)).days >= DAYS
        if old and not offline and not d.get("quests"):
            try:
                d = _get(code, source)
            except (OSError, ValueError, urllib.error.URLError):
                return {"quests": [], "time": None, "renewing": False, "failed": None}
            gamedata._write(f"quests-{code}.json", d)
        elif old and not offline and code not in _RENEWING:
            last = _FAILED.get(code)
            if not last or datetime.now() - datetime.strptime(last["time"], gamedata.TIME_FORMAT) >= AGAIN:
                _RENEWING.add(code)
                threading.Thread(target=_renew, args=(code, source), daemon=True).start()
        return {"quests": d.get("quests", []), "time": d.get("time"), "renewing": code in _RENEWING, "failed": _FAILED.get(code)}


def ticked(done: list[str], quests: list[dict]) -> list[str]:
    """What you have ticked off, with the ids of this list. For a while the act was read wrongly, so “tidal-omens-7” was stored for a quest of Act 4."""
    names: dict[str, list[str]] = {}
    for q in quests:
        names.setdefault(re.sub(r"-\d+$", "", q["id"]), []).append(q["id"])
    known = {q["id"] for q in quests}
    return list(dict.fromkeys(own[0] if x not in known and len(own := names.get(re.sub(r"-\d+$", "", x), ())) == 1 else x for x in done))


def recommended(quest: dict, guide: str) -> dict:
    """Marks the items the guide names, if it names only some of those you can choose from."""
    rewards = []
    for group in quest["rewards"]:
        named = [a for a, _ in group if len(group) > 1 and re.search(rf"\b{re.escape(a)}\b", guide, re.I)]
        rewards.append([{"english": a, "name": b, "guide": len(named) < len(group) and a in named} for a, b in group])
    return {**quest, "rewards": rewards}
