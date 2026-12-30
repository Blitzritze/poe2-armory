@echo off
chcp 65001 >nul
title PoE 2 Armory
cd /d "%~dp0_app"
set PROGRAMS=
set PYTHON=python
if exist "%~dp0_programs\current.txt" set /p PROGRAMS=<"%~dp0_programs\current.txt"
if defined PROGRAMS set "PYTHON=%~dp0_programs\%PROGRAMS%\python\python.exe"
"%PYTHON%" -X utf8 server.py --no-browser %*
if errorlevel 1 pause
