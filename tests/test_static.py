"""The scripts of the page share one scope: a function with the same name in two files replaces the first one without an error.
Run: python -m unittest discover tests"""
import collections
import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "_app" / "static"


class Scripts(unittest.TestCase):
    def test_every_name_is_used_once(self):
        page, names = (STATIC / "index.html").read_text(encoding="utf-8"), collections.defaultdict(list)
        files = re.findall(r'<script src="/static/([\w-]+\.js)"', page)
        self.assertGreater(len(files), 10)
        for f in files:
            for name in re.findall(r"^(?:async )?(?:function\*?|const|let|var|class) (\w+)", (STATIC / f).read_text(encoding="utf-8"), re.M):
                names[name].append(f)
        self.assertEqual({n: f for n, f in names.items() if len(f) > 1}, {})


if __name__ == "__main__":
    unittest.main()
