@echo off
REM Run just the backend + open the browser (skip Electron).
setlocal
cd /d "%~dp0\backend"
if not exist .venv\Scripts\python.exe (
    echo Please run install.bat first.
    exit /b 1
)
start "" http://127.0.0.1:8765
call .venv\Scripts\python.exe main.py
endlocal
