@echo off
rem Starts PoE 2 Armory without a console window. Control it via the icon in the system tray (right-click).
rem If something goes wrong: "Start Armory (console).cmd" shows all messages, otherwise they are in _app\armory.log.
cd /d "%~dp0_app"
set PROGRAMS=
set PYTHON=pythonw
if exist "%~dp0_programs\current.txt" set /p PROGRAMS=<"%~dp0_programs\current.txt"
if defined PROGRAMS call :programs
start "" "%PYTHON%" -X utf8 server.py --no-browser %*
exit /b

:programs
set BEFORE=
set "PYTHON=%~dp0_programs\%PROGRAMS%\python\pythonw.exe"
rem Right after an update the programs from before it are still there. If Windows refuses the new Python, the old one starts, and the app puts everything back
for /d %%p in (..\_programs\*) do if not "%%~nxp"=="%PROGRAMS%" if exist "%%p\python\pythonw.exe" set "BEFORE=%%~fp\python\pythonw.exe"
if not defined BEFORE exit /b
"%PYTHON%" -c "" 2>nul || set "PYTHON=%BEFORE%"
exit /b
