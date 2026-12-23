"""long_boot.py <_app folder> <queue folder> [arguments of server.py]: the app with a stand-in for the clipboard of Windows.
Every *.txt in the queue is one copy in the game and handled like logger_loop() does it after it has read the text."""
import os, sys, threading, time
from pathlib import Path
app, clip = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
sys.argv = [str(app / "server.py"), *sys.argv[3:]]
sys.path.insert(0, str(app)); os.chdir(app)
import game_language, poeitem, server


def clipboard():
    server.STATUS["logger"] = True
    while True:
        time.sleep(.1)
        for f in sorted(clip.glob("*.txt")):
            text = f.read_bytes().decode("utf-8"); f.unlink()
            try:
                code = game_language.code_of(text)
                if code == "en":
                    server.set_language_of_game("en"); server.take_item(poeitem.parse(text), text)
                elif code:
                    server.STATUS["translating"] += 1; server.FOREIGN.put((code, text))
                else: server.translation.report("clipboard: no item")
            except Exception as e:  # noqa: BLE001
                server.translation.report(f"ERROR while saving: {e}")


threading.Thread(target=server.foreign_loop, daemon=True).start()
threading.Thread(target=clipboard, daemon=True).start()
server.main()
