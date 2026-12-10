"""日志解析与增量读取测试。"""

from __future__ import annotations

import os
import time
from pathlib import Path

from leigod_autostop.leigod.logs import LogWatcher, parse_fallback_line, parse_line

RUNNING_LINE = (
    '[21712][2026-12-03 23:19:18.701] [debug] notify [accelerating-status-change] '
    '{"id":"8712","status":"running","reason":"unknown","option":{"game_id":8712,'
    '"game_name":"杀戮尖塔2","area_id":18959,"line_id":-1,"show_name":"华南-香港-3513 (电信)",'
    '"isFreeTime":false}}'
)

NORMAL_LINE = (
    '[21712][2026-12-03 23:20:47.971] [debug] notify [accelerating-status-change] '
    '{"id":"8712","status":"normal","reason":"unknown","option":{"game_id":8712,'
    '"game_name":"杀戮尖塔2","isFreeTime":false}}'
)

FREE_LINE = (
    '[21712][2026-12-03 23:19:18.701] [debug] notify [accelerating-status-change] '
    '{"id":"109","status":"running","reason":"unknown","option":{"game_id":109,'
    '"game_name":"Steam商店|社区","isFreeTime":true}}'
)


def test_parse_running_event():
    event = parse_line(RUNNING_LINE)
    assert event is not None
    assert event.status == "running"
    assert event.game_id == 8712
    assert event.game_name == "杀戮尖塔2"
    assert event.is_free is False
    assert event.line_name.startswith("华南-香港")
    assert event.ts > 0


def test_parse_normal_event():
    event = parse_line(NORMAL_LINE)
    assert event is not None and event.stopped


def test_steam_is_free_even_without_flag():
    line = RUNNING_LINE.replace('"game_id":8712', '"game_id":109').replace(
        '"isFreeTime":false', '"isFreeTime":false'
    )
    event = parse_line(line)
    assert event is not None and event.is_free


def test_parse_free_line():
    event = parse_line(FREE_LINE)
    assert event is not None and event.is_free is True


def test_parse_garbage_returns_none():
    assert parse_line("") is None
    assert parse_line("[1][2026-12-03 23:19:18.701] [info]  hello") is None
    assert parse_line("[accelerating-status-change] not-json") is None


def test_fallback_stop_line():
    event = parse_fallback_line("[11260][2026-12-10 15:26:05.636] [info]  ipc handle stop-acc with [{\"reason\":\"other\"}]")
    assert event is not None and event.status == "normal"


def test_watcher_incremental(tmp_path: Path):
    log_dir = tmp_path / "llogs"
    log_dir.mkdir()
    log_file = log_dir / "main-2026-12-3.log"
    log_file.write_text(RUNNING_LINE + "\n", encoding="utf-8")

    watcher = LogWatcher(log_dir)
    events = watcher.poll()
    assert len(events) == 1 and events[0].running
    assert watcher.last_event is not None and watcher.last_event.running
    assert watcher.poll() == []  # 没有新行

    with log_file.open("a", encoding="utf-8") as handle:
        handle.write(NORMAL_LINE + "\n")
    events = watcher.poll()
    assert len(events) == 1 and events[0].stopped
    assert watcher.last_event is not None and watcher.last_event.stopped


def test_watcher_handles_partial_line(tmp_path: Path):
    log_dir = tmp_path / "llogs"
    log_dir.mkdir()
    log_file = log_dir / "main-2026-12-3.log"
    half = RUNNING_LINE[:80]
    log_file.write_text(half, encoding="utf-8")
    watcher = LogWatcher(log_dir)
    assert watcher.poll() == []
    with log_file.open("a", encoding="utf-8") as handle:
        handle.write(RUNNING_LINE[80:] + "\n")
    events = watcher.poll()
    assert len(events) == 1 and events[0].game_id == 8712


def test_watcher_rollover(tmp_path: Path):
    log_dir = tmp_path / "llogs"
    log_dir.mkdir()
    older = log_dir / "main-2026-12-2.log"
    older.write_text(NORMAL_LINE + "\n", encoding="utf-8")
    watcher = LogWatcher(log_dir)
    watcher.poll()

    newer = log_dir / "main-2026-12-3.log"
    newer.write_text(RUNNING_LINE + "\n", encoding="utf-8")
    os.utime(newer, (time.time(), time.time()))
    events = watcher.poll()
    assert len(events) == 1 and events[0].running
    assert watcher.current_file == newer


def test_watcher_missing_dir():
    watcher = LogWatcher(Path("Z:/definitely/not/here"))
    assert watcher.poll() == []
    assert watcher.available is False
    assert watcher.log_age is None


def test_watcher_detects_paused_start_block(tmp_path: Path):
    log_dir = tmp_path / "llogs"
    log_dir.mkdir()
    line = (
        '[1][2026-12-10 16:11:03.387] [info]  ipc handle start-acc with [{"game_id":8712}]\n'
        '[1][2026-12-10 16:11:03.600] [error] startAcc error {"code":10007,"msg":"时长暂停中"}\n'
    )
    (log_dir / "main-2026-12-10.log").write_text(line, encoding="utf-8")
    watcher = LogWatcher(log_dir)
    watcher.poll()
    assert watcher.last_pause_blocked_ts > 0
