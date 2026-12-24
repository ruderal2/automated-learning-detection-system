from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QImageReader,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ..utils import fmt_bytes, fmt_clock, fmt_duration, fmt_time, fmt_relative
from . import icons, theme


def label(
    text: str = "",
    object_name: str | None = None,
    *,
    size: int | None = None,
    weight: int | None = None,
    color: str | None = None,
    wrap: bool = False,
) -> QLabel:
    lab = QLabel(text)
    if object_name:
        lab.setObjectName(object_name)
    lab.setWordWrap(wrap)
    styles = []
    if size is not None:
        styles.append(f"font-size:{size}px")
    if weight is not None:
        styles.append(f"font-weight:{weight}")
    if color is not None:
        styles.append(f"color:{color}")
    if styles:
        lab.setStyleSheet(";".join(styles))
    return lab


def make_button(
    text: str,
    kind: str = "Secondary",
    icon_name: str | None = None,
    *,
    icon_color: str | None = None,
    height: int | None = None,
    tooltip: str = "",
) -> QPushButton:
    btn = QPushButton(text)
    btn.setObjectName(kind)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        color = icon_color or ("#FFFFFF" if kind == "Primary" else theme.INK_2)
        btn.setIcon(icons.make_icon(icon_name, color, 16))
        btn.setIconSize(QSize(16, 16))
    if height:
        btn.setFixedHeight(height)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def hline() -> QFrame:
    line = QFrame()
    line.setObjectName("Hr")
    line.setFixedHeight(1)
    return line


class Card(QFrame):
    def __init__(self, padding: int = 20, spacing: int = 12, object_name: str = "Card",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.vbox = QVBoxLayout(self)
        self.vbox.setContentsMargins(padding, padding, padding, padding)
        self.vbox.setSpacing(spacing)

    def add(self, widget: QWidget, stretch: int = 0):
        self.vbox.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout):
        self.vbox.addLayout(layout)
        return layout


class ClickableFrame(QFrame):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class IconWidget(QWidget):
    def __init__(self, name: str, color: str = theme.MUTED, size: int = 18, parent=None):
        super().__init__(parent)
        self.name = name
        self.color = color
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        p = QPainter(self)
        icons.draw_icon(p, self.name, QRectF(0, 0, self.width(), self.height()), self.color, 1.7)
        p.end()


class Avatar(QWidget):
    def __init__(self, text: str = "学", size: int = 32, parent=None):
        super().__init__(parent)
        self.text = text
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.GREEN_SOFT))
        p.drawEllipse(QRectF(0, 0, self.width(), self.height()))
        p.setPen(QColor(theme.GREEN))
        f = QFont("Microsoft YaHei UI", max(8, int(self._size / 3)))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text[:1])
        p.end()


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("Nav")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon_name = icon_name
        self.setIconSize(QSize(18, 18))
        self.setMinimumHeight(39)
        self.setStyleSheet("text-align:left;padding-left:12px;")
        self.toggled.connect(self._sync_icon)
        self._sync_icon(False)

    def _sync_icon(self, checked: bool):
        color = theme.GREEN if checked else theme.FAINT
        self.setIcon(icons.make_icon(self._icon_name, color, 18))


class Chip(QLabel):
    def __init__(self, text: str, kind: str = "plain", parent=None):
        super().__init__(text, parent)
        self.setObjectName("Chip")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(23)
        self._apply(kind)

    def _apply(self, kind: str):
        palette = {
            "green": (theme.GREEN_SOFT, theme.GREEN),
            "blue": (theme.BLUE_SOFT, theme.BLUE_INK),
            "amber": (theme.AMBER_SOFT, theme.AMBER),
            "red": (theme.RED_SOFT, theme.RED),
            "violet": (theme.VIOLET_SOFT, theme.VIOLET),
            "plain": ("transparent", theme.MUTED),
        }
        bg, fg = palette.get(kind, palette["plain"])
        border = f"border:1px solid {theme.LINE};" if kind == "plain" else "border:0;"
        self.setStyleSheet(
            f"background:{bg};color:{fg};{border}border-radius:11px;padding:0 8px;"
            "font-size:10px;font-weight:600;"
        )

    def set_kind(self, kind: str):
        self._apply(kind)


class ToggleSwitch(QAbstractButton):
    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(40, 23)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._offset = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(130)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float):
        self._offset = max(0.0, min(1.0, value))
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _animate(self, checked: bool):
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QColor(theme.GREEN if self.isChecked() else "#D8D7CE")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 1, self.width(), self.height() - 2), 11, 11)
        x = 3 + self._offset * (self.width() - 20)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, 4.5, 14, 14))
        p.end()


class CheckBox(QCheckBox):
    """Checkbox with an explicit white check mark.

    Qt's default indicator only painted a solid green square with the active
    palette; on a busy onboarding card that was easy to read as unchecked.
    """

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(text)
        self.setMinimumHeight(25)
        self.setStyleSheet(
            "QCheckBox { background: transparent; }"
            "QCheckBox::indicator { width: 0px; height: 0px; }"
        )
        self._hover = False

    def sizeHint(self):
        fm = QFontMetrics(self.font())
        return QSize(min(760, 28 + fm.horizontalAdvance(self.text())), max(25, fm.height() + 8))

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height()
        y = (h - 17) / 2
        box = QRectF(0, y, 17, 17)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.GREEN))
            p.drawRoundedRect(box, 4, 4)
            pen = QPen(QColor("#FFFFFF"), 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            path = QPainterPath()
            path.moveTo(4.2, y + 8.7)
            path.lineTo(7.2, y + 11.8)
            path.lineTo(12.9, y + 5.4)
            p.drawPath(path)
        else:
            p.setPen(QPen(QColor(theme.GREEN if self._hover else theme.LINE_STRONG), 1.3))
            p.setBrush(QColor(theme.SURFACE))
            p.drawRoundedRect(box, 4, 4)
        color = theme.INK if self.isEnabled() else theme.FAINT
        p.setPen(QColor(color))
        p.setFont(self.font())
        text_rect = QRectF(26, 0, max(0, self.width() - 26), h)
        text = self.text()
        fm = QFontMetrics(self.font())
        if fm.horizontalAdvance(text) > text_rect.width():
            text = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.GREEN), 1, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)
        p.end()


class Ring(QWidget):
    def __init__(self, value: int = 0, caption: str = "专注度", parent=None):
        super().__init__(parent)
        self._value = max(0, min(100, int(value)))
        self.caption = caption
        self.setFixedSize(132, 132)

    def set_value(self, value: int):
        self._value = max(0, min(100, int(value)))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(8, 8, self.width() - 16, self.height() - 16)
        pen = QPen(QColor("#E8E7DE"), 11)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)
        pen.setColor(QColor(theme.GREEN))
        p.setPen(pen)
        p.drawArc(rect, 90 * 16, -int(360 * 16 * self._value / 100))
        f = QFont("Cascadia Code", 26)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(theme.INK))
        p.drawText(QRectF(0, 42, self.width(), 36), Qt.AlignmentFlag.AlignCenter, str(self._value))
        f2 = QFont("Microsoft YaHei UI", 8)
        p.setFont(f2)
        p.setPen(QColor(theme.FAINT))
        p.drawText(QRectF(0, 78, self.width(), 20), Qt.AlignmentFlag.AlignCenter, self.caption)
        p.end()


class Donut(QWidget):
    def __init__(self, data: Sequence[dict[str, Any]] | None = None, center: str = "", sub: str = "", parent=None):
        super().__init__(parent)
        self.data = list(data or [])
        self.center = center
        self.sub = sub
        self.setFixedSize(122, 122)

    def set_data(self, data: Sequence[dict[str, Any]], center: str, sub: str = "总学习"):
        self.data = list(data)
        self.center = center
        self.sub = sub
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(12, 12, 98, 98)
        total = sum(max(0, int(d.get("sec", 0))) for d in self.data)
        if total <= 0:
            pen = QPen(QColor(theme.SURFACE_3), 20)
            p.setPen(pen)
            p.drawArc(rect, 0, 360 * 16)
        else:
            start = 90 * 16
            for d in self.data:
                span = int(360 * 16 * max(0, int(d.get("sec", 0))) / total)
                pen = QPen(QColor(d.get("color", theme.GREEN)), 20)
                p.setPen(pen)
                p.drawArc(rect, start, -max(1, span))
                start -= span
        f = QFont("Cascadia Code", 13)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(theme.INK))
        p.drawText(QRectF(0, 34, self.width(), 24), Qt.AlignmentFlag.AlignCenter, self.center)
        p.setFont(QFont("Microsoft YaHei UI", 8))
        p.setPen(QColor(theme.FAINT))
        p.drawText(QRectF(0, 60, self.width(), 16), Qt.AlignmentFlag.AlignCenter, self.sub)
        p.end()


class BarChart24(QWidget):
    def __init__(self, data: Sequence[int] | None = None, parent=None):
        super().__init__(parent)
        self.data = list(data or [0] * 24)
        self.setMinimumHeight(170)
        self.setMouseTracking(True)
        self._rects: list[tuple[QRectF, int]] = []

    def set_data(self, data: Sequence[int]):
        self.data = list(data) + [0] * max(0, 24 - len(data))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 8, 8, 12, 30
        chart_w = max(1, w - left - right)
        chart_h = max(1, h - top - bottom)
        max_val = max(1, max(self.data[6:24] or [1]))
        # Baseline only; no full grid box.
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.drawLine(QPointF(left, top + chart_h), QPointF(w - right, top + chart_h))
        now_hour = __import__("datetime").datetime.now().hour
        self._rects = []
        gap = 4
        bar_w = max(4, (chart_w - gap * 17) / 18)
        for idx, hour in enumerate(range(6, 24)):
            val = int(self.data[hour] if hour < len(self.data) else 0)
            x = left + idx * (bar_w + gap)
            bh = chart_h * (val / max_val) if max_val else 0
            rect = QRectF(x, top + chart_h - bh, bar_w, bh)
            color = QColor(theme.GREEN if hour == now_hour else "#B9D8CE")
            if val <= 0:
                color = QColor("#E8E7DE")
                bh = 2
                rect = QRectF(x, top + chart_h - 2, bar_w, 2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(QColor(theme.FAINT))
            p.setFont(QFont("Segoe UI", 7))
            if idx % 2 == 0:
                p.drawText(QRectF(x - 8, h - 19, bar_w + 16, 14), Qt.AlignmentFlag.AlignCenter, f"{hour:02d}")
            self._rects.append((rect, hour))
        p.end()

    def mouseMoveEvent(self, event):
        for rect, hour in self._rects:
            if rect.adjusted(-2, -6, 2, 6).contains(event.position()):
                val = int(self.data[hour] if hour < len(self.data) else 0)
                QToolTip.showText(event.globalPosition().toPoint(), f"{hour:02d}:00 · 学习 {fmt_duration(val)}", self)
                return
        QToolTip.hideText()


class WeekChart(QWidget):
    def __init__(self, data: Sequence[dict[str, Any]] | None = None, parent=None):
        super().__init__(parent)
        self.data = list(data or [])
        self.setMinimumHeight(180)
        self.setMouseTracking(True)
        self._rects = []

    def set_data(self, data: Sequence[dict[str, Any]]):
        self.data = list(data)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 6, 6, 10, 34
        chart_h = h - top - bottom
        max_val = max(1, max(int(d.get("study_sec", 0)) + int(d.get("distraction_sec", 0)) for d in self.data)) if self.data else 1
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.drawLine(QPointF(left, top + chart_h), QPointF(w - right, top + chart_h))
        if not self.data:
            p.end()
            return
        col_w = (w - left - right) / max(1, len(self.data))
        self._rects = []
        today = __import__("datetime").datetime.now().astimezone().date().isoformat()
        for i, d in enumerate(self.data):
            study = int(d.get("study_sec", 0))
            distract = int(d.get("distraction_sec", 0))
            total_h = chart_h * (study + distract) / max_val if max_val else 0
            sh = chart_h * study / max_val if max_val else 0
            dh = chart_h * distract / max_val if max_val else 0
            x = left + i * col_w + col_w / 2 - 11
            base = top + chart_h
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#E2B5B0"))
            if dh > 0:
                p.drawRoundedRect(QRectF(x, base - total_h, 22, dh), 3, 3)
            p.setBrush(QColor(theme.GREEN if d.get("day") == today else "#7DB7A6"))
            if sh > 0:
                p.drawRoundedRect(QRectF(x, base - sh, 22, sh), 3, 3)
            p.setPen(QColor(theme.FAINT))
            p.setFont(QFont("Segoe UI", 8))
            label = "一二三四五六日"[i] if i < 7 else "?"
            p.drawText(QRectF(left + i * col_w, h - 22, col_w, 14), Qt.AlignmentFlag.AlignCenter, label)
            self._rects.append((QRectF(left + i * col_w, top, col_w, chart_h), d))
        p.end()

    def mouseMoveEvent(self, event):
        for rect, d in self._rects:
            if rect.contains(event.position()):
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    f"{d.get('day')} · 学习 {fmt_duration(d.get('study_sec', 0))} · 娱乐/社交 {fmt_duration(d.get('distraction_sec', 0))}",
                    self,
                )
                return
        QToolTip.hideText()


class TimelineView(QWidget):
    segment_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.segments: list[dict[str, Any]] = []
        self.setMinimumHeight(226)
        self.setMouseTracking(True)
        self._blocks: list[tuple[QRectF, dict]] = []
        self._lanes = [("学习", "study"), ("工作", "work"), ("打断", "distract"), ("未知", "unknown")]
        self._hover_seg = None

    def set_segments(self, segments: Sequence[dict[str, Any]]):
        self.segments = list(segments)
        self._hover_seg = None
        self.update()

    def _lane_for(self, seg: dict) -> int:
        activity = seg.get("activity_type", "unknown")
        if activity == "study":
            return 0
        if activity == "work":
            return 1
        if activity in {"entertainment", "social", "other"}:
            return 2
        return 3

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 64, 12, 30, 16
        lane_h = (h - top - bottom) / len(self._lanes)
        chart_w = max(1, w - left - right)
        start_hour, end_hour = getattr(self,"hour_range",(0,24))
        # Hour ruler.
        p.setFont(QFont("Segoe UI", 7))
        for hour in range(start_hour, end_hour + 1, 2 if end_hour-start_hour>12 else 1):
            x = left + chart_w * (hour - start_hour) / (end_hour - start_hour)
            p.setPen(QPen(QColor(theme.LINE), 1))
            p.drawLine(QPointF(x, top - 6), QPointF(x, h - bottom))
            p.setPen(QColor(theme.FAINT))
            p.drawText(QRectF(x - 16, 2, 32, 16), Qt.AlignmentFlag.AlignCenter, f"{hour:02d}:00" if hour < 24 else "24")
        # Lane labels + rows.
        for i, (name, _key) in enumerate(self._lanes):
            y = top + i * lane_h
            p.setPen(QColor(theme.MUTED))
            p.setFont(QFont("Microsoft YaHei UI", 8))
            p.drawText(QRectF(0, y, left - 8, lane_h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, name)
            if i:
                p.setPen(QPen(QColor(theme.LINE), 1))
                p.drawLine(QPointF(left, y), QPointF(w - right, y))
        self._blocks = []
        import datetime as dt

        for seg in self.segments:
            try:
                s = dt.datetime.fromtimestamp(int(seg["started_at"]) / 1000).astimezone()
                e = dt.datetime.fromtimestamp(int(seg["ended_at"]) / 1000).astimezone()
            except Exception:
                continue
            start_val = s.hour + s.minute / 60 + s.second / 3600
            end_val = e.hour + e.minute / 60 + e.second / 3600
            if e.date() > s.date():
                end_val = 24
            if end_val <= start_hour or start_val >= end_hour:
                continue
            start_val = max(start_hour, start_val)
            end_val = min(end_hour, max(start_val + 0.02, end_val))
            lane = self._lane_for(seg)
            y = top + lane * lane_h + lane_h * 0.18
            bh = lane_h * 0.64
            x = left + chart_w * (start_val - start_hour) / (end_hour - start_hour)
            bw = max(3, chart_w * (end_val - start_val) / (end_hour - start_hour))
            rect = QRectF(x, y, bw, bh)
            colors = {
                0: theme.GREEN, 1: "#4D6BFE", 2: "#C9736C", 3: "#C9C8BE",
            }
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(colors.get(lane, theme.FAINT)))
            if seg.get("status") in {"queued", "running"}:
                p.setBrush(QColor("#A9CDC1"))
            p.drawRoundedRect(rect, 4, 4)
            if bw > 48:
                p.setPen(QColor("white" if lane in {0, 2} else theme.INK_2))
                p.setFont(QFont("Microsoft YaHei UI", 7))
                text = seg.get("subject_raw") or seg.get("app_name") or ""
                p.drawText(rect.adjusted(6, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           truncate_text(str(text), 8))
            self._blocks.append((rect, seg))
        p.end()

    def mouseMoveEvent(self, event):
        for rect, seg in self._blocks:
            if rect.contains(event.position()):
                if seg is not self._hover_seg:
                    self._hover_seg = seg
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                    self.update()
                text = (
                    f"{fmt_time(seg.get('started_at'))}–{fmt_time(seg.get('ended_at'))}\n"
                    f"{seg.get('subject_raw') or seg.get('app_name') or '未分析'}\n"
                    f"{seg.get('topic') or ''} · {fmt_duration(seg.get('foreground_sec', 0))}"
                )
                QToolTip.showText(event.globalPosition().toPoint(), text, self)
                return
        self.setCursor(Qt.CursorShape.ArrowCursor)
        QToolTip.hideText()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            for rect, seg in self._blocks:
                if rect.contains(event.position()):
                    self.segment_clicked.emit(str(seg.get("id", "")))
                    return
        super().mouseReleaseEvent(event)


def truncate_text(text: str, length: int) -> str:
    return text if len(text) <= length else text[: length - 1] + "…"


class EmptyState(QWidget):
    def __init__(self, title: str, text: str, button_text: str = "", icon_name: str = "book", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 28, 20, 28)
        lay.setSpacing(7)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic = QLabel()
        ic.setPixmap(icons.make_icon(icon_name, theme.FAINT, 34).pixmap(34, 34))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(ic)
        lay.addWidget(label(title, "H3"), 0, Qt.AlignmentFlag.AlignCenter)
        desc = label(text, "Muted", size=10.5, wrap=True)
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setMaximumWidth(400)
        desc.setMinimumHeight(34)
        lay.addWidget(desc, 0, Qt.AlignmentFlag.AlignCenter)
        self.button = None
        if button_text:
            self.button = make_button(button_text, "Secondary", "arrow-right")
            lay.addWidget(self.button, 0, Qt.AlignmentFlag.AlignCenter)


class Banner(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setVisible(False)
        self.setObjectName("Banner")
        self._level = "warn"
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 8, 8)
        lay.setSpacing(8)
        self.icon = IconWidget("info", theme.AMBER, 16)
        self.text = label("", size=11, wrap=True)
        self.action = make_button("处理", "Tiny", None)
        self.action.setVisible(False)
        self.close_btn = make_button("", "Ghost", "close", height=26)
        self.close_btn.setFixedWidth(28)
        self.close_btn.clicked.connect(self.hide)
        lay.addWidget(self.icon)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.action)
        lay.addWidget(self.close_btn)
        self._apply()

    def _apply(self):
        if self._level == "error":
            bg, border, fg, icon = theme.RED_SOFT, "#E9C9C5", theme.RED, "warning"
        elif self._level == "info":
            bg, border, fg, icon = theme.BLUE_SOFT, "#D8DEFB", theme.BLUE_INK, "info"
        else:
            bg, border, fg, icon = theme.AMBER_SOFT, "#EAD6B4", "#7A531D", "warning"
        self.setStyleSheet(f"QFrame#Banner{{background:{bg};border:1px solid {border};border-radius:9px;}}")
        self.text.setStyleSheet(f"color:{fg};font-size:11px;")
        self.icon.color = fg
        self.icon.name = icon
        self.icon.update()

    def show_message(self, text: str, level: str = "warn", action_text: str = ""):
        self._level = level
        self._apply()
        self.text.setText(text)
        self.action.setVisible(bool(action_text))
        if action_text:
            self.action.setText(action_text)
        self.setVisible(True)


class SectionHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", action: QPushButton | None = None, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(title, "H3"))
        if subtitle:
            col.addWidget(label(subtitle, "Faint", size=10))
        lay.addLayout(col)
        lay.addStretch(1)
        if action:
            lay.addWidget(action)


class MetricTile(Card):
    def __init__(self, key: str, value: str = "—", sub: str = "", accent: str | None = None, parent=None):
        super().__init__(13, 4, parent=parent)
        self.setStyleSheet(f"QFrame#Card{{background:{theme.SURFACE};border:1px solid {theme.LINE};border-radius:14px;}}")
        top = QHBoxLayout()
        top.addWidget(label(key, "Faint", size=10))
        top.addStretch(1)
        self.chip = None
        if accent:
            self.chip = Chip(accent, "green" if accent.startswith("+") else "red")
            top.addWidget(self.chip)
        self.vbox.addLayout(top)
        self.value_label = label(value, "MetricSmall", size=22, weight=650)
        self.vbox.addWidget(self.value_label)
        self.sub_label = label(sub, "Faint", size=9)
        self.vbox.addWidget(self.sub_label)

    def set_value(self, value: str, sub: str = ""):
        self.value_label.setText(value)
        if sub:
            self.sub_label.setText(sub)


class KVRow(QWidget):
    def __init__(self, key: str, value: str = "—", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 5, 0, 5)
        lay.addWidget(label(key, "Faint", size=10))
        lay.addStretch(1)
        self.value = label(value, size=10, weight=600)
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight)
        lay.addWidget(self.value)

    def set_value(self, value: str):
        self.value.setText(value)


class RoundedImage(QWidget):
    def __init__(self, width: int = 320, height: int = 180, radius: int = 9, parent=None):
        super().__init__(parent)
        self.setFixedSize(width, height)
        self.radius = radius
        self._image = QImage()
        self._blur = False
        self._placeholder = "等待画面"
        self._overlay = ""

    def set_bytes(self, data: bytes):
        if not data:
            self.clear()
            return
        img = QImage()
        if img.loadFromData(data):
            self._image = img
            self.update()

    def set_path(self, path, *, width: int | None = None, height: int | None = None):
        if not path:
            self.clear()
            return
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        target = QSize(width or self.width() * 2, height or self.height() * 2)
        reader.setScaledSize(reader.size().scaled(target, Qt.AspectRatioMode.KeepAspectRatio)
                             if reader.size().isValid() else target)
        img = reader.read()
        if not img.isNull():
            self._image = img
            self.update()

    def clear(self):
        self._image = QImage()
        self.update()

    def set_blurred(self, blurred: bool):
        self._blur = blurred
        self.update()

    def set_overlay(self, text: str):
        self._overlay = text
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), self.radius, self.radius)
        p.setClipPath(path)
        p.fillPath(path, QColor("#1E2623"))
        if not self._image.isNull():
            scaled = self._image.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation)
            x = (scaled.width() - self.width()) // 2
            y = (scaled.height() - self.height()) // 2
            if self._blur:
                p.setOpacity(0.42)
            p.drawImage(QRectF(0, 0, self.width(), self.height()), scaled, QRectF(x, y, self.width(), self.height()))
            p.setOpacity(1.0)
        else:
            p.setPen(QColor("#7C8C84"))
            p.setFont(QFont("Microsoft YaHei UI", 10))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._placeholder)
        if self._overlay:
            p.fillRect(self.rect(), QColor(20, 28, 25, 130))
            p.setPen(QColor("#E7F1EC"))
            p.setFont(QFont("Microsoft YaHei UI", 10))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._overlay)
        p.end()


class SearchDialog(QDialog):
    def __init__(self, db, parent=None, initial=""):
        super().__init__(parent)
        from ..services.search import SOURCES
        self.db = db
        self.selected = None
        self.setWindowTitle("学迹 · 全局搜索")
        self.resize(620, 470)
        self.setStyleSheet(f"QDialog{{background:{theme.BG};}} QLineEdit,QComboBox{{background:white;selection-color:#174A38;selection-background-color:#DCEDE5;}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 14)
        lay.setSpacing(10)
        lay.addWidget(label("全局搜索", size=16, weight=650))
        top = QHBoxLayout()
        self.scope = QComboBox()
        self.scope.addItems(["全部", *SOURCES])
        self.scope.setMinimumWidth(96)
        top.addWidget(self.scope)
        self.input = QLineEdit()
        self.input.installEventFilter(self)
        self.input.setMaxLength(120)
        self.input.setPlaceholderText("输入关键词或日期，搜索会话、任务、笔记、手记")
        self.input.setClearButtonEnabled(True)
        self.input.setText(initial)
        top.addWidget(self.input, 1)
        lay.addLayout(top)
        self.list = QListWidget()
        self.list.setStyleSheet(
            f"QListWidget{{background:{theme.SURFACE};border:1px solid {theme.LINE};border-radius:10px;padding:4px;}}"
            "QListWidget::item{padding:10px;border-radius:7px;}"
            f"QListWidget::item:selected{{background:{theme.GREEN_SOFT};color:{theme.INK};}}"
        )
        self.list.itemActivated.connect(self._accept_item)
        lay.addWidget(self.list, 1)
        self.hint = label("", "Muted", size=10)
        lay.addWidget(self.hint)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._search)
        self.scope.currentIndexChanged.connect(self._search)
        self.input.textChanged.connect(self._queue)
        self.input.returnPressed.connect(self._accept_current)
        self._search()
        self.input.setFocus()

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if obj is self.input and event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            if self.timer.isActive():
                self._search()
            delta = 1 if event.key() == Qt.Key.Key_Down else -1
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + delta)))
            return True
        return super().eventFilter(obj, event)

    def _queue(self):
        self.list.clear()
        self.hint.setText("正在本机搜索…")
        self.timer.start(160)

    def _search(self):
        from ..services.search import find
        self.timer.stop()
        self.list.clear()
        hits = find(self.db, self.input.text(), self.scope.currentText())
        for hit in hits:
            item = QListWidgetItem(f"{hit['kind']}    {hit['title']}\n{hit['day']}    ·    {hit['detail']}")
            item.setData(Qt.ItemDataRole.UserRole, hit)
            self.list.addItem(item)
        limit = "每类最多 12 条" if not self.scope.currentIndex() else "最多 50 条"
        self.hint.setText(f"显示 {len(hits)} 条  ·  {limit}    Enter 打开  ·  Esc 关闭")
        if hits:
            self.list.setCurrentRow(0)
        else:
            self.list.addItem("没有匹配记录，试试其他关键词或切换分类。")

    def _accept_current(self):
        if self.timer.isActive():
            self._search()
        item = self.list.currentItem()
        if item:
            self._accept_item(item)

    def _accept_item(self, item):
        hit = item.data(Qt.ItemDataRole.UserRole)
        if hit:
            self.selected = hit
            self.accept()


class ConfirmDialog(QDialog):
    def __init__(self, parent, title: str, text: str, confirm_text: str = "确认",
                 require_text: str = "", danger: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedWidth(440)
        self.setStyleSheet(f"QDialog{{background:{theme.BG};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 16)
        lay.setSpacing(10)
        lay.addWidget(label(title, "H2", size=17))
        body = label(text, "Muted", size=11, wrap=True)
        lay.addWidget(body)
        self.input = None
        if require_text:
            lay.addWidget(label(f"请输入“{require_text}”以确认", "Faint", size=10))
            self.input = QLineEdit()
            lay.addWidget(self.input)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = make_button("取消", "Secondary")
        ok = make_button(confirm_text, "Danger" if danger else "Primary")
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        lay.addLayout(buttons)
        self._require_text = require_text
        self._ok = ok
        if require_text:
            self.input.textChanged.connect(lambda t: ok.setEnabled(t.strip() == require_text))
            ok.setEnabled(False)

    def _accept(self):
        if self._require_text and (self.input.text().strip() if self.input else "") != self._require_text:
            return
        self.accept()

    @staticmethod
    def ask(parent, title: str, text: str, confirm_text: str = "确认",
            require_text: str = "", danger: bool = False) -> bool:
        dlg = ConfirmDialog(parent, title, text, confirm_text, require_text, danger)
        return dlg.exec() == QDialog.DialogCode.Accepted


class UploadPreviewDialog(QDialog):
    def __init__(self, info: dict[str, Any], paths: Sequence[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("上传前确认")
        self.setFixedSize(620, 440)
        self.setStyleSheet(f"QDialog{{background:{theme.BG};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.setSpacing(10)
        lay.addWidget(label("这一段的 2 张关键帧将发送给 DeepSeek", "H2", size=16))
        lay.addWidget(label(
            "图片已裁剪到活动窗口、压缩并套用你的遮罩。画面仍可能包含学习内容中的个人信息，"
            "请确认后再上传。", "Muted", size=11, wrap=True,
        ))
        row = QHBoxLayout()
        row.setSpacing(10)
        from pathlib import Path

        for rel in list(paths)[:3]:
            path = Path(rel) if Path(rel).is_absolute() else Path(rel)
            img = RoundedImage(178, 110, 8)
            img.set_path(path, width=356, height=220)
            row.addWidget(img)
        lay.addLayout(row)
        meta = label(
            f"{info.get('title') or '活动窗口'} · 共 {fmt_bytes(info.get('bytes', 0))} · "
            "本地关键帧保留 30 天", "Faint", size=10,
        )
        lay.addWidget(meta)
        lay.addStretch(1)
        buttons = QHBoxLayout()
        reject = make_button("这段不上传", "Secondary")
        approve = make_button("允许上传", "Primary")
        reject.clicked.connect(self.reject)
        approve.clicked.connect(self.accept)
        buttons.addWidget(reject)
        buttons.addStretch(1)
        buttons.addWidget(approve)
        lay.addLayout(buttons)


class BusyLabel(QLabel):
    def __init__(self, text: str = "处理中…", parent=None):
        super().__init__(text, parent)
        self.setStyleSheet(f"color:{theme.MUTED};font-size:10px;")
        self._dots = 0
        self._timer = QTimer(self)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self._tick)

    def start(self):
        self._dots = 0
        self._timer.start()

    def stop(self):
        self._timer.stop()

    def _tick(self):
        self._dots = (self._dots + 1) % 4
        self.setText("处理中" + "·" * self._dots)
