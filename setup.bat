@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title Bilibili Player - Setup
echo ==================================================
echo  Bilibili Player - environment setup
echo  Requires Python 3.10 - 3.13 (final release).
echo  Python 3.14 alpha/preview will crash the UI.
echo ==================================================
echo.

if exist ".venv\Scripts\python.exe" goto install

set "PYCMD="
call :trypy "py -3.13"
if not defined PYCMD call :trypy "py -3.12"
if not defined PYCMD call :trypy "py -3.11"
if not defined PYCMD call :trypy "python"
if not defined PYCMD call :trypy "py -3"
if not defined PYCMD if exist "%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe" call :tryexe "%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe"

if not defined PYCMD (
    echo [ERROR] No suitable Python found. Need a final release of 3.10 - 3.13.
    echo         Download: https://www.python.org/downloads/
    echo         Tick "Add Python to PATH" during install, then run this script again.
    pause
    exit /b 1
)

echo Using interpreter: %PYCMD%
%PYCMD% -c "import sys;print('Python', sys.version.split()[0])"
echo [1/2] Creating virtual environment .venv ...
%PYCMD% -m venv .venv
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Failed to create .venv
    pause
    exit /b 1
)

:install
echo [2/2] Installing dependencies (2-5 minutes on first run) ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %errorlevel%==0 goto verify

echo.
echo Default index failed, retrying with pypi.org ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt --index-url https://pypi.org/simple
if %errorlevel%==0 goto verify

echo.
echo [ERROR] Dependency installation failed. Check your network and retry.
pause
exit /b 1

:verify
echo Self-check: creating a Qt widget ...
".venv\Scripts\python.exe" -c "import PySide6;from PySide6.QtWidgets import QApplication;QApplication([]);print('  OK  PySide6', PySide6.__version__)"
if not %errorlevel%==0 (
    echo.
    echo [ERROR] Qt self-check failed. This usually means the Python version is wrong.
    echo         Delete .venv, install Python 3.13, then run this script again.
    pause
    exit /b 1
)
goto ok

:ok
echo.
echo Done. Double-click run.bat to start the app.
echo Tip: if ffmpeg is missing, click the install chip at the top-right of the app.
pause
exit /b 0

:trypy
%~1 -c "import sys;raise SystemExit(0 if (3,10)<=sys.version_info[:2]<(3,14) and sys.version_info.releaselevel=='final' else 1)" >nul 2>nul
if %errorlevel%==0 if not defined PYCMD set "PYCMD=%~1"
exit /b 0

:tryexe
"%~1" -c "import sys;raise SystemExit(0 if (3,10)<=sys.version_info[:2]<(3,14) and sys.version_info.releaselevel=='final' else 1)" >nul 2>nul
if %errorlevel%==0 if not defined PYCMD set "PYCMD="%~1""
exit /b 0
