# 构建可执行文件（需要先安装 requirements 与 pyinstaller）
#   scripts\build.ps1            -> dist\LeigodAutoStop.exe（单文件便携版）
#   scripts\build.ps1 -Onedir    -> dist\onedir\LeigodAutoStop\（安装包使用，启动更快）
param([switch]$Onedir)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

python scripts/make_icon.py

$common = @(
    "--noconfirm", "--clean", "--windowed",
    "--name", "LeigodAutoStop",
    "--icon", "assets/app.ico",
    "--version-file", "assets/version_info.txt",
    "--hidden-import", "win32api",
    "--hidden-import", "win32event",
    "--hidden-import", "winerror",
    "--hidden-import", "win32gui",
    "--hidden-import", "win32con"
)

if ($Onedir) {
    python -m PyInstaller @common --onedir --distpath "dist/onedir" launcher.py
    Write-Host ""
    Write-Host "构建完成：dist\onedir\LeigodAutoStop\LeigodAutoStop.exe"
} else {
    python -m PyInstaller @common --onefile "--add-data=assets;assets" launcher.py
    Write-Host ""
    Write-Host "构建完成：dist\LeigodAutoStop.exe"
}
