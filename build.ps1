# 一键出包：先打 Python 大脑，再打外壳安装包。
# 用法：powershell -ExecutionPolicy Bypass -File build.ps1
#       powershell -ExecutionPolicy Bypass -File build.ps1 -Dir   （只出免安装目录，调试用）

param(
    [switch]$Dir,
    [switch]$SkipBrain
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root

$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw "找不到虚拟环境：$py —— 先跑一遍 python -m venv .venv 并装依赖" }

# 正在运行的纸团会占住文件，打包前先请它让路
foreach ($name in @('纸团', 'spirit')) {
    Get-Process -Name $name -ErrorAction SilentlyContinue | Stop-Process -Force
}
Start-Sleep -Seconds 2

if (-not $SkipBrain) {
    Write-Host '→ 打 Python 大脑（PyInstaller）' -ForegroundColor Cyan
    & $py -m pip install -q pyinstaller
    & $py -m PyInstaller --noconfirm --onefile --name spirit `
        --distpath dist --workpath build --specpath build spirit.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 失败' }
    Copy-Item (Join-Path $root 'dist\spirit.exe') (Join-Path $root 'spirit.exe') -Force
}

# 国内网络：Electron 与 NSIS 资源都走镜像
$env:ELECTRON_MIRROR = 'https://npmmirror.com/mirrors/electron/'
$env:ELECTRON_BUILDER_BINARIES_MIRROR = 'https://npmmirror.com/mirrors/electron-builder-binaries/'
$env:CSC_IDENTITY_AUTO_DISCOVERY = 'false'

Write-Host '→ 打外壳' -ForegroundColor Cyan
if ($Dir) {
    npx electron-builder --win --dir
} else {
    npx electron-builder --win
}
if ($LASTEXITCODE -ne 0) { throw 'electron-builder 失败' }

Write-Host ''
Get-ChildItem (Join-Path $root 'release') -Filter '*.exe' |
    Select-Object @{n = '产物'; e = { $_.Name } }, @{n = '大小(MB)'; e = { [math]::Round($_.Length / 1MB, 1) } } |
    Format-Table -AutoSize