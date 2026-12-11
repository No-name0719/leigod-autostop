"""托盘图标与菜单。"""

from __future__ import annotations

from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF
from PyQt5.QtWidgets import QAction, QMenu, QSystemTrayIcon

from ..paths import APP_TITLE


def app_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor("#2f6df6"))
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(0, 0, 64, 64, 16, 16)
    painter.setBrush(QColor("#ffffff"))
    bolt = QPolygonF(
        [
            QPointF(37, 8),
            QPointF(19, 37),
            QPointF(30, 37),
            QPointF(26, 56),
            QPointF(46, 26),
            QPointF(33, 26),
        ]
    )
    painter.drawPolygon(bolt)
    painter.end()
    return QIcon(pix)


class Tray(QSystemTrayIcon):
    def __init__(self, controller) -> None:
        super().__init__(app_icon(), controller.window)
        self.controller = controller
        self.setToolTip(APP_TITLE)
        self._menu = QMenu()

        self.show_action = QAction("显示主界面", self._menu)
        self.show_action.triggered.connect(controller.show_window)
        self.pause_time_action = QAction("暂停计时", self._menu)
        self.pause_time_action.triggered.connect(lambda: controller.pause_timing("托盘菜单"))
        self.pause_action = QAction("暂停监控", self._menu)
        self.pause_action.setCheckable(True)
        self.pause_action.toggled.connect(controller.set_monitoring)
        self.settings_action = QAction("设置…", self._menu)
        self.settings_action.triggered.connect(controller.open_settings)
        self.tray_icon_action = QAction("显示托盘图标", self._menu)
        self.tray_icon_action.setCheckable(True)
        self.tray_icon_action.setChecked(bool(controller.config.show_tray_icon))
        self.tray_icon_action.toggled.connect(controller.set_tray_icon_visible)
        self.quit_action = QAction("退出", self._menu)
        self.quit_action.triggered.connect(controller.quit)

        self._menu.addAction(self.show_action)
        self._menu.addAction(self.pause_time_action)
        self._menu.addSeparator()
        self._menu.addAction(self.pause_action)
        self._menu.addAction(self.settings_action)
        self._menu.addAction(self.tray_icon_action)
        self._menu.addSeparator()
        self._menu.addAction(self.quit_action)
        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)

    def set_paused(self, paused: bool | None) -> None:
        self.pause_time_action.setEnabled(paused is not True)
        self.pause_time_action.setText("已暂停计时" if paused is True else "暂停计时")

    def set_tray_icon_checked(self, checked: bool) -> None:
        self.tray_icon_action.blockSignals(True)
        self.tray_icon_action.setChecked(bool(checked))
        self.tray_icon_action.blockSignals(False)

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self.controller.show_window()

    def notify(self, title: str, message: str, level: str = "info") -> None:
        icon = {
            "error": QSystemTrayIcon.Critical,
            "warn": QSystemTrayIcon.Warning,
            "success": QSystemTrayIcon.Information,
        }.get(level, QSystemTrayIcon.Information)
        self.showMessage(title, message, icon, 6000)
