"""监控状态机测试（不依赖真实雷神/桌面）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pytest

from leigod_autostop.core.monitor import Monitor, MonitorSettings
from leigod_autostop.leigod.engine import StopResult
from leigod_autostop.leigod.logs import AcceleratingEvent
from leigod_autostop.system.games import PlayingInfo


@dataclass
class FakeWatcher:
    last_event: AcceleratingEvent | None
    log_age: float | None = 1.0
    available: bool = True
    current_file: None = None

    def poll(self):
        return []


class FakeEngine:
    def __init__(self, reachable: bool = True, ok: bool = True) -> None:
        self._reachable = reachable
        self._ok = ok
        self.stop_calls: list[int] = []

    def reachable(self, ttl: float = 5.0) -> bool:
        return self._reachable

    def stop(self, game_id: int = -1, timeout: float = 6.0) -> StopResult:
        self.stop_calls.append(game_id)
        return StopResult(self._ok, 200 if self._ok else 500, "", game_id, 0.1)


class FakeIdle:
    def __init__(self, seconds: float, locked: bool = False) -> None:
        self.seconds = seconds
        self.locked = locked

    def poll(self):
        return self.seconds, self.locked


def make_monitor(
    event: AcceleratingEvent | None,
    idle_seconds: float,
    log_age: float = 1.0,
    engine: FakeEngine | None = None,
    playing: PlayingInfo | None = None,
    settings: MonitorSettings | None = None,
    now: float = 1000.0,
):
    emitted: list[tuple[str, str, str]] = []
    engine = engine or FakeEngine()
    monitor = Monitor(
        FakeWatcher(event, log_age=log_age),
        engine,
        FakeIdle(idle_seconds),
        settings or MonitorSettings(),
        emit=lambda level, title, message: emitted.append((level, title, message)),
        client_running=lambda: True,
        engine_running=lambda: True,
        playing_detector=lambda patterns, idle, exclude: playing or PlayingInfo(False),
        clock=lambda: now,
    )
    return monitor, engine, emitted


def running_event(free: bool = False, ts: float = 500.0) -> AcceleratingEvent:
    return AcceleratingEvent(ts, "running", 8712, "杀戮尖塔2", free, "华南-香港-3513", 18959, "")


def test_idle_reminder_then_auto_stop():
    event = running_event()
    settings = MonitorSettings(idle_remind_seconds=900, auto_stop_grace_seconds=300)

    monitor, engine, emitted = make_monitor(event, idle_seconds=16 * 60, settings=settings, now=1000.0)
    snap = monitor.tick()
    assert snap.accelerating and snap.billing == "计费中"
    assert engine.stop_calls == []
    assert any("长时间无操作" in title for _, title, _ in emitted)

    monitor, engine, emitted = make_monitor(event, idle_seconds=21 * 60, settings=settings, now=1000.0)
    monitor.tick()
    assert engine.stop_calls == [-1]
    assert any(level == "success" for level, _, _ in emitted)
    # 停止后同一事件不会重复触发
    monitor.tick()
    assert len(engine.stop_calls) == 1


def test_no_reminder_before_threshold():
    monitor, engine, emitted = make_monitor(running_event(), idle_seconds=10 * 60)
    snap = monitor.tick()
    assert snap.accelerating
    assert emitted == []
    assert engine.stop_calls == []


def test_free_steam_skipped():
    monitor, engine, emitted = make_monitor(running_event(free=True), idle_seconds=60 * 60)
    snap = monitor.tick()
    assert snap.free and snap.billing.startswith("免费")
    assert engine.stop_calls == []
    assert any("免费" in title for _, title, _ in emitted)


def test_stale_log_stops_when_idle():
    monitor, engine, emitted = make_monitor(
        running_event(), idle_seconds=20 * 60, log_age=10 * 60, now=1000.0
    )
    snap = monitor.tick()
    assert snap.stale
    assert engine.stop_calls == [-1]


def test_stale_while_playing_does_not_stop():
    monitor, engine, emitted = make_monitor(
        running_event(),
        idle_seconds=60,
        log_age=10 * 60,
        playing=PlayingInfo(True, "前台全屏窗口", "game.exe"),
        now=1000.0,
    )
    snap = monitor.tick()
    assert snap.playing
    assert engine.stop_calls == []
    assert any("暂不停止" in message for _, _, message in emitted)


def test_open_game_without_input_is_not_playing():
    monitor, engine, emitted = make_monitor(
        running_event(),
        idle_seconds=20 * 60,
        log_age=10 * 60,
        playing=PlayingInfo(True, "检测到游戏进程：game.exe", "game.exe"),
        now=1000.0,
    )
    snap = monitor.tick()
    assert snap.playing is False
    assert engine.stop_calls == [-1]


def test_stale_engine_unreachable_emits_error():
    engine = FakeEngine(reachable=False)
    monitor, engine, emitted = make_monitor(
        running_event(), idle_seconds=20 * 60, log_age=10 * 60, engine=engine, now=1000.0
    )
    snap = monitor.tick()
    assert snap.stale and not snap.engine_reachable
    assert engine.stop_calls == []
    assert any(level == "error" for level, _, _ in emitted)


def test_manual_stop_marks_event_stopped():
    monitor, engine, emitted = make_monitor(running_event(), idle_seconds=60, now=1000.0)
    monitor.tick()
    result = monitor.stop_now("test")
    assert result.ok
    snap = monitor.tick()
    assert snap.accelerating is False
    assert snap.status == "running"  # 日志没更新，但按已停止处理


def test_paused_monitor_skips_actions():
    settings = MonitorSettings(idle_remind_seconds=900, auto_stop_grace_seconds=0)
    monitor, engine, emitted = make_monitor(running_event(), idle_seconds=30 * 60, settings=settings)
    monitor.paused = True
    monitor.tick()
    assert engine.stop_calls == []
    assert emitted == []


def test_stopped_event_memory_survives_restart():
    event = running_event()
    recorded: list[float | None] = []
    monitor = Monitor(
        FakeWatcher(event),
        FakeEngine(),
        FakeIdle(60),
        MonitorSettings(),
        emit=lambda *_: None,
        client_running=lambda: True,
        engine_running=lambda: True,
        playing_detector=lambda *args: PlayingInfo(False),
        clock=lambda: 1000.0,
        on_stopped_event=recorded.append,
    )
    monitor.tick()
    assert monitor.stop_now("test").ok
    assert recorded and recorded[-1] == event.ts

    restarted = Monitor(
        FakeWatcher(event),
        FakeEngine(),
        FakeIdle(60),
        MonitorSettings(),
        emit=lambda *_: None,
        client_running=lambda: True,
        engine_running=lambda: True,
        playing_detector=lambda *args: PlayingInfo(False),
        clock=lambda: 1000.0,
        initial_stopped_event_ts=recorded[-1],
    )
    snap = restarted.tick()
    assert snap.accelerating is False
    assert snap.headline == "已停止加速"
