from __future__ import annotations

import datetime as dt
import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from .. import win32
from ..db import Database, day_of, now_ms
from ..paths import AppPaths
from . import images, privacy

log = logging.getLogger(__name__)


@dataclass
class CaptureConfig:
    interval_sec: int = 30
    idle_sec: int = 180
    max_edge: int = 1600
    quality: int = 80
    capture_mode: str = "window"
    privacy_mask: bool = False
    ocr_mask: bool = False
    redact_titles: bool = True

    @classmethod
    def load(cls, db: Database) -> "CaptureConfig":
        return cls(
            interval_sec=int(db.setting("monitor.interval_sec", 30)),
            idle_sec=int(db.setting("monitor.idle_sec", 180)),
            max_edge=int(db.setting("monitor.max_edge", 1600)),
            quality=int(db.setting("monitor.jpeg_quality", 80)),
            capture_mode=str(db.setting("monitor.capture_mode", "window")),
            privacy_mask=bool(db.setting("monitor.privacy_mask", False)),
            ocr_mask=bool(db.setting("privacy.ocr_mask", False)),
            redact_titles=bool(db.setting("privacy.redact_titles", True)),
        )


@dataclass
class CaptureOutcome:
    kind: str  # captured / skipped / protected / failed / idle / locked / privacy
    reason: str = ""
    sample: dict[str, Any] | None = None
    preview: bytes = b""
    app_name: str = ""
    title: str = ""
    local_only: bool = False
    foreground_seconds: int = 0
    timestamp_ms: int = 0


class CaptureSignals(QObject):
    finished = Signal(object)


class _CaptureTask(QRunnable):
    def __init__(
        self,
        paths: AppPaths,
        cfg: CaptureConfig,
        policy: privacy.PrivacyPolicy,
        previous_phash: str,
        previous_thumb_rel: str,
        gap_before_ms: int,
        paused: bool,
    ):
        super().__init__()
        self.paths = paths
        self.cfg = cfg
        self.policy = policy
        self.previous_phash = previous_phash
        self.previous_thumb_rel = previous_thumb_rel
        self.gap_before_ms = gap_before_ms
        self.paused = paused
        self.signals = CaptureSignals()

    @Slot()
    def run(self) -> None:
        ts = now_ms()
        try:
            if self.paused:
                self.signals.finished.emit(CaptureOutcome("skipped", "paused", timestamp_ms=ts))
                return
            if win32.is_locked():
                self.signals.finished.emit(CaptureOutcome("locked", "windows_locked", timestamp_ms=ts))
                return
            idle = win32.idle_seconds()
            if idle >= self.cfg.idle_sec:
                self.signals.finished.emit(
                    CaptureOutcome("idle", f"idle:{idle}", timestamp_ms=ts, foreground_seconds=idle)
                )
                return
            window = win32.get_active_window()
            decision = self.policy.evaluate(window)
            if decision.skip or window is None:
                self.signals.finished.emit(
                    CaptureOutcome("privacy" if decision.skip else "skipped", decision.reason, timestamp_ms=ts)
                )
                return
            if window.width < 180 or window.height < 120:
                self.signals.finished.emit(CaptureOutcome("skipped", "window_too_small", timestamp_ms=ts))
                return

            img = win32.capture_rect(window.rect)
            # Always-on-top desktop pets are not study evidence; blur them even
            # when the active window is a legitimate document.
            overlays = win32.pet_overlay_rects(exclude_hwnd=window.hwnd)
            if overlays:
                images.mask_screen_regions(img, window.rect, overlays)
            if win32.image_is_blank(img):
                img.close()
                self.signals.finished.emit(
                    CaptureOutcome("protected", "protected_or_black_frame", timestamp_ms=ts,
                                   app_name=window.app_name)
                )
                return

            if self.cfg.ocr_mask:
                from .redaction import mask
                try:
                    mask(img)
                except Exception:
                    img.close()
                    self.signals.finished.emit(CaptureOutcome("protected", "ocr_failed", timestamp_ms=ts))
                    return
            stored, phash_value, duplicate = images.store_capture(
                img,
                self.paths,
                ts,
                max_edge=self.cfg.max_edge,
                quality=self.cfg.quality,
                previous_phash=self.previous_phash,
            )
            img.close()
            thumb_rel = None
            if duplicate:
                thumb_rel = self.previous_thumb_rel
                preview = _read_preview(self.paths.resolve_safe(thumb_rel) if thumb_rel else None)
            else:
                assert stored is not None
                d = dt.datetime.fromtimestamp(ts / 1000)
                stem = Path(stored.rel_path).stem
                thumb_rel = (
                    Path("thumbs") / f"{d:%Y}" / f"{d:%m}" / f"{d:%d}" / f"{stem}.webp"
                ).as_posix()
                thumb_path = self.paths.resolve_safe(thumb_rel)
                preview = _read_preview(thumb_path)

            safe_title = privacy.sanitize_title(window.title, self.cfg.redact_titles)
            sample = {
                "id": "smp-" + uuid.uuid4().hex[:20],
                "captured_at": ts,
                "local_day": day_of(ts),
                "app_name": window.app_name,
                "process_name": window.process_name,
                "exe_path": window.exe_path,
                "window_title": safe_title,
                "url_host": privacy.extract_host(window.title),
                "window_rect_json": (
                    '{"left":%d,"top":%d,"right":%d,"bottom":%d}'
                    % window.rect
                ),
                "monitor_id": "%d,%d" % (window.monitor_rect[0], window.monitor_rect[1]),
                "capture_mode": "window",
                "fullscreen": int(window.fullscreen),
                "file_path": stored.rel_path if stored else None,
                "thumb_path": thumb_rel,
                "width": stored.width if stored else 0,
                "height": stored.height if stored else 0,
                "phash": phash_value,
                "ocr_text": "",
                "ocr_confidence": 0.0,
                "capture_status": "ok",
                "sample_sec": self.cfg.interval_sec,
                "is_private": int(self.cfg.privacy_mask or decision.local_only or decision.is_private),
                "gap_before_ms": self.gap_before_ms,
            }
            self.signals.finished.emit(
                CaptureOutcome(
                    "captured",
                    "duplicate" if duplicate else "ok",
                    sample=sample,
                    preview=preview,
                    app_name=window.app_name,
                    title=safe_title,
                    local_only=decision.local_only,
                    timestamp_ms=ts,
                )
            )
        except Exception as exc:  # noqa: BLE001 - capture must never crash the app
            log.exception("Capture worker failed")
            self.signals.finished.emit(CaptureOutcome("failed", type(exc).__name__, timestamp_ms=ts))


def _read_preview(path: Path | None) -> bytes:
    if not path:
        return b""
    try:
        return path.read_bytes()
    except OSError:
        return b""


class CaptureService(QObject):
    status_changed = Signal(dict)
    captured = Signal(object)
    privacy_skipped = Signal(str)
    banner = Signal(str, str)

    def __init__(self, db: Database, paths: AppPaths, parent: QObject | None = None):
        super().__init__(parent)
        self.db = db
        self.paths = paths
        self.cfg = CaptureConfig.load(db)
        self.policy = self._load_policy()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._pool.setExpiryTimeout(10_000)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._running_task = False
        self._capture_task = None
        self._last_capture_ms = 0
        self._last_phash = ""
        self._last_thumb_rel = ""
        self._last_attempt_ms = 0
        self._consecutive_errors = 0
        self._status = "off"
        self._reason = ""
        self._system_suspended = False
        self._locked = False
        self._stopping = False
        self._privacy_mask = bool(db.setting("monitor.privacy_mask", False))
        self._paused_until = int(db.setting("monitor.paused_until", 0) or 0)
        self._last_state_emit = 0.0
        self._last_privacy_audit_ms = 0
        self._last_sample = db.last_sample()
        if self._last_sample:
            self._last_capture_ms = int(self._last_sample.get("captured_at") or 0)
            self._last_phash = self._last_sample.get("phash") or ""
            self._last_thumb_rel = self._last_sample.get("thumb_path") or ""

    # ------------------------------------------------------------------ policy
    def _load_policy(self) -> privacy.PrivacyPolicy:
        return privacy.PrivacyPolicy(
            rules=self.db.rules(),
            block_sensitive_titles=bool(self.db.setting("privacy.block_sensitive_titles", True)),
            redact_titles=bool(self.db.setting("privacy.redact_titles", True)),
        )

    def reload_settings(self) -> None:
        self.cfg = CaptureConfig.load(self.db)
        self.policy = self._load_policy()
        self._privacy_mask = bool(self.db.setting("monitor.privacy_mask", False))

    # ------------------------------------------------------------------ lifecycle
    @property
    def enabled(self) -> bool:
        return bool(self.db.setting("monitor.enabled", False)) and bool(
            self.db.setting("privacy.consent_capture", False)
        )

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def start(self) -> None:
        if self._timer.isActive():
            return
        self._timer.start()
        self._status = "starting" if self.enabled else "off"
        self._last_capture_ms = now_ms() - self.cfg.interval_sec * 1000
        self._emit_status(force=True)
        log.info("Capture service started (enabled=%s)", self.enabled)

    def stop(self) -> None:
        self._stopping = True
        self._timer.stop()
        self._status = "off"
        self._emit_status(force=True)
        self._pool.waitForDone(2500)
        log.info("Capture service stopped")

    def on_suspend(self) -> None:
        self._system_suspended = True
        self._status = "suspended"
        self._emit_status(force=True)

    def on_resume(self) -> None:
        self._system_suspended = False
        self._last_capture_ms = now_ms() - self.cfg.interval_sec * 1000
        self._last_phash = ""
        self._reason = ""
        self._status = "monitoring" if self.enabled and not self.is_paused() else "paused"
        self._emit_status(force=True)

    def on_lock(self) -> None:
        self._locked = True
        self._status = "locked"
        self._emit_status(force=True)

    def on_unlock(self) -> None:
        self._locked = False
        self._last_capture_ms = now_ms() - self.cfg.interval_sec * 1000
        self._last_phash = ""
        self._status = "monitoring" if self.enabled and not self.is_paused() else "paused"
        self._emit_status(force=True)

    def is_paused(self) -> bool:
        return self._paused_until > now_ms()

    def pause(self, minutes: int = 30, *, reason: str = "user") -> None:
        if minutes <= 0:
            end = dt.datetime.now().astimezone().replace(hour=23, minute=59, second=59)
            self._paused_until = int(end.timestamp() * 1000)
        else:
            self._paused_until = now_ms() + minutes * 60_000
        self.db.set_setting("monitor.paused_until", self._paused_until)
        self.db.audit("pause", {"minutes": minutes, "reason": reason, "until": self._paused_until})
        self._status = "paused"
        self._reason = f"{minutes} 分钟" if minutes > 0 else "今天"
        self._emit_status(force=True)
        log.info("Monitoring paused for %s minutes", minutes)

    def resume(self, *, reason: str = "user") -> None:
        self._paused_until = 0
        self.db.set_setting("monitor.paused_until", 0)
        self.db.audit("resume", {"reason": reason})
        self._last_capture_ms = now_ms() - self.cfg.interval_sec * 1000
        self._last_phash = ""
        self._status = "monitoring" if self.enabled else "off"
        self._emit_status(force=True)

    def set_enabled(self, enabled: bool) -> None:
        self.db.set_setting("monitor.enabled", bool(enabled))
        if not enabled:
            self._paused_until = 0
            self.db.set_setting("monitor.paused_until", 0)
            self._status = "off"
            self._emit_status(force=True)
        else:
            self._last_capture_ms = now_ms() - self.cfg.interval_sec * 1000
            self._status = "monitoring"
            self._emit_status(force=True)

    def toggle_privacy_mask(self, value: bool | None = None) -> bool:
        self._privacy_mask = (not self._privacy_mask) if value is None else bool(value)
        self.cfg.privacy_mask = self._privacy_mask
        self.db.set_setting("monitor.privacy_mask", self._privacy_mask)
        self.db.audit("privacy_mask", {"enabled": self._privacy_mask})
        self._emit_status(force=True)
        return self._privacy_mask

    @property
    def privacy_mask(self) -> bool:
        return self._privacy_mask

    # ------------------------------------------------------------------ capture
    @Slot()
    def capture_now(self, *, force: bool = False) -> None:
        if self._stopping or self._running_task:
            return
        if not force and not self.enabled:
            return
        if not force and self.is_paused():
            return
        if self._system_suspended or self._locked:
            return
        self._running_task = True
        self._last_attempt_ms = now_ms()
        gap = 0 if not self._last_capture_ms else max(0, now_ms() - self._last_capture_ms)
        task = _CaptureTask(
            self.paths,
            self.cfg,
            self.policy,
            self._last_phash if now_ms()-getattr(self,"_last_full_ms",0)<600000 else "",
            self._last_thumb_rel,
            gap,
            paused=False,
        )
        task.signals.finished.connect(self._on_capture_done)
        # Keep the Python task/signal object alive until the queued signal has
        # been delivered. Letting QThreadPool auto-delete it can drop the result.
        task.setAutoDelete(False)
        self._capture_task = task
        self._pool.start(task)

    @Slot(object)
    def _on_capture_done(self, outcome: CaptureOutcome) -> None:
        self._running_task = False
        self._capture_task = None
        if self._stopping:
            return
        self._last_attempt_ms = now_ms()
        # Never let a privacy skip or capture error turn the one-second tick
        # into a hot capture loop. Every attempt is throttled by the interval.
        if outcome.kind in {"privacy", "failed", "protected", "skipped"}:
            self._last_capture_ms = now_ms()
        if outcome.kind == "captured" and outcome.sample:
            try:
                self.db.insert_sample(outcome.sample)
            except Exception:
                log.exception("Could not persist capture sample")
                self._consecutive_errors += 1
                self._set_error()
                return
            self._last_capture_ms = int(outcome.sample["captured_at"])
            self._last_phash = outcome.sample.get("phash") or ""
            self._last_thumb_rel = outcome.sample.get("thumb_path") or ""
            if outcome.sample.get("file_path"):
                self._last_full_ms = self._last_capture_ms
            self._consecutive_errors = 0
            self._status = "monitoring"
            self._reason = outcome.local_only and "仅本地" or "已采集"
            self.captured.emit(outcome)
            self._emit_status(force=False)
            return

        if outcome.kind in {"failed", "protected"}:
            self._consecutive_errors += 1
            if outcome.kind == "protected":
                self._status = "protected"
                self._reason = "OCR 不可用，已跳过截图" if outcome.reason == "ocr_failed" else "受保护画面，已跳过"
                self._consecutive_errors = 0
            else:
                self._set_error()
            self._emit_status(force=False)
            return

        if outcome.kind == "privacy":
            self._status = "monitoring"
            self._reason = "隐私跳过"
            self.privacy_skipped.emit(outcome.reason)
            self._emit_status(force=False)
            if now_ms() - self._last_privacy_audit_ms > 5 * 60_000:
                self._last_privacy_audit_ms = now_ms()
                self.db.audit("privacy_skip", {"reason": outcome.reason})
            return
        if outcome.kind == "idle":
            self._status = "idle"
            self._reason = "空闲，暂停采集"
            # Probe again after one interval, not on every one-second tick.
            self._last_capture_ms = now_ms()
            self._last_phash = ""
            self._emit_status(force=False)
            return
        if outcome.kind == "locked":
            self._locked = True
            self._status = "locked"
            self._reason = "锁屏"
            self._emit_status(force=True)
            return
        if outcome.kind == "skipped":
            self._status = "monitoring" if self.enabled else "off"
            self._reason = outcome.reason
            self._emit_status(force=False)

    def _set_error(self) -> None:
        self._status = "error"
        self._reason = "采集异常"
        if self._consecutive_errors >= 5:
            self.banner.emit("连续采集失败，监测已暂停。请检查屏幕访问或安全软件设置。", "error")
            self.pause(30, reason="capture_errors")
            self._consecutive_errors = 0

    @Slot()
    def _tick(self) -> None:
        if self._stopping:
            return
        now = time.monotonic()
        if self._paused_until and self._paused_until <= now_ms():
            self._paused_until = 0
            self.db.set_setting("monitor.paused_until", 0)
            self.db.audit("auto_resume", {"reason": "pause_expired"})
            self._last_capture_ms = 0
            self._status = "monitoring" if self.enabled else "off"
            self._emit_status(force=True)
            log.info("Monitoring auto-resumed after pause")
        if not self.enabled:
            if self._status != "off":
                self._status = "off"
                self._emit_status(force=True)
            return
        if self.is_paused() or self._system_suspended or self._locked:
            return
        elapsed = now_ms() - self._last_capture_ms if self._last_capture_ms else 10**9
        if elapsed >= self.cfg.interval_sec * 1000:
            self.capture_now()
        if now - self._last_state_emit > 10:
            self._emit_status(force=True)

    def _emit_status(self, force: bool = False) -> None:
        self._last_state_emit = time.monotonic()
        self.status_changed.emit(self.current_status())

    def current_status(self) -> dict[str, Any]:
        if self.is_paused():
            state = "paused"
            label = "已暂停"
        elif not self.enabled:
            state, label = "off", "未开启"
        elif self._system_suspended:
            state, label = "suspended", "系统休眠"
        elif self._locked:
            state, label = "locked", "锁屏"
        elif self._status == "idle":
            state, label = "idle", "空闲"
        elif self._status == "error":
            state, label = "error", "采集中断"
        elif self._status == "protected":
            state, label = "protected", "受保护画面"
        else:
            state, label = "monitoring", "监测中"
        return {
            "paused": state == "paused",
            "state": state,
            "label": label,
            "reason": self._reason,
            "enabled": self.enabled,
            "paused_until": self._paused_until,
            "privacy_mask": self._privacy_mask,
            "last_capture_ms": self._last_capture_ms,
            "interval_sec": self.cfg.interval_sec,
        }

    def reset_cache(self) -> None:
        self._last_phash = ""
        self._last_thumb_rel = ""
        self._last_capture_ms = 0

    def probe(self) -> tuple[bool, str, bytes]:
        """One synchronous capture used by onboarding and settings diagnostics."""
        try:
            if win32.is_locked():
                return False, "当前为锁屏状态，解锁后再试", b""
            window = win32.get_active_window()
            if window is None:
                return False, "没有找到活动窗口", b""
            img = win32.capture_rect(window.rect)
            if win32.image_is_blank(img):
                img.close()
                return False, "捕获到黑屏；可能受 DRM 保护", b""
            import io

            thumb = images.fit_long_edge(img, 480)
            img.close()
            buf = io.BytesIO()
            thumb.save(buf, format="JPEG", quality=80)
            thumb.close()
            return True, "屏幕捕获正常", buf.getvalue()
        except Exception as exc:  # noqa: BLE001
            log.warning("Capture probe failed: %s", type(exc).__name__)
            return False, f"捕获失败：{type(exc).__name__}", b""

    def shutdown(self) -> None:
        self._stopping = True
        self._timer.stop()
        self._pool.waitForDone(3000)
