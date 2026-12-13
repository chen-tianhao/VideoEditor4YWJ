@echo off
chcp 65001 >nul 2>&1
setlocal enabledelayedexpansion
cd /d "%~dp0"
title VideoEditor4YWJ

set "CHECK=0"
if /i "%~1"=="--check" set "CHECK=1"

echo.
echo   VideoEditor4YWJ  简易视频编辑器
echo   ==================================

rem ---------- 1. 定位 Python（优先复用已装好 PySide6 的解释器）----------
set "PY="
set "PY_FALLBACK="
call :probe "py -3"
call :probe "python"
if not defined PY set "PY=!PY_FALLBACK!"
if not defined PY goto :no_python

for /f "delims=" %%v in ('%PY% -c "import sys;print(sys.version.split()[0])"') do set "PYVER=%%v"
echo   [1/3] Python !PYVER!  （解释器：%PY%）

rem ---------- 2. PySide6 ----------
%PY% -c "import PySide6" >nul 2>&1
if not errorlevel 1 goto :pyside_ok

echo   [2/3] 该解释器缺少 PySide6，开始安装（首次约 60-100 MB）...
%PY% -m pip --version >nul 2>&1
if errorlevel 1 (
    echo         正在引导 pip...
    %PY% -m ensurepip --upgrade >nul 2>&1
)
%PY% -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
    echo         默认源失败，改用清华镜像重试...
    %PY% -m pip install --disable-pip-version-check -q -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
)
%PY% -c "import PySide6" >nul 2>&1
if errorlevel 1 goto :pip_fail
echo         安装完成。

:pyside_ok
for /f "delims=" %%v in ('%PY% -c "import PySide6;print(PySide6.__version__)"') do set "PSVER=%%v"
echo   [2/3] PySide6 !PSVER!

rem ---------- 3. ffmpeg ----------
set "FFOK=0"
where ffmpeg >nul 2>&1
if not errorlevel 1 set "FFOK=1"
if exist "C:/ffmpeg/bin/ffmpeg.exe" set "FFOK=1"
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe" set "FFOK=1"

if "!FFOK!"=="1" (
    echo   [3/3] ffmpeg 已找到。
    goto :ff_done
)
echo   [3/3] 未在 PATH 中找到 ffmpeg。
echo         程序启动后会引导你指定路径，也可以现在自动安装。
if "!CHECK!"=="1" goto :ff_done
where winget >nul 2>&1
if errorlevel 1 (
    echo         未找到 winget，请从 https://ffmpeg.org/download.html 手动下载后解压。
    goto :ff_done
)
set "ANS="
set /p "ANS=         用 winget 安装 ffmpeg 吗？(y/N) "
if /i not "!ANS!"=="y" goto :ff_done
winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
echo         安装结束后请重新运行本脚本，以刷新 PATH。

:ff_done
if "!CHECK!"=="1" (
    echo.
    echo   环境检查完成，可以直接运行。
    endlocal
    exit /b 0
)

rem ---------- 启动 ----------
echo.
%PY% main.py %*
if errorlevel 1 (
    echo.
    echo   程序异常退出，错误码 !errorlevel!。
    pause
)
endlocal
exit /b 0

rem ---------- 子过程：探测某个解释器 ----------
:probe
set "CAND=%~1"
%CAND% -c "import sys;raise SystemExit(0 if sys.version_info>=(3,9) else 1)" >nul 2>&1
if errorlevel 1 exit /b 0
if not defined PY_FALLBACK set "PY_FALLBACK=%CAND%"
%CAND% -c "import PySide6" >nul 2>&1
if not errorlevel 1 if not defined PY set "PY=%CAND%"
exit /b 0

rem ---------- 失败分支 ----------
:no_python
echo.
echo   [x] 没有找到可用的 Python（需要 3.9 或更高版本）。
echo       下载：https://www.python.org/downloads/
echo       安装时务必勾选 "Add python.exe to PATH"。
echo.
pause
endlocal
exit /b 1

:pip_fail
echo.
echo   [x] PySide6 安装失败。
echo       可手动执行：%PY% -m pip install PySide6
echo       网络受限时加镜像：%PY% -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple PySide6
echo.
pause
endlocal
exit /b 1
