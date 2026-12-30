@echo off
chcp 65001 >nul
title PoE 2 Armory
cd /d "%~dp0_app"
set PROGRAMS=
set PYTHON=python
if exist "%~dp0_programs\current.txt" set /p PROGRAMS=<"%~dp0_programs\current.txt"
rem Replaced while it runs ..........
if defined PROGRAMS call :programs
"%PYTHON%" -X utf8 server.py --no-browser %*
if errorlevel 1 pause
exit /b

:programs
set BEFORE=
set "PYTHON=%~dp0_programs\%PROGRAMS%\python\python.exe"
rem Right after an update the programs from before it are still there. If Windows refuses the new Python, the old one starts, and the app puts everything back
for /d %%p in (..\_programs\*) do if not "%%~nxp"=="%PROGRAMS%" if exist "%%p\python\python.exe" set "BEFORE=%%~fp\python\python.exe"
if not defined BEFORE exit /b
"%PYTHON%" -c "" 2>nul || set "PYTHON=%BEFORE%"
exit /b
