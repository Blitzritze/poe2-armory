# -*- coding: utf-8 -*-
"""Reads allocated nodes from a screenshot of the passive tree (game or guide page).

Runs in its own environment _app\\.venv (numpy, Pillow), called by the server:
    .venv\\Scripts\\python.exe tree_image.py <compact.json> <image> <start node> [ascendancy …]
Output: JSON on stdout.

How it works: all lines of the tree are drawn at many scales and compared with the lines in the image by
cross-correlation (first roughly at 1/4 of the resolution, then finely). After that an edge counts as allocated
if its line glows gold in the image. Only nodes that are connected to the class start by allocated edges
count.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import sys
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def _fast_size(n):
    """Next size the Fourier transform is quick with: only the factors 2, 3 and 5."""
    while True:
        m = n
        for f in (2, 3, 5):
            while m % f == 0:
                m //= f
        if m == 1:
            return n
        n += 1


class Finder:
    """Where does a small image fit best into a bigger one? Cross-correlation by Fourier transform, only where it lies completely inside.
    (SciPy has the same, but is ten times as big as everything else here together.)"""

    def __init__(self, small):
        self.small, self.known = small[::-1, ::-1], {}

    def __call__(self, big):
        h, w = self.small.shape
        size = (_fast_size(big.shape[0] + h - 1), _fast_size(big.shape[1] + w - 1))
        if size not in self.known:  # in the fine search all images have the same size
            self.known = {size: np.fft.rfft2(self.small, size)}
        known = self.known.get(size)
        c = np.fft.irfft2(np.fft.rfft2(big, size) * (np.fft.rfft2(self.small, size) if known is None else known), size)
        return c[h - 1:big.shape[0], w - 1:big.shape[1]]

    def sums(self, big):
        """Sum of every section of the size of the small image."""
        h, w = self.small.shape
        s = np.zeros((big.shape[0] + 1, big.shape[1] + 1))
        s[1:, 1:] = big.cumsum(0, dtype=np.float64).cumsum(1)
        return s[h:, w:] - s[:-h, w:] - s[h:, :-w] + s[:-h, :-w]


def points(K, edge, step):
    a, b = K[edge[0]], K[edge[1]]
    ax, ay, bx, by = a["x"], a["y"], b["x"], b["y"]
    if len(edge) == 2:
        n = max(2, int(math.hypot(bx - ax, by - ay) / step))
        return [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n + 1)]
    cx, cy = edge[2], edge[3]
    r = math.hypot(ax - cx, ay - cy)
    w1, w2 = math.atan2(ay - cy, ax - cx), math.atan2(by - cy, bx - cx)
    dw = (w2 - w1 + math.pi) % (2 * math.pi) - math.pi
    n = max(2, int(abs(dw) * r / step))
    return [(cx + r * math.cos(w1 + dw * i / n), cy + r * math.sin(w1 + dw * i / n)) for i in range(n + 1)]


def line_mask(grey: Image.Image) -> np.ndarray:
    hg = grey.filter(ImageFilter.MedianFilter(15))
    return np.clip(np.asarray(grey, np.float32) - np.asarray(hg, np.float32) - 12, 0, 60) / 60


def align(data, edges, grey):
    W, H = grey.size
    L = line_mask(grey)
    gx0, gy0, gx1, gy1 = data["bounds"]
    K = data["nodes"]
    main_edges = [k for k in edges if not K[k[0]].get("a")]
    pk = [points(K, k, 40) for k in main_edges]
    # rough: 1/4 resolution, all scales, all offsets
    F = 4
    Lk = L[:H // F * F, :W // F * F].reshape(H // F, F, W // F, F).max(axis=(1, 3))
    Lz = Lk - Lk.mean()
    nL = math.sqrt(float((Lz ** 2).sum())) + 1e-9
    find = Finder(Lz)

    def at_scale(s):
        sk = s / F
        w, h = int((gx1 - gx0) * sk) + 2, int((gy1 - gy0) * sk) + 2
        im = Image.new("L", (max(w, Lk.shape[1] + 1), max(h, Lk.shape[0] + 1)), 0)
        dr = ImageDraw.Draw(im)
        for p in pk:
            dr.line([((x - gx0) * sk, (y - gy0) * sk) for x, y in p], fill=255, width=1)
        E = np.asarray(im, np.float32) / 255
        Ez = E - E.mean()
        c = find(Ez)
        e2 = find.sums(Ez ** 2)
        sc = c / (np.sqrt(np.maximum(e2, 1e-6)) * nL)
        i = np.unravel_index(int(np.argmax(sc)), sc.shape)
        return float(sc[i]), float(s), -gx0 * s - i[1] * F, -gy0 * s - i[0] * F

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:  # numpy calculates in parallel here
        rough = max(pool.map(at_scale, np.exp(np.linspace(math.log(0.03), math.log(0.4), 60))))
    # fine: full resolution around the best match
    pk = [points(K, k, 25) for k in main_edges]
    Lz = L - L.mean()
    nL = math.sqrt(float((Lz ** 2).sum())) + 1e-9
    find = Finder(Lz)
    pad = 24

    def near(f):
        s = rough[1] * f
        # the centre of the image should stay at the same place of the tree when scaling
        mx, my = (W / 2 - rough[2]) / rough[1], (H / 2 - rough[3]) / rough[1]
        tx, ty = W / 2 - mx * s, H / 2 - my * s
        im = Image.new("L", (W + 2 * pad, H + 2 * pad), 0)
        dr = ImageDraw.Draw(im)
        for p in pk:
            q = [(x * s + tx + pad, y * s + ty + pad) for x, y in p]
            if any(-pad < a < W + 2 * pad and -pad < b < H + 2 * pad for a, b in q):
                dr.line(q, fill=255, width=2)
        E = np.asarray(im, np.float32) / 255
        Ez = E - E.mean()
        c = find(Ez)
        n = math.sqrt(float((Ez ** 2).sum())) * nL + 1e-9
        i = np.unravel_index(int(np.argmax(c)), c.shape)
        return float(c[i]) / n, float(s), tx + pad - i[1], ty + pad - i[0]

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        fine = max(pool.map(near, np.arange(0.96, 1.0401, 0.004)), key=lambda x: x[0])
    return rough, fine


def colour_at(A, px, py):
    """'gold' or 'violet' (some groups of nodes have their own line colour in the guide; both mean “allocated”)
    or None, within 5×5 pixels."""
    H, W, _ = A.shape
    x0, y0 = int(round(px)), int(round(py))
    violet = False
    for oy in (-2, -1, 0, 1, 2):  # ±2 pixels: guide pages draw curves slightly differently from the official data
        for ox in (-2, -1, 0, 1, 2):
            x, y = x0 + ox, y0 + oy
            if 0 <= x < W and 0 <= y < H:
                r, g, b = A[y, x]
                if r > 165 and g > 135 and r - b > 40 and r + g + b > 420:
                    return "gold"
                if b > 150 and b - g > 60 and b - r > 45 and abs(int(r) - int(g)) < 40 and r > 60:
                    violet = True  # violet of the guide images (≈ 104, 95, 195), not the blue-turquoise glow of nodes
    return "violet" if violet else None


TRACE = .3  # less gold than this on a line can also be something else in the picture


def recognise(data, edges, A, s, tx, ty, start):
    H, W, _ = A.shape
    K = data["nodes"]
    values, violet = {}, set()
    for k in edges:
        if K[k[0]].get("a"):
            continue
        p = points(K, k, 20)
        inner = p[2:-2] if len(p) > 6 else p[1:-1]
        q = [(x * s + tx, y * s + ty) for x, y in inner]
        if not q or not all(3 <= a < W - 3 and 3 <= b < H - 3 for a, b in q):
            continue
        f = [colour_at(A, a, b) for a, b in q]
        g, v = f.count("gold") / len(q), f.count("violet") / len(q)
        values[(k[0], k[1])] = max(g, v)
        if v > g:
            violet.add((k[0], k[1]))
    certain = {e for e, v in values.items() if v >= 0.7}
    # The start edge is often hidden by the class symbol: it counts if its neighbour is surely allocated
    nb = {}
    for a, b in certain:
        nb.setdefault(a, set()).add(b)
        nb.setdefault(b, set()).add(a)
    for a, b in list(values):
        if start in (a, b):
            other = b if a == start else a
            if other in nb:
                certain.add((a, b))

    def reachable(edge_set):
        g = {}
        for a, b in edge_set:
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

    seen, g = reachable(certain)
    # Connect separated parts: an allocated tree is always connected. If the glow of a node covers a piece of a
    # line, an edge is missing there. The cheapest way (highest share of gold, at most 4 edges)
    # to the separated part is added.
    everything = {}
    for e, v in values.items():
        everything.setdefault(e[0], []).append((e[1], v))
        everything.setdefault(e[1], []).append((e[0], v))

    guessed = set()  # passives on such a way where nothing in the picture says that you have them, for example under a tooltip
    for _ in range(20):
        parts = {x for e in certain for x in e} - seen
        if not parts:
            break
        costs = {x: (0.0, 0, None) for x in seen}
        heap = [(0.0, 0, x) for x in seen]
        heapq.heapify(heap)
        hit = None
        while heap:
            c, n, x = heapq.heappop(heap)
            if c > costs[x][0]:
                continue
            if x in parts:
                hit = x
                break
            if n >= 4:
                continue
            for y, v in everything.get(x, ()):
                cy = c + 1.1 - v
                if y not in costs or cy < costs[y][0]:
                    costs[y] = (cy, n + 1, x)
                    heapq.heappush(heap, (cy, n + 1, y))
        if hit is None:
            break
        x, dark = hit, False
        while costs[x][2] is not None:
            before = costs[x][2]
            line = max(values.get((before, x), 0), values.get((x, before), 0))
            if dark and line < TRACE and x != hit:
                guessed.add(x)
            certain.add((before, x))
            x, dark = before, line < TRACE
        seen, g = reachable(certain)
    # Short ends (e.g. to a notable) often disappear under the frames of the nodes:
    # 65% coloured and attached to the connected tree is enough (measured on guide images: real ones ≥ 0.7, mistakes ≤ 0.6).
    for _ in range(3):
        added = {e for e, v in values.items() if v >= 0.65 and e not in certain and ((e[0] in seen) != (e[1] in seen))}
        if not added:
            break
        certain |= added
        seen, g = reachable(certain)
    separated = {x for e in certain for x in e} - seen
    # Paths in another colour are normal points (not weapon sets), so they are no type of their own
    return sorted(seen - {start}), len(values), sorted(separated), sorted(guessed)


def visible(data, own):
    """The lines that can be in the picture: some passives only appear with one of an ascendancy, so nobody else has them. own: your ascendancy, or all of your class as long as you have none"""
    K = data["nodes"]
    others = {k for k, n in K.items() if any(K[x].get("a") not in (None, *own) for x in n.get("u", ()))}
    return [e for e in data["edges"] if e[0] not in others and e[1] not in others]


def main():
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    try:
        image = Image.open(sys.argv[2]).convert("RGB")
    except (Image.DecompressionBombError, MemoryError):
        return print(json.dumps({"error": "The image is too large."}))
    except (OSError, ValueError, SyntaxError):  # Pillow has a SyntaxError for a damaged PNG
        return print(json.dumps({"error": "This file is not a picture the app can read."}))
    start = sys.argv[3]
    edges = visible(data, sys.argv[4:])
    rough, fine = align(data, edges, image.convert("L"))
    if rough[0] < 0.09 or fine[0] < 0.12:
        print(json.dumps({"error": "No passive tree recognised in the screenshot. Please open the tree "
                                    "in the game (P) and capture the whole screen or the tree area.",
                          "quality_of_match": [rough[0], fine[0]]}))
        return
    _, s, tx, ty = fine
    A = np.asarray(image).astype(np.int32)
    nodes, n_edges, separated, guessed = recognise(data, edges, A, s, tx, ty, start)
    H, W = A.shape[:2]
    area = [(0 - tx) / s, (0 - ty) / s, (W - tx) / s, (H - ty) / s]
    print(json.dumps({"nodes": nodes, "guessed": guessed, "area_rect": area, "scale": s, "quality_of_match": [rough[0], fine[0]],
                      "edges_in_image": n_edges, "separated": separated}))


if __name__ == "__main__":
    main()
