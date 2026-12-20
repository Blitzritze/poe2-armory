"""--offline: nothing is downloaded, what is already there still works. Run: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import images  # noqa: E402
import tree  # noqa: E402


class Offline(unittest.TestCase):
    def test_no_connection(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("urllib.request.urlopen", side_effect=AssertionError("a connection was opened")), \
                mock.patch.object(images, "OFFLINE", True), mock.patch.object(tree, "OFFLINE", True), mock.patch.object(images, "DIR", Path(d)):
            with self.assertRaises(OSError):
                images._get("https://www.poe2wiki.net/")
            with self.assertRaises(OSError):
                tree._load("data.json", Path(d) / "data.json")
            self.assertEqual(list(Path(d).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
