from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QSpinBox, QMessageBox, QProgressBar
from ..db import day_of, now_ms
from .planner import tasks, link, next_round
from .pages.base import action_row
from .widgets import Card, label
from . import theme
from ..utils import fmt_duration


class FocusPanel(Card):
    task_changed = Signal()

    def __init__(self, ctx):
        super().__init__(18, 9)
        self.ctx = ctx
        self.clock = ctx.focus
        self.info = label("", weight=650, size=14)
        self.total = label("", color=theme.GREEN)
        self.vbox.addWidget(action_row(self.info, None, self.total))
        self.time = label("", color=theme.GREEN, size=26, weight=700)
        self.time.setMinimumWidth(110)
        self.task = QComboBox()
        self.task.setMinimumWidth(170)
        self.task.setMaximumWidth(280)
        self.task.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.task.currentIndexChanged.connect(self.choose)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 180)
        self.minutes.setSuffix(" 分钟")
        self.minutes.setValue(25)
        self.minutes.setMinimumWidth(100)
        self.minutes.valueChanged.connect(self.render)
        self.action = link("开始专注", self.toggle, "Primary")
        self.rest = link("休息 5 分钟", lambda: self.clock.start(5, kind="break"), "Secondary")
        self.stop = link("放弃本轮", self.cancel, "Secondary")
        self.vbox.addWidget(
            action_row(self.time, self.task, self.minutes, None, self.rest, self.stop, self.action)
        )
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.setStyleSheet(
            "QProgressBar{background:#DEEAE3;border-radius:3px} QProgressBar::chunk{background:#146C5A;border-radius:3px}"
        )
        self.vbox.addWidget(self.progress)
        self.vbox.addWidget(
            label(
                "计时不会启动屏幕记录。仅完整专注轮次计入上方统计，与自动监测时长分开。锁屏、休眠、退出时暂停。",
                "Muted",
                wrap=True,
            )
        )
        self.prompt = label("", color=theme.GREEN, wrap=True)
        self.prompt.setTextFormat(Qt.TextFormat.PlainText)
        self.result = action_row(
            self.prompt, link("再来一轮", self.again), link("标记完成", self.complete, "Primary")
        )
        self.vbox.addWidget(self.result)
        self.clock.finished.connect(self.refresh)
        self.last_id = None
        self.clock.changed.connect(self.render)
        self.refresh()

    def choose(self):
        tid = self.task.currentData()
        if tid and not self.clock.row:
            self.minutes.setValue(next_round(self.ctx.db, tid) or 25)

    def start_task(self, tid):
        if self.clock.row:
            self.ctx.banner.emit("已有计时，请先继续或结束当前一轮。", "warn")
            return
        n = next_round(self.ctx.db, tid)
        if n:
            self.clock.start(n, tid)
            self.refresh()

    def again(self):
        self.start_task(self.clock.pending_task)

    def complete(self):
        self.ctx.db.execute("UPDATE tasks SET done=1 WHERE id=? AND done=0", (self.clock.pending_task,))
        self.clock.pending_task = None
        self.refresh()
        self.task_changed.emit()

    def refresh(self):
        self.clock.reconcile()
        tid = self.clock.row["task_id"] if self.clock.row else self.task.currentData()
        self.task.blockSignals(True)
        self.task.clear()
        self.task.addItem("自由专注", None)
        for row in tasks(self.ctx.db, day_of(now_ms())):
            if not row["done"] or row["id"] == tid:
                self.task.addItem(row["title"][:24], row["id"])
        if tid and self.task.findData(tid) < 0 and self.clock.row:
            title = self.ctx.db.scalar("SELECT title FROM tasks WHERE id=?", (tid,))
            if title:
                self.task.addItem(title[:24], tid)
        self.task.setCurrentIndex(max(0, self.task.findData(tid)))
        self.task.blockSignals(False)
        self.update_total()
        title = self.ctx.db.scalar(
            "SELECT title FROM tasks WHERE id=? AND done=0", (self.clock.pending_task,), ""
        )
        self.prompt.setText(f"本轮结束 · {title[:20]}" if title else "")
        if not title:
            self.clock.pending_task = None
        self.render()

    def update_total(self):
        t = self.clock.today()
        self.total.setText(f"今日完成 {t['rounds']} 轮   ·   {fmt_duration(t['seconds'])}")

    def toggle(self):
        if not self.clock.row:
            self.clock.start(self.minutes.value(), self.task.currentData())
        elif self.clock.running:
            self.clock.pause()
        else:
            self.clock.resume()

    def cancel(self):
        if (
            QMessageBox.question(self, "放弃本轮", "放弃本轮计时？已完成的轮次会保留。")
            == QMessageBox.StandardButton.Yes
        ):
            self.clock.cancel()

    def render(self):
        c = self.clock
        active = bool(c.row)
        if not active and self.last_id:
            self.update_total()
        self.last_id = c.row["id"] if active else None
        self.result.setVisible(bool(c.pending_task) and not active)
        self.action.setText("暂停" if c.running else ("继续" if active else "开始专注"))
        self.rest.setVisible(not active)
        self.stop.setVisible(active)
        self.task.setEnabled(not active)
        self.task.setVisible(not active or c.row["kind"] == "focus")
        self.minutes.setVisible(not active)
        self.time.setText(c.display() if active else f"{self.minutes.value():02}:00")
        self.progress.setVisible(active)
        if active:
            self.progress.setRange(0, c.row["duration"])
            self.progress.setValue(c.elapsed())
            self.info.setText(
                ("休息" if c.row["kind"] == "break" else "专注") + ("中" if c.running else "已暂停")
            )
        else:
            self.info.setText("专注计时")
