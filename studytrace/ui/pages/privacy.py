from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ...db import day_of, now_ms
from ...utils import fmt_datetime
from ... import win32
from .. import theme
from ..widgets import (
    Card,
    Chip,
    ConfirmDialog,
    IconWidget,
    SectionHeader,
    ToggleSwitch,
    label,
    make_button,
)
from .base import PageBase

EVENT_TEXT = {
    "upload": "上传关键帧",
    "pause": "暂停监测",
    "resume": "恢复监测",
    "privacy_skip": "隐私跳过",
    "privacy_mask": "切换隐私遮罩",
    "delete": "删除数据",
    "cleanup": "自动清理",
    "export": "导出",
    "key_update": "更新 API Key",
    "key_clear": "清除 API Key",
    "start": "应用启动",
    "shutdown": "应用退出",
    "circuit_open": "AI 熔断",
    "startup_recovery": "恢复中断任务",
    "backup": "备份数据库",
}


class RuleDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("添加隐私规则")
        self.setFixedSize(470, 300)
        self.setStyleSheet(f"QDialog{{background:{theme.BG};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(8)
        lay.addWidget(label("添加隐私规则", "H2", size=17))
        lay.addWidget(label(
            "命中 pause 的应用/窗口不会截图；命中 flag 的应用只在本机记录，不进入上传队列。",
            "Muted", size=10, wrap=True,
        ))
        self.match = QComboBox()
        self.match.addItem("应用进程名", "app")
        self.match.addItem("窗口标题", "title")
        self.match.addItem("域名", "domain")
        lay.addWidget(self.match)
        self.pattern = QLineEdit()
        self.pattern.setPlaceholderText("例如：1Password|KeePass 或 银行|支付")
        lay.addWidget(self.pattern)
        self.action = QComboBox()
        self.action.addItem("pause · 不截屏", "pause")
        self.action.addItem("flag · 本地记录，不上传", "flag")
        self.action.addItem("allow · 允许", "allow")
        lay.addWidget(self.action)
        self.note = QLineEdit()
        self.note.setPlaceholderText("备注（可选）")
        lay.addWidget(self.note)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = make_button("取消", "Secondary")
        ok = make_button("添加", "Primary")
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        lay.addLayout(buttons)

    def _accept(self):
        if not self.pattern.text().strip():
            return
        self.accept()

    def values(self):
        return {
            "match_type": self.match.currentData(),
            "pattern": self.pattern.text().strip(),
            "action": self.action.currentData(),
            "note": self.note.text().strip(),
        }


class PrivacyPage(PageBase):
    title = "隐私与权限"
    subtitle = "默认只截当前窗口；关键帧是否离开本机，由你选择"

    def __init__(self, ctx, main, parent=None):
        super().__init__(ctx, main, parent)
        self._build()

    def _build(self):
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(label("你的边界，不是设置里的免责声明", "H2", size=23, weight=650))
        top.addStretch(1)
        self.probe_btn = make_button("自检屏幕访问", "Secondary", "shield")
        self.probe_btn.clicked.connect(self._probe)
        top.addWidget(self.probe_btn)
        self.body.addLayout(top)

        hero = QHBoxLayout()
        hero.setSpacing(16)
        statement = QFrame()
        statement.setObjectName("DarkCard")
        statement.setMinimumHeight(186)
        sl = QVBoxLayout(statement)
        sl.setContentsMargins(24, 22, 24, 20)
        sl.setSpacing(8)
        sl.addWidget(label("本地优先，不是“绝不上传”", size=10, weight=700, color="#93B8A9"))
        sl.addWidget(label(
            "截图先留在本机。只有被选中的 1-2 张关键帧，才会在你启用视觉模式时通过 HTTPS 发送给 DeepSeek。",
            size=20, weight=600, color="#F4F1E7", wrap=True,
        ))
        sl.addWidget(label(
            "黑名单窗口不会截图；隐私遮罩期间不会上传；纯本地模式不调用云端 AI。",
            size=10, color="#A8B8B0", wrap=True,
        ))
        chips = QHBoxLayout()
        for text in ("只截活动窗口", "默认本机", "随时暂停"):
            chip = Chip(text, "plain")
            chip.setStyleSheet(
                "background:rgba(255,255,255,.09);color:#D8E5E0;border-radius:11px;padding:0 8px;"
                "font-size:9px;font-weight:600;"
            )
            chips.addWidget(chip)
        chips.addStretch(1)
        sl.addLayout(chips)
        hero.addWidget(statement, 14)

        flow = Card(17, 7)
        flow.vbox.addWidget(SectionHeader("数据流", "每一步都可以在设置里改变"))
        nodes = QHBoxLayout()
        nodes.setSpacing(5)
        for title, sub, kind in (
            ("当前窗口", "本机截图", "local"),
            ("裁剪/压缩", "本机处理", "local"),
            ("脱敏/遮罩", "本机处理", "local"),
            ("DeepSeek", "可选上传", "cloud"),
            ("本地结果", "本机数据库", "local"),
        ):
            node = QFrame()
            node.setStyleSheet(
                f"background:{theme.BLUE_SOFT if kind == 'cloud' else theme.GREEN_TINT};"
                f"border:1px solid {'#D8DEFB' if kind == 'cloud' else '#CFE4DC'};border-radius:8px;"
            )
            nl = QVBoxLayout(node)
            nl.setContentsMargins(5, 8, 5, 8)
            nl.setSpacing(1)
            nl.addWidget(label(title, size=8.5, weight=650))
            nl.addWidget(label(sub, "Faint", size=7.5))
            nodes.addWidget(node, 1)
            if title != "本地结果":
                arrow = label("›", "Faint", size=12)
                nodes.addWidget(arrow)
        flow.vbox.addLayout(nodes)
        flow.vbox.addWidget(label(
            "DeepSeek 侧的数据留存取决于其服务条款；学迹无法代为承诺零留存。",
            "Faint", size=8.5, wrap=True,
        ))
        hero.addWidget(flow, 13)
        self.body.addLayout(hero)

        consent = Card(20, 10)
        consent.vbox.addWidget(SectionHeader(
            "屏幕采集授权", "没有这一步，“开始记录”不会采集任何画面"
        ))
        consent_row = QHBoxLayout()
        consent_row.setSpacing(12)
        consent_text = QVBoxLayout()
        consent_text.setSpacing(3)
        consent_text.addWidget(label(
            "允许学迹只截取当前活动窗口，用于本地学习记录与可选的 AI 分类。",
            size=11, weight=600, wrap=True,
        ))
        consent_text.addWidget(label(
            "关闭后立即停止采集；上传关键帧给 DeepSeek 还需要在“设置 → AI 与 DeepSeek”中单独同意。"
            "黑名单窗口不采集。隐私遮罩仍在本地记录，若要停止截图请暂停采集。",
            "Muted", size=9, wrap=True,
        ))
        consent_row.addLayout(consent_text, 1)
        self.consent_chip = Chip("未授权", "amber")
        consent_row.addWidget(self.consent_chip)
        self.consent_toggle = ToggleSwitch(False)
        self.consent_toggle.toggled.connect(self._set_capture_consent)
        consent_row.addWidget(self.consent_toggle)
        self.consent_btn = make_button("同意并开始记录", "Primary", "record", icon_color="#FFFFFF")
        self.consent_btn.clicked.connect(self._consent_and_start)
        consent_row.addWidget(self.consent_btn)
        consent.vbox.addLayout(consent_row)
        self.body.addWidget(consent)

        perms = Card(20, 10)
        perms.vbox.addWidget(SectionHeader("权限状态", "Windows 桌面版不需要管理员权限"))
        grid = QHBoxLayout()
        grid.setSpacing(10)
        self.perm_screen = self._perm("屏幕捕获", "用于当前活动窗口截图", "检测中")
        self.perm_window = self._perm("活动窗口信息", "读取应用名和标题用于分类", "可用")
        self.perm_start = self._perm("开机启动", "可选；关闭后手动启动", "未开启")
        self.perm_net = self._perm("网络 / DeepSeek", "仅 HTTPS，可选", "按模式")
        for w in (self.perm_screen, self.perm_window, self.perm_start, self.perm_net):
            grid.addWidget(w, 1)
        perms.vbox.addLayout(grid)
        self.body.addWidget(perms)

        rules = Card(20, 9)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("黑名单与规则", "应用 / 标题 / 域名；支持正则"))
        head.addStretch(1)
        add_btn = make_button("添加规则", "Secondary", "plus")
        add_btn.clicked.connect(self._add_rule)
        head.addWidget(add_btn)
        rules.vbox.addLayout(head)
        self.rules_box = QVBoxLayout()
        self.rules_box.setSpacing(0)
        rules.vbox.addLayout(self.rules_box)
        self.body.addWidget(rules)

        lower = QHBoxLayout()
        lower.setSpacing(16)
        audit = Card(20, 8)
        audit.vbox.addWidget(SectionHeader("最近审计", "只记事件，不记录画面内容"))
        self.audit_box = QVBoxLayout()
        self.audit_box.setSpacing(0)
        audit.vbox.addLayout(self.audit_box)
        lower.addWidget(audit, 15)

        uploads = Card(20, 8)
        uploads.vbox.addWidget(SectionHeader("最近 30 天", "上传与暂停情况"))
        self.upload_stats = {}
        for key, text in (("frames", "上传关键帧"), ("segments", "上传片段"), ("pauses", "暂停次数")):
            row = QHBoxLayout()
            row.addWidget(label(text, "Faint", size=10))
            row.addStretch(1)
            v = label("0", size=15, weight=700)
            self.upload_stats[key] = v
            row.addWidget(v)
            uploads.vbox.addLayout(row)
        clear_pref = make_button("清除学习偏好记忆", "Secondary", "trash")
        clear_pref.clicked.connect(self._clear_prefs)
        uploads.vbox.addWidget(clear_pref)
        lower.addWidget(uploads, 9)
        self.body.addLayout(lower)
        self.body.addStretch(1)

    def _perm(self, title: str, desc: str, state: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Inset")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(3)
        top = QHBoxLayout()
        top.addWidget(label(title, size=10.5, weight=600))
        top.addStretch(1)
        chip = Chip(state, "plain")
        top.addWidget(chip)
        lay.addLayout(top)
        lay.addWidget(label(desc, "Faint", size=8.5, wrap=True))
        card._chip = chip
        return card

    def on_show(self, **kwargs):
        self._refresh()

    def refresh(self, **kwargs):
        self._refresh()

    def _set_capture_consent(self, enabled: bool):
        enabled = bool(enabled)
        self.ctx.db.set_setting("privacy.consent_capture", enabled)
        self.ctx.capture.reload_settings()
        if not enabled:
            self.ctx.stop_recording()
        else:
            self.ctx.banner.emit(
                "屏幕采集已授权。点“开始记录”后，学习、工作、娱乐窗口都会记录。",
                "info",
            )
        self._refresh()

    def _consent_and_start(self):
        if not bool(self.ctx.db.setting("privacy.consent_capture", False)):
            self.ctx.db.set_setting("privacy.consent_capture", True)
            self.ctx.capture.reload_settings()
        self.ctx.start_recording()
        self._refresh()

    def _refresh(self):
        consent = bool(self.ctx.db.setting("privacy.consent_capture", False))
        self.consent_toggle.blockSignals(True)
        self.consent_toggle.setChecked(consent)
        self.consent_toggle.blockSignals(False)
        self.consent_chip.setText("已授权" if consent else "未授权")
        self.consent_chip.set_kind("green" if consent else "amber")
        if consent and self.ctx.capture.enabled and not self.ctx.capture.is_paused():
            self.consent_btn.setText("记录中")
            self.consent_btn.setEnabled(False)
        else:
            self.consent_btn.setText(
                "继续记录" if consent and self.ctx.capture.enabled else
                ("开始记录" if consent else "同意并开始记录")
            )
            self.consent_btn.setEnabled(True)

        last = self.ctx.db.last_sample()
        self.perm_screen._chip.setText(
            "已采集" if last else ("已授权" if consent else "未授权")
        )
        self.perm_screen._chip.set_kind("green" if consent else "plain")
        self.perm_start._chip.setText("已开启" if win32.is_autostart_enabled() else "未开启")
        self.perm_start._chip.set_kind("green" if win32.is_autostart_enabled() else "plain")
        mode = str(self.ctx.db.setting("analysis.mode", "vision"))
        self.perm_net._chip.setText({"vision": "视觉上传", "text": "仅文本", "local": "不联网"}.get(mode, mode))
        self.perm_net._chip.set_kind("blue" if mode == "vision" else "plain")
        self._refresh_rules()
        self._refresh_audit()
        since = now_ms() - 30 * 86400_000
        uploads = self.ctx.db.uploads_since(since)
        self.upload_stats["frames"].setText(str(uploads["frames"]))
        self.upload_stats["segments"].setText(str(uploads["segments"]))
        pauses = int(self.ctx.db.scalar(
            "SELECT COUNT(*) FROM audit_events WHERE event_type='pause' AND occurred_at>=?", (since,), 0
        ))
        self.upload_stats["pauses"].setText(str(pauses))

    def _refresh_rules(self):
        while self.rules_box.count():
            item = self.rules_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rules = self.ctx.db.query("SELECT * FROM app_rules ORDER BY match_type, pattern")
        if not rules:
            self.rules_box.addWidget(label("还没有规则。", "Faint", size=10))
            return
        for rule in rules:
            row = QWidget()
            row.setMinimumHeight(42)
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 7, 0, 7)
            lay.setSpacing(9)
            icon_box = QFrame()
            icon_box.setFixedSize(28, 28)
            icon_box.setStyleSheet(f"background:{theme.SURFACE_2};border-radius:8px;")
            il = QHBoxLayout(icon_box)
            il.setContentsMargins(7, 7, 7, 7)
            il.addWidget(IconWidget("shield" if rule["action"] == "pause" else "activity", theme.MUTED, 14))
            lay.addWidget(icon_box)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(label(rule["pattern"], size=10.5, weight=550))
            kind = {"app": "应用", "title": "窗口标题", "domain": "域名"}.get(rule["match_type"], rule["match_type"])
            action = {"pause": "不截屏", "flag": "本地记录不上传", "allow": "允许"}.get(rule["action"], rule["action"])
            col.addWidget(label(f"{kind} · {action} · {rule.get('note') or ''}", "Faint", size=8.5))
            lay.addLayout(col, 1)
            sw = ToggleSwitch(bool(rule["enabled"]))
            sw.toggled.connect(lambda checked, rid=rule["id"]: self._toggle_rule(rid, checked))
            lay.addWidget(sw)
            delete = make_button("", "Ghost", "trash", height=28)
            delete.setFixedWidth(30)
            delete.clicked.connect(lambda _=False, rid=rule["id"]: self._delete_rule(rid))
            lay.addWidget(delete)
            self.rules_box.addWidget(row)
            line = QFrame(); line.setObjectName("Hr"); line.setFixedHeight(1)
            self.rules_box.addWidget(line)

    def _refresh_audit(self):
        while self.audit_box.count():
            item = self.audit_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = self.ctx.db.audits(9)
        if not rows:
            self.audit_box.addWidget(label("还没有审计事件。", "Faint", size=10))
            return
        for row in rows:
            line = QWidget()
            line.setMinimumHeight(28)
            lay = QHBoxLayout(line)
            lay.setContentsMargins(0, 6, 0, 6)
            lay.setSpacing(8)
            t = label(fmt_datetime(row["occurred_at"]), "Faint", size=8)
            t.setFixedWidth(82)
            lay.addWidget(t)
            text = EVENT_TEXT.get(row["event_type"], row["event_type"])
            lay.addWidget(label(text, size=9.5, weight=550), 1)
            detail = ""
            try:
                d = json.loads(row["detail_json"] or "{}")
                if row["event_type"] == "upload":
                    detail = f"{d.get('frames', 0)} 张"
                elif row["event_type"] in {"pause", "resume"}:
                    detail = d.get("reason", "")
                elif row["event_type"] == "delete":
                    detail = d.get("scope", "")
            except Exception:
                pass
            lay.addWidget(label(detail, "Faint", size=8.5))
            self.audit_box.addWidget(line)

    def _add_rule(self):
        dlg = RuleDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        v = dlg.values()
        self.ctx.db.add_rule(v["match_type"], v["pattern"], v["action"], "custom", v["note"])
        self.ctx.db.audit("rule_added", {"match_type": v["match_type"], "action": v["action"]})
        self.ctx.capture.reload_settings()
        self._refresh_rules()

    def _toggle_rule(self, rid: str, enabled: bool):
        self.ctx.db.update_rule(rid, enabled=int(enabled))
        self.ctx.capture.reload_settings()

    def _delete_rule(self, rid: str):
        if ConfirmDialog.ask(self, "删除这条规则？", "删除后该应用/标题将不再被自动跳过。", "删除", danger=True):
            self.ctx.db.delete_rule(rid)
            self.ctx.capture.reload_settings()
            self._refresh_rules()

    def _probe(self):
        ok, message, _ = self.ctx.capture.probe()
        self.perm_screen._chip.setText("正常" if ok else "需检查")
        self.perm_screen._chip.set_kind("green" if ok else "red")
        self.ctx.banner.emit(("屏幕捕获自检通过：" if ok else "屏幕捕获自检失败：") + message,
                             "info" if ok else "error")

    def _clear_prefs(self):
        if not ConfirmDialog.ask(
            self, "清除学习偏好记忆？",
            "会删除你最近对片段分类/主题的纠正记录。已生成的会话摘要不会回滚。",
            "清除", danger=True,
        ):
            return
        self.ctx.db.execute("DELETE FROM corrections")
        self.ctx.db.execute("DELETE FROM revisions")
        self.ctx.db.audit("corrections_clear", {})
        self.ctx.banner.emit("学习偏好记忆已清除。", "info")
