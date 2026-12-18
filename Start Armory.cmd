@echo off
rem Starts PoE 2 Armory without a console window. Control it via the icon in the system tray (right-click).
rem If something goes wrong: "Start Armory (console).cmd" shows all messages, otherwise they are in _app\armory.log.
cd /d "%~dp0_app"
start "" pythonw -X utf8 server.py --no-browser
