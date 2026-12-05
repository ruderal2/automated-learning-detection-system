from __future__ import annotations

# Paper-like design tokens, mirrored from the design package.

BG = "#F3F2ED"
SURFACE = "#FFFEFA"
SURFACE_2 = "#F8F7F2"
SURFACE_3 = "#EFEEE7"
INK = "#1C2421"
INK_2 = "#303A35"
MUTED = "#6D7670"
FAINT = "#98A09A"
LINE = "#E5E3DA"
LINE_STRONG = "#D4D1C6"
GREEN = "#146C5A"
GREEN_2 = "#1C7E6A"
GREEN_SOFT = "#E2F0EA"
GREEN_TINT = "#F0F7F4"
BLUE = "#4D6BFE"
BLUE_INK = "#334CC4"
BLUE_SOFT = "#E9EDFF"
AMBER = "#B87A2A"
AMBER_SOFT = "#F7ECD9"
RED = "#B94A44"
RED_SOFT = "#F8E6E3"
VIOLET = "#6B5BD2"
VIOLET_SOFT = "#EEEBFC"

FONT_SANS = '"Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI Variable", "Segoe UI", sans-serif'
FONT_MONO = '"Cascadia Code", "JetBrains Mono", Consolas, monospace'

SUBJECT_COLORS = ["#146C5A", "#4D6BFE", "#B87A2A", "#6B5BD2", "#7A817C", "#339C84", "#B94A44"]


def stylesheet() -> str:
    return f"""
    * {{
        font-family: {FONT_SANS};
        font-size: 13px;
        color: {INK};
        outline: none;
    }}
    QMainWindow, QDialog, #AppRoot, #ContentArea {{ background: {BG}; }}
    QWidget#Sidebar {{ background: {SURFACE_2}; border-right: 1px solid {LINE}; }}
    QWidget#Topbar {{ background: {BG}; border-bottom: 1px solid {LINE}; }}
    QScrollArea {{ border: 0; background: transparent; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollArea#PageScroll > QWidget > QWidget {{ background: transparent; }}
    QLabel {{ background: transparent; }}
    QLabel#PageTitle {{ font-size: 25px; font-weight: 650; color: {INK}; }}
    QLabel#PageSub {{ font-size: 12px; color: {MUTED}; }}
    QLabel#H2 {{ font-size: 17px; font-weight: 650; }}
    QLabel#H3 {{ font-size: 14px; font-weight: 650; }}
    QLabel#Muted {{ color: {MUTED}; }}
    QLabel#Faint {{ color: {FAINT}; font-size: 11px; }}
    QLabel#Eyebrow {{ color: {FAINT}; font-size: 10px; font-weight: 650; letter-spacing: 1px; }}
    QLabel#Metric {{ font-family: {FONT_MONO}; font-size: 38px; font-weight: 650; }}
    QLabel#MetricSmall {{ font-family: {FONT_MONO}; font-size: 22px; font-weight: 650; }}
    QFrame#Card {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 16px; }}
    QFrame#Inset {{ background: {SURFACE_2}; border: 1px solid {LINE}; border-radius: 10px; }}
    QFrame#AiCard {{ background: {BLUE_SOFT}; border: 1px solid #D8DEFB; border-radius: 16px; }}
    QFrame#DarkCard {{ background: {INK}; border: 1px solid {INK}; border-radius: 16px; }}
    QFrame#Hr {{ background: {LINE}; max-height: 1px; border: 0; }}
    QPushButton {{
        border: 0; border-radius: 9px; padding: 0 14px; min-height: 36px;
        font-size: 12.5px; font-weight: 600; background: transparent; color: {INK_2};
    }}
    QPushButton:hover {{ background: {SURFACE_3}; }}
    QPushButton:pressed {{ background: {LINE}; }}
    QPushButton:disabled {{ color: {FAINT}; background: transparent; }}
    QPushButton#Primary {{ background: {GREEN}; color: white; }}
    QPushButton#Primary:hover {{ background: #0F5E4E; }}
    QPushButton#Primary:pressed {{ background: #0B5143; }}
    QPushButton#Secondary {{ background: {SURFACE}; border: 1px solid {LINE_STRONG}; }}
    QPushButton#Secondary:hover {{ background: {SURFACE_2}; }}
    QPushButton#Secondary:disabled {{ color: {FAINT}; background: {SURFACE_2}; border-color: {LINE}; }}
    QPushButton#Ghost {{ color: {MUTED}; }}
    QPushButton#Ghost:hover {{ background: rgba(28,36,33,.05); color: {INK}; }}
    QPushButton#Danger {{ background: {RED_SOFT}; color: {RED}; }}
    QPushButton#Danger:hover {{ background: #F3DAD6; }}
    QPushButton#DangerOutline {{ background: transparent; border: 1px solid #E7C5C1; color: {RED}; }}
    QPushButton#Link {{ color: {GREEN}; padding: 0; min-height: 24px; font-size: 11px; }}
    QPushButton#Link:hover {{ text-decoration: underline; background: transparent; }}
    QPushButton#Nav {{
        text-align: left; padding: 0 12px; border-radius: 10px; min-height: 39px;
        color: {MUTED}; font-weight: 500; font-size: 12.5px;
    }}
    QPushButton#Nav:hover {{ background: rgba(28,36,33,.045); color: {INK}; }}
    QPushButton#Nav:checked {{
        background: {SURFACE}; color: {INK}; font-weight: 650;
    }}
    QPushButton#Nav:checked:hover {{ background: {SURFACE}; }}
    QPushButton#Tiny {{ min-height: 28px; padding: 0 9px; font-size: 11px; border-radius: 7px; }}
    QPushButton#SegmentButton {{
        min-height: 30px; padding: 0 12px; border-radius: 7px; color: {MUTED}; font-size: 11px;
    }}
    QPushButton#SegmentButton:checked {{ background: {SURFACE}; color: {INK}; font-weight: 600; border: 1px solid {LINE}; }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background: {SURFACE}; border: 1px solid {LINE_STRONG}; border-radius: 9px;
        min-height: 36px; padding: 0 10px; selection-background-color: {GREEN_SOFT};
    }}
    QTextEdit, QPlainTextEdit {{ padding: 8px 10px; }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus,
    QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {GREEN}; }}
    QLineEdit:disabled, QComboBox:disabled {{ color: {FAINT}; background: {SURFACE_2}; }}
    QComboBox::drop-down {{ width: 26px; border: 0; }}
    QSpinBox, QDoubleSpinBox {{ padding-right: 10px; }}
    QSpinBox::up-button, QSpinBox::down-button,
    QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
        width: 0px; height: 0px; border: 0px; background: transparent;
    }}
    QSpinBox::up-arrow, QSpinBox::down-arrow,
    QDoubleSpinBox::up-arrow, QDoubleSpinBox::down-arrow {{ width: 0px; height: 0px; image: none; }}
    QComboBox QAbstractItemView {{
        background: {SURFACE}; border: 1px solid {LINE}; selection-background-color: {GREEN_SOFT};
        selection-color: {INK}; padding: 4px; outline: 0;
    }}
    QCheckBox {{ spacing: 8px; color: {INK_2}; }}
    QCheckBox::indicator {{
        width: 16px; height: 16px; border: 1px solid {LINE_STRONG}; border-radius: 4px; background: {SURFACE};
    }}
    QCheckBox::indicator:checked {{ background: {GREEN}; border-color: {GREEN}; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: #D7D5CC; border-radius: 4px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: #C4C2B8; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; border: 0; height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 8px; }}
    QScrollBar::handle:horizontal {{ background: #D7D5CC; border-radius: 4px; min-width: 30px; }}
    QToolTip {{
        background: {INK}; color: #F7F5EC; border: 0; padding: 6px 8px; border-radius: 6px; font-size: 11px;
    }}
    QMenu {{
        background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px; padding: 6px;
    }}
    QMenu::item {{ padding: 7px 22px 7px 10px; border-radius: 6px; font-size: 12px; }}
    QMenu::item:selected {{ background: {GREEN_SOFT}; color: {GREEN}; }}
    QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px 6px; }}
    QTabWidget::pane {{ border: 0; background: transparent; }}
    QTabBar::tab {{
        background: transparent; color: {MUTED}; padding: 7px 12px; border-radius: 7px; font-size: 11px;
    }}
    QTabBar::tab:selected {{ background: {SURFACE}; color: {INK}; border: 1px solid {LINE}; }}
    QSlider::groove:horizontal {{ height: 4px; background: {SURFACE_3}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {GREEN}; }}
    QProgressBar {{
        border: 0; background: {SURFACE_3}; border-radius: 3px; max-height: 6px; text-align: center;
    }}
    QProgressBar::chunk {{ background: {BLUE}; border-radius: 3px; }}
    QFrame#TableRow {{ border-bottom: 1px solid {LINE}; }}
    """
