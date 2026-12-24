from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ... import win32
from ...db import add_days, day_of, now_ms
from ...paths import is_portable
from ...services.storage import copy_data_root
from ...location import write_data_root
from ...utils import fmt_bytes, fmt_datetime, fmt_duration, fmt_hm
from .. import theme
from ..widgets import (
    Card,
    Chip,
    ConfirmDialog,
    Donut,
    EmptyState,
    SectionHeader,
    label,
    make_button,
)
from .base import PageBase


class DataPage(PageBase):
    title = "本地数据仓库"
    subtitle = "所有截图、结果与设置默认只在本机；按保留期自动清理"

    def __init__(self, ctx, main, parent=None):
        super().__init__(ctx, main, parent)
        self._build()

    def _build(self):
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(label("数据与空间", "H2", size=23, weight=650))
        top.addStretch(1)
        self.move_btn = make_button("迁移数据目录（含缓存）", "Secondary", "external")
        self.move_btn.clicked.connect(self._move_data)
        top.addWidget(self.move_btn)
        self.open_btn = make_button("打开数据目录", "Secondary", "folder")
        self.open_btn.clicked.connect(lambda: win32.open_folder(self.ctx.paths.root))
        top.addWidget(self.open_btn)
        self.clean_btn = make_button("立即清理", "Secondary", "refresh")
        self.clean_btn.clicked.connect(self._clean)
        top.addWidget(self.clean_btn)
        self.body.addLayout(top)

        from ..portfolio import Portfolio
        self.portfolio=Portfolio(self.ctx,self.main)
        self.body.addWidget(self.portfolio)
        hero = QHBoxLayout()
        hero.setSpacing(16)
        storage = Card(22, 8)
        storage.vbox.addWidget(SectionHeader("本地占用", "按内容类型统计，不含系统缓存"))
        row = QHBoxLayout()
        row.setSpacing(24)
        self.donut = Donut()
        row.addWidget(self.donut, 0, Qt.AlignmentFlag.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(7)
        self.legend_box = QVBoxLayout()
        self.legend_box.setSpacing(7)
        col.addLayout(self.legend_box)
        col.addStretch(1)
        row.addLayout(col, 1)
        storage.vbox.addLayout(row)
        path = QFrame()
        path.setObjectName("Inset")
        pl = QHBoxLayout(path)
        pl.setContentsMargins(9, 7, 9, 7)
        self.path_label = label(str(self.ctx.paths.root), "Faint", size=8)
        self.path_label.setToolTip(str(self.ctx.paths.root))
        pl.addWidget(self.path_label, 1)
        pl.addStretch(0)
        storage.vbox.addWidget(path)
        hero.addWidget(storage, 14)

        counts = Card(20, 9)
        counts.vbox.addWidget(SectionHeader("数据量", "清理前先确认影响范围"))
        self.count_labels = {}
        for key, text in (
            ("capture_samples", "采集样本"), ("analysis_segments", "分析片段"),
            ("study_sessions", "学习会话"), ("api_usage", "API 请求"),
            ("reports", "报告快照"), ("audit_events", "审计事件"),
        ):
            row = QHBoxLayout()
            row.addWidget(label(text, "Faint", size=10))
            row.addStretch(1)
            v = label("0", size=11, weight=600)
            self.count_labels[key] = v
            row.addWidget(v)
            counts.vbox.addLayout(row)
        self.disk_label = label("", "Faint", size=9)
        counts.vbox.addWidget(self.disk_label)
        hero.addWidget(counts, 8)
        self.body.addLayout(hero)

        retention = Card(20, 9)
        head = QHBoxLayout()
        head.addWidget(SectionHeader("保留期", "只清理缓存与原始证据，不删除已生成的统计"))
        head.addStretch(1)
        self.retention_save = make_button("保存保留期", "Secondary")
        self.retention_save.clicked.connect(self._save_retention)
        head.addWidget(self.retention_save)
        retention.vbox.addLayout(head)
        grid = QHBoxLayout()
        grid.setSpacing(12)
        self.retention_spins = {}
        for key, text in (
            ("retention.raw_frames_days", "原始帧"),
            ("retention.keyframes_days", "关键帧"),
            ("retention.thumbs_days", "缩略图"),
            ("retention.ai_raw_days", "AI 原文"),
        ):
            col = QVBoxLayout()
            col.setSpacing(3)
            col.addWidget(label(text, "Faint", size=9.5))
            spin = QSpinBox()
            spin.setRange(1, 3650)
            spin.setSuffix(" 天")
            self.retention_spins[key] = spin
            col.addWidget(spin)
            grid.addLayout(col, 1)
        retention.vbox.addLayout(grid)
        retention.vbox.addWidget(label(
            "清理在每天凌晨执行；截图文件按修改时间删除，AI 总结、时长与会话摘要保留。",
            "Faint", size=9, wrap=True,
        ))
        self.body.addWidget(retention)

        actions = QHBoxLayout()
        actions.setSpacing(16)
        backup = Card(18, 8)
        backup.vbox.addWidget(SectionHeader("备份与导出", "备份包含数据库与报告，不包含 API Key"))
        row = QHBoxLayout()
        b1 = make_button("备份数据库", "Secondary", "download")
        b1.clicked.connect(self._backup)
        b2 = make_button("导出本周 Markdown", "Secondary", "external")
        b2.clicked.connect(self._export_week)
        b3 = make_button("打开导出目录", "Ghost", "folder")
        b3.clicked.connect(lambda: win32.open_folder(self.ctx.paths.exports))
        row.addWidget(b1); row.addWidget(b2); row.addWidget(b3); row.addStretch(1)
        backup.vbox.addLayout(row)
        actions.addWidget(backup, 1)

        danger = Card(18, 8)
        danger.setStyleSheet(
            f"QFrame#Card{{background:#FFFCFB;border:1px solid #E9C9C5;border-radius:16px;}}"
        )
        danger.vbox.addWidget(SectionHeader("删除数据", "不可撤销；删除前请先备份"))
        row = QHBoxLayout()
        self.day_combo = QComboBox()
        for i in range(14):
            d = add_days(day_of(now_ms()), -i)
            self.day_combo.addItem(d + (" · 今天" if i == 0 else ""), d)
        row.addWidget(self.day_combo, 1)
        del_day = make_button("删除当天", "DangerOutline")
        del_day.clicked.connect(self._delete_day)
        row.addWidget(del_day)
        del_all = make_button("删除全部", "Danger")
        del_all.clicked.connect(self._delete_all)
        row.addWidget(del_all)
        danger.vbox.addLayout(row)
        actions.addWidget(danger, 1)
        self.body.addLayout(actions)
        self.body.addStretch(1)
        self._refresh()

    def on_show(self, **kwargs):
        self._refresh()

    def refresh(self, **kwargs):
        self._refresh()

    def _refresh(self):
        self.portfolio.refresh()
        stats = self.ctx.db.storage_stats()
        total = sum(stats.values())
        legend = [
            ("原始帧", stats["raw_frames"], theme.GREEN),
            ("关键帧", stats["keyframes"], theme.BLUE),
            ("缩略图", stats["thumbs"], theme.AMBER),
            ("数据库", stats["database"], theme.VIOLET),
            ("导出/日志", stats["exports"] + stats["logs"], "#B9B7AC"),
        ]
        self.donut.set_data(
            [{"sec": size, "color": color} for _name, size, color in legend],
            fmt_bytes(total), "本地总占用",
        )
        while self.legend_box.count():
            item = self.legend_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for name, size, color in legend:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(8)
            dot = QLabel("●"); dot.setStyleSheet(f"color:{color};font-size:9px;")
            lay.addWidget(dot)
            lay.addWidget(label(name, size=10))
            lay.addStretch(1)
            lay.addWidget(label(fmt_bytes(size), "Muted", size=9))
            self.legend_box.addWidget(row)
        counts = self.ctx.db.table_counts()
        for key, value in self.count_labels.items():
            value.setText(f"{counts.get(key, 0):,}")
        free = self.ctx.retention.disk_free_gb()
        self.disk_label.setText(f"磁盘剩余 {free:.1f} GB · 低于 1GB 会暂停采集")
        defaults = {
            "retention.raw_frames_days": 7,
            "retention.keyframes_days": 30,
            "retention.thumbs_days": 30,
            "retention.ai_raw_days": 180,
        }
        for key, spin in self.retention_spins.items():
            spin.setValue(int(self.ctx.db.setting(key, defaults.get(key, 30))))
        last = self.ctx.db.scalar("SELECT MAX(occurred_at) FROM audit_events WHERE event_type='cleanup'", (), 0)
        if last:
            self.disk_label.setToolTip(f"上次清理：{fmt_datetime(last)}")

    def _save_retention(self):
        values = {key: spin.value() for key, spin in self.retention_spins.items()}
        self.ctx.db.set_settings(values)
        self.ctx.db.audit("retention_update", values)
        self.ctx.banner.emit("保留期已更新，将在每日清理时生效。", "info")
        self._refresh()

    def _clean(self):
        result = self.ctx.retention.run_cleanup()
        self.ctx.banner.emit(
            f"清理完成：样本 {result.samples_deleted} 条，文件 {result.files_deleted} 个，"
            f"释放 {fmt_bytes(result.bytes_freed)}。", "info",
        )
        self._refresh()

    def _backup(self):
        default = self.ctx.paths.backups / f"studytrace-{dt.datetime.now():%Y%m%d-%H%M%S}.db"
        path, _ = QFileDialog.getSaveFileName(self, "备份数据库", str(default), "SQLite 数据库 (*.db)")
        if not path:
            return
        try:
            self.ctx.db.backup_to(Path(path))
            self.ctx.banner.emit(f"备份完成：{path}（不含 API Key）", "info")
        except Exception as exc:
            self.ctx.banner.emit(f"备份失败：{type(exc).__name__}", "error")

    def _export_week(self):
        try:
            path = self.ctx.reports.export_markdown("weekly", self.ctx.today())
            self.ctx.banner.emit(f"已导出本周：{path}", "info")
        except Exception as exc:
            self.ctx.banner.emit(f"导出失败：{type(exc).__name__}", "error")

    def _move_data(self):
        if is_portable():
            self.ctx.banner.emit("当前是便携模式，数据固定在程序目录；请移除 portable.flag 或使用普通安装版迁移。", "warn")
            return
        parent = QFileDialog.getExistingDirectory(
            self, "选择新的数据存放位置（会创建 StudyTraceData 子目录）", str(Path.home())
        )
        if not parent:
            return
        target = Path(parent) / "StudyTraceData"
        if target.resolve() == self.ctx.paths.root.resolve():
            self.ctx.banner.emit("目标目录就是当前数据目录。", "warn")
            return
        try:
            target.resolve().relative_to(self.ctx.paths.root.resolve())
            self.ctx.banner.emit("目标目录不能位于当前数据目录内部。", "error")
            return
        except ValueError:
            pass
        if target.exists() and any(target.iterdir()):
            QMessageBox.warning(self, "目录不是空的", f"{target}\n\n请选择其他位置，或先清空该目录。")
            return
        stats = self.ctx.db.storage_stats()
        estimated = sum(stats.values())
        if not ConfirmDialog.ask(
            self,
            "迁移数据目录？",
            f"将把当前数据（约 {fmt_bytes(estimated)}）复制到：\n{target}\n\n"
            "迁移期间会暂停采集和分析；完成后应用会自动重启。原目录会保留，作为备份。",
            "开始迁移",
        ):
            return
        progress = QProgressDialog("正在准备迁移…", "", 0, 100, self)
        progress.setWindowTitle("迁移数据目录")
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.show()
        QApplication.processEvents()
        try:
            counts = self.ctx.prepare_data_move()
            progress.setLabelText("正在复制数据库、截图和报告…")

            def on_progress(done: int, total: int, name: str):
                progress.setMaximum(max(1, total))
                progress.setValue(done)
                progress.setLabelText(f"正在复制 {done}/{total}\n{name}")
                QApplication.processEvents()

            result = copy_data_root(self.ctx.paths, target, counts, progress=on_progress)
            progress.close()
            if result.ok:
                try:
                    write_data_root(result.target)
                except Exception as exc:
                    QMessageBox.critical(
                        self, "迁移写入失败",
                        f"文件已复制，但无法写入位置指针：{type(exc).__name__}\n"
                        "应用会继续使用旧目录；请检查目标目录权限后重试。",
                    )
                    self.main.restart_application()
                    return
                QMessageBox.information(
                    self, "迁移完成",
                    f"已将 {result.files} 个文件（{fmt_bytes(result.bytes)}）复制到：\n{result.target}\n\n"
                    "应用即将重启并使用新目录。原目录保留，可在确认无误后自行删除。",
                )
            else:
                QMessageBox.critical(
                    self, "迁移失败",
                    f"{result.error}\n\n旧数据没有被修改。应用将重启并继续使用旧目录。",
                )
            self.main.restart_application()
        except Exception as exc:
            progress.close()
            QMessageBox.critical(
                self, "迁移失败",
                f"{type(exc).__name__}: {exc}\n\n应用将重启；旧数据保持原样。",
            )
            self.main.restart_application()

    def _delete_day(self):
        day = self.day_combo.currentData()
        if not day:
            return
        ok = ConfirmDialog.ask(
            self, f"删除 {day} 的数据？",
            "将删除当天的样本、截图、片段、会话、任务、日目标、计时、手记、笔记及相关练习记录。导出和备份保留。",
            "删除当天", danger=True,
        )
        if not ok:
            return
        counts = self.ctx.retention.delete_day(day)
        self.ctx.focus.reconcile()
        self.ctx.capture.reset_cache()
        self.ctx.sessions.rebuild_day(day)
        self.ctx.data_changed.emit(day)
        self.ctx.banner.emit(
            f"已删除 {day}：{counts['samples']} 个样本、{counts['segments']} 个片段。", "info"
        )
        self._refresh()

    def _delete_all(self):
        ok = ConfirmDialog.ask(
            self, "删除全部本地数据？",
            "这会删除所有业务记录，包括截图、会话、报告、任务、目标、计时、手记、笔记和答题记录，并清除本机 API Key。导出和备份保留。"
            "设置与隐私规则会保留。此操作不可撤销。",
            "删除全部", require_text="删除", danger=True,
        )
        if not ok:
            return
        self.ctx.retention.delete_all_data()
        self.ctx.focus.reconcile()
        self.ctx.capture.reset_cache()
        self.ctx.capture.set_enabled(False)
        self.ctx.secrets.clear()
        self.ctx.db.set_settings({
            "privacy.consent_upload": False,
            "privacy.consent_capture": False,
            "monitor.enabled": False,
        })
        self.ctx.analysis.set_ai_enabled(False)
        self.ctx.analysis.clear_block()
        self.ctx.sessions.rebuild_recent(2)
        self.ctx.data_changed.emit(day_of(now_ms()))
        self.ctx.banner.emit("全部本地业务数据与 API Key 已删除。", "info")
        self._refresh()
