@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Install Soundboard Studio.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" install_echo.py
pause
