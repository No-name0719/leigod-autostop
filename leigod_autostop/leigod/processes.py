"""雷神相关进程探测。"""

from __future__ import annotations

import time

import psutil

CLIENT_EXE = "leigod.exe"
ENGINE_EXE = "leishensdk.exe"

_cache_time = 0.0
_cache_names: set[str] = set()


def _names(ttl: float = 1.0) -> set[str]:
    global _cache_time, _cache_names
    now = time.time()
    if now - _cache_time < ttl:
        return _cache_names
    names: set[str] = set()
    for proc in psutil.process_iter(["name"]):
        name = (proc.info.get("name") or "").lower()
        if name:
            names.add(name)
    _cache_time, _cache_names = now, names
    return names


def client_running() -> bool:
    return CLIENT_EXE in _names()


def engine_running() -> bool:
    return ENGINE_EXE in _names()


def acceleration_tool_running() -> bool:
    """加速时引擎会拉起 tool_*.exe 代理进程，可作为「引擎认为正在加速」的旁证。"""
    return any(name.startswith("tool_") and name.endswith(".exe") for name in _names())


def leigod_process_count() -> int:
    return sum(1 for name in _names() if name in {CLIENT_EXE, ENGINE_EXE})
