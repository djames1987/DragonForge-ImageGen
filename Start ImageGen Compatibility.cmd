@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0runtime\ready.txt" goto missing
if not exist "%~dp0runtime\ComfyUI_windows_portable\python_embeded\python.exe" goto missing
"%~dp0runtime\ComfyUI_windows_portable\python_embeded\python.exe" -I "%~dp0studio.py" --safe-model-load
if errorlevel 1 pause
exit /b
:missing
echo Run Setup ImageGen.cmd first.
pause
exit /b 1
