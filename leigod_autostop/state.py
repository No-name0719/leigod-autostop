"""轻量运行状态（跨重启记忆已处理过的加速事件）。"""

from __future__ import annotations

import json
import logging
from typing import Any

from .paths import state_path

log = logging.getLogger(__name__)


def load_state() -> dict[str, Any]:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(data: dict[str, Any]) -> None:
    try:
        state_path().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        log.warning("状态写入失败", exc_info=True)
