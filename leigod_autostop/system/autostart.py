"""开机自启（当前用户 Run 键）。"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import winreg

from ..paths import is_frozen

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "LeigodAutoStop"


def _pythonw() -> str:
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.exists() else exe)


def launch_command() -> str:
    if is_frozen():
        return f'"{sys.executable}" --minimized'
    script = Path(__file__).resolve().parent.parent.parent / "run.pyw"
    return f'"{_pythonw()}" "{script}" --minimized'


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(value)
    except OSError:
        return False


def set_enabled(enabled: bool) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
        log.info("开机自启已%s", "启用" if enabled else "关闭")
        return True
    except OSError:
        log.warning("设置开机自启失败", exc_info=True)
        return False
