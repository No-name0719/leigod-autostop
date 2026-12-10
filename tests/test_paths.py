from __future__ import annotations

import sys
from pathlib import Path

from leigod_autostop import paths

UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
WOW = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"


class _Key:
    def __init__(self, subkeys: dict | None = None, values: dict | None = None):
        self.subkeys = subkeys or {}
        self.values = values or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeWinreg:
    HKEY_CURRENT_USER = 1
    HKEY_LOCAL_MACHINE = 2

    def __init__(self, table: dict):
        self.table = table

    def OpenKey(self, root, sub):
        if isinstance(root, _Key):
            try:
                return root.subkeys[sub]
            except KeyError:
                raise OSError("not found")
        try:
            return self.table[(root, sub)]
        except KeyError:
            raise OSError("not found")

    def QueryInfoKey(self, key):
        return (len(key.subkeys), 0, 0)

    def EnumKey(self, key, index):
        return list(key.subkeys)[index]

    def QueryValueEx(self, key, name):
        if name not in key.values:
            raise OSError("value not found")
        return key.values[name], 0


def _make_install(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "leigod.exe").write_text("", encoding="utf-8")
    (root / "resources").mkdir(exist_ok=True)
    return root


def _fake_registry(install: Path, display: str = "雷神加速器") -> _FakeWinreg:
    uninstall = _Key(
        subkeys={"Leigod": _Key(values={"DisplayName": display, "InstallLocation": str(install)})}
    )
    return _FakeWinreg(
        {
            (_FakeWinreg.HKEY_CURRENT_USER, UNINSTALL): uninstall,
            (_FakeWinreg.HKEY_LOCAL_MACHINE, UNINSTALL): _Key(),
            (_FakeWinreg.HKEY_LOCAL_MACHINE, WOW): _Key(),
        }
    )


def test_registry_reads_install_location(tmp_path: Path, monkeypatch):
    install = _make_install(tmp_path / "tool" / "LeiGod_Acc")
    monkeypatch.setitem(sys.modules, "winreg", _fake_registry(install))
    assert paths._registry_install_dirs() == [install]


def test_registry_ignores_other_products(tmp_path: Path, monkeypatch):
    install = _make_install(tmp_path / "tool" / "LeiGod_Acc")
    monkeypatch.setitem(sys.modules, "winreg", _fake_registry(install, display="Other App"))
    assert paths._registry_install_dirs() == []


def test_registry_display_icon_fallback(tmp_path: Path, monkeypatch):
    install = _make_install(tmp_path / "tool" / "LeiGod_Acc")
    uninstall = _Key(
        subkeys={
            "Leigod": _Key(
                values={
                    "DisplayName": "leigod",
                    "DisplayIcon": f'"{install / "leigod.exe"}",0',
                }
            )
        }
    )
    fake = _FakeWinreg(
        {
            (_FakeWinreg.HKEY_CURRENT_USER, UNINSTALL): uninstall,
            (_FakeWinreg.HKEY_LOCAL_MACHINE, UNINSTALL): _Key(),
            (_FakeWinreg.HKEY_LOCAL_MACHINE, WOW): _Key(),
        }
    )
    monkeypatch.setitem(sys.modules, "winreg", fake)
    assert paths._registry_install_dirs() == [install]


def test_find_install_dir_uses_registry(tmp_path: Path, monkeypatch):
    install = _make_install(tmp_path / "tool" / "LeiGod_Acc")
    monkeypatch.setattr(paths, "_process_install_dir", lambda: None)
    monkeypatch.setattr(paths, "_registry_install_dirs", lambda: [install])
    monkeypatch.setattr(paths, "candidate_install_dirs", lambda: [])
    assert paths.find_install_dir("") == install


def test_find_install_dir_skips_invalid_registry_path(tmp_path: Path, monkeypatch):
    bad = tmp_path / "bad"
    bad.mkdir()
    good = _make_install(tmp_path / "tool" / "LeiGod_Acc")
    monkeypatch.setattr(paths, "_process_install_dir", lambda: None)
    monkeypatch.setattr(paths, "_registry_install_dirs", lambda: [bad])
    monkeypatch.setattr(paths, "candidate_install_dirs", lambda: [good])
    assert paths.find_install_dir("") == good


def test_env_home_beats_registry(tmp_path: Path, monkeypatch):
    env_dir = _make_install(tmp_path / "env" / "LeiGod")
    reg_dir = _make_install(tmp_path / "reg" / "LeiGod")
    monkeypatch.setenv("LEIGOD_HOME", str(env_dir))
    monkeypatch.setattr(paths, "_process_install_dir", lambda: None)
    monkeypatch.setattr(paths, "_registry_install_dirs", lambda: [reg_dir])
    monkeypatch.setattr(paths, "candidate_install_dirs", lambda: [reg_dir])
    assert paths.find_install_dir("") == env_dir


def test_read_client_version(tmp_path: Path):
    install = _make_install(tmp_path / "LeiGod")
    (install / "version_f.txt").write_text("11.3.3.2\n", encoding="utf-8")
    assert paths.read_client_version(install) == "11.3.3.2"
    assert paths.read_client_version(None) == ""
    assert paths.read_client_version(tmp_path / "missing") == ""


def test_registry_ignores_own_tool(tmp_path: Path, monkeypatch):
    install = _make_install(tmp_path / "Programs" / "LeigodAutoStop")
    monkeypatch.setitem(sys.modules, "winreg", _fake_registry(install, display="雷神计时守护"))
    assert paths._registry_install_dirs() == []
