"""通用工具函数。"""

from __future__ import annotations

import time
from datetime import datetime


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}小时{minutes:02d}分"
    if minutes:
        return f"{minutes}分{secs:02d}秒"
    return f"{secs}秒"


def clock_text(ts: float | None) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def monotonic_age(ts: float | None) -> float | None:
    return None if ts is None else time.time() - ts


def tray_icon_visible(show_tray_icon: bool, window_visible: bool) -> bool:
    """托盘图标是否应该显示。

    关闭「显示托盘图标」后：主窗口不在时图标立即消失；主窗口还开着时图标先保留，
    等下次关闭主窗口再消失，避免设置过程中图标突然不见、也留一个改回来的入口。
    """
    return bool(show_tray_icon or window_visible)
