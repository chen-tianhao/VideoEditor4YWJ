"""界面配色与全局样式。"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

BG = "#17191d"
CARD = "#202329"
CARD_HI = "#272b32"
BORDER = "#343a43"
TEXT = "#e7e9ec"
MUTED = "#8d949e"
ACCENT = "#4c8dff"
ACCENT_DIM = "#233250"
SUCCESS = "#3fb950"
WARN = "#d29922"
DANGER = "#f2555a"

FONT_CANDIDATES = (
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "PingFang SC",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "Segoe UI",
)


def pick_font() -> str:
    available = set(QFontDatabase.families())
    for family in FONT_CANDIDATES:
        if family in available:
            return family
    return QApplication.font().family()


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    family = pick_font()
    app.setFont(QFont(family, 10))

    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(BG))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(CARD))
    pal.setColor(QPalette.AlternateBase, QColor(CARD_HI))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.Button, QColor(CARD))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor(CARD_HI))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.PlaceholderText, QColor(MUTED))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(MUTED))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#5f666f"))
    app.setPalette(pal)

    app.setStyleSheet(
        f"""
        QWidget {{
            font-size: 13px;
            color: {TEXT};
        }}
        QMainWindow, QDialog {{ background: {BG}; }}
        QToolTip {{
            background: {CARD_HI}; color: {TEXT};
            border: 1px solid {BORDER}; padding: 4px 6px;
        }}
        QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {{
            background: {CARD}; border: 1px solid {BORDER};
            border-radius: 6px; padding: 5px 8px;
            selection-background-color: {ACCENT};
        }}
        QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
            border-color: {ACCENT};
        }}
        QSpinBox::up-button, QSpinBox::down-button {{ width: 14px; background: {CARD_HI}; border: none; }}
        QComboBox QAbstractItemView {{
            background: {CARD}; border: 1px solid {BORDER};
            selection-background-color: {ACCENT_DIM}; outline: none;
        }}
        QPushButton {{
            background: {CARD}; border: 1px solid {BORDER};
            border-radius: 6px; padding: 6px 14px;
        }}
        QPushButton:hover {{ background: {CARD_HI}; }}
        QPushButton:pressed {{ background: {BORDER}; }}
        QPushButton:disabled {{ color: #5f666f; border-color: #2a2e35; }}
        QPushButton#primary {{
            background: {ACCENT}; border: 1px solid {ACCENT};
            color: #ffffff; font-weight: 600; padding: 9px 26px;
        }}
        QPushButton#primary:hover {{ background: #5d99ff; }}
        QPushButton#primary:disabled {{ background: #2d3646; border-color: #2d3646; color: #6b7480; }}
        QPushButton#chip {{
            border-radius: 13px; padding: 5px 15px;
            color: {MUTED}; background: transparent;
        }}
        QPushButton#chip:hover {{ color: {TEXT}; background: {CARD}; }}
        QPushButton#chip:checked {{
            color: {ACCENT}; background: {ACCENT_DIM};
            border: 1px solid {ACCENT}; font-weight: 600;
        }}
        QPushButton#ghost {{ background: transparent; border: none; color: {MUTED}; padding: 4px 8px; }}
        QPushButton#ghost:hover {{ color: {TEXT}; }}
        QCheckBox {{ color: {MUTED}; }}
        QCheckBox::indicator {{
            width: 14px; height: 14px; border-radius: 4px;
            border: 1px solid {BORDER}; background: {CARD};
        }}
        QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
        QProgressBar {{
            border: none; border-radius: 3px; background: {CARD_HI};
            height: 6px; text-align: center;
        }}
        QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
        QSlider::groove:horizontal {{ height: 4px; background: {CARD_HI}; border-radius: 2px; }}
        QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
        QSlider::handle:horizontal {{
            width: 14px; height: 14px; margin: -6px 0;
            border-radius: 7px; background: {TEXT};
        }}
        QListWidget {{
            background: {CARD}; border: 1px solid {BORDER};
            border-radius: 8px; padding: 4px; outline: none;
        }}
        QListWidget::item {{ padding: 4px 6px; border-radius: 5px; }}
        QListWidget::item:selected {{ background: {ACCENT_DIM}; color: {TEXT}; }}
        QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 24px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        """
    )
