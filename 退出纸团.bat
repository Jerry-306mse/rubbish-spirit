@echo off
chcp 65001 >nul
title 纸团 · 退出
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(electron|python|pythonw)\.exe$' -and $_.CommandLine -like '*rubbish-spirit*' } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch {} }"
echo 纸团已经走了。
timeout /t 1 >nul