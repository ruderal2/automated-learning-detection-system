from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ...db import add_days, day_of, now_ms
from ...services.reports import local_daily_narrative
from ...utils import fmt_date_cn, fmt_duration, fmt_hm, fmt_time, truncate
from .. import icons, theme
from ..widgets import (
    BarChart24,
    Card,
    Chip,
    ClickableFrame,
    Donut,
    EmptyState,
    IconWidget,
    Ring,
    SectionHeader,
    label,
    make_button,
)
from .base import PageBase, action_row, page_heading


class SessionRow(ClickableFrame):
    def __init__(self, session: dict, segment_count: int, evidence_count: int, parent=None):
        super().__init__(parent)
        self.setObjectName("SessionRow")
        self.setMinimumHeight(52)
        self.setStyleSheet(
            f"QFrame#SessionRow{{background:transparent;border:0;border-top:1px solid {theme.LINE};}}"
            f"QFrame#SessionRow:hover{{background:{theme.SURFACE_2};border-radius:8px;}}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 9, 4, 9)
        lay.setSpacing(11)
        icon_box = QFrame()
        icon_box.setFixedSize(33, 33)
        icon_box.setStyleSheet(f"background:{theme.GREEN_SOFT};border-radius:9px;")
        il = QHBoxLayout(icon_box)
        il.setContentsMargins(8, 8, 8, 8)
        il.addWidget(IconWidget("book", theme.GREEN, 17))
        lay.addWidget(icon_box)
        mid = QVBoxLayout()
        mid.setSpacing(1)
        title = label(session.get("title") or "未命名学习", size=12, weight=650)
        mid.addWidget(title)
        meta = label(
            f"{fmt_time(session.get('started_at'))} – {fmt_time(session.get('ended_at'))} · "
            f"{segment_count} 段 · 置信度 {int(float(session.get('confidence') or 0) * 100)}%",
            "Faint", size=9.5,
        )
        mid.addWidget(meta)
        lay.addLayout(mid, 1)
        if session.get("status") == "active":
            lay.addWidget(Chip("进行中", "green"))
        time_col = QVBoxLayout()
        time_col.setSpacing(1)
        t = label(fmt_hm(session.get("study_sec", 0)), size=11, weight=600)
        t.setAlignment(Qt.AlignmentFlag.AlignRight)
        time_col.addWidget(t)
        time_col.addWidget(label(f"专注 {session.get('focus_score', 0)}", "Faint", size=9))
        lay.addLayout(time_col)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(session.get("focus_score", 0)))
        bar.setTextVisible(False)
        bar.setFixedSize(52, 4)
        bar.setStyleSheet(
            f"QProgressBar{{background:{theme.SURFACE_3};border:0;border-radius:2px;}}"
            f"QProgressBar::chunk{{background:{theme.GREEN};border-radius:2px;}}"
        )
        lay.addWidget(bar)
        evidence = label(f"{evidence_count} 个证据", "Faint", size=9)
        evidence.setFixedWidth(62)
        evidence.setAlignment(Qt.AlignmentFlag.AlignRight)
        lay.addWidget(evidence)


class DashboardPage(PageBase):
    title = "今日概览"
    subtitle = "今天，学得怎么样？"

    def __init__(self, ctx, main, parent=None):
        super().__init__(ctx, main, parent)
        self.day = day_of(now_ms())
        self._build()
        ctx.reports.narrative_ready.connect(self._on_narrative)
        ctx.data_changed.connect(self._on_data_changed)
        ctx.monitor_changed.connect(lambda _: self._refresh() if self.isVisible() else None)

    def _build(self):
        # Date + actions
        date_bar = QWidget()
        dl = QHBoxLayout(date_bar)
        dl.setContentsMargins(0, 0, 0, 2)
        dl.setSpacing(6)
        self.prev_btn = make_button("", "Ghost", "chevron-left", height=30)
        self.prev_btn.setFixedWidth(30)
        self.prev_btn.clicked.connect(lambda: self._shift(-1))
        self.next_btn = make_button("", "Ghost", "chevron-right", height=30)
        self.next_btn.setFixedWidth(30)
        self.next_btn.clicked.connect(lambda: self._shift(1))
        self.date_label = label("", "H2", size=20, weight=650)
        self.today_btn = make_button("回到今天", "Link")
        self.today_btn.clicked.connect(self._back_today)
        dl.addWidget(self.prev_btn)
        dl.addWidget(self.date_label)
        dl.addWidget(self.next_btn)
        dl.addWidget(self.today_btn)
        dl.addStretch(1)
        self.report_btn = make_button("本周报告", "Secondary", "chart")
        self.report_btn.clicked.connect(self._open_report)
        self.recap_btn = make_button("每日总结", "Secondary", "spark")
        self.recap_btn.setToolTip("回顾一天的记录，按当天知识点进行自测")
        self.recap_btn.clicked.connect(self._open_recap)
        self.generate_btn = make_button("生成今日总结", "Primary", "spark", icon_color="#FFFFFF")
        self.generate_btn.clicked.connect(self._generate)
        dl.addWidget(self.recap_btn)
        dl.addWidget(self.report_btn)
        dl.addWidget(self.generate_btn)
        self.body.addWidget(date_bar)

        self.task_stat=label("",weight=650,color=theme.GREEN)
        self.task_detail=label("", "Muted")
        self.journal_btn = make_button("写手记", "Secondary")
        self.journal_btn.clicked.connect(self.open_journal)
        self.task_detail.setWordWrap(True)
        self.task_detail.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.task_detail.setTextFormat(Qt.TextFormat.PlainText)
        jump=make_button("查看计划","Link")
        jump.clicked.connect(lambda:self.main.navigate("plan",task_day=self.day))
        task_card=Card(14,3)
        task_card.vbox.addWidget(action_row(self.task_stat,self.task_detail,self.journal_btn,jump))
        self.body.addWidget(task_card)
        # Top grid
        top = QHBoxLayout()
        top.setSpacing(16)
        self.focus_card = self._build_focus_card()
        self.ai_card = self._build_ai_card()
        self.side_col = QVBoxLayout()
        self.side_col.setSpacing(10)
        self.screen_tile = self._metric_tile("在屏时长", "0m", "设备活跃时间")
        self.distract_tile = self._metric_tile("打断时长", "0m", "娱乐 / 社交")
        self.unknown_tile = self._metric_tile("待确认", "0m", "低置信度片段")
        for t in (self.screen_tile, self.distract_tile, self.unknown_tile):
            self.side_col.addWidget(t)
        top.addWidget(self.focus_card, 10)
        top.addWidget(self.ai_card, 16)
        side_wrap = QWidget()
        side_wrap.setLayout(self.side_col)
        side_wrap.setFixedWidth(248)
        top.addWidget(side_wrap, 0)
        self.body.addLayout(top)

        # Charts
        charts = QHBoxLayout()
        charts.setSpacing(16)
        rhythm = Card(18, 8)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("今日节奏", "每根柱 = 每小时有效学习"))
        head.addStretch(1)
        legend = QWidget()
        ll = QHBoxLayout(legend)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)
        for text, color in (("学习", theme.GREEN), ("当前小时", "#B9D8CE")):
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{color};font-size:8px;")
            ll.addWidget(dot)
            ll.addWidget(label(text, "Faint", size=9))
        head.addWidget(legend)
        rhythm.vbox.addLayout(head)
        self.hour_chart = BarChart24()
        rhythm.vbox.addWidget(self.hour_chart)
        charts.addWidget(rhythm, 15)

        subject = Card(18, 8)
        subject.vbox.addWidget(SectionHeader("学科分布", "按学习时长"))
        self.donut = Donut()
        self.subject_list = QVBoxLayout()
        self.subject_list.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self.donut, 0, Qt.AlignmentFlag.AlignVCenter)
        sl = QVBoxLayout()
        sl.setSpacing(4)
        sl.addLayout(self.subject_list)
        sl.addStretch(1)
        row.addLayout(sl, 1)
        subject.vbox.addLayout(row)
        charts.addWidget(subject, 10)
        self.body.addLayout(charts)

        # Sessions
        self.sessions_card = Card(20, 8)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("最近学习", "按结束时间排序，点击查看证据"))
        head.addStretch(1)
        all_btn = make_button("全部时间线", "Link", "arrow-right")
        all_btn.clicked.connect(lambda: main_nav(self, "timeline"))
        head.addWidget(all_btn)
        self.sessions_card.vbox.addLayout(head)
        self.sessions_box = QVBoxLayout()
        self.sessions_box.setSpacing(0)
        self.sessions_card.vbox.addLayout(self.sessions_box)
        self.body.addWidget(self.sessions_card)
        self.body.addStretch(1)

    def _build_focus_card(self) -> Card:
        card = Card(19, 8)
        top = QHBoxLayout()
        top.addWidget(label("今日学习", "H3", size=15))
        top.addStretch(1)
        self.record_chip = Chip("等待记录", "plain")
        top.addWidget(self.record_chip)
        card.vbox.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(18)
        self.ring = Ring(0, "专注度")
        row.addWidget(self.ring)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.learning_big = label("0m", size=38, weight=700)
        self.learning_big.setStyleSheet(
            f"font-family:{theme.FONT_MONO};font-size:38px;font-weight:700;letter-spacing:-1px;"
        )
        col.addWidget(self.learning_big)
        self.learning_sub = label("今天还没有有效学习记录", "Muted", size=10)
        col.addWidget(self.learning_sub)
        stats = QGridLayout()
        stats.setSpacing(7)
        self.deep_box = self._mini_stat("深度专注", "0m")
        self.break_box = self._mini_stat("打断", "0m")
        stats.addWidget(self.deep_box, 0, 0)
        stats.addWidget(self.break_box, 0, 1)
        self.sessions_box_stat = self._mini_stat("会话", "0")
        self.screen_box_stat = self._mini_stat("在屏", "0m")
        stats.addWidget(self.sessions_box_stat, 1, 0)
        stats.addWidget(self.screen_box_stat, 1, 1)
        col.addLayout(stats)
        row.addLayout(col, 1)
        card.vbox.addLayout(row)
        foot = QHBoxLayout()
        foot.addWidget(label("时长由本地计算 · AI 只负责识别", "Faint", size=9))
        foot.addStretch(1)
        link = make_button("查看构成", "Link")
        link.clicked.connect(lambda: main_nav(self, "timeline"))
        foot.addWidget(link)
        card.vbox.addLayout(foot)
        return card

    def _mini_stat(self, key: str, value: str) -> QFrame:
        box = QFrame()
        box.setObjectName("Inset")
        box.setMinimumHeight(43)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(9, 6, 9, 6)
        lay.setSpacing(0)
        k = label(key, "Faint", size=9)
        v = label(value, size=13.5, weight=650)
        v.setProperty("role", "value")
        lay.addWidget(k)
        lay.addWidget(v)
        box._value = v
        return box

    def _build_ai_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("AiCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(8)
        top = QHBoxLayout()
        star = QFrame()
        star.setFixedSize(20, 20)
        star.setStyleSheet(f"background:{theme.BLUE};border-radius:6px;")
        sl = QHBoxLayout(star)
        sl.setContentsMargins(5, 5, 5, 5)
        sl.addWidget(IconWidget("spark", "#FFFFFF", 10))
        top.addWidget(star)
        self.ai_title = label("今日总结", size=10, weight=700, color=theme.BLUE_INK)
        top.addWidget(self.ai_title)
        top.addStretch(1)
        from ...services.prompts import PROMPT_VERSION
        self.ai_version = Chip(PROMPT_VERSION.replace("segment-", ""), "blue")
        top.addWidget(self.ai_version)
        lay.addLayout(top)
        self.ai_quote = label("", size=14, weight=500, color="#25305E", wrap=True)
        self.ai_quote.setMinimumHeight(48)
        lay.addWidget(self.ai_quote)
        self.ai_points = QVBoxLayout()
        self.ai_points.setSpacing(5)
        lay.addLayout(self.ai_points)
        lay.addStretch(1)
        foot = QHBoxLayout()
        self.ai_meta = label("尚未生成", "Faint", size=9)
        foot.addWidget(self.ai_meta)
        foot.addStretch(1)
        self.evidence_btn = make_button("查看依据", "Link")
        self.evidence_btn.clicked.connect(lambda: main_nav(self, "timeline"))
        foot.addWidget(self.evidence_btn)
        lay.addLayout(foot)
        return card

    def _metric_tile(self, key: str, value: str, sub: str) -> Card:
        card = Card(13, 3)
        card.setStyleSheet(f"QFrame#Card{{background:{theme.SURFACE};border:1px solid {theme.LINE};border-radius:14px;}}")
        top = QHBoxLayout()
        top.addWidget(label(key, "Faint", size=10))
        top.addStretch(1)
        card._chip = Chip("", "green")
        card._chip.hide()
        top.addWidget(card._chip)
        card.vbox.addLayout(top)
        card._value = label(value, "MetricSmall", size=22, weight=700)
        card.vbox.addWidget(card._value)
        card._sub = label(sub, "Faint", size=9)
        card.vbox.addWidget(card._sub)
        return card

    def open_journal(self):
        from ..journal import JournalDialog
        dlg = JournalDialog(self.ctx.db, self.day, self)
        if dlg.exec():
            self.ctx.banner.emit(dlg.message, "info")
            self._refresh()
        dlg.deleteLater()

    def refresh(self, **kwargs):
        if kwargs.get("anchor_day"):
            self.day = kwargs["anchor_day"]
        self._refresh()
        if kwargs.get("open_journal"):
            QTimer.singleShot(0, self.open_journal)

    def _refresh(self):
        today = day_of(now_ms())
        is_today = self.day == today
        self.date_label.setText(fmt_date_cn(self.day) + (" · 今天" if is_today else ""))
        self.next_btn.setEnabled(self.day < today)
        self.today_btn.setVisible(not is_today)
        view = self.ctx.db.day_view(self.day)
        from ..planner import tasks,task_text
        stat,detail=task_text(tasks(self.ctx.db,self.day))
        written = self.ctx.db.scalar("SELECT 1 FROM journal WHERE day=?", (self.day,))
        self.journal_btn.setText("查看手记" if written else "写手记")
        self.task_stat.setText(stat)
        self.task_detail.setText(detail)
        study = int(view["study_sec"])
        monitor = self.ctx.capture.current_status()
        monitoring = bool(monitor.get("enabled") and not monitor.get("paused") and study == 0)
        self.record_chip.setText("监测中" if monitoring else ("已记录" if study or view["segments"] else "等待记录"))
        self.record_chip.set_kind("green" if monitoring or study or view["segments"] else "plain")
        self.learning_big.setText(fmt_hm(study)); self.learning_big.repaint()
        self.ring.set_value(int(view["avg_focus"]))
        if study:
            self.learning_sub.setText(f"深度专注 {fmt_hm(view['focused_sec'])} · 本日 {view['sessions_count']} 段会话")
        elif monitoring:
            self.learning_sub.setText("计时已开始；首个 5 分钟片段分析后计入学习时长")
        else:
            self.learning_sub.setText("今天还没有有效学习记录")
        self._set_stat(self.deep_box, fmt_hm(view["focused_sec"]))
        self._set_stat(self.break_box, fmt_hm(view["distraction_sec"]))
        self._set_stat(self.sessions_box_stat, str(view["sessions_count"]))
        self._set_stat(self.screen_box_stat, fmt_hm(view["screen_sec"]))
        self.screen_tile._value.setText(fmt_hm(view["screen_sec"]))
        self.distract_tile._value.setText(fmt_hm(view["distraction_sec"]))
        ent_sec = int(view.get("entertainment_sec", 0))
        social_sec = int(view.get("social_sec", 0))
        if ent_sec or social_sec:
            self.distract_tile._sub.setText(f"娱乐 {fmt_hm(ent_sec)} · 社交 {fmt_hm(social_sec)}")
        else:
            self.distract_tile._sub.setText("娱乐 / 社交")
        self.unknown_tile._value.setText(fmt_hm(view["unknown_sec"]))
        self._set_tile_chip(self.screen_tile, f"{view['sessions_count']} 段" if view["sessions_count"] else "", "green")
        self._set_tile_chip(self.distract_tile, "需关注" if view["distraction_sec"] > 1800 else "", "red")
        low = int(view["low_confidence"])
        self._set_tile_chip(self.unknown_tile, f"{low} 段" if low else "", "amber")

        self.hour_chart.set_data(view["by_hour"])
        subjects = self.ctx.sessions.subject_summary(self.day)
        self.donut.set_data(subjects, fmt_hm(study), "总学习" if study else "暂无")
        self._refresh_subjects(subjects)
        self._refresh_ai(view, study)
        self._refresh_sessions(view["sessions"])
        self.ai_card.show()

    def _set_stat(self, box: QFrame, value: str):
        box._value.setText(value)

    def _set_tile_chip(self, tile: Card, text: str, kind: str):
        chip = tile._chip
        if text:
            chip.setText(text)
            chip.set_kind(kind)
            chip.show()
        else:
            chip.hide()

    def _refresh_subjects(self, subjects):
        while self.subject_list.count():
            item = self.subject_list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not subjects:
            self.subject_list.addWidget(label("还没有学科数据", "Faint", size=10))
            return
        for s in subjects[:5]:
            row = QWidget()
            lay = QVBoxLayout(row)
            lay.setContentsMargins(0, 2, 0, 2)
            lay.setSpacing(4)
            top = QHBoxLayout()
            top.setSpacing(7)
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{s['color']};font-size:9px;")
            top.addWidget(dot)
            top.addWidget(label(s["name"], size=10.5, weight=600))
            top.addStretch(1)
            top.addWidget(label(fmt_hm(s["sec"]), "Muted", size=9.5))
            lay.addLayout(top)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(s["pct"] * 1000))
            bar.setTextVisible(False)
            bar.setFixedHeight(4)
            bar.setStyleSheet(
                f"QProgressBar{{background:{theme.SURFACE_3};border:0;border-radius:2px;}}"
                f"QProgressBar::chunk{{background:{s['color']};border-radius:2px;}}"
            )
            lay.addWidget(bar)
            self.subject_list.addWidget(row)

    def _refresh_ai(self, view, study: int):
        report = self.ctx.db.latest_report("daily", self.day)
        narrative = report["narrative"] if report else ""
        if not narrative:
            narrative = local_daily_narrative(self.day, {
                "study_sec": study,
                "avg_focus": view["avg_focus"],
                "sessions": view["sessions"],
                "subjects": view["subjects"],
                "distraction_sec": view["distraction_sec"],
            })
        if not view["segments"]:
            narrative = "今天还没有可总结的片段。开始学习后，这里会出现基于本地证据的回顾，而不是一句泛泛的鼓励。"
        self.ai_quote.setText(narrative)
        if report:
            model = report.get("model") or "local"
            self.ai_title.setText("DEEPSEEK 今日总结" if model != "local" else "今日总结")
            self.ai_meta.setText(
                f"{'DeepSeek 生成' if model != 'local' else '本地统计生成'} · "
                f"{dt.datetime.fromtimestamp(report['generated_at'] / 1000).strftime('%H:%M')}"
            )
            self.ai_version.setText("AI" if model != "local" else "LOCAL")
        else:
            self.ai_title.setText("今日总结")
            self.ai_meta.setText("基于本地统计 · 可生成 AI 总结")
            self.ai_version.setText("LOCAL")
        # Factual bullets: always derived from local numbers, never the model.
        while self.ai_points.count():
            item = self.ai_points.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        bullets = []
        if view["sessions"]:
            top = max(view["sessions"], key=lambda s: int(s.get("study_sec") or 0))
            bullets.append(f"最长会话 {fmt_duration(int(top.get('study_sec') or 0))}，专注度 {top.get('focus_score', 0)}。")
        if view["subjects"]:
            name, sec = view["subjects"][0]
            bullets.append(f"投入最多的是 {name}，共 {fmt_duration(sec)}。")
        if view["distraction_sec"]:
            bullets.append(f"娱乐/社交 {fmt_duration(view['distraction_sec'])}，可在下一段开始前收束窗口。")
        for i, text in enumerate(bullets[:3], 1):
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(7)
            num = QLabel(str(i))
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setFixedSize(16, 16)
            num.setStyleSheet(
                f"background:rgba(77,107,254,.12);color:{theme.BLUE_INK};border-radius:8px;"
                "font-size:8px;font-weight:700;"
            )
            lay.addWidget(num)
            lay.addWidget(label(text, size=10.5, color="#33406B", wrap=True), 1)
            self.ai_points.addWidget(row)
        self.ai_card.setVisible(True)

    def _refresh_sessions(self, sessions):
        while self.sessions_box.count():
            item = self.sessions_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not sessions:
            empty = EmptyState(
                "今天还没有学习记录",
                "开始学习后，学迹会自动按 5 分钟聚合，不需要手动计时。",
                "打开实时监测",
            )
            empty.button.clicked.connect(lambda: main_nav(self, "live"))
            self.sessions_box.addWidget(empty)
            return
        for s in sessions[:5]:
            sc = int(self.ctx.db.scalar("SELECT COUNT(*) FROM session_segments WHERE session_id=?", (s["id"],), 0))
            ev = int(self.ctx.db.scalar(
                "SELECT COUNT(DISTINCT sf.sample_id) FROM session_segments ss"
                " JOIN segment_frames sf ON sf.segment_id=ss.segment_id WHERE ss.session_id=?",
                (s["id"],), 0,
            ))
            row = SessionRow(s, sc, ev)
            row.clicked.connect(lambda sid=s["id"]: main_nav(self, "session", session_id=sid))
            self.sessions_box.addWidget(row)

    def _shift(self, delta: int):
        self.day = add_days(self.day, delta)
        today = day_of(now_ms())
        if self.day > today:
            self.day = today
        self._refresh()

    def _back_today(self):
        self.day = day_of(now_ms())
        self._refresh()

    def _open_report(self):
        main_nav(self, "report", anchor_day=self.day)

    def _open_recap(self):
        from ..recap import RecapDialog

        dlg = RecapDialog(self.ctx, self.day, self)
        dlg.exec()

    def _generate(self):
        view = self.ctx.db.day_view(self.day)
        if not view["segments"]:
            self.ctx.banner.emit("这一天还没有可总结的片段。", "warn")
            return
        if not self.ctx.db.setting("privacy.consent_upload", False):
            self.ctx.banner.emit("尚未同意上传关键帧，当前只生成本地统计总结。", "info")
        self.generate_btn.setEnabled(False)
        self.generate_btn.setText("生成中…")
        payload = self.ctx.reports.generate_daily(self.day, use_ai=True)
        self._refresh()
        if not payload.get("pending"):
            self.generate_btn.setEnabled(True)
            self.generate_btn.setText("生成今日总结")
        QTimer.singleShot(35_000, lambda: (self.generate_btn.setEnabled(True), self.generate_btn.setText("生成今日总结")))

    def _on_narrative(self, kind: str, period: str, _text: str):
        if kind == "daily" and period == self.day:
            self.generate_btn.setEnabled(True)
            self.generate_btn.setText("重新生成")
            self._refresh()

    def _on_data_changed(self, day: str):
        if day == self.day and self.isVisible():
            self._refresh()


def main_nav(page: PageBase, key: str, **kwargs):
    page.main.navigate(key, **kwargs)
