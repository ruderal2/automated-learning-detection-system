from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ...db import add_days, day_of, now_ms
from ...utils import fmt_date_cn, fmt_duration, fmt_hm, fmt_time
from .. import theme
from ..widgets import (
    Card,
    Chip,
    ClickableFrame,
    EmptyState,
    SectionHeader,
    TimelineView,
    label,
    make_button,
)
from .base import PageBase


class TimelinePage(PageBase):
    title = "时间线"
    subtitle = "把一天的学习、打断与未知，放回真实的时间轴上"

    def __init__(self, ctx, main, parent=None):
        super().__init__(ctx, main, parent)
        self.day = day_of(now_ms())
        self.filter = "all"
        self._build()
        ctx.data_changed.connect(lambda day: self._refresh() if self.isVisible() and day == self.day else None)

    def _build(self):
        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(6)
        prev = make_button("", "Ghost", "chevron-left", height=30)
        prev.setFixedWidth(30)
        prev.clicked.connect(lambda: self._shift(-1))
        nxt = make_button("", "Ghost", "chevron-right", height=30)
        nxt.setFixedWidth(30)
        nxt.clicked.connect(lambda: self._shift(1))
        self.next_btn = nxt
        self.date_label = label("", "H2", size=22, weight=650)
        today_btn = make_button("今天", "Link")
        today_btn.clicked.connect(self._back_today)
        tl.addWidget(prev)
        tl.addWidget(self.date_label)
        tl.addWidget(nxt)
        tl.addWidget(today_btn)
        tl.addStretch(1)
        report = make_button("学习报告", "Secondary", "chart")
        report.clicked.connect(lambda: self.main.navigate("report", anchor_day=self.day))
        tl.addWidget(report)
        self.body.addWidget(top)

        stats = QHBoxLayout()
        stats.setSpacing(11)
        self.stat_study = self._stat("学习时长", "0m", theme.GREEN)
        self.stat_focus = self._stat("深度专注", "0m", theme.GREEN)
        self.stat_break = self._stat("打断", "0m", theme.RED)
        self.stat_screen = self._stat("在屏时长", "0m", theme.MUTED)
        for w in (self.stat_study, self.stat_focus, self.stat_break, self.stat_screen):
            stats.addWidget(w, 1)
        self.body.addLayout(stats)

        card = Card(20, 9)
        toolbar = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title_col.addWidget(label("一天的时间结构", "H3", size=16))
        title_col.addWidget(label("块越宽，持续时间越长；悬停查看，点击进入证据", "Faint", size=9.5))
        toolbar.addLayout(title_col)
        toolbar.addStretch(1)
        legend = QHBoxLayout()
        legend.setSpacing(11)
        for text, color in (("学习", theme.GREEN), ("工作", theme.BLUE), ("打断", "#C9736C"), ("未知", "#C9C8BE")):
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{color};font-size:8px;")
            legend.addWidget(dot)
            legend.addWidget(label(text, "Faint", size=9))
        toolbar.addLayout(legend)
        card.vbox.addLayout(toolbar)
        filters = QHBoxLayout()
        filters.setSpacing(4)
        self.filter_group = QButtonGroup(self)
        for key, text in (("all", "全部"), ("study", "学习"), ("distract", "打断"), ("unknown", "未知")):
            btn = make_button(text, "SegmentButton")
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.clicked.connect(lambda checked=False, k=key: self._set_filter(k))
            self.filter_group.addButton(btn)
            filters.addWidget(btn)
        filters.addStretch(1)
        self.event_count = label("", "Faint", size=9)
        filters.addWidget(self.event_count)
        card.vbox.addLayout(filters)
        self.timeline = TimelineView()
        self.timeline.segment_clicked.connect(self._open_segment)
        card.vbox.addWidget(self.timeline)
        self.body.addWidget(card)

        self.sessions_card = Card(20, 8)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("当天会话", "从片段合并出的连续学习"))
        head.addStretch(1)
        self.sessions_meta = label("", "Faint", size=9)
        head.addWidget(self.sessions_meta)
        self.sessions_card.vbox.addLayout(head)
        self.sessions_box = QVBoxLayout()
        self.sessions_box.setSpacing(0)
        self.sessions_card.vbox.addLayout(self.sessions_box)
        self.body.addWidget(self.sessions_card)
        self.body.addStretch(1)

    def _stat(self, key: str, value: str, color: str) -> Card:
        card = Card(13, 2)
        card.setStyleSheet(
            f"QFrame#Card{{background:{theme.SURFACE};border:1px solid {theme.LINE};border-radius:13px;}}"
        )
        card.vbox.addWidget(label(key, "Faint", size=9.5))
        v = label(value, size=23, weight=700)
        v.setStyleSheet(f"font-family:{theme.FONT_MONO};font-size:23px;font-weight:700;color:{color};")
        card.vbox.addWidget(v)
        card._value = v
        return card

    def _set_value(self, card, text):
        card._value.setText(text)

    def refresh(self, **kwargs):
        self._refresh()

    def _refresh(self):
        today = day_of(now_ms())
        self.date_label.setText(fmt_date_cn(self.day) + (" · 今天" if self.day == today else ""))
        self.next_btn.setEnabled(self.day < today)
        view = self.ctx.db.day_view(self.day)
        self._set_value(self.stat_study, fmt_hm(view["study_sec"]))
        self._set_value(self.stat_focus, fmt_hm(view["focused_sec"]))
        self._set_value(self.stat_break, fmt_hm(view["distraction_sec"]))
        self._set_value(self.stat_screen, fmt_hm(view["screen_sec"]))
        segs = view["segments"]
        filtered = self._filter_segments(segs)
        self.timeline.set_segments(filtered)
        self.event_count.setText(f"{len(filtered)} 个片段")
        self._refresh_sessions(view["sessions"])

    def _filter_segments(self, segs):
        if self.filter == "all":
            return segs
        if self.filter == "study":
            return [s for s in segs if s.get("activity_type") == "study"]
        if self.filter == "distract":
            return [s for s in segs if s.get("activity_type") in {"entertainment", "social", "other"}]
        return [s for s in segs if s.get("activity_type") in {"unknown", "work"} or float(s.get("confidence") or 0) < 0.55]

    def _refresh_sessions(self, sessions):
        while self.sessions_box.count():
            item = self.sessions_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        studied = [s for s in sessions if int(s.get("study_sec") or 0) > 0]
        self.sessions_meta.setText(f"{len(studied)} 段有效学习")
        if not studied:
            empty = EmptyState("这一天没有学习会话", "会话需要至少 1 分钟的有效学习片段，并且间隔不超过 10 分钟。", icon_name="clock")
            self.sessions_box.addWidget(empty)
            return
        for s in studied:
            row = ClickableFrame()
            row.setObjectName("SessionRow")
            row.setMinimumHeight(48)
            row.setStyleSheet(
                f"QFrame#SessionRow{{border:0;border-top:1px solid {theme.LINE};background:transparent;}}"
                f"QFrame#SessionRow:hover{{background:{theme.SURFACE_2};border-radius:8px;}}"
            )
            lay = QHBoxLayout(row)
            lay.setContentsMargins(4, 9, 4, 9)
            lay.setSpacing(12)
            t = label(f"{fmt_time(s.get('started_at'))}\n{fmt_time(s.get('ended_at'))}", "Faint", size=9)
            t.setFixedWidth(44)
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(t)
            dot_color = theme.GREEN if int(s.get("focus_score") or 0) >= 70 else theme.AMBER
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{dot_color};font-size:8px;")
            lay.addWidget(dot)
            mid = QVBoxLayout()
            mid.setSpacing(1)
            mid.addWidget(label(s.get("title") or "未命名学习", size=11.5, weight=600))
            mid.addWidget(label(f"{s.get('summary') or '尚无 AI 复盘'}", "Faint", size=9))
            lay.addLayout(mid, 1)
            lay.addWidget(label(fmt_hm(s.get("study_sec", 0)), size=11, weight=650))
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(s.get("focus_score") or 0))
            bar.setTextVisible(False)
            bar.setFixedSize(54, 4)
            bar.setStyleSheet(
                f"QProgressBar{{background:{theme.SURFACE_3};border:0;border-radius:2px;}}"
                f"QProgressBar::chunk{{background:{theme.GREEN};border-radius:2px;}}"
            )
            lay.addWidget(bar)
            lay.addWidget(label(f"专注 {s.get('focus_score', 0)}", "Faint", size=9))
            row.clicked.connect(lambda sid=s["id"]: self.main.navigate("session", session_id=sid))
            self.sessions_box.addWidget(row)

    def _set_filter(self, key: str):
        self.filter = key
        self._refresh()

    def _shift(self, delta: int):
        self.day = add_days(self.day, delta)
        if self.day > day_of(now_ms()):
            self.day = day_of(now_ms())
        self._refresh()

    def _back_today(self):
        self.day = day_of(now_ms())
        self._refresh()

    def _open_segment(self, segment_id: str):
        row = self.ctx.db.query_one(
            "SELECT session_id FROM session_segments WHERE segment_id=? LIMIT 1", (segment_id,)
        )
        if row:
            self.main.navigate("session", session_id=row["session_id"])
        else:
            self.ctx.banner.emit("这个片段还没有形成会话；可稍后在数据页重试分析。", "info")
