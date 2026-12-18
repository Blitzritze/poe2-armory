@echo off
rem One-time setup: Python packages for reading passive tree screenshots, and the overlay. Safe to run again.
chcp 65001 >nul
title PoE 2 Armory - Setup
cd /d "%~dp0_app"
set PROBLEM=

python -c "import sys; sys.exit(sys.version_info < (3, 12))" 2>nul
if errorlevel 1 (
  echo Python 3.12 or newer was not found.
  echo Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH" in the installer.
  pause
  exit /b 1
)

echo [1/2] Passive tree screenshots: installing numpy, scipy and Pillow ...
if not exist .venv\Scripts\python.exe python -m venv .venv
.venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo       Failed. The app works without it, but it cannot read screenshots of the passive tree.
  set PROBLEM=1
)

echo [2/2] Overlay: installing Electron ...
where npm >nul 2>nul
if errorlevel 1 (
  echo       Node.js was not found, so the overlay is skipped. The app still works in the browser.
  echo       Get Node.js from https://nodejs.org/ and run this file again to add the overlay.
  set PROBLEM=1
  goto done
)
pushd overlay
call npm install --no-fund --no-audit --loglevel=error
if not exist node_modules\electron\dist\electron.exe node node_modules\electron\install.js
if not exist node_modules\electron\dist\electron.exe (
  echo       Failed. The app still works in the browser.
  set PROBLEM=1
)
popd

:done
echo.
if defined PROBLEM (echo Done, with the limits mentioned above.) else echo Done.
echo Now start the app with "Start Armory.cmd".
if not "%1"=="--quiet" pause
