"""Draws the app's own backgrounds: stone slabs, ledges and arches as a relief with light and shadow.

Everything is computed from height maps and noise, no game image is used. Needs numpy, scipy and Pillow from _app/.venv:
    .venv/Scripts/python.exe tools/build_frames.py [Name …]      # without a name: all
Output: static/frames/*.webp. Slots, dimmed icons and labels come from CSS and HTML.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, zoom

APP = Path(__file__).resolve().parent.parent
ZIEL = APP / "static" / "frames"
SS = 2  # calculate at twice the size, then scale down: clean edges


# --- Basics -------------------------------------------------------------------------------------------

class Flaeche:
    """Height map, colour and gloss of a drawing surface (coordinates in target pixels)."""

    def __init__(self, b: int, h: int, farbe, seed: int):
        self.b, self.h, self.rng = b, h, np.random.default_rng(seed)
        self.y, self.x = np.mgrid[0:h * SS, 0:b * SS].astype(np.float32) / SS
        self.hoehe = np.zeros((h * SS, b * SS), np.float32)
        self.farbe = np.ones((h * SS, b * SS, 3), np.float32) * np.array(farbe, np.float32)
        self.glanz = np.full((h * SS, b * SS), .05, np.float32)
        self.leuchten = np.zeros((h * SS, b * SS, 3), np.float32)

    def rauschen(self, groesse: float, oktaven: int = 5, strecken=(1, 1)) -> np.ndarray:
        out, gew, summe = np.zeros_like(self.hoehe), 1.0, 0.0
        for _ in range(oktaven):
            n = (max(2, int(self.h / (groesse * strecken[0])) + 2), max(2, int(self.b / (groesse * strecken[1])) + 2))
            r = zoom(self.rng.normal(size=n), (out.shape[0] / n[0], out.shape[1] / n[1]), order=3)[:out.shape[0], :out.shape[1]]
            out[:r.shape[0], :r.shape[1]] += gew * r
            summe, gew, groesse = summe + gew, gew * .55, groesse / 2.1
            if groesse < 1:
                break
        return out / summe

    # Distance to shapes, negative inside
    def rechteck(self, x0, y0, x1, y1, r=0.0):
        qx, qy = np.abs(self.x - (x0 + x1) / 2) - (x1 - x0) / 2 + r, np.abs(self.y - (y0 + y1) / 2) - (y1 - y0) / 2 + r
        return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r

    def kreis(self, cx, cy, r):
        return np.hypot(self.x - cx, self.y - cy) - r

    def strecke(self, x0, y0, x1, y1):
        dx, dy = x1 - x0, y1 - y0
        t = np.clip(((self.x - x0) * dx + (self.y - y0) * dy) / (dx * dx + dy * dy + 1e-6), 0, 1)
        return np.hypot(self.x - x0 - t * dx, self.y - y0 - t * dy)

    def spitzbogen(self, x0, y0, x1, y1, spitze=.62):
        """Gothic arch: straight at the bottom, two circles at the top. spitze: larger = flatter."""
        b = x1 - x0
        r = b * (spitze + .28)
        hoch = np.sqrt(max(r * r - (r - b / 2) ** 2, 1))
        ky = y0 + hoch
        bogen = np.maximum(self.kreis(x0 + r, ky, r), self.kreis(x1 - r, ky, r))
        return np.maximum(np.where(self.y < ky, bogen, np.abs(self.x - (x0 + x1) / 2) - b / 2), self.y - y1)

    # Shapes into the relief
    def vertiefen(self, d, tief, kante=2.0):
        self.hoehe -= tief / (1 + np.exp(np.clip(d / kante * 2.2, -30, 30)))

    def leiste(self, d, breite, hoch, farbe=None, glanz=.35):
        p = np.exp(-(d / breite) ** 2 * 2)
        self.hoehe += hoch * p
        if farbe is not None:
            self.faerben(p, farbe, glanz)

    def faerben(self, maske, farbe, glanz=None):
        m = np.clip(maske, 0, 1)
        self.farbe += (np.array(farbe, np.float32) - self.farbe) * m[..., None]
        if glanz is not None:
            self.glanz += (glanz - self.glanz) * m

    def leuchte(self, maske, farbe):
        self.leuchten += np.clip(maske, 0, None)[..., None] * np.array(farbe, np.float32)

    def riss(self, x, y, winkel, laenge, breite=1.2, tief=2.2, aeste=2):
        """Irregular crack made of short segments. Returns the mask."""
        m, px, py = np.zeros_like(self.hoehe), x, y
        for i in range(max(2, int(laenge / 11))):
            winkel += self.rng.normal(0, .38)
            nx, ny = px + np.cos(winkel) * 11, py + np.sin(winkel) * 11
            br = breite * (1 - i * 11 / laenge * .75)
            m = np.maximum(m, np.exp(-(self.strecke(px, py, nx, ny) / max(br, .4)) ** 2))
            if aeste and self.rng.random() < .2:
                m = np.maximum(m, self.riss(nx, ny, winkel + self.rng.choice([-1, 1]) * .8, laenge * .4, breite * .7, 0, aeste - 1))
            px, py = nx, ny
        if tief:
            self.hoehe -= tief * m
        return m

    def licht(self, staerke=1.0, umgebung=.34, dunkel=.55) -> np.ndarray:
        gy, gx = np.gradient(self.hoehe * SS * staerke)
        n = np.dstack([-gx, -gy, np.ones_like(gx)])
        n /= np.linalg.norm(n, axis=2, keepdims=True)
        l = np.array([-.42, -.62, .66]); l /= np.linalg.norm(l)
        hv = l + np.array([0, 0, 1.0]); hv /= np.linalg.norm(hv)
        diff, spek = np.clip(n @ l, 0, 1), np.clip(n @ hv, 0, 1) ** 26
        mulde = np.clip((gaussian_filter(self.hoehe, 7 * SS) - self.hoehe) / 5, -.3, 1)  # darker corners and recesses
        bild = self.farbe * (umgebung + diff * .95)[..., None] * (1 - dunkel * np.clip(mulde, 0, 1))[..., None]
        bild += (spek * self.glanz)[..., None] * (self.farbe * .6 + 60)
        return bild + self.leuchten

    def speichern(self, name: str, bild: np.ndarray, alpha=None, guete=86) -> None:
        bild = np.clip(bild, 0, 255)
        if alpha is not None:
            bild = np.dstack([bild, np.clip(alpha, 0, 1) * 255])
        im = Image.fromarray(bild.astype(np.uint8)).resize((self.b, self.h), Image.LANCZOS)
        ZIEL.mkdir(parents=True, exist_ok=True)
        im.save(ZIEL / f"{name}.webp", quality=guete, method=6)
        print(f"{name}: {self.b}x{self.h}, {(ZIEL / f'{name}.webp').stat().st_size // 1024} KB")


BRONZE, GOLD = (126, 96, 58), (190, 146, 74)


def rand_vignette(f: Flaeche, staerke=.62) -> np.ndarray:
    u, v = f.x / f.b * 2 - 1, f.y / f.h * 2 - 1
    return 1 - staerke * np.clip((np.abs(u) ** 3.2 + np.abs(v) ** 3.2) / 1.5, 0, 1)


# --- Stash tabs ------------------------------------------------------------------------------------------
# stone (base colour), accent (veins, glow), motif
REITER = {
    "currency": ((74, 72, 66), (150, 130, 90), "platte"), "essence": ((64, 66, 92), (110, 120, 200), "kristall"),
    "runes": ((62, 78, 82), (90, 150, 170), "platte"), "kalguuran-runes": ((52, 68, 88), (80, 150, 230), "adern"),
    "soul-cores": ((84, 70, 60), (170, 110, 70), "stufen"), "idols": ((60, 78, 76), (90, 150, 140), "stufen"),
    "ancient-augments": ((62, 76, 82), (190, 120, 60), "stufen"), "fragments": ((82, 72, 56), (170, 130, 70), "strahlen"),
    "delirium": ((80, 82, 82), (170, 175, 180), "spiegel"), "ritual": ((78, 62, 56), (190, 40, 34), "ritual"),
    "breach-catalysts": ((72, 65, 76), (140, 80, 170), "ranken"), "breach-wombgifts": ((68, 63, 72), (120, 170, 60), "ranken"),
    "expedition": ((56, 66, 68), (70, 170, 190), "tafel"), "abyss": ((52, 56, 46), (120, 190, 60), "abgrund"),
}


def mulden(f: Flaeche, slots: list[dict], luft=10.0) -> np.ndarray:
    """Distance to the shared recess of all slots: follows their outline, slots close to each other merge."""
    d = np.full_like(f.hoehe, 1e3)
    for s in slots:
        x0, y0, x1, y1 = s["x"] / 100 * f.b, s["y"] / 100 * f.h, (s["x"] + s["w"]) / 100 * f.b, (s["y"] + s["h"]) / 100 * f.h
        d = np.minimum(d, f.rechteck(x0 - luft, y0 - luft, x1 + luft, y1 + luft, 4))
    return d


def zeilen(slots: list[dict], h: int) -> list[float]:
    """Centre of the gaps between rows that are clearly apart."""
    r = sorted((s["y"] / 100 * h, (s["y"] + s["h"]) / 100 * h) for s in slots)
    out, unten = [], r[0][1]
    for o, u in r[1:]:
        if o - unten > h * .03:
            out.append((unten + o) / 2)
        unten = max(unten, u)
    return out


def lager(tab: dict) -> None:
    stein, akzent, motiv = REITER[tab["id"]]
    b = 880
    h = round(b / tab["seitenverhaeltnis"])
    f = Flaeche(b, h, stein, sum(map(ord, tab["id"])))
    fein, grob = f.rauschen(9, 4), f.rauschen(150, 5)
    meissel = f.rauschen(20, 4, (2.6, .5) if motiv != "kristall" else (2.4, .6))
    # base plate with a chipped edge
    rand = f.rechteck(9, 9, b - 9, h - 9, 5) + f.rauschen(30, 4) * 4.2
    f.vertiefen(-rand, 12, 2.2)
    f.hoehe += grob * 3.2 + meissel * .8 + fein * .75
    f.farbe *= (1 + grob * .13 + fein * .07 + meissel * .05)[..., None]
    f.faerben(np.clip(f.rauschen(46, 5) * .16, 0, .1), akzent)
    f.faerben(np.clip(f.rauschen(70, 5) * .5, 0, .34), [c * .55 for c in stein])
    innen = f.rechteck(24, 24, b - 24, h - 24, 3)
    f.leiste(innen, 2.6, 2.2)
    f.leiste(innen + 6, 1.3, 1.1)
    cx, cy = b / 2, h / 2
    r, w = np.hypot(f.x - cx, f.y - cy), np.arctan2(f.y - cy, f.x - cx)
    frei = np.clip(-innen / 30, 0, 1)
    if motiv == "kristall":
        for _ in range(16):
            x, y = f.rng.uniform(60, b - 60), f.rng.uniform(40, h - 40)
            wi = f.rng.normal(-1.3, .35); l = f.rng.uniform(50, 150)
            d = f.strecke(x, y, x + np.cos(wi) * l, y + np.sin(wi) * l)
            f.hoehe += np.clip(1 - d / f.rng.uniform(9, 22), 0, 1) * 5
        f.leuchte(np.clip(1 - f.y / h * 2.6, 0, 1) ** 2 * .9, (16, 18, 36))
    elif motiv in ("adern", "ritual"):
        m = np.zeros_like(f.hoehe)
        for i in range(13 if motiv == "adern" else 18):
            s = f.rng.integers(4)
            x, y = [(f.rng.uniform(0, b), 14), (f.rng.uniform(0, b), h - 14), (14, f.rng.uniform(0, h)), (b - 14, f.rng.uniform(0, h))][s]
            m = np.maximum(m, f.riss(x, y, np.arctan2(cy - y, cx - x) + f.rng.normal(0, .5), f.rng.uniform(90, 240), 1.6, 3))
        g = gaussian_filter(m, 5 * SS)
        f.leuchte(m * .34 + g * .5, akzent)
    if motiv == "ritual":
        for rad in (150, 262, 345):
            d = np.abs(r - rad) + f.rauschen(22, 3) * 2
            f.leiste(d, 2.2, -1.8)
            f.leuchte(np.exp(-(d / 2.5) ** 2) * .13 * frei, akzent)
        for i in range(7):
            a = i * 2 * np.pi / 7 - np.pi / 2; a2 = a + 3 * 2 * np.pi / 7
            f.leiste(f.strecke(cx + 262 * np.cos(a), cy + 262 * np.sin(a), cx + 262 * np.cos(a2), cy + 262 * np.sin(a2)), 1.6, -1.2)
    elif motiv == "strahlen":
        f.hoehe += np.sign(np.sin(w * 16)) * np.exp(-((r - 170) / 70) ** 2) * 1.2
        for rad in (92, 104, 250, 258):
            f.leiste(np.abs(r - rad), 2, 1.5)
    elif motiv == "spiegel":
        u = np.abs(f.x - cx)
        for k in range(5):
            d = np.abs(np.hypot(u - 62 - k * 34, f.y - cy + 120 - k * 58) - 66 - k * 15)
            f.leiste(d, 3.4, 1.7)
        f.leiste(u - 46, 2.2, 1.2)
    elif motiv == "ranken":
        for s in (-1, 1):
            for k in range(6):
                x, y, wi = (b - 16 if s > 0 else 16), h * (.12 + k * .155), (np.pi if s > 0 else 0)
                for i in range(15):
                    wi += f.rng.normal(0, .34); nx, ny = x + np.cos(wi) * 11, y + np.sin(wi) * 11
                    d = f.strecke(x, y, nx, ny); br = 6.5 * (1 - i / 16)
                    f.hoehe += np.clip(1 - (d / br) ** 2, 0, 1) * .55 * br
                    f.faerben(np.clip(1 - (d / br) ** 2, 0, 1) * .5, [c * .55 + 20 for c in akzent] if tab["id"] == "breach-catalysts" else (92, 52, 70))
                    x, y = nx, ny
        f.leuchte(np.exp(-(r / (b * .34)) ** 2) * .07, akzent)
    elif motiv == "abgrund":
        f.leuchte(np.exp(-(np.hypot((f.x - cx) / 1.1, f.y - h * .46) / (b * .24)) ** 2) * (.26 + f.rauschen(16, 4) * .07), akzent)
        for i in range(26):
            a = i / 26 * 2 * np.pi
            f.riss(cx + 130 * np.cos(a), h * .46 + 130 * np.sin(a), a + f.rng.normal(0, .3), f.rng.uniform(60, 170), 2.2, -1.8, 1)
        for x in (26, b - 26):
            for y in (26, h - 26):
                d = f.kreis(x, y, 5); f.hoehe += np.clip(1 - (d + 5) / 9, 0, 1) * 5
                f.leuchte(np.exp(-((d + 5) / 5) ** 2) * .9 + np.exp(-((d + 5) / 20) ** 2) * .16, akzent)
    if motiv in ("stufen", "platte") and tab["id"] != "currency":
        for m in zeilen(tab["slots"], h):
            fuge = np.where(innen < 0, np.abs(f.y - m + f.rauschen(60, 2) * 1.5), 99)
            f.leiste(fuge, 2.4, -3.4)
            f.leiste(np.where(innen < 0, np.abs(f.y - m - 4.5), 99), 1.8, 2.2)
        if motiv == "stufen":
            for s in (0, 1):
                for k in range(7):
                    d = f.rechteck(34 + s * (b - 108) + k * 4 * (1 - 2 * s), h * .5 - 150 + k * 17, 72 + s * (b - 108), h * .5 + 150 - k * 17, 2)
                    f.leiste(d, 1.4, 1.2)
    if motiv == "tafel":
        d = f.rechteck(34, 22, b - 34, h * .245, 4)
        f.vertiefen(d, 5, 2); f.leiste(d, 3.2, 3, (54, 92, 104), .5); f.leiste(d + 12, 1.4, 1.4, (60, 110, 124), .4)
        f.leuchte(np.exp(-((d + 12) / 7) ** 2) * .1 + np.where(d < 0, .05, 0), akzent)
        zx, zy = f.x / 38, f.y / 33
        hexa = np.abs(((zx + np.floor(zy) % 2 * .5) % 1) - .5) + np.abs((zy % 1) - .5) * .7
        f.hoehe += np.where(d > 14, np.clip((hexa - .42) * 7, 0, 1) * -1.5, 0)
    d = mulden(f, [s for s in tab["slots"] if s["art"] != "zelle"])  # recess with a fine ledge around the slots
    f.vertiefen(d, 3.4, 1.4)
    f.leiste(d, 1.7, 2.4, [c * 1.25 for c in stein], .25)
    f.farbe *= (1 - .34 / (1 + np.exp(np.clip(d, -30, 30))))[..., None]
    if tab["id"] == "breach-wombgifts":
        z = [s for s in tab["slots"] if s["art"] == "zelle"]
        d = f.rechteck(min(s["x"] for s in z) / 100 * b - 4, min(s["y"] for s in z) / 100 * h - 4,
                       max(s["x"] + s["w"] for s in z) / 100 * b + 4, max(s["y"] + s["h"] for s in z) / 100 * h + 4, 3)
        f.leiste(d, 2.4, 3, (104, 140, 40), .6); f.leuchte(np.exp(-(d / 7) ** 2) * .22, akzent)
    for s in (0, 1):  # corner fittings
        for t in (0, 1):
            ex, ey = 24 + s * (b - 48), 24 + t * (h - 48)
            for rad, hoch in ((16, 4), (9, 4), (2, 3)):
                f.leiste(np.where((np.abs(f.x - ex) < 17) & (np.abs(f.y - ey) < 17), np.abs(np.abs(f.x - ex) + np.abs(f.y - ey) - rad), 99), 1.5, hoch, BRONZE, .4)
    f.speichern(f"stash-{tab['id']}", f.licht(1.0) * rand_vignette(f)[..., None] * .86)


# --- Game windows: character, inventory, skills ---------------------------------------------------------

STEIN = (66, 62, 56)


def grund(b: int, h: int, seed: int) -> Flaeche:
    f = Flaeche(b, h, STEIN, seed)
    grob, fein = f.rauschen(120, 5), f.rauschen(8, 4)
    f.hoehe += grob * 2.6 + fein * .42 + f.rauschen(22, 4, (2.4, .5)) * .5
    f.farbe *= (1 + grob * .14 + fein * .08)[..., None]
    return f


def banner(f: Flaeche, hoch: float, schild=(.31, .69), schild_y=None) -> None:
    """Head of the window: two wings in relief, a halo with embers, a golden title plate."""
    cx, oben = f.b / 2, f.y < hoch + 2
    y0, y1 = schild_y or (hoch * .61, hoch * .955)
    d = f.rechteck(6, 6, f.b - 6, hoch, 4)
    f.vertiefen(d, 7, 2)
    f.farbe *= np.where(d < 0, .72, 1)[..., None]
    w, r = np.arctan2(f.y - y0, f.x - cx), np.hypot(f.x - cx, f.y - y0)
    strahl = np.clip(np.cos(w * 22), 0, 1) ** 3 * np.exp(-((r - hoch * .62) / (hoch * .42)) ** 2) * (f.y < y0 + 6) * oben
    f.hoehe += strahl * 4
    f.leiste(np.where(oben & (f.y < y0), np.abs(r - hoch * .50), 99), 2.2, 3, BRONZE, .4)
    f.leiste(np.where(oben & (f.y < y0), np.abs(r - hoch * .55), 99), 1.2, 2, BRONZE, .3)
    schwinge = np.zeros_like(f.hoehe)
    for s in (-1, 1):
        for reihe, (n, laenge, dick) in enumerate(((11, f.b * .33, 11.5), (9, f.b * .22, 10), (7, f.b * .13, 8.5))):
            for k in range(n):
                px, py = cx + s * f.b * .075, y0 + 4 - reihe * 5
                wi = -.04 - k * (.105 + reihe * .02); l = laenge * (1 - k * .052)
                m = np.zeros_like(f.hoehe)
                for i in range(12):
                    a = wi + (i / 12) * .55 - .16; nx, ny = px + s * np.cos(a) * l / 12, py + np.sin(a) * l / 12
                    br = dick * (1.06 - (i / 12) ** 3 * .75)
                    q = f.strecke(px, py, nx, ny)
                    m = np.maximum(m, np.sqrt(np.clip(1 - (q / br) ** 2, 0, 1)) * (4.4 + reihe * 1.7 - k * .12) - np.exp(-(q / .9) ** 2) * .9)
                    px, py = nx, ny
                schwinge = np.where(m > .15, np.maximum(schwinge * .82, m), schwinge)
    schwinge *= oben & (d < -2)
    f.hoehe += schwinge
    f.faerben(np.clip(schwinge / 5, 0, .75), (122, 115, 105), .22)
    glut = np.exp(-(np.hypot((f.x - cx) / 2.1, f.y - y0 + 4) / (hoch * .30)) ** 2) * (d < 0)
    f.leuchte(glut * (.5 + np.clip(f.rauschen(13, 4) * .35, -.2, .5)), (170, 96, 24))
    k = f.kreis(cx, y0 - hoch * .26, hoch * .085)  # keystone
    f.hoehe += np.sqrt(np.clip(-k, 0, None) * 5) * .9
    f.leiste(k, 2, 3.2, GOLD, .7)
    f.faerben(np.clip(-k / 4, 0, 1), (96, 24, 16), .9)
    titelschild(f, f.b * schild[0], y0, f.b * schild[1], y1)
    f.leiste(np.abs(f.y - hoch - 3), 2.4, 3.4, BRONZE, .4)


def titelschild(f: Flaeche, x0, y0, x1, y1) -> None:
    m = (y0 + y1) / 2
    d = f.rechteck(x0, y0, x1, y1, 5)
    for x in (x0, x1):
        d = np.minimum(d, f.kreis(x, m, (y1 - y0) * .36))
    innen = np.clip(-d / 2, 0, 1)
    f.hoehe = f.hoehe * (1 - innen) + innen * (5 + f.rauschen(12, 4) * .9)
    f.faerben(innen, (176, 138, 68), .55)
    f.farbe *= (1 + innen * f.rauschen(20, 4) * .16)[..., None]
    f.leiste(d, 2.6, 3.6, (206, 160, 84), .8)
    f.leiste(d + 7, 1.2, -1.8, (96, 68, 30))


def saeule(f: Flaeche, x, y0, y1, breite) -> None:
    u = f.x - x
    drin = (f.y > y0) & (f.y < y1)
    f.hoehe += np.sqrt(np.clip(1 - (u / breite) ** 2, 0, 1)) * breite * .55 * drin
    f.hoehe -= np.clip(np.cos(u / breite * np.pi * 3.2), 0, 1) * 1.4 * drin * (np.abs(u) < breite)
    for y, hoch, b in ((y0, 5, 1.5), (y0 + 9, 4, 1.3), (y1 - 9, 4, 1.3), (y1, 5, 1.5)):
        f.leiste(f.rechteck(x - breite * b, y - 3, x + breite * b, y + 3, 2), 2.2, hoch, (112, 100, 80), .25)


def platte(f: Flaeche, x0, y0, x1, y1, spitz=0, tief=5.5) -> None:
    """Recessed row. spitz: -1 left, 1 right with an arched end, 2 on both sides."""
    d = f.rechteck(x0, y0, x1, y1, 3)
    h = y1 - y0
    for s, x in ((-1, x0), (1, x1)):
        if spitz in (s, 2):
            mitte = np.maximum(f.kreis(x - s * h * .25, y0 + h * 1.02, h * 1.05), f.kreis(x - s * h * .25, y1 - h * 1.02, h * 1.05))
            d = np.minimum(d, mitte)
    f.vertiefen(d, tief, 1.5)
    f.farbe *= (1 - .6 / (1 + np.exp(np.clip(d * 1.2, -30, 30))))[..., None]
    f.leiste(d, 1.7, 2.8, BRONZE, .4)


def bogenfeld(f: Flaeche, x0, y0, x1, y1, wert_y) -> None:
    d = f.spitzbogen(x0 + 8, y0 + 6, x1 - 8, y1 - 4)
    f.vertiefen(d, 5, 1.6)
    f.farbe *= (1 - .46 / (1 + np.exp(np.clip(d, -30, 30))))[..., None]
    f.leiste(d, 2.2, 3.4, (104, 88, 62), .3)
    f.leiste(d + 8, 1.2, 1.6)
    for s in (0, 1):  # spandrel with a small circle
        k = f.kreis((x0 + 20) if not s else (x1 - 20), y0 + 20, 8)
        f.leiste(k, 1.5, 2); f.leiste(k + 4.5, 1.2, 1.4)
    f.leiste(f.rechteck(x0 + 1, y0, x1 - 1, y1, 2), 1.8, 2.6)
    platte(f, x0 + 20, wert_y - 17, x1 - 20, wert_y + 17, 0, 4)


def rahmen_aussen(f: Flaeche) -> None:
    for a, hoch, farbe in ((2, 5, (84, 70, 48)), (8, 2.2, None)):
        f.leiste(f.rechteck(a, a, f.b - a, f.h - a, 4), 2.6 if farbe else 1.3, hoch, farbe)


def fenster_charakter() -> None:
    f = grund(879, 786, 11)
    banner(f, 118)
    f.leiste(f.rechteck(12, 126, 867, 280, 3), 2.2, 3.2, BRONZE, .35)
    for x in (44, 835):
        saeule(f, x, 138, 270, 15)
    platte(f, 330, 134, 549, 163, 2, 5)
    for y in (186, 218, 250):
        platte(f, 84, y - 14, 344, y + 14, 1)
        platte(f, 536, y - 14, 796, y + 14, -1)
    d = f.rechteck(378, 168, 509, 277, 3)
    f.vertiefen(d, -3, 1.5); f.leiste(d, 2.4, 3.4, BRONZE, .45)
    d = f.rechteck(388, 179, 500, 266, 2)
    f.vertiefen(d, 9, 1.6); f.leiste(d - 2, 2.4, 3.6, GOLD, .7); f.faerben(np.clip(-d, 0, 1), (12, 11, 10), 0)
    for i in range(4):
        bogenfeld(f, 48 + i * 197, 290, 242 + i * 197, 432, 401)
    for i in range(3):
        bogenfeld(f, 139 + i * 207, 440, 333 + i * 207, 566, 542)
    for x in (92, 787):
        f.leiste(f.kreis(x, 503, 30), 2.2, 2.8); f.leiste(f.kreis(x, 503, 21), 1.4, 1.8)
        for k in range(4):
            a = k * np.pi / 2 + np.pi / 4
            f.leiste(f.kreis(x + 12 * np.cos(a), 503 + 12 * np.sin(a), 9), 1.2, 1.6)
    f.leiste(f.rechteck(40, 574, 839, 776, 3), 2.2, 3, BRONZE, .3)
    platte(f, 330, 579, 549, 604, 2, 4)
    for x in (112, 490):
        for y in (651, 728):
            platte(f, x + 31, y - 22, x + 316, y + 22, 1, 5)
            k = f.kreis(x, y, 28)
            f.vertiefen(k, 4, 1.6); f.faerben(np.clip(-k / 2, 0, 1) * .8, (26, 24, 22), .1)
            f.leiste(k, 2.8, 4.4, (134, 110, 72), .5); f.leiste(k + 5, 1.2, 1.8)
    rahmen_aussen(f)
    f.speichern("character", f.licht(.95) * rand_vignette(f, .4)[..., None] * .80, guete=88)


def fenster_inventar() -> None:
    f = grund(875, 786, 23)
    banner(f, 118)
    slots = [dict(zip("xywh", v)) for v in json.loads((APP / "static/layout/inventory.json").read_text(encoding="utf-8"))["slots"].values()]
    feld = f.rechteck(26, 130, 849, 772, 6) + f.rauschen(34, 4) * 2.4
    f.vertiefen(feld, -5, 2.4)
    f.farbe *= np.where(feld < 0, 1.12, .8)[..., None]
    for x in (54, 821):
        saeule(f, x, 150, 752, 13)
    b = f.spitzbogen(268, 134, 607, 752, .72)
    m = mulden(f, slots, 7)
    f.leiste(np.where(m > 4, b, 99), 2.8, 3.4); f.leiste(np.where(m > 4, b - 12, 99), 1.6, 2)
    for x in (300, 575):  # halos
        r, w = np.hypot(f.x - x, f.y - 196), np.arctan2(f.y - 196, f.x - x)
        z = np.exp(-((r - 40) / 9) ** 2) * (.6 + .4 * np.cos(w * 24))
        f.hoehe += z * 2.4; f.leiste(r - 27, 2, 3, GOLD, .6)
        f.faerben(z * .5, (150, 112, 50), .4); f.leuchte(np.exp(-(r / 30) ** 2) * .22, (150, 100, 30))
    for s in (0, 1):  # laurel at the bottom
        for k in range(13):
            a = np.pi * (.60 + k * .052); x, y = 168 + s * 539 + (1 - 2 * s) * 92 * np.cos(a), 640 + 98 * np.sin(a) - 30
            for q in (-1, 1):
                wi = (a + np.pi / 2 + q * .62) if not s else (np.pi - a - np.pi / 2 - q * .62)
                d = f.strecke(x, y, x + 17 * np.cos(wi), y + 17 * np.sin(wi))
                f.hoehe += np.clip(1 - (d / 4.6) ** 2, 0, 1) * 2.6
    f.vertiefen(m, 6, 1.6); f.leiste(m, 2, 3.2, (104, 86, 58), .35)
    f.farbe *= (1 - .5 / (1 + np.exp(np.clip(m, -30, 30))))[..., None]
    rahmen_aussen(f)
    f.speichern("inventory", f.licht(.95) * rand_vignette(f, .42)[..., None] * .78, guete=88)


SOCKEL = (18.16, 32.12, 44.27, 56.41, 68.67, 80.59)  # centres of the six sockets in percent, like SOCKEL_X in skills.js


def fenster_skills() -> None:
    f = grund(881, 237, 31)
    banner(f, 118)
    f.leiste(f.rechteck(12, 126, 869, 210, 3), 2.2, 3, BRONZE, .35)
    for x in (70, 811):
        f.leiste(f.kreis(x, 168, 28), 2.4, 3.2, BRONZE, .4); f.leiste(f.kreis(x, 168, 18), 1.4, 2)
    platte(f, 160, 136, 721, 200, 2, 6)
    f.leiste(np.abs(f.y - 219), 2, 2.6)
    for x in (4, 877):
        f.leiste(np.abs(f.x - x), 2.6, 4, (84, 70, 48))
    f.speichern("skills-header", f.licht(.95) * .80, guete=88)
    f = grund(881, 198, 37)
    f.leiste(f.rechteck(60, 5, 821, 172, 2), 1.8, 2.6, BRONZE, .3)
    oben = f.rechteck(64, 9, 817, 72, 1)
    f.vertiefen(oben, -2.5, 1.2)
    platte(f, 131, 10, 192, 70, 0, 5)
    platte(f, 585, 20, 750, 60, 0, 4)
    kette = f.rechteck(80, 80, 801, 166, 4)
    f.vertiefen(kette, 4, 1.6); f.farbe *= np.where(kette < 0, .7, 1)[..., None]
    for i, p in enumerate(SOCKEL):
        x = p / 100 * 881
        k = f.kreis(x, 122, 43 if not i else 36)
        f.vertiefen(k, 5, 1.6); f.faerben(np.clip(-k / 3, 0, 1) * .75, (20, 16, 12), .05)
        f.leiste(k, 2.8 if not i else 2, 4.6 if not i else 3, GOLD if not i else (104, 84, 54), .6 if not i else .3)
        if i:
            f.leiste(f.kreis(x, 122, 29), 1.1, 1.5)
            v = f.strecke(SOCKEL[i - 1] / 100 * 881 + (45 if i == 1 else 38), 122, x - 38, 122)
            f.leiste(v, 3, 3, (104, 84, 54), .4)
    for x in (4, 877):
        f.leiste(np.abs(f.x - x), 2.6, 4, (84, 70, 48))
    f.speichern("skills-row", f.licht(.95) * .80, guete=88)


# --- Vector graphics: symbols and outlines -----------------------------------------------------------------

def svg(name: str, inhalt: str, farben=("#e9dcc0", "#8f7a56"), feld=48) -> None:
    ZIEL.mkdir(parents=True, exist_ok=True)
    (ZIEL / f"{name}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {feld} {feld}"><defs><linearGradient id="v" x1="0" y1="0" x2=".3" y2="1">'
        f'<stop offset="0" stop-color="{farben[0]}"/><stop offset="1" stop-color="{farben[1]}"/></linearGradient></defs>'
        f'<g fill="url(#v)" stroke-linejoin="round" stroke-linecap="round">{inhalt}</g></svg>\n', encoding="utf-8")


L = 'fill="none" stroke="url(#v)" stroke-width='
WERTE = {
    "leben": ('<path d="M24 42C10 31 5 24 5 16.500 5 10 10 6 15.500 6c3.700 0 6.700 2 8.500 5 1.800-3 4.800-5 8.500-5C38 6 43 10 43 16.500 43 24 38 31 24 42z"/><path d="M13 14c1-2 2.500-3 4.500-3" fill="none" stroke="#fff6" stroke-width="2.500"/>', ("#f08a7c", "#8e2a24")),
    "es": ('<path d="M24 4l17 6v13c0 10-7 17-17 21C14 40 7 33 7 23V10z"/><path d="M24 10l11 4v9c0 7-4.500 11.500-11 14.500z" fill="#0005"/>', ("#a6ece8", "#2f7f86")),
    "mana": ('<path d="M24 4c7 10 12 17 12 24a12 12 0 01-24 0c0-7 5-14 12-24z"/><path d="M18 28a6 6 0 006 6" fill="none" stroke="#fff8" stroke-width="2.500"/>', ("#9cb4ff", "#2c3f9c")),
    "spirit": (f'<circle cx="24" cy="24" r="8"/><ellipse cx="24" cy="24" rx="20" ry="7.500" transform="rotate(-32 24 24)" {L}"2.500"/><ellipse cx="24" cy="24" rx="20" ry="7.500" transform="rotate(32 24 24)" {L}"2.500"/>', ("#ffd9a0", "#b4703c")),
    "armour": ('<path d="M14 7l5 4h10l5-4 8 5-4 10-3-1v20c-7 3-15 3-22 0V21l-3 1-4-10z"/><path d="M24 12v28M15 25h18M16 33h16" fill="none" stroke="#0006" stroke-width="2"/>', None),
    "evasion": (f'<path d="M43 8C27 8 14 15 10 30l-5 11 7-6c14 2 23-3 27-11l-9 1 11-6 2-4-9 0 9-4z"/><path d="M12 33C18 23 25 18 34 14" fill="none" stroke="#0006" stroke-width="2"/>', None),
    "block": ('<path d="M24 4l17 6v13c0 10-7 17-17 21C14 40 7 33 7 23V10z"/><path d="M24 9v29M11 20h26" fill="none" stroke="#0007" stroke-width="3"/>', None),
    "fire": ('<path d="M25 3c2 9 12 13 12 25 0 9-6 16-13 16S11 37 11 29c0-6 3-9 5-13 1 4 2 6 5 7-1-8 0-14 4-20z"/><path d="M24 41c-4 0-6-3-6-6 0-4 4-6 5-10 4 3 7 6 7 10s-2 6-6 6z" fill="#0006"/>', ("#ffc08a", "#b2431f")),
    "cold": (f'<g {L}"3"><path d="M24 4v40M6.700 14l34.600 20M6.700 34l34.600-20"/><path d="M18 8l6 5 6-5M18 40l6-5 6 5M8 21l7-3-1-7M40 27l-7 3 1 7M8 27l7 3-1 7M40 21l-7-3 1-7" stroke-width="2.200"/></g>', ("#cfe8ff", "#4a86b8")),
    "lightning": ('<path d="M29 3L10 27h11l-4 18 21-26H26z"/>', ("#fff0a0", "#b99524")),
    "chaos": (f'<path d="M24 24c0-3 4-4 6-1 3 5-2 10-7 10-7 0-11-7-9-13 3-8 12-11 19-7 9 5 10 17 4 24" {L}"4"/><path d="M24 24c0 3-4 4-6 1" {L}"4"/>', ("#e6b0f0", "#7d3a92")),
}
UMRISSE = {
    "weapon": '<path d="M40 5l3 3-20 22-6 2-1-1 2-6z"/><path d="M12 29l7 7-3 2-3-3-6 8-3-3 8-6-3-3z"/>',
    "offhand": '<path d="M24 5l16 5v13c0 10-7 16-16 20-9-4-16-10-16-20V10z"/>',
    "helmet": '<path d="M9 41V23C9 12 15 6 24 6s15 6 15 17v18l-9 2V30l3-6-9 2-9-2 3 6v13z"/>',
    "body": '<path d="M15 5l4 4h10l4-4 10 6-4 12-5-2v21c-7 2-13 2-20 0V21l-5 2L5 11z"/>',
    "gloves": '<path d="M7 44V28l-3-9 3-2 4 8V9c0-3 4-3 4 0v10l1-13c0-3 4-3 4 0v13l2-11c1-3 4-2 4 1l-2 13 2-7c1-2 4-1 4 1l-4 18v10z" transform="translate(6 0)"/>',
    "boots": '<path d="M10 5h13v22l14 9c4 2 5 4 5 7H10z"/><path d="M10 37h32" fill="none" stroke="#0007" stroke-width="2"/>',
    "belt": '<path d="M3 18h42v12H3z"/><path d="M17 14h14v20H17z"/><path d="M21 19h6v10h-6z" fill="#0009"/>',
    "ring": f'<circle cx="24" cy="29" r="13" {L}"5"/><path d="M24 4l7 6-3 8h-8l-3-8z"/>',
    "amulet": f'<path d="M8 4c0 14 7 20 16 24 9-4 16-10 16-24" {L}"3"/><circle cx="24" cy="34" r="9"/>',
    "flask": '<path d="M19 3h10v5l-2 3v7c7 3 10 8 10 14 0 8-6 13-13 13s-13-5-13-13c0-6 3-11 10-14v-7l-2-3z"/>',
    "charm": f'<path d="M24 3v8" {L}"3"/><path d="M24 10l12 9-4 17-8 8-8-8-4-17z"/>',
}
GEKREUZT = ('<circle cx="24" cy="24" r="22" fill="#2b241b"/><circle cx="24" cy="24" r="21" fill="none" stroke="url(#v)" stroke-width="2.500"/>'
            '<g transform="rotate(45 24 24)"><path d="M22.300 6h3.400v25h-3.400z"/><path d="M17 31h14v3H17zM22.500 34h3v8h-3z"/></g>'
            '<g transform="rotate(-45 24 24)"><path d="M22.300 6h3.400v25h-3.400z"/><path d="M17 31h14v3H17zM22.500 34h3v8h-3z"/></g>')


def symbole() -> None:
    for n, (inhalt, farben) in WERTE.items():
        svg("stat-" + ("life" if n == "leben" else n), inhalt, farben or ("#e9dcc0", "#8f7a56"))
    for n, inhalt in UMRISSE.items():
        svg("slot-" + n, inhalt, ("#3a352d", "#221f1a"))
    svg("weapon", GEKREUZT)
    print("Symbole:", len(WERTE) + len(UMRISSE) + 1)


TEILE = {"character": fenster_charakter, "inventory": fenster_inventar, "skills": fenster_skills, "symbols": symbole}


def main() -> None:
    wahl = sys.argv[1:]
    for n, bauen in TEILE.items():
        if not wahl or n in wahl:
            bauen()
    for tab in json.loads((APP / "static" / "layout" / "stash.json").read_text(encoding="utf-8"))["tabs"]:
        if not wahl or tab["id"] in wahl:
            lager(tab)


if __name__ == "__main__":
    main()
