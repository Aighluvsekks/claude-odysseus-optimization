@echo off
setlocal
cd /d "%~dp0"

echo === Installing Python backend ===
cd backend
if not exist .venv (
    python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cd ..

echo === Installing Electron deps ===
cd electron
call npm install
cd ..

echo.
echo Install complete. Run start.bat to launch.
endlocal
