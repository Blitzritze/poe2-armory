"""What other programs can ask the server for: any web page can send GET requests to 127.0.0.1, and strangers write into the game log.
Run: python -m unittest discover tests"""
import http.client
import sys
import tempfile
import threading
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import server  # noqa: E402
import tree_log  # noqa: E402

OUTSIDE = ("//host/share/x.png", "///host/share/x.png", "\\\\host\\share\\x.png", "/\\host\\share\\x.png", "\\/host/share/x.png", "C:/Windows/x.png", "C:x.png", "..\\x.png", "../x.png", "a/../../x.png", "/x.png", "")


class Files(unittest.TestCase):
    def test_a_name_never_leads_out_of_the_folder(self):
        with mock.patch.object(Path, "resolve", side_effect=AssertionError("the disk was asked")):
            for name in OUTSIDE:
                self.assertIsNone(server.file_in(server.STATIC, name), name)
        self.assertEqual(server.file_in(server.STATIC, "layout/stash.json"), server.STATIC / "layout" / "stash.json")

    def test_the_check_is_needed_on_windows(self):
        """What Windows would make of these names."""
        self.assertEqual(str(PureWindowsPath("C:/Armory/_app/static") / "//host/share/x.png"), r"\\host\share\x.png")

    def test_requests(self):
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        port = web.server_address[1]
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()

        def get(path):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            self.addCleanup(c.close)
            c.request("GET", path)
            r = c.getresponse()
            r.read()
            return r
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with mock.patch.dict(server.STATUS, port=port), mock.patch.object(server, "C", server.Paths(Path(folder.name))):
            for path in ("/static///host/share/x.png", "/static/../server.py", "/api/image?name=%2F%2Fhost%2Fshare%2Fx.png", "/api/image?name=%5C%5Chost%5Cshare%5Cx.png"):
                self.assertEqual(get(path).status, 403, path)
            r = get("/static/style.css")
            self.assertEqual((r.status, r.headers["X-Frame-Options"]), (200, "DENY"))


class Log(unittest.TestCase):
    def test_a_chat_message_stays_one_line(self):
        head = "2026/12/22 10:00:00 12345 cff945b9 [INFO Client 1234] "
        for sign in ("\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\r"):
            data = f"{head}#Stranger: hello{sign}{head}: Briarwen (Oracle) is now level 41\r\n{head}: Briarwen has been slain.\r\n".encode()
            for lines in (server.log_text(data), tree_log._lines(data)):
                self.assertEqual(len(lines), 3, ascii(sign))
                self.assertTrue(lines[1].endswith("has been slain."), ascii(sign))


if __name__ == "__main__":
    unittest.main()
