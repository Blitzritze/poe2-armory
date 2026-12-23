# -*- coding: utf-8 -*-
"""What killed you: the window “Death Summary” of the game, from a screenshot you have taken yourself.

The bars are measured (death_image.py), the numbers next to them are read by the text recognition of Windows on this PC. A number is only used if it fits the bars.
No picture leaves the PC and no AI is needed."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

KINDS = ("physical", "fire", "cold", "lightning", "chaos")  # from top to bottom
OFF = .025      # of the longest bar: how far a number may be away from its bar
MANY, SMALL, BIG = 5, .25, .5  # hits, and the average hit as a part of Life and Energy Shield
MAIN = .6       # from this share on it is one kind of damage

READ = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
[void][Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Result($operation, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($operation)); [void]$t.Wait(10000); $t.Result }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$out = foreach ($i in 0..6) {
  $file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Join-Path $env:ARMORY_PARTS "$i.png"))) ([Windows.Storage.StorageFile])
  $stream = Wait-Result ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Wait-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $result = Wait-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $stream.Dispose()
  [string]$result.Text
}
ConvertTo-Json -Compress @($out)
"""


def read_texts(folder: Path, flags: int = 0) -> list[str]:
    """The texts of the seven parts of the picture: the line below the title, the five kinds of damage, the hits. [] if Windows cannot read them."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", READ], env={**os.environ, "ARMORY_PARTS": str(folder)},
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40, creationflags=flags)
        texts = json.loads(r.stdout.strip() or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return [str(t) for t in texts] if isinstance(texts, list) and len(texts) == 7 else []


def numbers(text: str) -> list[float]:
    """“TAKEN 1,159 DAMAGE IN 5.3 SECONDS” → [1159, 5.3]. A lone letter O is a zero."""
    text = re.sub(r"(?<![^\W\d_])[Oo](?![^\W\d_])", "0", text)
    text = re.sub(r"(?<=\d)[.,'’\u00a0\u202f ](?=\d{3}(?!\d))", "", text)
    return [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", text)]


def summary(bars: list[dict], texts: list[str]) -> dict:
    """{"kinds": [{"kind", "share", "mitigated", "damage"}], "damage", "seconds", "hits"}. Without numbers that fit, only the shares are known and the rest is None."""
    taken, longest = [b["taken"] for b in bars], max(b["taken"] for b in bars)
    if longest <= 0:
        raise ValueError("The bars of the picture are empty.")
    read = [numbers(t) for t in texts[1:6]] or [[]] * 5
    amounts = [n[0] if len(n) == 1 and n[0].is_integer() else 0.0 if not n and not t else None for n, t in zip(read, taken)]  # two numbers are one that was read in pieces
    most = max((a for a in amounts if a is not None), default=0)
    fits = bool(texts) and most > 0 and None not in amounts and all(abs(a / most - t / longest) <= OFF for a, t in zip(amounts, taken))
    head = numbers(texts[0]) if texts else []
    close = [n for n in head if fits and abs(n - sum(amounts)) <= len(KINDS)]  # every number is rounded
    damage = int(close[0]) if len(close) == 1 and close[0] == max(head) and close[0].is_integer() else None  # a small one could just as well be the seconds
    fits = damage is not None
    total = sum(amounts) if fits else sum(taken)
    rows = [{"kind": k, "share": round((a if fits else t) / total, 3), "mitigated": round(1 - b["taken"] / b["all"], 2) if b["all"] else 0, "damage": int(a) if fits else None}
            for k, b, a, t in zip(KINDS, bars, amounts, taken)]
    seconds = [n for n in head if abs(n - sum(amounts)) > len(KINDS)] if fits else []
    hits = numbers(texts[6]) if texts else []
    return {"kinds": sorted((r for r in rows if r["share"] > 0), key=lambda r: -r["share"]), "damage": damage,
            "seconds": seconds[0] if len(seconds) == 1 else None, "hits": int(hits[0]) if fits and len(hits) == 1 else None}


def how(s: dict, pool: float) -> str:
    """"many": many small hits, "big": few big ones, "" if it is neither clear nor known. pool: Life and Energy Shield."""
    if not s["hits"] or not s["damage"] or pool <= 0:
        return ""
    each = s["damage"] / s["hits"] / pool
    return "many" if s["hits"] >= MANY and each <= SMALL else "big" if each >= BIG else ""


def main_kind(s: dict) -> str:
    """The kind of damage that killed you, "" if it was a mixture."""
    return s["kinds"][0]["kind"] if s["kinds"] and s["kinds"][0]["share"] >= MAIN else ""


def line(s: dict) -> str:
    """For the AI."""
    parts = [f"{r['share']:.0%} {r['kind']}" + (f" ({r['mitigated']:.0%} of it mitigated)" if r["mitigated"] else "") for r in s["kinds"]]
    return (f"{s['damage']} damage" + (f" in {s['seconds']:g} seconds" if s["seconds"] else "") + (f", {s['hits']} hits" if s["hits"] else "") + ": " if s["damage"] else "") + ", ".join(parts)
