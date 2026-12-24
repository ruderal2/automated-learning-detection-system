from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ...db import add_days, day_of, now_ms, week_start
from ...services.reports import fmt_duration, local_weekly_insights
from ...utils import fmt_bytes, fmt_hm, fmt_week_range
from .. import theme
from ..widgets import (
    Card,
    Chip,
    EmptyState,
    IconWidget,
    SectionHeader,
    WeekChart,
    label,
    make_button,
)
from .base import PageBase, action_row
from ...services.comparison import columns, export_comparison
from ...services.portfolio import save


class ReportPage(PageBase):
    title = "学习报告"
    subtitle = "一周的结构、趋势与可执行建议；报告只读聚合数据"

    def __init__(self, ctx, main, parent=None):
        super().__init__(ctx, main, parent)
        self.anchor = day_of(now_ms())
        self._build()
        ctx.reports.narrative_ready.connect(self._on_narrative)
        ctx.data_changed.connect(lambda day: self._refresh() if self.isVisible() else None)

    def _build(self):
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        prev = make_button("", "Ghost", "chevron-left", height=30)
        prev.setFixedWidth(30)
        prev.clicked.connect(lambda: self._shift_week(-1))
        nxt = make_button("", "Ghost", "chevron-right", height=30)
        nxt.setFixedWidth(30)
        nxt.clicked.connect(lambda: self._shift_week(1))
        self.next_btn = nxt
        self.week_label = label("", "H2", size=22, weight=650)
        this_week = make_button("本周", "Link")
        this_week.clicked.connect(self._this_week)
        top.addWidget(prev)
        top.addWidget(self.week_label)
        top.addWidget(nxt)
        top.addWidget(this_week)
        top.addStretch(1)
        self.export_btn = make_button("导出", "Secondary", "download")
        menu = QMenu(self.export_btn)
        act_md = QAction("导出 Markdown", self)
        act_md.triggered.connect(lambda: self._export("md"))
        act_pdf = QAction("导出 PDF", self)
        act_pdf.triggered.connect(lambda: self._export("pdf"))
        menu.addAction(act_md)
        menu.addAction(act_pdf)
        self.export_btn.setMenu(menu)
        self.gen_btn = make_button("生成周报洞察", "Primary", "spark", icon_color="#FFFFFF")
        self.gen_btn.clicked.connect(self._generate)
        top.addWidget(self.export_btn)
        top.addWidget(self.gen_btn)
        self.body.addLayout(top)

        hero = QHBoxLayout()
        hero.setSpacing(16)
        left = Card(24, 8)
        left.setMinimumHeight(212)
        left.vbox.addWidget(label("本周学习", "Faint", size=10))
        self.total_big = label("0m", size=42, weight=700)
        self.total_big.setStyleSheet(
            f"font-family:{theme.FONT_MONO};font-size:42px;font-weight:700;letter-spacing:-1px;"
        )
        left.vbox.addWidget(self.total_big)
        self.compare = label("", "Muted", size=10)
        left.vbox.addWidget(self.compare)
        self.week_stats = QHBoxLayout()
        self.week_stats.setSpacing(10)
        self.focus_stat = self._mini("深度专注", "0m")
        self.days_stat = self._mini("有效学习日", "0 天")
        self.avg_stat = self._mini("日均", "0m")
        for w in (self.focus_stat, self.days_stat, self.avg_stat):
            self.week_stats.addWidget(w)
        left.vbox.addLayout(self.week_stats)
        left.vbox.addStretch(1)
        hero.addWidget(left, 13)

        ai = QFrame()
        ai.setObjectName("AiCard")
        ai.setMinimumHeight(212)
        al = QVBoxLayout(ai)
        al.setContentsMargins(21, 18, 21, 16)
        al.setSpacing(7)
        head = QHBoxLayout()
        star = QFrame()
        star.setFixedSize(20, 20)
        star.setStyleSheet(f"background:{theme.BLUE};border-radius:6px;")
        sl = QHBoxLayout(star)
        sl.setContentsMargins(5, 5, 5, 5)
        sl.addWidget(IconWidget("spark", "#FFFFFF", 10))
        head.addWidget(star)
        head.addWidget(label("一周洞察", size=10, weight=700, color=theme.BLUE_INK))
        head.addStretch(1)
        self.ai_badge = Chip("本地", "blue")
        head.addWidget(self.ai_badge)
        al.addLayout(head)
        self.narrative = label("", size=12.5, color="#25305E", wrap=True)
        self.narrative.setMinimumHeight(80)
        al.addWidget(self.narrative)
        al.addStretch(1)
        self.ai_meta = label("", "Faint", size=9)
        al.addWidget(self.ai_meta)
        hero.addWidget(ai, 15)
        self.body.addLayout(hero)
        card = Card(18, 8)
        export = make_button("导出对比 CSV", "Link")
        export.clicked.connect(self._export_comparison)
        self.period = label("", weight=650, size=13)
        card.vbox.addWidget(action_row(self.period, None, export))
        table = QGridLayout()
        table.setHorizontalSpacing(12)
        table.setVerticalSpacing(8)
        for i, heading in enumerate(["日期", "学习", "深度专注", "手动专注", "完成 / 计划", "答对 / 练习", "手记"]):
            table.addWidget(label(heading, "Faint", size=10), 0, i)
            table.setColumnStretch(i, 1)
        self.cells = []
        for j in range(2):
            row = []
            for i in range(7):
                cell = label("", color=theme.GREEN if not j else theme.MUTED, weight=600, size=10)
                row.append(cell)
                table.addWidget(cell, j + 1, i)
            self.cells.append(row)
        card.vbox.addLayout(table)
        self.tip = label("", "Muted", wrap=True)
        self.jump = make_button("查看计划", "Link")
        self.jump.clicked.connect(self._follow_up)
        card.vbox.addWidget(action_row(self.tip, self.jump))
        self.body.addWidget(card)

        grid = QHBoxLayout()
        grid.setSpacing(16)
        chart_card = Card(20, 8)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("七天节奏", "深绿为学习，浅红为娱乐/社交"))
        head.addStretch(1)
        self.week_total_meta = label("", "Faint", size=9)
        head.addWidget(self.week_total_meta)
        chart_card.vbox.addLayout(head)
        self.week_chart = WeekChart()
        chart_card.vbox.addWidget(self.week_chart)
        grid.addWidget(chart_card, 15)

        subject_card = Card(20, 8)
        subject_card.vbox.addWidget(SectionHeader("学科结构", "按本周学习时长"))
        self.subject_list = QVBoxLayout()
        self.subject_list.setSpacing(8)
        subject_card.vbox.addLayout(self.subject_list)
        grid.addWidget(subject_card, 10)
        self.body.addLayout(grid)

        lower = QHBoxLayout()
        lower.setSpacing(16)
        insight_card = Card(20, 8)
        insight_card.vbox.addWidget(SectionHeader("可执行洞察", "数字 + 可能原因 + 15 分钟动作"))
        self.insight_box = QVBoxLayout()
        self.insight_box.setSpacing(8)
        insight_card.vbox.addLayout(self.insight_box)
        insight_card.vbox.addStretch(1)
        lower.addWidget(insight_card, 15)

        highlights = Card(20, 8)
        highlights.vbox.addWidget(SectionHeader("高光会话", "按学习时长排序"))
        self.highlight_box = QVBoxLayout()
        self.highlight_box.setSpacing(0)
        highlights.vbox.addLayout(self.highlight_box)
        highlights.vbox.addStretch(1)
        lower.addWidget(highlights, 10)
        self.body.addLayout(lower)

        inter = Card(20, 8)
        inter.vbox.addWidget(SectionHeader("打断来源", "本周娱乐/社交片段的应用"))
        self.inter_box = QVBoxLayout()
        self.inter_box.setSpacing(6)
        inter.vbox.addLayout(self.inter_box)
        self.body.addWidget(inter)
        self.body.addStretch(1)

    def _mini(self, key: str, value: str) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        lay.addWidget(label(key, "Faint", size=9))
        v = label(value, size=14, weight=650)
        lay.addWidget(v)
        w.v = v
        return w

    def refresh(self, **kwargs):
        if kwargs.get("anchor_day"):
            self.anchor = kwargs["anchor_day"]
        self._refresh()

    def _refresh(self):
        payload = self.ctx.reports.weekly_payload(self.anchor)
        start = payload["week_start"]
        end = payload["week_end"]
        self.week_label.setText(f"{payload['week_key']} · {fmt_week_range(start, end)}")
        this_monday = week_start(day_of(now_ms()))
        self.next_btn.setEnabled(start < this_monday)
        totals = payload["totals"]
        study = int(totals.get("study_sec", 0))
        self.total_big.setText(fmt_hm(study))
        self.pair = payload["comparison"]
        current, earlier = self.pair
        self.period.setText(f"同期对比  ·  各 {current['days']} 天")
        for cells, row in zip(self.cells, self.pair):
            dates = f"{row['start'][5:]} 至 {row['end'][5:]}"
            cells[0].setToolTip(f"{row['start']} 至 {row['end']}")
            for cell, value in zip(cells, [dates, *columns(row)]):
                cell.setText(value)
        self.to_review = current["attempts"] > current["hits"]
        left = current["planned"] - current["done"]
        if self.to_review:
            tip = f"本期有 {current['attempts']-current['hits']} 次未答对，可以先回顾错题。"
        elif left:
            tip = f"本期还有 {left} 项任务未完成，可选一项开始专注。"
        else:
            tip = "手动专注单独统计。答题含自评，横线表示没有任务或练习。"
        self.tip.setText(tip)
        self.jump.setText("智能复习" if self.to_review else "查看计划")
        prev = earlier["study"]
        if prev > 0:
            pct = (current["study"] - prev) / prev * 100
            text = f"较上周同期 {pct:+.1f}% · 同期 {fmt_hm(prev)}" if pct else "与上周同期持平"
        else:
            text = "上周同期暂无学习记录"
        self.compare.setText(text)
        self.compare.setStyleSheet(
            f"color:{theme.GREEN if prev and study >= prev else theme.MUTED};font-size:10px;"
        )
        self.focus_stat.v.setText(fmt_hm(totals.get("focused_sec", 0)))
        active_days = sum(1 for d in payload.get("days", []) if int(d.get("study_sec", 0)) >= 600)
        self.days_stat.v.setText(f"{active_days} 天")
        self.avg_stat.v.setText(fmt_hm(study // current["days"]))
        self.week_chart.set_data(payload.get("days", []))
        self.week_total_meta.setText(
            f"{fmt_hm(study)} 学习 · {fmt_hm(totals.get('distraction_sec', 0))} 打断"
        )
        self._refresh_subjects(payload.get("subjects", []))
        narrative = payload.get("narrative") or local_weekly_insights(payload)
        model = payload.get("narrative_model") or "local"
        self.narrative.setText(narrative)
        self.ai_badge.setText("DEEPSEEK" if model != "local" else "本地")
        self.ai_badge.set_kind("blue" if model != "local" else "plain")
        if payload.get("narrative_at"):
            self.ai_meta.setText(
                f"{'DeepSeek' if model != 'local' else '本地规则'} · "
                f"{dt.datetime.fromtimestamp(payload['narrative_at'] / 1000).strftime('%m-%d %H:%M')} · 只读聚合数据"
            )
        else:
            self.ai_meta.setText("点击“生成周报洞察”获取 AI 复盘；只发送本地聚合文本")
        self._refresh_insights(narrative)
        self._refresh_highlights(payload.get("sessions", []))
        self._refresh_interruptions(payload.get("interruption_apps", []))

    def _refresh_subjects(self, subjects):
        while self.subject_list.count():
            item = self.subject_list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not subjects:
            self.subject_list.addWidget(label("还没有学科数据", "Faint", size=10))
            return
        total = max(1, sum(int(s[1]) for s in subjects))
        colors = [theme.GREEN, theme.BLUE, theme.AMBER, theme.VIOLET, theme.MUTED, "#339C84"]
        for i, (name, sec) in enumerate(subjects[:6]):
            row = QWidget()
            lay = QVBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            top = QHBoxLayout()
            dot = QLabel("●"); dot.setStyleSheet(f"color:{colors[i % len(colors)]};font-size:8px;")
            top.addWidget(dot)
            top.addWidget(label(name, size=10, weight=600))
            top.addStretch(1)
            top.addWidget(label(fmt_hm(sec), "Muted", size=9))
            lay.addLayout(top)
            bar = QProgressBar()
            bar.setRange(0, 1000); bar.setValue(int(int(sec) / total * 1000)); bar.setTextVisible(False)
            bar.setFixedHeight(5)
            bar.setStyleSheet(
                f"QProgressBar{{background:{theme.SURFACE_3};border:0;border-radius:2px;}}"
                f"QProgressBar::chunk{{background:{colors[i % len(colors)]};border-radius:2px;}}"
            )
            lay.addWidget(bar)
            self.subject_list.addWidget(row)

    def _refresh_insights(self, narrative):
        while self.insight_box.count():
            item = self.insight_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        lines = [ln.strip() for ln in (narrative or "").splitlines() if ln.strip()]
        if not lines:
            lines = ["还没有足够的周数据。"]
        for i, line in enumerate(lines[:3], 1):
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 2, 0, 2)
            lay.setSpacing(9)
            num = QLabel(str(i))
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setFixedSize(20, 20)
            num.setStyleSheet(
                f"background:{theme.GREEN_SOFT};color:{theme.GREEN};border-radius:10px;font-size:9px;font-weight:700;"
            )
            lay.addWidget(num, 0, Qt.AlignmentFlag.AlignTop)
            text = line
            for prefix in (f"{i}.", f"{i}、", f"{i})"):
                if text.startswith(prefix):
                    text = text[len(prefix):].strip()
                    break
            lay.addWidget(label(text, size=10.5, wrap=True, color=theme.INK_2), 1)
            self.insight_box.addWidget(row)

    def _refresh_highlights(self, sessions):
        while self.highlight_box.count():
            item = self.highlight_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not sessions:
            self.highlight_box.addWidget(label("本周还没有形成会话。", "Faint", size=10))
            return
        for s in sessions[:4]:
            row = QWidget()
            row.setMinimumHeight(42)
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 8, 0, 8)
            lay.setSpacing(10)
            day = dt.datetime.fromtimestamp(int(s.get("started_at")) / 1000).astimezone()
            date = QVBoxLayout()
            date.setSpacing(0)
            d = label(f"{day.day}", size=17, weight=700)
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            date.addWidget(d)
            mo = label(f"{day.month}月", "Faint", size=8)
            mo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            date.addWidget(mo)
            dw = QWidget(); dw.setLayout(date); dw.setFixedWidth(32)
            lay.addWidget(dw)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(label(s.get("title") or "未命名学习", size=10.5, weight=600))
            col.addWidget(label(f"{fmt_hm(s.get('study_sec', 0))} · 专注 {s.get('focus_score', 0)}", "Faint", size=9))
            lay.addLayout(col, 1)
            self.highlight_box.addWidget(row)
            line = QFrame(); line.setObjectName("Hr"); line.setFixedHeight(1)
            self.highlight_box.addWidget(line)

    def _refresh_interruptions(self, apps):
        while self.inter_box.count():
            item = self.inter_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not apps:
            self.inter_box.addWidget(label("本周没有明显的娱乐/社交记录。", "Faint", size=10))
            return
        total = max(1, sum(int(sec) for _name, sec in apps))
        for name, sec in apps[:5]:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 2, 0, 2)
            lay.setSpacing(8)
            lay.addWidget(label(name or "其他", size=10, weight=550), 1)
            lay.addWidget(label(fmt_hm(sec), "Muted", size=9))
            self.inter_box.addWidget(row)

    def _shift_week(self, delta: int):
        self.anchor = add_days(self.anchor, delta * 7)
        if self.anchor > day_of(now_ms()):
            self.anchor = day_of(now_ms())
        self._refresh()

    def _this_week(self):
        self.anchor = day_of(now_ms())
        self._refresh()

    def _generate(self):
        self.gen_btn.setEnabled(False)
        self.gen_btn.setText("生成中…")
        payload = self.ctx.reports.generate_weekly(self.anchor, use_ai=True)
        self._refresh()
        if not payload.get("pending"):
            QTimer.singleShot(1200, self._reset_gen)
        QTimer.singleShot(45_000, self._reset_gen)

    def _reset_gen(self):
        self.gen_btn.setEnabled(True)
        self.gen_btn.setText("生成周报洞察")

    def _on_narrative(self, kind: str, period: str, _text: str):
        payload = self.ctx.reports.weekly_payload(self.anchor)
        if kind == "weekly" and period == payload["week_key"]:
            self._reset_gen()
            self._refresh()

    def _follow_up(self):
        if self.to_review:
            self.main.navigate("review")
        else:
            span = self.pair[0]
            day = self.ctx.db.scalar("SELECT day FROM tasks WHERE day BETWEEN ? AND ? AND done=0 ORDER BY day LIMIT 1",
                                     (span["start"], span["end"]), span["end"])
            self.main.navigate("plan", task_day=day)

    def _export_comparison(self):
        pair = self.pair
        path, _ = QFileDialog.getSaveFileName(
            self, "导出同期对比", str(self.ctx.paths.exports / f"同期对比-{pair[0]['start']}.csv"), "CSV (*.csv)"
        )
        if path:
            try:
                save(path, export_comparison(pair))
                self.ctx.banner.emit("同期对比已导出", "info")
            except OSError:
                self.ctx.banner.emit("导出失败，请检查磁盘空间和文件权限。", "error")

    def _export(self, fmt: str):
        try:
            if fmt == "md":
                path = self.ctx.reports.export_markdown("weekly", self.anchor)
            else:
                path = self.ctx.reports.export_pdf("weekly", self.anchor)
            self.ctx.banner.emit(f"已导出：{path}", "info")
        except Exception as exc:
            self.ctx.banner.emit(f"导出失败：{type(exc).__name__}", "error")
