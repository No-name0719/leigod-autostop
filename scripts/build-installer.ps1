# 构建安装包（需要 NSIS 3.x 的 makensis）
# 用法：powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1
# 或先设置环境变量 NSIS_DIR 指向 NSIS 安装目录
param([string]$NsisDir = $env:NSIS_DIR)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path "dist\onedir\LeigodAutoStop\LeigodAutoStop.exe")) {
    throw "未找到 onedir 构建，请先运行 scripts\build.ps1 -Onedir"
}

if (-not $NsisDir) {
    $cmd = Get-Command makensis -ErrorAction SilentlyContinue
    if ($cmd) { $NsisDir = Split-Path -Parent $cmd.Source }
}

if (-not $NsisDir -or -not (Test-Path (Join-Path $NsisDir "makensis.exe"))) {
    throw "未找到 makensis。请安装 NSIS 或设置环境变量 NSIS_DIR 指向 NSIS 目录（含 makensis.exe）。"
}

& (Join-Path $NsisDir "makensis.exe") /V2 "installer\leigod-autostop.nsi"
if ($LASTEXITCODE -ne 0) {
    throw "NSIS 编译失败"
}

$out = "dist\LeigodAutoStop-Setup-1.0.0.exe"
Get-Item $out | Select-Object Name, Length
Write-Host "安装包：$out"
