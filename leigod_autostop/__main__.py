"""入口：GUI 主程序，以及供计划任务调用的无界面命令。

  python -m leigod_autostop                 启动窗口
  python -m leigod_autostop --minimized     最小化到托盘
  python -m leigod_autostop --stop-now      仅停止一次加速（供计划任务调用）
  python -m leigod_autostop --diagnose      打印环境诊断
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import sys

from .paths import APP_NAME, APP_TITLE, APP_VERSION, app_log_path


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    formatter = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    try:
        file_handler = logging.handlers.RotatingFileHandler(
            app_log_path(), maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    except OSError:
        pass

    if not getattr(sys, "frozen", False):
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)


def run_headless_stop() -> int:
    """供计划任务调用：暂停计时（失败则退化为停止加速）。"""
    from .config import load_config
    from .leigod.api import LeigodAccount
    from .leigod.engine import EngineClient
    from .paths import find_install_dir, find_log_dir

    cfg = load_config()
    log_dir = find_log_dir(find_install_dir(cfg.leigod_dir), cfg.log_dir)
    account = LeigodAccount(lambda: log_dir)
    if account.pause():
        info = account.cached()
        print(f"OK 已暂停计时{'，剩余 ' + info.time_text if info else ''}")
        return 0
    result = EngineClient(cfg.engine_port).stop(-1)
    print(f"FAIL 无法暂停计时（{account.last_error}），已尝试停止加速 ok={result.ok}")
    return 2


def diagnose() -> int:
    from .config import load_config
    from .leigod import processes
    from .leigod.engine import EngineClient
    from .leigod.logs import LogWatcher
    from .paths import find_install_dir, find_log_dir
    from .system.idle import IdleTracker

    cfg = load_config()
    install = find_install_dir(cfg.leigod_dir)
    log_dir = find_log_dir(install, cfg.log_dir)
    watcher = LogWatcher(log_dir)
    watcher.poll()
    idle = IdleTracker()
    idle_seconds, locked = idle.poll()
    engine = EngineClient(cfg.engine_port)
    last = watcher.last_event
    data = {
        "version": APP_VERSION,
        "install_dir": str(install) if install else None,
        "log_dir": str(log_dir) if log_dir else None,
        "log_file": str(watcher.current_file) if watcher.current_file else None,
        "log_age_seconds": round(watcher.log_age, 1) if watcher.log_age is not None else None,
        "last_event": {
            "status": last.status,
            "game_id": last.game_id,
            "is_free": last.is_free,
            "line": last.line_name,
        }
        if last
        else None,
        "client_running": processes.client_running(),
        "engine_running": processes.engine_running(),
        "engine_reachable": engine.reachable(),
        "engine_port": cfg.engine_port,
        "idle_seconds": round(idle_seconds, 1),
        "locked": locked,
    }
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    setup_logging(verbose="--debug" in argv)

    if "--stop-now" in argv:
        return run_headless_stop()
    if "--diagnose" in argv:
        return diagnose()

    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication, QMessageBox

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setQuitOnLastWindowClosed(False)

    from .ui.theme import QSS
    from .ui.tray import app_icon

    app.setStyleSheet(QSS)
    app.setWindowIcon(app_icon())

    import win32api
    import win32event
    import winerror

    mutex = win32event.CreateMutex(None, False, "Local\\LeigodAutoStopSingleton")
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        QMessageBox.information(None, APP_TITLE, "程序已经在运行，请在系统托盘中查看。")
        return 0

    from .app import AppController

    controller = AppController(app)
    app._controller = controller  # 防止被回收
    controller.start(minimized="--minimized" in argv)
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
