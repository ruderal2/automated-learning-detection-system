from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)
from ...db import day_of, now_ms, week_start, add_days
from ...services import learning as learn
from ...utils import fmt_duration
from .. import theme
from ..widgets import Card, SectionHeader, label, make_button
from .base import PageBase, action_row


def button(title, callback, style="Secondary"):
    b = make_button(title, style)
    b.clicked.connect(lambda: callback())
    return b


def number(lo, hi, value, suffix=" 分钟"):
    n = QSpinBox()
    n.setRange(lo, hi)
    n.setSuffix(suffix)
    n.setValue(value)
    n.setMinimumWidth(108)
    return n


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


def bar(percent):
    b = QProgressBar()
    b.setRange(0, 100)
    b.setTextVisible(False)
    b.setFixedHeight(7)
    b.setStyleSheet(
        "QProgressBar{background:#E3EAE5;border:none;border-radius:3px}"
        "QProgressBar::chunk{background:#197862;border-radius:3px}"
    )
    b.setValue(min(100, percent))
    return b


def metric(title, value):
    box = Card(18, 6)
    box.vbox.addWidget(label(title, "Muted"))
    box.vbox.addWidget(label(value, size=18, weight=650, color=theme.GREEN))
    return box


class PlanPage(PageBase):
    title = "计划与专注"
    subtitle = "按学科安排学习时间，了解近 14 天的学习节律"

    def __init__(self, ctx, main):
        super().__init__(ctx, main)
        self.db = ctx.db
        from ..planner import WeekPlanner

        from ..focus_panel import FocusPanel

        self.focus_panel = FocusPanel(ctx)
        self.body.addWidget(self.focus_panel)
        self.planner = WeekPlanner(self.db)
        self.planner.changed.connect(self.focus_panel.refresh)
        self.focus_panel.task_changed.connect(self.planner.refresh)
        ctx.focus.finished.connect(self.planner.refresh)
        self.planner.start_requested.connect(self.focus_panel.start_task)
        self.planner.start_requested.connect(lambda _: self.verticalScrollBar().setValue(0))
        self.body.addWidget(self.planner)
        box = Card()
        self.heading = SectionHeader("学习目标", "同一周期和学科再次保存即可更新目标")
        box.vbox.addWidget(self.heading)
        self.period = QComboBox()
        self.period.addItems(["今天", "本周"])
        self.subject = QComboBox()
        self.subject.setEditable(True)
        self.subject.lineEdit().setMaxLength(40)
        self.subject.setMinimumWidth(190)
        self.subject.addItem("全部学科")
        self.subject.addItems([s["name"] for s in self.db.subjects()])
        self.minutes = number(1, 1440, 60)
        self.period.currentIndexChanged.connect(lambda i: self.minutes.setMaximum(10080 if i else 1440))
        box.vbox.addWidget(
            action_row(
                self.period, self.subject, self.minutes, None, button("保存目标", self.save_goal, "Primary")
            )
        )
        self.targets = QVBoxLayout()
        box.vbox.addLayout(self.targets)
        self.body.addWidget(box)
        self.stats = QHBoxLayout()
        self.body.addLayout(self.stats)
        rhythm = Card()
        rhythm.vbox.addWidget(
            SectionHeader(
                "学习时段", "条形长度表示该时段累计学习时长。推荐时段需要至少两天、累计 20 分钟的记录。"
            )
        )
        self.hours = QHBoxLayout()
        rhythm.vbox.addLayout(self.hours)
        self.tip = label("", wrap=True, color=theme.GREEN)
        rhythm.vbox.addWidget(self.tip)
        self.body.addWidget(rhythm)
        notice = Card()
        notice.vbox.addWidget(
            SectionHeader("专注提醒", "只在记录期间提醒，暂停和隐私遮罩期间不提醒。关闭应用后不运行。")
        )
        self.enabled = QCheckBox("启用本地提醒")
        self.enabled.setChecked(self.db.setting("coach.enabled"))
        self.cooldown = number(10, 240, self.db.setting("coach.cooldown"))
        self.threshold = number(1, 10, self.db.setting("coach.threshold"), " 段")
        self.rest = number(0, 180, self.db.setting("coach.break_minutes"))
        self.rest.setSpecialValueText("自动")
        notice.vbox.addWidget(
            action_row(
                self.enabled,
                None,
                label("最小间隔"),
                self.cooldown,
                label("连续学习"),
                self.rest,
                button("保存提醒", self.save_notice, "Primary"),
            )
        )
        notice.vbox.addWidget(
            action_row(
                label("近 10 分钟娱乐或社交达到"),
                self.threshold,
                label("或伴随至少 8 次窗口切换时，提醒返回任务。", "Muted"),
                None,
            )
        )
        notice.vbox.addWidget(
            label(
                "自动休息间隔根据连续学习均值在 25–60 分钟内调整。少于 3 段记录时采用 40 分钟。",
                "Muted",
                wrap=True,
            )
        )
        self.feedback = label("", "Muted", wrap=True)
        notice.vbox.addWidget(self.feedback)
        self.body.addWidget(notice)
        self.body.addStretch(1)
        ctx.data_changed.connect(lambda _: self.refresh() if self.isVisible() else None)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.refresh() if self.isVisible() else None)
        self.timer.start(60000)

    def save_goal(self):
        day = day_of(now_ms())
        weekly = self.period.currentIndex() == 1
        subject = self.subject.currentText().strip()
        self.db.execute(
            "INSERT OR REPLACE INTO goals VALUES (?,?,?,?)",
            (
                "week" if weekly else "day",
                week_start(day) if weekly else day,
                "" if subject == "全部学科" else subject,
                self.minutes.value(),
            ),
        )
        self.refresh()

    def remove_goal(self, g):
        self.db.execute(
            "DELETE FROM goals WHERE period=? AND start_day=? AND subject=?",
            (g["period"], g["start_day"], g["subject"]),
        )
        self.refresh()

    def save_notice(self):
        self.db.set_settings(
            {
                "coach.enabled": self.enabled.isChecked(),
                "coach.cooldown": self.cooldown.value(),
                "coach.threshold": self.threshold.value(),
                "coach.break_minutes": self.rest.value(),
            }
        )
        self.ctx.banner.emit("已保存专注提醒设置。", "info")

    def refresh(self, **kwargs):
        now = now_ms()
        if kwargs.get("task_day"):
            self.planner.open(kwargs["task_day"])
            self.verticalScrollBar().setValue(0)
            tid = kwargs.get("task_id")
            if tid in self.planner.task_names:
                self.planner.task_names[tid].setStyleSheet(
                    "background:#DCEDE5;color:#174A38;border-radius:5px;padding:4px;")
                def reveal():
                    widget = self.planner.task_names.get(tid)
                    if widget:
                        self.ensureWidgetVisible(widget)
                QTimer.singleShot(0, self, reveal)
        else:
            self.planner.refresh()
        self.focus_panel.refresh()
        clear(self.targets)
        goals = learn.goals(self.db, day_of(now))
        if not goals:
            self.targets.addWidget(label("还没有目标。可以先给今天安排 60 分钟。", "Muted"))
        for g in goals:
            name = ("今天" if g["period"] == "day" else "本周") + "  ·  " + (g["subject"] or "全部学科")
            pc = int(g["actual"] * 100 / (g["minutes"] * 60))
            self.targets.addWidget(
                action_row(
                    label(name, weight=600),
                    None,
                    label(f"{fmt_duration(g['actual'])} / {g['minutes']} 分钟    {pc}%  ", color=theme.GREEN),
                    button("移除", lambda row=g: self.remove_goal(row), "Link"),
                )
            )
            self.targets.addWidget(bar(pc))
        p = learn.profile(self.db, now)
        clear(self.stats)
        best = p["best"]
        peak = max(p["breaks"], key=p["breaks"].get, default=None)
        for title, value in [
            ("推荐学习时段", f"{best:02d}:00 – {best + 1:02d}:00" if best is not None else "样本不足"),
            ("平均连续学习", fmt_duration(p["average"]) if p["count"] else "暂无数据"),
            ("打断后平均返回用时", fmt_duration(p["recovery"]) if p["recovery"] is not None else "暂无数据"),
        ]:
            self.stats.addWidget(metric(title, value), 1)
        clear(self.hours)
        sums = [sum(v[0] for h, v in p["bins"].items() if h // 4 == i) for i in range(6)]
        for i, val in enumerate(sums):
            col = Card(10, 8, "Inset")
            col.vbox.addWidget(label(f"{i * 4:02d} – {i * 4 + 4:02d} 时", "Muted"))
            col.vbox.addWidget(label(fmt_duration(val), weight=600))
            col.vbox.addWidget(bar(round(val * 100 / max(1, max(sums)))))
            self.hours.addWidget(col, 1)
        tip = (
            f"专注评分最高的时段从 {best:02d}:00 开始，适合安排较难的任务。"
            if best is not None
            else "记录更多学习片段后，这里会推荐专注评分较高的时段。"
        )
        if peak is not None:
            tip += f"  {peak:02d}:00 至 {peak + 1:02d}:00 的累计打断时间最长。"
        self.tip.setText(tip)
        result = learn.reminder_results(self.db, now)
        self.feedback.setText(result)


class Quiz(QDialog):
    def __init__(self, db, deck, parent):
        super().__init__(parent)
        self.db, self.deck = db, deck
        self.index = self.hits = 0
        self.setWindowTitle("智能复习 · 本地练习")
        self.setStyleSheet(
            "QDialog{background:#F7F6F1} QLineEdit,QComboBox{background:white} QPushButton#Primary{background:#146C5A;color:white}"
        )
        self.resize(620, 390)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(24, 22, 24, 22)
        self.show_one()

    def show_one(self):
        clear(self.lay)
        if self.index == len(self.deck):
            self.lay.addWidget(metric("本轮答对（含自评）", f"{self.hits} / {self.index}"))
            self.lay.addWidget(label("已更新复习安排，答错的知识点会进入错题列表。"))
            self.lay.addWidget(button("完成", self.accept, "Primary"))
            return
        node, q, a, opts = self.deck[self.index]
        mode = "简答 · 自评" if opts is None else ("选择" if opts else "填空")
        self.lay.addWidget(
            label(
                f"{self.index + 1:02d} / {len(self.deck)}     {node['subject']}     {mode}",
                color=theme.GREEN,
                weight=600,
            )
        )
        prompt = label(q, wrap=True, size=15, weight=600)
        prompt.setTextFormat(Qt.TextFormat.PlainText)
        self.lay.addWidget(prompt)
        self.entry = QComboBox() if opts else QLineEdit()
        if opts:
            self.entry.addItems(opts)
            self.entry.setCurrentIndex(-1)
            self.entry.setPlaceholderText("选择答案")
        else:
            self.entry.setPlaceholderText("填写你的答案")
        self.lay.addWidget(self.entry)
        self.result = label("", wrap=True)
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.lay.addWidget(self.result)
        self.actions = QHBoxLayout()
        self.lay.addWidget(action_row_holder(self.actions))
        self.actions.addWidget(button("核对答案", self.check, "Primary"))
        self.scored = False

    def check(self):
        node, q, a, opts = self.deck[self.index]
        answer = self.entry.currentText() if opts else self.entry.text().strip()
        if not answer:
            self.result.setText("先尝试回答，再核对答案。")
            return
        self.entry.setEnabled(False)
        clear(self.actions)
        if opts is None:
            self.result.setText(f"参考摘要 · {a}\n请根据回忆的要点自评。")
            for hit, title in [(False, "需要复习"), (True, "已掌握")]:
                self.actions.addWidget(button(title, lambda ok=hit: self.record(ok)))
        else:
            import unicodedata

            def clean(text):
                return " ".join(unicodedata.normalize("NFKC", text).casefold().split())

            self.record(clean(answer) == clean(a))

    def record(self, hit):
        if self.scored:
            return
        self.scored = True
        node, q, a, _ = self.deck[self.index]
        due = learn.grade(self.db, node, day_of(now_ms()), q, a, hit)
        self.hits += int(hit)
        self.result.setText(("正确" if hit else "已记入错题") + f"    ·    下次复习 {due}\n参考答案    {a}")
        clear(self.actions)
        self.actions.addWidget(
            button("下一题" if self.index + 1 < len(self.deck) else "查看成绩", self.advance, "Primary")
        )

    def advance(self):
        self.index += 1
        self.show_one()


def action_row_holder(layout):
    from PySide6.QtWidgets import QWidget

    holder = QWidget()
    holder.setLayout(layout)
    return holder


class ReviewPage(PageBase):
    title = "智能复习"
    subtitle = "从学习摘要提取知识点，按作答结果安排下一次练习"

    def __init__(self, ctx, main):
        super().__init__(ctx, main)
        self.db = ctx.db
        self.stats = QHBoxLayout()
        self.body.addLayout(self.stats)
        card = Card()
        card.vbox.addWidget(SectionHeader("知识图谱", "展开学科查看知识点。双击知识点可补充自己的复习笔记。"))
        self.mode = QComboBox()
        self.mode.addItems(["全部知识点", "到期与未练习", "错题", "待补笔记"])
        self.subject = QComboBox()
        self.subject.setFixedWidth(130)
        self.subject.currentIndexChanged.connect(lambda _: self.refresh())
        self.query = QLineEdit()
        self.query.setPlaceholderText("搜索知识点和笔记")
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(lambda _: self.refresh())
        self.amount = QComboBox()
        for count in [5, 10, 20]:
            self.amount.addItem(f"{count} 题", count)
        self.amount.setCurrentIndex(1)
        self.amount.currentIndexChanged.connect(lambda _: self.refresh())
        self.forecast = QHBoxLayout()
        card.vbox.addLayout(self.forecast)
        self.forecast_tip = label("", "Muted", wrap=True)
        card.vbox.addWidget(self.forecast_tip)
        self.mode.currentIndexChanged.connect(lambda _: self.refresh())
        self.start = button("开始练习", self.practice, "Primary")
        card.vbox.addWidget(
            action_row(
                self.mode,
                self.subject,
                self.query,
                self.amount,
                button("添加知识点", self.add_note),
                self.start,
            )
        )
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["学科 / 知识点", "累计学习", "答对 / 次数", "状态", "复习日期"])
        self.tree.setMinimumHeight(320)
        self.tree.setAlternatingRowColors(True)
        self.tree.setStyleSheet(
            "QTreeView{background:#FFFFFF;alternate-background-color:#F6F9F7;border:none;}"
            "QTreeView::item{height:33px;} QTreeView::item:selected{background:#DCEDE5;color:#174A38;}"
            "QHeaderView::section{background:#EFF3EF;border:none;padding:8px;text-align:left;}"
        )
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 5):
            self.tree.setColumnWidth(col, 120)
        self.tree.itemDoubleClicked.connect(self.edit_item)
        card.vbox.addWidget(self.tree)
        self.note = label("", "Muted", wrap=True)
        card.vbox.addWidget(self.note)
        self.body.addWidget(card)
        self.body.addWidget(
            label(
                "练习完全在本机进行。选择与填空按知识点名称核对，简答由你自评。答错后次日重练，连续答对后间隔为 3、7、14、30 天。",
                "Muted",
                wrap=True,
            )
        )
        self.body.addStretch(1)
        ctx.data_changed.connect(lambda _: self.refresh() if self.isVisible() else None)

    def refresh(self, **kwargs):
        today = day_of(now_ms())
        rows = learn.knowledge(self.db, today)
        chosen = kwargs.get("note_subject", self.subject.currentData())
        if kwargs.get("note_topic"):
            self.mode.blockSignals(True)
            self.mode.setCurrentIndex(0)
            self.mode.blockSignals(False)
            self.query.blockSignals(True)
            self.query.setText(kwargs["note_topic"])
            self.query.blockSignals(False)
            self.verticalScrollBar().setValue(0)
        self.subject.blockSignals(True)
        self.subject.clear()
        self.subject.addItem("全部学科", "")
        for key in sorted({r["subject"] for r in rows}):
            self.subject.addItem(key, key)
        self.subject.setCurrentIndex(max(0, self.subject.findData(chosen or "")))
        self.subject.blockSignals(False)
        chosen = self.subject.currentData()
        search = self.query.text().strip().casefold()
        rows = [
            r
            for r in rows
            if (not chosen or r["subject"] == chosen)
            and search in (r["topic"] + " " + r["summary"]).casefold()
        ]
        due = [r for r in rows if r["due"] <= today and learn.reviewable(r)]
        missing = [r for r in rows if not learn.reviewable(r)]
        clear(self.forecast)
        for i, count in enumerate(learn.schedule(rows, today)):
            col = Card(9, 5, "Inset")
            col.vbox.addWidget(label(add_days(today, i)[5:] if i else "今天", "Muted"))
            col.vbox.addWidget(
                label(f"{count} 题", size=14, weight=650, color=theme.GREEN if count else theme.MUTED)
            )
            self.forecast.addWidget(col, 1)
        self.forecast_tip.setText(
            f"未来七天应复习的题量，今天含逾期和新题。另有 {len(missing)} 个知识点待补笔记。"
        )
        wrong = [r for r in rows if r["wrong"]]
        clear(self.stats)
        for title, group in [("知识点", rows), ("到期与未练习", due), ("待巩固错题", wrong)]:
            self.stats.addWidget(metric(title, str(len(group))), 1)
        self.tree.clear()
        groups = {}
        self.nodes = [rows, due, wrong, missing][self.mode.currentIndex()]
        for r in self.nodes:
            name = r["subject"]
            if name not in groups:
                groups[name] = QTreeWidgetItem(self.tree, [name])
                groups[name].setExpanded(True)
                groups[name].setForeground(0, QColor(theme.GREEN))
            state = (
                "待巩固"
                if r["wrong"]
                else ("未练习" if not r["total"] else ("熟练" if r["streak"] >= 3 else "复习中"))
            )
            if not learn.reviewable(r):
                state = "待补笔记"
            item = QTreeWidgetItem(
                groups[name],
                [
                    r["topic"],
                    fmt_duration(r["seconds"]),
                    f"{r['hits']} / {r['total']}",
                    state,
                    r["due"] if r["total"] else "随时",
                ],
            )
            item.setData(0, Qt.ItemDataRole.UserRole, r)
            item.setToolTip(0, r["summary"])
            if r["topic"] == kwargs.get("note_topic"):
                self.tree.setCurrentItem(item)
                self.tree.scrollToItem(item)
        self.deck = learn.questions(self.nodes)[: self.amount.currentData()]
        self.start.setEnabled(bool(self.deck))
        self.start.setText(f"开始练习 · {len(self.deck)} 题" if self.deck else "暂无题目")
        self.note.setText(
            "优先练习到期知识点。提前答对只更新正确率，不延后原复习日。"
            if rows
            else "记录一段课程或添加知识点开始。笔记里包含知识点名称时，可以自动生成填空或选择题。"
        )

    def edit_item(self, item, column):
        node = item.data(0, Qt.ItemDataRole.UserRole)
        if node:
            self.add_note(node)

    def add_note(self, node=None):
        dlg = QDialog(self)
        dlg.setWindowTitle("复习笔记 · 仅本地保存")
        dlg.setStyleSheet(
            "QDialog{background:#F7F6F1} QLineEdit,QPlainTextEdit{background:white} QPushButton#Primary{background:#146C5A;color:white}"
        )
        dlg.resize(540, 350)
        lay = QVBoxLayout(dlg)
        subject, topic, content = QLineEdit(), QLineEdit(), QPlainTextEdit()
        subject.setMaxLength(40)
        topic.setMaxLength(90)
        subject.setPlaceholderText("学科，例如 数学")
        topic.setPlaceholderText("知识点，例如 导数")
        content.setPlaceholderText("写下定义或例子，例如 导数表示函数在某一点的瞬时变化率。")
        if node:
            subject.setText(node["subject"])
            topic.setText(node["topic"])
            subject.setReadOnly(True)
            topic.setReadOnly(True)
            if not node["summary"].startswith(("手动确认", "本地识别")):
                content.setPlainText(node["summary"])
        for w in (subject, topic, content):
            lay.addWidget(w)
        hint = label("同名知识点会更新现有笔记，最多 400 字。", "Muted")
        lay.addWidget(hint)

        def save():
            data = (subject.text().strip(), topic.text().strip(), content.toPlainText().strip())
            if not all(data) or len(data[2]) > 400:
                hint.setText("请填写学科、知识点和 400 字以内的笔记。")
                return
            self.db.execute("INSERT OR REPLACE INTO study_notes VALUES (?,?,?,?)", (*data, day_of(now_ms())))
            dlg.accept()

        lay.addWidget(button("保存笔记", save, "Primary"))
        if dlg.exec():
            self.query.clear()
            self.subject.setCurrentIndex(0)
            self.mode.setCurrentIndex(0)
            self.refresh()

    def practice(self):
        if self.deck:
            Quiz(self.db, self.deck, self).exec()
            self.refresh()
