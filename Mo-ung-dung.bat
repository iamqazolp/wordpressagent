@echo off
rem Mo cua so khoi dong WordPress Agent (uu tien Python nhung di kem bo cai, khong can cai Python rieng).
cd /d "%~dp0"
if exist "%~dp0runtime\pythonw.exe" (
  start "" "%~dp0runtime\pythonw.exe" "%~dp0WordPressAgent.pyw"
  exit /b 0
)
if exist "%~dp0runtime\python.exe" (
  start "" "%~dp0runtime\python.exe" "%~dp0WordPressAgent.pyw"
  exit /b 0
)
where pyw >nul 2>nul
if %errorlevel%==0 (
  start "" pyw -3 WordPressAgent.pyw
  exit /b 0
)
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw WordPressAgent.pyw
  exit /b 0
)
echo [X] Chua tim thay Python 3.11 tro len. Tai tai https://www.python.org/downloads/
echo     Khi cai nho tick o "Add python.exe to PATH", sau do bam dup lai file nay.
pause
exit /b 1
