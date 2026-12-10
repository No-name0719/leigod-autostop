"""空闲时间与会话锁定检测（Win32）。"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


DESKTOP_SWITCHDESKTOP = 0x0100


def idle_seconds() -> float:
    """距离最后一次键盘/鼠标输入的秒数。"""
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not _user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    now = _kernel32.GetTickCount() & 0xFFFFFFFF
    elapsed = (now - info.dwTime) & 0xFFFFFFFF
    return elapsed / 1000.0


def session_locked() -> bool:
    """当前会话是否已锁定 / 处于 UAC 安全桌面。"""
    handle = _user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
    if not handle:
        return True
    _user32.CloseDesktop(handle)
    return False


class IdleTracker:
    """把「锁屏时长」也算进空闲，避免锁屏后空闲时间被清零。"""

    def __init__(self) -> None:
        self._locked_since: float | None = None

    def poll(self) -> tuple[float, bool]:
        locked = session_locked()
        now = time.time()
        if locked:
            if self._locked_since is None:
                self._locked_since = now
            return max(idle_seconds(), now - self._locked_since), True
        self._locked_since = None
        return idle_seconds(), False

    def reset(self) -> None:
        self._locked_since = None
