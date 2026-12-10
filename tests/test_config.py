"""配置规范化与持久化测试。"""

from __future__ import annotations

import json
from pathlib import Path

from leigod_autostop.config import Config, load_config, save_config


def test_normalize_clamps_values():
    cfg = Config(
        engine_port=0,
        poll_seconds=0,
        idle_remind_minutes=0,
        repeat_remind_minutes=0,
        auto_stop_grace_minutes=-5,
        stale_minutes=1,
    ).normalized()
    assert cfg.engine_port == 1
    assert cfg.poll_seconds == 1
    assert cfg.idle_remind_minutes == 1
    assert cfg.repeat_remind_minutes == 1
    assert cfg.auto_stop_grace_minutes == 0
    assert cfg.stale_minutes == 2


def test_times_are_cleaned_and_sorted():
    cfg = Config(schedule_times=["3:5", "03:05", "25:00", "abc", "12:30"]).normalized()
    assert cfg.schedule_times == ["03:05", "12:30"]


def test_game_processes_trimmed():
    cfg = Config(game_processes=[" cs2.exe ", "", "GTA5.exe"]).normalized()
    assert cfg.game_processes == ["cs2.exe", "GTA5.exe"]


def test_roundtrip(tmp_path: Path):
    path = tmp_path / "config.json"
    cfg = Config(idle_remind_minutes=20, schedule_times=["03:00"], game_processes=["cs2.exe"])
    save_config(cfg, path)
    loaded = load_config(path)
    assert loaded.idle_remind_minutes == 20
    assert loaded.schedule_times == ["03:00"]
    assert loaded.game_processes == ["cs2.exe"]


def test_broken_config_falls_back(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    cfg = load_config(path)
    assert cfg.idle_remind_minutes == 15
    assert (tmp_path / "config.json.broken").exists()


def test_unknown_fields_are_ignored(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"idle_remind_minutes": 30, "unknown": 1}), encoding="utf-8")
    cfg = load_config(path)
    assert cfg.idle_remind_minutes == 30


def test_tray_icon_default_and_roundtrip(tmp_path: Path):
    assert Config().show_tray_icon is True
    path = tmp_path / "config.json"
    save_config(Config(show_tray_icon=False), path)
    assert load_config(path).show_tray_icon is False
