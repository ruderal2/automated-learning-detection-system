"""A private, date-based journal. A scheduled task is a separate copy."""

import sqlite3
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QCheckBox,
    QSpinBox,
    QMessageBox,
)
from ..db import add_days
from .pages.base import action_row
from .planner import link
from .widgets import label


def save_entry(db, day, wins, questions, step, minutes=None):
    wins, questions, step = wins.strip(), questions.strip(), step.strip()
    if not any((wins, questions, step)):
        raise ValueError("至少填写一项后再保存")
    if max(len(wins), len(questions)) > 2000 or len(step) > 100:
        raise ValueError("收获和疑问各限 2000 字，下一步限 100 字")
    if minutes is not None and (not step or not 1 <= minutes <= 720):
        raise ValueError("请填写下一步和 1 至 720 分钟的预计时间")
    result = "手记已保存"
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO journal(day,wins,questions,next_step) VALUES(?,?,?,?)
            ON CONFLICT(day) DO UPDATE SET wins=excluded.wins, questions=excluded.questions,
            next_step=excluded.next_step""",
            (day, wins, questions, step),
        )
        if minutes is not None:
            target = add_days(day, 1)
            new = conn.execute(
                """INSERT INTO tasks(day,title,minutes) SELECT ?,?,?
                        WHERE NOT EXISTS(SELECT 1 FROM tasks WHERE day=? AND title=?)""",
                (target, step, minutes, target, step),
            ).rowcount
            result += f"，已添加到 {target} 的计划" if new else "，次日已有同名任务，沿用原计划"
    return result


class JournalDialog(QDialog):
    def __init__(self, db, day, parent=None):
        super().__init__(parent)
        self.db, self.day = db, day
        self.message = ""
        self.setWindowTitle("学迹 · 学习手记")
        self.resize(540, 500)
        self.setStyleSheet("""QDialog{background:#F7F6F1}
            QLineEdit,QPlainTextEdit,QSpinBox,QPushButton#Secondary{background:white}
            QPushButton#Primary{background:#146C5A;color:white}
            QPlainTextEdit{border:1px solid #DDE4DE;border-radius:9px;padding:8px}""")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(10)
        layout.addWidget(action_row(label("学习手记", size=17, weight=650), None, label(day, "Muted")))
        row = db.query_one("SELECT * FROM journal WHERE day=?", (day,)) or {}
        self.wins = QPlainTextEdit()
        self.questions = QPlainTextEdit()
        for widget, key, title, hint in [
            (self.wins, "wins", "学到了什么", "试着用自己的话讲一遍"),
            (self.questions, "questions", "还有哪些疑问", "记下没弄懂的步骤，或容易犯的错"),
        ]:
            widget.setPlainText(row.get(key, ""))
            widget.setPlaceholderText(hint)
            layout.addWidget(label(title, weight=600))
            layout.addWidget(widget, 1)
        self.step = QLineEdit(row.get("next_step", ""))
        self.step.setMaxLength(100)
        self.step.setPlaceholderText("下一步，例如 重做两道错题")
        layout.addWidget(self.step)
        self.schedule = QCheckBox(f"同时添加到 {add_days(day, 1)} 的任务")
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 720)
        self.minutes.setSuffix(" 分钟")
        self.minutes.setValue(25)
        self.minutes.setEnabled(False)
        self.schedule.toggled.connect(self.minutes.setEnabled)
        layout.addWidget(action_row(self.schedule, None, self.minutes))
        self.notice = label("仅保存在本机。已生成的任务可在计划页单独修改或删除。", "Muted", wrap=True)
        layout.addWidget(self.notice)
        delete = link("删除手记", self.remove, "Danger")
        delete.setVisible(bool(row))
        layout.addWidget(
            action_row(
                delete, None, link("取消", self.reject, "Secondary"), link("保存手记", self.save, "Primary")
            )
        )

    def remove(self):
        if (
            QMessageBox.question(self, "删除手记", "删除这一天的手记？已添加的任务会保留。")
            == QMessageBox.StandardButton.Yes
        ):
            try:
                self.db.execute("DELETE FROM journal WHERE day=?", (self.day,))
            except sqlite3.Error:
                self.notice.setText("删除失败，请检查本地存储。")
                return
            self.message = "手记已删除"
            self.accept()

    def save(self):
        try:
            self.message = save_entry(
                self.db,
                self.day,
                self.wins.toPlainText(),
                self.questions.toPlainText(),
                self.step.text(),
                self.minutes.value() if self.schedule.isChecked() else None,
            )
        except ValueError as e:
            self.notice.setText(str(e))
            return
        except sqlite3.Error:
            self.notice.setText("保存失败，内容仍保留在窗口中，请检查本地存储。")
            return
        self.accept()
