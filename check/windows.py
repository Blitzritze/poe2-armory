"""Three suspicions that only Windows can answer, in about ten seconds: python check/windows.py [--self-test]
Works in a temporary folder of its own, your characters stay untouched."""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_app"))
import characters  # noqa: E402
import server  # noqa: E402

if "--self-test" in sys.argv:  # pretends to be a Windows where all of it goes wrong
    real, calls = os.replace, iter(range(10**9))

    def replace(a, b):
        if next(calls) % 100 == 7:
            raise PermissionError(13, "Access is denied", str(b))
        real(a, b)
    os.replace = replace

with tempfile.TemporaryDirectory() as folder:
    base = Path(folder).resolve()

    # 1. One part of the app saves a file while others read it
    file, end, errors, saved, read = base / "x.json", time.time() + 6, [], 0, [0]
    file.write_text("{}", encoding="utf-8")

    def reader():
        while time.time() < end:
            try:
                server.read(file)
                read[0] += 1
            except OSError as e:
                errors.append(f"reading: {e}")
    threads = [threading.Thread(target=reader) for _ in range(3)]
    for t in threads:
        t.start()
    while time.time() < end:
        try:
            server.write(file, "x" * 20000)
            saved += 1
        except OSError as e:
            errors.append(f"saving: {e}")
    for t in threads:
        t.join()
    print(f"1. saved {saved} times, read {read[0]} times: {len(errors)} errors", *sorted(set(errors))[:3], sep="\n   ")

    # 2. A character whose name belongs to Windows
    for name in ("Con", "Nul", "Aux", "Testa"):
        try:
            made = characters.create(base, name, None)
            print(f"2. character {name}: {'fine' if (made / 'character.json').exists() else 'NOT there'} ({made.name})")
        except OSError as e:
            print(f"2. character {name}: {type(e).__name__}: {e}")

# 3. The search for an old overlay, for a folder with brackets
if os.name == "nt":
    for place in (r"C:\Games\PoE 2", r"C:\Games\PoE [2]"):
        out = subprocess.run(["powershell", "-NoProfile", "-Command", f"'{place}\\electron.exe' -like '*{place}*'"], capture_output=True, text=True).stdout
        print(f"3. overlay in {place}: {'found' if 'True' in out else 'NOT found, it would stay open'}")
else:
    print("3. only on Windows")
