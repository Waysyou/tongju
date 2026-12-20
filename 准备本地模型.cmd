@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "%~dp0python\python.exe" (
  "%~dp0python\python.exe" -X utf8 -B -u tools\setup_spark.py
) else (
  python -X utf8 -B -u tools\setup_spark.py
)
pause
