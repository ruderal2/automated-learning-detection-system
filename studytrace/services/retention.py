from __future__ import annotations

import json
import logging
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from PySide6.QtCore import QObject, Signal

from ..db import Database, add_days, day_bounds, day_of, now_ms
from ..paths import AppPaths

log = logging.getLogger(__name__)


@dataclass
class CleanupResult:
    samples_deleted: int = 0
    files_deleted: int = 0
    bytes_freed: int = 0
    keyframes_deleted: int = 0
    logs_deleted: int = 0
    ai_raw_cleared: int = 0
    errors: int = 0

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class RetentionService(QObject):
    cleanup_finished = Signal(object)
    warning = Signal(str, str)

    def __init__(self, db: Database, paths: AppPaths, parent: QObject | None = None):
        super().__init__(parent)
        self.db = db
        self.paths = paths

    def disk_free_gb(self) -> float:
        try:
            return shutil.disk_usage(self.paths.root).free / (1024 ** 3)
        except OSError:
            return 999.0

    def maybe_run_daily(self) -> None:
        today = day_of(now_ms())
        last = str(self.db.setting("retention.last_cleanup_day", "") or "")
        now = __import__("datetime").datetime.now()
        hour = int(self.db.setting("retention.cleanup_hour", 3))
        if last == today:
            return
        if now.hour < hour:
            return
        self.run_cleanup()
        self.db.set_setting("retention.last_cleanup_day", today)

    def run_cleanup(self, *, aggressive: bool = False) -> CleanupResult:
        result = CleanupResult()
        now = now_ms()
        try:
            raw_days = int(self.db.setting("retention.raw_frames_days", 7))
            ai_days = int(self.db.setting("retention.ai_raw_days", 180))
            cutoff_raw = now - raw_days * 86400_000
            cutoff_ai = now - ai_days * 86400_000
            rows = self.db.query(
                "SELECT id,file_path,thumb_path FROM capture_samples WHERE captured_at<?", (cutoff_raw,)
            )
            deleted_ids: list[str] = []
            for row in rows:
                for key in ("file_path", "thumb_path"):
                    self._unlink_if_unreferenced(row.get(key), table="capture_samples", row_id=row["id"], result=result)
                deleted_ids.append(row["id"])
            for chunk in _chunks(deleted_ids, 300):
                placeholders = ",".join("?" for _ in chunk)
                self.db.execute(f"DELETE FROM capture_samples WHERE id IN ({placeholders})", chunk)
            result.samples_deleted = len(deleted_ids)

            result.ai_raw_cleared = self.db.execute(
                "UPDATE analysis_segments SET raw_response='' WHERE updated_at<? AND raw_response IS NOT NULL AND raw_response!=''",
                (cutoff_ai,),
            ).rowcount

            kf_days = int(self.db.setting("retention.keyframes_days", 30))
            th_days = int(self.db.setting("retention.thumbs_days", 30))
            result.keyframes_deleted += self._clean_dir(self.paths.keyframes, now - kf_days * 86400_000, result)
            result.files_deleted += self._clean_dir(self.paths.thumbs, now - th_days * 86400_000, result)
            result.files_deleted += self._clean_dir(self.paths.tmp, now - 86400_000, result)
            result.logs_deleted = self._clean_logs(int(self.db.setting("retention.logs_days", 14)))
            self._clean_empty_dirs(self.paths.frames)
            self._clean_empty_dirs(self.paths.thumbs)
            self._clean_empty_dirs(self.paths.keyframes)
            self.db.optimize()
            self.db.audit("cleanup", result.as_dict())
            log.info("Cleanup finished: %s", result.as_dict())
        except Exception as exc:  # noqa: BLE001
            log.exception("Cleanup failed")
            result.errors += 1
            self.warning.emit(f"自动清理失败：{type(exc).__name__}", "warn")
        self.cleanup_finished.emit(result)
        return result

    def _unlink_if_unreferenced(self, rel: Any, *, table: str, row_id: str, result: CleanupResult) -> None:
        if not rel:
            return
        path = self.paths.resolve_safe(str(rel))
        if not path or not path.exists():
            return
        try:
            if table == "capture_samples":
                refs = self.db.scalar(
                    "SELECT COUNT(*) FROM capture_samples WHERE id<>? AND (file_path=? OR thumb_path=?)",
                    (row_id, str(rel), str(rel)),
                    default=0,
                )
                if refs:
                    return
            size = path.stat().st_size
            path.unlink(missing_ok=True)
            result.files_deleted += 1
            result.bytes_freed += size
        except OSError:
            result.errors += 1

    def _clean_dir(self, directory: Path, cutoff_ms: int, result: CleanupResult) -> int:
        if not directory.exists():
            return 0
        deleted = 0
        cutoff = cutoff_ms / 1000
        for root, _dirs, files in os.walk(directory):
            for name in files:
                if name.endswith(".tmp") or name.startswith("."):
                    path = Path(root) / name
                    try:
                        if path.stat().st_mtime < time.time() - 3600:
                            path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    continue
                path = Path(root) / name
                try:
                    if path.stat().st_mtime < cutoff:
                        size = path.stat().st_size
                        path.unlink(missing_ok=True)
                        deleted += 1
                        result.files_deleted += 1
                        result.bytes_freed += size
                except OSError:
                    result.errors += 1
        return deleted

    def _clean_logs(self, days: int) -> int:
        cutoff = time.time() - days * 86400
        deleted = 0
        if not self.paths.logs.exists():
            return 0
        for path in self.paths.logs.glob("*.log*"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
                    deleted += 1
            except OSError:
                pass
        return deleted

    def _clean_empty_dirs(self, directory: Path) -> None:
        if not directory.exists():
            return
        for root, dirs, files in os.walk(directory, topdown=False):
            if root == str(directory):
                continue
            try:
                if not os.listdir(root):
                    os.rmdir(root)
            except OSError:
                pass

    # ------------------------------------------------------------------ deletes
    def delete_day(self, day: str) -> dict[str, Any]:
        start, end = day_bounds(day)
        samples = self.db.samples_for_day(day, limit=100000)
        segments = self.db.segments_for_day(day)
        paths: list[str] = []
        for s in samples:
            paths.extend(p for p in (s.get("file_path"), s.get("thumb_path")) if p)
        for seg in segments:
            try:
                paths.extend(json.loads(seg.get("keyframe_paths_json") or "[]"))
            except Exception:
                pass
        seg_ids = [s["id"] for s in segments]
        counts = {"samples": len(samples), "segments": len(segments), "sessions": len(self.db.sessions_for_day(day))}
        with self.db.tx() as c:
            c.execute("DELETE FROM practice WHERE day=? OR source_day=?", (day, day))
            c.execute("DELETE FROM nudges WHERE day=?", (day,))
            c.execute("DELETE FROM focus_runs WHERE day=?", (day,))
            c.execute("DELETE FROM journal WHERE day=?", (day,))
            c.execute("DELETE FROM tasks WHERE day=?", (day,))
            c.execute("DELETE FROM study_notes WHERE day=?", (day,))
            c.execute("DELETE FROM goals WHERE start_day=? AND period='day'", (day,))
            if seg_ids:
                placeholders = ",".join("?" for _ in seg_ids)
                c.execute(f"DELETE FROM analysis_jobs WHERE target_id IN ({placeholders})", seg_ids)
                c.execute(f"DELETE FROM api_usage WHERE segment_id IN ({placeholders})", seg_ids)
            c.execute("DELETE FROM capture_samples WHERE local_day=?", (day,))
            c.execute("DELETE FROM analysis_segments WHERE local_day=?", (day,))
            c.execute("DELETE FROM study_sessions WHERE local_day=?", (day,))
            c.execute("DELETE FROM daily_rollups WHERE local_day=?", (day,))
            c.execute("DELETE FROM daily_recaps WHERE day=?", (day,))
            c.execute("DELETE FROM reports WHERE kind='daily' AND period_key=?", (day,))
            c.execute(
                "DELETE FROM reports WHERE kind='weekly' AND period_start<? AND period_end>?",
                (end, start),
            )
        self._delete_paths(paths)
        self.db.optimize()
        self.db.audit("delete", {"scope": "day", "day": day, **counts})
        log.info("Deleted day %s: %s", day, counts)
        return counts

    def delete_all_data(self) -> dict[str, Any]:
        paths: list[str] = []
        for row in self.db.query("SELECT file_path,thumb_path FROM capture_samples"):
            paths.extend(p for p in (row.get("file_path"), row.get("thumb_path")) if p)
        for row in self.db.query("SELECT keyframe_paths_json FROM analysis_segments"):
            try:
                paths.extend(json.loads(row.get("keyframe_paths_json") or "[]"))
            except Exception:
                pass
        counts = self.db.table_counts()
        with self.db.tx() as c:
            for table in (
                "capture_samples", "analysis_segments", "study_sessions", "analysis_jobs",
                "practice", "revisions", "goals", "study_notes", "nudges", "tasks", "focus_runs", "journal", "api_usage", "corrections", "audit_events", "reports", "daily_recaps",
                "daily_rollups", "session_segments", "segment_frames",
            ):
                try:
                    c.execute(f"DELETE FROM {table}")
                except Exception:
                    pass
        self._delete_paths(paths)
        for directory in (self.paths.frames, self.paths.keyframes, self.paths.thumbs):
            self._clear_dir(directory)
        self.db.optimize()
        self.db.audit("delete", {"scope": "all", **counts})
        return counts

    def _delete_paths(self, rels: Iterable[str]) -> tuple[int, int]:
        deleted = 0
        size = 0
        seen = set()
        for rel in rels:
            if not rel or rel in seen:
                continue
            seen.add(rel)
            path = self.paths.resolve_safe(str(rel))
            if not path or not path.exists():
                continue
            try:
                size += path.stat().st_size
                path.unlink(missing_ok=True)
                deleted += 1
            except OSError:
                pass
        return deleted, size

    def _clear_dir(self, directory: Path) -> None:
        if not directory.exists():
            return
        for root, dirs, files in os.walk(directory, topdown=False):
            for name in files:
                try:
                    (Path(root) / name).unlink(missing_ok=True)
                except OSError:
                    pass
            for name in dirs:
                try:
                    (Path(root) / name).rmdir()
                except OSError:
                    pass

    def disk_guard(self) -> bool:
        free = self.disk_free_gb()
        if free < 1.0:
            self.warning.emit(
                f"磁盘剩余空间仅 {free:.2f} GB，已暂停采集以保护数据库。请清理后恢复监测。",
                "error",
            )
            return False
        if free < 2.0:
            self.warning.emit(f"磁盘剩余空间 {free:.2f} GB，建议清理旧截图。", "warn")
        return True


def _chunks(items: list[str], size: int):
    for i in range(0, len(items), size):
        yield items[i:i + size]
