from __future__ import annotations

import os
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..paths import AppPaths

ProgressFn = Callable[[int, int, str], None]


@dataclass
class MoveResult:
    ok: bool
    target: Path
    files: int = 0
    bytes: int = 0
    error: str = ""


def _fmt_bytes(n: int) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def _source_files(paths: AppPaths) -> list[Path]:
    files: list[Path] = []
    for directory in (
        paths.data, paths.frames, paths.keyframes, paths.thumbs,
        paths.exports, paths.backups, paths.logs,
    ):
        if not directory.exists():
            continue
        for root, _dirs, names in os.walk(directory):
            for name in names:
                path = Path(root) / name
                # A checkpointed DB must not be copied together with a stale WAL.
                if name.endswith(("-wal", "-shm")):
                    continue
                files.append(path)
    for path in (paths.secrets, paths.config_file):
        if path.exists():
            files.append(path)
    return files


def _db_counts(db_path: Path) -> dict[str, int]:
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        check = conn.execute("PRAGMA quick_check").fetchone()
        if not check or str(check[0]).lower() != "ok":
            raise ValueError(f"quick_check={check[0] if check else 'unknown'}")
        out: dict[str, int] = {}
        for table in (
            "capture_samples", "analysis_segments", "study_sessions",
            "analysis_jobs", "api_usage", "reports", "audit_events",
            "practice", "goals", "study_notes", "revisions", "nudges", "tasks", "focus_runs", "journal",
        ):
            out[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        return out
    finally:
        conn.close()


def copy_data_root(
    paths: AppPaths,
    target: Path,
    expected_counts: dict[str, Any],
    progress: ProgressFn | None = None,
) -> MoveResult:
    """Copy a quiesced data root to a new location and verify the copy.

    The caller must stop capture/analysis and close the SQLite connection first.
    The source directory is never modified or deleted.
    """
    target = target.expanduser().resolve()
    source = paths.root.resolve()
    try:
        target.relative_to(source)
        return MoveResult(False, target, error="目标目录不能位于当前数据目录内部")
    except ValueError:
        pass
    if source == target:
        return MoveResult(False, target, error="目标目录与当前目录相同")
    if target.exists():
        try:
            if any(target.iterdir()):
                return MoveResult(False, target, error="目标目录不是空目录，请选择其他位置")
        except OSError as exc:
            return MoveResult(False, target, error=f"无法读取目标目录：{exc}")
    source_db = paths.db
    if not source_db.exists():
        return MoveResult(False, target, error="当前数据库不存在")
    files = _source_files(paths)
    total = sum(p.stat().st_size for p in files if p.exists())
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return MoveResult(False, target, error=f"无法创建目标目录：{exc}")
    try:
        free = shutil.disk_usage(target).free
        if free < total + 64 * 1024 * 1024:
            return MoveResult(
                False, target,
                error=f"目标磁盘空间不足：需要约 {_fmt_bytes(total + 64 * 1024 * 1024)}，剩余 {_fmt_bytes(free)}",
            )
    except OSError:
        pass

    copied = 0
    copied_bytes = 0
    try:
        for path in files:
            rel = path.resolve().relative_to(source)
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
            copied += 1
            copied_bytes += path.stat().st_size
            if progress:
                progress(copied, len(files), rel.as_posix())
        # Verify database integrity and business row counts.
        target_db = target / "data" / "studytrace.db"
        if not target_db.exists():
            raise ValueError("复制后找不到数据库文件")
        actual = _db_counts(target_db)
        for key, expected in expected_counts.items():
            if int(actual.get(key, -1)) != int(expected):
                raise ValueError(f"{key} 数量不一致：期望 {expected}，实际 {actual.get(key)}")
        if copied != len(files):
            raise ValueError(f"文件数量不一致：期望 {len(files)}，实际 {copied}")
        return MoveResult(True, target, files=copied, bytes=copied_bytes)
    except Exception as exc:  # noqa: BLE001
        # Never write the locator on failure. Remove only the copy we created.
        try:
            shutil.rmtree(target, ignore_errors=True)
        except Exception:
            pass
        return MoveResult(False, target, files=copied, bytes=copied_bytes, error=str(exc))
