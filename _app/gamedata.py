"""Game data from poe2db.tw: mod tiers, essences, runes. Stored locally, checked regularly.

Source: poe2db.tw (content CC BY-NC-SA 3.0, game content © Grinding Gear Games). The data is not shipped with the app,
every installation loads it itself. Pages are requested one by one with a pause, at most once a day.
The game is always right: every copied item text names tier and value range and so checks the data.
"""
from __future__ import annotations

import gzip
import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

DIR = Path(__file__).resolve().parent / "game-data"
BASE_URL = "https://poe2db.tw/us/"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)", "Accept-Encoding": "gzip"}
PAUSE_S = 0.5          # between two pages
INDEX_PAGE = "Modifiers"  # this page lists all pages with mods
FORMAT = 1             # raise this when the structure of the stored data changes
ARMOUR = {"Gloves", "Boots", "Helmets", "Body Armours"}
BASE_PAGES = ("Gloves", "Boots", "Helmets", "Body_Armours")  # for the other types the bases are on the page with the mods
BASES_COMPARED = ARMOUR | {"Targes", "Bucklers", "Tower Shields", "Crest Shields", "Foci"}
SUPPORTS_DAYS = 7
# Desecration (poe2db and wiki): kind of bone per item type, Gnawed only up to this item level, Ancient only from this mod level on
GNAWED_UP_TO, ANCIENT_FROM = 64, 40
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
_LOCK = threading.Lock()
_CACHE: dict = {"key": None, "daten": None, "index": {}}


# --- Loading and reading pages -------------------------------------------------------------------

def fetch(page: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(BASE_URL + page, headers=UA), timeout=45) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def plain(x) -> str:
    x = re.sub(r"<br\s*/?>", " / ", str(x))
    x = html.unescape(re.sub(r"<[^>]+>", "", x)).replace("—", "-").replace("–", "-")
    return re.sub(r"\s+", " ", x).strip()


def page_list(catalog: str) -> list[str]:
    return sorted(set(re.findall(r'href="/us/([^"#]+)#ModifiersCalc"', catalog)))


def read_page(text: str) -> dict:
    """Mods of a page, compact: [name, 1 prefix/2 suffix, required item level, groups, text]."""
    m = re.search(r"new ModsView\((\{.*?\})\);", text, re.S)
    if not m:
        raise ValueError("keine Mod-Daten auf der Seite")
    j = json.loads(m.group(1))

    def entries(*kinds: str) -> list:
        out = []
        for a in kinds:
            for x in j.get(a) or []:
                e = [plain(x["Name"]), int(x["ModGenerationTypeID"]), int(x["Level"]), list(x["ModFamilyList"]), plain(x["str"])]
                if e not in out:
                    out.append(e)
        return out

    d = {"normal": entries("normal"), "essenz": entries("essence"), "perfekt": entries("perfect_essence"),
         "desecrated": entries("desecrated"), "korrupt": entries("corrupted")}
    d["sockel"] = [[plain(x["Name"]), plain(x["str"])] for x in j.get("socketable") or []]
    if not d["normal"]:
        raise ValueError("keine normalen Mods auf der Seite")
    return d


def read_bases(text: str, page: str) -> list:
    """Bases of an item type: [name, level, requirements, values, implicits]. Runeforged variants do not count."""
    i = text.find(f'id="{page.replace("_", "")}Item"')
    if i < 0:
        return []
    j = text.find('class="tab-pane', i + 40)
    out = []
    for s in text[i:j if j > 0 else len(text)].split('<div class="col">')[1:]:
        n = re.search(r'<a class="whiteitem[^"]*"[^>]*>([^<]+)</a>', s)
        if not n or n.group(1).startswith(("Runeforged ", "Runemastered ")):
            continue
        r = re.search(r'<div class="requirements">(.*?)</div>', s, re.S)
        r = plain(r.group(1)) if r else ""
        lv = re.search(r"Level (\d+)", r)
        values = [plain(p).split(":", 1) for p in re.findall(r'<div class="property">(.*?)</div>', s, re.S) if ":" in plain(p)]
        out.append([html.unescape(n.group(1)), int(lv.group(1)) if lv else 1,
                    sorted(a.lower() for a in re.findall(r"\d+ (Str|Dex|Int)\b", r)), {k.strip(): v.strip() for k, v in values},
                    [plain(x) for x in re.findall(r'<div class="implicitMod">(.*?)</div>', s, re.S)]])
    return out


def read_supports(text: str) -> list:
    """“Recommended Support Gems” of a skill page: [[tier, [names]], …]."""
    i = text.find("Recommended Support Gems")
    if i < 0:
        return []
    return [[int(plain(a)), [plain(x) for x in re.findall(r"<a [^>]*>(.*?)</a>", b, re.S) if plain(x)]]
            for a, b in re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td></tr>", text[i:text.find("</table>", i)], re.S)]


# --- Storage ------------------------------------------------------------------------------------

def _read(name: str, default):
    try:
        return json.loads((DIR / name).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(name: str, content) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / (name + ".new")
    tmp.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(DIR / name)  # never a file that is only half written


def data() -> dict:
    """{"stand", "patch", "seiten": {page: …}}; empty as long as nothing is loaded."""
    try:
        st = (DIR / "mods.json").stat()
        key = (st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        key = None
    if _CACHE["key"] != key or _CACHE["daten"] is None:
        d = _read("mods.json", {}) if key else {}
        _CACHE.update(key=key, daten=d if d.get("format") == FORMAT else {}, index={})
    return _CACHE["daten"]


# --- Item ↔ data --------------------------------------------------------------------------------

def page_for(item: dict) -> str | None:
    """Which page applies to this item. The mods of armour depend on Str/Dex/Int of the base."""
    cl = item.get("klasse", "")
    if cl == "Jewels":
        header = f"{item.get('name', '')} {item.get('basis', '')}"
        j = next((x for x in ("Ruby", "Emerald", "Sapphire", "Diamond") if x in header), None)
        return j and ("Time-Lost_" if "Time-Lost" in header else "") + j
    page = cl.replace(" ", "_")
    if cl in ARMOUR:
        reqs = [a for a in ("str", "dex", "int") if (item.get("anforderungen") or {}).get(a)]
        if not reqs:  # low bases do not require an attribute yet: use the type of defence instead
            names = " ".join(l for l, _ in item.get("eigenschaften", []))
            reqs = [a for a, word in (("str", "Armour"), ("dex", "Evasion"), ("int", "Energy Shield")) if word in names]
        if not reqs:
            return None
        page += "_" + "_".join(reqs)
    return page if page in (data().get("seiten") or {}) else None


_RANGE = re.compile(r"-?\d+(?:\.\d+)?\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _numbers(text: str) -> tuple:
    return tuple(sorted(float(x) for x in _NUMBER.findall(text)))


def _template(text: str) -> str:
    return re.sub(r"[+-]?\(?\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?\))?", "#", text)


def _mod_text(mod: dict) -> str:
    z = " / ".join(x.strip() for x in mod["zeilen"] if not x.strip().startswith("("))
    return _RANGE.sub(r"(\1-\2)", z.replace("—", "-")).replace(" - Unscalable Value", "").strip()


def _index(page: str) -> dict:
    data()
    ix = _CACHE["index"].get(page)
    if ix is None:
        ix = {"name": {}, "reihe": {}}
        for e in _CACHE["daten"]["seiten"][page]["normal"]:
            ix["name"].setdefault((e[1], e[0]), []).append(e)
            ix["reihe"].setdefault((e[1], tuple(e[3]), _template(e[4])), []).append(e)
        for r in ix["reihe"].values():
            r.sort(key=lambda e: -e[2])
        _CACHE["index"][page] = ix
    return ix


def mod_info(item: dict, mod: dict, page: str) -> dict | None:
    """Classification of a mod: tier, number of tiers, best tier for this item level. None if it does not match."""
    if mod["art"] not in ("prefix", "suffix") or not mod.get("name"):
        return None
    ix, g = _index(page), 1 if mod["art"] == "prefix" else 2
    candidates = ix["name"].get((g, mod["name"]), [])
    if not candidates:
        return None
    text = _mod_text(mod)
    hit = [e for e in candidates if _numbers(e[4]) == _numbers(text)]
    e = (hit or candidates)[0]
    order = ix["reihe"][(g, tuple(e[3]), _template(e[4]))]
    tiers = sorted({x[2] for x in order}, reverse=True)  # the same tier can appear several times
    tier = tiers.index(e[2]) + 1
    info = {"stufe": tier, "von": len(tiers), "gruppen": e[3], "passt": bool(hit) and mod.get("tier") in (None, tier)}
    if not info["passt"]:
        info["daten"], info["spiel"] = e[4], text
    il = item.get("ilvl")
    if il:
        possible = [i for i, l in enumerate(tiers) if l <= il]
        if possible:
            b = min(possible[0] + 1, tier)
            info["beste"] = b
            info["beste_text"] = next(x[4] for x in order if x[2] == tiers[b - 1])
            if b > 1:
                info["naechste_ab"] = tiers[b - 2]  # the tier above would need this item level
    return info


def open_affixes(item: dict) -> dict | None:
    """Open prefixes and suffixes (only for identified magic and rare items with names of mods)."""
    limit = {"Magic": 1, "Rare": 2 if item.get("klasse") == "Jewels" else 3}.get(item.get("seltenheit"))
    if not limit or "Unidentified" in item.get("flags", []) or not any(m.get("name") for m in item["mods"]):
        return None
    p, s = (sum(1 for m in item["mods"] if m["art"] == a) for a in ("prefix", "suffix"))
    return {"prefix": max(0, limit - p), "suffix": max(0, limit - s)}


def enrich(item: dict | None) -> dict | None:
    """Adds the classification to every mod (mod["info"]) and the open affixes to the item."""
    if not item or item.get("seltenheit") not in ("Magic", "Rare"):
        return item
    item["plaetze"] = open_affixes(item)
    page = page_for(item)
    if page:
        for m in item["mods"]:
            m["info"] = mod_info(item, m, page)
    return item


def _b(text: str) -> str:
    return re.sub(r"(\d)-(\d)", r"\1–\2", text)


def tiers_text(item: dict | None) -> str:
    """Mod tiers for the AI. Empty if there is no data."""
    if not item or not page_for(item):
        return ""
    enrich(item)
    z = []
    for m in item["mods"]:
        i = m.get("info")
        if not i or not i["passt"]:
            continue
        t = f"  {'P' if m['art'] == 'prefix' else 'S'} {_mod_text(m)}: T{i['stufe']}/{i['von']}"
        if i.get("beste") == i["stufe"]:
            t += ", Maximum" + (f" (T{i['stufe'] - 1} ab Item-Level {i['naechste_ab']})" if i.get("naechste_ab") else "")
        elif i.get("beste"):
            t += f", möglich bis T{i['beste']}: {i['beste_text']}"
        z.append(t)
    p = item.get("plaetze")
    if p:
        z.append(f"  Frei: {p['prefix']} Präfix, {p['suffix']} Suffix")
    return "\n".join([f"Mod-Stufen (Daten der App; T1 = beste, T5/9 = Stufe 5 von 9, Maximum = mehr geht bei Item-Level {item.get('ilvl')} nicht):"] + z) if z else ""


def conflicts(item: dict | None) -> list[dict]:
    """Mods where the item text from the game does not match the data."""
    page = page_for(item) if item and item.get("seltenheit") in ("Magic", "Rare") else None
    if not page:
        return []
    out = []
    for m in item["mods"]:
        if m.get("tier") and not m["flags"]:
            i = mod_info(item, m, page)
            if i is None or not i["passt"]:
                out.append({"seite": page, "mod": m["name"], "spiel": f"T{m['tier']} {_mod_text(m)}",
                            "daten": f"T{i['stufe']} {i['daten']}" if i else "unbekannt"})
    return out


def sample(items: list[dict], pages: dict | None = None) -> tuple[int, int]:
    """(matching, checked) mods of your own items, optionally against data that has not been adopted yet."""
    if pages is not None:
        old = dict(_CACHE)
        data()
        _CACHE.update(daten={"seiten": pages}, index={})
    try:
        ok = n = 0
        for it in items:
            page = page_for(it) if it and it.get("seltenheit") in ("Magic", "Rare") else None
            for m in it["mods"] if page else []:
                if m.get("tier") and not m["flags"] and m["art"] in ("prefix", "suffix"):
                    i = mod_info(it, m, page)
                    n += 1
                    ok += bool(i and i["passt"])
        return ok, n
    finally:
        if pages is not None:
            _CACHE.clear()
            _CACHE.update(old if "daten" in old else {"key": None, "daten": None, "index": {}})
            _CACHE["index"] = {}


def _defence(values: dict) -> float:
    return sum(float(m.group()) for k in ("Armour", "Evasion Rating", "Energy Shield") if (m := _NUMBER.search(str(values.get(k, "")))))


def better_base(item: dict | None, level: int) -> dict | None:
    """Strongest base of the same type (same attributes) for this character level, if it is better than that of the item."""
    if not item or item.get("klasse") not in BASES_COMPARED or item.get("seltenheit") not in ("Normal", "Magic", "Rare"):
        return None
    entries = (data().get("basen") or {}).get(item["klasse"].replace(" ", "_")) or []
    header = f"{item.get('name', '')} {item.get('basis') or ''}"
    if "Runeforged " in header or "Runemastered " in header:
        return None
    own = max((b for b in entries if b[0] in header), key=lambda b: len(b[0]), default=None)
    if not own:
        return None
    kind = lambda b: {k for k in ("Armour", "Evasion Rating", "Energy Shield") if k in b[3]}  # noqa: E731
    best = max((b for b in entries if b[1] <= level and kind(b) == kind(own)), key=lambda b: (_defence(b[3]), b[1]), default=None)
    if not best or _defence(best[3]) <= _defence(own[3]):
        return None
    values = lambda b: ", ".join(f"{k} {b[3][k]}" for k in ("Armour", "Evasion Rating", "Energy Shield") if k in b[3])  # noqa: E731
    return {"eigene": own[0], "eigene_level": own[1], "eigene_werte": values(own), "eigene_implizit": own[4],
            "beste": best[0], "beste_level": best[1], "beste_werte": values(best), "beste_implizit": best[4]}


def base_text(b: dict | None) -> str:
    if not b:
        return ""
    z = lambda a: f"{b[a]} (ab Level {b[a + '_level']}: {b[a + '_werte']}{'; ' + ', '.join(b[a + '_implizit']) if b[a + '_implizit'] else ''})"  # noqa: E731
    return f"Basis: {z('eigene')}. Stärkste Basis gleicher Art für dein Level: {z('beste')}."


# --- Recommended supports --------------------------------------------------------------------------

def supports() -> dict:
    return _read("supports.json", {})


def supports_missing(names: list[str]) -> list[str]:
    s, now = supports(), datetime.now()
    return [n for n in names if n not in s or (now - datetime.strptime(s[n]["zeit"], TIME_FORMAT)).days >= SUPPORTS_DAYS]


def load_supports(names: list[str], source=None, pause: float = PAUSE_S) -> None:
    """Loads the supports the game recommends for your own skills. Pages that do not exist are remembered as empty."""
    for n in supports_missing(names)[:15]:
        time.sleep(pause)
        page = urllib.parse.quote(n.replace("'", "").replace(" ", "_"), safe="_")
        try:
            tiers = read_supports((source or fetch)(page))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            tiers = []
        _write("supports.json", {**supports(), n: {"zeit": datetime.now().strftime(TIME_FORMAT), "stufen": tiers}})


# --- Essences and runes --------------------------------------------------------------------------

def bone_kind(class_: str) -> str | None:
    if class_ in ("Amulets", "Rings", "Belts"):
        return "Collarbone"
    if class_ in BASES_COMPARED:
        return "Rib"
    return {"Jewels": "Cranium", "Life Flasks": None, "Mana Flasks": None, "Charms": None}.get(class_, "Jawbone")


def desecration(item: dict, has: dict, entries: list, groups: set) -> dict | None:
    """Matching bones from the stash, whether they work, what happens to the affixes and which special mods are possible."""
    kind, il = bone_kind(item["klasse"]), item.get("ilvl") or 0
    names = sorted(n for n in has if kind and n.endswith(" " + kind))
    if not names:
        return None
    already = any("desecrated" in m["flags"] for m in item["mods"])
    bones = []
    for n in names:
        reason = ("nur auf Rare" if item["seltenheit"] != "Rare" else "Item hat schon einen Desecration-Mod" if already
                  else f"nur bis Item-Level {GNAWED_UP_TO}" if n.startswith("Gnawed") and il > GNAWED_UP_TO else None)
        bones.append({"name": n, "anzahl": has[n], "geht": reason is None, "grund": reason,
                      "zusatz": f"Mods mindestens Stufe Level {ANCIENT_FROM}" if n.startswith("Ancient") else ""})
    p = item.get("plaetze") or {}
    free = ", ".join(f"{p[k]} {v}" for k, v in (("prefix", "Präfix"), ("suffix", "Suffix")) if p.get(k))
    possible = any(k["geht"] for k in bones)
    special = [{"name": e[0], "art": "Präfix" if e[1] == 1 else "Suffix", "text": e[4]} for e in entries
               if e[2] <= il and not set(e[3]) & groups] if possible else []
    return {"knochen": bones, "platz": f"frei: {free}" if free else "voll: ein zufälliger Mod wird entfernt", "spezial": special}


def crafting(item: dict | None, stash: dict) -> dict | None:
    """What your essences and runes from the stash do on exactly this item: {"essenzen": […], "sockel": […]}."""
    page = page_for(item) if item else None
    if not page or item.get("seltenheit") not in ("Normal", "Magic", "Rare") or \
            {"Corrupted", "Mirrored", "Unidentified"} & set(item.get("flags", [])):
        return None
    enrich(item)
    d, has = data()["seiten"][page], {n: v.get("anzahl") or 0 for n, v in stash.items() if (v.get("anzahl") or 0) > 0}
    groups = {g for m in item["mods"] for g in ((m.get("info") or {}).get("gruppen") or [])}
    unknown = any(m["art"] in ("prefix", "suffix") and not m.get("info") for m in item["mods"])
    ess: dict = {}
    for kind in ("essenz", "perfekt"):
        for n, g, lv, fam, text in d[kind]:
            if n not in has:
                continue
            e = ess.setdefault((n, text), {"name": n, "anzahl": has[n], "art": "Präfix" if g == 1 else "Suffix", "text": text,
                                           "perfekt": kind == "perfekt", "gruppen": set()})
            e["gruppen"] |= set(fam)
    essences = []
    for e in ess.values():
        reason = None
        if e["gruppen"] & groups:
            reason = "gleiche Mod-Gruppe ist schon drauf"
        elif e["perfekt"]:
            reason = None if item["seltenheit"] == "Rare" else "nur auf Rare"
        elif item["seltenheit"] != "Magic":
            reason = "erst mit Transmutation magisch machen" if item["seltenheit"] == "Normal" else "nur auf Magic"
        essences.append({**{k: e[k] for k in ("name", "anzahl", "art", "text")}, "geht": reason is None, "grund": reason,
                         "unsicher": unknown and reason is None})
    sockets = [{"name": n, "anzahl": has[n], "text": t} for n, t in d["sockel"] if n in has]
    essences.sort(key=lambda e: (not e["geht"], e["name"]))
    des = desecration(item, has, d["desecrated"], groups)
    return {"essenzen": essences, "sockel": sockets, "sockel_zahl": item.get("sockel") or 0,
            "desecration": des} if essences or sockets or des else None


def crafting_text(item: dict | None, stash: dict, runes: bool = True) -> str:
    """For the AI. runen=False if their effect on this item type is already in the stash section."""
    c = crafting(item, stash)
    if not c or not (c["essenzen"] or c["desecration"] or (runes and c["sockel"])):
        return ""
    z = [f"  {e['name']} ({e['anzahl']}x): {e['art']} {e['text']}" + ("" if e["geht"] else f" – geht nicht: {e['grund']}")
         + (" – Gruppe eines vorhandenen Mods unbekannt, im Spiel prüfen" if e["unsicher"] else "") for e in c["essenzen"]]
    if c["sockel"] and runes:
        z.append(f"  Für Sockel (Item hat {c['sockel_zahl']}):")
        z += [f"    {s['name']} ({s['anzahl']}x): {s['text']}" for s in c["sockel"]]
    des = c["desecration"]
    if des:
        possible = any(k["geht"] for k in des["knochen"])
        z.append("  Desecration (1 aus 3 Mods am Well of Souls wählen" + (f"; Plätze {des['platz']}" if possible else "") + "):")
        z += [f"    {k['name']} ({k['anzahl']}x)" + (f" – geht nicht: {k['grund']}" if k["grund"] else "") + (f"; {k['zusatz']}" if k["zusatz"] else "")
              for k in des["knochen"]]
        if des["spezial"]:
            z.append("    Besondere Mods, die zusätzlich zu den normalen kommen können: " + "; ".join(f"{x['art']} {x['text']}" for x in des["spezial"]))
    return "Essenzen, Runen und Knochen aus dem Lager auf diesem Item (Daten der App):\n" + "\n".join(z)


def effect_text(stash: dict, equip: dict) -> str:
    """What the runes and essences in the stash do on the item types you wear (for the AI)."""
    d, lines = data().get("seiten") or {}, {}
    for it in equip.values():
        page = page_for(it) if it else None
        if not page:
            continue
        for part, kinds in (("sockel", 0), ("essenz", 1), ("perfekt", 1)):
            for e in d[page][part]:
                if (stash.get(e[0]) or {}).get("anzahl"):
                    text = e[-1] + (" (Präfix)" if kinds and e[1] == 1 else " (Suffix)" if kinds else "")
                    places = lines.setdefault(e[0], {}).setdefault(text, [])
                    if it["klasse"] not in places:
                        places.append(it["klasse"])
    if not lines:
        return ""
    return "Essenzen und Runen aus dem Lager, Wirkung auf den Item-Arten, die du trägst (Daten der App):\n" + "\n".join(
        f"- {n} ({stash[n]['anzahl']}x): " + "; ".join(f"{', '.join(o)}: {t}" for t, o in w.items()) for n, w in sorted(lines.items()))


# --- Updating -------------------------------------------------------------------------------------

def _key(e: list) -> tuple:
    return e[0], e[1], tuple(e[3]), _template(e[4])


def compare_data(old: dict, new: dict) -> list[dict]:
    """Changes between two versions, the same change on several item types is combined."""
    collection: dict = {}
    for page in sorted(set(old) & set(new)):
        for part in ("normal", "essenz", "perfekt"):
            a, b = {}, {}
            for target, source in ((a, old[page]), (b, new[page])):
                for e in source.get(part, []):
                    target.setdefault(_key(e), []).append((e[4], e[2]))
            for k in sorted(set(a) | set(b)):
                va, vb = sorted(a.get(k, [])), sorted(b.get(k, []))
                if va != vb:
                    z = lambda v: "; ".join(f"{t} (ab Item-Level {l})" for t, l in v)  # noqa: E731
                    collection.setdefault((part, k[0], z(va), z(vb)), []).append(page)
        a, b = (dict((n, t) for n, t in q[page].get("sockel", [])) for q in (old, new))
        for n in sorted(set(a) | set(b)):
            if a.get(n) != b.get(n):
                collection.setdefault(("sockel", n, a.get(n, ""), b.get(n, "")), []).append(page)
    return [{"teil": t, "name": n, "alt": a, "neu": b, "seiten": s,
             "art": "neu" if not a else "entfernt" if not b else "geändert"} for (t, n, a, b), s in collection.items()]


def affected(changes: list[dict], items: list[tuple[str, dict]]) -> list[dict]:
    """Which of your own items (place, item) have a changed mod or a changed rune."""
    out = []
    for place, it in items:
        page = page_for(it) if it else None
        if not page:
            continue
        names = {m["name"] for m in it["mods"] if m.get("name")}
        for a in changes:
            if page in a["seiten"] and a["teil"] == "normal" and a["art"] != "neu" and a["name"] in names:
                out.append({"ort": place, "item": it["name"], "mod": a["name"], "alt": a["alt"], "neu": a["neu"]})
    return out


def update(patch: str, items: list[dict], progress=lambda i, n: None, source=fetch, pause: float = PAUSE_S) -> dict:
    """Loads all pages, checks them and only then adopts them. Faulty pages keep the old data."""
    if not _LOCK.acquire(blocking=False):
        raise RuntimeError("Die Spieldaten werden gerade schon geladen.")
    try:
        old = data().get("seiten") or {}
        pages = page_list(source(INDEX_PAGE))
        if len(pages) < max(40, len(old) * 0.8):
            raise RuntimeError(f"Verzeichnis unvollständig ({len(pages)} Seiten), alter Stand bleibt.")
        new, errors, bases = {}, {}, dict(data().get("basen") or {})
        for i, s in enumerate(pages + list(BASE_PAGES), 1):
            progress(i, len(pages) + len(BASE_PAGES))
            time.sleep(pause)
            try:
                text = source(s)
                b = read_bases(text, s)
                if b:
                    bases[s] = b
                if s in BASE_PAGES:
                    if not b:
                        raise ValueError("keine Basen auf der Seite")
                    continue
                d = read_page(text)
                if s in old and len(d["normal"]) < len(old[s]["normal"]) * 0.7:
                    raise ValueError(f"nur {len(d['normal'])} statt {len(old[s]['normal'])} Mods")
                new[s] = d
            except Exception as e:  # noqa: BLE001 - one broken page must not hold up the others
                errors[s] = str(e)[:160]
                if s in old:
                    new[s] = old[s]
            if len(errors) > 10:
                raise RuntimeError(f"Zu viele Seiten nicht lesbar (z. B. {s}: {errors[s]}), alter Stand bleibt.")
        for s in set(old) - set(new):
            new[s] = old[s]
        ok, n = sample(items, new)
        if n >= 20 and ok / n < 0.8:
            raise RuntimeError(f"Neue Daten passen nur zu {ok} von {n} Mods deiner Items, alter Stand bleibt.")
        changes = compare_data(old, new) if old else []
        stamp = datetime.now().strftime(TIME_FORMAT)
        _write("mods.json", {"format": FORMAT, "quelle": "poe2db.tw", "geladen": stamp, "seiten": new, "basen": bases})
        report = {"zeit": stamp, "patch": patch, "seiten": len(new), "fehler": errors, "probe": [ok, n], "erstmals": not old,
                  "aenderungen": changes[:400], "anzahl": len(changes)}
        meta = _read("status.json", {})
        if changes or errors or not old:
            meta["berichte"] = [report] + (meta.get("berichte") or [])[:9]
        meta.update(geprueft=stamp, seiten=len(new), probe=[ok, n], nicht_lesbar=errors, abweichungen=[], faellig=False)
        if meta.get("patch") != patch:
            meta.update(patch=patch, patch_seit=stamp)
        _write("status.json", meta)
        return report
    finally:
        _LOCK.release()


def status() -> dict:
    return _read("status.json", {})


def set_status(**kw) -> None:
    _write("status.json", {**status(), **kw})


def is_due(patch: str) -> str | None:
    """Reason for a check or None: no data, new patch, conflict with the game or too old.

    After a patch poe2db often needs a few days, so for four days the app looks every day."""
    s = status()
    if not (data().get("seiten")) or not s.get("geprueft"):
        return "noch keine Daten"
    days = lambda z: (datetime.now() - datetime.strptime(z, TIME_FORMAT)).total_seconds() / 86400  # noqa: E731
    if s.get("patch") != patch:
        return "neuer Patch"
    age = days(s["geprueft"])
    if age < 1:
        return None
    if s.get("faellig"):
        return "Item aus dem Spiel passt nicht zu den Daten"
    if s.get("patch_seit") and days(s["patch_seit"]) < 4:
        return "Nachkontrolle nach dem Patch"
    return "wöchentliche Prüfung" if age >= 7 else None


def remember_conflict(item: dict) -> list[dict]:
    """When copying: if the game contradicts the data, this is remembered and the next check comes earlier."""
    new = conflicts(item)
    if new:
        s = status()
        entries = s.get("abweichungen") or []
        known = {(a["seite"], a["mod"], a["spiel"]) for a in entries}
        added = [{**a, "item": item["name"], "zeit": datetime.now().strftime(TIME_FORMAT)} for a in new
                 if (a["seite"], a["mod"], a["spiel"]) not in known]
        if added:
            set_status(abweichungen=(added + entries)[:20], faellig=True)
    return new
