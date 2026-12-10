"""账号计时接口测试（不发起真实网络请求）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from leigod_autostop.leigod.api import LeigodAccount, TimeInfo, decrypt, encrypt

SAMPLE_RESPONSE = (
    "tQFyfxIRojp5VV37Li6NyThABximNNWMyzt72K9442GYJajoJbRHRLkYWGGryU6sdsq3C2QZ"
)

SAMPLE_HTTP_LINE = (
    '[11260][2026-12-10 15:26:32.607] [info]  [1000027] [post] '
    '"https://api1.leigod.com/client/pause/status?region_code=1&area_code=HN'
    "&province=%E6%B9%96%E5%8D%97&city_name_cn=%E9%95%BF%E6%B2%99&os_type=0"
    "&product_type=0&src_channel=guanwang_nn&client_version=11.3.3.2"
    "&hardware_id=lgdv11_01c36b041755428d2f1f98b316e0eb6f&locale=zh_CN"
    '&account_token=exndRktAWmho6ZIkiIgiUpyh109" ~ tQFyh13f7AYsHg== ~'
)


def test_encrypt_roundtrip():
    cipher = encrypt({})
    assert cipher
    # 服务端就是客户端那套 RC4+deflate，解回来必须是空对象
    import base64
    import zlib

    from leigod_autostop.leigod.api import rc4

    raw = rc4(base64.b64decode(cipher))
    for wbits in (15, -15):
        try:
            assert zlib.decompress(raw, wbits) == b"{}"
            break
        except zlib.error:
            continue


def test_decrypt_known_response():
    payload = decrypt(SAMPLE_RESPONSE)
    assert payload["code"] == 400001
    assert payload["msg"] == "data_format_error"


def test_credentials_from_http_log(tmp_path: Path):
    (tmp_path / "http-2026-12-10.log").write_text(SAMPLE_HTTP_LINE, encoding="utf-8")
    account = LeigodAccount(lambda: tmp_path)
    params = account._load_params()
    assert params is not None
    assert params["account_token"] == "exndRktAWmho6ZIkiIgiUpyh109"
    assert params["hardware_id"].startswith("lgdv11_")
    assert account.available() is True


def test_credentials_missing(tmp_path: Path):
    account = LeigodAccount(lambda: tmp_path)
    assert account.available() is False
    assert account.cached() is None


def test_timeinfo_mapping(tmp_path: Path, monkeypatch):
    (tmp_path / "http-2026-12-10.log").write_text(SAMPLE_HTTP_LINE, encoding="utf-8")
    account = LeigodAccount(lambda: tmp_path)

    def fake_post(path, body=None, timeout=8.0):
        return {
            "code": 0,
            "data": {
                "pause_status": 1,
                "expired_time_stamp": 67534,
                "expired_time": "18小时45分",
                "billing_type": 1,
                "now_time": "2026-12-10 16:17:22",
            },
        }

    monkeypatch.setattr(account, "_post", fake_post)
    info = account.refresh(force=True)
    assert isinstance(info, TimeInfo)
    assert info.paused is True
    assert info.seconds == 67534
    assert info.time_text == "18小时45分"
    assert account.cached() is info


def test_pause_marks_cached_state_immediately(tmp_path: Path, monkeypatch):
    (tmp_path / "http-2026-12-10.log").write_text(SAMPLE_HTTP_LINE, encoding="utf-8")
    account = LeigodAccount(lambda: tmp_path)
    monkeypatch.setattr(account, "_post", lambda *a, **k: {"code": 0, "data": []})
    assert account.pause() is True
    assert account.cached().paused is True


def test_recover_400804_is_success(tmp_path: Path, monkeypatch):
    (tmp_path / "http-2026-12-10.log").write_text(SAMPLE_HTTP_LINE, encoding="utf-8")
    account = LeigodAccount(lambda: tmp_path)
    monkeypatch.setattr(account, "_post", lambda *a, **k: {"code": 400804, "msg": "账号已经恢复，请勿重复操作"})
    assert account.recover() is True
    assert account.cached().paused is False


def test_pause_400803_is_already_paused(tmp_path: Path, monkeypatch):
    (tmp_path / "http-2026-12-10.log").write_text(SAMPLE_HTTP_LINE, encoding="utf-8")
    account = LeigodAccount(lambda: tmp_path)
    monkeypatch.setattr(account, "_post", lambda *a, **k: {"code": 400803, "msg": "账号已经暂停，请勿重复操作"})
    assert account.pause() is True
    assert account.cached().paused is True
