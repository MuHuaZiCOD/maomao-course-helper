@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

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
