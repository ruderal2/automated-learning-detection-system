from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QSlider, QLineEdit, QListWidget, QListWidgetItem
from ...services.learning import LABELS, revise, undo
import json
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
        ctx.data_changed.connect(
            lambda day: self._refresh() if self.isVisible() and day == self.day else None
        )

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
        for text, color in (
            ("学习", theme.GREEN),
            ("工作", theme.BLUE),
            ("打断", "#C9736C"),
            ("未知", "#C9C8BE"),
        ):
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{color};font-size:8px;")
            legend.addWidget(dot)
            legend.addWidget(label(text, "Faint", size=9))
        toolbar.addLayout(legend)
        card.vbox.addLayout(toolbar)
        filters = QHBoxLayout()
        filters.setSpacing(4)
        self.filter_group = QButtonGroup(self)
        for key, text in (
            ("all", "全部"),
            ("study", "学习"),
            ("work", "工作"),
            ("distract", "打断"),
            ("unknown", "未知"),
        ):
            btn = make_button(text, "SegmentButton")
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.clicked.connect(lambda checked=False, k=key: self._set_filter(k))
            self.filter_group.addButton(btn)
            filters.addWidget(btn)
        filters.addStretch(1)
        self.zoom = QComboBox()
        self.zoom.addItems(["全天", "00 – 06 时", "06 – 12 时", "12 – 18 时", "18 – 24 时"])
        self.zoom.currentIndexChanged.connect(lambda _: self._refresh())
        filters.addWidget(self.zoom)
        edit = make_button("批量修正", "Secondary")
        edit.clicked.connect(lambda: self._open_segment(""))
        filters.addWidget(edit)
        self.undo_btn = make_button("撤销", "Link")
        self.undo_btn.clicked.connect(self._undo)
        filters.addWidget(self.undo_btn)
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
        if kwargs.get("anchor_day"):
            self.day=kwargs["anchor_day"]
            self.filter="all"
            self.filter_group.buttons()[0].setChecked(True)
            self.zoom.setCurrentIndex(0)
            self.verticalScrollBar().setValue(0)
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
        segs = [
            dict(s, activity_type="unknown") if s["confidence"] < 0.55 else s
            for s in view["segments"]
            if not s["is_sensitive"]
        ]
        z = self.zoom.currentIndex()
        lo, hi = ((z - 1) * 6, z * 6) if z else (0, 24)
        self.timeline.hour_range = lo, hi
        filtered = [
            s
            for s in self._filter_segments(segs)
            if s["ended_at"] > view["start_ms"] + lo * 3600000
            and s["started_at"] < view["start_ms"] + hi * 3600000
        ]
        self.visible_segments = filtered
        self.undo_btn.setEnabled(
            bool(self.ctx.db.scalar("SELECT 1 FROM revisions WHERE day=? LIMIT 1", (self.day,)))
        )
        self.timeline.set_segments(filtered)
        self.event_count.setText(f"{len(filtered)} 个片段")
        self._refresh_sessions(view["sessions"])

    def _filter_segments(self, segs):
        if self.filter == "all":
            return segs
        if self.filter in ("study", "work"):
            return [s for s in segs if s.get("activity_type") == self.filter]
        if self.filter == "distract":
            return [s for s in segs if s.get("activity_type") in {"entertainment", "social", "other"}]
        return [
            s for s in segs if s.get("activity_type") == "unknown" or float(s.get("confidence") or 0) < 0.55
        ]

    def _refresh_sessions(self, sessions):
        while self.sessions_box.count():
            item = self.sessions_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        studied = [s for s in sessions if int(s.get("study_sec") or 0) > 0]
        self.sessions_meta.setText(f"{len(studied)} 段有效学习")
        if not studied:
            empty = EmptyState(
                "这一天没有学习会话",
                "会话需要至少 1 分钟的有效学习片段，并且间隔不超过 10 分钟。",
                icon_name="clock",
            )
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

    def _changed(self):
        self.ctx.sessions.rebuild_day(self.day)
        self.ctx.data_changed.emit(self.day)
        self._refresh()

    def _undo(self):
        if undo(self.ctx.db, self.day):
            self._changed()
            self.ctx.banner.emit("已恢复上一次修正前的片段。", "info")

    def _open_segment(self, segment_id):
        rows = self.visible_segments
        if not rows:
            self.ctx.banner.emit("当前范围没有可编辑的片段。", "info")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("片段详情与修正")
        dlg.setStyleSheet("QDialog{background:#F7F6F1} QListWidget{background:white;border:1px solid #DEDCD3;border-radius:9px;padding:6px} QListWidget::item{height:32px;padding-left:8px} QListWidget::item:selected{background:#E2F0EA;color:#146C5A} QListWidget::indicator{background:white;border:1px solid #A4ADA8;width:13px;height:13px;border-radius:3px} QListWidget::indicator:checked{background:#146C5A;border-color:#146C5A} QPushButton#Primary{background:#146C5A;color:white} QPushButton#Primary:disabled{background:#E3EAE5;color:#697770} QLineEdit,QComboBox,QPushButton#Secondary{background:white}")
        dlg.resize(690, 620)
        lay = QVBoxLayout(dlg)
        lay.addWidget(label("勾选要一起修正的片段，点击任意一行查看详情。", "Muted"))
        box = QListWidget()
        chosen = 0
        for i, s in enumerate(rows):
            desc = s["topic"] or s["window_title"] or s["app_name"]
            item = QListWidgetItem(
                f"{fmt_time(s['started_at'])} – {fmt_time(s['ended_at'])}   {LABELS[s['activity_type']]}    {desc[:55]}"
            )
            yes = segment_id == s["id"]
            if yes:
                chosen = i
            item.setCheckState(Qt.CheckState.Checked if yes else Qt.CheckState.Unchecked)
            box.addItem(item)
        lay.addWidget(box, 1)
        detail = label("", wrap=True)
        detail.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(detail)
        controls = QHBoxLayout()
        kind = QComboBox()
        for key, value in LABELS.items():
            kind.addItem(value, key)
        subject, topic = QLineEdit(), QLineEdit()
        subject.setPlaceholderText("学科（留空保留同类学科）")
        topic.setPlaceholderText("新主题（可选）")
        def mode_fields():
            study = kind.currentData()=="study"
            subject.setEnabled(study)
            subject.setPlaceholderText("学科（可选）" if study else "按分类自动设置")
            if not study:
                subject.clear()
        kind.currentIndexChanged.connect(lambda _:mode_fields())
        controls.addWidget(kind)
        controls.addWidget(subject)
        controls.addWidget(topic)
        lay.addLayout(controls)
        note = label("", "Muted", wrap=True)
        lay.addWidget(note)
        left, right = QSlider(Qt.Orientation.Horizontal), QSlider(Qt.Orientation.Horizontal)
        lay.addWidget(left)
        lay.addWidget(right)
        actions = QHBoxLayout()
        session = make_button("进入会话")
        apply = make_button("保存修正", "Primary")
        actions.addWidget(session)
        actions.addStretch()
        actions.addWidget(apply)
        lay.addLayout(actions)

        def selected():
            return [r for i, r in enumerate(rows) if box.item(i).checkState() == Qt.CheckState.Checked]

        def update_range():
            sel = selected()
            one = len(sel) == 1 and sel[0] == rows[box.currentRow()]
            for w in (left, right):
                w.setVisible(one)
            apply.setEnabled(bool(sel))
            if one:
                note.setText(
                    f"拖动裁剪有效区间（按比例估算，保留原始截图）    从第 {left.value()} 秒至第 {right.value()} 秒"
                )
            else:
                note.setText(f"已选 {len(sel)} 段。保存后对勾选项统一应用上方分类及主题，重新估算专注分。")

        def show(i):
            if i < 0:
                return
            s = rows[i]
            try:
                facts = " · ".join(json.loads(s["evidence_json"]))[:240]
            except (ValueError, TypeError):
                facts = ""
            detail.setText(
                f"{s['app_name']}    {s['window_title'][:65]}\n{s['summary'][:140]}\n专注 {s['focus_score']}   ·   {facts}"
            )
            sid = self.ctx.db.scalar("SELECT session_id FROM session_segments WHERE segment_id=?", (s["id"],))
            session.setProperty("sid", sid)
            session.setEnabled(bool(sid))
            if len(selected()) <= 1 and (not selected() or s in selected()):
                kind.setCurrentIndex(kind.findData(s["activity_type"]))
                subject.setText(s["subject_raw"] if s["activity_type"] == "study" else "")
                topic.setText(s["topic"] if s["activity_type"] == "study" else "")
            seconds = (s["ended_at"] - s["started_at"]) // 1000
            left.setRange(0, seconds)
            right.setRange(0, seconds)
            left.setValue(0)
            right.setValue(seconds)
            update_range()

        def save():
            sel = selected()
            span = None
            if (
                len(sel) == 1
                and sel[0] == rows[box.currentRow()]
                and (left.value() or right.value() != right.maximum())
            ):
                base = sel[0]["started_at"]
                span = base + left.value() * 1000, base + right.value() * 1000
            try:
                revise(
                    self.ctx.db,
                    [s["id"] for s in sel],
                    kind.currentData(),
                    subject.text(),
                    topic.text(),
                    span,
                )
            except ValueError as exc:
                note.setText(str(exc))
                return
            dlg.accept()
            self._changed()
            self.ctx.banner.emit("已保存修正，可在时间线撤销。", "info")

        def open_session():
            dlg.reject()
            self.main.navigate("session", session_id=session.property("sid"))

        session.clicked.connect(open_session)
        apply.clicked.connect(save)
        box.currentRowChanged.connect(show)
        box.itemChanged.connect(lambda _: update_range())
        for w in (left, right):
            w.valueChanged.connect(lambda _: update_range())
        kind.currentIndexChanged.connect(lambda _: (subject.clear(), topic.clear()))
        box.setCurrentRow(chosen)
        dlg.exec()
        dlg.deleteLater()
