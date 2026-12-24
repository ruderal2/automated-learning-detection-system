"""Personal materials transfer and interactive 30-day activity view."""

import sqlite3
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QFileDialog, QMessageBox, QPushButton
from ..db import now_ms, day_of
from ..services import portfolio as data
from ..utils import fmt_duration
from .planner import link
from .pages.base import action_row
from .widgets import Card, label
from . import theme


class Portfolio(Card):
    def __init__(self, ctx, main):
        super().__init__(18, 10)
        self.ctx = ctx
        self.main = main
        self.heading = label("近 30 天", size=16, weight=650)
        self.vbox.addWidget(
            action_row(self.heading, None, link("导出 30 天 CSV", lambda: self.export(True), "Secondary"))
        )
        self.caption = label("", "Muted")
        self.vbox.addWidget(self.caption)
        stripe = QHBoxLayout()
        stripe.setSpacing(4)
        self.cells = []
        for i in range(30):
            cell = QPushButton()
            cell.setCursor(Qt.CursorShape.PointingHandCursor)
            cell.setFixedHeight(34)
            cell.clicked.connect(lambda _, idx=i: self.pick(idx))
            stripe.addWidget(cell, 1)
            self.cells.append(cell)
        self.vbox.addLayout(stripe)
        self.details = label("", size=12)
        self.vbox.addWidget(
            action_row(
                self.details,
                None,
                link("查看时间线", lambda: self.main.navigate("timeline", anchor_day=self.selected)),
            )
        )
        self.vbox.addWidget(
            action_row(
                label("学习资料", weight=650, size=14),
                None,
                link("导入 JSON", self.restore, "Secondary"),
                link("导出 JSON", lambda: self.export(False), "Primary"),
            )
        )
        self.vbox.addWidget(
            label(
                "仅含任务、目标和手动添加的笔记。JSON 是明文文件，请妥善保管。不含截图、原始监测记录、答题历史和密钥。",
                "Muted",
                wrap=True,
            )
        )
        self.selected = None

    def refresh(self):
        today = day_of(now_ms())
        self.days = data.monthly(self.ctx.db, today)
        total = sum(r["study"] for r in self.days.values())
        studied = sum(r["study"] > 0 for r in self.days.values())
        self.heading.setText(f"近 30 天    ·    学习 {fmt_duration(total)}    ·    {studied} 天有记录")
        first = next(iter(self.days))
        self.caption.setText(f"{first} 至 {today}     颜色越深，自动统计的学习时间越长。选择一天查看明细。")
        self.pick(list(self.days).index(self.selected) if self.selected in self.days else 29)

    def pick(self, index):
        self.selected = list(self.days)[index]
        for i, (day, r) in enumerate(self.days.items()):
            cell = self.cells[i]
            amount = r["study"]
            color = (
                "#EDEFEA"
                if not amount
                else "#C9E5D7"
                if amount < 1800
                else "#8ECBB1"
                if amount < 3600
                else "#368E77"
                if amount < 7200
                else "#115746"
            )
            ink = theme.INK if amount < 3600 else "white"
            border = "2px solid #26362F" if i == index else "none"
            cell.setStyleSheet(
                f"QPushButton{{min-width:0;min-height:30px;padding:0;border-radius:6px;background:{color};border:{border};color:{ink};font-size:10px;}}"
            )
            cell.setText(day[-2:])
            cell.setToolTip(f"{day}   学习 {fmt_duration(amount)}")
        r = self.days[self.selected]
        self.details.setText(
            f"{self.selected[5:]}    学习 {fmt_duration(r['study'])}   ·   独立计时 {fmt_duration(r['manual'])}   ·   任务完成 {r['done']}/{r['planned']}   ·   答对 {r['hits']}/{r['attempts']}"
        )

    def export(self, stats):
        ext = "csv" if stats else "json"
        title = "近30天统计" if stats else "学习资料"
        name = f"学迹-{title}-{day_of(now_ms())}.{ext}"
        path, _ = QFileDialog.getSaveFileName(
            self, "导出" + title, str(self.ctx.paths.exports / name), f"{ext.upper()} (*.{ext})"
        )
        if not path:
            return
        try:
            if Path(path).suffix.lower() != "." + ext:
                raise ValueError(f"文件名请以 .{ext} 结尾")
            payload = (
                data.csv_bytes(data.monthly(self.ctx.db, day_of(now_ms())))
                if stats
                else data.encode(self.ctx.db)
            )
            data.save(path, payload)
            self.ctx.banner.emit(f"已导出到 {path}", "info")
        except (OSError, ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "导出未完成", str(exc))

    def restore(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择学习资料", str(self.ctx.paths.exports), "学迹资料 (*.json)"
        )
        if not path:
            return
        try:
            obj = data.read_file(path)
            new = data.pending(self.ctx.db, obj)
            lines = [
                f"{name}    新增 {len(new[t])} 条，跳过 {len(obj[t]) - len(new[t])} 条"
                for t, name in data.LABELS.items()
            ]
            message = "\n".join(lines) + "\n\n同日同名任务、同周期同学科目标、同学科同名笔记将保留本机记录。"
            if not any(new.values()):
                QMessageBox.information(self, "没有新资料", message)
                return
            if (
                QMessageBox.question(
                    self,
                    "确认合并学习资料",
                    message + "\n是否继续？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            count = data.merge(self.ctx.db, obj)
            self.refresh()
            self.ctx.data_changed.emit(day_of(now_ms()))
            self.ctx.banner.emit(f"已合并 {count} 条学习资料。", "info")
        except (OSError, ValueError, sqlite3.Error, RecursionError, OverflowError) as exc:
            QMessageBox.warning(self, "未导入资料", f"请检查文件内容和格式。\n{str(exc)[:160]}")
