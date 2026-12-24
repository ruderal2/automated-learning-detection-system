from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..utils import fmt_date_cn, fmt_hm
from . import theme
from .widgets import Chip, EmptyState, label, make_button


class RecapCard(QFrame):
    def __init__(self, index: int, question: str, answer: str, parent=None):
        super().__init__(parent)
        self.setObjectName("RecapCard")
        self.setStyleSheet(
            f"QFrame#RecapCard{{background:{theme.SURFACE};border:1px solid {theme.LINE};"
            f"border-radius:12px;}}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(11)
        num = label(f"{index:02d}", "Faint", size=10, weight=700)
        num.setFixedWidth(22)
        num.setAlignment(Qt.AlignmentFlag.AlignTop)
        num.setStyleSheet(
            f"font-family:{theme.FONT_MONO};color:{theme.GREEN};font-size:10px;"
            "font-weight:700;padding-top:2px;"
        )
        lay.addWidget(num)
        col = QVBoxLayout()
        col.setSpacing(5)
        self.question = label(question, size=11.5, weight=600, wrap=True)
        col.addWidget(self.question)
        self.answer = QFrame()
        self.answer.setObjectName("Inset")
        al = QVBoxLayout(self.answer)
        al.setContentsMargins(9, 7, 9, 7)
        al.addWidget(label(answer, "Muted", size=10, wrap=True))
        self.answer.hide()
        col.addWidget(self.answer)
        self.toggle = make_button("查看答案", "Link")
        self.toggle.clicked.connect(self._toggle)
        col.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addLayout(col, 1)

    def _toggle(self):
        visible = not self.answer.isVisible()
        self.answer.setVisible(visible)
        self.toggle.setText("收起答案" if visible else "查看答案")


class RecapDialog(QDialog):
    """A lightweight 10-question recap built from today's screen summaries."""

    record_requested = Signal()

    def __init__(self, ctx, day: str, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.day = day
        self._busy = False
        self._payload: dict[str, Any] = {}
        self.setWindowTitle("每日总结 · 10 题回顾")
        self.setMinimumSize(720, 680)
        self.resize(760, 720)
        self.setStyleSheet(f"QDialog{{background:{theme.BG};}}")
        self._build()
        self.ctx.reports.recap_ready.connect(self._on_ready)
        self.ctx.reports.error.connect(self._on_error)
        cached = self.ctx.reports.latest_recap(day)
        if cached:
            self._render(cached)
            self._set_status_for(cached)
        else:
            self._generate(first=True)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 18)
        outer.setSpacing(12)

        top = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(label("每日总结", "H2", size=21, weight=680))
        self.subtitle = label("从今天的屏幕记录生成 10 道简单回顾题", "Muted", size=10)
        title_col.addWidget(self.subtitle)
        top.addLayout(title_col, 1)
        self.source_chip = Chip("准备中", "plain")
        top.addWidget(self.source_chip)
        from ..services.learning import knowledge, questions
        self.deck = questions(knowledge(self.ctx.db,self.day,daily=True))[:10]
        practice = make_button(f"今日练习 · {len(self.deck)} 题" if self.deck else "添加复习笔记", "Primary")
        practice.clicked.connect(self._practice)
        top.addWidget(practice)
        self.regen = make_button("重新生成", "Secondary", "refresh")
        self.regen.clicked.connect(self._regenerate)
        top.addWidget(self.regen)
        outer.addLayout(top)

        self.meta = label("", "Faint", size=9)
        outer.addWidget(self.meta)
        self.status = label("正在从今天的记录生成 10 道回顾题…", "Muted", size=10, wrap=True)
        outer.addWidget(self.status)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:0;}")
        self.container = QWidget()
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 0, 5, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.container)
        outer.addWidget(self.scroll, 1)

        foot = QHBoxLayout()
        self.privacy = label("只使用已分析的主题、摘要与证据文本，不读取原图；本地模式不联网。", "Faint", size=9, wrap=True)
        foot.addWidget(self.privacy, 1)
        close = make_button("关闭", "Secondary")
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        outer.addLayout(foot)

    def _practice(self):
        from .pages.coach import Quiz
        if self.deck:
            Quiz(self.ctx.db,self.deck,self).exec()
        else:
            main = self.window().parent()
            if hasattr(main,"main"):
                self.accept()
                main.main.navigate("review")
            else:
                self.status.setText("请在智能复习页添加知识点或补充笔记。")

    def _clear_cards(self):
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _render(self, payload: dict[str, Any]):
        self._payload = payload
        self._clear_cards()
        questions = payload.get("questions") or []
        view_stats = (
            f"{fmt_date_cn(self.day)} · "
            f"{int(payload.get('segments_count') or 0)} 段记录 · "
            f"学习 {fmt_hm(payload.get('study_sec') or 0)} · "
            f"娱乐/社交 {fmt_hm(payload.get('distraction_sec') or 0)}"
        )
        self.meta.setText(view_stats)
        if not questions:
            empty = EmptyState(
                "今天还没有可回顾的屏幕记录",
                "先点右上角“开始记录”，学迹会把当前窗口的学习、工作、娱乐内容都记录下来；"
                "也可以先让一个片段完成分析。",
                "开始记录",
            )
            empty.button.clicked.connect(self._request_record)
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            self.source_chip.setText("暂无数据")
            self.source_chip.set_kind("amber")
            self.status.setText("还没有可出题的内容；记录几分钟后再来。")
            self._busy = False
            self.regen.setEnabled(False)
            return
        for idx, item in enumerate(questions[:10], 1):
            self.list_layout.addWidget(
                RecapCard(idx, str(item.get("question") or ""), str(item.get("answer") or ""))
            )
        self.list_layout.addStretch(1)
        self.regen.setEnabled(True)
        self.scroll.verticalScrollBar().setValue(0)

    def _set_status_for(self, payload: dict[str, Any]):
        source = payload.get("source") or "local"
        if source == "ai":
            self.source_chip.setText("DEEPSEEK")
            self.source_chip.set_kind("blue")
            self.status.setText("DeepSeek 根据今天的屏幕摘要生成 · 10 道简单回顾")
        else:
            self.source_chip.setText("LOCAL")
            self.source_chip.set_kind("plain")
            self.status.setText("本地规则生成 · 10 道简单回顾；不调用云端")
        self._busy = False
        self.regen.setEnabled(bool(payload.get("questions")))

    def _generate(self, first: bool = False):
        if self._busy:
            return
        self._busy = True
        self.regen.setEnabled(False)
        self.status.setText("正在从今天的屏幕记录生成 10 道简单回顾…")
        payload = self.ctx.reports.generate_recap(self.day, use_ai=True)
        self._render(payload)
        if payload.get("pending"):
            self._busy = True
            self.regen.setEnabled(False)
            self.status.setText("已生成本地 10 题；DeepSeek 优化结果返回后会自动替换…")
        else:
            self._set_status_for(payload)

    def _regenerate(self):
        self._generate()

    def _on_ready(self, day: str, raw: str):
        if day != self.day:
            return
        try:
            payload = json.loads(raw)
        except Exception:
            return
        self._busy = False
        self._render(payload)
        self._set_status_for(payload)

    def _on_error(self, _message: str):
        if not self._busy:
            return
        self._busy = False
        self.regen.setEnabled(bool(self._payload.get("questions")))
        if self._payload.get("questions"):
            self.source_chip.setText("LOCAL")
            self.source_chip.set_kind("plain")
            self.status.setText("云端暂不可用，已保留本地 10 道回顾；可稍后重新生成。")
        else:
            self.status.setText("暂时无法生成回顾，请稍后重试。")

    def _request_record(self):
        self.record_requested.emit()
        self.ctx.start_recording()
        self.accept()
