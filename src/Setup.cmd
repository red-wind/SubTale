@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
title SubTale
pushd "%~dp0" || exit /b 1
if not exist "python\python.exe" (
    echo Extract the entire folder before running this command.
    pause
    exit /b 1
)
"python\python.exe" -X utf8 -u "app\deploy.py" --ui auto --choose
set "rc=%errorlevel%"
popd
echo.
echo Press any key to close.
pause >nul
exit /b %rc%
