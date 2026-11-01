@echo off
cd /d "%~dp0"
title Bilibili Player
if not exist ".venv\Scripts\python.exe" (
    echo Environment not installed. Please run setup.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" main.py
if errorlevel 1 (
    echo.
    echo [FAILED] See the message above, or re-run setup.bat.
    pause
)
