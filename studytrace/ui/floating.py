from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme
from ..db import now_ms
from ..utils import fmt_clock, truncate
from . import icons
from .widgets import IconWidget, label


class FloatingWidget(QWidget):
    open_requested = Signal()
    pause_requested = Signal()
    resume_requested = Signal()
    closed = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(None)
        self.ctx = ctx
        self.expanded = False
        self._drag_pos: QPoint | None = None
        self._session = None
        self._last_session_refresh = 0.0
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(360, 64)
        self._build()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        ctx.monitor_changed.connect(lambda _: self._refresh())
        ctx.data_changed.connect(lambda _: self._refresh())
        self._restore_position()
        self._refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 9, 12, 9)
        root.setSpacing(4)
        self.top = QHBoxLayout()
        self.top.setSpacing(7)
        self.dot = QWidget()
        self.dot.setFixedSize(8, 8)
        self.dot.setStyleSheet(f"background:{theme.GREEN};border-radius:4px;")
        self.top.addWidget(self.dot)
        self.title = label("等待进入学习", size=10.5, weight=650, color="#F2F0E8")
        self.top.addWidget(self.title, 1)
        self.timer = label("00:00", size=13, weight=650, color="#F6F3E9")
        self.timer.setStyleSheet(
            f"font-family:{theme.FONT_MONO};font-size:13px;font-weight:650;color:#F6F3E9;"
        )
        self.top.addWidget(self.timer)
        self.expand_btn = QPushButton()
        self.expand_btn.setFixedSize(22, 22)
        self.expand_btn.setIcon(icons.make_icon("chevron-left", "#B9C7C0", 14))
        self.expand_btn.setStyleSheet("background:transparent;border:0;")
        self.expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expand_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.expand_btn.clicked.connect(self.toggle_expand)
        self.top.addWidget(self.expand_btn)
        root.addLayout(self.top)

        self.bottom = QWidget()
        bl = QVBoxLayout(self.bottom)
        bl.setContentsMargins(15, 4, 0, 0)
        bl.setSpacing(4)
        self.topic = label("", size=10, color="#A9B8B0")
        bl.addWidget(self.topic)
        self.status = label("", size=9, color="#8A9C94")
        bl.addWidget(self.status)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.pause_btn = QPushButton("暂停 10 分钟")
        self.pause_btn.setFixedHeight(26)
        self.pause_btn.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,.10);border:1px solid rgba(255,255,255,.13);"
            "border-radius:7px;color:#F1EFE6;font-size:9px;padding:0 9px;}"
        )
        self.pause_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.pause_btn.clicked.connect(lambda: self.pause_requested.emit())
        self.open_btn = QPushButton("打开学迹")
        self.open_btn.setFixedHeight(26)
        self.open_btn.setStyleSheet(
            f"QPushButton{{background:{theme.GREEN};border:0;border-radius:7px;color:white;"
            "font-size:9px;padding:0 9px;font-weight:600;}"
        )
        self.open_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.open_btn.clicked.connect(lambda: self.open_requested.emit())
        row.addWidget(self.pause_btn)
        row.addWidget(self.open_btn)
        row.addStretch(1)
        bl.addLayout(row)
        root.addWidget(self.bottom)
        self.bottom.hide()

    def _refresh(self):
        state = self.ctx.capture.current_status()
        session = self.ctx.sessions.active_session()
        self._session = session
        if session:
            self.title.setText(truncate(session.get("title") or "学习中", 18))
            self.topic.setText(f"专注 {session.get('focus_score', 0)} · {fmt_clock(session.get('study_sec', 0))} 有效学习")
        else:
            self.title.setText("等待进入学习")
            self.topic.setText("开始学习后自动出现")
        if state.get("paused"):
            self.dot.setStyleSheet(f"background:{theme.MUTED};border-radius:4px;")
            self.status.setText("已暂停 · 屏幕不会被记录")
            self.pause_btn.setText("恢复监测")
            try:
                self.pause_btn.clicked.disconnect()
            except Exception:
                pass
            self.pause_btn.clicked.connect(lambda: self.resume_requested.emit())
        else:
            self.dot.setStyleSheet(f"background:{theme.GREEN};border-radius:4px;")
            self.status.setText(f"{state.get('label', '监测中')} · 本地保存")
            try:
                self.pause_btn.clicked.disconnect()
            except Exception:
                pass
            self.pause_btn.setText("暂停 10 分钟")
            self.pause_btn.clicked.connect(lambda: self.pause_requested.emit())
        if not self.expanded:
            self._tick()

    def _tick(self):
        if not self.isVisible():
            return
        now = now_ms()
        if now - self._last_session_refresh > 6000:
            self._last_session_refresh = now
            self._refresh()
        if self._session:
            start = int(self._session.get("started_at") or now)
            self.timer.setText(fmt_clock((now - start) / 1000))
        else:
            self.timer.setText("00:00")

    def toggle_expand(self):
        self.expanded = not self.expanded
        self.bottom.setVisible(self.expanded)
        self.setFixedSize(360, 214 if self.expanded else 64)
        self.expand_btn.setIcon(icons.make_icon("chevron-right" if self.expanded else "chevron-left", "#B9C7C0", 14))
        self._refresh()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0.5, 0.5, self.width() - 1, self.height() - 1, 16, 16)
        p.fillPath(path, QColor(18, 35, 29, 236))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawPath(path)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._drag_pos is not None:
            self._drag_pos = None
            self.ctx.db.set_setting("app.widget_x", self.x())
            self.ctx.db.set_setting("app.widget_y", self.y())

    def _restore_position(self):
        x = int(self.ctx.db.setting("app.widget_x", -1))
        y = int(self.ctx.db.setting("app.widget_y", -1))
        screen = self.screen().availableGeometry() if self.screen() else None
        if x < 0 or y < 0 or screen is None:
            if screen:
                self.move(screen.right() - 390, screen.top() + 90)
            return
        self.move(x, y)

    def closeEvent(self, event):
        self.closed.emit()
        event.ignore()
        self.hide()
