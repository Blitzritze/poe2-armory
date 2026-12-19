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
BASIS_URL = "https://poe2db.tw/us/"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)", "Accept-Encoding": "gzip"}
PAUSE_S = 0.5          # between two pages
VERZEICHNIS = "Modifiers"  # this page lists all pages with mods
FORMAT = 1             # raise this when the structure of the stored data changes
RUESTUNG = {"Gloves", "Boots", "Helmets", "Body Armours"}
BASEN_SEITEN = ("Gloves", "Boots", "Helmets", "Body_Armours")  # for the other types the bases are on the page with the mods
BASEN_VERGLEICH = RUESTUNG | {"Targes", "Bucklers", "Tower Shields", "Crest Shields", "Foci"}
SUPPORTS_TAGE = 7
# Desecration (poe2db and wiki): kind of bone per item type, Gnawed only up to this item level, Ancient only from this mod level on
GNAWED_BIS, ANCIENT_AB = 64, 40
ZEIT = "%Y-%m-%d %H:%M:%S"
_SPERRE = threading.Lock()
_CACHE: dict = {"key": None, "daten": None, "index": {}}


# --- Loading and reading pages -------------------------------------------------------------------

def holen(seite: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(BASIS_URL + seite, headers=UA), timeout=45) as r:
        roh = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            roh = gzip.decompress(roh)
    return roh.decode("utf-8", "replace")


def klartext(x) -> str:
    x = re.sub(r"<br\s*/?>", " / ", str(x))
    x = html.unescape(re.sub(r"<[^>]+>", "", x)).replace("—", "-").replace("–", "-")
    return re.sub(r"\s+", " ", x).strip()


def seiten_liste(verzeichnis: str) -> list[str]:
    return sorted(set(re.findall(r'href="/us/([^"#]+)#ModifiersCalc"', verzeichnis)))


def seite_lesen(text: str) -> dict:
    """Mods of a page, compact: [name, 1 prefix/2 suffix, required item level, groups, text]."""
    m = re.search(r"new ModsView\((\{.*?\})\);", text, re.S)
    if not m:
        raise ValueError("keine Mod-Daten auf der Seite")
    j = json.loads(m.group(1))

    def liste(*arten: str) -> list:
        out = []
        for a in arten:
            for x in j.get(a) or []:
                e = [klartext(x["Name"]), int(x["ModGenerationTypeID"]), int(x["Level"]), list(x["ModFamilyList"]), klartext(x["str"])]
                if e not in out:
                    out.append(e)
        return out

    d = {"normal": liste("normal"), "essenz": liste("essence"), "perfekt": liste("perfect_essence"),
         "desecrated": liste("desecrated"), "korrupt": liste("corrupted")}
    d["sockel"] = [[klartext(x["Name"]), klartext(x["str"])] for x in j.get("socketable") or []]
    if not d["normal"]:
        raise ValueError("keine normalen Mods auf der Seite")
    return d


def basen_lesen(text: str, seite: str) -> list:
    """Bases of an item type: [name, level, requirements, values, implicits]. Runeforged variants do not count."""
    i = text.find(f'id="{seite.replace("_", "")}Item"')
    if i < 0:
        return []
    j = text.find('class="tab-pane', i + 40)
    out = []
    for s in text[i:j if j > 0 else len(text)].split('<div class="col">')[1:]:
        n = re.search(r'<a class="whiteitem[^"]*"[^>]*>([^<]+)</a>', s)
        if not n or n.group(1).startswith(("Runeforged ", "Runemastered ")):
            continue
        r = re.search(r'<div class="requirements">(.*?)</div>', s, re.S)
        r = klartext(r.group(1)) if r else ""
        lv = re.search(r"Level (\d+)", r)
        werte = [klartext(p).split(":", 1) for p in re.findall(r'<div class="property">(.*?)</div>', s, re.S) if ":" in klartext(p)]
        out.append([html.unescape(n.group(1)), int(lv.group(1)) if lv else 1,
                    sorted(a.lower() for a in re.findall(r"\d+ (Str|Dex|Int)\b", r)), {k.strip(): v.strip() for k, v in werte},
                    [klartext(x) for x in re.findall(r'<div class="implicitMod">(.*?)</div>', s, re.S)]])
    return out


def supports_lesen(text: str) -> list:
    """“Recommended Support Gems” of a skill page: [[tier, [names]], …]."""
    i = text.find("Recommended Support Gems")
    if i < 0:
        return []
    return [[int(klartext(a)), [klartext(x) for x in re.findall(r"<a [^>]*>(.*?)</a>", b, re.S) if klartext(x)]]
            for a, b in re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td></tr>", text[i:text.find("</table>", i)], re.S)]


# --- Storage ------------------------------------------------------------------------------------

def _lies(name: str, default):
    try:
        return json.loads((DIR / name).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _schreib(name: str, data) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / (name + ".new")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(DIR / name)  # never a file that is only half written


def daten() -> dict:
    """{"stand", "patch", "seiten": {page: …}}; empty as long as nothing is loaded."""
    try:
        st = (DIR / "mods.json").stat()
        key = (st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        key = None
    if _CACHE["key"] != key or _CACHE["daten"] is None:
        d = _lies("mods.json", {}) if key else {}
        _CACHE.update(key=key, daten=d if d.get("format") == FORMAT else {}, index={})
    return _CACHE["daten"]


# --- Item ↔ data --------------------------------------------------------------------------------

def seite_fuer(item: dict) -> str | None:
    """Which page applies to this item. The mods of armour depend on Str/Dex/Int of the base."""
    kl = item.get("klasse", "")
    if kl == "Jewels":
        kopf = f"{item.get('name', '')} {item.get('basis', '')}"
        j = next((x for x in ("Ruby", "Emerald", "Sapphire", "Diamond") if x in kopf), None)
        return j and ("Time-Lost_" if "Time-Lost" in kopf else "") + j
    seite = kl.replace(" ", "_")
    if kl in RUESTUNG:
        anf = [a for a in ("str", "dex", "int") if (item.get("anforderungen") or {}).get(a)]
        if not anf:  # low bases do not require an attribute yet: use the type of defence instead
            namen = " ".join(l for l, _ in item.get("eigenschaften", []))
            anf = [a for a, wort in (("str", "Armour"), ("dex", "Evasion"), ("int", "Energy Shield")) if wort in namen]
        if not anf:
            return None
        seite += "_" + "_".join(anf)
    return seite if seite in (daten().get("seiten") or {}) else None


_BEREICH = re.compile(r"-?\d+(?:\.\d+)?\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_ZAHL = re.compile(r"\d+(?:\.\d+)?")


def _zahlen(text: str) -> tuple:
    return tuple(sorted(float(x) for x in _ZAHL.findall(text)))


def _vorlage(text: str) -> str:
    return re.sub(r"[+-]?\(?\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?\))?", "#", text)


def _mod_text(mod: dict) -> str:
    z = " / ".join(x.strip() for x in mod["zeilen"] if not x.strip().startswith("("))
    return _BEREICH.sub(r"(\1-\2)", z.replace("—", "-")).replace(" - Unscalable Value", "").strip()


def _index(seite: str) -> dict:
    daten()
    ix = _CACHE["index"].get(seite)
    if ix is None:
        ix = {"name": {}, "reihe": {}}
        for e in _CACHE["daten"]["seiten"][seite]["normal"]:
            ix["name"].setdefault((e[1], e[0]), []).append(e)
            ix["reihe"].setdefault((e[1], tuple(e[3]), _vorlage(e[4])), []).append(e)
        for r in ix["reihe"].values():
            r.sort(key=lambda e: -e[2])
        _CACHE["index"][seite] = ix
    return ix


def mod_info(item: dict, mod: dict, seite: str) -> dict | None:
    """Classification of a mod: tier, number of tiers, best tier for this item level. None if it does not match."""
    if mod["art"] not in ("prefix", "suffix") or not mod.get("name"):
        return None
    ix, g = _index(seite), 1 if mod["art"] == "prefix" else 2
    kand = ix["name"].get((g, mod["name"]), [])
    if not kand:
        return None
    text = _mod_text(mod)
    treffer = [e for e in kand if _zahlen(e[4]) == _zahlen(text)]
    e = (treffer or kand)[0]
    reihe = ix["reihe"][(g, tuple(e[3]), _vorlage(e[4]))]
    stufen = sorted({x[2] for x in reihe}, reverse=True)  # the same tier can appear several times
    stufe = stufen.index(e[2]) + 1
    info = {"stufe": stufe, "von": len(stufen), "gruppen": e[3], "passt": bool(treffer) and mod.get("tier") in (None, stufe)}
    if not info["passt"]:
        info["daten"], info["spiel"] = e[4], text
    il = item.get("ilvl")
    if il:
        geht = [i for i, l in enumerate(stufen) if l <= il]
        if geht:
            b = min(geht[0] + 1, stufe)
            info["beste"] = b
            info["beste_text"] = next(x[4] for x in reihe if x[2] == stufen[b - 1])
            if b > 1:
                info["naechste_ab"] = stufen[b - 2]  # the tier above would need this item level
    return info


def plaetze(item: dict) -> dict | None:
    """Open prefixes and suffixes (only for identified magic and rare items with names of mods)."""
    grenze = {"Magic": 1, "Rare": 2 if item.get("klasse") == "Jewels" else 3}.get(item.get("seltenheit"))
    if not grenze or "Unidentified" in item.get("flags", []) or not any(m.get("name") for m in item["mods"]):
        return None
    p, s = (sum(1 for m in item["mods"] if m["art"] == a) for a in ("prefix", "suffix"))
    return {"prefix": max(0, grenze - p), "suffix": max(0, grenze - s)}


def anreichern(item: dict | None) -> dict | None:
    """Adds the classification to every mod (mod["info"]) and the open affixes to the item."""
    if not item or item.get("seltenheit") not in ("Magic", "Rare"):
        return item
    item["plaetze"] = plaetze(item)
    seite = seite_fuer(item)
    if seite:
        for m in item["mods"]:
            m["info"] = mod_info(item, m, seite)
    return item


def _b(text: str) -> str:
    return re.sub(r"(\d)-(\d)", r"\1–\2", text)


def stufen_text(item: dict | None) -> str:
    """Mod tiers for the AI. Empty if there is no data."""
    if not item or not seite_fuer(item):
        return ""
    anreichern(item)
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


def abweichungen(item: dict | None) -> list[dict]:
    """Mods where the item text from the game does not match the data."""
    seite = seite_fuer(item) if item and item.get("seltenheit") in ("Magic", "Rare") else None
    if not seite:
        return []
    out = []
    for m in item["mods"]:
        if m.get("tier") and not m["flags"]:
            i = mod_info(item, m, seite)
            if i is None or not i["passt"]:
                out.append({"seite": seite, "mod": m["name"], "spiel": f"T{m['tier']} {_mod_text(m)}",
                            "daten": f"T{i['stufe']} {i['daten']}" if i else "unbekannt"})
    return out


def probe(items: list[dict], seiten: dict | None = None) -> tuple[int, int]:
    """(matching, checked) mods of your own items, optionally against data that has not been adopted yet."""
    if seiten is not None:
        alt = dict(_CACHE)
        daten()
        _CACHE.update(daten={"seiten": seiten}, index={})
    try:
        ok = n = 0
        for it in items:
            seite = seite_fuer(it) if it and it.get("seltenheit") in ("Magic", "Rare") else None
            for m in it["mods"] if seite else []:
                if m.get("tier") and not m["flags"] and m["art"] in ("prefix", "suffix"):
                    i = mod_info(it, m, seite)
                    n += 1
                    ok += bool(i and i["passt"])
        return ok, n
    finally:
        if seiten is not None:
            _CACHE.clear()
            _CACHE.update(alt if "daten" in alt else {"key": None, "daten": None, "index": {}})
            _CACHE["index"] = {}


def _verteidigung(werte: dict) -> float:
    return sum(float(m.group()) for k in ("Armour", "Evasion Rating", "Energy Shield") if (m := _ZAHL.search(str(werte.get(k, "")))))


def bessere_basis(item: dict | None, level: int) -> dict | None:
    """Strongest base of the same type (same attributes) for this character level, if it is better than that of the item."""
    if not item or item.get("klasse") not in BASEN_VERGLEICH or item.get("seltenheit") not in ("Normal", "Magic", "Rare"):
        return None
    liste = (daten().get("basen") or {}).get(item["klasse"].replace(" ", "_")) or []
    kopf = f"{item.get('name', '')} {item.get('basis') or ''}"
    if "Runeforged " in kopf or "Runemastered " in kopf:
        return None
    eigene = max((b for b in liste if b[0] in kopf), key=lambda b: len(b[0]), default=None)
    if not eigene:
        return None
    art = lambda b: {k for k in ("Armour", "Evasion Rating", "Energy Shield") if k in b[3]}  # noqa: E731
    beste = max((b for b in liste if b[1] <= level and art(b) == art(eigene)), key=lambda b: (_verteidigung(b[3]), b[1]), default=None)
    if not beste or _verteidigung(beste[3]) <= _verteidigung(eigene[3]):
        return None
    werte = lambda b: ", ".join(f"{k} {b[3][k]}" for k in ("Armour", "Evasion Rating", "Energy Shield") if k in b[3])  # noqa: E731
    return {"eigene": eigene[0], "eigene_level": eigene[1], "eigene_werte": werte(eigene), "eigene_implizit": eigene[4],
            "beste": beste[0], "beste_level": beste[1], "beste_werte": werte(beste), "beste_implizit": beste[4]}


def basis_text(b: dict | None) -> str:
    if not b:
        return ""
    z = lambda a: f"{b[a]} (ab Level {b[a + '_level']}: {b[a + '_werte']}{'; ' + ', '.join(b[a + '_implizit']) if b[a + '_implizit'] else ''})"  # noqa: E731
    return f"Basis: {z('eigene')}. Stärkste Basis gleicher Art für dein Level: {z('beste')}."


# --- Recommended supports --------------------------------------------------------------------------

def supports() -> dict:
    return _lies("supports.json", {})


def supports_fehlen(namen: list[str]) -> list[str]:
    s, jetzt = supports(), datetime.now()
    return [n for n in namen if n not in s or (jetzt - datetime.strptime(s[n]["zeit"], ZEIT)).days >= SUPPORTS_TAGE]


def supports_laden(namen: list[str], quelle=None, pause: float = PAUSE_S) -> None:
    """Loads the supports the game recommends for your own skills. Pages that do not exist are remembered as empty."""
    for n in supports_fehlen(namen)[:15]:
        time.sleep(pause)
        seite = urllib.parse.quote(n.replace("'", "").replace(" ", "_"), safe="_")
        try:
            stufen = supports_lesen((quelle or holen)(seite))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            stufen = []
        _schreib("supports.json", {**supports(), n: {"zeit": datetime.now().strftime(ZEIT), "stufen": stufen}})


# --- Essences and runes --------------------------------------------------------------------------

def knochen_art(klasse: str) -> str | None:
    if klasse in ("Amulets", "Rings", "Belts"):
        return "Collarbone"
    if klasse in BASEN_VERGLEICH:
        return "Rib"
    return {"Jewels": "Cranium", "Life Flasks": None, "Mana Flasks": None, "Charms": None}.get(klasse, "Jawbone")


def desecration(item: dict, hat: dict, liste: list, gruppen: set) -> dict | None:
    """Matching bones from the stash, whether they work, what happens to the affixes and which special mods are possible."""
    art, il = knochen_art(item["klasse"]), item.get("ilvl") or 0
    namen = sorted(n for n in hat if art and n.endswith(" " + art))
    if not namen:
        return None
    schon = any("desecrated" in m["flags"] for m in item["mods"])
    knochen = []
    for n in namen:
        grund = ("nur auf Rare" if item["seltenheit"] != "Rare" else "Item hat schon einen Desecration-Mod" if schon
                 else f"nur bis Item-Level {GNAWED_BIS}" if n.startswith("Gnawed") and il > GNAWED_BIS else None)
        knochen.append({"name": n, "anzahl": hat[n], "geht": grund is None, "grund": grund,
                        "zusatz": f"Mods mindestens Stufe Level {ANCIENT_AB}" if n.startswith("Ancient") else ""})
    p = item.get("plaetze") or {}
    frei = ", ".join(f"{p[k]} {v}" for k, v in (("prefix", "Präfix"), ("suffix", "Suffix")) if p.get(k))
    geht = any(k["geht"] for k in knochen)
    spezial = [{"name": e[0], "art": "Präfix" if e[1] == 1 else "Suffix", "text": e[4]} for e in liste
               if e[2] <= il and not set(e[3]) & gruppen] if geht else []
    return {"knochen": knochen, "platz": f"frei: {frei}" if frei else "voll: ein zufälliger Mod wird entfernt", "spezial": spezial}


def crafting(item: dict | None, lager: dict) -> dict | None:
    """What your essences and runes from the stash do on exactly this item: {"essenzen": […], "sockel": […]}."""
    seite = seite_fuer(item) if item else None
    if not seite or item.get("seltenheit") not in ("Normal", "Magic", "Rare") or \
            {"Corrupted", "Mirrored", "Unidentified"} & set(item.get("flags", [])):
        return None
    anreichern(item)
    d, hat = daten()["seiten"][seite], {n: v.get("anzahl") or 0 for n, v in lager.items() if (v.get("anzahl") or 0) > 0}
    gruppen = {g for m in item["mods"] for g in ((m.get("info") or {}).get("gruppen") or [])}
    unbekannt = any(m["art"] in ("prefix", "suffix") and not m.get("info") for m in item["mods"])
    ess: dict = {}
    for art in ("essenz", "perfekt"):
        for n, g, lv, fam, text in d[art]:
            if n not in hat:
                continue
            e = ess.setdefault((n, text), {"name": n, "anzahl": hat[n], "art": "Präfix" if g == 1 else "Suffix", "text": text,
                                           "perfekt": art == "perfekt", "gruppen": set()})
            e["gruppen"] |= set(fam)
    essenzen = []
    for e in ess.values():
        grund = None
        if e["gruppen"] & gruppen:
            grund = "gleiche Mod-Gruppe ist schon drauf"
        elif e["perfekt"]:
            grund = None if item["seltenheit"] == "Rare" else "nur auf Rare"
        elif item["seltenheit"] != "Magic":
            grund = "erst mit Transmutation magisch machen" if item["seltenheit"] == "Normal" else "nur auf Magic"
        essenzen.append({**{k: e[k] for k in ("name", "anzahl", "art", "text")}, "geht": grund is None, "grund": grund,
                         "unsicher": unbekannt and grund is None})
    sockel = [{"name": n, "anzahl": hat[n], "text": t} for n, t in d["sockel"] if n in hat]
    essenzen.sort(key=lambda e: (not e["geht"], e["name"]))
    des = desecration(item, hat, d["desecrated"], gruppen)
    return {"essenzen": essenzen, "sockel": sockel, "sockel_zahl": item.get("sockel") or 0,
            "desecration": des} if essenzen or sockel or des else None


def crafting_text(item: dict | None, lager: dict, runen: bool = True) -> str:
    """For the AI. runen=False if their effect on this item type is already in the stash section."""
    c = crafting(item, lager)
    if not c or not (c["essenzen"] or c["desecration"] or (runen and c["sockel"])):
        return ""
    z = [f"  {e['name']} ({e['anzahl']}x): {e['art']} {e['text']}" + ("" if e["geht"] else f" – geht nicht: {e['grund']}")
         + (" – Gruppe eines vorhandenen Mods unbekannt, im Spiel prüfen" if e["unsicher"] else "") for e in c["essenzen"]]
    if c["sockel"] and runen:
        z.append(f"  Für Sockel (Item hat {c['sockel_zahl']}):")
        z += [f"    {s['name']} ({s['anzahl']}x): {s['text']}" for s in c["sockel"]]
    des = c["desecration"]
    if des:
        geht = any(k["geht"] for k in des["knochen"])
        z.append("  Desecration (1 aus 3 Mods am Well of Souls wählen" + (f"; Plätze {des['platz']}" if geht else "") + "):")
        z += [f"    {k['name']} ({k['anzahl']}x)" + (f" – geht nicht: {k['grund']}" if k["grund"] else "") + (f"; {k['zusatz']}" if k["zusatz"] else "")
              for k in des["knochen"]]
        if des["spezial"]:
            z.append("    Besondere Mods, die zusätzlich zu den normalen kommen können: " + "; ".join(f"{x['art']} {x['text']}" for x in des["spezial"]))
    return "Essenzen, Runen und Knochen aus dem Lager auf diesem Item (Daten der App):\n" + "\n".join(z)


def wirkung_text(lager: dict, equip: dict) -> str:
    """What the runes and essences in the stash do on the item types you wear (for the AI)."""
    d, zeilen = daten().get("seiten") or {}, {}
    for it in equip.values():
        seite = seite_fuer(it) if it else None
        if not seite:
            continue
        for teil, arten in (("sockel", 0), ("essenz", 1), ("perfekt", 1)):
            for e in d[seite][teil]:
                if (lager.get(e[0]) or {}).get("anzahl"):
                    text = e[-1] + (" (Präfix)" if arten and e[1] == 1 else " (Suffix)" if arten else "")
                    orte = zeilen.setdefault(e[0], {}).setdefault(text, [])
                    if it["klasse"] not in orte:
                        orte.append(it["klasse"])
    if not zeilen:
        return ""
    return "Essenzen und Runen aus dem Lager, Wirkung auf den Item-Arten, die du trägst (Daten der App):\n" + "\n".join(
        f"- {n} ({lager[n]['anzahl']}x): " + "; ".join(f"{', '.join(o)}: {t}" for t, o in w.items()) for n, w in sorted(zeilen.items()))


# --- Updating -------------------------------------------------------------------------------------

def _schluessel(e: list) -> tuple:
    return e[0], e[1], tuple(e[3]), _vorlage(e[4])


def vergleichen(alt: dict, neu: dict) -> list[dict]:
    """Changes between two versions, the same change on several item types is combined."""
    sammlung: dict = {}
    for seite in sorted(set(alt) & set(neu)):
        for teil in ("normal", "essenz", "perfekt"):
            a, b = {}, {}
            for ziel, quelle in ((a, alt[seite]), (b, neu[seite])):
                for e in quelle.get(teil, []):
                    ziel.setdefault(_schluessel(e), []).append((e[4], e[2]))
            for k in sorted(set(a) | set(b)):
                va, vb = sorted(a.get(k, [])), sorted(b.get(k, []))
                if va != vb:
                    z = lambda v: "; ".join(f"{t} (ab Item-Level {l})" for t, l in v)  # noqa: E731
                    sammlung.setdefault((teil, k[0], z(va), z(vb)), []).append(seite)
        a, b = (dict((n, t) for n, t in q[seite].get("sockel", [])) for q in (alt, neu))
        for n in sorted(set(a) | set(b)):
            if a.get(n) != b.get(n):
                sammlung.setdefault(("sockel", n, a.get(n, ""), b.get(n, "")), []).append(seite)
    return [{"teil": t, "name": n, "alt": a, "neu": b, "seiten": s,
             "art": "neu" if not a else "entfernt" if not b else "geändert"} for (t, n, a, b), s in sammlung.items()]


def betroffen(aenderungen: list[dict], items: list[tuple[str, dict]]) -> list[dict]:
    """Which of your own items (place, item) have a changed mod or a changed rune."""
    out = []
    for ort, it in items:
        seite = seite_fuer(it) if it else None
        if not seite:
            continue
        namen = {m["name"] for m in it["mods"] if m.get("name")}
        for a in aenderungen:
            if seite in a["seiten"] and a["teil"] == "normal" and a["art"] != "neu" and a["name"] in namen:
                out.append({"ort": ort, "item": it["name"], "mod": a["name"], "alt": a["alt"], "neu": a["neu"]})
    return out


def aktualisieren(patch: str, items: list[dict], fortschritt=lambda i, n: None, quelle=holen, pause: float = PAUSE_S) -> dict:
    """Loads all pages, checks them and only then adopts them. Faulty pages keep the old data."""
    if not _SPERRE.acquire(blocking=False):
        raise RuntimeError("Die Spieldaten werden gerade schon geladen.")
    try:
        alt = daten().get("seiten") or {}
        seiten = seiten_liste(quelle(VERZEICHNIS))
        if len(seiten) < max(40, len(alt) * 0.8):
            raise RuntimeError(f"Verzeichnis unvollständig ({len(seiten)} Seiten), alter Stand bleibt.")
        neu, fehler, basen = {}, {}, dict(daten().get("basen") or {})
        for i, s in enumerate(seiten + list(BASEN_SEITEN), 1):
            fortschritt(i, len(seiten) + len(BASEN_SEITEN))
            time.sleep(pause)
            try:
                text = quelle(s)
                b = basen_lesen(text, s)
                if b:
                    basen[s] = b
                if s in BASEN_SEITEN:
                    if not b:
                        raise ValueError("keine Basen auf der Seite")
                    continue
                d = seite_lesen(text)
                if s in alt and len(d["normal"]) < len(alt[s]["normal"]) * 0.7:
                    raise ValueError(f"nur {len(d['normal'])} statt {len(alt[s]['normal'])} Mods")
                neu[s] = d
            except Exception as e:  # noqa: BLE001 - one broken page must not hold up the others
                fehler[s] = str(e)[:160]
                if s in alt:
                    neu[s] = alt[s]
            if len(fehler) > 10:
                raise RuntimeError(f"Zu viele Seiten nicht lesbar (z. B. {s}: {fehler[s]}), alter Stand bleibt.")
        for s in set(alt) - set(neu):
            neu[s] = alt[s]
        ok, n = probe(items, neu)
        if n >= 20 and ok / n < 0.8:
            raise RuntimeError(f"Neue Daten passen nur zu {ok} von {n} Mods deiner Items, alter Stand bleibt.")
        aend = vergleichen(alt, neu) if alt else []
        zeit = datetime.now().strftime(ZEIT)
        _schreib("mods.json", {"format": FORMAT, "quelle": "poe2db.tw", "geladen": zeit, "seiten": neu, "basen": basen})
        bericht = {"zeit": zeit, "patch": patch, "seiten": len(neu), "fehler": fehler, "probe": [ok, n], "erstmals": not alt,
                   "aenderungen": aend[:400], "anzahl": len(aend)}
        meta = _lies("status.json", {})
        if aend or fehler or not alt:
            meta["berichte"] = [bericht] + (meta.get("berichte") or [])[:9]
        meta.update(geprueft=zeit, seiten=len(neu), probe=[ok, n], nicht_lesbar=fehler, abweichungen=[], faellig=False)
        if meta.get("patch") != patch:
            meta.update(patch=patch, patch_seit=zeit)
        _schreib("status.json", meta)
        return bericht
    finally:
        _SPERRE.release()


def stand() -> dict:
    return _lies("status.json", {})


def stand_setzen(**kw) -> None:
    _schreib("status.json", {**stand(), **kw})


def ist_faellig(patch: str) -> str | None:
    """Reason for a check or None: no data, new patch, conflict with the game or too old.

    After a patch poe2db often needs a few days, so for four days the app looks every day."""
    s = stand()
    if not (daten().get("seiten")) or not s.get("geprueft"):
        return "noch keine Daten"
    tage = lambda z: (datetime.now() - datetime.strptime(z, ZEIT)).total_seconds() / 86400  # noqa: E731
    if s.get("patch") != patch:
        return "neuer Patch"
    alter = tage(s["geprueft"])
    if alter < 1:
        return None
    if s.get("faellig"):
        return "Item aus dem Spiel passt nicht zu den Daten"
    if s.get("patch_seit") and tage(s["patch_seit"]) < 4:
        return "Nachkontrolle nach dem Patch"
    return "wöchentliche Prüfung" if alter >= 7 else None


def abweichung_merken(item: dict) -> list[dict]:
    """When copying: if the game contradicts the data, this is remembered and the next check comes earlier."""
    neu = abweichungen(item)
    if neu:
        s = stand()
        liste = s.get("abweichungen") or []
        bekannt = {(a["seite"], a["mod"], a["spiel"]) for a in liste}
        dazu = [{**a, "item": item["name"], "zeit": datetime.now().strftime(ZEIT)} for a in neu
                if (a["seite"], a["mod"], a["spiel"]) not in bekannt]
        if dazu:
            stand_setzen(abweichungen=(dazu + liste)[:20], faellig=True)
    return neu
