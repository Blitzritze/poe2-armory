"""Draws static/ki-test.png: five labelled numbers for the image task of the suitability test (the solution is in ki.py)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

b = Image.new("RGB", (760, 420), (24, 21, 17))
d = ImageDraw.Draw(b)
gross, klein = (ImageFont.truetype("georgia.ttf", g) for g in (34, 26))
d.rectangle((14, 14, 745, 405), outline=(126, 96, 58), width=3)
for i, (n, w, f) in enumerate((("Leben", "1284", "#e9dcc0"), ("Mana", "517", "#9cb4ff"))):
    d.text((60 + i * 340, 60), n, font=klein, fill="#8f8572")
    d.text((60 + i * 340, 96), w, font=gross, fill=f)
for i, (n, w, f) in enumerate((("Feuer", "68%", "#f0906a"), ("Kälte", "75%", "#8fc4f0"), ("Blitz", "43%", "#f0dc70"))):
    d.rectangle((50 + i * 225, 220, 250 + i * 225, 345), outline=(70, 60, 45), width=2)
    d.text((70 + i * 225, 238), n, font=klein, fill="#b8ab94")
    d.text((70 + i * 225, 280), w, font=gross, fill=f)
b.save(Path(__file__).resolve().parent.parent / "static" / "ki-test.png", optimize=True)
