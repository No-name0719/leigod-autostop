"""雷神本地引擎 WebSocket 控制通道。

引擎 leishenSdk.exe 在 127.0.0.1:10908 提供 JSON-RPC：
  {"method": 100007, "param": {"game_id": -1, ...}, "id": 1}

实测 100007（stop-acc）无需登录态即可成功，因此本工具只依赖这个本地通道停加速。
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from dataclasses import dataclass

log = logging.getLogger(__name__)

METHOD_START_ACC = 100006
METHOD_STOP_ACC = 100007
METHOD_NOTIFY = 100008
METHOD_QUERY = 100009
METHOD_LOGIN = 100014

REASON_OTHER = {"code": 555, "message": "other"}


@dataclass
class StopResult:
    ok: bool
    code: int | None = None
    message: str = ""
    game_id: int | None = None
    duration: float = 0.0


class EngineClient:
    def __init__(self, port: int = 10908, timeout: float = 3.0) -> None:
        self.port = int(port)
        self.timeout = timeout
        self._reachable_cache: tuple[float, bool] = (0.0, False)
        self._lock = threading.Lock()

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}"

    def _connect(self):
        from websocket import create_connection

        return create_connection(
            self.url,
            timeout=self.timeout,
            enable_multithread=True,
            http_proxy_host=None,
            http_no_proxy=["127.0.0.1", "localhost"],
        )

    def call(self, method: int, param: dict, timeout: float = 6.0) -> dict | None:
        """发送一条 RPC 并等待相同 id 的响应。"""
        request_id = int(time.time() * 1000) % 1_000_000
        message = json.dumps({"method": method, "param": param, "id": request_id})
        ws = None
        deadline = time.time() + timeout
        try:
            ws = self._connect()
            ws.send(message)
            while time.time() < deadline:
                try:
                    raw = ws.recv()
                except Exception:
                    continue
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                if isinstance(obj, dict) and obj.get("id") == request_id:
                    return obj
            return None
        except Exception as exc:
            log.debug("引擎 RPC 失败 method=%s: %s", method, exc)
            return None
        finally:
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass

    def stop(self, game_id: int = -1, timeout: float = 6.0) -> StopResult:
        """停止加速；game_id=-1 表示停止全部任务。"""
        started = time.time()
        response = self.call(
            METHOD_STOP_ACC,
            {
                "game_id": int(game_id),
                "_reason": "other",
                "reason": dict(REASON_OTHER),
            },
            timeout=timeout,
        )
        duration = time.time() - started
        if response is None:
            return StopResult(False, None, "本地引擎无响应", None, duration)
        code = response.get("code")
        data = response.get("data") or {}
        ok = code == 200
        return StopResult(
            ok=ok,
            code=code if isinstance(code, int) else None,
            message=str(response.get("msg") or ""),
            game_id=data.get("game_id") if isinstance(data, dict) else None,
            duration=duration,
        )

    def reachable(self, ttl: float = 5.0) -> bool:
        """引擎端口是否可连接（带缓存，避免每次轮询都建连接）。"""
        now = time.time()
        with self._lock:
            cached_at, cached = self._reachable_cache
            if now - cached_at < ttl:
                return cached
        alive = self._probe_port()
        with self._lock:
            self._reachable_cache = (now, alive)
        return alive

    def _probe_port(self) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=0.6):
                return True
        except OSError:
            return False

    def invalidate(self) -> None:
        with self._lock:
            self._reachable_cache = (0.0, False)
