"""The keys that open a window in the game: read from its settings, and followed so that the overlay makes room."""
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
import game_keys  # noqa: E402
import server  # noqa: E402

CONFIG = """[LOGIN]
account=somebody
[UI]
user_input_mode={mode}
[ACTION_KEYS]
open_map=9
open_character_panel=67
open_inventory_panel=66
open_world_panel=85
open_passive_skills_panel=80
open_atlas_passives_screen=85 2
open_skill_panel=0
close_panels=32
[WASD_ACTION_KEYS]
open_map=9
open_character_panel=67
open_inventory_panel=73
open_world_panel=85
open_passive_skills_panel=80 7
open_atlas_passives_screen=85 2
open_skill_panel=71
close_panels=32
[LANGUAGE]
language=en
"""
I, C, P, U, SPACE, ESC, CTRL, ALT = 73, 67, 80, 85, 32, 27, 17, 18
KEYS = {"inventory": [(I, False)], "character": [(C, False)], "passives": [(P, False), (U, True)], "world": [(U, False)], "close": [(SPACE, False), (ESC, False)]}
ALL = ("inventory", "character", "passives", "world")


class Bindings(unittest.TestCase):
    def test_the_way_you_move_decides(self):
        self.assertEqual(game_keys.bindings(CONFIG.format(mode="wasd"))["inventory"], [(I, False)])
        self.assertEqual(game_keys.bindings(CONFIG.format(mode="mouse"))["inventory"], [(66, False)])
        self.assertEqual(game_keys.bindings(CONFIG.format(mode="wasd").replace("\n", "\r\n"))["close"], [(SPACE, False), (ESC, False)])

    def test_nothing_is_guessed(self):
        wasd, mouse = (game_keys.bindings(CONFIG.format(mode=m)) for m in ("wasd", "mouse"))
        self.assertEqual(wasd["passives"], [(U, True)], "the second number 7 is not known")
        self.assertEqual(mouse["skills"], [], "0 is no key")
        for text in ("", "[LANGUAGE]\nlanguage=en", "[ACTION_KEYS]\nopen_map=\nopen_inventory_panel=x"):
            self.assertEqual(game_keys.bindings(text), {})

    def test_names(self):
        self.assertEqual([game_keys.key_name(k) for k in ((I, False), (U, True), (9, False), (SPACE, False), (113, False), (97, False), (5, False))],
                         ["I", "Ctrl+U", "Tab", "Space", "F2", "Num 1", "Mouse 4"])


class Following(unittest.TestCase):
    def setUp(self):
        self.held, self.earlier, self.asked = set(), set(), []
        self.room = game_keys.Room(self.ask)
        self.look()

    def ask(self, code):
        """Like Windows: whether the key is down, and whether it has been pressed since the last question."""
        self.asked.append(code)
        before = code in self.earlier
        self.earlier.discard(code)
        return (0x8000 if code in self.held else 0) | (1 if before else 0)

    def look(self, chosen=ALL):
        self.room.look(KEYS, chosen)

    def press(self, *codes, looks=3):
        self.held |= set(codes)
        self.earlier |= set(codes)
        for _ in range(looks):
            self.look()
        self.held -= set(codes)
        self.look()
        return self.room.away

    def test_the_same_key_opens_and_closes(self):
        self.assertTrue(self.press(I), "opened, and holding the key does not close it again")
        self.assertFalse(self.press(I))
        self.assertTrue(self.press(I, looks=1))

    def test_another_window(self):
        self.press(I)
        self.assertTrue(self.press(C), "from the inventory to the character")
        self.assertFalse(self.press(C))

    def test_close_all(self):
        for key in (SPACE, ESC):
            self.press(I)
            self.assertFalse(self.press(key))
            self.assertFalse(self.press(key), "nothing is open, so nothing happens")

    def test_an_old_press_does_not_count(self):
        self.press(SPACE)  # a dodge roll, long before the inventory is opened
        self.earlier.add(SPACE)
        self.assertTrue(self.press(I))
        self.look()
        self.assertTrue(self.room.away)

    def test_a_quick_press_is_not_missed(self):
        self.earlier.add(I)  # pressed and released between two looks
        self.look()
        self.assertTrue(self.room.away)

    def test_copying_an_item_is_not_the_character(self):
        self.assertFalse(self.press(CTRL, ALT, C))
        self.assertFalse(self.press(CTRL, C))
        self.assertFalse(self.press(ALT, I))

    def test_ctrl(self):
        self.assertTrue(self.press(CTRL, U))
        self.assertEqual(self.room.window, "passives")
        self.room.everything_closed()
        self.press(U)
        self.assertEqual(self.room.window, "world")

    def test_only_the_chosen_keys_are_looked_at(self):
        self.room, self.asked = game_keys.Room(self.ask), []
        for _ in range(3):
            self.look(("inventory",))
        self.assertEqual(set(self.asked), {I})
        self.held, self.asked = {I}, []
        self.look(("inventory",))
        self.held = set()
        self.look(("inventory",))
        self.assertEqual(set(self.asked), {I, CTRL, ALT, SPACE, ESC}, "the ones that close it only while it is open")
        self.asked = []
        self.room.look({}, ALL)
        self.assertEqual(self.asked, [])

    def test_what_is_pressed_in_another_program(self):
        self.press(I)
        self.room.pause()
        self.earlier |= {I, C, SPACE}
        self.look()
        self.assertTrue(self.room.away, "the window in the game is still open")
        self.assertFalse(self.press(I))

    def test_waiting(self):
        self.assertEqual(self.room.wait(-1, 5), {"away": False, "count": 0}, "the first answer comes at once")
        got = []
        t = threading.Thread(target=lambda: got.append(self.room.wait(0, 5)))
        t.start()
        self.press(I)
        t.join(5)
        self.assertEqual(got, [{"away": True, "count": 1}])
        self.assertEqual(self.room.wait(1, .01), {"away": True, "count": 1})


class App(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.config = self.dir / "config.ini"
        self.config.write_text(CONFIG.format(mode="wasd"), encoding="utf-8")
        (self.dir / "A").mkdir()
        for p in (mock.patch.object(server, "C", server.Paths(self.dir / "A")), mock.patch.object(server, "GAME_SETTINGS", self.config), mock.patch.dict(server._KEYS, of=None, found={}), mock.patch.dict(server.OVERLAY),
                  mock.patch.object(server, "ROOM", game_keys.Room(lambda code: 0)), mock.patch.object(server, "foreground", lambda: {"game": True, "pid": 1, "rect": [0, 0, 9, 9]})):
            p.start()
            self.addCleanup(p.stop)
        self.web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        port = self.web.server_address[1]
        old = server.STATUS.get("port")
        server.STATUS["port"] = port
        self.addCleanup(server.STATUS.update, port=old)
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{port}"

    def get(self, path):
        return json.loads(urllib.request.urlopen(self.url + path, timeout=5).read())

    def test_the_keys_of_the_game(self):
        r = self.get("/api/game-keys")
        self.assertEqual({w["id"]: w["keys"] for w in r["windows"]}, {"inventory": ["I"], "character": ["C"], "skills": ["G"], "passives": ["Ctrl+U"], "world": ["U"], "map": ["Tab"]})
        self.assertEqual(r["close"], ["Space", "Esc"])
        self.config.unlink()
        self.assertEqual(self.get("/api/game-keys")["close"], [], "the page says that they were not found")

    def test_off_until_the_overlay_asks(self):
        for pid, known in (("&pid=1234", 1234), ("&pid=x", 0), ("&pid=", 0), ("", 0)):
            self.get("/api/window?key=F2" + pid)
            self.assertEqual(server.OVERLAY["pid"], known)
        self.assertEqual(server.OVERLAY["room"], ())
        self.get("/api/window?key=F2&room=inventory,world,format")
        self.assertEqual(server.OVERLAY["room"], ("inventory", "world"))

    def test_a_new_area_closes_everything(self):
        server.ROOM._set(True, "inventory")
        self.assertTrue(self.get("/api/window?key=F2")["away"])
        self.assertEqual(self.get("/api/room?seen=0"), {"away": True, "count": 1})
        with mock.patch.object(server, "read_char", lambda: {"act": 1}):
            server.area_entered("Clearfell", False)
        self.assertFalse(self.get("/api/window?key=F2")["away"])

    def test_the_loop(self):
        held, asked = set(), []
        server.ROOM.ask = lambda code: asked.append(code) or (0x8000 if code in held else 0)
        stop = threading.Event()

        def sleep(seconds):
            if stop.wait(min(seconds, .01)):
                raise SystemExit
        with mock.patch.object(server, "time", mock.Mock(sleep=sleep, monotonic=time.monotonic)):
            t = threading.Thread(target=server.room_loop, daemon=True)
            t.start()
            time.sleep(.1)
            self.assertEqual(asked, [], "nobody has switched it on")
            server.OVERLAY.update(at=time.monotonic(), room=("inventory",))
            time.sleep(.1)
            held.add(I)
            self.assertTrue(server.ROOM.wait(0, 3)["away"])
            server.OVERLAY["room"] = ()
            self.assertFalse(server.ROOM.wait(1, 3)["away"], "switched off: it comes back")
            stop.set()
            t.join(3)


if __name__ == "__main__":
    unittest.main()
