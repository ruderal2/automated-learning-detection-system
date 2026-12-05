from __future__ import annotations

import os
import sqlite3

from studytrace.db import add_days, day_bounds, day_of, now_ms
from studytrace.services.storage import copy_data_root


def test_copy_data_root_verifies_and_keeps_source(db, paths, make_segment, tmp_path):
    from studytrace.security import SecretStore

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    SecretStore(paths.secrets).set_key("sk-test-move")
    counts = db.table_counts()
    db.close()

    target = tmp_path / "moved" / "StudyTraceData"
    result = copy_data_root(paths, target, counts)
    assert result.ok, result.error
    assert (target / "data" / "studytrace.db").exists()
    assert (target / "secrets.bin").exists()
    assert paths.db.exists(), "source must remain"
    conn = sqlite3.connect(target / "data" / "studytrace.db")
    try:
        assert conn.execute("select count(*) from capture_samples").fetchone()[0] == counts["capture_samples"]
    finally:
        conn.close()


def test_prepare_move_counts_include_finalize_and_audit(qapp, paths, make_segment, tmp_path):
    from studytrace.context import AppContext

    ctx = AppContext(paths)
    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(ctx.db, paths, start_ms=start)
    counts = ctx.prepare_data_move()
    assert counts["capture_samples"] == 2
    target = tmp_path / "prepared" / "StudyTraceData"
    result = copy_data_root(paths, target, counts)
    assert result.ok, result.error


def test_copy_data_root_rejects_non_empty_target(db, paths, tmp_path):
    db.close()
    target = tmp_path / "target"
    target.mkdir()
    (target / "occupied.txt").write_text("x")
    result = copy_data_root(paths, target, {})
    assert not result.ok
    assert "空目录" in result.error


def test_copy_data_root_never_copies_outside_source(db, paths, tmp_path, make_segment):
    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    counts = db.table_counts()
    db.close()
    result = copy_data_root(paths, paths.root / "inside" / "StudyTraceData", counts)
    assert not result.ok
