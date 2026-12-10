"""端到端自检：合成日志 + 真实账号接口，验证「空闲 -> 提醒 -> 暂停计时 -> 恢复」。

运行：
    python scripts/e2e_selftest.py

会短暂暂停本账号的计时（约 6 秒），结束后自动恢复；不会开启加速。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="leigod-autostop-e2e-"))
CONFIG = TMP / "config.json"
LOGS = TMP / "llogs"
LOGS.mkdir()

RUNNING = (
    '[1][{ts}] [debug] notify [accelerating-status-change] '
    '{{"id":"8712","status":"running","reason":"unknown","option":{{"game_id":8712,'
    '"game_name":"自检游戏","area_id":1,"line_id":-1,"show_name":"自检线路","isFreeTime":false}}}}'
)


def write_samples() -> None:
    now = datetime.now()
    path = LOGS / f"main-{now.year}-{now.month}-{now.day}.log"
    path.write_text(RUNNING.format(ts=now.strftime("%Y-%m-%d %H:%M:%S.000")) + "\n", encoding="utf-8")
    ts = time.time()
    os.utime(path, (ts, ts))

    cfg = {
        "log_dir": str(LOGS),
        "poll_seconds": 1,
        "idle_remind_minutes": 1,
        "auto_stop_enabled": True,
        "auto_stop_grace_minutes": 0,
        "stale_minutes": 30,
        "skip_free": False,
        "pause_time": True,
        "auto_resume_on_blocked": False,
        "stop_on_shutdown": False,
        "start_with_windows": False,
        "minimize_to_tray": True,
        "notify_sound": False,
        "schedule_enabled": False,
    }
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    write_samples()
    os.environ["LEIGOD_AUTOSTOP_CONFIG"] = str(CONFIG)
    os.environ["LEIGOD_AUTOSTOP_STATE"] = str(TMP / "state.json")

    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QApplication

    from leigod_autostop.app import AppController
    from leigod_autostop.ui.theme import QSS

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(QSS)

    controller = AppController(app)
    # 合成日志目录里没有 http 日志，凭证要从真实安装目录读取
    from leigod_autostop.paths import find_install_dir, find_log_dir

    real_log_dir = find_log_dir(find_install_dir(""), "")
    if real_log_dir:
        controller.account._get_log_dir = lambda: real_log_dir

    if not controller.account.available():
        print("SKIP: 没有找到 account_token，无法验证暂停计时（请先启动过雷神客户端）")
        return 3

    controller.start(minimized=True)
    # 固定空闲时长，避免依赖运行测试时用户是否正在操作电脑
    controller.idle.poll = lambda: (3600.0, False)

    result = {"ok": False}

    def finish() -> None:
        snap = controller.last_snapshot
        info = controller.account.cached()
        result["ok"] = bool(snap and snap.time_paused is True and info and info.paused)
        print(f"snapshot: headline={snap.headline} paused={snap.time_paused} left={snap.time_left}")
        print(f"account: paused={info.paused if info else None} last_error={controller.account.last_error}")
        print(f"config: {CONFIG}")

        # 无论成功失败都恢复计时，避免把测试账号留在暂停状态
        if controller.account.cached() and controller.account.cached().paused:
            ok = controller.account.recover()
            print(f"restore: {'ok' if ok else 'FAILED'}")

        controller.quit()
        app.quit()

    QTimer.singleShot(6000, finish)
    app.exec_()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
