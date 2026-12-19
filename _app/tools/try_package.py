# -*- coding: utf-8 -*-
"""Unpacks a freshly built package into a folder with spaces and starts it with its own Python, without anything else from this PC.

    python tools/try_package.py <output folder of package.py>
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

out = Path(sys.argv[1]).resolve()
info = json.loads((out / "update.json").read_text(encoding="utf-8"))
folder = Path(tempfile.mkdtemp(prefix="Armory (try) "))
port = 8971
env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "WINDIR", "COMSPEC")}
env["PATH"] = os.path.join(os.environ["SYSTEMROOT"], "System32")
try:
    with zipfile.ZipFile(out / info["full"]["name"]) as z:
        z.extractall(folder)
    base = next(folder.iterdir())
    programs = base / "_programs" / (base / "_programs" / "current.txt").read_text().strip()
    subprocess.run([str(programs / "python" / "python.exe"), "-I", "-c", "import numpy, PIL.Image; numpy.fft.rfft2(numpy.ones((4, 4)))"], check=True, env=env)
    electron = subprocess.run([str(programs / "electron" / "electron.exe"), "--version"], capture_output=True, text=True, env=env, timeout=60).stdout.strip()
    p = subprocess.Popen([str(programs / "python" / "pythonw.exe"), "-X", "utf8", "server.py", "--no-browser", "--no-logger", "--no-overlay", "--offline", "--port", str(port)],
                         cwd=base / "_app", env=env)
    version = page = None
    for _ in range(100):
        try:
            version = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=3).read())["version"]
            page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read()
            break
        except OSError:
            time.sleep(0.3)
    p.kill()
    p.wait()
    print(f"Electron {electron}, the app answers with version {version}")
    if version != info["version"] or not electron.startswith("v") or b"<title>PoE 2 Armory</title>" not in (page or b""):
        sys.exit("The package does not work.")
finally:
    shutil.rmtree(folder, ignore_errors=True)
