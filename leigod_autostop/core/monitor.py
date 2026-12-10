"""监控状态机：日志 + 计时状态 + 空闲/游戏检测，驱动「暂停计时 / 恢复计时」。

核心结论（实测）：雷神的剩余时长是账号级倒计时，只要没有暂停，即使不加速也会一直扣。
因此自动动作的主语是「暂停计时」（POST /client/pause），停止加速只是附带清理。
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Callable

from ..leigod import processes
from ..leigod.api import LeigodAccount, TimeInfo
from ..leigod.engine import EngineClient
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
    time_paused: bool | None = None
    time_left: str = ""
    time_seconds: int = 0
    time_available: bool = False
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
    pause_enabled: bool = True
    pause_grace_seconds: float = 5 * 60
    stale_seconds: float = 8 * 60
    skip_free: bool = True
    pause_time: bool = True
    auto_resume_on_blocked: bool = True
    game_processes: list[str] = field(default_factory=list)


class Monitor:
    def __init__(
        self,
        watcher: LogWatcher,
        engine: EngineClient,
        idle: IdleTracker,
        settings: MonitorSettings,
        emit: Emit | None = None,
        account: LeigodAccount | None = None,
        client_running: Callable[[], bool] = processes.client_running,
        engine_running: Callable[[], bool] = processes.engine_running,
        playing_detector: Callable[..., games.PlayingInfo] = games.detect_playing,
        clock: Callable[[], float] = time.time,
        initial_paused_by_us: bool = False,
        on_paused_change: Callable[[bool], None] | None = None,
    ) -> None:
        self.watcher = watcher
        self.engine = engine
        self.idle = idle
        self.settings = settings
        self.account = account
        self._emit = emit or (lambda level, title, message: None)
        self._client_running = client_running
        self._engine_running = engine_running
        self._detect_playing = playing_detector
        self._clock = clock
        self._on_paused_change = on_paused_change

        self.snapshot = Snapshot()
        self.paused = False
        self.last_time_info: TimeInfo | None = None
        self._paused_by_us = bool(initial_paused_by_us)
        self._remind_event_ts: float | None = None
        self._last_remind_at = 0.0
        self._stale_notice_event_ts: float | None = None
        self._free_notice_event_ts: float | None = None
        self._action_cooldown_until = 0.0
        self._handled_blocked_ts = 0.0
        self._last_resume_attempt = 0.0

    # ------------------------------------------------------------------ 对外
    @property
    def paused_by_us(self) -> bool:
        return self._paused_by_us

    def pause_timing(self, reason: str = "manual") -> bool:
        """暂停账号计时；停止加速作为附带清理。"""
        if not self.settings.pause_time or self.account is None or not self.account.available():
            self.engine.stop(-1, timeout=4.0)
            self._emit(
                "warn",
                "无法暂停计时",
                "没有找到雷神登录信息（account_token），只能先停止加速；账号时长仍可能在走。",
            )
            return False

        previous = self._paused_by_us
        ok = self.account.pause()
        if not ok:
            self.engine.stop(-1, timeout=4.0)
            detail = self.account.last_error or "接口返回异常"
            self._emit("error", "暂停计时失败", f"{detail}；已尝试停止加速，但时长可能仍在走。")
            return False

        self._paused_by_us = True
        self._notify_paused_change()
        # 计时暂停后客户端通常会自行结束加速，这里再补一刀，失败不影响结果
        self.engine.stop(-1, timeout=4.0)
        info = self.account.cached()
        left = info.time_text if info else ""
        self._emit("success", "已暂停计时", f"账号时长已停止消耗{'，剩余 ' + left if left else ''}（{reason}）。")
        log.info("暂停计时成功 reason=%s remaining=%s", reason, left)
        if not previous:
            self._remind_event_ts = None
        return True

    def resume_timing(self, reason: str = "manual") -> bool:
        if self.account is None or not self.account.available():
            self._emit("error", "无法恢复计时", "没有找到雷神登录信息（account_token）。")
            return False
        if not self.account.recover():
            self._emit("error", "恢复计时失败", self.account.last_error or "接口返回异常")
            return False
        self._paused_by_us = False
        self._notify_paused_change()
        info = self.account.cached()
        left = info.time_text if info else ""
        self._emit("success", "已恢复计时", f"计时已开启{'，剩余 ' + left if left else ''}（{reason}）。")
        return True

    def refresh_settings(self, settings: MonitorSettings) -> None:
        self.settings = settings

    # ------------------------------------------------------------------ 主循环
    def tick(self) -> Snapshot:
        now = self._clock()
        for event in self.watcher.poll():
            self._handle_event(event)

        info = self.account.cached() if self.account else None
        if info is not None:
            self.last_time_info = info
            if not info.paused and self._paused_by_us:
                # 用户手动恢复了计时
                self._paused_by_us = False
                self._notify_paused_change()

        last = self.watcher.last_event
        idle_seconds, locked = self.idle.poll()
        client_running = bool(self._client_running())
        engine_running = bool(self._engine_running())
        engine_reachable = engine_running and self.engine.reachable()

        log_age = self.watcher.log_age
        stale = bool(last and last.running and log_age is not None and log_age > self.settings.stale_seconds)
        accelerating = bool(last and last.running)
        free = bool(accelerating and last and last.is_free)

        playing = False
        playing_reason = ""
        if accelerating and not free:
            playing_info = self._detect_playing(self.settings.game_processes, idle_seconds, {os.getpid()})
            playing, playing_reason = playing_info.playing, playing_info.reason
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
            time_paused=info.paused if info else None,
            time_left=info.time_text if info else "",
            time_seconds=info.seconds if info else 0,
            time_available=bool(info),
            billing=self._billing_text(accelerating, free, snapshot_paused=info.paused if info else None),
        )

        if not self.paused:
            self._maybe_auto_resume(snapshot, now)
            self._decide(snapshot, last, now)
        self._fill_text(snapshot)
        self.snapshot = snapshot
        return snapshot

    # ------------------------------------------------------------------ 内部
    def _handle_event(self, event: AcceleratingEvent) -> None:
        if event.status == STATUS_NORMAL:
            self._remind_event_ts = None
        log.debug("日志事件 status=%s game=%s free=%s", event.status, event.game_id, event.is_free)

    def _notify_paused_change(self) -> None:
        if self._on_paused_change is not None:
            try:
                self._on_paused_change(self._paused_by_us)
            except Exception:
                log.warning("记录暂停状态失败", exc_info=True)

    def _maybe_auto_resume(self, snap: Snapshot, now: float) -> None:
        """用户尝试开始加速但被「时长暂停」拦截时，自动恢复计时。"""
        if not (self.settings.auto_resume_on_blocked and self._paused_by_us):
            return
        blocked = self.watcher.last_pause_blocked_ts
        if blocked <= self._handled_blocked_ts:
            return
        if now - self._last_resume_attempt < 10:
            return
        self._handled_blocked_ts = blocked
        self._last_resume_attempt = now
        log.info("检测到开始时被暂停拦截，自动恢复计时")
        if self.resume_timing("检测到开始加速被暂停拦截"):
            self._emit("info", "请重新开始加速", "计时已恢复，请再点一次雷神里的「开始加速」。")

    def _decide(self, snap: Snapshot, last: AcceleratingEvent | None, now: float) -> None:
        if snap.time_paused is True:
            return
        if snap.accelerating and snap.free and self.settings.skip_free:
            if self._free_notice_event_ts != snap.last_event_ts:
                self._free_notice_event_ts = snap.last_event_ts
                self._emit("info", "Steam 免费加速", "当前只有 Steam 商店/社区加速，不消耗时长，已跳过自动暂停。")
            return
        if snap.stale:
            self._handle_stale(snap, now)
            return
        if snap.accelerating or snap.status in {STATUS_RUNNING, STATUS_BEFORE}:
            self._maybe_idle_pause(snap, now)
        elif snap.idle_seconds >= self.settings.idle_remind_seconds:
            # 没有加速，但账号计时仍在走：同样进入空闲暂停流程
            self._maybe_idle_pause(snap, now)

    def _handle_stale(self, snap: Snapshot, now: float) -> None:
        event_ts = snap.last_event_ts
        age_text = format_duration(snap.log_age)
        if snap.playing:
            if self._stale_notice_event_ts != event_ts:
                self._stale_notice_event_ts = event_ts
                self._emit(
                    "warn",
                    "客户端日志停滞",
                    f"最后状态为加速中且日志已 {age_text} 未更新，但检测到正在游戏（{snap.playing_reason}），暂不暂停计时。",
                )
            return
        if snap.idle_seconds >= self.settings.idle_remind_seconds:
            self._auto_pause(snap, "日志停滞且无人使用", now)
            return
        if self._stale_notice_event_ts != event_ts:
            self._stale_notice_event_ts = event_ts
            self._emit(
                "warn",
                "客户端日志停滞",
                f"最后状态为加速中，但日志已 {age_text} 未更新，客户端可能已退出。"
                f"空闲满 {format_duration(self.settings.idle_remind_seconds)} 后将暂停计时。",
            )

    def _maybe_idle_pause(self, snap: Snapshot, now: float) -> None:
        remind = self.settings.idle_remind_seconds
        if snap.idle_seconds < remind:
            self._remind_event_ts = None
            return
        if snap.playing:
            return

        event_ts = snap.last_event_ts
        threshold = remind + max(0, self.settings.pause_grace_seconds)
        if self._remind_event_ts != event_ts:
            self._remind_event_ts = event_ts
            self._last_remind_at = now
            extra = (
                f"，再过 {format_duration(self.settings.pause_grace_seconds)} 将暂停计时"
                if self.settings.pause_enabled
                else ""
            )
            target = f"《{snap.game_title}》" if snap.accelerating else "雷神时长"
            self._emit(
                "warn",
                "长时间无操作",
                f"电脑已 {format_duration(snap.idle_seconds)} 无操作，{target}仍在计时{extra}。",
            )
            if not (self.settings.pause_enabled and snap.idle_seconds >= threshold):
                return

        if self.settings.pause_enabled and snap.idle_seconds >= threshold:
            if now >= self._action_cooldown_until:
                self._auto_pause(snap, "长时间无人操作", now)
            return

        if self.settings.repeat_remind_seconds and now - self._last_remind_at >= self.settings.repeat_remind_seconds:
            self._last_remind_at = now
            self._emit("warn", "仍在计时", f"已 {format_duration(snap.idle_seconds)} 无操作，时长仍在消耗。")

    def _auto_pause(self, snap: Snapshot, reason: str, now: float) -> None:
        self._action_cooldown_until = now + 60.0
        self.pause_timing(reason)

    def _billing_text(self, accelerating: bool, free: bool, snapshot_paused: bool | None) -> str:
        if snapshot_paused is True:
            return "已暂停"
        if snapshot_paused is None:
            return "计时状态未知"
        if free:
            return "免费（不消耗）"
        if accelerating:
            return "计时中"
        return "计时中（未加速）"

    def _fill_text(self, snap: Snapshot) -> None:
        if snap.time_paused is True:
            snap.headline = "时长已暂停"
            snap.detail = (
                f"计时已停止{'，剩余 ' + snap.time_left if snap.time_left else ''}；加速会一并结束。"
                "客户端页面可能仍会跳秒，点一下停止/刷新后即同步（服务端已冻结，不会多扣）。"
            )
            snap.tone = "ok"
            return
        if not snap.log_available and not snap.time_available:
            snap.headline = "未找到雷神日志"
            snap.detail = "请确认雷神已安装，或在设置中手动指定安装目录。"
            snap.tone = "muted"
            return

        if snap.accelerating and snap.free:
            snap.headline = "Steam 免费加速"
            snap.detail = "仅 Steam 商店/社区加速，不消耗时长，已跳过自动暂停。"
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

        if snap.time_available:
            snap.headline = "计时中"
            snap.detail = f"当前未加速，但账号时长仍在消耗{'（剩余 ' + snap.time_left + '）' if snap.time_left else ''}。"
            snap.tone = "warn"
            return

        if snap.status == STATUS_RUNNING:
            snap.headline = "已停止加速"
            snap.detail = "加速已停止；计时状态未知。"
            snap.tone = "idle"
        elif snap.status == STATUS_NORMAL:
            snap.headline = "未加速"
            snap.detail = "雷神当前没有正在进行的加速任务。"
            snap.tone = "idle"
        else:
            snap.headline = "等待雷神启动"
            snap.detail = "暂时读不到加速事件与账号计时信息。"
            snap.tone = "muted"
