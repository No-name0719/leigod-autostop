"""监控状态机测试（不依赖真实雷神/桌面/账号）。"""

from __future__ import annotations

from dataclasses import dataclass

from leigod_autostop.core.monitor import Monitor, MonitorSettings
from leigod_autostop.leigod.api import TimeInfo
from leigod_autostop.leigod.engine import StopResult
from leigod_autostop.leigod.logs import AcceleratingEvent
from leigod_autostop.system.games import PlayingInfo


@dataclass
class FakeWatcher:
    last_event: AcceleratingEvent | None
    log_age: float | None = 1.0
    available: bool = True
    current_file: None = None
    last_pause_blocked_ts: float = 0.0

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


class FakeAccount:
    def __init__(self, paused: bool = False, available: bool = True) -> None:
        self.paused = paused
        self.available_flag = available
        self.pause_calls = 0
        self.recover_calls = 0
        self.last_error = ""
        self.time_text = "18小时45分"
        self.seconds = 67500

    def available(self) -> bool:
        return self.available_flag

    def cached(self) -> TimeInfo | None:
        if not self.available_flag:
            return None
        return TimeInfo(self.paused, self.seconds, self.time_text, 1, "", {})

    def pause(self) -> bool:
        self.pause_calls += 1
        if self.available_flag:
            self.paused = True
            return True
        return False

    def recover(self) -> bool:
        self.recover_calls += 1
        if self.available_flag:
            self.paused = False
            return True
        return False


def make_monitor(
    event: AcceleratingEvent | None,
    idle_seconds: float,
    log_age: float = 1.0,
    engine: FakeEngine | None = None,
    account: FakeAccount | None = None,
    playing: PlayingInfo | None = None,
    settings: MonitorSettings | None = None,
    now: float = 1000.0,
    blocked_ts: float = 0.0,
    initial_paused_by_us: bool = False,
):
    emitted: list[tuple[str, str, str]] = []
    engine = engine or FakeEngine()
    account = account or FakeAccount()
    paused_changes: list[bool] = []
    monitor = Monitor(
        FakeWatcher(event, log_age=log_age, last_pause_blocked_ts=blocked_ts),
        engine,
        FakeIdle(idle_seconds),
        settings or MonitorSettings(),
        emit=lambda level, title, message: emitted.append((level, title, message)),
        account=account,
        client_running=lambda: True,
        engine_running=lambda: True,
        playing_detector=lambda patterns, idle, exclude: playing or PlayingInfo(False),
        clock=lambda: now,
        initial_paused_by_us=initial_paused_by_us,
        on_paused_change=paused_changes.append,
    )
    return monitor, engine, account, emitted, paused_changes


def running_event(free: bool = False, ts: float = 500.0) -> AcceleratingEvent:
    return AcceleratingEvent(ts, "running", 8712, "杀戮尖塔2", free, "华南-香港-3513", 18959, "")


def normal_event(ts: float = 500.0) -> AcceleratingEvent:
    return AcceleratingEvent(ts, "normal", 8712, "杀戮尖塔2", False, "", None, "")


def test_idle_reminder_then_pause():
    event = running_event()
    settings = MonitorSettings(idle_remind_seconds=900, pause_grace_seconds=300)

    monitor, engine, account, emitted, _ = make_monitor(event, idle_seconds=16 * 60, settings=settings)
    snap = monitor.tick()
    assert snap.accelerating and snap.billing == "计时中"
    assert account.pause_calls == 0
    assert any("长时间无操作" in title for _, title, _ in emitted)

    monitor, engine, account, emitted, changes = make_monitor(event, idle_seconds=21 * 60, settings=settings)
    monitor.tick()
    assert account.pause_calls == 1
    assert engine.stop_calls == [-1]  # 暂停后附带清理加速
    assert changes[-1] is True
    assert any("已暂停计时" in title for _, title, _ in emitted)

    # 已暂停后不再重复动作
    monitor.tick()
    assert account.pause_calls == 1


def test_no_action_before_threshold():
    monitor, engine, account, emitted, _ = make_monitor(running_event(), idle_seconds=10 * 60)
    snap = monitor.tick()
    assert snap.accelerating
    assert emitted == []
    assert account.pause_calls == 0
    assert engine.stop_calls == []


def test_steam_free_is_not_special():
    # Steam 是否免费与账号计时无关，空闲照样暂停
    monitor, engine, account, emitted, _ = make_monitor(running_event(free=True), idle_seconds=60 * 60)
    snap = monitor.tick()
    assert snap.billing == "计时中"
    assert account.pause_calls == 1


def test_stale_log_pauses_when_idle():
    monitor, engine, account, emitted, _ = make_monitor(
        running_event(), idle_seconds=20 * 60, log_age=10 * 60, now=1000.0
    )
    snap = monitor.tick()
    assert snap.stale
    assert account.pause_calls == 1


def test_stale_while_playing_does_not_pause():
    monitor, engine, account, emitted, _ = make_monitor(
        running_event(),
        idle_seconds=60,
        log_age=10 * 60,
        playing=PlayingInfo(True, "前台全屏窗口", "game.exe"),
        now=1000.0,
    )
    snap = monitor.tick()
    assert snap.playing
    assert account.pause_calls == 0
    assert any("暂不暂停计时" in message for _, _, message in emitted)


def test_open_game_without_input_is_not_playing():
    monitor, engine, account, emitted, _ = make_monitor(
        running_event(),
        idle_seconds=20 * 60,
        log_age=10 * 60,
        playing=PlayingInfo(True, "检测到游戏进程：game.exe", "game.exe"),
        now=1000.0,
    )
    snap = monitor.tick()
    assert snap.playing is False
    assert account.pause_calls == 1


def test_api_unavailable_falls_back_to_engine_stop():
    account = FakeAccount(available=False)
    monitor, engine, account, emitted, _ = make_monitor(
        running_event(), idle_seconds=20 * 60, account=account, now=1000.0
    )
    monitor.tick()
    assert account.pause_calls == 0
    assert engine.stop_calls == [-1]
    assert any("无法暂停计时" in title for _, title, _ in emitted)


def test_auto_resume_when_start_blocked_by_pause():
    account = FakeAccount(paused=True)
    monitor, engine, account, emitted, changes = make_monitor(
        normal_event(),
        idle_seconds=60,
        account=account,
        now=1000.0,
        blocked_ts=999.0,
        initial_paused_by_us=True,
    )
    monitor.tick()
    assert account.recover_calls == 1
    assert account.paused is False
    assert changes[-1] is False


def test_paused_state_stops_all_automation():
    account = FakeAccount(paused=True)
    monitor, engine, account, emitted, _ = make_monitor(
        normal_event(), idle_seconds=60 * 60, account=account
    )
    snap = monitor.tick()
    assert snap.time_paused is True
    assert snap.headline == "时长已暂停"
    assert account.pause_calls == 0
    assert emitted == []


def test_manual_pause_and_resume():
    monitor, engine, account, emitted, changes = make_monitor(normal_event(), idle_seconds=10)
    monitor.tick()
    assert monitor.pause_timing("test") is True
    assert account.paused is True
    assert changes[-1] is True
    assert monitor.resume_timing("test") is True
    assert account.paused is False
    assert changes[-1] is False


def test_paused_by_other_is_respected():
    # 外部（用户在客户端）恢复计时后，内部标记应清除
    account = FakeAccount(paused=False)
    monitor, engine, account, emitted, changes = make_monitor(
        normal_event(), idle_seconds=10, account=account, initial_paused_by_us=True
    )
    monitor.tick()
    assert monitor.paused_by_us is False
    assert changes and changes[-1] is False


def test_idle_reminder_without_acceleration_event():
    settings = MonitorSettings(idle_remind_seconds=900, pause_grace_seconds=300)
    monitor, engine, account, emitted, _ = make_monitor(None, idle_seconds=16 * 60, settings=settings)
    snap = monitor.tick()
    assert snap.accelerating is False
    assert account.pause_calls == 0
    assert any("长时间无操作" in title for _, title, _ in emitted)


def test_historical_10007_is_ignored_on_startup():
    account = FakeAccount(paused=True)
    monitor, engine, account, emitted, changes = make_monitor(
        normal_event(),
        idle_seconds=60,
        account=account,
        now=1000.0,
        blocked_ts=500.0,
        initial_paused_by_us=True,
    )
    monitor.tick()
    assert account.recover_calls == 0
    assert account.paused is True
