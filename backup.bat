@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist "%~dp0runtime\python.exe" (
  "%~dp0runtime\python.exe" tools\backup.py %*
) else (
  ".venv\Scripts\python.exe" tools\backup.py %*
)
pause
