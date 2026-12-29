"""The passive tree, read from a picture. Run: python -m unittest discover tests"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app")]
try:
    import numpy as np
    import tree_image
    from PIL import Image, ImageDraw
except ImportError:
    tree_image = None

SCALE, GOLD = .25, (232, 197, 107)


@unittest.skipUnless(tree_image, "needs numpy and Pillow")
class Recognised(unittest.TestCase):
    """0 is the start, then 1 to 5 in a row. h is a shorter way from 1 to 4, but it only appears with the passive o of an ascendancy."""
    NODES = {**{str(i): {"x": 200 + 400 * i, "y": 200} for i in range(6)}, "h": {"x": 1000, "y": 600, "u": ["o"]}, "o": {"x": 9000, "y": 9000, "a": "Druid1"}}
    TREE = {"nodes": NODES, "edges": [["0", "1"], ["1", "2"], ["2", "3"], ["3", "4"], ["4", "5"], ["1", "h"], ["h", "4"]]}

    def picture(self, *gold: str, hidden: tuple = ()):
        """These lines are allocated. hidden: from here to there something covers the tree, for example a tooltip of the game"""
        picture = Image.new("RGB", (600, 200), (20, 18, 15))
        draw = ImageDraw.Draw(picture)
        for a, b in gold:
            draw.line([(self.NODES[k]["x"] * SCALE, self.NODES[k]["y"] * SCALE) for k in (a, b)], fill=GOLD, width=3)
        if hidden:
            draw.rectangle((hidden[0], 0, hidden[1], 199), fill=(10, 10, 10))
        return picture

    def read(self, own: str, *gold: str, hidden: tuple = ()) -> list[str]:
        """The passives the app finds. own: the ascendancies you can have"""
        return tree_image.recognise(self.TREE, tree_image.visible(self.TREE, own.split()), np.asarray(self.picture(*gold, hidden=hidden)).astype(np.int32), SCALE, 0, 0, "0")[0]

    def test_a_passive_of_another_ascendancy_is_no_bridge(self):
        row, way, covered = ["01", "12", "23", "34", "45"], ["01", "1h", "h4", "45"], (155, 445)
        for own in ("Druid1", "Druid2", "Druid1 Druid2"):
            self.assertEqual(self.read(own, *row), list("12345"), own)
            self.assertEqual(self.read(own, "01"), ["1"], own)
        for own in ("Druid1", "Druid1 Druid2"):
            self.assertEqual(self.read(own, *way), list("145h"), own)
        for own in ("Druid2", "Witch1 Witch2"):  # the second one: a Witch without an ascendancy
            self.assertEqual(self.read(own, *row, hidden=covered), list("12345"), "the app took the shorter way over a passive you cannot have")
        self.assertEqual(self.read("Druid1", *way, hidden=covered), list("145h"))

    def test_what_is_only_guessed_is_named(self):
        """Below a tooltip the app takes the shortest way, and nobody was told."""
        row = ["01", "12", "23", "34", "45"]
        find = lambda *gold, hidden=(): tree_image.recognise(self.TREE, tree_image.visible(self.TREE, ["Druid2"]), np.asarray(self.picture(*gold, hidden=hidden)).astype(np.int32), SCALE, 0, 0, "0")  # noqa: E731
        self.assertEqual((find(*row)[0], find(*row)[3]), (list("12345"), []))
        nodes, _, apart, guessed = find(*row, hidden=(155, 445))
        self.assertEqual((nodes, apart, guessed), (list("12345"), [], ["2", "3"]), "1 and 4 have a line in the picture")

    def test_the_program(self):
        """The app starts it with the ascendancies you can have."""
        for own, lines, found in (("Druid2", ["01", "12", "23", "34", "45"], "12345"), ("Druid2 Druid1", ["01", "1h", "h4", "45"], "145h")):
            with tempfile.TemporaryDirectory() as folder, mock.patch.object(tree_image, "align", lambda *a: ((1, SCALE, 0, 0), (1, SCALE, 0, 0))), contextlib.redirect_stdout(io.StringIO()) as out:
                (Path(folder) / "compact.json").write_text(json.dumps(self.TREE), encoding="utf-8")
                self.picture(*lines, hidden=(155, 445)).save(Path(folder) / "picture.png")
                with mock.patch.object(sys, "argv", ["tree_image.py", f"{folder}/compact.json", f"{folder}/picture.png", "0", *own.split()]):
                    tree_image.main()
            self.assertEqual(json.loads(out.getvalue())["nodes"], list(found), own)


if __name__ == "__main__":
    unittest.main()
