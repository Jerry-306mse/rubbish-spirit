@echo off
chcp 65001 >nul
title 纸团 · 演示模式
cd /d "%~dp0"

set "ELECTRON=%~dp0node_modules\electron\dist\electron.exe"
if not exist "%ELECTRON%" (
  echo 还没装 Electron，请先双击「启动纸团.bat」。
  pause
  exit /b 1
)
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo 还没准备 Python 环境，请先双击「启动纸团.bat」。
  pause
  exit /b 1
)

start "" "%ELECTRON%" "%~dp0" --demo
exit /b 0