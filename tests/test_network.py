"""Pages that do not answer. Run: python -m unittest discover tests"""
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app")]
import network  # noqa: E402


class Answer:
    def __enter__(self):
        return self

    def __exit__(self, *x):
        return False


class Silent(unittest.TestCase):
    def setUp(self):
        self.asked, self.answers = [], {}
        for p in (mock.patch.object(network, "_NO_ANSWER", {}), mock.patch("urllib.request.urlopen", self.real)):
            p.start()
            self.addCleanup(p.stop)

    def real(self, request, timeout):
        self.asked.append(request.host)
        if x := self.answers.get(request.host):
            raise x
        return Answer()

    def open(self, host: str) -> bool:
        try:
            with network.urlopen(urllib.request.Request(f"https://{host}/x"), 5):
                return True
        except OSError:
            return False

    def test_a_host_that_does_not_answer_is_left_alone(self):
        self.answers["a"] = urllib.error.URLError(TimeoutError("timed out"))
        self.assertEqual([self.open("a") for _ in range(5)], [False] * 5)
        self.assertEqual(self.asked, ["a"] * network.SILENT, "the others did not wait")
        self.assertTrue(self.open("b"), "another one does answer")
        with mock.patch.object(network, "PAUSE_S", 0):
            del self.answers["a"]
            self.assertTrue(self.open("a"), "later it is tried again")
        self.assertEqual(network._NO_ANSWER, {})

    def test_without_a_network_nobody_waits(self):
        self.answers = dict.fromkeys("abcd", TimeoutError("timed out"))
        for host in "abcd":
            self.open(host)
        self.assertEqual(self.asked, ["a", "b", "c"])

    def test_an_error_at_once_is_an_answer(self):
        for e in (urllib.error.HTTPError("https://a/x", 404, "Not Found", {}, None), ConnectionRefusedError(), urllib.error.URLError(OSError("no such host"))):
            with self.subTest(e):
                self.answers["a"], self.asked = e, []
                for _ in range(5):
                    self.open("a")
                self.assertEqual(len(self.asked), 5)

    def test_one_answer_is_enough(self):
        self.answers["a"] = TimeoutError()
        self.open("a")
        self.answers["a"] = urllib.error.HTTPError("https://a/x", 503, "Busy", {}, None)
        self.open("a")
        self.answers["a"] = TimeoutError()
        self.open("a")
        self.assertEqual(network._NO_ANSWER["a"][0], 1)

    def test_a_slow_error_counts(self):
        """For example a name server that cannot be reached."""
        def slow(request, timeout):
            self.asked.append(request.host)
            time.sleep(.02)
            raise urllib.error.URLError(OSError("getaddrinfo failed"))
        with mock.patch("urllib.request.urlopen", slow), mock.patch.object(network, "SLOW_S", .01):
            for _ in range(4):
                self.open("a")
        self.assertEqual(len(self.asked), network.SILENT)


if __name__ == "__main__":
    unittest.main()
