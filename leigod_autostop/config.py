"""配置读写。配置保存在 %APPDATA%\\LeigodAutoStop\\config.json。"""

from __future__ import annotations

import copy
import json
import logging
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from .paths import config_path

log = logging.getLogger(__name__)

_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


@dataclass
class Config:
    # 雷神路径（留空自动探测）
    leigod_dir: str = ""
    log_dir: str = ""

    # 连接
    engine_port: int = 10908
    poll_seconds: int = 2

    # 空闲提醒 / 自动暂停计时
    idle_remind_minutes: int = 15
    repeat_remind_minutes: int = 10
    auto_stop_enabled: bool = True
    auto_stop_grace_minutes: int = 5
    pause_time: bool = True
    auto_resume_on_blocked: bool = True

    # 日志停滞（客户端疑似已退出但仍在计费）
    stale_minutes: int = 8

    # Steam 免费加速不处理
    skip_free: bool = True

    # 关机 / 定时
    stop_on_shutdown: bool = True
    schedule_enabled: bool = False
    schedule_times: list[str] = field(default_factory=lambda: ["03:00"])

    # 其它
    start_with_windows: bool = False
    minimize_to_tray: bool = True
    notify_sound: bool = True
    game_processes: list[str] = field(default_factory=list)

    def normalized(self) -> "Config":
        """裁剪非法值，保证运行期安全。"""
        cfg = copy.deepcopy(self)
        cfg.engine_port = _clamp(int(cfg.engine_port), 1, 65535)
        cfg.poll_seconds = _clamp(int(cfg.poll_seconds), 1, 60)
        cfg.idle_remind_minutes = _clamp(int(cfg.idle_remind_minutes), 1, 24 * 60)
        cfg.repeat_remind_minutes = _clamp(int(cfg.repeat_remind_minutes), 1, 24 * 60)
        cfg.auto_stop_grace_minutes = _clamp(int(cfg.auto_stop_grace_minutes), 0, 24 * 60)
        cfg.stale_minutes = _clamp(int(cfg.stale_minutes), 2, 24 * 60)
        cfg.schedule_times = _clean_times(cfg.schedule_times)
        cfg.game_processes = [str(x).strip() for x in cfg.game_processes if str(x).strip()]
        return cfg

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def _clean_times(values: Any) -> list[str]:
    result: list[str] = []
    if not isinstance(values, (list, tuple)):
        return result
    for item in values:
        text = str(item).strip()
        match = _TIME_RE.match(text)
        if not match:
            continue
        result.append(f"{int(match.group(1)):02d}:{int(match.group(2)):02d}")
    return sorted(set(result))


def load_config(path: Path | None = None) -> Config:
    path = path or config_path()
    if not path.exists():
        return Config()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        log.warning("配置文件损坏，使用默认配置：%s", exc)
        _backup_broken(path)
        return Config()

    known = {f.name for f in fields(Config)}
    data = {k: v for k, v in raw.items() if k in known}
    try:
        cfg = Config(**data).normalized()
    except Exception as exc:
        log.warning("配置字段非法，使用默认配置：%s", exc)
        return Config()
    return cfg


def save_config(cfg: Config, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(cfg.normalized().to_json(), encoding="utf-8")
    tmp.replace(path)


def _backup_broken(path: Path) -> None:
    try:
        path.replace(path.with_suffix(".json.broken"))
    except OSError:
        pass
