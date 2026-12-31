"""What other programs can ask the server for: any web page can send GET requests to 127.0.0.1, and strangers write into the game log.
Run: python -m unittest discover tests"""
import contextlib
import http.client
import json
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path, PureWindowsPath
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import server  # noqa: E402
import tree_log  # noqa: E402

OUTSIDE = ("//host/share/x.png", "///host/share/x.png", "\\\\host\\share\\x.png", "/\\host\\share\\x.png", "\\/host/share/x.png", "C:/Windows/x.png", "C:x.png", "..\\x.png", "../x.png", "a/../../x.png", "/x.png", "")


@contextlib.contextmanager
def a_server(test):
    """A server of its own with an empty character: get(path) → the answer, .content has what it says"""
    web = server.SingleServer(("127.0.0.1", 0), server.Handler)
    port = web.server_address[1]
    test.addCleanup(web.server_close)
    test.addCleanup(web.shutdown)
    threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()

    def get(path):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        test.addCleanup(c.close)
        c.request("GET", path)
        r = c.getresponse()
        r.content = r.read()
        return r
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    with mock.patch.dict(server.STATUS, port=port), mock.patch.object(server, "C", server.Paths(Path(folder.name))), \
         mock.patch.object(server.ai, "settings_file", lambda: Path(folder.name) / "armory-settings.json"):
        yield get


class BugReport(unittest.TestCase):
    def test_a_long_message_of_the_page(self):
        """Names and folders are taken out of the whole message, and only then it is shortened. If it is cut before, half a name stays: “… for Bria”."""
        message = "x" * 295 + " Briarwen (Druid)"
        with a_server(self), mock.patch.object(server, "self_test_answer", lambda page: {"page": page}):
            q = urllib.request.Request(f"http://127.0.0.1:{server.STATUS['port']}/api/self-test", json.dumps({"page": [message]}).encode(), {"X-Token": server.TOKEN})
            with urllib.request.urlopen(q, timeout=30) as r:
                self.assertEqual(json.load(r), {"page": [message]})


class TreeWithoutNetwork(unittest.TestCase):
    def test_only_the_picture_of_the_class_is_missing(self):
        """Without a network a character of another class had no tree at all, only because its background picture was not there yet. Without the data the page says so."""
        no_network = mock.Mock(side_effect=urllib.error.URLError("no connection"))
        with a_server(self) as get, mock.patch.object(server.tree, "ensure", no_network), mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Witch"}, None)):
            with mock.patch.object(server.tree, "existing", lambda: True), mock.patch.object(server.tree, "compact_bytes", lambda: b'{"nodes": {"1": {}}}'):
                self.assertEqual(json.loads(get("/api/tree/data").content), {"nodes": {"1": {}}})
            with mock.patch.object(server.tree, "existing", lambda: False):
                self.assertIn("error", json.loads(get("/api/tree/data").content))


class PicturesOfTheTree(unittest.TestCase):
    def test_the_browser_keeps_them(self):
        """The answer had “no-store” and “max-age” at once, so every opening of the tab loaded all of them again. The address says which state of the picture it is."""
        with a_server(self), tempfile.TemporaryDirectory() as folder, mock.patch.object(server.tree, "DIR", Path(folder)), \
                mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Witch"}, None)):
            (Path(folder) / "assets").mkdir()
            picture = Path(folder) / "assets/background-witch.webp"

            def ask(address):
                with urllib.request.urlopen(f"http://127.0.0.1:{server.STATUS['port']}/api/tree/file?name={picture.name}{address}", timeout=30) as r:
                    return r.read(), r.headers.get_all("Cache-Control")
            before = None
            for body in (b"one", b"another"):
                picture.write_bytes(body)
                state = server.tree.pictures("Witch")
                self.assertEqual(list(state), [picture.name], "only what is there")
                self.assertNotEqual(state, before)
                before = state
                self.assertEqual(ask("&of=" + state[picture.name]), (body, ["max-age=31536000, immutable"]))
            self.assertEqual(ask(""), (b"another", ["no-store"]), "without its state the address does not change with the picture")


class QuestionsInLine(unittest.TestCase):
    """A page has six connections. With six questions to the AI nothing else on it worked, and whoever closed it did not know what became of them."""

    def ask(self, path, d=None, **headers):
        q = urllib.request.Request(f"http://127.0.0.1:{server.STATUS['port']}{path}", None if d is None else json.dumps(d).encode(), {"X-Token": server.TOKEN, **headers})
        try:
            with urllib.request.urlopen(q, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def until(self, true):
        end = time.monotonic() + 20
        while not true() and time.monotonic() < end:
            time.sleep(.01)
        self.assertTrue(true())

    def test_three_at_a_time(self):
        go, asked = {str(i): threading.Event() for i in range(6)}, []

        def question(q):
            asked.append(q)
            go[q].wait(20)
            if q == "1":
                raise RuntimeError("The quota is used up")
            return {"answer": f"about {q}"}
        with a_server(self), mock.patch.object(server, "ai_question", question), mock.patch.object(server, "answered", lambda r: r), mock.patch.object(server, "AI_LINE", server.Line()), \
                mock.patch.object(server, "dictionary", lambda: None), mock.patch.object(server.translation, "problem", lambda *a: None):
            ids = []
            for i in range(6):
                status, d = self.ask("/api/ai/question", {"question": str(i)}, **{"X-In-Line": "1"})
                self.assertEqual(status, 202)
                ids.append(d["in_line"])
            ahead = lambda: [self.ask("/api/ai/line?" + "&".join(f"id={i}" for i in ids))[1]["ahead"][i] for i in ids]  # noqa: E731
            self.until(lambda: len(asked) == 3)
            self.assertEqual((sorted(asked), ahead()), (["0", "1", "2"], [0, 0, 0, 1, 2, 3]))
            self.assertEqual(server.STATUS["ai_active"], 6, "also the ones that wait: the character stays the same until they have their answers")
            with self.assertRaisesRegex(RuntimeError, "working for the current character"):
                server.switch_profile("Other")
            go["1"].set()
            self.until(lambda: len(asked) == 4)
            self.assertEqual((asked[3], ahead()), ("3", [0, None, 0, 0, 1, 2]))
            self.assertEqual(self.ask(f"/api/ai/answer?id={ids[1]}"), (500, {"error": "The quota is used up"}))
            for x in go.values():
                x.set()
            self.until(lambda: not any(x is not None for x in ahead()))
            self.assertEqual([self.ask(f"/api/ai/answer?id={i}")[1].get("answer") for i in ids], ["about 0", None, *(f"about {i}" for i in range(2, 6))])
            self.assertEqual((sorted(asked[4:]), server.STATUS["ai_active"]), (["4", "5"], 0))
            self.assertEqual(self.ask("/api/ai/answer?id=unknown"), (500, {"error": "The app was restarted in the meantime. Please ask again."}))
            self.assertEqual(self.ask("/api/ai/question", {"question": "0"}), (200, {"answer": "about 0"}), "without the line as before")
            with mock.patch.object(server.time, "monotonic", lambda now=time.monotonic(): now + 1000):  # noqa: B008 - meant that way: the time before it is replaced
                self.ask("/api/ai/question", {"question": "0"}, **{"X-In-Line": "1"})
            self.assertEqual(len(server.AI_LINE.jobs), 1, "answers nobody has asked for are not kept for ever, they are in the history")

    def test_only_with_the_token(self):
        with a_server(self):
            q = urllib.request.Request(f"http://127.0.0.1:{server.STATUS['port']}/api/ai/question", b"{}", {"X-In-Line": "1"})
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(q, timeout=30)
            self.assertEqual(e.exception.code, 403)


class Refused(unittest.TestCase):
    """After a restart the page that is still open has an old token. The app refuses it, and then the page gets the new one."""

    def ask(self, announced, body=b"", wait=.05):
        """What arrives, and whether the app cut the connection. Windows throws the answer away then, Linux only remembers it as an error."""
        with a_server(self), socket.create_connection(("127.0.0.1", server.STATUS["port"]), timeout=10) as s:
            s.sendall(f"POST /api/ai/question HTTP/1.1\r\nHost: 127.0.0.1:{server.STATUS['port']}\r\nX-Token: old\r\n{announced}\r\n".encode())
            time.sleep(wait)  # a browser sends the rest on its own
            if body:
                s.sendall(body)
            answer = b"".join(iter(lambda: s.recv(65536), b""))
            return answer.split(b"\r\n")[0], s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)

    def test_the_answer_arrives(self):
        """The app answered before it had read what was sent. The page then said that the app is not running any more."""
        for size in (2, 60_000):
            with self.subTest(size=size):
                self.assertEqual(self.ask(f"Content-Length: {size}\r\n", b"x" * size), (b"HTTP/1.0 403 Forbidden", 0))

    def test_it_does_not_wait_for_what_never_comes(self):
        for announced in ("", "Content-Length: 0\r\n", "Content-Length: -1\r\n", "Content-Length: much\r\n", "Content-Length: 10\r\n"):
            with self.subTest(announced=announced):
                self.assertEqual(self.ask(announced)[0], b"HTTP/1.0 403 Forbidden")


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
        with a_server(self) as get:
            for path in ("/static///host/share/x.png", "/static/../server.py", "/api/image?name=%2F%2Fhost%2Fshare%2Fx.png", "/api/image?name=%5C%5Chost%5Cshare%5Cx.png"):
                self.assertEqual(get(path).status, 403, path)
            r = get("/static/style.css")
            self.assertEqual((r.status, r.headers["X-Frame-Options"], r.headers["Cross-Origin-Resource-Policy"]), (200, "DENY", "same-origin"))


class Pictures(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(server.images, "RETRY_S", ()), mock.patch.dict(server.images._FAILED, clear=True), mock.patch.dict(server.images._JOBS, clear=True)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.quiet)

    def quiet(self):
        """Until nothing of this test is tried any more."""
        end = time.monotonic() + 5
        while server.images._looking and time.monotonic() < end:
            time.sleep(.005)

    def test_they_leave_connections_for_the_rest(self):
        """A browser opens only six connections to the app. Pictures took all of them while a website did not answer, and the page stood still."""
        go_on, answers = threading.Event(), []
        with a_server(self) as get, mock.patch.multiple(server.images, existing=lambda n: None, _does_not_exist=lambda n: n == "Nothing", fetch=lambda n: go_on.wait(20) and None):
            self.addCleanup(go_on.set)
            threads = [threading.Thread(target=lambda i=i: answers.append(get(f"/api/icon?name=Orb{i}"))) for i in range(6)]
            for t in threads:
                t.start()
            until = time.monotonic() + 5
            while len(answers) < 4 and time.monotonic() < until:
                time.sleep(.02)
            self.assertEqual([(r.status, r.headers["Content-Type"], r.headers["Cache-Control"], r.content[:10]) for r in answers],
                             [(200, "image/gif", "no-store", b"GIF89a\1\0\1\0")] * 4, "two wait, the others get a single point and ask again")
            self.assertEqual(get("/api/icon?name=Nothing").status, 404, "there is nothing to wait for")
            go_on.set()
            for t in threads:
                t.join()
            self.assertEqual(sorted(r.status for r in answers), [200] * 4 + [404] * 2)
            self.assertEqual(get("/api/icon?name=Orb7").status, 404, "nobody waits any more")

    def ask(self, name: str) -> str | None:
        """What the page gets: the image, None if there is none, “later” if it has to ask again"""
        try:
            p = server.images.path_for([name])
        except server.images.Later:
            return "later"
        return p and str(p)

    def test_they_are_loaded_meanwhile(self):
        """Only two were loaded at a time, those that somebody was waiting for. At the first start a page has about 80 of them, and they came at two to three per second."""
        there, loading, most, order, lock, go_on = set(), 0, 0, [], threading.Lock(), threading.Semaphore(0)

        def fetch(n):
            nonlocal loading, most
            with lock:
                order.append(n)
                loading += 1
                most = max(most, loading)
            go_on.acquire(timeout=20)
            with lock:
                loading -= 1
                there.add(n)
            return Path(n)
        with mock.patch.multiple(server.images, existing=lambda n: Path(n) if n in there else None, _does_not_exist=lambda n: False, fetch=fetch, WAIT_S=.05):
            names = [f"Orb {i:02}" for i in range(20)]
            self.assertEqual({self.ask(n) for n in names}, {"later"})
            for _ in names:
                go_on.release()
            until = time.monotonic() + 10
            while len(there) < 20 and time.monotonic() < until:
                time.sleep(.01)
            self.assertEqual([self.ask(n) for n in names], names)
        self.assertEqual((sorted(order[:4]), sorted(order[4:8]), most), (names[:4], names[4:8], 4), "four at a time, in the order of the page")

    def test_what_is_not_on_the_page_any_more(self):
        """Nobody asks for it again, so the images of the open tab do not wait behind it."""
        go_on, asked = threading.Event(), []
        with mock.patch.multiple(server.images, existing=lambda n: None, _does_not_exist=lambda n: False, fetch=lambda n: asked.append(n) or go_on.wait(20) and None, WAIT_S=.01, FORGET_S=.3):
            self.addCleanup(go_on.set)
            for n in ("1", "2", "3", "4", "left", "open"):
                self.ask(n)
            for _ in range(5):
                time.sleep(.1)
                self.ask("open")
            go_on.set()
            until = time.monotonic() + 5
            while "open" not in asked and time.monotonic() < until:
                time.sleep(.01)
            self.assertEqual(sorted(asked), ["1", "2", "3", "4", "open"])

    def test_one_that_could_not_be_loaded(self):
        """Everybody who asks for it learns that, and after a while it is tried again."""
        fetch = mock.Mock(side_effect=OSError("timed out"))
        with mock.patch.multiple(server.images, existing=lambda n: None, _does_not_exist=lambda n: False, fetch=fetch, FORGET_S=.2), mock.patch.object(server.translation, "report"):
            self.assertEqual([self.ask("Orb") for _ in range(3)], [None] * 3)
            self.assertEqual(fetch.call_count, 1)
            time.sleep(.3)
            self.assertIsNone(self.ask("Orb"))
            self.assertEqual(fetch.call_count, 2)

    def test_the_source_answers_again(self):
        """One that could not be loaded stayed a symbol until its tab was drawn again. Now the page learns that it is worth asking once more, and only then."""
        there, down, asked, images = set(), True, [], server.images

        def fetch(n):
            asked.append(n)
            if down or n == "Broken":
                raise OSError("timed out")
            there.add(n)
            return Path(n)

        def until(what):
            end = time.monotonic() + 5
            while not what() and time.monotonic() < end:
                time.sleep(.005)
            return what()
        with mock.patch.multiple(images, existing=lambda n: Path(n) if n in there else None, _does_not_exist=lambda n: False, fetch=fetch, RETRY_S=(.2, *[.01] * 5)), mock.patch.object(server.translation, "report"):
            before = images.again()
            self.assertEqual([self.ask(n) for n in ("Orb", "Broken", "Rune")], [None] * 3)
            self.assertTrue(until(lambda: not images._looking), "it tries one of them now and then")
            self.assertEqual((len(asked), sorted(set(asked[3:])), images.again()), (9, ["Broken", "Orb", "Rune"], before), "every time another one, and it stops")
            down = False
            self.assertEqual(self.ask("Broken"), None, "just asked, the answer is still the same")
            self.assertEqual(self.ask("Coin"), "Coin")
            self.assertEqual(images.again(), before + 1)
            self.assertEqual([self.ask(n) for n in ("Orb", "Rune")], ["Orb", "Rune"], "at once, although they were asked for a moment ago")
            n = images.again()
            self.assertIsNone(self.ask("Broken"))
            self.assertTrue(until(lambda: not images._looking))
            self.assertEqual((images.again(), list(images._FAILED)), (n, [("Broken",)]), "one that never works does not make the page ask again and again")

    def test_it_comes_back_by_itself(self):
        there, tries, images = set(), [], server.images

        def fetch(n):
            tries.append(n)
            if len(tries) < 3:
                raise OSError("timed out")
            there.add(n)
            return Path(n)
        with mock.patch.multiple(images, existing=lambda n: Path(n) if n in there else None, _does_not_exist=lambda n: False, fetch=fetch, RETRY_S=(.02,) * 5), mock.patch.object(server.translation, "report"), a_server(self) as get:
            before = json.loads(get("/api/state").content)["images"]["again"]
            self.assertEqual(get("/api/icon?name=Orb").status, 404)
            end = time.monotonic() + 5
            while images.again() == before and time.monotonic() < end:
                time.sleep(.01)
            self.assertEqual((json.loads(get("/api/state").content)["images"]["again"], tries), (before + 1, ["Orb"] * 3))

    def test_nothing_is_tried_without_a_network_on_purpose(self):
        with mock.patch.multiple(server.images, existing=lambda n: None, _does_not_exist=lambda n: False, OFFLINE=True, RETRY_S=(.01,)):
            self.assertIsNone(self.ask("Orb"))
            self.assertEqual((server.images._FAILED, server.images._looking), ({}, False))

    def test_only_what_a_page_shows_is_loaded(self):
        """Every skill also had the picture of its gem from the wiki, and so did those of the guide. The tab shows the one of the skill, the other one only if there is none."""
        with mock.patch.object(server, "C", server.Paths(ROOT / "tests/demo/Briarwen")):
            names, skills = server.images_own(), [g["name"] for g in server.read_skills()["skills"]]
            self.assertTrue(skills)
            self.assertEqual(([n for n in skills if n in names], [n for n in skills if n + "|skill" not in names]), ([], []))

    def test_the_reason_cannot_be_written_down(self):
        """The thread ended, but still counted as working. After four of them no image was loaded any more until the next start."""
        with mock.patch.multiple(server.images, existing=lambda n: None, _does_not_exist=lambda n: False, fetch=mock.Mock(side_effect=OSError("timed out")), WAIT_S=1), \
                mock.patch.object(server.translation, "report", side_effect=OSError("the console is gone")):
            self.assertEqual([self.ask(f"Orb {i}") for i in range(6)], [None] * 6)


class Tree(unittest.TestCase):
    def test_it_does_not_wait_for_newer_texts(self):
        """Once a week they are loaded anew. If the website did not answer, the tab stayed empty until the app had given up, although the old ones were there."""
        there, loaded = {}, mock.Mock(return_value={"nodes": {"1": ["Neu", []]}})
        with a_server(self) as get, mock.patch.object(server, "tree_texts", lambda load=False: loaded() if load else there):
            self.assertEqual(json.loads(get("/api/tree/texts").content)["nodes"], {"1": ["Neu", []]}, "nothing is there yet")
            there["nodes"] = {"1": ["Alt", []]}
            self.assertEqual(json.loads(get("/api/tree/texts").content)["nodes"], {"1": ["Alt", []]})
            loaded.assert_called_once()


class Loot(unittest.TestCase):
    def test_an_item_copied_while_the_page_asks_is_not_forgotten(self):
        """The page loads the list again when its mark is another one. The mark was made after the list, so it already knew an item that was not in it."""
        ring = "Item Class: Rings\nRarity: Rare\n{} Loop\nSapphire Ring\n--------\nItem Level: 20\n--------\n+24 to maximum Life"
        kept = server.kept_with_comparison
        with a_server(self) as get, mock.patch.object(server, "OFFLINE", True), mock.patch.object(server, "pob_ready", lambda: None):
            server.new_drop(ring.format("First"))
            with mock.patch.object(server, "kept_with_comparison", lambda: (server.new_drop(ring.format("Second")), kept())[1]):
                loot = json.loads(get("/api/drops").content)
            self.assertEqual([d["item"]["name"] for d in loot["drops"]], ["First Loop"])
            self.assertNotEqual(loot["drops_hash"], server.drops_hash(), "the page has to ask once more")
            loot = json.loads(get("/api/drops").content)
            self.assertEqual([d["item"]["name"] for d in loot["drops"]], ["First Loop", "Second Loop"])
            self.assertEqual(loot["drops_hash"], server.drops_hash(), "and then it is up to date")


class Skills(unittest.TestCase):
    def test_the_open_tab_notices_what_its_rows_depend_on(self):
        """It only looked at the recorded gems. With the tab open, a ring with “+3 to Level of all Spell Skills”, the next level and the next act changed nothing on it."""
        with a_server(self) as get, mock.patch.object(server, "OFFLINE", True), mock.patch.object(server.gamedata, "DIR", server.C.dir / "data"):
            server.gamedata.DIR.mkdir()
            seen = [json.loads(get("/api/state").content)["skills_status"]]
            for what, change in (("gems", lambda: server.write_json(server.C.skills, {"skills": []})), ("gear", lambda: server.set_slot("ring1", "Item Class: Rings\nRarity: Rare\nLoop\nIron Ring")),
                                 ("level", lambda: server.change_character({"level": 41})), ("act", lambda: server.change_character({"act": 4})),
                                 ("passives", lambda: server.write_json(server.C.tree, {"current": {"nodes": {}}})), ("guide", lambda: server.write_json(server.C.guide_gems, {"acts": {}})),
                                 ("recommended supports", lambda: server.gamedata._write("supports.json", {}))):
                change()
                seen.append(json.loads(get("/api/state").content)["skills_status"])
                self.assertNotEqual(seen[-1], seen[-2], what)
            self.assertEqual(json.loads(get("/api/state").content)["skills_status"], seen[-1], "nothing has changed")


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
