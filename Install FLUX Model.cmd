@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-flux.ps1"
set "result=%ERRORLEVEL%"
echo.
pause
exit /b %result%
