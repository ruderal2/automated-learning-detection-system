from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..widgets import label


class PageBase(QScrollArea):
    title = ""
    subtitle = ""

    def __init__(self, ctx, main, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.main = main
        self.setObjectName("PageScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer = QWidget()
        outer.setObjectName("PageOuter")
        outer_lay = QHBoxLayout(outer)
        outer_lay.setContentsMargins(0, 0, 0, 0)
        outer_lay.setSpacing(0)
        self.inner = QWidget()
        self.inner.setMaximumWidth(1280)
        self.inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.body = QVBoxLayout(self.inner)
        self.body.setContentsMargins(30, 22, 32, 36)
        self.body.setSpacing(16)
        outer_lay.addWidget(self.inner, 1)
        self.setWidget(outer)
        self._built = False

    def on_show(self, **kwargs):
        self.refresh(**kwargs)

    def refresh(self, **kwargs):
        pass


def page_heading(title: str, subtitle: str = "", actions: QWidget | None = None) -> QWidget:
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 2)
    lay.setSpacing(12)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "H2", size=23, weight=650))
    if subtitle:
        col.addWidget(label(subtitle, "Muted", size=11))
    lay.addLayout(col)
    lay.addStretch(1)
    if actions is not None:
        lay.addWidget(actions, 0, Qt.AlignmentFlag.AlignTop)
    return row


def action_row(*widgets) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    for item in widgets:
        if item is None:
            lay.addStretch(1)
        else:
            lay.addWidget(item)
    return w
