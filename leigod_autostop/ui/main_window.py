"""主窗口。"""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..paths import APP_TITLE, APP_VERSION
from ..util import clock_text, format_duration

if TYPE_CHECKING:
    from ..core.monitor import Snapshot

TONE_COLORS = {
    "active": "#4c8dff",
    "warn": "#ffb020",
    "ok": "#39d98a",
    "idle": "#7d8698",
    "muted": "#5b6371",
    "error": "#e5484d",
}

LEVEL_COLORS = {
    "info": "#8f99aa",
    "success": "#39d98a",
    "warn": "#ffb020",
    "error": "#ff6b6b",
}


def dot_icon(color: str, size: int = 16) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(2, 2, size - 4, size - 4)
    painter.end()
    return QIcon(pix)


class StatusDot(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._color = QColor("#5b6371")

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(self._color)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(2, 2, 10, 10)


class Chip(QLabel):
    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self.set_tone("#5b6371")

    def set_tone(self, color: str) -> None:
        self.setStyleSheet(
            f"color: {color}; background: {color}14; border: 1px solid {color}33;"
            "border-radius: 9px; padding: 3px 10px; font-size: 12px;"
        )


class Banner(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Banner")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(10)
        self.dot = StatusDot()
        self.title = QLabel("初始化")
        self.title.setObjectName("BannerTitle")
        head.addWidget(self.dot, 0, Qt.AlignVCenter)
        head.addWidget(self.title, 1)

        self.subtitle = QLabel("")
        self.subtitle.setObjectName("BannerDetail")
        self.subtitle.setWordWrap(True)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_time = Chip("计时 —")
        self.chip_idle = Chip("空闲 —")
        self.chip_log = Chip("日志 —")
        self.chip_engine = Chip("引擎 —")
        for chip in (self.chip_time, self.chip_idle, self.chip_log, self.chip_engine):
            chips.addWidget(chip)
        chips.addStretch(1)

        layout.addLayout(head)
        layout.addWidget(self.subtitle)
        layout.addLayout(chips)

    def apply(self, snap: "Snapshot") -> None:
        color = TONE_COLORS.get(snap.tone, TONE_COLORS["muted"])
        self.dot.set_color(color)
        self.title.setText(snap.headline)
        self.subtitle.setText(snap.detail)
        self.setStyleSheet(
            f"QFrame#Banner {{ background: #171a21; border: 1px solid {color}55; border-radius: 14px; }}"
        )

        if snap.time_paused is True:
            time_text, time_color = f"已暂停 {snap.time_left}".strip(), TONE_COLORS["ok"]
        elif snap.time_available:
            time_text, time_color = f"计时中 {snap.time_left}".strip(), TONE_COLORS["warn"]
        else:
            time_text, time_color = "计时状态未知", TONE_COLORS["muted"]
        self.chip_time.setText(time_text)
        self.chip_time.set_tone(time_color)

        idle_text = "已锁屏" if snap.locked else format_duration(snap.idle_seconds)
        idle_color = TONE_COLORS["warn"] if snap.idle_seconds >= 15 * 60 else TONE_COLORS["idle"]
        self.chip_idle.setText(f"空闲 {idle_text}")
        self.chip_idle.set_tone(idle_color)

        if snap.log_age is None:
            log_text, log_color = "无日志", TONE_COLORS["muted"]
        elif snap.stale:
            log_text, log_color = f"停滞 {format_duration(snap.log_age)}", TONE_COLORS["warn"]
        else:
            log_text, log_color = f"{format_duration(snap.log_age)}前", TONE_COLORS["idle"]
        self.chip_log.setText(f"日志 {log_text}")
        self.chip_log.set_tone(log_color)

        if not snap.engine_running:
            engine_text, engine_color = "引擎未运行", TONE_COLORS["muted"]
        elif not snap.engine_reachable:
            engine_text, engine_color = "引擎无响应", TONE_COLORS["error"]
        else:
            engine_text, engine_color = "引擎就绪", TONE_COLORS["ok"]
        self.chip_engine.setText(engine_text)
        self.chip_engine.set_tone(engine_color)


class InfoCard(QFrame):
    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("CardTitle")
        self.value_label = QLabel("—")
        self.value_label.setObjectName("CardValue")
        self.sub_label = QLabel("")
        self.sub_label.setObjectName("Hint")
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.sub_label)

    def set_value(self, value: str, sub: str = "", color: str = "") -> None:
        self.value_label.setText(value)
        self.sub_label.setText(sub)
        self.value_label.setStyleSheet(f"color: {color};" if color else "")


class MainWindow(QMainWindow):
    toggle_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    refresh_requested = pyqtSignal()
    quit_requested = pyqtSignal()
    visibility_changed = pyqtSignal(bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(760, 660)
        self.resize(800, 700)
        self._minimize_on_close = True

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(24, 20, 24, 16)
        outer.setSpacing(14)

        header = QHBoxLayout()
        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        title = QLabel(APP_TITLE)
        title.setObjectName("AppTitle")
        subtitle = QLabel("账号时长只要没暂停就一直在走，离开时自动暂停计时")
        subtitle.setObjectName("AppSubtitle")
        text_box.addWidget(title)
        text_box.addWidget(subtitle)
        header.addLayout(text_box)
        header.addStretch(1)
        self.settings_btn = QPushButton("设置")
        self.settings_btn.setObjectName("Ghost")
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        header.addWidget(self.settings_btn)
        outer.addLayout(header)

        self.banner = Banner()
        outer.addWidget(self.banner)

        grid = QGridLayout()
        grid.setSpacing(10)
        self.card_idle = InfoCard("空闲时长")
        self.card_time = InfoCard("账号时长")
        self.card_engine = InfoCard("客户端 / 引擎")
        self.card_schedule = InfoCard("下次定时暂停")
        grid.addWidget(self.card_idle, 0, 0)
        grid.addWidget(self.card_time, 0, 1)
        grid.addWidget(self.card_engine, 1, 0)
        grid.addWidget(self.card_schedule, 1, 1)
        outer.addLayout(grid)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.toggle_btn = QPushButton("暂停计时")
        self.toggle_btn.setObjectName("Danger")
        self.toggle_btn.setMinimumHeight(40)
        self.toggle_btn.clicked.connect(self.toggle_requested.emit)
        self.refresh_btn = QPushButton("刷新状态")
        self.refresh_btn.setObjectName("Ghost")
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)
        self.log_btn = QPushButton("打开日志目录")
        self.log_btn.setObjectName("Ghost")
        self.log_btn.clicked.connect(self._open_log_dir)
        actions.addWidget(self.toggle_btn, 2)
        actions.addWidget(self.refresh_btn, 1)
        actions.addWidget(self.log_btn, 1)
        outer.addLayout(actions)

        events_head = QHBoxLayout()
        events_title = QLabel("事件记录")
        events_title.setObjectName("CardTitle")
        clear_btn = QPushButton("清空")
        clear_btn.setObjectName("Link")
        clear_btn.clicked.connect(lambda: self.events.clear())
        events_head.addWidget(events_title)
        events_head.addStretch(1)
        events_head.addWidget(clear_btn)
        outer.addLayout(events_head)

        self.events = QListWidget()
        self.events.setMinimumHeight(150)
        outer.addWidget(self.events, 1)

        footer = QHBoxLayout()
        self.footer_label = QLabel("监控中")
        self.footer_label.setObjectName("Footer")
        version = QLabel(f"v{APP_VERSION}")
        version.setObjectName("Footer")
        footer.addWidget(self.footer_label)
        footer.addStretch(1)
        footer.addWidget(version)
        outer.addLayout(footer)

        self.setWindowIcon(dot_icon("#4c8dff", 64))

    # ------------------------------------------------------------------ 更新
    def update_snapshot(self, snap: "Snapshot", monitoring: bool, next_run: str) -> None:
        self.banner.apply(snap)
        paused = snap.time_paused is True

        self.card_idle.set_value(
            "已锁屏" if snap.locked else format_duration(snap.idle_seconds),
            "锁屏时间也计入空闲",
        )
        self.card_time.set_value(
            snap.time_left or "—",
            "计时已暂停，不再消耗" if paused else ("计时中，剩余时长会持续减少" if snap.time_available else "读不到计时状态"),
            color=TONE_COLORS["ok"] if paused else (TONE_COLORS["warn"] if snap.time_available else ""),
        )
        client = "运行中" if snap.client_running else "未运行"
        engine = "就绪" if snap.engine_reachable else ("无响应" if snap.engine_running else "未运行")
        self.card_engine.set_value(f"{client} / {engine}", snap.log_file or "无日志文件")
        self.card_schedule.set_value(next_run, "可在设置中开启定时暂停")

        self.toggle_btn.setText("已暂停计时" if paused else "暂停计时")
        self.toggle_btn.setObjectName("Ghost" if paused else "Danger")
        self.toggle_btn.style().unpolish(self.toggle_btn)
        self.toggle_btn.style().polish(self.toggle_btn)
        self.toggle_btn.setEnabled(False if paused else (bool(snap.time_available) or snap.engine_reachable))

        self.footer_label.setText("监控中" if monitoring else "监控已暂停")

    def add_event(self, level: str, title: str, message: str) -> None:
        color = LEVEL_COLORS.get(level, LEVEL_COLORS["info"])
        item = QListWidgetItem(f"{clock_text(time.time())}   {title}  ·  {message}")
        item.setForeground(QColor(color))
        self.events.insertItem(0, item)
        while self.events.count() > 100:
            self.events.takeItem(self.events.count() - 1)

    def set_monitoring(self, enabled: bool) -> None:
        self.footer_label.setText("监控中" if enabled else "监控已暂停")

    def set_minimize_on_close(self, enabled: bool) -> None:
        self._minimize_on_close = enabled

    # ------------------------------------------------------------------ 事件
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.visibility_changed.emit(True)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.visibility_changed.emit(False)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._minimize_on_close:
            event.ignore()
            self.hide()
        else:
            event.accept()
            self.quit_requested.emit()

    def _open_log_dir(self) -> None:
        from ..config import load_config
        from ..paths import find_install_dir, find_log_dir

        cfg = load_config()
        install = find_install_dir(cfg.leigod_dir)
        log_dir = find_log_dir(install, cfg.log_dir)
        if log_dir and log_dir.is_dir():
            os.startfile(str(log_dir))  # noqa: S606
        else:
            QMessageBox.information(self, APP_TITLE, "没有找到雷神日志目录，请在设置里指定安装路径。")
