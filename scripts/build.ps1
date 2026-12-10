# 构建单文件 exe（需要先安装 requirements 与 pyinstaller）
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

python scripts/make_icon.py
python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name LeigodAutoStop `
    --icon assets/app.ico `
    --version-file assets/version_info.txt `
    --add-data "assets;assets" `
    --hidden-import win32api `
    --hidden-import win32event `
    --hidden-import winerror `
    --hidden-import win32gui `
    --hidden-import win32con `
    launcher.py

Write-Host ""
Write-Host "构建完成：dist\LeigodAutoStop.exe"
