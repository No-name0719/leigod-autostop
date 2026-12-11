"""托盘图标显示规则。"""

from leigod_autostop.util import tray_icon_visible


def test_icon_visible_when_setting_on() -> None:
    assert tray_icon_visible(True, False) is True
    assert tray_icon_visible(True, True) is True


def test_icon_hidden_immediately_when_window_closed() -> None:
    assert tray_icon_visible(False, False) is False


def test_icon_kept_while_main_window_open() -> None:
    # 主窗口还开着时先保留托盘图标，关闭窗口后才会消失
    assert tray_icon_visible(False, True) is True
