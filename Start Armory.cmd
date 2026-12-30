@echo off
rem Starts PoE 2 Armory without a console window. Control it via the icon in the system tray (right-click).
rem If something goes wrong: "Start Armory (console).cmd" shows all messages, otherwise they are in _app\armory.log.
cd /d "%~dp0_app"
set PROGRAMS=
set PYTHON=pythonw
if exist "%~dp0_programs\current.txt" set /p PROGRAMS=<"%~dp0_programs\current.txt"
if defined PROGRAMS set "PYTHON=%~dp0_programs\%PROGRAMS%\python\pythonw.exe"
start "" "%PYTHON%" -X utf8 server.py --no-browser %*
