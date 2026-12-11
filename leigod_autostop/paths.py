"""应用路径与雷神安装目录探测。"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

APP_NAME = "LeigodAutoStop"
APP_TITLE = "雷神计时守护"
APP_VERSION = "1.0.4"
IPC_SERVER_NAME = "LeigodAutoStop-Show-MainWindow"

# 常见安装位置，按优先级排列（找不到时用户可在设置里手动指定）
_COMMON_DIRS = (
    r"D:\games\helper\LeiGod_Acc",
    r"C:\Program Files\LeiGod",
    r"C:\Program Files (x86)\LeiGod",
    r"C:\Program Files\leigod",
    r"C:\Program Files (x86)\leigod",
)


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    override = os.environ.get("LEIGOD_AUTOSTOP_CONFIG")
    if override:
        return Path(override)
    return app_data_dir() / "config.json"


def state_path() -> Path:
    override = os.environ.get("LEIGOD_AUTOSTOP_STATE")
    if override:
        return Path(override)
    return app_data_dir() / "state.json"


def app_log_path() -> Path:
    logs = app_data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    return logs / "leigod-autostop.log"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_path(relative: str) -> Path:
    """兼容源码运行与 PyInstaller 打包后的资源路径。"""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative


def candidate_install_dirs() -> list[Path]:
    dirs: list[Path] = []
    env_dir = os.environ.get("LEIGOD_HOME")
    if env_dir:
        dirs.append(Path(env_dir))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Programs" / "leigod")
        dirs.append(Path(local) / "leigod")
    dirs.extend(Path(p) for p in _COMMON_DIRS)
    return dirs


def _looks_like_install(path: Path) -> bool:
    return (path / "leigod.exe").is_file() and (path / "resources").is_dir()


def _clean_registry_path(value: str) -> Path | None:
    """把注册表里的 InstallLocation / DisplayIcon 规整成目录。"""
    text = str(value or "").strip().strip('"')
    if not text:
        return None
    # DisplayIcon 常见形式："C:\...\leigod.exe",0
    text = text.split(",")[0].strip().strip('"')
    path = Path(text)
    if path.suffix.lower() == ".exe":
        path = path.parent
    return path if str(path) else None


def _registry_install_dirs() -> list[Path]:
    """从卸载注册表读取雷神安装目录，覆盖非默认安装路径（普通权限可读）。"""
    try:
        import winreg
    except ImportError:  # 非 Windows 环境
        return []

    uninstall = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    roots = (
        (winreg.HKEY_CURRENT_USER, uninstall),
        (winreg.HKEY_LOCAL_MACHINE, uninstall),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    found: list[Path] = []
    for root, sub in roots:
        try:
            with winreg.OpenKey(root, sub) as key:
                count = winreg.QueryInfoKey(key)[0]
                for index in range(count):
                    try:
                        name = winreg.EnumKey(key, index)
                        with winreg.OpenKey(key, name) as item:
                            try:
                                display, _ = winreg.QueryValueEx(item, "DisplayName")
                            except OSError:
                                continue
                            display_name = str(display)
                            # 排除本工具自己的卸载项（DisplayName 也含“雷神/Leigod”）
                            if "计时守护" in display_name or "autostop" in display_name.lower():
                                continue
                            if not re.search(r"雷神|leigod", display_name, re.I):
                                continue
                            location = None
                            for value_name in ("InstallLocation", "DisplayIcon"):
                                try:
                                    location, _ = winreg.QueryValueEx(item, value_name)
                                except OSError:
                                    continue
                                if location:
                                    break
                            path = _clean_registry_path(location) if location else None
                            if path is not None and path not in found:
                                found.append(path)
                    except OSError:
                        continue
        except OSError:
            continue
    return found


def _process_install_dir() -> Path | None:
    try:  # 运行中的客户端进程（普通权限下可能拿不到路径，失败不影响）
        import psutil

        for proc in psutil.process_iter(["name", "exe"]):
            if (proc.info.get("name") or "").lower() == "leigod.exe":
                exe = proc.info.get("exe")
                if exe:
                    parent = Path(exe).parent
                    if _looks_like_install(parent):
                        return parent
    except Exception:
        pass
    return None


def read_client_version(install_dir: Path | None) -> str:
    """优先读安装目录 version_f.txt；注册表 DisplayVersion 可能滞后。"""
    if not install_dir:
        return ""
    path = Path(install_dir) / "version_f.txt"
    try:
        text = path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""
    return text.splitlines()[0].strip() if text else ""


def find_install_dir(override: str = "") -> Path | None:
    """按 配置 → LEIGOD_HOME → 运行进程 → 注册表 → 常见目录 定位安装目录。"""
    if override:
        path = Path(override)
        if _looks_like_install(path):
            return path

    env_home = os.environ.get("LEIGOD_HOME")
    if env_home:
        path = Path(env_home)
        if _looks_like_install(path):
            return path

    from_process = _process_install_dir()
    if from_process is not None:
        return from_process

    for path in _registry_install_dirs():
        if _looks_like_install(path):
            return path

    for path in candidate_install_dirs():
        if _looks_like_install(path):
            return path
    return None


def find_log_dir(install_dir: Path | None, override: str = "") -> Path | None:
    if override:
        path = Path(override)
        if path.is_dir():
            return path
    if install_dir:
        path = install_dir / "resources" / "llogs"
        if path.is_dir():
            return path
    return None
