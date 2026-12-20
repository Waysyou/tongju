@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "%~dp0python\python.exe" (
  "%~dp0python\python.exe" -X utf8 -B start.py
) else (
  python -X utf8 -B start.py
)
if errorlevel 1 pause
