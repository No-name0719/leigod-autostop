"""关机拦截：在系统结束进程前先停止加速。"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

import win32api
import win32con
import win32gui

log = logging.getLogger(__name__)

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016


class ShutdownGuard(threading.Thread):
    """创建一个隐藏顶层窗口，拦截 WM_QUERYENDSESSION。

    回调必须尽快返回（默认最多 8 秒），否则系统会提示程序未响应。
    """

    def __init__(self, on_shutdown: Callable[[], None], budget_seconds: float = 8.0) -> None:
        super().__init__(name="ShutdownGuard", daemon=True)
        self._on_shutdown = on_shutdown
        self._budget = budget_seconds
        self._ready = threading.Event()
        self._stopped = threading.Event()
        self._hwnd: int | None = None
        self._class_name = f"LeigodAutoStopGuard{id(self)}"

    @property
    def ready(self) -> bool:
        return self._ready.is_set()

    def wait_ready(self, timeout: float = 3.0) -> bool:
        return self._ready.wait(timeout)

    def run(self) -> None:
        try:
            wc = win32gui.WNDCLASS()
            wc.hInstance = win32api.GetModuleHandle(None)
            wc.lpszClassName = self._class_name
            wc.lpfnWndProc = self._wndproc
            atom = win32gui.RegisterClass(wc)
            self._hwnd = win32gui.CreateWindow(atom, "LeigodAutoStop 关机保护", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None)
            self._ready.set()
            log.info("关机拦截窗口已就绪 hwnd=%s", self._hwnd)
            win32gui.PumpMessages()
        except Exception:
            log.exception("关机拦截窗口启动失败")
            self._ready.set()

    def _wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_QUERYENDSESSION:
            log.info("收到系统关机/注销通知，先停止加速")
            started = time.time()
            try:
                self._on_shutdown()
            except Exception:
                log.exception("关机前停止加速失败")
            finally:
                self._stopped.set()
                log.info("关机前处理完成，耗时 %.2fs", time.time() - started)
            return 1
        if msg == WM_ENDSESSION:
            return 0
        if msg == win32con.WM_CLOSE:
            win32gui.DestroyWindow(hwnd)
            return 0
        if msg == win32con.WM_DESTROY:
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def stop(self) -> None:
        if self._hwnd:
            try:
                win32gui.PostMessage(self._hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
