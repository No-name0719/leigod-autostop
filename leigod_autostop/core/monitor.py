"""监控状态机：把日志、进程、空闲、引擎连通性合成一个快照，并驱动提醒/停止动作。"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Callable

from ..leigod import processes
from ..leigod.engine import EngineClient, StopResult
from ..leigod.logs import AcceleratingEvent, LogWatcher
from ..system import games
from ..system.idle import IdleTracker
from ..util import format_duration

log = logging.getLogger(__name__)

Emit = Callable[[str, str, str], None]

STATUS_RUNNING = "running"
STATUS_NORMAL = "normal"
STATUS_BEFORE = "before-start"
STATUS_UNKNOWN = "unknown"

# 有进程但长时间无输入，视为「游戏挂着没人玩」，不再当作正在游玩
PLAYING_IDLE_LIMIT = 5 * 60


@dataclass
class Snapshot:
    ts: float = 0.0
    status: str = STATUS_UNKNOWN
    accelerating: bool = False
    free: bool = False
    stale: bool = False
    game_id: int | None = None
    game_name: str = ""
    line_name: str = ""
    client_running: bool = False
    engine_running: bool = False
    engine_reachable: bool = False
    log_available: bool = False
    log_age: float | None = None
    log_file: str = ""
    idle_seconds: float = 0.0
    locked: bool = False
    playing: bool = False
    playing_reason: str = ""
    last_event_ts: float | None = None
    headline: str = "初始化"
    detail: str = ""
    billing: str = "未知"
    tone: str = "muted"

    @property
    def game_title(self) -> str:
        return self.game_name or (f"游戏 #{self.game_id}" if self.game_id else "未知游戏")


@dataclass
class MonitorSettings:
    idle_remind_seconds: float = 15 * 60
    repeat_remind_seconds: float = 10 * 60
    auto_stop_enabled: bool = True
    auto_stop_grace_seconds: float = 5 * 60
    stale_seconds: float = 8 * 60
    skip_free: bool = True
    game_processes: list[str] = field(default_factory=list)


class Monitor:
    def __init__(
        self,
        watcher: LogWatcher,
        engine: EngineClient,
        idle: IdleTracker,
        settings: MonitorSettings,
        emit: Emit | None = None,
        client_running: Callable[[], bool] = processes.client_running,
        engine_running: Callable[[], bool] = processes.engine_running,
        playing_detector: Callable[..., games.PlayingInfo] = games.detect_playing,
        clock: Callable[[], float] = time.time,
        initial_stopped_event_ts: float | None = None,
        on_stopped_event: Callable[[float | None], None] | None = None,
    ) -> None:
        self.watcher = watcher
        self.engine = engine
        self.idle = idle
        self.settings = settings
        self._emit = emit or (lambda level, title, message: None)
        self._client_running = client_running
        self._engine_running = engine_running
        self._detect_playing = playing_detector
        self._clock = clock

        self.snapshot = Snapshot()
        self.paused = False
        self.last_stop: StopResult | None = None
        self._stopped_event_ts: float | None = initial_stopped_event_ts
        self._on_stopped_event = on_stopped_event
        self._remind_event_ts: float | None = None
        self._last_remind_at = 0.0
        self._stale_notice_event_ts: float | None = None
        self._free_notice_event_ts: float | None = None
        self._auto_stop_cooldown_until = 0.0
        self._stop_attempts = 0

    # ------------------------------------------------------------------ 对外
    def stop_now(self, reason: str = "manual") -> StopResult:
        """立即停止加速（停止全部任务）。"""
        if not self.engine.reachable(ttl=0):
            result = StopResult(False, None, "加速引擎未运行或端口不可达")
            self.last_stop = result
            self._emit("error", "停止失败", result.message)
            log.warning("停止失败：%s", result.message)
            return result

        result = self.engine.stop(-1, timeout=5.0)
        self.last_stop = result
        self._stop_attempts += 1
        if result.ok:
            event = self.watcher.last_event
            self._stopped_event_ts = event.ts if event else None
            self._notify_stopped_event()
            self._remind_event_ts = None
            detail = f"耗时 {result.duration * 1000:.0f} ms"
            self._emit("success", "已停止加速", f"雷神加速已关闭（{reason}，{detail}）")
            log.info(
                "停止加速成功 reason=%s game_id=%s code=%s duration=%.2fs",
                reason,
                result.game_id,
                result.code,
                result.duration,
            )
        else:
            message = result.message or f"返回码 {result.code}"
            self._emit("error", "停止失败", f"引擎返回异常：{message}")
            log.warning("停止加速失败 reason=%s code=%s msg=%s", reason, result.code, result.message)
        return result

    def refresh_settings(self, settings: MonitorSettings) -> None:
        self.settings = settings

    # ------------------------------------------------------------------ 主循环
    def tick(self) -> Snapshot:
        now = self._clock()
        for event in self.watcher.poll():
            self._handle_event(event)

        last = self.watcher.last_event
        idle_seconds, locked = self.idle.poll()
        client_running = bool(self._client_running())
        engine_running = bool(self._engine_running())
        engine_reachable = engine_running and self.engine.reachable()

        log_age = self.watcher.log_age
        stale = bool(
            last
            and last.running
            and log_age is not None
            and log_age > self.settings.stale_seconds
        )
        accelerating = bool(last and last.running) and not self._is_stopped(last)
        free = bool(accelerating and last and last.is_free)

        playing = False
        playing_reason = ""
        if accelerating and not free:
            info = self._detect_playing(self.settings.game_processes, idle_seconds, {os.getpid()})
            playing, playing_reason = info.playing, info.reason
            if playing and idle_seconds > PLAYING_IDLE_LIMIT:
                playing, playing_reason = False, ""

        snapshot = Snapshot(
            ts=now,
            status=last.status if last else STATUS_UNKNOWN,
            accelerating=accelerating,
            free=free,
            stale=stale,
            game_id=last.game_id if last else None,
            game_name=last.game_name if last else "",
            line_name=last.line_name if last else "",
            client_running=client_running,
            engine_running=engine_running,
            engine_reachable=engine_reachable,
            log_available=self.watcher.available,
            log_age=log_age,
            log_file=str(self.watcher.current_file.name) if self.watcher.current_file else "",
            idle_seconds=idle_seconds,
            locked=locked,
            playing=playing,
            playing_reason=playing_reason,
            last_event_ts=last.ts if last else None,
            billing=self._billing_text(accelerating, free, stale),
        )

        if not self.paused:
            self._decide(snapshot, last)
        self._fill_text(snapshot)
        self.snapshot = snapshot
        return snapshot

    # ------------------------------------------------------------------ 内部
    def _handle_event(self, event: AcceleratingEvent) -> None:
        if event.status == STATUS_NORMAL:
            self._stopped_event_ts = None
            self._notify_stopped_event()
            self._remind_event_ts = None
        log.debug("日志事件 status=%s game=%s free=%s", event.status, event.game_id, event.is_free)

    def _notify_stopped_event(self) -> None:
        if self._on_stopped_event is not None:
            try:
                self._on_stopped_event(self._stopped_event_ts)
            except Exception:
                log.warning("记录已停止事件失败", exc_info=True)

    def _is_stopped(self, event: AcceleratingEvent) -> bool:
        return self._stopped_event_ts is not None and abs(event.ts - self._stopped_event_ts) < 1e-6

    def _decide(self, snap: Snapshot, last: AcceleratingEvent | None) -> None:
        now = snap.ts
        remind = self.settings.idle_remind_seconds

        if not snap.accelerating:
            self._remind_event_ts = None
            return

        # 1) Steam 免费加速：不消耗时长，默认不打断
        if snap.free:
            if self.settings.skip_free:
                if self._free_notice_event_ts != (last.ts if last else None):
                    self._free_notice_event_ts = last.ts if last else None
                    self._emit("info", "Steam 免费加速", "当前只有 Steam 商店/社区加速，不消耗时长，已跳过自动停止。")
            else:
                self._maybe_idle_stop(snap, now, remind)
            return

        # 2) 日志停滞：客户端可能已经退出，但服务端会话仍在
        if snap.stale:
            self._handle_stale(snap, now)
            return

        # 3) 正常加速：空闲提醒 / 自动停止
        self._maybe_idle_stop(snap, now, remind)

    def _handle_stale(self, snap: Snapshot, now: float) -> None:
        event_ts = snap.last_event_ts
        age_text = format_duration(snap.log_age)
        if not snap.engine_reachable:
            if self._stale_notice_event_ts != event_ts:
                self._stale_notice_event_ts = event_ts
                self._emit(
                    "error",
                    "疑似仍在计费",
                    f"日志已 {age_text} 未更新，最后状态为加速中，但加速引擎不可达，无法自动停止。请打开雷神手动停止。",
                )
            return

        if snap.playing:
            if self._stale_notice_event_ts != event_ts:
                self._stale_notice_event_ts = event_ts
                self._emit(
                    "warn",
                    "客户端日志停滞",
                    f"最后状态为加速中且日志已 {age_text} 未更新，但检测到正在游戏（{snap.playing_reason}），暂不停止。",
                )
            return

        if snap.idle_seconds >= self.settings.idle_remind_seconds:
            if now >= self._auto_stop_cooldown_until:
                self._auto_stop(snap, "日志停滞且无人使用", now)
            return

        if self._stale_notice_event_ts != event_ts:
            self._stale_notice_event_ts = event_ts
            self._emit(
                "warn",
                "客户端日志停滞",
                f"最后状态为加速中，但日志已 {age_text} 未更新，客户端可能已退出。空闲满 "
                f"{format_duration(self.settings.idle_remind_seconds)} 后将自动停止。",
            )

    def _maybe_idle_stop(self, snap: Snapshot, now: float, remind: float) -> None:
        event_ts = snap.last_event_ts
        if snap.idle_seconds < remind:
            self._remind_event_ts = None
            return
        if snap.playing:
            return

        threshold = remind + max(0, self.settings.auto_stop_grace_seconds)
        if self._remind_event_ts != event_ts:
            self._remind_event_ts = event_ts
            self._last_remind_at = now
            extra = ""
            if self.settings.auto_stop_enabled:
                extra = f"，再过 {format_duration(self.settings.auto_stop_grace_seconds)} 将自动停止"
            self._emit(
                "warn",
                "长时间无操作",
                f"电脑已 {format_duration(snap.idle_seconds)} 无操作，雷神仍在为《{snap.game_title}》加速{extra}。",
            )
            if not (self.settings.auto_stop_enabled and snap.idle_seconds >= threshold):
                return

        if self.settings.auto_stop_enabled and snap.idle_seconds >= threshold:
            if now >= self._auto_stop_cooldown_until:
                self._auto_stop(snap, "长时间无人操作", now)
            return

        if self.settings.repeat_remind_seconds and now - self._last_remind_at >= self.settings.repeat_remind_seconds:
            self._last_remind_at = now
            self._emit(
                "warn",
                "仍在加速",
                f"已 {format_duration(snap.idle_seconds)} 无操作，加速仍在继续（《{snap.game_title}》）。",
            )

    def _auto_stop(self, snap: Snapshot, reason: str, now: float) -> None:
        self._auto_stop_cooldown_until = now + 60.0
        self.stop_now(reason)

    def _billing_text(self, accelerating: bool, free: bool, stale: bool) -> str:
        if not accelerating:
            return "未计费"
        if free:
            return "免费（不消耗时长）"
        if stale:
            return "可能仍在计费"
        return "计费中"

    def _fill_text(self, snap: Snapshot) -> None:
        if not snap.log_available:
            snap.headline = "未找到雷神日志"
            snap.detail = "请确认雷神已安装，或在设置中手动指定安装目录。"
            snap.tone = "muted"
            return

        if snap.accelerating and snap.free:
            snap.headline = "Steam 免费加速"
            snap.detail = "仅 Steam 商店/社区加速，不消耗时长，已跳过自动停止。"
            snap.tone = "ok"
            return

        if snap.accelerating:
            snap.headline = "加速中" if not snap.stale else "加速中（日志停滞）"
            parts = [f"《{snap.game_title}》"]
            if snap.line_name:
                parts.append(snap.line_name)
            if snap.stale:
                parts.append(f"日志已 {format_duration(snap.log_age)} 未更新")
            snap.detail = " · ".join(parts)
            snap.tone = "warn" if snap.stale else "active"
            return

        if snap.status == STATUS_NORMAL:
            snap.headline = "未加速"
            snap.detail = "雷神当前没有正在进行的加速任务。"
            snap.tone = "idle"
        elif snap.status == STATUS_RUNNING:
            snap.headline = "已停止加速"
            snap.detail = "已向引擎下发停止指令，客户端日志可能尚未刷新。"
            snap.tone = "ok"
        elif snap.status == STATUS_BEFORE:
            snap.headline = "正在启动加速"
            snap.detail = "正在等待引擎返回结果…"
            snap.tone = "idle"
        else:
            snap.headline = "等待加速记录"
            snap.detail = "日志中还没有加速状态事件。"
            snap.tone = "muted"

        if not snap.client_running:
            snap.detail = "雷神客户端未运行。" + ("" if not snap.engine_running else "（后台引擎仍在）")
