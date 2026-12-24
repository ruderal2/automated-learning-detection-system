from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ... import win32
from ...services.deepseek import DeepSeekClient
from ...services.prompts import PROMPT_VERSION, SYSTEM_PROMPT
from ...utils import fmt_bytes, fmt_duration, fmt_relative
from ...version import __version__
from .. import theme
from ..widgets import (
    Card,
    Chip,
    KVRow,
    SectionHeader,
    ToggleSwitch,
    label,
    make_button,
)
from .base import PageBase


class ModeCard(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, title: str, desc: str, tag: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("ModeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(108)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(3)
        self.title = label(title, size=11.5, weight=650)
        lay.addWidget(self.title)
        self.desc = label(desc, "Muted", size=9, wrap=True)
        self.desc.setMinimumHeight(28)
        lay.addWidget(self.desc)
        self.tag = label(tag, size=8.5, weight=600, color=theme.GREEN)
        self.tag.setMinimumHeight(16)
        lay.addWidget(self.tag)
        self.set_selected(False)

    def set_selected(self, selected: bool):
        self.selected = selected
        if selected:
            self.setStyleSheet(
                f"QFrame#ModeCard{{border:1px solid {theme.GREEN};background:{theme.GREEN_TINT};border-radius:10px;}}"
            )
        else:
            self.setStyleSheet(
                f"QFrame#ModeCard{{border:1px solid {theme.LINE};background:{theme.SURFACE};border-radius:10px;}}"
            )

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(event)


class SettingsPage(PageBase):
    title = "设置"
    subtitle = "DeepSeek 连接、采集边界与性能诊断"

    def __init__(self, ctx, main, parent=None):
        super().__init__(ctx, main, parent)
        self._tab = 0
        self._loading = False
        self._test_client: DeepSeekClient | None = None
        self._build()
        ctx.analysis_changed.connect(lambda _: self._refresh_usage() if self.isVisible() else None)
        self._mem_timer = QTimer(self)
        self._mem_timer.setInterval(5000)
        self._mem_timer.timeout.connect(self._refresh_memory)
        self._mem_timer.start()

    def _build(self):
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(label("设置与诊断", "H2", size=23, weight=650))
        top.addStretch(1)
        self.save_btn = make_button("保存设置", "Primary", "check", icon_color="#FFFFFF")
        self.save_btn.clicked.connect(self._save)
        top.addWidget(self.save_btn)
        self.body.addLayout(top)

        main_row = QHBoxLayout()
        main_row.setSpacing(16)
        nav = Card(8, 3)
        nav.setFixedWidth(188)
        self.nav_buttons = []
        for i, (key, text, icon_name) in enumerate(
            (("ai", "AI 与 DeepSeek", "spark"), ("capture", "采集与频率", "activity"),
             ("privacy", "隐私与上传", "shield"), ("diagnostics", "诊断与内存", "memory"))
        ):
            btn = make_button(text, "Nav", icon_name)
            btn.setCheckable(True)
            btn.setChecked(i == 0)
            btn.clicked.connect(lambda _=False, idx=i: self._switch_tab(idx))
            nav.vbox.addWidget(btn)
            self.nav_buttons.append(btn)
        nav.vbox.addStretch(1)
        main_row.addWidget(nav)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_ai_tab())
        self.stack.addWidget(self._build_capture_tab())
        self.stack.addWidget(self._build_privacy_tab())
        self.stack.addWidget(self._build_diag_tab())
        main_row.addWidget(self.stack, 1)

        right = QVBoxLayout()
        right.setSpacing(12)
        self.usage_card = self._build_usage()
        right.addWidget(self.usage_card)
        self.privacy_note = Card(14, 6)
        self.privacy_note.vbox.addWidget(label("数据边界", "H3", size=12))
        note = label(
            "视觉模式会发送 1-2 张关键帧到 DeepSeek；文本模式只发送窗口元数据。"
            "纯本地模式不调用任何云端 AI。原图默认保留 7 天，关键帧 30 天。",
            "Muted", size=9, wrap=True,
        )
        self.privacy_note.vbox.addWidget(note)
        link = make_button("查看隐私与权限", "Link", "arrow-right")
        link.clicked.connect(lambda: self.main.navigate("privacy"))
        self.privacy_note.vbox.addWidget(link)
        right.addWidget(self.privacy_note)
        right.addStretch(1)
        right_wrap = QWidget()
        right_wrap.setFixedWidth(286)
        right_wrap.setLayout(right)
        main_row.addWidget(right_wrap)
        self.body.addLayout(main_row)
        self.body.addStretch(1)

    # ------------------------------------------------------------------ tabs
    def _build_ai_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        conn = Card(18, 8)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("DeepSeek 连接", "Key 只保存在 Windows DPAPI 加密文件"))
        head.addStretch(1)
        self.conn_status = Chip("未检测", "plain")
        head.addWidget(self.conn_status)
        conn.vbox.addLayout(head)
        conn.vbox.addWidget(label("API Key", "Faint", size=10))
        row = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("sk-…（留空则不修改；已保存的 Key 不会显示）")
        row.addWidget(self.key_edit, 1)
        self.show_key_btn = make_button("显示", "Tiny")
        self.show_key_btn.clicked.connect(self._toggle_key)
        self.test_btn = make_button("测试连接", "Secondary")
        self.test_btn.clicked.connect(self._test_connection)
        self.clear_key_btn = make_button("清除", "Tiny")
        self.clear_key_btn.clicked.connect(self._clear_key)
        row.addWidget(self.show_key_btn)
        row.addWidget(self.test_btn)
        row.addWidget(self.clear_key_btn)
        conn.vbox.addLayout(row)
        self.conn_hint = label("", "Faint", size=9, wrap=True)
        conn.vbox.addWidget(self.conn_hint)
        fields = QHBoxLayout()
        fields.setSpacing(8)
        left = QVBoxLayout(); left.setSpacing(2)
        left.addWidget(label("视觉模型", "Faint", size=10))
        self.vision_model = QComboBox(); self.vision_model.setEditable(True)
        self.vision_model.addItems(["deepseek-flash", "deepseek-chat", "deepseek-vl2"])
        left.addWidget(self.vision_model)
        fields.addLayout(left, 1)
        mid = QVBoxLayout(); mid.setSpacing(2)
        mid.addWidget(label("文本模型", "Faint", size=10))
        self.text_model = QComboBox(); self.text_model.setEditable(True)
        self.text_model.addItems(["deepseek-chat", "deepseek-reasoner", "deepseek-flash"])
        mid.addWidget(self.text_model)
        fields.addLayout(mid, 1)
        conn.vbox.addLayout(fields)
        conn.vbox.addWidget(label("Base URL", "Faint", size=10))
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("https://api.deepseek.com")
        conn.vbox.addWidget(self.base_url)
        lay.addWidget(conn)

        mode_card = Card(18, 8)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("分析模式", "决定什么会离开本机"))
        head.addStretch(1)
        self.mode_chip = Chip("视觉模式", "green")
        head.addWidget(self.mode_chip)
        mode_card.vbox.addLayout(head)
        self.mode_cards: dict[str, ModeCard] = {}
        modes = QHBoxLayout()
        modes.setSpacing(8)
        for key, title, desc, tag in (
            ("vision", "视觉模式", "关键帧 + 元数据发送给 DeepSeek，识别最准。", "上传 1-3 张 / 5 分钟"),
            ("text", "省流模式", "只发送窗口元数据，不上传图片，主题识别较弱。", "不上传图片"),
            ("local", "纯本地模式", "只做本地规则与统计，不调用云端 AI。", "零云端"),
        ):
            card = ModeCard(key, title, desc, tag)
            card.clicked.connect(self._select_mode)
            self.mode_cards[key] = card
            modes.addWidget(card, 1)
        mode_card.vbox.addLayout(modes)
        self.cloud_consent = ToggleSwitch(False)
        self._toggle_row(
            mode_card, "同意向 DeepSeek 发送数据",
            "视觉模式发送关键帧与元数据，省流模式只发送窗口元数据。可随时关闭。",
            self.cloud_consent,
        )
        self.local_media_toggle = ToggleSwitch(True)
        self._toggle_row(
            mode_card, "本地娱乐/游戏识别",
            "不调用云端，按应用与窗口规则识别短视频、游戏、音乐、社交；计入打断时长。",
            self.local_media_toggle,
        )
        self.preview_toggle = self._toggle_row(
            mode_card, "上传前确认", "每段上传前弹出预览，更安全但会打断自动分析。"
        )
        self.summary_toggle = self._toggle_row(
            mode_card, "生成会话/周报叙事", "只发送本地聚合文本，不发送截图。"
        )
        lay.addWidget(mode_card)

        perf = Card(18, 8)
        perf.vbox.addWidget(SectionHeader("速度、频率与预算", "修改后立即生效；先保证不打扰，再控制成本"))
        grid = QHBoxLayout(); grid.setSpacing(10)
        col = QVBoxLayout(); col.setSpacing(2)
        col.addWidget(label("分析片段长度", "Faint", size=10))
        self.interval_combo = QComboBox()
        for text, sec in (("每 5 分钟 · 推荐", 300), ("每 10 分钟 · 省流", 600), ("每 3 分钟 · 更细", 180)):
            self.interval_combo.addItem(text, sec)
        col.addWidget(self.interval_combo)
        grid.addLayout(col, 1)
        col2 = QVBoxLayout(); col2.setSpacing(2)
        col2.addWidget(label("关键帧质量", "Faint", size=10))
        self.quality_combo = QComboBox()
        self.quality_combo.addItem("快速 · 896px / 1 帧", "fast")
        self.quality_combo.addItem("均衡 · 1152px / 2 帧", "balanced")
        self.quality_combo.addItem("清晰 · 1280px / 3 帧", "clear")
        col2.addWidget(self.quality_combo)
        grid.addLayout(col2, 1)
        col3 = QVBoxLayout(); col3.setSpacing(2)
        col3.addWidget(label("每日 token 预算", "Faint", size=10))
        self.budget_spin = QSpinBox()
        self.budget_spin.setRange(1000, 20_000_000)
        self.budget_spin.setSingleStep(50_000)
        self.budget_spin.setGroupSeparatorShown(True)
        col3.addWidget(self.budget_spin)
        grid.addLayout(col3, 1)
        perf.vbox.addLayout(grid)
        row = QHBoxLayout()
        row.addWidget(label("单次输出上限", "Faint", size=9))
        self.tokens_spin = QSpinBox(); self.tokens_spin.setRange(256, 1200); self.tokens_spin.setSingleStep(40)
        row.addWidget(self.tokens_spin)
        row.addStretch(1)
        self.ai_enabled_toggle = ToggleSwitch(True)
        self.ai_enabled_toggle.toggled.connect(self._toggle_ai)
        row.addWidget(label("启用云端 AI", "Faint", size=9))
        row.addWidget(self.ai_enabled_toggle)
        perf.vbox.addLayout(row)
        perf.vbox.addWidget(label(
            "成本参考：2 张图 + 文本约 3,000 tokens/段；每日 6 小时约 22 万 tokens。"
            "单段 P95 目标 < 25 秒，客户端会复用连接并只上传必要关键帧。",
            "Faint", size=9, wrap=True,
        ))
        lay.addWidget(perf)

        prompt = Card(16, 6)
        ph = QHBoxLayout()
        ph.addWidget(label("Prompt 预览", "H3", size=12))
        ph.addStretch(1)
        self.prompt_ver = Chip(PROMPT_VERSION, "blue")
        ph.addWidget(self.prompt_ver)
        prompt.vbox.addLayout(ph)
        pv = label(SYSTEM_PROMPT[:360] + "…", "Muted", size=8.5, wrap=True)
        pv.setStyleSheet(
            f"font-family:{theme.FONT_MONO};font-size:8.5px;color:#4D5B54;background:{theme.SURFACE_2};"
            f"border:1px solid {theme.LINE};border-radius:8px;padding:10px;"
        )
        prompt.vbox.addWidget(pv)
        lay.addWidget(prompt)
        lay.addStretch(1)
        return page

    def _build_capture_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        card = Card(18, 8)
        card.vbox.addWidget(SectionHeader("采集", "只截当前活动窗口；暂停时不会截屏"))
        self.monitor_toggle = ToggleSwitch(False)
        self.monitor_toggle.toggled.connect(self._toggle_monitor)
        self._toggle_row(card, "开始监测", "关闭后不再采集任何画面，已有记录保留。", self.monitor_toggle)
        row = QHBoxLayout(); row.setSpacing(10)
        c1 = QVBoxLayout(); c1.setSpacing(2)
        c1.addWidget(label("采样间隔", "Faint", size=10))
        self.capture_interval = QComboBox()
        for text, sec in (("每 30 秒 · 推荐", 30), ("每 60 秒 · 更省", 60), ("每 15 秒 · 更细", 15)):
            self.capture_interval.addItem(text, sec)
        c1.addWidget(self.capture_interval)
        row.addLayout(c1, 1)
        c2 = QVBoxLayout(); c2.setSpacing(2)
        c2.addWidget(label("空闲判定", "Faint", size=10))
        self.idle_combo = QComboBox()
        for text, sec in (("3 分钟", 180), ("5 分钟", 300), ("10 分钟", 600)):
            self.idle_combo.addItem(text, sec)
        c2.addWidget(self.idle_combo)
        row.addLayout(c2, 1)
        card.vbox.addLayout(row)
        self.autostart_toggle = ToggleSwitch(False)
        self._toggle_row(card, "开机启动", "注册到当前用户启动项，不需要管理员权限。", self.autostart_toggle)
        self.tray_toggle = ToggleSwitch(True)
        self._toggle_row(card, "关闭窗口时留在托盘", "退出请使用托盘菜单或 Ctrl+Shift+Q。", self.tray_toggle)
        self.widget_toggle = ToggleSwitch(False)
        self.widget_toggle.toggled.connect(self._toggle_widget)
        self._toggle_row(card, "显示桌面悬浮窗", "置顶但不抢焦点；可从托盘随时关闭。", self.widget_toggle)
        lay.addWidget(card)

        card2 = Card(18, 8)
        card2.vbox.addWidget(SectionHeader("采集质量", "本地压缩，不影响原图保留"))
        row = QHBoxLayout()
        card2.vbox.addWidget(label("本地学习规则 · 标题、软件名或域名关键词，可用逗号分隔，等号后填学科", "Muted"))
        self.rules_edit = QLineEdit()
        self.rules_edit.setMaxLength(500)
        self.rules_edit.setPlaceholderText("例如  高数=数学，mooc.cn=网课，Anki=英语")
        card2.vbox.addWidget(self.rules_edit)
        self.max_edge_combo = QComboBox()
        for text, px in (("最长边 1600px", 1600), ("最长边 1280px", 1280), ("最长边 1920px", 1920)):
            self.max_edge_combo.addItem(text, px)
        row.addWidget(self.max_edge_combo)
        self.capture_quality = QSpinBox(); self.capture_quality.setRange(60, 92); self.capture_quality.setSuffix(" 质量")
        row.addWidget(self.capture_quality)
        row.addStretch(1)
        card2.vbox.addLayout(row)
        card2.vbox.addWidget(label(
            "截图按内容 hash 去重：画面几乎不变时只记录元数据，不重复写大图。"
            "这能显著降低磁盘 IO 和后台内存峰值。", "Faint", size=9, wrap=True,
        ))
        lay.addWidget(card2)
        lay.addStretch(1)
        return page

    def _build_privacy_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        card = Card(18, 8)
        card.vbox.addWidget(SectionHeader("上传边界", "默认只上传裁剪、缩放后的关键帧"))
        self.upload_toggle = ToggleSwitch(True)
        self._toggle_row(card, "允许上传关键帧", "关闭后视觉模式自动降级为仅发送窗口元数据。", self.upload_toggle)
        self.redact_toggle = ToggleSwitch(True)
        self._toggle_row(card, "标题脱敏", "上传前替换邮箱、手机号、证件号、Token 与链接。", self.redact_toggle)
        self.sensitive_toggle = ToggleSwitch(True)
        self._toggle_row(card, "敏感标题强制跳过", "密码、银行、支付、无痕窗口不截图、不入队。", self.sensitive_toggle)
        self.ocr_toggle = ToggleSwitch(False)
        self._toggle_row(card, "本地 OCR 打码", "新截图保存前遮住疑似手机、邮箱、证件和密码所在行。可能漏识别，OCR 出错时跳过截图。", self.ocr_toggle)
        self.mask_toggle = ToggleSwitch(False)
        self.mask_toggle.toggled.connect(self._toggle_mask)
        self._toggle_row(card, "隐私遮罩", "继续本地记录，但当前画面不进入上传队列。", self.mask_toggle)
        lay.addWidget(card)

        card2 = Card(18, 8)
        card2.vbox.addWidget(SectionHeader("保留期", "截图会按天清理，AI 结果与统计不会被自动删除"))
        for name, key in (("原始帧", "retention.raw_frames_days"), ("关键帧", "retention.keyframes_days"),
                          ("缩略图", "retention.thumbs_days"), ("AI 原文", "retention.ai_raw_days")):
            row = QHBoxLayout()
            row.addWidget(label(name, size=10))
            row.addStretch(1)
            spin = QSpinBox(); spin.setRange(1, 3650); spin.setSuffix(" 天"); spin.setObjectName(key)
            setattr(self, "ret_" + key.split(".")[-1], spin)
            row.addWidget(spin)
            card2.vbox.addLayout(row)
        open_btn = make_button("本地数据仓库", "Secondary", "database")
        open_btn.clicked.connect(lambda: self.main.navigate("data"))
        card2.vbox.addWidget(open_btn)
        lay.addWidget(card2)
        lay.addStretch(1)
        return page

    def _build_diag_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        card = Card(18, 8)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("后台资源", "目标：空闲 < 180MB；长时间运行无持续增长"))
        head.addStretch(1)
        self.clean_btn = make_button("清理内存", "Secondary", "refresh")
        self.clean_btn.clicked.connect(self._clean_memory)
        head.addWidget(self.clean_btn)
        card.vbox.addLayout(head)
        self.mem_label = label("RSS — · 线程 — · 队列 —", size=13, weight=650)
        card.vbox.addWidget(self.mem_label)
        self.mem_detail = label("", "Muted", size=9, wrap=True)
        card.vbox.addWidget(self.mem_detail)
        row = QHBoxLayout()
        self.retry_btn = make_button("重试失败任务", "Secondary", "refresh")
        self.retry_btn.clicked.connect(self._retry)
        self.check_btn = make_button("数据库自检", "Secondary", "shield")
        self.check_btn.clicked.connect(self._check_db)
        self.log_btn = make_button("打开日志目录", "Secondary", "folder")
        self.log_btn.clicked.connect(lambda: win32.open_folder(self.ctx.paths.logs))
        row.addWidget(self.retry_btn)
        row.addWidget(self.check_btn)
        row.addWidget(self.log_btn)
        row.addStretch(1)
        card.vbox.addLayout(row)
        lay.addWidget(card)

        card2 = Card(18, 8)
        card2.vbox.addWidget(SectionHeader("运行状态", "本地诊断，不含截图和标题"))
        self.diag_rows = {}
        for key, text in (
            ("version", "版本"), ("recovery", "启动检查"), ("tls", "TLS 后端"), ("uptime", "本次启动"), ("last_error", "最近错误"),
            ("latency", "延迟 P50 / P95"), ("queue", "任务队列"), ("db", "数据库"),
            ("path", "数据目录"), ("hotkey", "暂停快捷键"),
        ):
            row = QHBoxLayout()
            row.addWidget(label(text, "Faint", size=9.5))
            row.addStretch(1)
            value = label("—", size=9.5, weight=600)
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            value.setWordWrap(True)
            value.setMaximumWidth(360)
            self.diag_rows[key] = value
            row.addWidget(value, 1)
            card2.vbox.addLayout(row)
        self.export_diag = make_button("导出诊断包", "Secondary", "download")
        self.export_diag.clicked.connect(self._export_diagnostics)
        card2.vbox.addWidget(self.export_diag)
        lay.addWidget(card2)
        lay.addStretch(1)
        return page

    def _toggle_row(self, card: Card, title: str, desc: str, toggle: ToggleSwitch | None = None) -> ToggleSwitch:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 4, 0, 4)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(title, size=10.5, weight=550))
        col.addWidget(label(desc, "Faint", size=8.5, wrap=True))
        lay.addLayout(col, 1)
        sw = toggle or ToggleSwitch(False)
        lay.addWidget(sw)
        card.vbox.addWidget(row)
        return sw

    def _build_usage(self) -> Card:
        card = Card(16, 7)
        head = QHBoxLayout()
        head.addWidget(label("今日用量", "H3", size=12))
        head.addStretch(1)
        self.usage_chip = Chip("正常", "green")
        head.addWidget(self.usage_chip)
        card.vbox.addLayout(head)
        self.usage_tokens = label("0 / 500,000", size=18, weight=700)
        self.usage_tokens.setStyleSheet(f"font-family:{theme.FONT_MONO};font-size:18px;font-weight:700;")
        card.vbox.addWidget(self.usage_tokens)
        self.usage_bar = QProgressBar()
        self.usage_bar.setRange(0, 1000); self.usage_bar.setTextVisible(False); self.usage_bar.setFixedHeight(6)
        self.usage_bar.setStyleSheet(
            f"QProgressBar{{background:{theme.SURFACE_3};border:0;border-radius:3px;}}"
            f"QProgressBar::chunk{{background:{theme.BLUE};border-radius:3px;}}"
        )
        card.vbox.addWidget(self.usage_bar)
        self.usage_meta = label("", "Faint", size=9)
        card.vbox.addWidget(self.usage_meta)
        self.usage_rows = {}
        for key, text in (("requests", "请求"), ("images", "关键帧"), ("latency", "平均延迟"), ("cost", "估算费用")):
            row = QHBoxLayout()
            row.addWidget(label(text, "Faint", size=9))
            row.addStretch(1)
            v = label("—", size=9, weight=600)
            self.usage_rows[key] = v
            row.addWidget(v)
            card.vbox.addLayout(row)
        self.ai_state_label = label("", "Faint", size=8.5, wrap=True)
        card.vbox.addWidget(self.ai_state_label)
        self.unblock_btn = make_button("恢复 AI", "Secondary", "refresh")
        self.unblock_btn.clicked.connect(self._unblock)
        card.vbox.addWidget(self.unblock_btn)
        return card

    # ------------------------------------------------------------------ load/save
    def on_show(self, **kwargs):
        self._load()
        self._refresh_usage()
        self._refresh_memory()
        self._refresh_diag()

    def refresh(self, **kwargs):
        self._refresh_usage()

    def _load(self):
        self._loading = True
        s = self.ctx.db
        masked = self.ctx.secrets.masked()
        self.key_edit.clear()
        self.key_edit.setPlaceholderText(
            f"已保存 {masked} · 留空不修改" if masked else "sk-…（留空则不修改）"
        )
        self.base_url.setText(str(s.setting("analysis.base_url", "https://api.deepseek.com")))
        self.vision_model.setCurrentText(str(s.setting("analysis.model_vision", "deepseek-flash")))
        self.text_model.setCurrentText(str(s.setting("analysis.model_text", "deepseek-chat")))
        mode = str(s.setting("analysis.mode", "vision"))
        self._select_mode(mode)
        self.budget_spin.setValue(int(s.setting("analysis.daily_budget_tokens", 500000)))
        self.tokens_spin.setValue(int(s.setting("analysis.max_tokens", 520)))
        i = self.interval_combo.findData(int(s.setting("analysis.interval_sec", 300)))
        self.interval_combo.setCurrentIndex(i if i >= 0 else 0)
        q = str(s.setting("analysis.quality", "balanced"))
        qi = self.quality_combo.findData(q)
        self.quality_combo.setCurrentIndex(qi if qi >= 0 else 1)
        self.preview_toggle.setChecked(bool(s.setting("analysis.upload_preview", False)))
        self.summary_toggle.setChecked(bool(s.setting("analysis.generate_summaries", True)))
        self.cloud_consent.setChecked(bool(s.setting("privacy.consent_upload", False)))
        self.local_media_toggle.setChecked(bool(s.setting("analysis.local_media_recognition", True)))
        self.ai_enabled_toggle.setChecked(bool(s.setting("analysis.ai_enabled", True)))
        self.monitor_toggle.setChecked(bool(s.setting("monitor.enabled", False)))
        ci = self.capture_interval.findData(int(s.setting("monitor.interval_sec", 30)))
        self.capture_interval.setCurrentIndex(ci if ci >= 0 else 0)
        ii = self.idle_combo.findData(int(s.setting("monitor.idle_sec", 180)))
        self.idle_combo.setCurrentIndex(ii if ii >= 0 else 0)
        me = self.max_edge_combo.findData(int(s.setting("monitor.max_edge", 1600)))
        self.max_edge_combo.setCurrentIndex(me if me >= 0 else 0)
        self.capture_quality.setValue(int(s.setting("monitor.jpeg_quality", 80)))
        self.autostart_toggle.setChecked(bool(s.setting("app.autostart", False)))
        self.tray_toggle.setChecked(bool(s.setting("app.close_to_tray", True)))
        self.widget_toggle.setChecked(bool(s.setting("app.widget_enabled", False)))
        self.upload_toggle.setChecked(bool(s.setting("privacy.upload_keyframes", True)))
        self.redact_toggle.setChecked(bool(s.setting("privacy.redact_titles", True)))
        self.sensitive_toggle.setChecked(bool(s.setting("privacy.block_sensitive_titles", True)))
        self.ocr_toggle.setChecked(bool(s.setting("privacy.ocr_mask", False)))
        self.rules_edit.setText(str(s.setting("learning.rules", "")))
        self.mask_toggle.setChecked(bool(s.setting("monitor.privacy_mask", False)))
        self.ret_raw_frames_days.setValue(int(s.setting("retention.raw_frames_days", 7)))
        self.ret_keyframes_days.setValue(int(s.setting("retention.keyframes_days", 30)))
        self.ret_thumbs_days.setValue(int(s.setting("retention.thumbs_days", 30)))
        self.ret_ai_raw_days.setValue(int(s.setting("retention.ai_raw_days", 180)))
        self.conn_hint.setText(
            "已保存的 Key 只显示末四位；测试连接只发送 8 个 token 的文本请求，不发送任何屏幕画面。"
        )
        self._loading = False

    def _save(self):
        key_input = self.key_edit.text().strip()
        base = self.base_url.text().strip().rstrip("/")
        if not base.startswith("https://"):
            self.ctx.banner.emit("Base URL 必须是 HTTPS 地址。", "error")
            return
        if key_input and not key_input.startswith("sk-"):
            if not self._confirm("Key 通常以 sk- 开头，仍然保存？"):
                return
        if key_input:
            try:
                self.ctx.secrets.set_key(key_input)
                self.ctx.db.audit("key_update", {"last4": key_input[-4:]})
            except Exception as exc:
                self.ctx.banner.emit(f"Key 保存失败：{type(exc).__name__}", "error")
                return
            self.ctx.analysis.clear_block()
        mode = self._current_mode
        q = self.quality_combo.currentData() or "balanced"
        if q == "fast":
            frames, edge, quality = 1, 896, 72
        elif q == "clear":
            frames, edge, quality = 3, 1280, 80
        else:
            frames, edge, quality = 2, 1152, 78
        values = {
            "analysis.base_url": base,
            "analysis.model_vision": self.vision_model.currentText().strip() or "deepseek-flash",
            "analysis.model_text": self.text_model.currentText().strip() or "deepseek-chat",
            "analysis.mode": mode,
            "analysis.quality": q,
            "analysis.max_frames": frames,
            "analysis.image_max_edge": edge,
            "analysis.jpeg_quality": quality,
            "analysis.max_tokens": self.tokens_spin.value(),
            "analysis.daily_budget_tokens": self.budget_spin.value(),
            "analysis.interval_sec": int(self.interval_combo.currentData() or 300),
            "analysis.upload_preview": self.preview_toggle.isChecked(),
            "analysis.generate_summaries": self.summary_toggle.isChecked(),
            "privacy.consent_upload": self.cloud_consent.isChecked(),
            "analysis.local_media_recognition": self.local_media_toggle.isChecked(),
            "analysis.ai_enabled": self.ai_enabled_toggle.isChecked(),
            "monitor.interval_sec": int(self.capture_interval.currentData() or 30),
            "monitor.idle_sec": int(self.idle_combo.currentData() or 180),
            "monitor.max_edge": int(self.max_edge_combo.currentData() or 1600),
            "monitor.jpeg_quality": self.capture_quality.value(),
            "app.autostart": self.autostart_toggle.isChecked(),
            "app.close_to_tray": self.tray_toggle.isChecked(),
            "app.widget_enabled": self.widget_toggle.isChecked(),
            "privacy.upload_keyframes": self.upload_toggle.isChecked(),
            "privacy.redact_titles": self.redact_toggle.isChecked(),
            "privacy.block_sensitive_titles": self.sensitive_toggle.isChecked(),
            "privacy.ocr_mask": self.ocr_toggle.isChecked(),
            "learning.rules": self.rules_edit.text().strip(),
            "monitor.privacy_mask": self.mask_toggle.isChecked(),
            "retention.raw_frames_days": self.ret_raw_frames_days.value(),
            "retention.keyframes_days": self.ret_keyframes_days.value(),
            "retention.thumbs_days": self.ret_thumbs_days.value(),
            "retention.ai_raw_days": self.ret_ai_raw_days.value(),
        }
        if self.cloud_consent.isChecked() and not self.ctx.db.setting("privacy.consent_upload", False):
            values["privacy.consent_at"] = dt_now_iso()
        self.ctx.db.set_settings(values)
        if self.autostart_toggle.isChecked() != self.ctx.autostart.enabled:
            self.ctx.autostart.set_enabled(self.autostart_toggle.isChecked())
        self.ctx.apply_settings()
        if mode == "local":
            self.ctx.banner.emit("已保存。纯本地模式不会调用云端 AI。", "info")
        elif not self.ctx.secrets.has_key():
            self.ctx.banner.emit("设置已保存；尚未配置 API Key，片段会留在本地队列。", "warn")
        else:
            self.ctx.banner.emit("设置已保存，新的分析参数已生效。", "info")
        self.ctx.data_changed.emit(day_of_today())
        self._load()
        self._refresh_usage()

    def _clear_key(self):
        if not self._confirm("清除本机保存的 DeepSeek API Key？"):
            return
        self.ctx.secrets.clear()
        self.ctx.db.audit("key_clear", {})
        self.ctx.clear_ai_block()
        self._load()
        self.ctx.banner.emit("已清除本机 Key。", "info")

    def _toggle_key(self):
        if self.key_edit.echoMode() == QLineEdit.EchoMode.Password:
            self.key_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            self.show_key_btn.setText("隐藏")
        else:
            self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.show_key_btn.setText("显示")

    def _test_connection(self):
        key = self.key_edit.text().strip() or self.ctx.secrets.get_key()
        if not key:
            self.ctx.banner.emit("请先填写 API Key。", "warn")
            return
        base = self.base_url.text().strip() or "https://api.deepseek.com"
        model = self.text_model.currentText().strip() or "deepseek-chat"
        self.conn_status.setText("测试中…")
        self.conn_status.set_kind("amber")
        self.test_btn.setEnabled(False)
        self._test_client = DeepSeekClient(self)
        self._test_client.finished.connect(self._on_test_result)
        self._test_client.chat(
            base_url=base, key=key, model=model,
            messages=[{"role": "user", "content": "只回复 OK，不要解释。"}],
            max_tokens=8, temperature=0, json_mode=False, timeout_sec=15, kind="test",
        )

    def _on_test_result(self, _req, result):
        self.test_btn.setEnabled(True)
        if result.ok:
            self.conn_status.setText("连接正常")
            self.conn_status.set_kind("green")
            self.conn_hint.setText(
                f"测试成功 · {result.model} · 延迟 {result.latency_ms} ms · HTTP {result.status_code}。"
                "此请求只包含 8 个 token 的文本，不包含屏幕画面。"
            )
        else:
            self.conn_status.setText("连接失败")
            self.conn_status.set_kind("red")
            self.conn_hint.setText(
                f"{result.error_message or '未知错误'}（HTTP {result.status_code or '—'}）"
            )
        if self._test_client:
            self._test_client.deleteLater()
            self._test_client = None

    def _select_mode(self, key: str):
        self._current_mode = key
        for k, card in getattr(self, "mode_cards", {}).items():
            card.set_selected(k == key)
        if hasattr(self, "mode_chip"):
            self.mode_chip.setText({"vision": "视觉模式", "text": "省流模式", "local": "纯本地模式"}.get(key, key))
            self.mode_chip.set_kind("green" if key == "vision" else ("amber" if key == "text" else "plain"))

    def _toggle_ai(self, enabled: bool):
        if self._loading:
            return
        self.ctx.set_ai_enabled(enabled)

    def _toggle_monitor(self, enabled: bool):
        if self._loading:
            return
        if enabled and not self.ctx.db.setting("privacy.consent_capture", False):
            self.ctx.db.set_setting("privacy.consent_capture", True)
            self.ctx.db.set_setting("privacy.consent_at", dt_now_iso())
        self.ctx.set_monitoring_enabled(enabled)

    def _toggle_mask(self, enabled: bool):
        if self._loading:
            return
        self.ctx.toggle_privacy_mask(enabled)

    def _toggle_widget(self, enabled: bool):
        if self._loading:
            return
        self.main.set_widget_enabled(enabled)

    # ------------------------------------------------------------------ right cards
    def _refresh_usage(self):
        state = self.ctx.analysis._state()
        usage = self.ctx.db.usage_today()
        budget = max(1, int(state.get("budget", 500000)))
        tokens = int(usage.get("total_tokens", 0))
        self.usage_tokens.setText(f"{tokens:,} / {budget:,}")
        self.usage_bar.setValue(int(min(1.0, tokens / budget) * 1000))
        pct = tokens / budget * 100
        self.usage_chip.setText("正常" if pct < 80 else ("接近上限" if pct < 100 else "已用尽"))
        self.usage_chip.set_kind("green" if pct < 80 else "amber")
        self.usage_meta.setText(
            f"请求 {usage.get('requests', 0)} 次 · 图片 {usage.get('images', 0)} 张 · "
            f"预算每日 0 点重置"
        )
        self.usage_rows["requests"].setText(str(usage.get("requests", 0)))
        self.usage_rows["images"].setText(str(usage.get("images", 0)))
        lat = state.get("latency_avg", 0)
        self.usage_rows["latency"].setText(f"{lat} ms" if lat else "—")
        cost = int(usage.get("cost_micros", 0)) / 1_000_000
        self.usage_rows["cost"].setText(f"{cost:.4f}" if cost else "未设置单价")
        self.ai_state_label.setText(
            f"AI 状态：{state.get('label')} · 队列 {state['queue'].get('queued', 0)} · 进行中 {state.get('active', 0)}"
        )
        self.unblock_btn.setVisible(
            state.get("state") in {"circuit", "ai_disabled", "no_key", "consent_required", "privacy_mask"}
            or bool(state.get("last_error"))
        )
        self.ai_enabled_toggle.setChecked(bool(self.ctx.db.setting("analysis.ai_enabled", True)))

    def _unblock(self):
        self.ctx.clear_ai_block()
        self.ctx.banner.emit("已清除 AI 熔断状态，队列会从最新任务继续。", "info")

    def _refresh_memory(self):
        snap = self.ctx.memory_snapshot()
        self.mem_label.setText(
            f"RSS {snap.get('rss_mb', 0)} MB · 线程 {snap.get('threads', 0)} · "
            f"队列 {snap.get('queue', {}).get('queued', 0)}"
        )
        dbmb = snap.get("db_size", 0) / 1024 / 1024
        self.mem_detail.setText(
            f"私有内存 {snap.get('private_mb', 0)} MB · 图像缓存 "
            f"{snap.get('pixmap_cache_bytes', 0) // 1024 // 1024} MB · 数据库 {dbmb:.1f} MB · "
            f"分析中 {snap.get('active', 0)} · 预处理 {snap.get('preparing', 0)}"
        )
        self._refresh_diag(snap)

    def _clean_memory(self):
        result = self.ctx.cleanup_memory()
        before = result["before"].get("rss_mb", 0)
        after = result["after"].get("rss_mb", 0)
        self._refresh_memory()
        self.ctx.banner.emit(
            f"已清理图像缓存、SQLite 页缓存并回收对象：RSS {before} MB → {after} MB。", "info"
        )

    def _refresh_diag(self, snap=None):
        snap = snap or self.ctx.memory_snapshot()
        state = self.ctx.analysis._state()
        start = int(self.ctx.db.setting("app.last_start_at", 0) or 0)
        self.diag_rows["version"].setText(__version__)
        info = self.ctx.startup_summary()
        self.diag_rows["tls"].setText(info["tls"] or "不可用")
        last = "上次可能异常退出" if info["previous_unclean"] else "未见异常标记"
        self.diag_rows["recovery"].setText(f"{last} · 恢复 {info['recovered_jobs']} 项")
        self.diag_rows["uptime"].setText(fmt_relative(start) + " 启动")
        self.diag_rows["last_error"].setText(state.get("last_error") or "无")
        self.diag_rows["latency"].setText(
            f"{state.get('latency_p50', 0)} / {state.get('latency_p95', 0)} ms"
        )
        q = state.get("queue", {})
        self.diag_rows["queue"].setText(
            " · ".join(f"{k} {v}" for k, v in q.items()) or "空"
        )
        dbmb = snap.get("db_size", 0) / 1024 / 1024
        self.diag_rows["db"].setText(f"{dbmb:.1f} MB · {self.ctx.db.integrity_check()}")
        self.diag_rows["path"].setText(str(self.ctx.paths.root))
        self.diag_rows["hotkey"].setText("Ctrl + Shift + Space")
        self.retry_btn.setText(f"重试失败任务 ({sum(v for k, v in q.items() if k in {'failed','dead'})})")

    def _retry(self):
        n = self.ctx.retry_failed()
        self.ctx.banner.emit(f"已重新入队 {n} 个分析任务。", "info")
        self._refresh_usage()
        self._refresh_diag()

    def _check_db(self):
        result = self.ctx.db.integrity_check()
        if result == "ok":
            self.ctx.banner.emit("SQLite quick_check 通过；数据库结构与索引正常。", "info")
        else:
            self.ctx.banner.emit(f"数据库自检返回：{result}", "error")
        self._refresh_diag()

    def _export_diagnostics(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出诊断包", str(self.ctx.paths.exports / "学迹诊断.json"), "JSON (*.json)"
        )
        if not path:
            return
        import json as _json

        data = {
            "version": __version__,
            "memory": self.ctx.memory_snapshot(),
            "startup": self.ctx.startup_summary(),
            "counts": self.ctx.db.table_counts(),
            "integrity_ok": self.ctx.db.integrity_check() == "ok",
        }
        try:
            Path(path).write_text(_json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            self.ctx.banner.emit("保存失败，请检查磁盘空间和目录权限。", "error")
            return
        self.ctx.banner.emit(f"诊断包已保存：{path}", "info")

    # ------------------------------------------------------------------ helpers
    def _switch_tab(self, index: int):
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)

    def _confirm(self, text: str) -> bool:
        from ..widgets import ConfirmDialog

        return ConfirmDialog.ask(self, "确认", text, "确认", danger=False)


def day_of_today() -> str:
    from ...db import day_of, now_ms

    return day_of(now_ms())


def dt_now_iso() -> str:
    import datetime as dt

    return dt.datetime.now().astimezone().isoformat(timespec="seconds")
