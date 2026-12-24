from __future__ import annotations

import json

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ...db import day_of, now_ms
from ...utils import fmt_bytes, fmt_datetime, fmt_duration, fmt_hm, fmt_time, truncate
from .. import theme
from ..widgets import (
    Card,
    Chip,
    ConfirmDialog,
    EmptyState,
    IconWidget,
    RoundedImage,
    SectionHeader,
    label,
    make_button,
)
from .base import PageBase


def _local_session_summary(session: dict, segments: list[dict]) -> str:
    study = int(session.get("study_sec") or 0)
    if study <= 0:
        return "这段会话没有有效学习片段。"
    topics = []
    for seg in segments:
        t = (seg.get("topic") or "").strip()
        if t and t != "unknown" and t not in topics:
            topics.append(t)
    subject = session.get("title") or "这段学习"
    text = f"{subject}，有效学习 {fmt_duration(study)}，专注度 {session.get('focus_score', 0)}。"
    if topics:
        text += f"覆盖了{'、'.join(topics[:3])}。"
    distractions = int(session.get("distraction_sec") or 0)
    if distractions:
        text += f"中间有 {fmt_duration(distractions)} 的打断记录，可作为下次调整的线索。"
    return text


class SessionDetailPage(PageBase):
    title = "会话详情"
    subtitle = "查看这次学习的证据、判断依据与纠错入口"

    def __init__(self, ctx, main, parent=None):
        super().__init__(ctx, main, parent)
        self.session_id = ""
        self._build()
        ctx.reports.session_summary_ready.connect(self._on_summary)
        ctx.data_changed.connect(lambda day: self._refresh() if self.isVisible() and self.session_id else None)

    def _build(self):
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        back = make_button("", "Ghost", "arrow-left", height=30)
        back.setFixedWidth(30)
        back.clicked.connect(self.main.go_back)
        top.addWidget(back)
        self.date_label = label("", "Faint", size=10)
        top.addWidget(self.date_label)
        top.addStretch(1)
        self.correct_btn = make_button("修正主题", "Secondary", "settings")
        self.correct_btn.clicked.connect(self._correct_subject)
        self.not_study_btn = make_button("这不是学习", "DangerOutline")
        self.not_study_btn.clicked.connect(self._mark_not_study)
        top.addWidget(self.correct_btn)
        top.addWidget(self.not_study_btn)
        self.body.addLayout(top)

        self.title_label = label("会话", "H2", size=26, weight=650)
        self.body.addWidget(self.title_label)
        self.meta_label = label("", "Muted", size=11)
        self.body.addWidget(self.meta_label)

        self.metrics = QHBoxLayout()
        self.metrics.setSpacing(10)
        self.study_metric = self._metric("有效学习", "0m")
        self.focus_metric = self._metric("深度专注", "0m")
        self.break_metric = self._metric("打断", "0m")
        self.conf_metric = self._metric("置信度", "0%")
        for w in (self.study_metric, self.focus_metric, self.break_metric, self.conf_metric):
            self.metrics.addWidget(w, 1)
        self.body.addLayout(self.metrics)

        main_grid = QHBoxLayout()
        main_grid.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(14)
        self.summary_card = self._build_summary()
        left.addWidget(self.summary_card)
        self.evidence_card = self._build_evidence()
        left.addWidget(self.evidence_card)
        self.segments_card = self._build_segments()
        left.addWidget(self.segments_card)
        left.addStretch(1)
        main_grid.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(12)
        self.confidence_card = self._build_confidence()
        right.addWidget(self.confidence_card)
        self.reasons_card = self._build_reasons()
        right.addWidget(self.reasons_card)
        self.privacy_card = self._build_privacy()
        right.addWidget(self.privacy_card)
        right.addStretch(1)
        wrap = QWidget()
        wrap.setFixedWidth(330)
        wrap.setLayout(right)
        main_grid.addWidget(wrap, 0)
        self.body.addLayout(main_grid)
        self.body.addStretch(1)

    def _metric(self, key: str, value: str) -> Card:
        card = Card(13, 2)
        card.vbox.addWidget(label(key, "Faint", size=9))
        v = label(value, size=21, weight=700)
        v.setStyleSheet(f"font-family:{theme.FONT_MONO};font-size:21px;font-weight:700;")
        card.vbox.addWidget(v)
        card.v = v
        return card

    def _build_summary(self) -> Card:
        card = Card(20, 8)
        head = QHBoxLayout()
        star = QFrame()
        star.setFixedSize(20, 20)
        star.setStyleSheet(f"background:{theme.BLUE};border-radius:6px;")
        sl = QHBoxLayout(star)
        sl.setContentsMargins(5, 5, 5, 5)
        sl.addWidget(IconWidget("spark", "#FFFFFF", 10))
        head.addWidget(star)
        head.addWidget(label("这次学习", "H3", size=15))
        head.addStretch(1)
        self.summary_model = Chip("本地复盘", "plain")
        head.addWidget(self.summary_model)
        card.vbox.addLayout(head)
        self.summary_text = label("", size=13, wrap=True, color=theme.INK_2)
        self.summary_text.setMinimumHeight(48)
        card.vbox.addWidget(self.summary_text)
        foot = QHBoxLayout()
        self.summary_note = label("基于本地片段汇总，可生成更具体的 AI 复盘", "Faint", size=9)
        foot.addWidget(self.summary_note)
        foot.addStretch(1)
        self.ai_btn = make_button("生成 AI 复盘", "Secondary", "spark")
        self.ai_btn.clicked.connect(self._generate_summary)
        foot.addWidget(self.ai_btn)
        card.vbox.addLayout(foot)
        return card

    def _build_evidence(self) -> Card:
        card = Card(20, 8)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("证据帧", "来自本机截图缩略图，不上传原图"))
        head.addStretch(1)
        self.evidence_meta = label("", "Faint", size=9)
        head.addWidget(self.evidence_meta)
        card.vbox.addLayout(head)
        self.evidence_box = QHBoxLayout()
        self.evidence_box.setSpacing(10)
        card.vbox.addLayout(self.evidence_box)
        return card

    def _build_segments(self) -> Card:
        card = Card(20, 8)
        card.vbox.addWidget(SectionHeader("片段构成", "每一格代表一次 5 分钟分析"))
        self.segment_bar = QHBoxLayout()
        self.segment_bar.setSpacing(3)
        card.vbox.addLayout(self.segment_bar)
        self.segment_list = QVBoxLayout()
        self.segment_list.setSpacing(0)
        card.vbox.addLayout(self.segment_list)
        return card

    def _build_confidence(self) -> Card:
        card = Card(17, 7)
        card.vbox.addWidget(SectionHeader("数据置信度"))
        self.conf_value = label("0%", size=28, weight=700)
        self.conf_value.setStyleSheet(f"font-family:{theme.FONT_MONO};font-size:28px;font-weight:700;")
        card.vbox.addWidget(self.conf_value)
        self.conf_meter = QProgressBar()
        self.conf_meter.setRange(0, 100)
        self.conf_meter.setValue(0)
        self.conf_meter.setTextVisible(False)
        self.conf_meter.setFixedHeight(5)
        self.conf_meter.setStyleSheet(
            f"QProgressBar{{background:{theme.SURFACE_3};border:0;border-radius:3px;}}"
            f"QProgressBar::chunk{{background:{theme.GREEN};border-radius:3px;}}"
        )
        card.vbox.addWidget(self.conf_meter)
        self.conf_note = label("由模型置信度、证据数量与本地信号共同决定。", "Faint", size=9, wrap=True)
        card.vbox.addWidget(self.conf_note)
        return card

    def _build_reasons(self) -> Card:
        card = Card(17, 6)
        card.vbox.addWidget(SectionHeader("判断依据", "AI 必须指向画面中可见的内容"))
        self.reasons_box = QVBoxLayout()
        self.reasons_box.setSpacing(7)
        card.vbox.addLayout(self.reasons_box)
        return card

    def _build_privacy(self) -> Card:
        card = Card(16, 6)
        card.vbox.addWidget(SectionHeader("隐私记录"))
        self.privacy_rows = QVBoxLayout()
        self.privacy_rows.setSpacing(3)
        card.vbox.addLayout(self.privacy_rows)
        return card

    # ------------------------------------------------------------------ data
    def on_show(self, session_id: str | None = None, **kwargs):
        if session_id:
            self.session_id = session_id
        self._refresh()

    def refresh(self, **kwargs):
        self._refresh()

    def _refresh(self):
        if not self.session_id:
            return
        session = self.ctx.db.session(self.session_id)
        if not session:
            self.title_label.setText("会话已不存在")
            self.meta_label.setText("可能已被删除或修正分类")
            for layout in (self.evidence_box, self.segment_bar, self.segment_list, self.reasons_box, self.privacy_rows):
                _clear(layout)
            return
        segments = self.ctx.db.session_segments(self.session_id)
        self.date_label.setText(fmt_datetime(session.get("started_at")))
        self.title_label.setText(session.get("title") or "未命名学习")
        self.meta_label.setText(
            f"{fmt_datetime(session.get('started_at'))} – {fmt_time(session.get('ended_at'))} · "
            f"{len(segments)} 个片段 · {session.get('status') == 'active' and '进行中' or '已结束'}"
        )
        self.study_metric.v.setText(fmt_hm(session.get("study_sec", 0)))
        self.focus_metric.v.setText(fmt_hm(session.get("focused_sec", 0)))
        self.break_metric.v.setText(fmt_hm(session.get("distraction_sec", 0)))
        self.conf_metric.v.setText(f"{int(float(session.get('confidence') or 0) * 100)}%")
        summary = session.get("summary") or ""
        local = _local_session_summary(session, segments)
        self.summary_text.setText(summary or local)
        model = session.get("summary_model") or ""
        self.summary_model.setText("DEEPSEEK" if model else "本地复盘")
        self.summary_model.set_kind("blue" if model else "plain")
        self.summary_note.setText(
            "由 DeepSeek 基于本地片段摘要生成，不含截图" if model else "可生成更具体的 AI 复盘，只发送文本摘要"
        )
        self.ai_btn.setEnabled(bool(self.ctx.secrets.get_key()) and self.ctx.db.setting("analysis.mode", "vision") != "local")
        self._refresh_evidence(segments)
        self._refresh_segments(segments)
        self._refresh_confidence(session, segments)
        self._refresh_reasons(segments)
        self._refresh_privacy(segments)

    def _refresh_evidence(self, segments):
        _clear(self.evidence_box)
        rows = self.ctx.db.session_frames(self.session_id, 6)
        usable = [r for r in rows if r.get("thumb_path") and self.ctx.paths.resolve_safe(r["thumb_path"])]
        if not usable:
            ph = RoundedImage(210, 118, 8)
            ph.set_overlay("证据缩略图已按保留期清理")
            self.evidence_box.addWidget(ph)
            for _ in range(2):
                ph2 = RoundedImage(210, 118, 8)
                ph2.set_overlay("暂无更多证据")
                self.evidence_box.addWidget(ph2)
            self.evidence_meta.setText("0 张可用")
            return
        self.evidence_meta.setText(f"{len(usable)} 张 · 本地")
        for sample in usable[:3]:
            box = QWidget()
            lay = QVBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            img = RoundedImage(210, 118, 8)
            img.set_path(self.ctx.paths.resolve_safe(sample["thumb_path"]), width=420, height=236)
            lay.addWidget(img)
            meta = QHBoxLayout()
            meta.addWidget(label(fmt_time(sample.get("captured_at")), "Faint", size=8))
            meta.addStretch(1)
            meta.addWidget(label("已脱敏 · 本地", "Faint", size=8))
            lay.addLayout(meta)
            self.evidence_box.addWidget(box)
        self.evidence_box.addStretch(1)

    def _refresh_segments(self, segments):
        _clear(self.segment_bar)
        _clear(self.segment_list)
        total = max(1, sum(int(s.get("foreground_sec") or 0) for s in segments))
        for seg in segments:
            color = {
                "study": theme.GREEN, "work": theme.BLUE,
                "entertainment": "#C9736C", "social": "#C9736C", "other": "#C9736C",
            }.get(seg.get("activity_type"), "#C9C8BE")
            block = QFrame()
            block.setFixedHeight(9)
            block.setStyleSheet(f"background:{color};border-radius:3px;")
            block.setToolTip(
                f"{fmt_time(seg.get('started_at'))} · {seg.get('subject_raw') or '未分类'} · "
                f"{fmt_duration(seg.get('foreground_sec', 0))}"
            )
            self.segment_bar.addWidget(block, max(1, int(seg.get("foreground_sec") or 1)))
        for i, seg in enumerate(segments):
            row = QWidget()
            row.setMinimumHeight(42)
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 8, 0, 8)
            lay.setSpacing(9)
            t = label(fmt_time(seg.get("started_at")), "Faint", size=8)
            t.setFixedWidth(34)
            lay.addWidget(t)
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{theme.GREEN if seg.get('activity_type') == 'study' else theme.FAINT};font-size:7px;")
            lay.addWidget(dot)
            col = QVBoxLayout()
            col.setSpacing(1)
            title = seg.get("topic") or seg.get("summary") or "未命名片段"
            col.addWidget(label(truncate(str(title), 46), size=10.5, weight=600))
            meta = seg.get("subject_raw") or seg.get("app_name") or ""
            col.addWidget(label(f"{meta} · {fmt_duration(seg.get('foreground_sec', 0))}", "Faint", size=8.5))
            lay.addLayout(col, 1)
            if seg.get("status") == "inherited":
                lay.addWidget(Chip("延续", "plain"))
            lay.addWidget(label(f"{seg.get('focus_score', 0)}", size=10, weight=600))
            self.segment_list.addWidget(row)
            if i < len(segments) - 1:
                line = QFrame()
                line.setObjectName("Hr")
                line.setFixedHeight(1)
                self.segment_list.addWidget(line)

    def _refresh_confidence(self, session, segments):
        conf = float(session.get("confidence") or 0)
        self.conf_value.setText(f"{int(conf * 100)}%")
        self.conf_meter.setValue(int(conf * 100))
        evidence_count = len(_all_evidence(segments))
        if conf < 0.55:
            self.conf_note.setText("低于 0.55，这段默认不计入学习时长；请用下方纠错确认。")
        elif evidence_count < 2:
            self.conf_note.setText("证据不足，建议点开片段核对原画面。")
        else:
            self.conf_note.setText(f"由 {len(segments)} 个片段、{evidence_count} 条可见证据与本地信号共同决定。")

    def _refresh_reasons(self, segments):
        _clear(self.reasons_box)
        evidence = _all_evidence(segments)
        if not evidence:
            self.reasons_box.addWidget(label("还没有可核对的证据，可重试分析。", "Faint", size=9, wrap=True))
            return
        for item in evidence[:4]:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(7)
            tick = QLabel("✓")
            tick.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tick.setFixedSize(15, 15)
            tick.setStyleSheet(
                f"background:{theme.GREEN_SOFT};color:{theme.GREEN};border-radius:7px;font-size:8px;font-weight:700;"
            )
            lay.addWidget(tick, 0, Qt.AlignmentFlag.AlignTop)
            lay.addWidget(label(item, "Muted", size=9.5, wrap=True), 1)
            self.reasons_box.addWidget(row)

    def _refresh_privacy(self, segments):
        _clear(self.privacy_rows)
        frames = sum(int(s.get("uploaded_frames") or 0) for s in segments)
        byte_count = sum(int(s.get("upload_bytes") or 0) for s in segments)
        models = {s.get("model") for s in segments if s.get("model")}
        rows = [
            ("上传关键帧", f"{frames} 张"),
            ("上传体积", fmt_bytes(byte_count)),
            ("模型", "、".join(sorted(models)) if models else "未调用"),
            ("原始截图", "仅本机保留"),
        ]
        for k, v in rows:
            row = QHBoxLayout()
            row.addWidget(label(k, "Faint", size=9))
            row.addStretch(1)
            row.addWidget(label(v, size=9, weight=600))
            self.privacy_rows.addLayout(row)
        note = label(
            "只有被选中的关键帧会通过 HTTPS 发送给 DeepSeek；原图、缩略图和总结默认留在本机。",
            "Faint", size=8.5, wrap=True,
        )
        self.privacy_rows.addWidget(note)

    # ------------------------------------------------------------------ actions
    def _generate_summary(self):
        if not self.session_id:
            return
        self.ai_btn.setEnabled(False)
        self.ai_btn.setText("生成中…")
        ok = self.ctx.reports.generate_session_summary(self.session_id)
        if not ok:
            self.ctx.banner.emit("未配置 DeepSeek Key 或当前为纯本地模式。", "warn")
            self.ai_btn.setEnabled(True)
            self.ai_btn.setText("生成 AI 复盘")
            return
        QTimer.singleShot(40_000, self._reset_ai_btn)

    def _reset_ai_btn(self):
        self.ai_btn.setEnabled(True)
        self.ai_btn.setText("生成 AI 复盘")

    def _on_summary(self, session_id: str, _summary: str):
        if session_id == self.session_id:
            self._reset_ai_btn()
            self._refresh()

    def _correct_subject(self):
        if not self.session_id:
            return
        session = self.ctx.db.session(self.session_id)
        if not session:
            return
        names = [s["name"] for s in self.ctx.db.subjects()]
        current = session.get("title", "").split("·")[0].strip() or "未分类"
        text, ok = QInputDialog.getItem(self, "修正主题", "这段学习属于哪个主题？", names, 0, True)
        if not ok or not text.strip():
            return
        segments = self.ctx.db.session_segments(self.session_id)
        for seg in segments:
            if seg["activity_type"]=="study":
                self.ctx.db.correct_segment(seg["id"], "subject_raw", text.strip())
        day = session.get("local_day") or day_of(now_ms())
        self.ctx.sessions.rebuild_day(day)
        self.ctx.data_changed.emit(day)
        self.ctx.banner.emit("已修正主题，统计已重算。", "info")
        self._refresh()

    def _mark_not_study(self):
        if not self.session_id:
            return
        session = self.ctx.db.session(self.session_id)
        if not session:
            return
        ok = ConfirmDialog.ask(
            self, "这不是学习？",
            "这段会话中的所有片段将从学习时长中移除，并重算当天统计。原始截图仍按保留期处理。",
            "从学习中移除", danger=True,
        )
        if not ok:
            return
        segments = self.ctx.db.session_segments(self.session_id)
        from ...services.learning import revise
        revise(self.ctx.db, [seg["id"] for seg in segments if seg.get("activity_type")=="study"], "other")
        day = session.get("local_day") or day_of(now_ms())
        self.ctx.sessions.rebuild_day(day)
        self.ctx.data_changed.emit(day)
        self.ctx.banner.emit("已移出学习统计，原始片段仍可在时间线查看。", "info")
        self.main.navigate("timeline")


def _all_evidence(segments) -> list[str]:
    out = []
    for seg in segments:
        try:
            values = json.loads(seg.get("evidence_json") or "[]")
        except Exception:
            values = []
        for v in values:
            text = str(v).strip()
            if text and text not in out:
                out.append(text)
    return out


def _clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            _clear(item.layout())
