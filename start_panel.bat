@echo off
title Deniz Smart Climate Panel

cd /d "%~dp0"

start "Deniz Smart Climate Panel Server" cmd /k "py -u climate_panel.py"

timeout /t 3 /nobreak >nul

start "" "http://127.0.0.1:8000/"

exit
