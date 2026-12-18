@echo off
chcp 65001 >nul
title PoE 2 Armory
cd /d "%~dp0_app"
python -X utf8 server.py --no-browser
if errorlevel 1 pause
