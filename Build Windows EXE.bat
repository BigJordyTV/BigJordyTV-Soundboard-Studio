@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Install Soundboard Studio.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install pyinstaller==6.12.0
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name "BigJordyTV Soundboard Studio" --collect-all pyaudiowpatch --collect-all miniaudio --add-data "effect_catalog.json;." --add-data "effects;effects" soundboard.py
if errorlevel 1 goto failed
echo Build complete. Open the dist folder. Keep the executable and its _internal folder together.
pause
exit /b 0
:failed
echo Build failed.
pause
exit /b 1
