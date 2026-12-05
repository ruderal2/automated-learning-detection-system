from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _pen(color: str, width: float) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def draw_icon(p: QPainter, name: str, r: QRectF, color: str = "#1C2421", width: float = 1.7) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(_pen(color, width))
    p.setBrush(Qt.BrushStyle.NoBrush)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    p.translate(x, y)
    p.scale(w / 24.0, h / 24.0)
    if name == "home":
        path = QPainterPath()
        path.moveTo(4, 10.5)
        path.lineTo(12, 3.6)
        path.lineTo(20, 10.5)
        path.lineTo(20, 20)
        path.lineTo(4, 20)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(9, 20), QPointF(9, 14))
        p.drawLine(QPointF(9, 14), QPointF(15, 14))
        p.drawLine(QPointF(15, 14), QPointF(15, 20))
    elif name == "activity":
        path = QPainterPath()
        path.moveTo(2.5, 13)
        path.lineTo(6.5, 13)
        path.lineTo(9, 5.5)
        path.lineTo(12.5, 19)
        path.lineTo(15.5, 10.5)
        path.lineTo(17.5, 13)
        path.lineTo(21.5, 13)
        p.drawPath(path)
    elif name == "clock":
        p.drawEllipse(QPointF(12, 12), 8.4, 8.4)
        p.drawLine(QPointF(12, 7), QPointF(12, 12))
        p.drawLine(QPointF(12, 12), QPointF(15.6, 14))
    elif name == "chart":
        p.drawLine(QPointF(4, 20), QPointF(20, 20))
        p.drawLine(QPointF(7, 20), QPointF(7, 13))
        p.drawLine(QPointF(12, 20), QPointF(12, 8))
        p.drawLine(QPointF(17, 20), QPointF(17, 5))
    elif name == "database":
        p.drawEllipse(QRectF(4.5, 4, 15, 4.5))
        p.drawLine(QPointF(4.5, 6.2), QPointF(4.5, 18))
        p.drawLine(QPointF(19.5, 6.2), QPointF(19.5, 18))
        p.drawArc(QRectF(4.5, 15.8, 15, 4.5), 180 * 16, 180 * 16)
        p.drawArc(QRectF(4.5, 10.8, 15, 4.5), 180 * 16, 180 * 16)
    elif name == "shield":
        path = QPainterPath()
        path.moveTo(12, 3)
        path.lineTo(19.5, 6)
        path.lineTo(19, 13)
        path.cubicTo(18.4, 17.3, 15.6, 19.7, 12, 21.2)
        path.cubicTo(8.4, 19.7, 5.6, 17.3, 5, 13)
        path.lineTo(4.5, 6)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(8.8, 12.2), QPointF(11.2, 14.6))
        p.drawLine(QPointF(11.2, 14.6), QPointF(15.6, 9.6))
    elif name == "settings":
        for yy, xx in ((7, 14), (12, 8), (17, 16)):
            p.drawLine(QPointF(3.5, yy), QPointF(20.5, yy))
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(xx, yy), 2.0, 2.0)
            p.setBrush(Qt.BrushStyle.NoBrush)
    elif name == "search":
        p.drawEllipse(QPointF(10.5, 10.5), 6.4, 6.4)
        p.drawLine(QPointF(15.3, 15.3), QPointF(21, 21))
    elif name == "play":
        p.setBrush(QColor(color))
        path = QPainterPath()
        path.moveTo(8, 5)
        path.lineTo(19, 12)
        path.lineTo(8, 19)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "pause":
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(7, 5, 3.4, 14), 1.2, 1.2)
        p.drawRoundedRect(QRectF(13.6, 5, 3.4, 14), 1.2, 1.2)
    elif name == "record":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(12, 12), 6.2, 6.2)
    elif name == "stop":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(6.5, 6.5, 11, 11), 2.0, 2.0)
    elif name == "eye":
        path = QPainterPath()
        path.moveTo(2.5, 12)
        path.cubicTo(6, 6.4, 9.5, 4.6, 12, 4.6)
        path.cubicTo(14.5, 4.6, 18, 6.4, 21.5, 12)
        path.cubicTo(18, 17.6, 14.5, 19.4, 12, 19.4)
        path.cubicTo(9.5, 19.4, 6, 17.6, 2.5, 12)
        p.drawPath(path)
        p.drawEllipse(QPointF(12, 12), 3.1, 3.1)
    elif name == "eye-off":
        path = QPainterPath()
        path.moveTo(3, 12)
        path.cubicTo(6.5, 6.6, 9.6, 5, 12, 5)
        path.cubicTo(14.4, 5, 17.5, 6.6, 21, 12)
        path.cubicTo(18.8, 15.2, 16.5, 17.2, 14, 18.2)
        p.drawPath(path)
        p.drawLine(QPointF(4, 4), QPointF(20, 20))
    elif name == "spark":
        path = QPainterPath()
        path.moveTo(12, 2.6)
        path.cubicTo(12.8, 8.2, 15.8, 11.2, 21.4, 12)
        path.cubicTo(15.8, 12.8, 12.8, 15.8, 12, 21.4)
        path.cubicTo(11.2, 15.8, 8.2, 12.8, 2.6, 12)
        path.cubicTo(8.2, 11.2, 11.2, 8.2, 12, 2.6)
        p.drawPath(path)
    elif name == "arrow-right":
        p.drawLine(QPointF(4, 12), QPointF(20, 12))
        p.drawLine(QPointF(14, 6), QPointF(20, 12))
        p.drawLine(QPointF(14, 18), QPointF(20, 12))
    elif name == "arrow-left":
        p.drawLine(QPointF(4, 12), QPointF(20, 12))
        p.drawLine(QPointF(10, 6), QPointF(4, 12))
        p.drawLine(QPointF(10, 18), QPointF(4, 12))
    elif name == "chevron-left":
        p.drawLine(QPointF(14.5, 5), QPointF(7.5, 12))
        p.drawLine(QPointF(7.5, 12), QPointF(14.5, 19))
    elif name == "chevron-right":
        p.drawLine(QPointF(9.5, 5), QPointF(16.5, 12))
        p.drawLine(QPointF(16.5, 12), QPointF(9.5, 19))
    elif name == "download":
        p.drawLine(QPointF(12, 3), QPointF(12, 15))
        p.drawLine(QPointF(7, 10), QPointF(12, 15))
        p.drawLine(QPointF(17, 10), QPointF(12, 15))
        p.drawLine(QPointF(4, 20), QPointF(20, 20))
    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3, 7)
        path.lineTo(3, 19)
        path.lineTo(21, 19)
        path.lineTo(21, 8.5)
        path.lineTo(11.5, 8.5)
        path.lineTo(9.5, 6)
        path.lineTo(3, 6)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "trash":
        p.drawLine(QPointF(4, 6.5), QPointF(20, 6.5))
        p.drawLine(QPointF(9, 6.5), QPointF(9, 3.5))
        p.drawLine(QPointF(9, 3.5), QPointF(15, 3.5))
        p.drawLine(QPointF(15, 3.5), QPointF(15, 6.5))
        path = QPainterPath()
        path.moveTo(6, 6.5)
        path.lineTo(7.2, 20.5)
        path.lineTo(16.8, 20.5)
        path.lineTo(18, 6.5)
        p.drawPath(path)
        p.drawLine(QPointF(10, 10), QPointF(10, 17))
        p.drawLine(QPointF(14, 10), QPointF(14, 17))
    elif name == "check":
        p.drawLine(QPointF(4.5, 12.5), QPointF(9.5, 17.5))
        p.drawLine(QPointF(9.5, 17.5), QPointF(19.5, 6.5))
    elif name == "plus":
        p.drawLine(QPointF(12, 4), QPointF(12, 20))
        p.drawLine(QPointF(4, 12), QPointF(20, 12))
    elif name == "close":
        p.drawLine(QPointF(5, 5), QPointF(19, 19))
        p.drawLine(QPointF(19, 5), QPointF(5, 19))
    elif name == "refresh":
        p.drawArc(QRectF(4, 4, 16, 16), 35 * 16, 285 * 16)
        p.drawLine(QPointF(18.5, 3.5), QPointF(20, 9))
        p.drawLine(QPointF(20, 9), QPointF(14.5, 8))
    elif name == "external":
        p.drawLine(QPointF(13, 4), QPointF(20, 4))
        p.drawLine(QPointF(20, 4), QPointF(20, 11))
        p.drawLine(QPointF(20, 4), QPointF(10, 14))
        path = QPainterPath()
        path.moveTo(18, 14)
        path.lineTo(18, 20)
        path.lineTo(4, 20)
        path.lineTo(4, 6)
        path.lineTo(10, 6)
        p.drawPath(path)
    elif name == "lock":
        p.drawRoundedRect(QRectF(4.5, 10, 15, 11), 2.5, 2.5)
        path = QPainterPath()
        path.moveTo(7.5, 10)
        path.lineTo(7.5, 7.5)
        path.cubicTo(7.5, 3.5, 16.5, 3.5, 16.5, 7.5)
        path.lineTo(16.5, 10)
        p.drawPath(path)
        p.drawLine(QPointF(12, 14), QPointF(12, 17))
    elif name == "memory":
        p.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
        p.drawRoundedRect(QRectF(9, 9, 6, 6), 1, 1)
        for i in (8, 12, 16):
            p.drawLine(QPointF(i, 2), QPointF(i, 5))
            p.drawLine(QPointF(i, 19), QPointF(i, 22))
            p.drawLine(QPointF(2, i), QPointF(5, i))
            p.drawLine(QPointF(19, i), QPointF(22, i))
    elif name == "calendar":
        p.drawRoundedRect(QRectF(3.5, 5, 17, 16), 2.5, 2.5)
        p.drawLine(QPointF(3.5, 10), QPointF(20.5, 10))
        p.drawLine(QPointF(8, 3), QPointF(8, 7))
        p.drawLine(QPointF(16, 3), QPointF(16, 7))
        p.drawPoint(QPointF(8, 14))
        p.drawPoint(QPointF(12, 14))
        p.drawPoint(QPointF(16, 14))
    elif name == "info":
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        p.drawLine(QPointF(12, 10.5), QPointF(12, 17))
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12, 7.3), 1.0, 1.0)
    elif name == "warning":
        path = QPainterPath()
        path.moveTo(12, 3.5)
        path.lineTo(21.5, 20.5)
        path.lineTo(2.5, 20.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(12, 9), QPointF(12, 14.5))
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12, 17.7), 1.0, 1.0)
    elif name == "user":
        p.drawEllipse(QPointF(12, 8.5), 4.0, 4.0)
        path = QPainterPath()
        path.moveTo(4.5, 21)
        path.cubicTo(5.3, 15.6, 8.5, 14.2, 12, 14.2)
        path.cubicTo(15.5, 14.2, 18.7, 15.6, 19.5, 21)
        p.drawPath(path)
    elif name == "book":
        path = QPainterPath()
        path.moveTo(3.5, 5.5)
        path.cubicTo(7, 4.4, 9.6, 5.3, 12, 7)
        path.cubicTo(14.4, 5.3, 17, 4.4, 20.5, 5.5)
        path.lineTo(20.5, 18.5)
        path.cubicTo(17, 17.4, 14.4, 18.3, 12, 20)
        path.cubicTo(9.6, 18.3, 7, 17.4, 3.5, 18.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(12, 7), QPointF(12, 20))
    elif name == "more":
        p.setBrush(QColor(color))
        for xx in (6, 12, 18):
            p.drawEllipse(QPointF(xx, 12), 1.2, 1.2)
    else:
        p.drawEllipse(QPointF(12, 12), 8, 8)
    p.restore()


def make_icon(name: str, color: str = "#303A35", size: int = 18) -> QIcon:
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    draw_icon(p, name, QRectF(2 * scale, 2 * scale, (size - 4) * scale, (size - 4) * scale), color)
    p.end()
    pm.setDevicePixelRatio(scale)
    return QIcon(pm)


def make_app_pixmap(size: int = 64, dark: bool = True) -> QPixmap:
    from PySide6.QtGui import QBrush

    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    bg = QColor("#1C2421" if dark else "#F3F2ED")
    fg = QColor("#F7F5EC" if dark else "#12332A")
    p.setBrush(QBrush(bg))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), size * 0.27, size * 0.27)
    p.setPen(_pen(fg.name(), max(1.4, size / 15)))
    m = size * 0.23
    draw_icon(p, "book", QRectF(m, m * 1.1, size - 2 * m, size - 2 * m * 1.1), fg.name(), max(1.2, size / 17))
    p.end()
    return pm


def app_icon() -> QIcon:
    from ..paths import application_dir

    asset = application_dir() / "assets" / "studytrace.ico"
    if asset.exists():
        icon = QIcon(str(asset))
        if not icon.isNull():
            return icon
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(make_app_pixmap(s))
    return icon


def draw_star(p: QPainter, rect: QRectF, color: str) -> None:
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    cx, cy = rect.center().x(), rect.center().y()
    r = rect.width() / 2
    path = QPainterPath()
    for i in range(8):
        angle = -math.pi / 2 + i * math.pi / 4
        radius = r if i % 2 == 0 else r * 0.38
        pt = QPointF(cx + math.cos(angle) * radius, cy + math.sin(angle) * radius)
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    p.drawPath(path)
    p.restore()
