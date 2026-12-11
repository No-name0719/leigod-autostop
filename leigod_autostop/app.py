"""应用控制器：把日志、计时接口、监控、UI、托盘和系统事件接在一起。"""

from __future__ import annotations

import logging
import winsound
from pathlib import Path

from PyQt5.QtCore import QObject, QTimer, Qt
from PyQt5.QtNetwork import QLocalServer
from PyQt5.QtWidgets import QApplication, QDialog

from .config import Config, load_config, save_config
from .core.monitor import Monitor, MonitorSettings
from .leigod.api import LeigodAccount
from .leigod.engine import EngineClient
from .leigod.logs import LogWatcher
from .paths import APP_TITLE, IPC_SERVER_NAME, find_install_dir, find_log_dir
from .scheduler import DailyScheduler
from .state import load_state, save_state
from .system import autostart
from .system.idle import IdleTracker
from .system.power import ShutdownGuard
from .ui.main_window import MainWindow
from .ui.settings_dialog import SettingsDialog
from .ui.tray import Tray
from .util import tray_icon_visible

log = logging.getLogger(__name__)


def monitor_settings(cfg: Config) -> MonitorSettings:
    return MonitorSettings(
        idle_remind_seconds=cfg.idle_remind_minutes * 60,
        repeat_remind_seconds=cfg.repeat_remind_minutes * 60,
        pause_enabled=cfg.auto_stop_enabled,
        pause_grace_seconds=cfg.auto_stop_grace_minutes * 60,
        stale_seconds=cfg.stale_minutes * 60,
        pause_time=cfg.pause_time,
        auto_resume_on_blocked=cfg.auto_resume_on_blocked,
        game_processes=list(cfg.game_processes),
    )


class AppController(QObject):
    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self.app = app
        self.config = load_config()
        self._monitoring = True
        self.last_snapshot = None
        self._install_dir: Path | None = None

        self.watcher = LogWatcher(self._resolve_log_dir())
        self.engine = EngineClient(self.config.engine_port)
        self.idle = IdleTracker()
        self.account = LeigodAccount(lambda: self.watcher.log_dir, ttl=15.0)
        state = load_state()
        self.monitor = Monitor(
            self.watcher,
            self.engine,
            self.idle,
            monitor_settings(self.config),
            emit=self._emit,
            account=self.account,
            initial_paused_by_us=bool(state.get("paused_by_us")),
            on_paused_change=self._on_paused_change,
        )
        self.scheduler = DailyScheduler(self.config.schedule_times if self.config.schedule_enabled else [])

        self.window = MainWindow()
        self.window.set_minimize_on_close(self.config.minimize_to_tray)
        self.window.toggle_requested.connect(self.toggle_timing)
        self.window.settings_requested.connect(self.open_settings)
        self.window.refresh_requested.connect(self.poll_now)
        self.window.quit_requested.connect(self.quit)
        self.window.visibility_changed.connect(self._on_window_visibility_changed)

        self.tray = Tray(self)
        self._ipc = QLocalServer(self)
        self._ipc.newConnection.connect(self._on_ipc_connection)
        QLocalServer.removeServer(IPC_SERVER_NAME)
        if not self._ipc.listen(IPC_SERVER_NAME):
            log.warning("单实例窗口唤醒服务启动失败：%s", self._ipc.errorString())

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(max(1, self.config.poll_seconds) * 1000)
        self._poll_timer.timeout.connect(self.poll_now)

        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(20_000)
        self._schedule_timer.timeout.connect(self._check_schedule)

        self._shutdown_guard: ShutdownGuard | None = None

    # ------------------------------------------------------------------ 生命周期
    def start(self, minimized: bool = False) -> None:
        self._apply_autostart()
        self._sync_shutdown_guard()
        self._poll_timer.start()
        self._schedule_timer.start()
        if minimized:
            # 后台启动：不主动显示窗口；没有托盘图标时也可以完全静默
            self.window.hide()
            self._sync_tray()
            if self.tray.isVisible():
                self.tray.notify(APP_TITLE, "已在后台运行，点击托盘图标打开主界面。", "info")
        else:
            self.show_window()
            self._sync_tray()
        self.poll_now()
        log.info("应用启动，安装目录=%s，日志目录=%s", self._install_dir, self.watcher.log_dir)

    def quit(self) -> None:
        log.info("应用退出")
        self._poll_timer.stop()
        self._schedule_timer.stop()
        if self._shutdown_guard:
            self._shutdown_guard.stop()
        self._ipc.close()
        self.tray.hide()
        self.app.quit()

    # ------------------------------------------------------------------ 轮询
    def poll_now(self) -> None:
        snapshot = self.monitor.tick()
        self.last_snapshot = snapshot
        next_run = self.scheduler.next_run_text() if self.config.schedule_enabled else "未启用"
        self.window.update_snapshot(snapshot, self._monitoring, next_run)
        self.tray.set_paused(snapshot.time_paused)
        self.tray.setToolTip(f"{APP_TITLE}\n{snapshot.headline} · {snapshot.billing}")

    def _check_schedule(self) -> None:
        if not self._monitoring or not self.config.schedule_enabled:
            return
        if not self.scheduler.due():
            return
        snapshot = self.monitor.snapshot
        if snapshot.time_paused is True:
            log.info("定时点到达，但计时已暂停")
            return
        self.pause_timing("定时暂停")

    # ------------------------------------------------------------------ 动作
    def toggle_timing(self) -> None:
        snapshot = self.monitor.snapshot
        if snapshot.time_paused is True:
            self._emit("info", "计时已暂停", "开始加速时会自动开启时长；也可在雷神客户端点「开启时长」。")
            return
        self.pause_timing("手动点击")

    def pause_timing(self, reason: str) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.monitor.pause_timing(reason)
        finally:
            QApplication.restoreOverrideCursor()
        self.poll_now()

    def set_monitoring(self, enabled: bool) -> None:
        self._monitoring = enabled
        self.monitor.paused = not enabled
        self.window.set_monitoring(enabled)
        self.tray.pause_action.blockSignals(True)
        self.tray.pause_action.setChecked(not enabled)
        self.tray.pause_action.blockSignals(False)
        self._emit("info", "监控已暂停" if not enabled else "监控已恢复", "")

    def show_window(self) -> None:
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.config, self.window)
        if dialog.exec_() == QDialog.Accepted:
            self.apply_config(dialog.config)

    def apply_config(self, cfg: Config) -> None:
        self.config = cfg
        try:
            save_config(cfg)
        except OSError:
            log.warning("配置保存失败", exc_info=True)

        self._poll_timer.setInterval(max(1, cfg.poll_seconds) * 1000)
        self.engine.port = cfg.engine_port
        self.engine.invalidate()
        self.watcher.set_log_dir(self._resolve_log_dir())
        self.monitor.refresh_settings(monitor_settings(cfg))
        self.scheduler.set_times(cfg.schedule_times if cfg.schedule_enabled else [])
        self.window.set_minimize_on_close(cfg.minimize_to_tray)
        self.tray.set_tray_icon_checked(cfg.show_tray_icon)
        self._sync_tray()
        self._sync_shutdown_guard()
        self._apply_autostart()
        self._emit("info", "设置已保存", "新的监控参数已生效。")
        self.poll_now()

    def _apply_autostart(self) -> None:
        if self.config.start_with_windows and not autostart.is_enabled():
            autostart.set_enabled(True)
        elif not self.config.start_with_windows and autostart.is_enabled():
            autostart.set_enabled(False)

    def _sync_shutdown_guard(self) -> None:
        if self.config.stop_on_shutdown and self._shutdown_guard is None:
            self._shutdown_guard = ShutdownGuard(self._on_system_shutdown)
            self._shutdown_guard.start()
            self._shutdown_guard.wait_ready(3.0)
        elif not self.config.stop_on_shutdown and self._shutdown_guard is not None:
            self._shutdown_guard.stop()
            self._shutdown_guard = None

    def _on_system_shutdown(self) -> None:
        if not self.config.stop_on_shutdown:
            return
        log.info("系统关机：暂停计时")
        snapshot = self.monitor.snapshot
        if snapshot.time_paused is True:
            return
        self.monitor.pause_timing("关机/重启")

    def _sync_tray(self) -> None:
        if tray_icon_visible(self.config.show_tray_icon, self.window.isVisible()):
            self.tray.show()
        else:
            self.tray.hide()

    def set_tray_icon_visible(self, visible: bool) -> None:
        """托盘右键菜单：显示/隐藏托盘图标。"""
        visible = bool(visible)
        if visible == self.config.show_tray_icon:
            self._sync_tray()
            return
        self.config.show_tray_icon = visible
        try:
            save_config(self.config)
        except OSError:
            log.warning("配置保存失败", exc_info=True)
        self._sync_tray()
        self.tray.set_tray_icon_checked(visible)
        if visible:
            self._emit("info", "托盘图标已显示", "右键托盘图标可以再次隐藏。")
        else:
            self._emit(
                "info",
                "托盘图标已隐藏",
                "程序仍在后台运行；关闭主窗口后托盘图标也不会出现，再次启动程序可唤回主窗口。",
            )

    def _on_window_visibility_changed(self, visible: bool) -> None:
        self._sync_tray()

    def _on_ipc_connection(self) -> None:
        """第二个实例请求显示主窗口（托盘图标关闭时也能唤回界面）。"""
        while self._ipc.hasPendingConnections():
            conn = self._ipc.nextPendingConnection()
            if conn is None:
                continue
            conn.readAll()
            conn.disconnectFromServer()
            conn.deleteLater()
        self.show_window()

    def _on_paused_change(self, paused: bool) -> None:
        state = load_state()
        state["paused_by_us"] = bool(paused)
        save_state(state)

    def _resolve_log_dir(self) -> Path | None:
        self._install_dir = find_install_dir(self.config.leigod_dir)
        return find_log_dir(self._install_dir, self.config.log_dir)

    # ------------------------------------------------------------------ 事件
    def _emit(self, level: str, title: str, message: str) -> None:
        text = f"{title}  {message}".strip()
        log.info("[%s] %s", level, text)
        self.window.add_event(level, title, message)
        if level in {"warn", "error", "success"}:
            if self.tray.isVisible():
                self.tray.notify(title, message or title, level)
            elif level in {"warn", "error"}:
                QTimer.singleShot(0, self.show_window)
        if self.config.notify_sound and level in {"warn", "error"}:
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass
