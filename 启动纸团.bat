@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 纸团 · 启动中

set "ELECTRON=%~dp0node_modules\electron\dist\electron.exe"

if not exist "%ELECTRON%" (
  echo [1/2] 第一次运行，正在下载 Electron（走 npmmirror 镜像）...
  set "ELECTRON_MIRROR=https://npmmirror.com/mirrors/electron/"
  call npm install --registry=https://registry.npmmirror.com
  if not exist "%ELECTRON%" (
    echo.
    echo Electron 没装成功。请先安装 Node.js，或手动执行：
    echo   npm install --registry=https://registry.npmmirror.com
    pause
    exit /b 1
  )
)

if exist "%~dp0spirit.exe" goto launch
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo [2/2] 正在准备 Python 环境...
  python -m venv .venv
  call "%~dp0.venv\Scripts\python.exe" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
)

:launch
start "" "%ELECTRON%" "%~dp0"
exit /b 0
