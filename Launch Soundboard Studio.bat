@echo off
cd /d "%~dp0"
title BigJordyTV Soundboard Studio 1.0.0
if not exist ".venv\Scripts\python.exe" (
  echo Run Install Soundboard Studio.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" soundboard.py
if errorlevel 1 pause
