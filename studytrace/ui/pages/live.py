from __future__ import annotations

import datetime as dt
import json

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ...db import day_of, now_ms
from ...utils import fmt_clock, fmt_duration, fmt_hm, fmt_time, truncate
from .. import theme
from ..widgets import (
    Card,
    Chip,
    EmptyState,
    IconWidget,
    RoundedImage,
    SectionHeader,
    label,
    make_button,
)
from .base import PageBase


class LivePage(PageBase):
    title = "实时监测"
    subtitle = "当前窗口、关键帧与 DeepSeek 观察；数据只在本机排队"

    def __init__(self, ctx, main, parent=None):
        super().__init__(ctx, main, parent)
        self._preview_data = b""
        self._preview_title = ""
        self._last_refresh = 0.0
        self._monitor_start_ms = 0
        self._privacy_reason = ""
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._build()
        ctx.capture_preview.connect(self._on_preview)
        ctx.capture.privacy_skipped.connect(self._on_privacy_skip)
        ctx.data_changed.connect(lambda day: self._refresh() if self.isVisible() else None)
        ctx.monitor_changed.connect(self._on_monitor_state)
        ctx.analysis_changed.connect(lambda _: self._refresh_ai_state() if self.isVisible() else None)

    def _on_monitor_state(self, state: dict):
        if not self.isVisible():
            return
        self._apply_monitor_state(state)
        if state.get("state") in {"monitoring", "starting"}:
            if not self._monitor_start_ms:
                window_start = int(self.ctx.segments.current_window_start or 0)
                self._monitor_start_ms = window_start if window_start > 0 else now_ms()
        elif state.get("state") in {"off", "paused", "locked", "suspended"}:
            self._monitor_start_ms = 0
        self._update_session()

    def _on_privacy_skip(self, reason: str):
        if not self.isVisible() or not reason:
            return
        self._privacy_reason = reason
        if reason == "self_window":
            self.upload_state.setText("学迹窗口在前台 · 已跳过采集；切到学习窗口后自动继续")
        elif reason.startswith("sensitive") or reason.startswith("rule"):
            self.upload_state.setText("隐私窗口 · 已跳过，不会截图或上传")
        else:
            self.upload_state.setText(f"已跳过：{reason}")
        self.upload_state.setStyleSheet(f"color:{theme.AMBER};font-size:10px;font-weight:600;")

    # ------------------------------------------------------------------ build
    def _build(self):
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(label("正在发生的学习证据", "H2", size=23, weight=650))
        top.addStretch(1)
        self.analyze_btn = make_button("立即分析", "Secondary", "spark")
        self.analyze_btn.clicked.connect(self._analyze_now)
        top.addWidget(self.analyze_btn)
        self.body.addLayout(top)

        grid = QHBoxLayout()
        grid.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(12)
        self.preview_card = self._build_preview()
        left.addWidget(self.preview_card)
        self.bottom_cards = QHBoxLayout()
        self.bottom_cards.setSpacing(10)
        self.window_card = self._small_info("当前窗口", "尚未采集", "活动窗口与标题")
        self.local_card = self._small_info("本地处理", "等待画面", "截图、缩略图与遮罩")
        self.queue_card = self._small_info("AI 队列", "空闲", "每 5 分钟一段")
        for card in (self.window_card, self.local_card, self.queue_card):
            self.bottom_cards.addWidget(card)
        left.addLayout(self.bottom_cards)
        left.addStretch(1)
        grid.addLayout(left, 1)

        self.right = QVBoxLayout()
        self.right.setSpacing(12)
        self.right.setContentsMargins(0, 0, 0, 0)
        self.timer_card = self._build_timer()
        self.right.addWidget(self.timer_card)
        self.obs_card = self._build_observations()
        self.right.addWidget(self.obs_card)
        right_wrap = QWidget()
        right_wrap.setFixedWidth(344)
        right_wrap.setLayout(self.right)
        grid.addWidget(right_wrap, 0)
        self.body.addLayout(grid)
        self.body.addStretch(1)

    def _build_preview(self) -> Card:
        card = Card(0, 0)
        head = QWidget()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 12, 16, 11)
        hl.setSpacing(8)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{theme.GREEN};font-size:9px;")
        hl.addWidget(dot)
        hl.addWidget(label("实时画面", "H3", size=14))
        self.preview_meta = label("本机预览 · 等待第一帧", "Faint", size=9)
        hl.addWidget(self.preview_meta)
        hl.addStretch(1)
        self.mask_chip = Chip("仅本机", "green")
        hl.addWidget(self.mask_chip)
        self.mask_btn = make_button("隐私遮罩", "Tiny", "eye-off")
        self.mask_btn.clicked.connect(self._toggle_mask)
        hl.addWidget(self.mask_btn)
        card.vbox.addWidget(head)
        body = QWidget()
        body.setStyleSheet(f"background:{theme.INK};")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 16, 16, 14)
        bl.setSpacing(10)
        self.preview = RoundedImage(680, 340, 9)
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        bl.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        cap = QHBoxLayout()
        cap.setContentsMargins(2, 0, 2, 0)
        self.preview_caption = label("本机处理中 · 截图不会离开设备，除非你启用视觉分析", size=9, color="#A7B5AE")
        cap.addWidget(self.preview_caption)
        cap.addStretch(1)
        self.preview_time = label("--:--", size=9, color="#73837A")
        self.preview_time.setStyleSheet("font-family:'Cascadia Code';font-size:9px;color:#73837A;")
        cap.addWidget(self.preview_time)
        bl.addLayout(cap)
        self.thumbs = QHBoxLayout()
        self.thumbs.setSpacing(7)
        bl.addLayout(self.thumbs)
        card.vbox.addWidget(body)
        caption = QWidget()
        cl = QHBoxLayout(caption)
        cl.setContentsMargins(16, 9, 16, 9)
        self.upload_state = label("等待第一帧", size=10, weight=600, color=theme.GREEN)
        cl.addWidget(self.upload_state)
        cl.addStretch(1)
        self.next_analysis = label("", "Faint", size=9)
        cl.addWidget(self.next_analysis)
        card.vbox.addWidget(caption)
        return card

    def _build_timer(self) -> QFrame:
        card = QFrame()
        card.setObjectName("DarkCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(3)
        top = QHBoxLayout()
        top.addWidget(label("当前学习", size=10, color="#B9C7C0"))
        top.addStretch(1)
        self.focus_chip = Chip("等待中", "plain")
        self.focus_chip.setStyleSheet(
            "background:rgba(255,255,255,.09);color:#D6E8E1;border-radius:11px;padding:0 8px;"
            "font-size:9px;font-weight:600;"
        )
        top.addWidget(self.focus_chip)
        lay.addLayout(top)
        self.session_title = label("还没有进入会话", size=12, color="#F1EFE6", weight=600)
        lay.addWidget(self.session_title)
        self.timer_label = label("00:00", size=40, weight=600, color="#F6F3E9")
        self.timer_label.setStyleSheet(
            f"font-family:{theme.FONT_MONO};font-size:40px;font-weight:600;letter-spacing:-1px;color:#F6F3E9;"
        )
        lay.addWidget(self.timer_label)
        self.timer_meta = label("开始学习后自动计时", size=9, color="#92A19A")
        lay.addWidget(self.timer_meta)
        buttons = QHBoxLayout()
        buttons.setSpacing(7)
        self.pause_btn = make_button("暂停 10 分钟", "Secondary", "pause")
        self.pause_btn.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,.10);color:#F2F0E8;border:1px solid rgba(255,255,255,.14);}"
        )
        self.pause_btn.clicked.connect(lambda: self.ctx.pause_monitoring(10))
        self.resume_btn = make_button("恢复监测", "Primary", "play")
        self.resume_btn.setStyleSheet(f"QPushButton{{background:{theme.GREEN};color:white;}}")
        self.resume_btn.clicked.connect(self.ctx.resume_monitoring)
        self.resume_btn.hide()
        buttons.addWidget(self.pause_btn)
        buttons.addWidget(self.resume_btn)
        lay.addLayout(buttons)
        return card

    def _build_observations(self) -> Card:
        card = Card(16, 8)
        head = QHBoxLayout()
        star = QFrame()
        star.setFixedSize(20, 20)
        star.setStyleSheet(f"background:{theme.BLUE};border-radius:6px;")
        sl = QHBoxLayout(star)
        sl.setContentsMargins(5, 5, 5, 5)
        sl.addWidget(IconWidget("spark", "#FFFFFF", 10))
        head.addWidget(star)
        head.addWidget(label("DeepSeek 观察", "H3", size=13))
        head.addStretch(1)
        self.obs_count = label("", "Faint", size=9)
        head.addWidget(self.obs_count)
        card.vbox.addLayout(head)
        self.obs_box = QVBoxLayout()
        self.obs_box.setSpacing(0)
        card.vbox.addLayout(self.obs_box)
        return card

    def _small_info(self, title: str, value: str, sub: str) -> Card:
        card = Card(13, 2)
        card.vbox.addWidget(label(title, "Faint", size=9))
        v = label(value, size=12, weight=650)
        card.vbox.addWidget(v)
        s = label(sub, "Faint", size=8.5)
        card.vbox.addWidget(s)
        card._value = v
        card._sub = s
        return card

    # ------------------------------------------------------------------ update
    def on_show(self, **kwargs):
        self._refresh()
        latest = self.ctx.db.recent_samples_with_thumbs(1)
        if latest and latest[0].get("thumb_path"):
            path = self.ctx.paths.resolve_safe(latest[0]["thumb_path"])
            if path:
                self.preview.set_path(path, width=1360, height=680)
                self.preview_meta.setText(f"{latest[0].get('app_name') or ''} · 本机预览")
                self.preview_time.setText(fmt_time(latest[0].get("captured_at")))

    def _refresh(self):
        if not self.isVisible():
            return
        state = self.ctx.capture.current_status()
        self._apply_monitor_state(state)
        self._refresh_thumbs()
        self._refresh_observations()
        self._refresh_ai_state()
        sample = self.ctx.db.last_sample()
        if sample:
            self.window_card._value.setText(truncate(sample.get("app_name") or "未知应用", 14))
            self.window_card._sub.setText(truncate(sample.get("window_title") or "无标题", 28))
            local_sub = "截图、缩略图已写入本地"
            if sample.get("thumb_path"):
                local_sub = "缩略图已生成 · 关键帧按需上传"
            self.local_card._value.setText("本地已保存")
            self.local_card._sub.setText(local_sub)
        q = state.get("state")
        self.queue_card._value.setText("空闲" if q not in {"monitoring", "starting"} else "运行中")
        analysis = self.ctx.analysis._state()
        self.queue_card._sub.setText(
            f"{analysis['queue'].get('queued', 0)} 段排队 · {analysis['active']} 个请求"
        )
        self._update_session()
        self._update_next_analysis()

    def _refresh_thumbs(self):
        while self.thumbs.count():
            item = self.thumbs.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = list(reversed(self.ctx.db.recent_samples_with_thumbs(6)))
        if not rows:
            for _ in range(6):
                ph = RoundedImage(100, 52, 6)
                self.thumbs.addWidget(ph)
            return
        for sample in rows[-6:]:
            box = QWidget()
            lay = QVBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(2)
            r = RoundedImage(100, 52, 6)
            if sample.get("thumb_path"):
                path = self.ctx.paths.resolve_safe(sample["thumb_path"])
                if path:
                    r.set_path(path, width=220, height=110)
            lay.addWidget(r)
            t = label(fmt_time(sample.get("captured_at")), size=8, color="#7C8C84")
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(t)
            self.thumbs.addWidget(box)

    def _update_session(self):
        session = self.ctx.sessions.active_session()
        if session:
            title = session.get("title") or "未命名学习"
            self.session_title.setText(truncate(title, 22))
            self.focus_chip.setText(f"专注 {session.get('focus_score', 0)}")
            self.timer_meta.setText(
                f"{fmt_time(session.get('started_at'))} 开始 · 学习 {fmt_hm(session.get('study_sec', 0))}"
            )
            self._current_start = int(session.get("started_at") or now_ms())
            self._timer.setProperty("session", True)
            return
        state = self.ctx.capture.current_status()
        if state.get("enabled") and not state.get("paused") and state.get("state") not in {"off", "locked", "suspended"}:
            if not self._monitor_start_ms:
                window_start = int(self.ctx.segments.current_window_start or 0)
                self._monitor_start_ms = window_start if window_start > 0 else now_ms()
            self.session_title.setText("本次监测已开始")
            self.focus_chip.setText("待分析")
            if self._privacy_reason == "self_window":
                self.timer_meta.setText("学迹在前台 · 切到学习窗口后才采集")
            else:
                self.timer_meta.setText("计时从开始监测起 · 每 5 分钟确认学习时长")
            self._current_start = self._monitor_start_ms
            self._timer.setProperty("session", False)
        else:
            self.session_title.setText("还没有进入会话")
            self.focus_chip.setText("等待中")
            self.timer_meta.setText("开始监测后自动计时")
            self._current_start = 0

    def _tick(self):
        if not self.isVisible():
            return
        start = getattr(self, "_current_start", 0)
        if start:
            self.timer_label.setText(fmt_clock((now_ms() - start) / 1000))
        else:
            self.timer_label.setText("00:00")
        if now_ms() - self._last_refresh > 20_000:
            self._last_refresh = now_ms()
            self._refresh_ai_state()

    def _apply_monitor_state(self, state: dict):
        s = state.get("state")
        if s == "paused":
            self.pause_btn.hide()
            self.resume_btn.show()
            self.mask_chip.setText("已暂停")
            self.mask_chip.set_kind("amber")
            self.upload_state.setText("已暂停 · 屏幕不会被记录")
            self.upload_state.setStyleSheet(f"color:{theme.MUTED};font-size:10px;font-weight:600;")
        elif s == "monitoring":
            self.pause_btn.show()
            self.resume_btn.hide()
            self.mask_chip.setText("仅本机" if not state.get("privacy_mask") else "遮罩中")
            self.mask_chip.set_kind("green" if not state.get("privacy_mask") else "amber")
            self.upload_state.setText("本机处理中 · 截图默认只保留 7 天")
            self.upload_state.setStyleSheet(f"color:{theme.GREEN};font-size:10px;font-weight:600;")
        else:
            self.pause_btn.show()
            self.resume_btn.hide()
            self.mask_chip.setText(state.get("label", "未开启"))
            self.mask_chip.set_kind("plain")
            self.upload_state.setText(state.get("label", "未开启"))
            self.upload_state.setStyleSheet(f"color:{theme.MUTED};font-size:10px;font-weight:600;")
        self.mask_btn.setText("关闭遮罩" if state.get("privacy_mask") else "隐私遮罩")
        self.preview.set_blurred(bool(state.get("privacy_mask")))

    def _refresh_ai_state(self):
        state = self.ctx.analysis._state()
        label_text = {
            "running": "分析中" if state["active"] else "排队中",
            "no_key": "未配置 Key",
            "local_mode": "纯本地",
            "ai_disabled": "AI 已暂停",
            "circuit": "服务熔断",
            "budget": "预算用尽",
            "consent_required": "未同意上传",
            "privacy_mask": "遮罩中",
        }.get(state["state"], "等待中")
        self.obs_count.setText(f"{state['queue'].get('queued', 0)} 待处理 · {label_text}")
        if state["state"] in {"no_key", "circuit", "budget", "consent_required", "privacy_mask"}:
            self.upload_state.setText(
                {"no_key": "未配置 Key · 片段只在本机排队", "circuit": "AI 服务熔断中 · 采集继续",
                 "budget": "今日 AI 预算已用尽 · 采集继续",
                 "consent_required": "未同意云端传输 · 仅本地记录",
                 "privacy_mask": "隐私遮罩 · 仅本地记录"}.get(state["state"], "")
            )
            self.upload_state.setStyleSheet(f"color:{theme.AMBER};font-size:10px;font-weight:600;")
        self.next_analysis.setText(self._next_analysis_text(state))

    def _update_next_analysis(self):
        self.next_analysis.setText(self._next_analysis_text(self.ctx.analysis._state()))

    def _next_analysis_text(self, state: dict):
        if self.ctx.capture.privacy_mask:
            return "遮罩开启 · 不上传"
        if state["state"] in {"no_key", "local_mode", "ai_disabled", "circuit", "budget",
                              "consent_required", "privacy_mask"}:
            return "仅本地记录"
        if state["active"]:
            return "DeepSeek 请求中…"
        nxt = self.ctx.segments.current_window_start + int(
            self.ctx.db.setting("analysis.interval_sec", 300)
        ) * 1000
        return f"下次分析 {fmt_time(nxt)}"

    def _refresh_observations(self):
        while self.obs_box.count():
            item = self.obs_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = self.ctx.db.recent_segments(7)
        if not rows:
            self.obs_box.addWidget(EmptyState("还没有观察记录", "第一段 5 分钟分析完成后会出现在这里。", icon_name="spark"))
            return
        for seg in rows:
            row = QWidget()
            row.setMinimumHeight(48)
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 9, 0, 9)
            lay.setSpacing(9)
            time = label(fmt_time(seg.get("started_at")), "Faint", size=8)
            time.setFixedWidth(38)
            time.setStyleSheet(
                f"font-family:{theme.FONT_MONO};font-size:8px;color:{theme.FAINT};padding-top:2px;"
            )
            lay.addWidget(time, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(2)
            status = seg.get("status")
            title_text = "待确认" if seg.get("model")=="local-unknown" else seg.get("topic") or seg.get("subject_raw") or "等待分析"
            if status in {"queued", "running"}:
                title_text = "正在等待分析…"
            elif status == "local_only":
                title_text = "仅本地记录"
            elif status == "failed" or status == "invalid_json":
                title_text = "分析失败，可重试"
            title = label(truncate(title_text, 24), size=11, weight=600)
            col.addWidget(title)
            summary = seg.get("summary") or ""
            if status in {"queued", "running"}:
                summary = "已在本机排队，不会上传未选中的画面。"
            elif status == "local_only":
                summary = "隐私遮罩或纯本地模式：画面与分析都不会上传。"
            elif status in {"failed", "invalid_json"}:
                summary = seg.get("error_message") or "可前往设置重试失败任务。"
            if summary:
                sl = label(truncate(summary, 80), "Muted", size=9.5, wrap=True)
                col.addWidget(sl)
            chips = QHBoxLayout()
            chips.setSpacing(4)
            activity = seg.get("activity_type")
            if activity == "study":
                chips.addWidget(Chip("学习", "green"))
            elif activity == "entertainment":
                chips.addWidget(Chip("娱乐", "red"))
            elif activity == "social":
                chips.addWidget(Chip("社交", "amber"))
            elif seg.get("status") in {"success", "inherited"}:
                chips.addWidget(Chip("已分析", "blue"))
            if seg.get("status") == "inherited":
                chips.addWidget(Chip("延续判断", "plain"))
            if seg.get("status") in {"queued", "running"}:
                chips.addWidget(Chip("排队", "amber"))
            if (
                seg.get("status") in {"success", "inherited"}
                and not seg.get("is_sensitive") and activity in {"entertainment", "social"}
            ):
                study_btn = make_button("其实在学习", "Link")
                study_btn.clicked.connect(
                    lambda _=False, sid=seg.get("id"): self.ctx.confirm_segment_as_study(sid)
                )
                chips.addWidget(study_btn)
            if not seg.get("is_sensitive") and seg.get("status") in {"success", "inherited"} and float(seg.get("confidence") or 0) < 0.55:
                chips.addWidget(Chip("不确定", "amber"))
                confirm = make_button("确认学习", "Link")
                confirm.clicked.connect(
                    lambda _=False, sid=seg.get("id"): self.ctx.confirm_segment_as_study(sid)
                )
                chips.addWidget(confirm)
            if seg.get("status") in {"failed", "invalid_json"}:
                retry = make_button("重试失败任务", "Link")
                retry.clicked.connect(lambda _=False: self.ctx.retry_failed())
                chips.addWidget(retry)
            chips.addStretch(1)
            col.addLayout(chips)
            lay.addLayout(col, 1)
            self.obs_box.addWidget(row)
            line = QFrame()
            line.setObjectName("Hr")
            line.setFixedHeight(1)
            self.obs_box.addWidget(line)

    def _on_preview(self, data: bytes, title: str):
        self._preview_data = data
        self._privacy_reason = ""
        self.preview.set_bytes(data)
        self.preview_meta.setText(f"{truncate(title or '当前窗口', 38)} · 本机预览")
        self.preview_time.setText(dt.datetime.now().strftime("%H:%M:%S"))
        if self.ctx.capture.privacy_mask:
            self.preview.set_blurred(True)

    def _toggle_mask(self):
        state = self.ctx.toggle_privacy_mask()
        self.preview.set_blurred(state)
        self.mask_btn.setText("关闭遮罩" if state else "隐私遮罩")
        self.mask_chip.setText("遮罩中" if state else "仅本机")
        self.mask_chip.set_kind("amber" if state else "green")
        self.preview.set_overlay("隐私遮罩已开启 · 本地仍会记录" if state else "")
        self._refresh_ai_state()

    def _analyze_now(self):
        self.ctx.analyze_now()
        self.analyze_btn.setEnabled(False)
        self.analyze_btn.setText("已提交…")
        QTimer.singleShot(4500, self._reset_analyze_button)

    def _reset_analyze_button(self):
        self.analyze_btn.setEnabled(True)
        self.analyze_btn.setText("立即分析")
