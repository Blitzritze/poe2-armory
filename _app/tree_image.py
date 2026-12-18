# -*- coding: utf-8 -*-
"""Liest verteilte Knoten aus einem Screenshot des Passivbaums (Spiel oder Guide-Seite).

Läuft in der eigenen Umgebung _app\\.venv (numpy, scipy, Pillow), der Server ruft es auf:
    .venv\\Scripts\\python.exe tree_image.py <compact.json> <bild> <startknoten>
Ausgabe: JSON auf stdout.

Ablauf: Alle Baumlinien werden in vielen Maßstäben gezeichnet und per Kreuzkorrelation mit den
Linien im Bild verglichen (erst grob auf 1/4 der Auflösung, dann fein). Danach gilt eine Kante als
verteilt, wenn ihre Linie im Bild golden leuchtet. Nur Knoten, die über verteilte Kanten mit dem
Klassenstart verbunden sind, zählen.
"""
from __future__ import annotations

import heapq
import json
import math
import sys
from collections import deque

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.signal import fftconvolve


def punkte(K, kante, schritt):
    a, b = K[kante[0]], K[kante[1]]
    ax, ay, bx, by = a["x"], a["y"], b["x"], b["y"]
    if len(kante) == 2:
        n = max(2, int(math.hypot(bx - ax, by - ay) / schritt))
        return [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n + 1)]
    cx, cy = kante[2], kante[3]
    r = math.hypot(ax - cx, ay - cy)
    w1, w2 = math.atan2(ay - cy, ax - cx), math.atan2(by - cy, bx - cx)
    dw = (w2 - w1 + math.pi) % (2 * math.pi) - math.pi
    n = max(2, int(abs(dw) * r / schritt))
    return [(cx + r * math.cos(w1 + dw * i / n), cy + r * math.sin(w1 + dw * i / n)) for i in range(n + 1)]


def linien_maske(grau: Image.Image) -> np.ndarray:
    hg = grau.filter(ImageFilter.MedianFilter(15))
    return np.clip(np.asarray(grau, np.float32) - np.asarray(hg, np.float32) - 12, 0, 60) / 60


def ausrichten(daten, kanten, grau):
    W, H = grau.size
    L = linien_maske(grau)
    gx0, gy0, gx1, gy1 = daten["grenzen"]
    K = daten["knoten"]
    haupt = [k for k in kanten if not K[k[0]].get("a")]
    pk = [punkte(K, k, 40) for k in haupt]
    # grob: 1/4 Auflösung, alle Maßstäbe, alle Verschiebungen
    F = 4
    Lk = L[:H // F * F, :W // F * F].reshape(H // F, F, W // F, F).max(axis=(1, 3))
    Lz = Lk - Lk.mean()
    nL = math.sqrt(float((Lz ** 2).sum())) + 1e-9
    beste = []
    for s in np.exp(np.linspace(math.log(0.03), math.log(0.4), 60)):
        sk = s / F
        w, h = int((gx1 - gx0) * sk) + 2, int((gy1 - gy0) * sk) + 2
        im = Image.new("L", (max(w, Lk.shape[1] + 1), max(h, Lk.shape[0] + 1)), 0)
        dr = ImageDraw.Draw(im)
        for p in pk:
            dr.line([((x - gx0) * sk, (y - gy0) * sk) for x, y in p], fill=255, width=1)
        E = np.asarray(im, np.float32) / 255
        Ez = E - E.mean()
        c = fftconvolve(Ez, Lz[::-1, ::-1], mode="valid")
        e2 = fftconvolve(Ez ** 2, np.ones_like(Lz), mode="valid")
        sc = c / (np.sqrt(np.maximum(e2, 1e-6)) * nL)
        i = np.unravel_index(int(np.argmax(sc)), sc.shape)
        beste.append((float(sc[i]), float(s), -gx0 * s - i[1] * F, -gy0 * s - i[0] * F))
    beste.sort(reverse=True)
    grob = beste[0]
    # fein: volle Auflösung um den besten Treffer
    pk = [punkte(K, k, 25) for k in haupt]
    Lz = L - L.mean()
    nL = math.sqrt(float((Lz ** 2).sum())) + 1e-9
    pad = 24
    fein = None
    for f in np.arange(0.96, 1.0401, 0.004):
        s = grob[1] * f
        # Bildmitte soll beim Skalieren an derselben Baumstelle bleiben
        mx, my = (W / 2 - grob[2]) / grob[1], (H / 2 - grob[3]) / grob[1]
        tx, ty = W / 2 - mx * s, H / 2 - my * s
        im = Image.new("L", (W + 2 * pad, H + 2 * pad), 0)
        dr = ImageDraw.Draw(im)
        for p in pk:
            q = [(x * s + tx + pad, y * s + ty + pad) for x, y in p]
            if any(-pad < a < W + 2 * pad and -pad < b < H + 2 * pad for a, b in q):
                dr.line(q, fill=255, width=2)
        E = np.asarray(im, np.float32) / 255
        Ez = E - E.mean()
        c = fftconvolve(Ez, Lz[::-1, ::-1], mode="valid")
        n = math.sqrt(float((Ez ** 2).sum())) * nL + 1e-9
        i = np.unravel_index(int(np.argmax(c)), c.shape)
        wert = float(c[i]) / n
        if fein is None or wert > fein[0]:
            fein = (wert, float(s), tx + pad - i[1], ty + pad - i[0])
    return grob, fein


def farbe_bei(A, px, py):
    """'gold' oder 'violett' (manche Knotengruppen haben im Guide eine eigene Linienfarbe; beides heißt „verteilt“)
    oder None, im 5×5-Umfeld."""
    H, W, _ = A.shape
    x0, y0 = int(round(px)), int(round(py))
    violett = False
    for oy in (-2, -1, 0, 1, 2):  # ±2 Pixel: Guide-Seiten zeichnen Bögen minimal anders als die offiziellen Daten
        for ox in (-2, -1, 0, 1, 2):
            x, y = x0 + ox, y0 + oy
            if 0 <= x < W and 0 <= y < H:
                r, g, b = A[y, x]
                if r > 165 and g > 135 and r - b > 40 and r + g + b > 420:
                    return "gold"
                if b > 150 and b - g > 60 and b - r > 45 and abs(int(r) - int(g)) < 40 and r > 60:
                    violett = True  # Violett der Guide-Bilder (≈ 104, 95, 195), nicht das blau-türkise Leuchten von Knoten
    return "violett" if violett else None


def ist_gold(A, px, py):
    return farbe_bei(A, px, py) == "gold"


def erkennen(daten, kanten, A, s, tx, ty, start):
    H, W, _ = A.shape
    K = daten["knoten"]
    werte, violett = {}, set()
    for k in kanten:
        if K[k[0]].get("a"):
            continue
        p = punkte(K, k, 20)
        innen = p[2:-2] if len(p) > 6 else p[1:-1]
        q = [(x * s + tx, y * s + ty) for x, y in innen]
        if not q or not all(3 <= a < W - 3 and 3 <= b < H - 3 for a, b in q):
            continue
        f = [farbe_bei(A, a, b) for a, b in q]
        g, v = f.count("gold") / len(q), f.count("violett") / len(q)
        werte[(k[0], k[1])] = max(g, v)
        if v > g:
            violett.add((k[0], k[1]))
    sicher = {e for e, v in werte.items() if v >= 0.7}
    # Startkante liegt oft unter dem Klassensymbol: zählt, wenn ihr Nachbar sicher verteilt ist
    nb = {}
    for a, b in sicher:
        nb.setdefault(a, set()).add(b)
        nb.setdefault(b, set()).add(a)
    for a, b in list(werte):
        if start in (a, b):
            anderer = b if a == start else a
            if anderer in nb:
                sicher.add((a, b))

    def erreichbar(kanten_menge):
        g = {}
        for a, b in kanten_menge:
            g.setdefault(a, set()).add(b)
            g.setdefault(b, set()).add(a)
        seen, q = {start}, deque([start])
        while q:
            x = q.popleft()
            for y in g.get(x, ()):
                if y not in seen:
                    seen.add(y)
                    q.append(y)
        return seen, g

    seen, g = erreichbar(sicher)
    # Abgetrennte Teile anbinden: Ein verteilter Baum ist immer zusammenhängend. Liegt das Leuchten
    # eines Knotens über einem Linienstück, fehlt dort eine Kante. Der billigste Weg (höchster
    # Goldanteil, höchstens 4 Kanten) zum abgetrennten Teil wird ergänzt.
    alle = {}
    for e, v in werte.items():
        alle.setdefault(e[0], []).append((e[1], v))
        alle.setdefault(e[1], []).append((e[0], v))

    for _ in range(20):
        teile = {x for e in sicher for x in e} - seen
        if not teile:
            break
        kosten = {x: (0.0, 0, None) for x in seen}
        heap = [(0.0, 0, x) for x in seen]
        heapq.heapify(heap)
        treffer = None
        while heap:
            c, n, x = heapq.heappop(heap)
            if c > kosten[x][0]:
                continue
            if x in teile:
                treffer = x
                break
            if n >= 4:
                continue
            for y, v in alle.get(x, ()):
                cy = c + 1.1 - v
                if y not in kosten or cy < kosten[y][0]:
                    kosten[y] = (cy, n + 1, x)
                    heapq.heappush(heap, (cy, n + 1, y))
        if treffer is None:
            break
        x = treffer
        while kosten[x][2] is not None:
            vor = kosten[x][2]
            sicher.add((vor, x))
            x = vor
        seen, g = erreichbar(sicher)
    # Kurze Endstücke (z. B. zu einem Notable) verschwinden oft unter den Knotenrahmen:
    # zu 65 % farbig und am verbundenen Baum hängend reicht (gemessen an Guide-Bildern: echte ≥ 0,7, Fehlgriffe ≤ 0,6).
    for _ in range(3):
        dazu = {e for e, v in werte.items() if v >= 0.65 and e not in sicher and ((e[0] in seen) != (e[1] in seen))}
        if not dazu:
            break
        sicher |= dazu
        seen, g = erreichbar(sicher)
    abgetrennt = {x for e in sicher for x in e} - seen
    # Andersfarbige Wege sind normale Punkte (keine Waffensets), daher keine eigene Art
    return sorted(seen - {start}), len(werte), sorted(abgetrennt), {}


def main():
    daten = json.load(open(sys.argv[1], encoding="utf-8"))
    bild = Image.open(sys.argv[2]).convert("RGB")
    start = sys.argv[3]
    kanten = daten["kanten"]
    grob, fein = ausrichten(daten, kanten, bild.convert("L"))
    if grob[0] < 0.09 or fein[0] < 0.12:
        print(json.dumps({"fehler": "Im Screenshot wurde kein Passivbaum erkannt. Bitte den Baum im Spiel "
                                    "öffnen (P) und den ganzen Bildschirm oder den Baumbereich aufnehmen.",
                          "guete": [grob[0], fein[0]]}))
        return
    _, s, tx, ty = fein
    A = np.asarray(bild).astype(np.int32)
    knoten, n_kanten, abgetrennt, arten = erkennen(daten, kanten, A, s, tx, ty, start)
    H, W = A.shape[:2]
    bereich = [(0 - tx) / s, (0 - ty) / s, (W - tx) / s, (H - ty) / s]
    print(json.dumps({"knoten": knoten, "arten": arten, "bereich": bereich, "massstab": s, "guete": [grob[0], fein[0]],
                      "kanten_im_bild": n_kanten, "abgetrennt": abgetrennt}))


if __name__ == "__main__":
    main()
