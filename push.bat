@echo off
setlocal
cd /d "%~dp0"
title Push to GitHub

set "GITDIR=C:\Users\Van\.workbuddy\binaries\PortableGit\versions\1.2.0"
set "PATH=%GITDIR%\mingw64\bin;%GITDIR%\mingw64\libexec\git-core;%PATH%"

echo ==================================================
echo  Pushing bili-downloader to GitHub
echo  Repo: https://github.com/VancoCN/bili-downloader
echo ==================================================
echo.
echo If GitHub asks you to sign in, finish it in the browser window.
echo.

git -c http.sslVerify=false -c credential.helper=manager push -u origin main

if errorlevel 1 (
    echo.
    echo [FAILED] Copy the messages above and send them back.
    echo Tip: you can also use a personal access token instead.
) else (
    echo.
    echo Done! Now open:
    echo   https://github.com/VancoCN/bili-downloader/actions
    echo The build starts automatically after the push.
)
echo.
pause
