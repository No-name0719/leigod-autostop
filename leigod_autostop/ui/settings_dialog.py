"""设置对话框。"""

from __future__ import annotations

import copy
import re
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..paths import find_install_dir, find_log_dir

_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(560)
        self.setMinimumHeight(640)
        self._cfg = copy.deepcopy(cfg)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 14)
        outer.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        form_outer = QVBoxLayout(content)
        form_outer.setContentsMargins(4, 4, 10, 4)
        form_outer.setSpacing(6)

        # 空闲判定
        idle_group = QGroupBox("空闲判定与自动暂停计时")
        idle_form = QFormLayout(idle_group)
        idle_form.setLabelAlignment(Qt.AlignRight)
        idle_form.setSpacing(9)

        self.idle_spin = QSpinBox()
        self.idle_spin.setRange(1, 24 * 60)
        self.idle_spin.setSuffix(" 分钟")
        self.idle_spin.setValue(cfg.idle_remind_minutes)
        idle_form.addRow("无操作多久后提醒", self.idle_spin)

        self.repeat_spin = QSpinBox()
        self.repeat_spin.setRange(1, 24 * 60)
        self.repeat_spin.setSuffix(" 分钟")
        self.repeat_spin.setValue(cfg.repeat_remind_minutes)
        idle_form.addRow("提醒重复间隔", self.repeat_spin)

        self.auto_stop_check = QCheckBox("空闲后自动暂停计时（停止消耗时长）")
        self.auto_stop_check.setChecked(cfg.auto_stop_enabled)
        idle_form.addRow("", self.auto_stop_check)

        self.grace_spin = QSpinBox()
        self.grace_spin.setRange(0, 24 * 60)
        self.grace_spin.setSuffix(" 分钟")
        self.grace_spin.setValue(cfg.auto_stop_grace_minutes)
        idle_form.addRow("提醒后额外等待", self.grace_spin)

        self.pause_time_check = QCheckBox("允许通过接口暂停账号计时（需要客户端登录信息）")
        self.pause_time_check.setChecked(cfg.pause_time)
        idle_form.addRow("", self.pause_time_check)

        self.auto_resume_check = QCheckBox("开始加速被「时长暂停」拦截时自动恢复计时")
        self.auto_resume_check.setChecked(cfg.auto_resume_on_blocked)
        idle_form.addRow("", self.auto_resume_check)
        form_outer.addWidget(idle_group)

        # 异常兜底
        stale_group = QGroupBox("客户端异常退出兜底")
        stale_form = QFormLayout(stale_group)
        self.stale_spin = QSpinBox()
        self.stale_spin.setRange(2, 120)
        self.stale_spin.setSuffix(" 分钟")
        self.stale_spin.setValue(cfg.stale_minutes)
        stale_form.addRow("日志停滞判定阈值", self.stale_spin)
        hint = QLabel("客户端每 5 分钟写一次心跳；超过阈值没有新日志且最后状态为加速时，视为疑似异常退出。")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        stale_form.addRow("", hint)
        form_outer.addWidget(stale_group)

        # 加速类型
        type_group = QGroupBox("加速类型")
        type_layout = QVBoxLayout(type_group)
        self.skip_free_check = QCheckBox("仅 Steam 商店/社区加速时跳过（不消耗时长）")
        self.skip_free_check.setChecked(cfg.skip_free)
        type_layout.addWidget(self.skip_free_check)
        type_hint = QLabel("Steam 商店/社区（game_id=109）由客户端标记为免费时长；在 Steam 中启动的具体游戏仍会计费。")
        type_hint.setObjectName("Hint")
        type_hint.setWordWrap(True)
        type_layout.addWidget(type_hint)
        form_outer.addWidget(type_group)

        # 关机与定时
        power_group = QGroupBox("关机与定时")
        power_layout = QVBoxLayout(power_group)
        self.shutdown_check = QCheckBox("关机/重启前暂停计时")
        self.shutdown_check.setChecked(cfg.stop_on_shutdown)
        power_layout.addWidget(self.shutdown_check)

        schedule_row = QHBoxLayout()
        self.schedule_check = QCheckBox("启用每日定时暂停")
        self.schedule_check.setChecked(cfg.schedule_enabled)
        schedule_row.addWidget(self.schedule_check)
        power_layout.addLayout(schedule_row)

        self.schedule_edit = QLineEdit(", ".join(cfg.schedule_times))
        self.schedule_edit.setPlaceholderText("例如 03:00, 12:30")
        power_layout.addWidget(self.schedule_edit)
        schedule_hint = QLabel("多个时间用英文逗号分隔，24 小时制。仅在正在计费加速时生效。")
        schedule_hint.setObjectName("Hint")
        power_layout.addWidget(schedule_hint)
        form_outer.addWidget(power_group)

        # 其它
        misc_group = QGroupBox("其它")
        misc_layout = QVBoxLayout(misc_group)
        self.autostart_check = QCheckBox("开机自动启动（当前用户）")
        self.autostart_check.setChecked(cfg.start_with_windows)
        self.minimize_check = QCheckBox("关闭窗口时最小化到托盘")
        self.minimize_check.setChecked(cfg.minimize_to_tray)
        self.sound_check = QCheckBox("提醒时播放提示音")
        self.sound_check.setChecked(cfg.notify_sound)
        misc_layout.addWidget(self.autostart_check)
        misc_layout.addWidget(self.minimize_check)
        misc_layout.addWidget(self.sound_check)

        games_label = QLabel("额外游戏进程名（逗号分隔，可留空）")
        games_label.setObjectName("CardTitle")
        misc_layout.addWidget(games_label)
        self.games_edit = QLineEdit(", ".join(cfg.game_processes))
        self.games_edit.setPlaceholderText("例如 GTA5.exe, cs2.exe")
        misc_layout.addWidget(self.games_edit)
        form_outer.addWidget(misc_group)

        # 路径
        path_group = QGroupBox("雷神路径")
        path_form = QFormLayout(path_group)
        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit(cfg.leigod_dir)
        self.dir_edit.setPlaceholderText("留空自动探测")
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse)
        path_form.addRow("安装目录", dir_row)

        self.log_path_label = QLabel("")
        self.log_path_label.setObjectName("Hint")
        self.log_path_label.setWordWrap(True)
        path_form.addRow("日志目录", self.log_path_label)
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(cfg.engine_port)
        path_form.addRow("本地引擎端口", self.port_spin)
        form_outer.addWidget(path_group)
        form_outer.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Save)
        buttons.button(QDialogButtonBox.Save).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self._refresh_log_path()

    def _browse_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择雷神安装目录", self.dir_edit.text() or str(Path.home()))
        if path:
            self.dir_edit.setText(path)
            self._refresh_log_path()

    def _refresh_log_path(self) -> None:
        install = find_install_dir(self.dir_edit.text().strip())
        log_dir = find_log_dir(install)
        if log_dir:
            self.log_path_label.setText(str(log_dir))
        else:
            self.log_path_label.setText("未找到日志目录，请检查安装路径")

    def result_config(self) -> Config:
        cfg = copy.deepcopy(self._cfg)
        cfg.idle_remind_minutes = self.idle_spin.value()
        cfg.repeat_remind_minutes = self.repeat_spin.value()
        cfg.auto_stop_enabled = self.auto_stop_check.isChecked()
        cfg.auto_stop_grace_minutes = self.grace_spin.value()
        cfg.pause_time = self.pause_time_check.isChecked()
        cfg.auto_resume_on_blocked = self.auto_resume_check.isChecked()
        cfg.stale_minutes = self.stale_spin.value()
        cfg.skip_free = self.skip_free_check.isChecked()
        cfg.stop_on_shutdown = self.shutdown_check.isChecked()
        cfg.schedule_enabled = self.schedule_check.isChecked()
        cfg.schedule_times = self._parse_times(self.schedule_edit.text())
        cfg.start_with_windows = self.autostart_check.isChecked()
        cfg.minimize_to_tray = self.minimize_check.isChecked()
        cfg.notify_sound = self.sound_check.isChecked()
        cfg.game_processes = [item.strip() for item in self.games_edit.text().split(",") if item.strip()]
        cfg.leigod_dir = self.dir_edit.text().strip()
        cfg.engine_port = self.port_spin.value()
        return cfg.normalized()

    @staticmethod
    def _parse_times(text: str) -> list[str]:
        result: list[str] = []
        for part in re.split(r"[,，;；\s]+", text):
            part = part.strip()
            if not part:
                continue
            match = _TIME_RE.match(part)
            if match:
                result.append(f"{int(match.group(1)):02d}:{int(match.group(2)):02d}")
        return sorted(set(result))

    def accept(self) -> None:  # noqa: D401
        text = self.schedule_edit.text().strip()
        if self.schedule_check.isChecked() and not self._parse_times(text):
            QMessageBox.warning(self, "时间格式不正确", "请填写至少一个 24 小时制时间，例如 03:00。")
            return
        self._cfg = self.result_config()
        super().accept()

    @property
    def config(self) -> Config:
        return self._cfg
