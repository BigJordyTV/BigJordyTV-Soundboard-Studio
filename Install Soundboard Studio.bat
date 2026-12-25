@echo off
setlocal
cd /d "%~dp0"
title Install BigJordyTV Soundboard Studio 1.1.1
echo Installing BigJordyTV Soundboard Studio.
echo Python 3.12 64-bit, Winamp, and an internet connection are required.
py -3.12 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>&1
if errorlevel 1 (
  echo Install 64-bit Python 3.12 from https://www.python.org/downloads/windows/ first.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
powershell -NoProfile -Command "$ws=New-Object -ComObject WScript.Shell; $s=$ws.CreateShortcut([Environment]::GetFolderPath('Desktop')+'\BigJordyTV Soundboard Studio.lnk'); $s.TargetPath=(Join-Path (Get-Location) 'Launch Soundboard Studio.bat'); $s.WorkingDirectory=(Get-Location).Path; $s.Description='BigJordyTV Soundboard Studio 1.1.1'; $s.Save()"
if errorlevel 1 (
  echo Desktop shortcut could not be created. Use Launch Soundboard Studio.bat instead.
)
echo Installation complete. You can now launch Soundboard Studio.
pause
exit /b 0
:failed
echo Installation failed. Check the error message above.
pause
exit /b 1
