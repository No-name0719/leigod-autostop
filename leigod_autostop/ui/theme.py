"""界面主题（深色）。"""

QSS = """
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
    color: #e6e9ef;
}
QMainWindow, QDialog { background: #0f1116; }
QWidget#Root { background: #0f1116; }

QLabel#AppTitle { font-size: 20px; font-weight: 600; color: #f5f7fa; }
QLabel#AppSubtitle { color: #7d8698; font-size: 12px; }
QLabel#BannerTitle { font-size: 26px; font-weight: 700; color: #f5f7fa; }
QLabel#BannerDetail { color: #9aa4b6; font-size: 13px; }
QLabel#CardTitle { color: #7d8698; font-size: 12px; }
QLabel#CardValue { color: #e6e9ef; font-size: 15px; font-weight: 600; }
QLabel#Footer { color: #6d7688; font-size: 12px; }
QLabel#Hint { color: #7d8698; font-size: 12px; }

QFrame#Banner {
    background: #171a21;
    border: 1px solid #262b36;
    border-radius: 14px;
}
QFrame#Card {
    background: #151821;
    border: 1px solid #232833;
    border-radius: 12px;
}
QFrame#Divider { background: #222733; max-height: 1px; border: none; }

QPushButton {
    background: #1c212c;
    border: 1px solid #2b3240;
    border-radius: 9px;
    padding: 9px 16px;
    color: #dfe4ec;
}
QPushButton:hover { background: #232a37; border-color: #3a4456; }
QPushButton:pressed { background: #1a1f29; }
QPushButton#Primary {
    background: #2f6df6;
    border: 1px solid #2f6df6;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#Primary:hover { background: #3d7bff; }
QPushButton#Danger {
    background: #e5484d;
    border: 1px solid #e5484d;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#Danger:hover { background: #f05257; }
QPushButton#Danger:disabled { background: #3a2427; border-color: #3a2427; color: #8a6a6c; }
QPushButton#Ghost {
    background: transparent;
    border: 1px solid #2b3240;
    color: #aeb7c6;
}
QPushButton#Ghost:hover { background: #1a1f29; color: #e6e9ef; }
QPushButton#Link {
    background: transparent;
    border: none;
    color: #6f9bff;
    padding: 4px 6px;
}
QPushButton#Link:hover { color: #9dbcff; text-decoration: underline; }

QListWidget {
    background: #12151d;
    border: 1px solid #232833;
    border-radius: 12px;
    padding: 6px;
    outline: none;
}
QListWidget::item {
    padding: 7px 8px;
    border-radius: 7px;
    color: #c6cdda;
}
QListWidget::item:selected { background: #1e2532; color: #eef2f8; }

QLineEdit, QSpinBox, QComboBox {
    background: #12151d;
    border: 1px solid #2b3240;
    border-radius: 8px;
    padding: 7px 9px;
    selection-background-color: #2f6df6;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: #2f6df6; }
QCheckBox { spacing: 8px; color: #d5dbe6; }
QCheckBox::indicator {
    width: 16px; height: 16px;
    border-radius: 4px;
    border: 1px solid #39424f;
    background: #12151d;
}
QCheckBox::indicator:checked {
    background: #2f6df6;
    border-color: #2f6df6;
    image: none;
}

QGroupBox {
    border: 1px solid #232833;
    border-radius: 10px;
    margin-top: 14px;
    padding: 14px 14px 10px 14px;
    color: #8f99aa;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
    color: #8f99aa;
    font-size: 12px;
}

QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }

QToolTip {
    background: #1c212c;
    color: #e6e9ef;
    border: 1px solid #2b3240;
    padding: 5px 8px;
}

QMenu {
    background: #171a21;
    border: 1px solid #2b3240;
    padding: 6px;
}
QMenu::item { padding: 7px 22px; border-radius: 6px; }
QMenu::item:selected { background: #232a37; }
"""
