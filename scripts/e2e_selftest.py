"""端到端自检：用合成日志 + 真实本地引擎跑一遍「空闲 -> 提醒 -> 自动停止」。

运行：
    python scripts/e2e_selftest.py

不会真的开启加速；停止指令作用在空闲引擎上，只会返回成功，不会影响用户。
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
    for stamp in (now,):
        path = LOGS / f"main-{stamp.year}-{stamp.month}-{stamp.day}.log"
        path.write_text(RUNNING.format(ts=stamp.strftime("%Y-%m-%d %H:%M:%S.000")) + "\n", encoding="utf-8")
        # 让日志看起来是刚写的，且包含一次心跳，避免被判为停滞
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
    from leigod_autostop.leigod.engine import EngineClient
    from leigod_autostop.ui.theme import QSS

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(QSS)

    if not EngineClient().reachable():
        print("SKIP: 本地加速引擎未运行，无法验证停止通道")
        return 3

    controller = AppController(app)
    controller.start(minimized=True)
    # 固定空闲时长，避免依赖运行测试时用户是否正在操作电脑
    controller.idle.poll = lambda: (3600.0, False)

    result = {"ok": False}

    def finish() -> None:
        snap = controller.last_snapshot
        stop = controller.monitor.last_stop
        result["ok"] = bool(stop and stop.ok)
        print(f"snapshot: status={snap.status} accelerating={snap.accelerating} stale={snap.stale} head={snap.headline}")
        print(f"stop: ok={getattr(stop, 'ok', None)} code={getattr(stop, 'code', None)} msg={getattr(stop, 'message', '')}")
        print(f"config: {CONFIG}")
        controller.quit()
        app.quit()

    QTimer.singleShot(6000, finish)
    app.exec_()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
