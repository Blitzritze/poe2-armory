# -*- coding: utf-8 -*-
"""Reads the window “Death Summary” of the game from a screenshot you have taken yourself. Runs as a process of its own, because it needs numpy and Pillow.

    python death_image.py <picture> <folder for the parts with numbers>

There are five bars below each other, for physical, fire, cold, lightning and chaos damage. The filled part is the damage that was taken, the hatched part what was mitigated.
They are found by their frames, so neither the language nor the size of the game matters. The numbers are cut out for the text recognition of Windows, see deaths.py.
Prints {"bars": [{"taken", "all", "covered"}, …], "picture"}, the first two as a part of the width, or {"error"}. covered: something lies on this bar, or it is too small to be read."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

KINDS = 5
LEAST_WIDTH = 100  # pixels of a bar
STEP = .2411       # from one bar to the next, as a part of its width
HEIGHT = .0565     # of a bar with its frame, the same
SAME = .02         # how far the ends of its lines may be apart, the same
GAP = 2            # pixels
LEAST_LINES = 6    # of the ten upper and lower edges
NOT_SHOWN = "The picture does not show the window “Death Summary” of the game. All five bars have to be visible."
BLACK = 35         # the thin line between a frame and its bar has about 5, other pictures with five similar lines more than 60
FRAME, BAR = 142, 126  # how bright the lines of a frame and a bar are with the usual brightness of the game
USUAL = (.85, 1.15)  # as a part of that. Outside of it the picture is read in a copy with another light: (gamma, factor)
DARKER, LIGHTER = ((1.5, .9), (1.25, .8), (1.5, .65)), ((1, 1.3), (1, 1.7), (1, 2.2))
OTHER = .35        # so far away from the colour of its line a pixel does not belong to it, as a part of how bright the line is. Its own spots reach .32


def gold(A: np.ndarray) -> np.ndarray:
    """The pixels that can belong to a frame: yellowish brown, dark or bright."""
    r, g, b = (A[..., i].astype(int) for i in range(3))
    return (r > 36) & (r < 215) & (r >= g - 8) & (g > b - 4) & (r - b > 8) & (g * 10 > r * 6)  # a JPEG changes colours a little


def lines(M: np.ndarray, least: int) -> list[tuple[int, int, int]]:
    """Horizontal lines, small gaps do not matter: [(y, first x, last x)]"""
    out = []
    padded = np.zeros((M.shape[0], M.shape[1] + 2), dtype=np.int8)
    padded[:, 1:-1] = M
    change = np.diff(padded, axis=1)
    for y in np.flatnonzero(M.sum(axis=1) >= least * .9):
        starts, ends = np.flatnonzero(change[y] == 1), np.flatnonzero(change[y] == -1)
        apart = np.flatnonzero(starts[1:] - ends[:-1] > GAP)
        for a, b in zip(starts[np.r_[0, apart + 1]], ends[np.r_[apart, len(ends) - 1]]):
            if b - a >= least:
                out.append((int(y), int(a), int(b) - 1))
    return out


def five(found: list[tuple[int, int, int]]) -> list[tuple[int, int, int, int]] | None:
    """The five bars [(x0, y0, x1, y1)]: ten lines of the same length in fixed distances. Some of them may be missing, for example in a small picture,
    but not both of the first or the last bar: four bars also fit one place further up or down."""
    if len(found) < LEAST_LINES:
        return None
    ys, lefts, rights = np.array(found).T
    places = np.array([k * STEP + edge for k in range(KINDS) for edge in (0, HEIGHT)])  # of the ten lines, from the first upper edge on
    best = None

    def near(like: np.ndarray, at: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray]:
        """The next one of these lines for every place, and whether it is close enough."""
        k = np.searchsorted(ys[like], at).clip(1, len(like) - 1)
        nearest = like[np.where(at - ys[like[k - 1]] <= ys[like[k]] - at, k - 1, k)]
        return nearest, abs(ys[nearest] - at) <= 1.2 + .004 * w

    for y, x0, x1 in found:
        w = x1 - x0
        if best and w < .9 * best[1]:
            continue
        like = np.flatnonzero((abs(lefts - x0) <= SAME * w + 1) & (abs(rights - x1) <= SAME * w + 1))
        if len(like) < LEAST_LINES:
            continue
        for n in range(KINDS):  # this line is the upper edge of the bar n
            nearest, fits = near(like, y + (places - n * STEP) * w, w)
            if fits.sum() >= LEAST_LINES and fits[:2].any() and fits[-2:].any() and (best is None or (fits.sum(), w) > best[:2]):
                left, right = int(np.median(lefts[nearest[fits]])), int(np.median(rights[nearest[fits]]))
                at = np.polyval(np.polyfit(places[fits], ys[nearest[fits]], 1), places)  # all lines together know better where the missing ones are
                there, seen = near(like, at, w)
                edge = np.where(seen, ys[there], at.round()).astype(int).tolist()  # in a small picture two pixels beside it are the frame instead of the bar
                best = (fits.sum(), w, [(left, edge[2 * k], right, edge[2 * k + 1]) for k in range(KINDS)])
    return best and best[2]


def framed(A: np.ndarray, row: list[tuple[int, int, int, int]]) -> bool:
    """Whether there is a black line inside of the frames, as in the game. Otherwise it is a list or a table that only looks similar."""
    if row[0][1] < 0 or row[-1][3] >= A.shape[0]:
        return False
    dark = []
    for x0, y0, x1, y1 in row:
        k = max(2, round(.012 * (x1 - x0)))
        bright = A[y0:y1, x0 + k:x1 - k].max(axis=2)
        dark += [min(np.percentile(z, 80) for z in part) for part in (bright[1:k + 2], bright[-k - 1:])]
    return float(np.median(dark)) <= BLACK


def covered(A: np.ndarray, G: np.ndarray, box: tuple[int, int, int, int]) -> bool:
    """Whether something lies on a bar, for example the mouse pointer or another window. It interrupts the frame, whose lines have the same colour everywhere, or hides it. G: gold(A)"""
    x0, y0, x1, y1 = box
    w = x1 - x0
    seen, reach, wide = False, round(.004 * w), max(8, round(.02 * w))  # reach: as in five()

    def whole(line: np.ndarray, own: np.ndarray, least: int) -> bool:
        """Whether this line has its own colour everywhere."""
        other = abs(line - own).max(axis=1) > max(least, OTHER * own.max())
        return np.convolve(other, np.ones(wide), "valid").max() < .75 * wide

    def faint(line: np.ndarray, around: np.ndarray) -> bool:
        """Whether this is a line of the frame that is too dark for gold(). In a blurred picture it can lie between two pixels. The edge of a window on the bar can
        have the same colour, but there it is not brighter than what is outside."""
        own = np.median(line, axis=0)
        red, _, blue = own - np.median(around, axis=0)
        same = np.convolve((line - around)[:, 0] < 5, np.ones(wide), "valid").max() >= .75 * wide
        return red >= 10 and red - blue >= .2 * red and not same and whole(line, own, 12)

    for rows, outside in ((range(max(0, y0 - reach - 1), y0 + reach + 1), max(0, y0 - reach - 3)),
                          (range(min(len(A) - 1, y1 + reach + 1), y1 - reach - 1, -1), min(len(A) - 1, y1 + reach + 3))):  # from outside to the bar, it has nearly the same colour
        bright = [(A[n, x0 + 1:x1].max(axis=1) * G[n, x0 + 1:x1]).mean() for n in rows]
        k = next((k for k, b in enumerate(bright) if b >= 6 and b == max(bright[k:k + 2])), None)  # a tenth of the line is enough to know its colour
        if k is None:  # in a small picture one of the two can be missing
            continue
        seen, line = True, A[rows[k], x0 + 1:x1].astype(int)
        if whole(line, np.median(line[G[rows[k], x0 + 1:x1]], axis=0), 30):
            continue
        around = A[outside, x0 + 1:x1].astype(int)
        if not any(faint(A[n, x0 + 1:x1].astype(int), around) for n in rows[:k]):  # otherwise the row above was the bar
            return True
    return not seen


def fill(A: np.ndarray, box: tuple[int, int, int, int], black: float = 0) -> tuple[float, float, bool]:
    """(filled, filled and hatched) as a part of the width, and whether that is not certain: it is filled again behind the end, so something lies on it, or there is only one row of
    pixels, where the first stripe looks like the filled part. The hatched part has dark stripes, the empty one is
    almost black. black: how bright black is in this picture."""
    x0, y0, x1, y1 = box
    h, w = y1 - y0, x1 - x0
    bright = A[y0 + round(.35 * h):y1 - round(.25 * h), x0:x1 + 1].max(axis=2).astype(float) - black
    first = round(.006 * w) + 1  # behind the frame
    start = slice(first, first + round(.02 * w) + 2)
    edge, rows = bright[:, :first + 1].min(axis=1), bright[:, start].max(axis=1)
    bar = edge <= np.maximum(BLACK, .6 * rows)  # the others are rows of the frame, because the one of a bar begins with a black line
    if not bar.any():
        raise ValueError(NOT_SHOWN)
    bright = bright[bar & (rows >= .8 * rows[bar].max())]  # in a small picture the black line above or below the bar can be among them
    middle, lowest = bright.mean(axis=0), bright.min(axis=0)
    end = len(middle) - first
    top = float(middle[start].max())
    if top < 60:
        return 0.0, 0.0, False
    full = lowest[start] > .72 * top
    begin = first + int(np.argmax(full if full.any() else middle[start] > 60))  # the first pixel is often only half in the bar
    n = begin
    while n < end and lowest[n] > .72 * top:
        n += 1
    m, wide = n, max(3, round(.02 * w))  # wider than a stripe
    while m < end and middle[m:m + wide].max() > max(26, .22 * top):
        m += 1
    stripes = np.flatnonzero(np.r_[True, lowest[n:m] <= .72 * top, True])
    return (n - begin) / (end - begin), (m - begin) / (end - begin), bool(np.diff(stripes).max() > 2 * wide) or len(bright) == 1 and m > n + 1


def sides(A: np.ndarray, row: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    """The same bars without what a JPEG adds: next to a line it leaves some pixels of its colour, so the line begins too early. Behind the frame there is a black line."""
    x0, x1 = row[0][0], row[0][2]
    columns = np.median(np.concatenate([A[a + 2:b - 1, x0:x1 + 1].max(axis=2) for _, a, _, b in row]), axis=0)
    most, least = max(2, round(.02 * (x1 - x0))), .3 * max(np.median(A[y, x0:x1].max(axis=1)) for _, a, _, b in row for y in (a, b))
    left, right = (next((k for k in range(most) if side[k] >= least and side[k + 1:k + 1 + most].min() < least), 0) if side[0] < least else 0 for side in (columns, columns[::-1]))
    return [(x0 + left, a, x1 - right, b) for _, a, _, b in row]


def light(A: np.ndarray, row: list[tuple[int, int, int, int]]) -> tuple[float, float, bool]:
    """How bright the frames are, and the bars where they begin. 1 is usual. The best one counts: made smaller, a line lies between two pixels and is darker, but a bar is not.
    And whether the picture is blurred like that: then some lines are darker than others, or are two pixels high."""
    row_ = lambda x0, y, x1: float(np.median(A[min(max(y, 0), len(A) - 1), x0 + 1:x1].max(axis=1)))  # noqa: E731
    each = [row_(x0, y, x1) for x0, y0, x1, y1 in row for y in (y0, y1)]
    beside = [max(row_(x0, y - 1, x1), row_(x0, y + 1, x1)) for x0, y0, x1, y1 in row for y in (y0, y1)]
    begin = lambda x0, y0, x1, y1: A[y0 + round(.35 * (y1 - y0)):y1 - round(.25 * (y1 - y0)), x0 + round(.01 * (x1 - x0)) + 1:x0 + round(.03 * (x1 - x0)) + 2]  # noqa: E731
    return max(each) / FRAME, max(float(np.median(begin(*b).max(axis=2))) for b in row) / BAR, float(np.median(each)) < .85 * max(each) or float(np.median(beside)) > .3 * max(each)


def recognise(picture: Image.Image) -> tuple[list[dict], list[tuple[int, int, int, int]]]:
    """The bars and their places. With another brightness of the game the colours do not fit. Then copies are tried, and the one with the most usual light counts."""
    A = np.asarray(picture.convert("RGB"))
    found = []
    for gamma, factor in ((1, 1), *DARKER, *LIGHTER):
        B = A if gamma == factor == 1 else np.minimum(255, factor * 255 * (np.arange(256) / 255) ** gamma).round().astype(np.uint8)[A]
        G = gold(B)
        row = five(lines(G, LEAST_WIDTH))
        if not row or not framed(A, row):  # as it was: in a darker copy every line is black
            continue
        row = sides(B, row)
        frames, begin, blurred = light(A, row)
        dark, bright = max(frames, begin) < USUAL[0] and not blurred, frames > USUAL[1]  # the mouse pointer can lie on the beginning of a bar
        if B is not A and not (bright if factor < 1 else dark):
            continue
        try:
            found.append((abs(np.log(light(B, row)[0])), len(found), bars(B, G, row), row))
        except ValueError:
            continue
        if B is A and not dark and not bright:
            break
    if not found:
        raise ValueError(NOT_SHOWN)
    return min(found, key=lambda x: x[:2])[2:]


def bars(A: np.ndarray, G: np.ndarray, row: list[tuple[int, int, int, int]]) -> list[dict]:
    whole = A[row[0][1]:row[-1][3] + 1, row[0][0]:row[0][2] + 1].max(axis=2)
    black = max(0.0, float(np.percentile(whole, 1)) - 5)  # a picture of a display with HDR can be washed out
    found = [fill(A, b, black) for b in row]
    return [{"taken": round(taken, 4), "all": round(all_, 4), "covered": again or covered(A, G, b)} for b, (taken, all_, again) in zip(row, found)]


def number_parts(picture: Image.Image, row: list[tuple[int, int, int, int]]) -> list[Image.Image]:
    """What to read: the line below the title, the five names with their numbers, the hits. Then the first and the last one again, prepared in another way: nothing else says whether
    the seconds and the hits were read correctly. Places as parts of the width of a bar."""
    x0, y0, x1, _ = row[0]
    w = x1 - x0
    at = lambda a, b, c, d: (max(0, round(x0 + a * w)), max(0, round(b)), min(picture.width, round(x0 + c * w)), min(picture.height, round(d)))  # noqa: E731
    places = [at(-.25, y0 - .42 * w, 2.4, y0 - .30 * w), *(at(0, b[1] - .105 * w, 1.02, b[1] - .008 * w) for b in row), at(1.55, y0 - .125 * w, 2.38, y0 + .05 * w)]
    out = []
    for i, p in enumerate((*places, places[0], places[-1])):
        if p[2] - p[0] < 10 or p[3] - p[1] < 6:
            out.append(Image.new("L", (40, 40), 255))
            continue
        again = i >= len(places)
        grey = ImageOps.invert(ImageOps.autocontrast(picture.crop(p).convert("L"), cutoff=(60, 2) if again else (30, 0)))
        k = max(1.0, (1400 if again else 1010) / w)
        out.append(ImageOps.expand(grey.resize((round(grey.width * k), round(grey.height * k)), Image.LANCZOS), 30, 255))
    return out


def main() -> dict:
    try:
        with Image.open(sys.argv[1]) as p:
            picture = p.convert("RGB")
    except (Image.DecompressionBombError, MemoryError):
        return {"error": "The image is too large."}
    except (OSError, ValueError, SyntaxError):  # Pillow has a SyntaxError for a damaged PNG
        return {"error": "This file is not a picture the app can read."}
    try:
        bars, row = recognise(picture)
    except ValueError as e:
        return {"error": str(e)}
    for i, part in enumerate(number_parts(picture, row)):
        part.save(Path(sys.argv[2]) / f"{i}.png")
    return {"bars": bars, "width": row[0][2] - row[0][0], "picture": hashlib.sha256(repr(picture.size).encode() + picture.tobytes()).hexdigest()[:32]}


if __name__ == "__main__":
    print(json.dumps(main()))
