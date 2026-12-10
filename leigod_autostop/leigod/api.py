"""雷神账号时长接口：查询/暂停/恢复计时。

实测（2026-12-10，客户端 11.3.3.2）：
  POST https://api1.leigod.com/client/pause/status   -> 账号时长状态（pause_status: 0 计时中 / 1 已暂停）
  POST https://api1.leigod.com/client/pause          -> 暂停计时
  POST https://api1.leigod.com/client/recover        -> 恢复计时

请求体是加密后的 `{}`，必须使用 Content-Type: text/plain；
加密方式（复刻自 @leigod/crypto）：base64(RC4(raw_deflate(json), key=b"abc"))；
响应：base64(RC4(zlib(json)))，个别响应缺少 zlib 尾部，用 decompressobj 容错解析。

凭证直接复用客户端 http 日志 query 里的 account_token / hardware_id，
不保存账号密码，token 过期后由客户端下次运行时自动刷新进日志。
"""

from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

log = logging.getLogger(__name__)

KEY = b"abc"
API_HOST = "https://api1.leigod.com"
STATUS_PATH = "/client/pause/status"
PAUSE_PATH = "/client/pause"
RECOVER_PATH = "/client/recover"

_QUERY_RE = re.compile(r'"(https://api1\.leigod\.com/client/pause/status\?[^"]+)"')
_TOKEN_RE = re.compile(r"account_token=([A-Za-z0-9]+)")


def rc4(data: bytes, key: bytes = KEY) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    i = j = 0
    out = bytearray()
    for ch in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(ch ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def encrypt(obj: dict) -> str:
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    raw = compressor.compress(json.dumps(obj, separators=(",", ":")).encode()) + compressor.flush()
    return base64.b64encode(rc4(raw)).decode()


def decrypt(text: str) -> dict:
    text = (text or "").strip()
    if not text:
        return {}
    if text.startswith("{"):  # 少数接口直接返回明文
        return json.loads(text)
    raw = rc4(base64.b64decode(text))
    data = b""
    for wbits in (15, -15):
        try:
            data = zlib.decompressobj(wbits).decompress(raw)
            if data:
                break
        except zlib.error:
            continue
    if not data:
        raise ValueError("响应解密失败")
    return json.loads(data.decode("utf-8", "replace"))


@dataclass
class TimeInfo:
    paused: bool
    seconds: int
    time_text: str
    billing_type: int
    server_time: str
    raw: dict


class LeigodAccount:
    """账号时长操作。所有网络调用都做了缓存/失败降级，不阻塞主界面。"""

    def __init__(self, log_dir_getter, ttl: float = 15.0) -> None:
        self._get_log_dir = log_dir_getter
        self._ttl = ttl
        self._params: dict[str, str] | None = None
        self._params_ts = 0.0
        self._info: TimeInfo | None = None
        self._info_ts = 0.0
        self._refreshing = False
        self._lock = threading.Lock()
        self._hold_state: bool | None = None
        self._hold_until = 0.0
        self.last_error = ""

    # ---------------------------------------------------------------- 凭证
    def _load_params(self, force: bool = False) -> dict[str, str] | None:
        now = time.time()
        if not force and self._params and now - self._params_ts < 300:
            return self._params
        log_dir = self._get_log_dir()
        if not log_dir:
            return None
        newest = sorted(Path(log_dir).glob("http-*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in newest[:2]:
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            matches = _QUERY_RE.findall(text)
            if not matches:
                continue
            query = urlparse(matches[-1]).query
            params = dict(parse_qsl(query, keep_blank_values=True))
            if params.get("account_token") and params.get("hardware_id"):
                self._params = params
                self._params_ts = now
                return params
        return None

    @property
    def token(self) -> str:
        params = self._load_params()
        return (params or {}).get("account_token", "")

    def available(self) -> bool:
        return self._load_params() is not None

    # ---------------------------------------------------------------- 请求
    def _post(self, path: str, body: dict | None = None, timeout: float = 8.0) -> dict | None:
        params = self._load_params(force=True) if self._params is None else self._params
        if not params:
            self.last_error = "未找到 account_token（雷神客户端可能从未运行）"
            return None
        import requests

        try:
            response = requests.post(
                API_HOST + path,
                params=params,
                data=encrypt(body or {}),
                headers={"Content-Type": "text/plain", "User-Agent": "leigod/11.3.3.2"},
                timeout=timeout,
            )
            payload = decrypt(response.text)
            if payload.get("code") not in (0, 200):
                self.last_error = f"{payload.get('code')} {payload.get('msg') or ''}".strip()
                log.warning("时长接口 %s 返回异常：%s", path, self.last_error)
            return payload
        except Exception as exc:
            self.last_error = str(exc)
            log.warning("时长接口 %s 调用失败：%s", path, exc)
            return None

    # ---------------------------------------------------------------- 查询
    def refresh(self, force: bool = False) -> TimeInfo | None:
        if not force and self._info and time.time() - self._info_ts < self._ttl:
            return self._info
        payload = self._post(STATUS_PATH)
        if not payload or payload.get("code") not in (0, 200):
            return None
        data = payload.get("data") or {}
        try:
            info = TimeInfo(
                paused=int(data.get("pause_status") or 0) == 1,
                seconds=int(data.get("expired_time_stamp") or 0),
                time_text=str(data.get("expired_time") or ""),
                billing_type=int(data.get("billing_type") or 0),
                server_time=str(data.get("now_time") or ""),
                raw=data,
            )
        except Exception:
            return None
        if self._hold_state is not None and time.time() < self._hold_until and info.paused != self._hold_state:
            # 服务端状态可能短暂滞后，先维持刚操作后的状态，避免界面来回跳
            info.paused = self._hold_state
        with self._lock:
            self._info = info
            self._info_ts = time.time()
        return info

    def cached(self) -> TimeInfo | None:
        """返回缓存状态；过期时在后台刷新，绝不阻塞界面。"""
        info = self._info
        expired = time.time() - self._info_ts > self._ttl
        if expired and not self._refreshing:
            self._refreshing = True

            def worker() -> None:
                try:
                    self.refresh(force=True)
                finally:
                    self._refreshing = False

            threading.Thread(target=worker, name="TimeAccountRefresh", daemon=True).start()
        return info

    # ---------------------------------------------------------------- 操作
    def _mark_paused(self, paused: bool) -> None:
        """先乐观更新缓存，让界面立即切换；随后再用服务端数据校正。"""
        self._hold_state = paused
        self._hold_until = time.time() + 8.0
        with self._lock:
            if self._info is not None:
                self._info.paused = paused
                self._info_ts = time.time()
            else:
                self._info = TimeInfo(paused, 0, "", 0, "", {})
                self._info_ts = time.time()

    def pause(self) -> bool:
        payload = self._post(PAUSE_PATH)
        code = (payload or {}).get("code")
        ok = code in (0, 200, 400803, 400804, 400805)
        if ok:
            self._mark_paused(True)
            log.info("已暂停时长计时")
            threading.Thread(target=lambda: self.refresh(force=True), daemon=True).start()
        return ok

    def recover(self) -> bool:
        payload = self._post(RECOVER_PATH)
        code = (payload or {}).get("code")
        # 400804: 账号已经恢复，属于幂等成功
        ok = code in (0, 200, 400804)
        if ok:
            self._mark_paused(False)
            log.info("已恢复时长计时")
            threading.Thread(target=lambda: self.refresh(force=True), daemon=True).start()
        return ok
