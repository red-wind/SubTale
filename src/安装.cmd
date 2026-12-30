@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
title SubTale
pushd "%~dp0" || exit /b 1
if not exist "python\python.exe" (
    echo 请先把整个压缩包解压到普通文件夹，再重新运行。
    pause
    exit /b 1
)
"python\python.exe" -X utf8 -u "app\deploy.py" --ui zh --choose
set "rc=%errorlevel%"
popd
echo.
echo 按任意键关闭窗口
pause >nul
exit /b %rc%
