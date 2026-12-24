@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "MAOMAO_LAUNCH_DIR=%~dp0"

rem 解除从网络下载产生的 Zone.Identifier 锁定标记（跳过 data 目录）
powershell -NoProfile -ExecutionPolicy Bypass -Command "$root = $env:MAOMAO_LAUNCH_DIR; Get-ChildItem -LiteralPath $root -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\data\\' } | ForEach-Object { try { Unblock-File -LiteralPath $_.FullName -ErrorAction SilentlyContinue } catch {} }" >nul 2>nul

rem Prefer the Python installed under LOCALAPPDATA (the WindowsApps alias is unreliable)
set "PYEXE=%LOCALAPPDATA%\Python\bin\python.exe"
if exist "%PYEXE%" goto run

python -c "import sys" >nul 2>nul
if not errorlevel 1 (
  set "PYEXE=python"
  goto run
)

py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 (
  set "PYEXE=py"
  goto run
)

set "PYEXE=python"

:run
"%PYEXE%" gui_app.py %*
echo.
echo Script finished.
pause
