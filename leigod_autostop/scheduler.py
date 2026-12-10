"""每日定时停止。"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

from .paths import state_path

log = logging.getLogger(__name__)


class DailyScheduler:
    def __init__(self, times: list[str], path: Path | None = None) -> None:
        self.times = list(times)
        self._path = path or state_path()
        self._state = self._load()

    @property
    def enabled(self) -> bool:
        return bool(self.times)

    def set_times(self, times: list[str]) -> None:
        self.times = list(times)

    def due(self, now: datetime | None = None) -> bool:
        now = now or datetime.now()
        key = now.strftime("%Y-%m-%d %H:%M")
        if key == self._state.get("last_fired"):
            return False
        current = now.strftime("%H:%M")
        if current not in self.times:
            return False
        self._state["last_fired"] = key
        self._save()
        log.info("触发定时停止：%s", key)
        return True

    def next_run(self, now: datetime | None = None) -> datetime | None:
        if not self.times:
            return None
        now = now or datetime.now()
        for offset in (0, 1):
            day = (now + timedelta(days=offset)).date()
            for text in self.times:
                hour, minute = (int(part) for part in text.split(":"))
                candidate = datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute)
                if candidate > now:
                    return candidate
        return None

    def next_run_text(self) -> str:
        nxt = self.next_run()
        if not nxt:
            return "未启用"
        if nxt.date() == datetime.now().date():
            return f"今天 {nxt:%H:%M}"
        return f"{nxt:%m-%d %H:%M}"

    def _load(self) -> dict:
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save(self) -> None:
        try:
            self._path.write_text(json.dumps(self._state, ensure_ascii=False), encoding="utf-8")
        except OSError:
            log.warning("定时状态写入失败", exc_info=True)
