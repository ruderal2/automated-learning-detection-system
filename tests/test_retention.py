from __future__ import annotations

from studytrace.db import add_days, day_bounds, day_of, now_ms


def test_cleanup_removes_only_old_unreferenced_files(db, paths, make_segment):
    from studytrace.services.retention import RetentionService

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    # Rewrite DB timestamps into the past; files are removed based on DB rows.
    old = now_ms() - 10 * 86400_000
    db.execute("UPDATE capture_samples SET captured_at=?, local_day=?", (old, day_of(old)))
    svc = RetentionService(db, paths)
    result = svc.run_cleanup()
    assert result.samples_deleted == 2
    assert result.files_deleted >= 2
    assert db.scalar("SELECT COUNT(*) FROM capture_samples") == 0
    # Segment statistics remain.
    assert db.scalar("SELECT COUNT(*) FROM analysis_segments") == 1


def test_delete_day_removes_files_and_rows(db, paths, make_segment):
    from studytrace.services.retention import RetentionService
    from studytrace.services.sessions import SessionEngine

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    SessionEngine(db, paths).rebuild_day(day)
    files = list(paths.frames.rglob("*.jpg"))
    assert files
    result = RetentionService(db, paths).delete_day(day)
    assert result["samples"] == 2
    assert result["segments"] == 1
    assert not list(paths.frames.rglob("*.jpg"))


def test_delete_all_clears_business_tables(db, paths, make_segment):
    from studytrace.services.retention import RetentionService
    from studytrace.services.sessions import SessionEngine

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    SessionEngine(db, paths).rebuild_day(day)
    RetentionService(db, paths).delete_all_data()
    counts = db.table_counts()
    assert counts["capture_samples"] == 0
    assert counts["analysis_segments"] == 0
    assert counts["study_sessions"] == 0 or counts["study_sessions"] == 0
    assert not list(paths.frames.rglob("*.jpg"))


def test_path_traversal_is_rejected(paths, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("do not delete")
    assert paths.resolve_safe("../outside.txt") is None
