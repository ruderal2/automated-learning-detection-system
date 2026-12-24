from __future__ import annotations

import gc
import logging
import os
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QPixmapCache

from .db import Database, add_days, day_of, now_ms
from .paths import AppPaths
from .security import SecretStore
from .services.analysis import AnalysisController
from .services.autostart import AutostartService
from .services.capture import CaptureService
from .services.reports import ReportService
from .services.retention import RetentionService
from .services.segments import SegmentBuilder
from .services.sessions import SessionEngine
from .version import __version__

log = logging.getLogger(__name__)


class AppContext(QObject):
    monitor_changed = Signal(dict)
    analysis_changed = Signal(dict)
    data_changed = Signal(str)
    banner = Signal(str, str)
    coach_message = Signal(str)
    capture_preview = Signal(bytes, str)
    quit_requested = Signal()
    tray_message = Signal(str, str)

    def __init__(self, paths: AppPaths, parent: QObject | None = None):
        super().__init__(parent)
        self.paths = paths
        self.db = Database(paths)
        from .services.focus_timer import FocusTimer
        self.focus=FocusTimer(self.db)
        self.secrets = SecretStore(paths.secrets)
        self.capture = CaptureService(self.db, self.paths, self)
        self.segments = SegmentBuilder(self.db, self.paths, self)
        self.sessions = SessionEngine(self.db, self.paths, self)
        self.analysis = AnalysisController(self.db, self.paths, self.secrets, parent=self)
        self.reports = ReportService(self.db, self.paths, self.secrets, parent=self)
        self.retention = RetentionService(self.db, self.paths, self)
        self.autostart = AutostartService(self.db, self)
        self._started = False
        self._stopping = False
        self._prepared_for_move = False
        self._heartbeat = QTimer(self)
        self._heartbeat.setInterval(30_000)
        self._heartbeat.timeout.connect(self._on_heartbeat)
        self._maintenance = QTimer(self)
        self._maintenance.setInterval(10 * 60_000)
        self._maintenance.timeout.connect(self._daily_maintenance)
        self._last_state = {}
        self._wire()
        self.db.set_setting("app.last_start_at", now_ms())
        if not self.db.setting("app.install_id", ""):
            self.db.set_setting("app.install_id", os.urandom(8).hex())
        self._recover_startup()

    # ------------------------------------------------------------------ wiring
    def _wire(self) -> None:
        self.capture.status_changed.connect(self._on_monitor_status)
        self.capture.captured.connect(self._on_captured)
        self.capture.banner.connect(self.banner)
        self.segments.segment_created.connect(self._on_segment_created)
        self.analysis.segment_analyzed.connect(self._on_analyzed)
        self.analysis.state_changed.connect(self._on_analysis_state)
        self.analysis.banner.connect(self.banner)
        self.analysis.budget_notice.connect(
            lambda: self.banner.emit("AI 预算已使用 80%，达到 100% 后将暂停云端分析，本地采集继续。", "warn")
        )
        self.analysis.log_event.connect(lambda text: self.banner.emit(text, "warn"))
        self.reports.narrative_ready.connect(lambda *_: self.data_changed.emit(day_of(now_ms())))
        self.reports.error.connect(lambda text: self.banner.emit(text, "warn"))
        self.retention.warning.connect(self.banner)
        self.sessions.sessions_changed.connect(lambda day: self.data_changed.emit(day))

    def _recover_startup(self) -> None:
        self.previous_unclean = self.paths.crash_marker.exists()
        n = self.db.recover_interrupted_jobs()
        self.recovered_jobs = n
        if n:
            self.db.audit("startup_recovery", {"jobs": n})
            log.info("Recovered %d interrupted analysis jobs", n)
        # Remove stale temp files.
        try:
            for path in self.paths.tmp.glob("*"):
                if path.is_file() and time.time() - path.stat().st_mtime > 3600:
                    path.unlink(missing_ok=True)
        except OSError:
            pass
        check = self.db.integrity_check()
        if check != "ok":
            log.error("SQLite quick_check: %s", check)
            self.banner.emit("本地数据库自检异常，建议在数据页导出备份后重启。", "error")
        self.db.audit("start", {"version": __version__, "recovered_jobs": n})
        # A marker is written on start and cleared on clean exit; its presence
        # is only diagnostic, never used to skip missing data.
        try:
            self.paths.crash_marker.write_text(str(now_ms()), encoding="utf-8")
        except OSError:
            pass

    # ------------------------------------------------------------------ lifecycle
    def use_local_recovery(self):
        if self._started or self._stopping:
            raise RuntimeError("仅启动时可进入恢复模式")
        self.db.set_settings({"analysis.mode": "local", "monitor.recording_started_at": 0,
                              "app.last_page": "dashboard"})
        self.capture.set_enabled(False)
        self.db.audit("local_recovery", {})

    def startup_summary(self):
        from PySide6.QtNetwork import QSslSocket
        return {"previous_unclean": self.previous_unclean, "recovered_jobs": self.recovered_jobs,
                "tls": QSslSocket.activeBackend()}

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self.sessions.rebuild_recent(3)
        self.capture.reload_settings()
        self.capture.start()
        self.segments.start()
        self.analysis.start()
        self._heartbeat.start()
        self._maintenance.start()
        QTimer.singleShot(3000, self._daily_maintenance)
        log.info("App context started")

    def shutdown(self) -> None:
        if self._stopping:
            return
        self._stopping = True
        log.info("App context shutting down")
        t0 = time.perf_counter()
        self._heartbeat.stop()
        self._maintenance.stop()
        self.focus.pause()
        if not self._prepared_for_move:
            try:
                self.segments.finalize_current(min_foreground_sec=60)
            except Exception:
                log.exception("Could not finalize current segment")
            self.capture.shutdown()
            self.segments.stop()
            self.analysis.shutdown()
            self.reports.shutdown()
        self.secrets.forget()
        if not self._prepared_for_move:
            try:
                self.db.set_setting("app.last_shutdown_ms", now_ms())
                self.db.set_setting("app.last_clean_exit", now_ms())
                self.db.audit("shutdown", {"elapsed_ms": int((time.perf_counter() - t0) * 1000)})
                self.db.optimize()
                self.db.close()
            except Exception:
                log.exception("Shutdown persistence failed")
        try:
            self.paths.crash_marker.unlink(missing_ok=True)
        except OSError:
            pass
        log.info("Shutdown complete in %.2fs", time.perf_counter() - t0)

    def on_suspend(self) -> None:
        if self._stopping or self._prepared_for_move:
            return
        log.info("System suspend")
        self.focus.pause()
        self.capture.on_suspend()
        self.db.audit("suspend", {})

    def on_resume(self) -> None:
        if self._stopping or self._prepared_for_move:
            return
        log.info("System resume")
        self.capture.on_resume()
        self.segments.reset_window()
        self.db.audit("resume_system", {})

    def on_lock(self) -> None:
        if self._stopping or self._prepared_for_move:
            return
        log.info("Windows session locked")
        self.focus.pause()
        self.capture.on_lock()
        self.segments.reset_window()
        self.db.audit("session_lock", {})

    def on_unlock(self) -> None:
        if self._stopping or self._prepared_for_move:
            return
        log.info("Windows session unlocked")
        self.capture.on_unlock()
        self.segments.reset_window()
        self.db.audit("session_unlock", {})

    # ------------------------------------------------------------------ signals
    def _on_monitor_status(self, state: dict) -> None:
        self._last_state = state
        self.monitor_changed.emit(state)

    def _on_captured(self, outcome) -> None:
        if outcome.preview:
            self.capture_preview.emit(outcome.preview, outcome.title)
        self.monitor_changed.emit(self.capture.current_status())

    def _on_analysis_state(self, state: dict) -> None:
        self.analysis_changed.emit(state)

    def _on_segment_created(self, segment: dict) -> None:
        self.analysis.wake()
        if segment and segment.get("status") in {"success", "inherited"}:
            day = segment.get("local_day") or day_of(now_ms())
            self.sessions.rebuild_day(day)
            self.data_changed.emit(day)

    def _on_analyzed(self, segment: dict) -> None:
        if not segment:
            return
        day = segment.get("local_day") or day_of(now_ms())
        self.sessions.rebuild_day(day)
        self.data_changed.emit(day)
        # Keep the analysis UI responsive but do not rebuild reports on every
        # segment; reports recompute when opened or explicitly generated.

    def _on_heartbeat(self) -> None:
        if self._stopping or self._prepared_for_move:
            return
        now = now_ms()
        self.db.set_state("heartbeat", {"at": now, "pid": os.getpid()})
        if self._started:
            self.sessions.close_stale(1)
            if self.capture.enabled and not self.capture.is_paused() and not self.capture.privacy_mask:
                from .services.learning import reminder
                message = reminder(self.db,now)
                if message:
                    self.coach_message.emit(message)
        if now % 600_000 < 30_000:
            self._log_memory()
        # Expired pause is handled by CaptureService's own tick.

    def _daily_maintenance(self) -> None:
        if self._stopping or self._prepared_for_move:
            return
        try:
            if self.retention.disk_guard():
                self.retention.maybe_run_daily()
        except Exception:
            log.exception("Daily maintenance failed")

    def _log_memory(self) -> None:
        try:
            import psutil

            proc = psutil.Process()
            rss = proc.memory_info().rss // (1024 * 1024)
            log.info("Memory RSS=%sMB threads=%s queue=%s", rss, proc.num_threads(), self.db.queue_counts())
            if rss > 360:
                self.banner.emit("后台内存高于 360MB，可在设置 → 诊断中清理缓存。", "warn")
        except Exception:
            pass

    # ------------------------------------------------------------------ actions
    def pause_monitoring(self, minutes: int = 30) -> None:
        self.segments.finalize_current()
        self.capture.pause(minutes)
        self.segments.reset_window()

    def resume_monitoring(self) -> None:
        self.capture.resume()
        self.segments.reset_window()

    def start_recording(self) -> bool:
        """Start capture explicitly, independent of study classification."""
        if not bool(self.db.setting("privacy.consent_capture", False)):
            self.banner.emit(
                "还没有同意屏幕采集。请先在“隐私与权限”完成授权，再开始记录。",
                "warn",
            )
            return False
        if not self.capture.running:
            self.capture.start()
        self.capture.set_enabled(True)
        self.capture.resume(reason="manual_recording")
        self.db.set_setting("monitor.recording_started_at", now_ms())
        self.db.audit("recording_start", {"mode": "all_activity"})
        self.segments.reset_window()
        self.banner.emit(
            "已开始记录：学习、工作、娱乐都会记录；自身及黑名单窗口跳过，隐私遮罩仅本地记录。"
            "切到要记录的窗口即可。",
            "info",
        )
        return True

    def stop_recording(self) -> None:
        self.segments.finalize_current()
        self.capture.set_enabled(False)
        self.db.set_setting("monitor.recording_started_at", 0)
        self.db.audit("recording_stop", {})
        self.segments.reset_window()
        self.banner.emit("记录已停止；已保存的内容不会被删除。", "info")

    def toggle_monitoring(self) -> None:
        if self.capture.is_paused() or not self.capture.enabled:
            self.capture.set_enabled(True)
            self.capture.resume()
        else:
            self.capture.pause(30)
        self.segments.reset_window()

    def set_monitoring_enabled(self, enabled: bool) -> None:
        self.capture.set_enabled(enabled)
        self.segments.reset_window()

    def toggle_privacy_mask(self, value: bool | None = None) -> bool:
        self.segments.finalize_current()
        state = self.capture.toggle_privacy_mask(value)
        self.analysis.wake()
        return state

    def analyze_now(self) -> None:
        if not self.capture.enabled:
            self.banner.emit("监测未开启，请先在首次设置中允许屏幕采集。", "warn")
            return
        if self.capture.is_paused():
            self.banner.emit("监测已暂停，恢复后才能分析当前画面。", "warn")
            return
        if not self.secrets.get_key() or str(self.db.setting("analysis.mode", "vision")) == "local":
            self.banner.emit("当前为纯本地模式或未配置 Key；可在设置 → AI 与 DeepSeek 中启用云端分析。", "warn")
            return
        if self.capture.privacy_mask:
            self.banner.emit("隐私遮罩已开启，当前只做本地记录，不会上传关键帧。", "warn")
            return
        self.capture.capture_now(force=True)
        QTimer.singleShot(2200, self._manual_analyze)

    def _manual_analyze(self) -> None:
        if self._stopping or self._prepared_for_move:
            return
        seg = self.segments.manual_analyze()
        if seg:
            self.banner.emit("已提交当前片段的即时分析。", "info")
        else:
            self.banner.emit(
                "有效画面不足 60 秒或当前停留在学迹窗口。请切到学习窗口，至少积累 1 分钟后再分析。",
                "warn",
            )
        self.analysis.wake()

    def confirm_segment_as_study(self, segment_id: str) -> None:
        seg = self.db.segment(segment_id)
        if not seg:
            return
        self.db.confirm_segment_as_study(segment_id)
        day = seg.get("local_day") or day_of(now_ms())
        self.sessions.rebuild_day(day)
        self.data_changed.emit(day)
        self.banner.emit("已由你确认这一段为学习，统计已重算。", "info")

    def retry_failed(self) -> int:
        n = self.analysis.retry_failed()
        self.data_changed.emit(day_of(now_ms()))
        return n

    def set_ai_enabled(self, enabled: bool) -> None:
        self.analysis.set_ai_enabled(enabled)

    def apply_settings(self) -> None:
        self.capture.reload_settings()
        self.segments.reload_settings()
        self.analysis.notify_settings_changed()
        self.analysis_changed.emit(self.analysis._state())

    def clear_ai_block(self) -> None:
        self.db.set_setting("analysis.ai_enabled", True)
        self.analysis.clear_block()
        self.data_changed.emit(day_of(now_ms()))

    def prepare_data_move(self) -> dict[str, Any]:
        """Quiesce all services and close the DB before copying the data root."""
        if self._prepared_for_move:
            raise RuntimeError("already prepared")
        self._heartbeat.stop()
        self._maintenance.stop()
        self.focus.pause()
        # Stop producers first, then freeze the last segment, then stop the
        # analysis queue. This guarantees the copied DB has no in-flight writes.
        self.capture.shutdown()
        self.analysis.shutdown()
        self.segments.stop()
        try:
            self.segments.finalize_current(min_foreground_sec=60)
        except Exception:
            log.exception("Could not finalize segment before data move")
        self.reports.shutdown()
        counts: dict[str, Any] = {}
        try:
            self.db.set_setting("app.last_clean_exit", now_ms())
            self.db.audit("data_move_prepare", {})
            counts = self.db.table_counts()
            self.db.optimize()
            self.db.close()
        finally:
            self._prepared_for_move = True
            self._stopping = True
        log.info("Data move prepared; DB closed")
        return counts

    # ------------------------------------------------------------------ diagnostics
    def memory_snapshot(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "pixmap_cache_bytes": QPixmapCache.cacheLimit(),
            "queue": self.db.queue_counts(),
            "active": len(self.analysis._active),
            "preparing": self.analysis._prep_active,
            "db_size": self.paths.db.stat().st_size if self.paths.db.exists() else 0,
            "threads": 0,
            "rss_mb": 0,
            "private_mb": 0,
        }
        try:
            import psutil

            proc = psutil.Process()
            info = proc.memory_info()
            data["rss_mb"] = int(info.rss / (1024 * 1024))
            data["private_mb"] = int(getattr(info, "private", info.rss) / (1024 * 1024))
            data["threads"] = proc.num_threads()
            data["cpu"] = round(proc.cpu_percent(interval=None), 1)
        except Exception:
            pass
        return data

    def cleanup_memory(self) -> dict[str, Any]:
        before = self.memory_snapshot()
        QPixmapCache.clear()
        self.db.optimize()
        gc.collect()
        after = self.memory_snapshot()
        self.db.audit("memory_cleanup", {"before_rss": before.get("rss_mb"), "after_rss": after.get("rss_mb")})
        return {"before": before, "after": after}

    def clear_preview_cache(self) -> None:
        QPixmapCache.clear()

    def today(self) -> str:
        return day_of(now_ms())
