"""生成窗口预览图，便于无桌面环境下检查界面。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt5.QtWidgets import QApplication  # noqa: E402

from leigod_autostop.core.monitor import Snapshot  # noqa: E402
from leigod_autostop.ui.main_window import MainWindow  # noqa: E402
from leigod_autostop.ui.theme import QSS  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    window = MainWindow()
    window.add_event("success", "已暂停计时", "账号时长已停止消耗，剩余 18小时45分（长时间无人操作）。")
    window.add_event("warn", "长时间无操作", "电脑已 15分00秒 无操作，雷神时长仍在走，再过 5分00秒 将暂停计时。")
    window.add_event("info", "Steam 免费加速", "当前只有 Steam 商店/社区加速，不消耗时长，已跳过自动暂停。")
    snap = Snapshot(
        status="running",
        accelerating=True,
        free=False,
        stale=False,
        game_id=8712,
        game_name="杀戮尖塔2",
        line_name="华南-香港-3513 (电信)",
        client_running=True,
        engine_running=True,
        engine_reachable=True,
        log_available=True,
        log_age=12.0,
        log_file="main-2026-12-10.log",
        idle_seconds=18 * 60,
        locked=False,
        playing=False,
        last_event_ts=1.0,
        time_paused=False,
        time_left="18小时45分",
        time_seconds=67500,
        time_available=True,
    )
    snap.headline = "加速中"
    snap.detail = "《杀戮尖塔2》 · 华南-香港-3513 (电信)"
    snap.billing = "计时中"
    snap.tone = "active"
    window.update_snapshot(snap, True, "今天 03:00")
    window.show()
    app.processEvents()
    out = Path(__file__).resolve().parent.parent / "docs" / "ui-preview.png"
    window.grab().save(str(out))
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
