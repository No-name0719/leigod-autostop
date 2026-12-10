"""雷神客户端日志监听与解析。

日志位置：<安装目录>/resources/llogs/main-YYYY-M-D.log
关键行：  [pid][2026-12-03 23:19:18.701] [debug] notify [accelerating-status-change] {...}

客户端只在「开始/停止加速」时写入状态事件，另外每 5 分钟写一次 api 心跳，
因此「最后状态为 running + 日志很久没更新」可判定为客户端已退出但可能仍在计时。
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

_STATUS_MARKER = "[accelerating-status-change]"
_LINE_TS_RE = re.compile(r"^\[\d+\]\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})\]")
_FILE_RE = re.compile(r"^main-(\d{4})-(\d{1,2})-(\d{1,2})\.log$")
_FALLBACK_GAME_RE = re.compile(r'"game_id":\s*(\d+)')
_FALLBACK_FREE_RE = re.compile(r'"isFreeTime":\s*(true|false)')
_FALLBACK_NAME_RE = re.compile(r'"game_name":\s*"([^"]*)"')


@dataclass(frozen=True)
class AcceleratingEvent:
    ts: float
    status: str  # running / normal / before-start
    game_id: int | None
    game_name: str
    is_free: bool
    line_name: str
    area_id: int | None
    raw: str

    @property
    def running(self) -> bool:
        return self.status == "running"

    @property
    def stopped(self) -> bool:
        return self.status == "normal"


def parse_timestamp(text: str) -> float | None:
    match = _LINE_TS_RE.match(text)
    if not match:
        return None
    try:
        return time.mktime(time.strptime(match.group(1), "%Y-%m-%d %H:%M:%S.%f"))
    except ValueError:
        return None


def parse_line(line: str) -> AcceleratingEvent | None:
    """解析单行日志，返回状态事件（非状态行返回 None）。"""
    if not line or _STATUS_MARKER not in line:
        return None
    index = line.find(_STATUS_MARKER) + len(_STATUS_MARKER)
    payload = line[index:].strip()
    if not payload.startswith("{"):
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(payload)
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(obj, dict):
        return None

    status = str(obj.get("status") or "").lower()
    if status not in {"running", "normal", "before-start"}:
        return None

    option = obj.get("option") or {}
    if not isinstance(option, dict):
        option = {}

    ts = parse_timestamp(line) or time.time()
    game_id = _to_int(option.get("game_id") if option.get("game_id") is not None else obj.get("id"))
    name = str(option.get("game_name") or "").strip()
    is_free = bool(option.get("isFreeTime"))
    if game_id == 109:  # Steam 商店/社区，客户端标记为免费
        is_free = True
    return AcceleratingEvent(
        ts=ts,
        status=status,
        game_id=game_id,
        game_name=name,
        is_free=is_free,
        line_name=str(option.get("show_name") or "").strip(),
        area_id=_to_int(option.get("area_id")),
        raw=line,
    )


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_fallback_line(line: str) -> AcceleratingEvent | None:
    """状态事件缺失时，用 ipc handle start-acc / stop-acc 兜底。"""
    if "ipc handle stop-acc" in line:
        ts = parse_timestamp(line) or time.time()
        return AcceleratingEvent(ts, "normal", None, "", False, "", None, line)
    if "ipc handle start-acc" in line:
        ts = parse_timestamp(line) or time.time()
        game_id = _to_int(_FALLBACK_GAME_RE.search(line).group(1)) if _FALLBACK_GAME_RE.search(line) else None
        name_match = _FALLBACK_NAME_RE.search(line)
        free_match = _FALLBACK_FREE_RE.search(line)
        is_free = bool(free_match and free_match.group(1) == "true")
        if game_id == 109:
            is_free = True
        return AcceleratingEvent(
            ts,
            "before-start",
            game_id,
            name_match.group(1) if name_match else "",
            is_free,
            "",
            None,
            line,
        )
    return None


class LogWatcher:
    """增量尾随最新的 main-*.log，处理滚动/截断/日期切换。"""

    def __init__(self, log_dir: Path | None = None) -> None:
        self._lock = threading.RLock()
        self.log_dir = Path(log_dir) if log_dir else None
        self._path: Path | None = None
        self._offset = 0
        self._buffer = b""
        self._last_write = 0.0
        self._last_event: AcceleratingEvent | None = None
        self._last_poll = 0.0
        self._last_pause_blocked_ts = 0.0

    @property
    def last_pause_blocked_ts(self) -> float:
        """最近一次「因时长暂停而无法开始加速」的时间戳（startAcc error 10007）。"""
        return self._last_pause_blocked_ts

    def set_log_dir(self, log_dir: Path | None) -> None:
        with self._lock:
            if log_dir != self.log_dir:
                self.log_dir = Path(log_dir) if log_dir else None
                self._reset()

    @property
    def available(self) -> bool:
        return self._path is not None and self._path.exists()

    @property
    def current_file(self) -> Path | None:
        return self._path

    @property
    def last_write_ts(self) -> float:
        return self._last_write

    @property
    def last_event(self) -> AcceleratingEvent | None:
        return self._last_event

    @property
    def log_age(self) -> float | None:
        if not self._last_write:
            return None
        return max(0.0, time.time() - self._last_write)

    def _reset(self) -> None:
        self._path = None
        self._offset = 0
        self._buffer = b""
        self._last_write = 0.0
        self._last_event = None

    def _resolve(self) -> Path | None:
        if not self.log_dir or not self.log_dir.is_dir():
            return None
        best: tuple[tuple[int, int, int], Path] | None = None
        for path in self.log_dir.iterdir():
            match = _FILE_RE.match(path.name)
            if not match:
                continue
            key = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
            if best is None or key > best[0]:
                best = (key, path)
        return best[1] if best else None

    def poll(self) -> list[AcceleratingEvent]:
        """读取新增日志行，返回新解析出的状态事件。"""
        with self._lock:
            self._last_poll = time.time()
            path = self._resolve()
            if path is None:
                if self._path is not None:
                    self._reset()
                return []
            if self._path is None or path != self._path:
                self._path = path
                self._offset = 0
                self._buffer = b""
            try:
                stat = path.stat()
            except OSError:
                return []
            self._last_write = stat.st_mtime
            if stat.st_size < self._offset:
                self._offset = 0
                self._buffer = b""
            if stat.st_size == self._offset:
                return []
            try:
                with path.open("rb") as handle:
                    handle.seek(self._offset)
                    chunk = handle.read()
                    self._offset = handle.tell()
            except OSError:
                return []

            data = self._buffer + chunk
            data, _, tail = data.rpartition(b"\n")
            self._buffer = tail if tail else b""
            if not data:
                return []
            text = data.decode("utf-8", errors="replace")
            return self._parse_lines(text.splitlines())

    def _parse_lines(self, lines: list[str]) -> list[AcceleratingEvent]:
        events: list[AcceleratingEvent] = []
        for line in lines:
            if "startAcc error" in line and '"code":10007' in line:
                self._last_pause_blocked_ts = parse_timestamp(line) or time.time()
                log.info("检测到客户端因时长暂停而无法开始加速")
            event = parse_line(line)
            if event is None:
                event = parse_fallback_line(line)
            if event is None:
                continue
            # before-start 仅用于补全游戏信息，是否「加速中」由 running/normal 决定
            events.append(event)
            self._last_event = event
        return events

    def reset_state(self) -> None:
        """丢弃当前加速状态（例如用户手动确认已停止）。"""
        with self._lock:
            self._last_event = None
