"""游戏/全屏检测，用于判断「用户是否真的在玩」。"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass

import psutil

_user32 = ctypes.windll.user32

MONITOR_DEFAULTTONEAREST = 2
_TOLERANCE = 2


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


@dataclass
class PlayingInfo:
    playing: bool
    reason: str = ""
    foreground: str = ""


def _process_name(pid: int) -> str:
    if not pid:
        return ""
    try:
        return psutil.Process(pid).name()
    except Exception:
        return ""


def foreground_window() -> tuple[int, str, str]:
    """返回 (hwnd, 进程名, 窗口类名)。"""
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return 0, "", ""
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    class_name = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, class_name, 256)
    return hwnd, _process_name(pid.value), class_name.value


def foreground_is_fullscreen(exclude_pids: set[int] | None = None) -> bool:
    """前台窗口是否铺满某个显示器（覆盖无边框全屏游戏）。"""
    hwnd, _, class_name = foreground_window()
    if not hwnd or not _user32.IsWindowVisible(hwnd):
        return False
    if class_name in {"Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"}:
        return False

    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if exclude_pids and pid.value in exclude_pids:
        return False

    rect = wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    monitor = _user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not monitor:
        return False
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    if not _user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    mon = info.rcMonitor
    return (
        rect.left <= mon.left + _TOLERANCE
        and rect.top <= mon.top + _TOLERANCE
        and rect.right >= mon.right - _TOLERANCE
        and rect.bottom >= mon.bottom - _TOLERANCE
    )


def matching_game_processes(patterns: list[str]) -> list[str]:
    matched: list[str] = []
    if not patterns:
        return matched
    lowered = [p.lower() for p in patterns if p]
    for proc in psutil.process_iter(["name"]):
        name = (proc.info.get("name") or "").lower()
        if not name:
            continue
        if any(pattern in name for pattern in lowered):
            matched.append(proc.info["name"])
    return matched


def detect_playing(patterns: list[str], idle_seconds: float, exclude_pids: set[int] | None = None) -> PlayingInfo:
    """启发式判断是否在游戏：配置的进程名优先，其次看「低空闲 + 前台全屏」。"""
    games = matching_game_processes(patterns)
    if games:
        return PlayingInfo(True, f"检测到游戏进程：{games[0]}", games[0])

    if idle_seconds < 60 and foreground_is_fullscreen(exclude_pids):
        _, proc_name, _ = foreground_window()
        return PlayingInfo(True, "前台全屏窗口", proc_name or "")
    return PlayingInfo(False, "")


def current_pid() -> int:
    return os.getpid()
