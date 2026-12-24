from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .. import win32
from ..db import day_of, now_ms
from ..utils import fmt_date_cn, fmt_hm, fmt_time
from . import icons, theme
from .floating import FloatingWidget
from .pages.dashboard import DashboardPage
from .pages.data import DataPage
from .pages.live import LivePage
from .pages.privacy import PrivacyPage
from .pages.report import ReportPage
from .pages.session import SessionDetailPage
from .pages.settings import SettingsPage
from .pages.timeline import TimelinePage
from .widgets import (
    Avatar,
    Banner,
    Chip,
    IconWidget,
    NavButton,
    SearchDialog,
    UploadPreviewDialog,
    label,
    make_button,
)

log = logging.getLogger(__name__)

HOTKEY_ID = 0x5354

from .pages.coach import PlanPage, ReviewPage

NAV_ITEMS = [
    ("学习", [
        ("dashboard", "今日概览", "home"),
        ("live", "实时监测", "activity"),
        ("timeline", "时间线", "clock"),
        ("plan", "计划与专注", "spark"),
        ("review", "智能复习", "book"),
        ("report", "学习报告", "chart"),
    ]),
    ("系统", [
        ("data", "本地数据", "database"),
        ("settings", "设置", "settings"),
        ("privacy", "隐私与权限", "shield"),
    ]),
]


class MainWindow(QMainWindow):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.quit_callback = None
        self.restart_callback = None
        self._force_close = False
        self._native_registered = False
        self._nav_buttons: dict[str, NavButton] = {}
        self._history: list[tuple[str, dict[str, Any]]] = []
        self._current_key = "dashboard"
        self.floating: FloatingWidget | None = None
        self.tray: QSystemTrayIcon | None = None
        self._build_window()
        self._build_tray()
        self._wire()
        self._update_sidebar()
        QTimer.singleShot(50, self._post_show_init)

    # ------------------------------------------------------------------ shell
    def _build_window(self):
        self.setWindowTitle("学迹 StudyTrace")
        self.setWindowIcon(icons.app_icon())
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.center() - self.rect().center())
        root = QWidget()
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.sidebar = self._build_sidebar()
        outer.addWidget(self.sidebar)
        main_area = QWidget()
        main_lay = QVBoxLayout(main_area)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)
        self.topbar = self._build_topbar()
        main_lay.addWidget(self.topbar)
        self.banner_holder = QWidget()
        bl = QHBoxLayout(self.banner_holder)
        bl.setContentsMargins(30, 8, 32, 0)
        self.banner = Banner()
        bl.addWidget(self.banner)
        self.banner_holder.hide()
        main_lay.addWidget(self.banner_holder)
        self.stack = QStackedWidget()
        # Pages are constructed on first visit. This keeps idle memory down:
        # the app usually sits in the tray and never needs all eight pages.
        self.page_classes = {
            "dashboard": DashboardPage,
            "live": LivePage,
            "timeline": TimelinePage,
            "plan": PlanPage,
            "review": ReviewPage,
            "report": ReportPage,
            "data": DataPage,
            "settings": SettingsPage,
            "privacy": PrivacyPage,
            "session": SessionDetailPage,
        }
        self.pages: dict[str, Any] = {}
        main_lay.addWidget(self.stack, 1)
        outer.addWidget(main_area, 1)
        self._banner_timer = QTimer(self)
        self._banner_timer.setSingleShot(True)
        self._banner_timer.timeout.connect(self._hide_banner)
        self._sidebar_timer = QTimer(self)
        self._sidebar_timer.setInterval(30_000)
        self._sidebar_timer.timeout.connect(self._update_sidebar)
        self._sidebar_timer.start()
        self.set_widget_enabled(bool(self.ctx.db.setting("app.widget_enabled", False)), initial=True)

    def _build_sidebar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("Sidebar")
        bar.setFixedWidth(228)
        lay = QVBoxLayout(bar)
        lay.setContentsMargins(14, 20, 14, 14)
        lay.setSpacing(0)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 8, 20)
        brand.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.make_app_pixmap(36))
        mark.setFixedSize(36, 36)
        brand.addWidget(mark)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label("学迹", size=17, weight=700))
        sub = label("STUDYTRACE", size=7.5, weight=600, color=theme.FAINT)
        sub.setStyleSheet("letter-spacing:1.4px;color:#98A09A;font-size:7.5px;font-weight:600;")
        col.addWidget(sub)
        brand.addLayout(col)
        brand.addStretch(1)
        lay.addLayout(brand)
        for group, items in NAV_ITEMS:
            lay.addWidget(label(group, size=9, weight=700, color=theme.FAINT))
            lay.itemAt(lay.count() - 1).widget().setContentsMargins(12, 0, 0, 7)
            for key, text, icon_name in items:
                btn = NavButton(text, icon_name)
                btn.clicked.connect(lambda _=False, k=key: self.navigate(k))
                self._nav_buttons[key] = btn
                lay.addWidget(btn)
            lay.addSpacing(13)
        lay.addStretch(1)
        status = QFrame()
        status.setObjectName("Card")
        status.setStyleSheet(
            f"QFrame#Card{{background:{theme.SURFACE};border:1px solid {theme.LINE};border-radius:13px;}}"
        )
        sl = QVBoxLayout(status)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(4)
        row = QHBoxLayout()
        self.side_dot = QWidget()
        self.side_dot.setFixedSize(7, 7)
        self.side_dot.setStyleSheet(f"background:{theme.GREEN};border-radius:3px;")
        row.addWidget(self.side_dot)
        self.side_status = label("监测中", size=10.5, weight=650)
        row.addWidget(self.side_status)
        row.addStretch(1)
        self.timer_link=make_button("", "Link")
        self.timer_link.clicked.connect(self._open_focus)
        row.addWidget(self.timer_link)
        self.ctx.focus.changed.connect(self._timer_changed)
        self.ctx.focus.finished.connect(self._timer_finished)
        self._timer_changed()
        sl.addLayout(row)
        self.side_time = label("今日已学 0m", "Muted", size=9)
        sl.addWidget(self.side_time)
        self.side_toggle = make_button("暂停", "Link")
        self.side_toggle.clicked.connect(self._toggle_monitor)
        sl.addWidget(self.side_toggle)
        lay.addWidget(status)
        profile = QHBoxLayout()
        profile.setContentsMargins(8, 8, 0, 0)
        profile.setSpacing(9)
        profile.addWidget(Avatar("学", 30))
        pc = QVBoxLayout()
        pc.setSpacing(0)
        pc.addWidget(label("本地空间", size=10.5, weight=600))
        pc.addWidget(label("本地优先 · v1.10.0", size=8, color=theme.FAINT))
        profile.addLayout(pc)
        profile.addStretch(1)
        lay.addLayout(profile)
        return bar

    def _build_topbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("Topbar")
        bar.setFixedHeight(72)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(30, 0, 28, 0)
        lay.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.page_title = label("今日概览", "PageTitle", size=21, weight=650)
        self.page_sub = label("今天，学得怎么样？", "PageSub", size=10.5)
        col.addWidget(self.page_title)
        col.addWidget(self.page_sub)
        lay.addLayout(col)
        lay.addStretch(1)
        search = QLineEdit()
        search.setPlaceholderText("全局搜索   Ctrl+K")
        search.setFixedWidth(196)
        search.setClearButtonEnabled(True)
        search.addAction(icons.make_icon("search", theme.FAINT, 14), QLineEdit.ActionPosition.LeadingPosition)
        search.returnPressed.connect(self._open_search)
        search.setToolTip("搜索会话、任务、复习笔记和学习手记（Ctrl+K）")
        self.search = search
        lay.addWidget(search)
        self.analysis_btn = make_button("", "Ghost", "spark", height=34, tooltip="立即分析当前片段")
        self.analysis_btn.setFixedWidth(36)
        self.analysis_btn.clicked.connect(self.ctx.analyze_now)
        lay.addWidget(self.analysis_btn)
        self.status_btn = QPushButton("● 监测中")
        self.status_btn.setObjectName("StatusPill")
        self.status_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.status_btn.setFixedHeight(34)
        self.status_btn.setStyleSheet(
            f"QPushButton{{background:{theme.SURFACE};border:1px solid {theme.LINE};"
            f"border-radius:9px;font-size:10.5px;font-weight:600;padding:0 10px;color:{theme.INK_2};}}"
        )
        self.status_btn.setMenu(self._build_status_menu())
        self.record_btn = make_button("开始记录", "Primary", "record", height=34)
        self.record_btn.setToolTip("开始记录所有前台窗口（隐私规则与学迹自身窗口除外）")
        self.record_btn.clicked.connect(self._toggle_recording)
        lay.addWidget(self.record_btn)
        lay.addWidget(self.status_btn)
        avatar = Avatar("学", 32)
        avatar.setCursor(Qt.CursorShape.PointingHandCursor)
        avatar.mouseReleaseEvent = lambda _e: self.navigate("settings")
        lay.addWidget(avatar)
        shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        shortcut.activated.connect(self._open_search)
        return bar

    def _build_status_menu(self) -> QMenu:
        menu = QMenu(self)
        a10 = menu.addAction("暂停 10 分钟")
        a10.triggered.connect(lambda: self.ctx.pause_monitoring(10))
        a30 = menu.addAction("暂停 30 分钟")
        a30.triggered.connect(lambda: self.ctx.pause_monitoring(30))
        atoday = menu.addAction("暂停到今天结束")
        atoday.triggered.connect(lambda: self.ctx.pause_monitoring(0))
        menu.addSeparator()
        self.mask_action = menu.addAction("隐私遮罩（不上传）")
        self.mask_action.setCheckable(True)
        self.mask_action.triggered.connect(lambda checked: self.ctx.toggle_privacy_mask(checked))
        menu.addSeparator()
        resume = menu.addAction("恢复监测")
        resume.triggered.connect(self.ctx.resume_monitoring)
        menu.addSeparator()
        quit_action = menu.addAction("退出学迹")
        quit_action.triggered.connect(self.request_quit)
        return menu

    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(icons.app_icon(), self)
        menu = QMenu()
        self.tray_status = menu.addAction("学迹 · 监测中")
        self.tray_status.setEnabled(False)
        menu.addSeparator()
        open_action = menu.addAction("打开学迹")
        open_action.triggered.connect(self.show_window)
        pause30 = menu.addAction("暂停 30 分钟")
        pause30.triggered.connect(lambda: self.ctx.pause_monitoring(30))
        resume = menu.addAction("恢复监测")
        resume.triggered.connect(self.ctx.resume_monitoring)
        menu.addSeparator()
        self.tray_mask = menu.addAction("隐私遮罩")
        self.tray_mask.setCheckable(True)
        self.tray_mask.triggered.connect(lambda checked: self.ctx.toggle_privacy_mask(checked))
        self.tray_widget = menu.addAction("桌面悬浮窗")
        self.tray_widget.setCheckable(True)
        self.tray_widget.triggered.connect(self.set_widget_enabled)
        menu.addSeparator()
        quit_action = menu.addAction("退出学迹")
        quit_action.triggered.connect(self.request_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_window()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
            else None
        )
        self.tray.setToolTip("学迹 · 本地学习监测")
        self.tray.show()

    def _wire(self):
        self.ctx.monitor_changed.connect(self._apply_monitor_state)
        self.ctx.coach_message.connect(self._coach_message)
        self.ctx.banner.connect(self.show_banner)
        self.ctx.data_changed.connect(lambda _day: self._update_sidebar())
        self.ctx.analysis_changed.connect(lambda _: self._update_analysis_button())
        self.ctx.analysis.preview_requested.connect(self._show_upload_preview)
        self._update_analysis_button()

    def _open_focus(self):
        self.navigate("plan")
        self.pages["plan"].verticalScrollBar().setValue(0)

    def _timer_changed(self):
        timer=self.ctx.focus
        if timer.row:
            self.timer_link.setText(("Ⅱ " if not timer.running else "")+timer.display())
        else:
            self.timer_link.setText("专注计时")

    def _timer_finished(self, text):
        self.show_banner(text, "info")
        if self.tray and not self.isActiveWindow():
            self.tray.showMessage("学迹 · 计时结束",text,QSystemTrayIcon.MessageIcon.Information,6000)

    def _coach_message(self, text):
        self.show_banner(text, "info")
        if self.tray and not self.isActiveWindow():
            self.tray.showMessage("学迹 · 专注提醒", text, QSystemTrayIcon.MessageIcon.Information, 7000)
        if self.floating and self.floating.isVisible():
            self.floating.setToolTip(text)
            self.floating.title.setText("休息 5 分钟" if "休息" in text else "回到任务 · 专注 20 分钟")
            QTimer.singleShot(12000, self.floating._refresh)

    def _show_upload_preview(self, info: dict):
        paths = []
        for rel in info.get("paths", []):
            resolved = self.ctx.paths.resolve_safe(rel)
            if resolved:
                paths.append(str(resolved))
        if not paths:
            self.ctx.analysis.resolve_preview(info.get("segment_id", ""), False)
            return
        self.show_window()
        dialog = UploadPreviewDialog(info, paths, self)
        approved = dialog.exec() == dialog.DialogCode.Accepted
        self.ctx.analysis.resolve_preview(info.get("segment_id", ""), approved)
        if approved:
            self.show_banner("已允许这一段上传；图片会裁剪、压缩后发送。", "info")
        else:
            self.show_banner("这一段仅保留在本地，不会上传。", "info")

    # ------------------------------------------------------------------ nav
    def navigate(self, key: str, *, record: bool = True, **kwargs):
        if key not in self.page_classes:
            key = "dashboard"
        if key == "session" and not kwargs.get("session_id"):
            key = "timeline"
        if record and self._current_key != key:
            self._history.append((self._current_key, {}))
            if len(self._history) > 20:
                self._history.pop(0)
        if key not in self.pages:
            page = self.page_classes[key](self.ctx, self)
            self.pages[key] = page
            self.stack.addWidget(page)
            for spin in page.findChildren(QAbstractSpinBox):
                spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self._current_key = key
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        for k, btn in self._nav_buttons.items():
            btn.setChecked(k == key)
        if key == "session":
            self.page_title.setText("会话详情")
            self.page_sub.setText("证据、判断依据与纠错")
        else:
            self.page_title.setText(getattr(page, "title", ""))
            self.page_sub.setText(getattr(page, "subtitle", ""))
        page.on_show(**kwargs)
        try:
            self.ctx.db.set_setting("app.last_page", key)
        except Exception:
            pass

    def go_back(self):
        if self._history:
            key, kwargs = self._history.pop()
            self.navigate(key, record=False, **kwargs)
        else:
            self.navigate("dashboard", record=False)

    def _open_search(self):
        dlg = SearchDialog(self.ctx.db, self, self.search.text())
        self.search.clear()
        if dlg.exec() and dlg.selected:
            self.navigate(dlg.selected["page"], **dlg.selected["args"])
        dlg.deleteLater()

    # ------------------------------------------------------------------ status/banner
    def _apply_monitor_state(self, state: dict):
        s = state.get("state", "monitoring")
        g = s == "monitoring"
        self.status_btn.setText(f"● {state.get('label', '监测中')}")
        self.status_btn.setStyleSheet(
            f"QPushButton{{background:{theme.SURFACE};border:1px solid {theme.LINE};border-radius:9px;"
            f"font-size:10.5px;font-weight:600;padding:0 10px;"
            f"color:{theme.INK_2 if g else theme.MUTED};}}"
        )
        self.side_status.setText(state.get("label", "监测中"))
        self.side_dot.setStyleSheet(
            f"background:{theme.GREEN if g else theme.FAINT};border-radius:3px;"
        )
        self.side_toggle.setText("暂停" if g else "恢复")
        self._update_record_button(state)
        self.mask_action.setChecked(bool(state.get("privacy_mask")))
        if self.tray:
            self.tray_mask.setChecked(bool(state.get("privacy_mask")))
            self.tray_status.setText(f"学迹 · {state.get('label', '监测中')}")
            self.tray.setToolTip(f"学迹 · {state.get('label', '监测中')}")
        self._update_sidebar()

    def show_banner(self, text: str, level: str = "warn"):
        self.banner.show_message(text, level)
        self.banner_holder.show()
        self._banner_timer.start(12_000 if level == "error" else 8000)
        if level == "error":
            log.warning("UI banner: %s", text)

    def _hide_banner(self):
        self.banner_holder.hide()

    def _update_sidebar(self):
        try:
            view = self.ctx.db.day_view(day_of(now_ms()))
            self.side_time.setText(f"今日已学 {fmt_hm(view['study_sec'])}")
        except Exception:
            pass

    def _update_analysis_button(self):
        state = self.ctx.analysis._state()
        color = theme.BLUE_INK if state.get("active") else theme.MUTED
        self.analysis_btn.setIcon(icons.make_icon("spark", color, 16))
        self.analysis_btn.setToolTip(
            f"立即分析当前片段 · {state.get('label', '')}" if state.get("blocked_reason") else "立即分析当前片段"
        )

    def _update_record_button(self, state: dict | None = None):
        state = state or self.ctx.capture.current_status()
        enabled = bool(state.get("enabled"))
        paused = bool(state.get("paused")) or state.get("state") == "paused"
        if not enabled:
            text, kind, icon = "开始记录", "Primary", "record"
        elif paused:
            text, kind, icon = "继续记录", "Secondary", "play"
        else:
            text, kind, icon = "停止记录", "Danger", "stop"
        self.record_btn.setText(text)
        self.record_btn.setObjectName(kind)
        self.record_btn.setIcon(icons.make_icon(icon, "#FFFFFF" if kind == "Primary" else theme.INK_2, 16))
        self.record_btn.style().unpolish(self.record_btn)
        self.record_btn.style().polish(self.record_btn)

    def _toggle_recording(self):
        if not bool(self.ctx.db.setting("privacy.consent_capture", False)):
            self.show_banner("还没有同意屏幕采集。请先在“隐私与权限”完成授权，再开始记录。", "warn")
            self.navigate("privacy")
            return
        if self.ctx.capture.enabled and not self.ctx.capture.is_paused():
            self.ctx.stop_recording()
        elif self.ctx.capture.enabled:
            self.ctx.resume_monitoring()
        else:
            self.ctx.start_recording()

    def _toggle_monitor(self):
        if self.ctx.capture.is_paused() or not self.ctx.capture.enabled:
            if not self.ctx.capture.enabled:
                if not self.ctx.db.setting("privacy.consent_capture", False):
                    self.show_banner("还没有同意屏幕采集。请到“隐私与权限”完成授权后再开启监测。", "warn")
                    return
                self.ctx.capture.set_enabled(True)
            self.ctx.resume_monitoring()
        else:
            self.ctx.pause_monitoring(30)

    # ------------------------------------------------------------------ floating
    def set_widget_enabled(self, enabled: bool, initial: bool = False):
        if enabled:
            if not self.floating:
                self.floating = FloatingWidget(self.ctx)
                self.floating.open_requested.connect(self.show_window)
                self.floating.pause_requested.connect(lambda: self.ctx.pause_monitoring(10))
                self.floating.resume_requested.connect(self.ctx.resume_monitoring)
                self.floating.closed.connect(lambda: self.set_widget_enabled(False))
            self.floating.show()
            self.floating.raise_()
        elif self.floating:
            self.floating.hide()
        if not initial:
            self.ctx.db.set_setting("app.widget_enabled", bool(enabled))
            if self.tray:
                self.tray_widget.setChecked(bool(enabled))
        else:
            if self.tray:
                self.tray_widget.setChecked(bool(enabled))

    # ------------------------------------------------------------------ lifecycle
    def _post_show_init(self):
        self._register_native()
        last = str(self.ctx.db.setting("app.last_page", "dashboard"))
        self.navigate(last if last in self.page_classes else "dashboard", record=False)
        self._apply_monitor_state(self.ctx.capture.current_status())
        if self.ctx.db.setting("app.widget_enabled", False):
            self.set_widget_enabled(True)

    def _register_native(self):
        if self._native_registered:
            return
        hwnd = int(self.winId())
        win32.register_session_notification(hwnd)
        ok = win32.register_hotkey(hwnd, HOTKEY_ID, win32.MOD_CONTROL | win32.MOD_SHIFT, 0x20)
        if not ok:
            log.warning("Global pause hotkey could not be registered; using in-app shortcut")
            self._hotkey_fallback = QShortcut(QKeySequence("Ctrl+Shift+Space"), self)
            self._hotkey_fallback.activated.connect(self._toggle_monitor)
        self._native_registered = True

    def nativeEvent(self, event_type, message):
        if event_type in (b"windows_generic_MSG", "windows_generic_MSG"):
            try:
                msg = ctypes.cast(int(message), ctypes.POINTER(wt.MSG)).contents
            except Exception:
                return super().nativeEvent(event_type, message)
            if msg.message == win32.WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self._toggle_monitor()
                return True, 0
            if msg.message == win32.WM_POWERBROADCAST:
                if msg.wParam == win32.PBT_APMSUSPEND:
                    self.ctx.on_suspend()
                elif msg.wParam == win32.PBT_APMRESUMEAUTOMATIC:
                    self.ctx.on_resume()
                return True, 0
            if msg.message == win32.WM_WTSSESSION_CHANGE:
                if msg.wParam == win32.WTS_SESSION_LOCK:
                    self.ctx.on_lock()
                elif msg.wParam == win32.WTS_SESSION_UNLOCK:
                    self.ctx.on_unlock()
                return True, 0
            if msg.message == win32.WM_QUERYENDSESSION:
                self.ctx.on_suspend()
                return True, 0
            if msg.message == win32.WM_ENDSESSION:
                self.ctx.on_suspend()
                self.request_quit()
                return True, 0
        return super().nativeEvent(event_type, message)

    def prepare_shutdown(self):
        self._force_close = True
        if self._native_registered:
            hwnd = int(self.winId()) if self.winId() else 0
            if hwnd:
                win32.unregister_hotkey(hwnd, HOTKEY_ID)
                win32.unregister_session_notification(hwnd)
            self._native_registered = False
        if self.floating:
            self.floating.hide()
        if self.tray:
            self.tray.hide()

    def request_quit(self):
        if self.quit_callback:
            self.quit_callback()
        else:
            QApplication.quit()

    def restart_application(self):
        if self.restart_callback:
            self.restart_callback()
        else:
            self.request_quit()

    def closeEvent(self, event: QCloseEvent):
        if self._force_close:
            event.accept()
            return
        if self.ctx.db.setting("app.close_to_tray", True) and self.tray:
            event.ignore()
            self.hide()
            if not self.ctx.db.setting("app.first_tray_hint", False):
                self.ctx.db.set_setting("app.first_tray_hint", True)
                self.tray.showMessage("学迹仍在后台运行", "监测与本地记录继续。双击托盘图标可返回。", QSystemTrayIcon.MessageIcon.Information, 3500)
            return
        event.ignore()
        self.request_quit()

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.windowState() & Qt.WindowState.WindowMinimized:
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
