from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import theme
from ..services.deepseek import DeepSeekClient
from ..services.prompts import PROMPT_VERSION
from .widgets import Card, CheckBox, Chip, IconWidget, SectionHeader, ToggleSwitch, label, make_button
from . import icons


class OnboardingDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.step = 0
        self.completed = False
        self.skipped = False
        self._mode = "vision"
        self._test_client: DeepSeekClient | None = None
        self.setWindowTitle("学迹 · 首次设置")
        self.setFixedSize(1120, 740)
        self.setStyleSheet(f"QDialog{{background:{theme.BG};}}")
        self._build()
        self._update_buttons()

    def _build(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        left = QFrame()
        left.setObjectName("OnboardLeft")
        left.setStyleSheet("QFrame#OnboardLeft{background:#12231D;}")
        left.setFixedWidth(500)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(46, 38, 46, 32)
        ll.setSpacing(0)
        brand = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(icons.make_app_pixmap(40, dark=False))
        brand.addWidget(mark)
        col = QVBoxLayout(); col.setSpacing(0)
        col.addWidget(label("学迹", size=18, weight=700, color="#F4F1E7"))
        col.addWidget(label("STUDYTRACE", size=8, weight=600, color="#7FA594"))
        brand.addLayout(col)
        brand.addStretch(1)
        ll.addLayout(brand)
        ll.addSpacing(88)
        ll.addWidget(label("LOCAL-FIRST LEARNING INTELLIGENCE", size=9, weight=650, color="#93B8A9"))
        ll.addSpacing(14)
        headline = QLabel("把专注，\n写成可回看的证据。")
        headline.setStyleSheet(
            "font-family:'Microsoft YaHei UI';font-size:42px;font-weight:600;color:#F4F1E7;line-height:1.32;"
        )
        ll.addWidget(headline)
        ll.addSpacing(18)
        desc = label(
            "学迹不要求你打卡。它在授权后安静地理解屏幕上的学习，"
            "把时长、主题和专注状态整理成一份只属于你的本地档案。",
            size=11.5, color="#9FB2A9", wrap=True,
        )
        desc.setMaximumWidth(380)
        ll.addWidget(desc)
        ll.addSpacing(28)
        for icon_name, title, text in (
            ("eye-off", "只截当前窗口", "不抓全屏，不记录桌面图标，不读取键盘或剪贴板。"),
            ("database", "缓存全部在本机", "截图、摘要、报告都存在本地，随时可导出或彻底删除。"),
            ("pause", "一键暂停，立即生效", "Ctrl + Shift + Space；暂停期间屏幕不会被记录。"),
        ):
            row = QHBoxLayout()
            row.setSpacing(11)
            box = QFrame()
            box.setFixedSize(29, 29)
            box.setStyleSheet("background:rgba(255,255,255,.06);border-radius:8px;")
            bl = QHBoxLayout(box); bl.setContentsMargins(7, 7, 7, 7)
            bl.addWidget(IconWidget(icon_name, "#A8D4C3", 15))
            row.addWidget(box, 0, Qt.AlignmentFlag.AlignTop)
            c = QVBoxLayout(); c.setSpacing(1)
            c.addWidget(label(title, size=11, weight=600, color="#F1EFE6"))
            c.addWidget(label(text, size=9, color="#8FA198", wrap=True))
            row.addLayout(c, 1)
            ll.addLayout(row)
            ll.addSpacing(11)
        ll.addStretch(1)
        ll.addWidget(label("先可信，再智能；先本地，再云端。", size=8.5, color="#6E8279"))
        root.addWidget(left)

        right = QFrame()
        right.setObjectName("OnboardRight")
        right.setStyleSheet(f"QFrame#OnboardRight{{background:{theme.SURFACE};}}")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(54, 38, 54, 28)
        rl.setSpacing(0)
        track = QHBoxLayout()
        track.setSpacing(5)
        self.step_dots = []
        for i, text in enumerate(("允许观测", "连接 AI", "设定边界")):
            dot = QLabel(str(i + 1))
            dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dot.setFixedSize(22, 22)
            track.addWidget(dot)
            lab = label(text, "Faint", size=9)
            track.addWidget(lab)
            if i < 2:
                line = QFrame(); line.setFixedHeight(1); line.setStyleSheet(f"background:{theme.LINE};")
                track.addWidget(line, 1)
            self.step_dots.append((dot, lab))
        rl.addLayout(track)
        rl.addSpacing(30)
        self.kicker = label("STEP 1 OF 3", size=9, weight=650, color=theme.GREEN)
        rl.addWidget(self.kicker)
        rl.addSpacing(8)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_permission_step())
        self.stack.addWidget(self._build_ai_step())
        self.stack.addWidget(self._build_boundary_step())
        rl.addWidget(self.stack, 1)
        rl.addSpacing(18)
        self.note = label(
            "学迹 1.0 · Windows 10/11 · 无需管理员权限", "Faint", size=8.5,
        )
        rl.addWidget(self.note)
        rl.addSpacing(8)
        actions = QHBoxLayout()
        self.back_btn = make_button("上一步", "Secondary")
        self.back_btn.clicked.connect(self._back)
        self.skip_btn = make_button("稍后设置", "Ghost")
        self.skip_btn.clicked.connect(self._skip)
        self.next_btn = make_button("允许并继续", "Primary", "arrow-right", icon_color="#FFFFFF", height=42)
        self.next_btn.clicked.connect(self._next)
        actions.addWidget(self.back_btn)
        actions.addWidget(self.skip_btn)
        actions.addStretch(1)
        actions.addWidget(self.next_btn)
        rl.addLayout(actions)
        root.addWidget(right, 1)

    def _build_permission_step(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(label("先允许学迹看见\n你正在学的窗口", size=27, weight=650, wrap=True))
        lay.addWidget(label(
            "只在监测开启时工作。所有权限都可以随时关闭，关闭后不会影响已有记录。",
            "Muted", size=11, wrap=True,
        ))
        lay.addSpacing(8)
        perm = QFrame()
        perm.setObjectName("PermCard")
        perm.setStyleSheet(
            f"QFrame#PermCard{{background:{theme.GREEN_TINT};border:1px solid #CFE4DC;border-radius:11px;}}"
        )
        pl = QVBoxLayout(perm)
        pl.setContentsMargins(13, 11, 13, 11)
        pl.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(label("屏幕与活动窗口", size=11, weight=650))
        top.addSpacing(6)
        top.addWidget(label("必需", size=8, weight=600, color=theme.GREEN))
        top.addStretch(1)
        self.perm_chip = Chip("未自检", "plain")
        top.addWidget(self.perm_chip)
        pl.addLayout(top)
        pl.addWidget(label(
            "用于截取当前活动窗口、读取应用名与标题。Windows 桌面版不弹单独的录屏授权框；"
            "首次运行时可以先用下面的自检确认画面可见。",
            "Muted", size=9, wrap=True,
        ))
        self.probe_btn = make_button("自检屏幕捕获", "Secondary", "shield")
        self.probe_btn.clicked.connect(self._probe)
        pl.addWidget(self.probe_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.probe_note = label("", "Faint", size=9, wrap=True)
        self.probe_note.hide()
        pl.addWidget(self.probe_note)
        lay.addWidget(perm)
        self.capture_consent = CheckBox("我同意学迹在监测开启期间截取当前活动窗口")
        self.capture_consent.setChecked(True)
        lay.addWidget(self.capture_consent)
        lay.addStretch(1)
        return page

    def _build_ai_step(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(9)
        lay.addWidget(label("连接 DeepSeek，\n或者先只在本机记录", size=27, weight=650, wrap=True))
        lay.addWidget(label(
            "Key 只保存在 Windows DPAPI 加密文件中，不进入数据库、日志或导出包。"
            "测试连接只发送 8 个 token 的文本请求。",
            "Muted", size=10.5, wrap=True,
        ))
        modes = QHBoxLayout()
        modes.setSpacing(7)
        self.mode_buttons = {}
        for key, title, desc in (
            ("vision", "视觉模式", "关键帧 + 元数据；识别最准，会上传图片。"),
            ("text", "省流模式", "只发窗口元数据，不上传图片。"),
            ("local", "纯本地", "不调用云端 AI，能力有限。"),
        ):
            card = _MiniMode(key, title, desc, key == "vision")
            card.clicked.connect(self._select_mode)
            self.mode_buttons[key] = card
            modes.addWidget(card, 1)
        lay.addLayout(modes)
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("sk-… 可稍后填写")
        lay.addWidget(self.key_edit)
        self.key_edit.setMinimumHeight(38)
        row = QHBoxLayout()
        self.base_edit = QLineEdit("https://api.deepseek.com")
        self.base_edit.setPlaceholderText("https://api.deepseek.com")
        row.addWidget(self.base_edit, 1)
        self.test_btn = make_button("测试连接", "Secondary")
        self.test_btn.clicked.connect(self._test)
        row.addWidget(self.test_btn)
        lay.addLayout(row)
        self.test_result = label("", "Faint", size=9, wrap=True)
        lay.addWidget(self.test_result)
        lay.addStretch(1)
        hint = label(
            "也可以点“稍后设置”，先进入纯本地记录；需要时再到设置里连接。",
            "Faint", size=9, wrap=True,
        )
        lay.addWidget(hint)
        return page

    def _build_boundary_step(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(9)
        lay.addWidget(label("最后，设定\n什么可以离开本机", size=27, weight=650, wrap=True))
        lay.addWidget(label(
            "你可以在任何时候改变这些选择。默认只截活动窗口；密码、银行、无痕窗口不截图。",
            "Muted", size=10.5, wrap=True,
        ))
        summary = QFrame()
        summary.setObjectName("Inset")
        sl = QVBoxLayout(summary)
        sl.setContentsMargins(13, 11, 13, 11)
        sl.setSpacing(5)
        self.consent_upload = CheckBox("我了解：选中的关键帧/窗口元数据会通过 HTTPS 发送给 DeepSeek")
        self.consent_upload.setChecked(False)
        self.consent_upload.toggled.connect(
            lambda checked: self.notice.hide() if checked and hasattr(self, "notice") else None
        )
        sl.addWidget(self.consent_upload)
        sl.addWidget(label(
            "图片会先裁剪到活动窗口、压缩、套用遮罩；不会发送全屏、任务栏或其他窗口。"
            "DeepSeek 侧的数据留存取决于其服务条款。", "Faint", size=8.5, wrap=True,
        ))
        lay.addWidget(summary)
        self.notice = label("", "Faint", size=9, wrap=True)
        self.notice.hide()
        lay.addWidget(self.notice)
        row = QHBoxLayout()
        col = QVBoxLayout(); col.setSpacing(3)
        col.addWidget(label("分析频率", "Faint", size=9.5))
        self.interval = QComboBox()
        self.interval.addItem("每 5 分钟 · 推荐", 300)
        self.interval.addItem("每 10 分钟 · 更省", 600)
        col.addWidget(self.interval)
        row.addLayout(col, 1)
        col2 = QVBoxLayout(); col2.setSpacing(3)
        col2.addWidget(label("每日 token 预算", "Faint", size=9.5))
        self.budget = QSpinBox()
        self.budget.setRange(10_000, 20_000_000)
        self.budget.setSingleStep(50_000)
        self.budget.setValue(500_000)
        self.budget.setGroupSeparatorShown(True)
        col2.addWidget(self.budget)
        row.addLayout(col2, 1)
        lay.addLayout(row)
        self.preview = ToggleSwitch(False)
        self._toggle_row(lay, "上传前逐段确认", "默认关闭，避免频繁打断；开启后每段需点“允许上传”。", self.preview)
        self.autostart2 = ToggleSwitch(False)
        self._toggle_row(lay, "开机启动", "可选；只注册当前用户启动项。", self.autostart2)
        lay.addStretch(1)
        note = label(
            "完成即表示你同意屏幕采集。云端传输是单独的选择，可随时撤回；"
            "在“隐私与权限”里可以关闭上传、暂停监测或删除全部数据。",
            "Faint", size=8.5, wrap=True,
        )
        lay.addWidget(note)
        return page

    def _toggle_row(self, layout, title: str, desc: str, toggle: ToggleSwitch):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 5, 0, 5)
        col = QVBoxLayout(); col.setSpacing(1)
        col.addWidget(label(title, size=10.5, weight=550))
        col.addWidget(label(desc, "Faint", size=8.5, wrap=True))
        lay.addLayout(col, 1)
        lay.addWidget(toggle)
        layout.addWidget(row)
        return toggle

    def _select_mode(self, key: str):
        self._mode = key
        for k, card in self.mode_buttons.items():
            card.set_selected(k == key)
        if key != "vision":
            self.consent_upload.setChecked(False)

    def _probe(self):
        ok, message, _ = self.ctx.capture.probe()
        self.perm_chip.setText("正常" if ok else "需检查")
        self.perm_chip.set_kind("green" if ok else "red")
        self.probe_note.setText(message)
        self.probe_note.setStyleSheet(
            f"color:{theme.GREEN if ok else theme.RED};font-size:9px;"
        )
        self.probe_note.show()
        if ok:
            self.ctx.banner.emit("屏幕捕获自检通过。", "info")

    def _test(self):
        key = self.key_edit.text().strip()
        if not key:
            self.test_result.setText("请先填写 API Key；也可以稍后连接。")
            return
        base = self.base_edit.text().strip() or "https://api.deepseek.com"
        if not base.startswith("https://"):
            self.test_result.setText("Base URL 必须是 HTTPS。")
            return
        self.test_btn.setEnabled(False)
        self.test_result.setText("正在测试连接…")
        self._test_client = DeepSeekClient(self)
        self._test_client.finished.connect(self._on_test)
        self._test_client.chat(
            base_url=base, key=key, model="deepseek-chat",
            messages=[{"role": "user", "content": "只回复 OK"}],
            max_tokens=8, temperature=0, json_mode=False, timeout_sec=15, kind="test",
        )

    def _on_test(self, _req, result):
        self.test_btn.setEnabled(True)
        if result.ok:
            self.test_result.setText(
                f"连接正常 · {result.model} · 延迟 {result.latency_ms} ms"
            )
        else:
            self.test_result.setText(result.error_message or "连接失败")
        if self._test_client:
            self._test_client.deleteLater()
            self._test_client = None

    def _next(self):
        if self.step == 0:
            if not self.capture_consent.isChecked():
                self.test_result.setText("需要同意屏幕采集才能开始监测。")
                return
            self.step = 1
        elif self.step == 1:
            if self._mode == "vision" and not self.key_edit.text().strip() and not self.ctx.secrets.has_key():
                self.consent_upload.setChecked(False)
            self.step = 2
        else:
            has_key = bool(self.key_edit.text().strip() or self.ctx.secrets.has_key())
            if self._mode in {"vision", "text"} and has_key and not self.consent_upload.isChecked():
                self.consent_upload.setFocus()
                self.notice.setText("请先勾选上方的云端传输同意，才能启用视觉/省流模式。")
                self.notice.setStyleSheet(f"color:{theme.RED};font-size:9px;font-weight:600;")
                self.notice.show()
                return
            self._finish()
            return
        self.stack.setCurrentIndex(self.step)
        self._update_buttons()

    def _back(self):
        if self.step == 0:
            return
        self.step -= 1
        self.stack.setCurrentIndex(self.step)
        self._update_buttons()

    def _update_buttons(self):
        for i, (dot, lab) in enumerate(self.step_dots):
            if i < self.step:
                dot.setStyleSheet(
                    f"background:{theme.GREEN_SOFT};color:{theme.GREEN};border-radius:11px;font-size:9px;font-weight:700;"
                )
                lab.setStyleSheet(f"color:{theme.MUTED};font-size:9px;")
                dot.setText("✓")
            elif i == self.step:
                dot.setStyleSheet(
                    f"background:{theme.GREEN};color:white;border-radius:11px;font-size:9px;font-weight:700;"
                )
                lab.setStyleSheet(f"color:{theme.INK};font-size:9px;font-weight:600;")
            else:
                dot.setStyleSheet(
                    f"background:transparent;color:{theme.FAINT};border:1px solid {theme.LINE_STRONG};"
                    "border-radius:11px;font-size:9px;font-weight:600;"
                )
                lab.setStyleSheet(f"color:{theme.FAINT};font-size:9px;")
        self.kicker.setText(f"STEP {self.step + 1} OF 3")
        self.back_btn.setVisible(self.step > 0)
        if self.step == 0:
            self.next_btn.setText("允许并继续")
        elif self.step == 1:
            self.next_btn.setText("继续设定边界")
        else:
            self.next_btn.setText("完成并开始")

    def _finish(self):
        if self._mode in {"vision", "text"} and self.consent_upload.isChecked():
            consent_upload = True
        elif self._mode == "local":
            consent_upload = False
        else:
            consent_upload = self.consent_upload.isChecked()
        key = self.key_edit.text().strip()
        base = self.base_edit.text().strip().rstrip("/") or "https://api.deepseek.com"
        if not base.startswith("https://"):
            self.test_result.setText("Base URL 必须是 HTTPS 地址。")
            self.step = 1
            self.stack.setCurrentIndex(1)
            self._update_buttons()
            return
        if key:
            try:
                self.ctx.secrets.set_key(key)
            except Exception:
                self.ctx.banner.emit("API Key 保存失败，可稍后在设置中重试。", "warn")
        values = {
            "analysis.base_url": base,
            "app.onboarding_complete": True,
            "privacy.consent_capture": True,
            "privacy.consent_upload": consent_upload,
            "privacy.consent_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
            "app.autostart": self.autostart2.isChecked(),
            "monitor.enabled": True,
            "privacy.upload_keyframes": consent_upload and self._mode == "vision",
            "monitor.privacy_mask": False,
            "analysis.mode": self._mode,
            "analysis.interval_sec": int(self.interval.currentData() or 300),
            "analysis.daily_budget_tokens": self.budget.value(),
            "analysis.upload_preview": self.preview.isChecked(),
            "privacy.block_sensitive_titles": True,
            "privacy.redact_titles": True,
        }
        self.ctx.db.set_settings(values)
        if self.autostart2.isChecked():
            self.ctx.autostart.set_enabled(True)
        self.ctx.db.audit("onboarding_complete", {"mode": self._mode, "upload_consent": consent_upload})
        self.completed = True
        self.accept()

    def _skip(self):
        self.ctx.db.set_settings({
            "app.onboarding_complete": True,
            "privacy.consent_capture": False,
            "privacy.consent_upload": False,
            "monitor.enabled": False,
            "analysis.mode": "local",
        })
        self.ctx.db.audit("onboarding_skipped", {})
        self.skipped = True
        self.accept()

    def closeEvent(self, event):
        if not self.completed and not self.skipped:
            self._skip()
        super().closeEvent(event)


class _MiniMode(QFrame):
    clicked = __import__("PySide6.QtCore", fromlist=["Signal"]).Signal(str)

    def __init__(self, key: str, title: str, desc: str, selected: bool = False, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("MiniMode")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(100)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 9, 10, 9)
        lay.setSpacing(3)
        lay.addWidget(label(title, size=10.5, weight=650))
        body = label(desc, "Muted", size=8.5, wrap=True)
        body.setMinimumHeight(34)
        lay.addWidget(body)
        self.set_selected(selected)

    def set_selected(self, selected: bool):
        self.setStyleSheet(
            f"QFrame#MiniMode{{background:{theme.GREEN_TINT if selected else theme.SURFACE};"
            f"border:1px solid {theme.GREEN if selected else theme.LINE};border-radius:9px;}}"
        )

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(event)
