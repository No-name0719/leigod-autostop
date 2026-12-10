"""应用路径与雷神安装目录探测。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "LeigodAutoStop"
APP_TITLE = "雷神自动停加速"
APP_VERSION = "1.0.0"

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


def find_install_dir(override: str = "") -> Path | None:
    """按 配置 → 运行进程 → 常见目录 的顺序定位雷神安装目录。"""
    if override:
        path = Path(override)
        if _looks_like_install(path):
            return path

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
