"""定时调度测试。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from leigod_autostop.scheduler import DailyScheduler


def test_due_once_per_day(tmp_path: Path):
    path = tmp_path / "state.json"
    scheduler = DailyScheduler(["03:00"], path=path)
    now = datetime(2026, 12, 10, 3, 0, 10)
    assert scheduler.due(now) is True
    assert scheduler.due(now) is False  # 同一分钟不重复
    assert scheduler.due(datetime(2026, 12, 10, 3, 1)) is False
    assert scheduler.due(datetime(2026, 12, 11, 3, 0, 1)) is True


def test_due_false_on_other_minutes(tmp_path: Path):
    scheduler = DailyScheduler(["03:00"], path=tmp_path / "state.json")
    assert scheduler.due(datetime(2026, 12, 10, 2, 59)) is False
    assert scheduler.due(datetime(2026, 12, 10, 3, 1)) is False


def test_next_run_today_and_tomorrow(tmp_path: Path):
    scheduler = DailyScheduler(["03:00", "12:30"], path=tmp_path / "state.json")
    assert scheduler.next_run(datetime(2026, 12, 10, 1, 0)) == datetime(2026, 12, 10, 3, 0)
    assert scheduler.next_run(datetime(2026, 12, 10, 4, 0)) == datetime(2026, 12, 10, 12, 30)
    assert scheduler.next_run(datetime(2026, 12, 10, 13, 0)) == datetime(2026, 12, 11, 3, 0)


def test_empty_schedule(tmp_path: Path):
    scheduler = DailyScheduler([], path=tmp_path / "state.json")
    assert scheduler.enabled is False
    assert scheduler.next_run_text() == "未启用"
    assert scheduler.due(datetime(2026, 12, 10, 3, 0)) is False


def test_state_persisted_across_instances(tmp_path: Path):
    path = tmp_path / "state.json"
    first = DailyScheduler(["03:00"], path=path)
    assert first.due(datetime(2026, 12, 10, 3, 0))
    second = DailyScheduler(["03:00"], path=path)
    assert second.due(datetime(2026, 12, 10, 3, 0)) is False
