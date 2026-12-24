"""A local week planner. Tasks never affect measured study time."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QLineEdit, QSpinBox, QHBoxLayout, QVBoxLayout, QDialog, QMessageBox
from ..db import day_of, now_ms, week_start, add_days
from .widgets import Card, label, make_button
from .pages.base import action_row
from . import theme


def tasks(db, day):
    return db.query("SELECT * FROM tasks WHERE day=? ORDER BY done,id", (day,))


def progress(db, day):
    return db.query(
        """SELECT t.*, COALESCE(SUM(r.elapsed),0)/60 AS spent
        FROM tasks t LEFT JOIN focus_runs r ON r.task_id=t.id AND r.kind='focus' AND r.status='done'
        WHERE t.day=? GROUP BY t.id ORDER BY t.done,t.id""",
        (day,),
    )


def next_round(db, tid):
    row = db.query_one("SELECT * FROM tasks WHERE id=? AND done=0", (tid,))
    if not row:
        return None
    spent = db.scalar(
        """SELECT COALESCE(SUM(elapsed),0)/60 FROM focus_runs
            WHERE task_id=? AND kind='focus' AND status='done'""",
        (tid,),
    )
    left = row["minutes"] - spent
    return min(180, left) if left > 0 else 25


def add_task(db, day, name, minutes):
    name = name.strip()
    if not name or len(name) > 100 or not 1 <= minutes <= 720:
        raise ValueError("请填写任务名称和 1 至 720 分钟的预计时间")
    db.execute("INSERT INTO tasks(day,title,minutes) VALUES(?,?,?)", (day, name, minutes))


def carry(db, day):
    return db.execute("UPDATE tasks SET day=? WHERE day=? AND done=0", (day, add_days(day, -1))).rowcount


def task_text(rows):
    left = [r for r in rows if not r["done"]]
    if not rows:
        return "还没有任务", "安排学习内容和预计用时"
    if not left:
        return f"已完成 {len(rows)} 项", "当天的学习任务已完成"
    return (
        f"已完成 {len(rows) - len(left)} / {len(rows)} 项",
        f"下一项 · {left[0]['title'][:24]}    待办共 {sum(r['minutes'] for r in left)} 分钟",
    )


def link(title, fn, style="Link"):
    b = make_button(title, style)
    b.clicked.connect(lambda _: fn())
    return b


class WeekPlanner(Card):
    changed = Signal()
    start_requested = Signal(int)

    def __init__(self, db):
        super().__init__(18, 10)
        self.db = db
        self.day = day_of(now_ms())
        self.caption = label("", size=15, weight=650)
        self.caption.setMinimumWidth(200)
        self.vbox.addWidget(
            action_row(
                self.caption,
                None,
                link("上周", lambda: self.move(-7)),
                link("今天", lambda: self.open(day_of(now_ms()))),
                link("下周", lambda: self.move(7)),
            )
        )
        self.days = []
        line = QHBoxLayout()
        for i in range(7):
            b = make_button("", "SegmentButton", height=57)
            b.setCheckable(True)
            b.clicked.connect(lambda _, n=i: self.open(add_days(week_start(self.day), n)))
            line.addWidget(b, 1)
            self.days.append(b)
        self.vbox.addLayout(line)
        self.title = QLineEdit()
        self.title.setMaxLength(100)
        self.title.setPlaceholderText("新任务，例如 完成第三章习题")
        self.title.returnPressed.connect(self.create)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 720)
        self.minutes.setValue(25)
        self.minutes.setSuffix(" 分钟")
        self.minutes.setMinimumWidth(108)
        self.vbox.addWidget(action_row(self.title, self.minutes, link("添加任务", self.create, "Primary")))
        self.info = label("", "Muted")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.roll = link("移入前一天未完成项", self.rollover)
        self.vbox.addWidget(action_row(self.info, None, self.roll))
        self.items = QVBoxLayout()
        self.vbox.addLayout(self.items)
        self.refresh()

    def open(self, day):
        self.day = day
        self.refresh()

    def move(self, n):
        self.open(add_days(self.day, n))

    def create(self):
        try:
            add_task(self.db, self.day, self.title.text(), self.minutes.value())
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        self.title.clear()
        self.update_rows()

    def update_rows(self):
        self.refresh()
        self.changed.emit()

    def rollover(self):
        if (
            QMessageBox.question(
                self, "移动未完成任务", f"把 {add_days(self.day, -1)} 的未完成任务移至 {self.day}？"
            )
            == QMessageBox.StandardButton.Yes
        ):
            carry(self.db, self.day)
            self.update_rows()

    def toggle(self, row):
        self.db.execute("UPDATE tasks SET done=1-done WHERE id=?", (row["id"],))
        self.update_rows()

    def edit(self, row):
        dlg = QDialog(self)
        dlg.setWindowTitle("修改任务")
        dlg.resize(420, 175)
        dlg.setStyleSheet(
            "QDialog{background:#F7F6F1} QLineEdit,QSpinBox,QPushButton#Secondary{background:white} QPushButton#Primary{background:#146C5A;color:white}"
        )
        l = QVBoxLayout(dlg)
        text = QLineEdit(row["title"])
        text.setMaxLength(100)
        n = QSpinBox()
        n.setRange(1, 720)
        n.setValue(row["minutes"])
        n.setSuffix(" 分钟")

        def delete():
            if QMessageBox.question(dlg, "删除任务", "确认删除这项任务？") == QMessageBox.StandardButton.Yes:
                self.db.execute("DELETE FROM tasks WHERE id=?", (row["id"],))
                dlg.reject()
                self.update_rows()

        l.addWidget(text)
        l.addWidget(n)
        save = link("保存", dlg.accept, "Primary")
        text.textChanged.connect(lambda v: save.setEnabled(bool(v.strip())))
        l.addWidget(
            action_row(link("删除", delete, "Danger"), None, link("取消", dlg.reject, "Secondary"), save)
        )
        if dlg.exec():
            self.db.execute(
                "UPDATE tasks SET title=?,minutes=? WHERE id=?", (text.text().strip(), n.value(), row["id"])
            )
            self.update_rows()
        dlg.deleteLater()

    def defer(self, row):
        self.db.execute("UPDATE tasks SET day=? WHERE id=?", (add_days(row["day"], 1), row["id"]))
        self.update_rows()

    def refresh(self):
        start = week_start(self.day)
        self.caption.setText(f"每周任务    {self.day}")
        for i, b in enumerate(self.days):
            day = add_days(start, i)
            rows = tasks(self.db, day)
            title = "今天" if day == day_of(now_ms()) else "周" + "一二三四五六日"[i]
            detail = f"{sum(t['done'] for t in rows)} / {len(rows)}" if rows else "—"
            b.setText(f"{title}  {day[-2:]}\n{detail}")
            b.setChecked(day == self.day)
            b.setStyleSheet(
                "QPushButton{min-height:46px;background:#F4F5F0;border-radius:9px;padding:3px;color:#545D55} QPushButton:checked{background:#146C5A;color:white} QPushButton:hover:!checked{background:#E2F0EA}"
            )
        rows = progress(self.db, self.day)
        self.info.setText("    ".join(task_text(rows)))
        self.roll.setVisible(any(not t["done"] for t in tasks(self.db, add_days(self.day, -1))))
        self.task_names = {}
        while self.items.count():
            self.items.takeAt(0).widget().deleteLater()
        for row in rows:
            check = QCheckBox()
            check.setChecked(bool(row["done"]))
            check.clicked.connect(lambda _, r=row: self.toggle(r))
            name = label(
                row["title"][:18] + ("…" if len(row["title"]) > 18 else ""),
                color=theme.MUTED if row["done"] else theme.INK,
            )
            name.setTextFormat(Qt.TextFormat.PlainText)
            self.task_names[row["id"]] = name
            name.setToolTip(row["title"])
            f = name.font()
            f.setStrikeOut(bool(row["done"]))
            name.setFont(f)
            later = link("顺延一天", lambda r=row: self.defer(r))
            later.setVisible(not row["done"])
            start_btn = link("专注", lambda r=row: self.start_requested.emit(r["id"]), "Secondary")
            start_btn.setVisible(not row["done"])
            start_btn.setToolTip("按剩余计划时间开始，单轮最多 180 分钟，达到目标后追加 25 分钟")
            self.items.addWidget(
                action_row(
                    check,
                    name,
                    None,
                    label(f"已专注 {row['spent']} / {row['minutes']} 分钟", "Muted"),
                    start_btn,
                    later,
                    link("编辑", lambda r=row: self.edit(r)),
                )
            )
