"""The comparison of two versions (tests/compare) needs a browser and is not part of these tests. But the two mistakes its self-test makes on
purpose must find their place, otherwise it stops there and nobody knows whether the comparison still notices anything.
Run: python -m unittest discover tests"""
import ast
import re
import shutil
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent


class SelfTest(unittest.TestCase):
    def test_both_mistakes_find_their_place(self):
        # Only this function: the program itself wants Playwright
        code = ast.parse((TESTS / "compare" / "compare.py").read_text(encoding="utf-8"))
        code.body = [x for x in code.body if isinstance(x, ast.FunctionDef) and x.name == "sabotage"]
        scope = {"re": re, "Path": Path}
        exec(compile(code, "compare.py", "exec"), scope)
        files = ["_app/static/index.html", "_app/poeitem.py"]
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            for f in files:
                (app / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(TESTS.parent / f, app / f)
            scope["sabotage"](app)
            for f in files:
                old, new = ((x / f).read_text(encoding="utf-8").splitlines() for x in (TESTS.parent, app))
                self.assertEqual(sum(a != b for a, b in zip(old, new)), 1, f"{f}: exactly one line is another one")


if __name__ == "__main__":
    unittest.main()
