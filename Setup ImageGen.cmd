@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
if errorlevel 1 (
  echo.
  echo Setup did not finish. Read the reason above and run Setup again.
) else (
  echo.
  echo Setup is complete. Double-click Start ImageGen.cmd.
)
pause
