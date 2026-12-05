from __future__ import annotations

import datetime as dt
import json
import sqlite3

from studytrace.db import add_days, day_bounds, day_of, now_ms


def test_migration_is_idempotent_and_seeded(paths):
    from studytrace.db import Database

    d = Database(paths)
    assert d.integrity_check() == "ok"
    assert d.subjects()
    assert d.rules()
    v1 = d.scalar("SELECT MAX(version) FROM schema_migrations")
    d.close()
    d2 = Database(paths)
    assert d2.scalar("SELECT MAX(version) FROM schema_migrations") == v1
    assert d2.integrity_check() == "ok"
    d2.close()


def test_settings_coercion(db):
    db.set_setting("monitor.interval_sec", "45")
    assert db.setting("monitor.interval_sec") == 45
    db.set_setting("analysis.max_frames", 99)
    assert db.setting("analysis.max_frames") == 3
    db.set_settings({"analysis.mode": "text", "privacy.upload_keyframes": False})
    assert db.setting("analysis.mode") == "text"
    assert db.setting("privacy.upload_keyframes") is False


def test_sample_and_segment_transaction(db, paths, make_segment):
    start = day_bounds(day_of(now_ms()))[0] + 9 * 3600_000
    seg_id = make_segment(db, paths, start_ms=start)
    seg = db.segment(seg_id)
    assert seg["status"] == "success"
    assert db.scalar("SELECT COUNT(*) FROM segment_frames WHERE segment_id=?", (seg_id,)) == 2
    assert db.samples_for_day(day_of(start))
    view = db.day_view(day_of(start))
    assert view["study_sec"] == 300
    assert view["focused_sec"] == 300
    assert view["subjects"][0][0] == "线性代数"


def test_session_engine_merges_adjacent(db, paths, make_segment):
    from studytrace.services.sessions import SessionEngine

    engine = SessionEngine(db, paths)
    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    make_segment(db, paths, start_ms=start + 300_000)
    # gap > 10 min -> separate
    make_segment(db, paths, start_ms=start + 1_800_000)
    count = engine.rebuild_day(day)
    sessions = db.sessions_for_day(day)
    assert count == 2
    assert sum(s["study_sec"] for s in sessions) == 900


def test_session_break_on_long_distraction(db, paths, make_segment):
    from studytrace.services.sessions import SessionEngine

    engine = SessionEngine(db, paths)
    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    make_segment(db, paths, start_ms=start + 300_000, activity="entertainment", subject="视频", confidence=0.9)
    make_segment(db, paths, start_ms=start + 600_000, activity="entertainment", subject="视频", confidence=0.9)
    make_segment(db, paths, start_ms=start + 900_000)
    engine.rebuild_day(day)
    sessions = db.sessions_for_day(day)
    # Ten minutes of distraction closes the first session; the later study
    # segment starts a new one.
    assert len(sessions) == 2
    assert sessions[0]["distraction_sec"] == 600
    assert sessions[1]["study_sec"] == 300


def test_local_mode_classifies_strong_entertainment(db, paths, sample_factory):
    from studytrace.services.segments import SegmentBuilder

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    for i in range(10):
        sample_factory(db, paths, ts_ms=start + i * 30_000, title="抖音 - 推荐")
    db.set_settings({
        "analysis.mode": "local",
        "analysis.local_media_recognition": True,
    })
    seg = SegmentBuilder(db, paths).build_for_window(
        start, start + 300_000, min_foreground_sec=60
    )
    assert seg is not None
    stored = db.segment(seg["id"])
    assert stored["status"] == "success"
    assert stored["activity_type"] == "entertainment"
    assert stored["model"] == "local-rules"
    assert db.scalar("SELECT COUNT(*) FROM analysis_jobs WHERE target_id=?", (seg["id"],)) == 0
    assert db.day_view(day)["entertainment_sec"] >= 240


def test_entertainment_counts_as_distraction(db, paths, make_segment):
    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start, activity="entertainment", subject="视频", confidence=0.9)
    view = db.day_view(day)
    assert view["study_sec"] == 0
    assert view["distraction_sec"] == 300
    assert view["entertainment_sec"] == 300
    assert view["social_sec"] == 0


def test_correction_rebuilds_metrics(db, paths, make_segment):
    from studytrace.services.sessions import SessionEngine

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    seg_id = make_segment(db, paths, start_ms=start, activity="entertainment", subject="视频", confidence=0.9)
    SessionEngine(db, paths).rebuild_day(day)
    assert db.day_view(day)["study_sec"] == 0
    db.correct_segment(seg_id, "activity_type", "study")
    SessionEngine(db, paths).rebuild_day(day)
    assert db.day_view(day)["study_sec"] == 300


def test_session_id_and_summary_survive_new_segment(db, paths, make_segment):
    from studytrace.services.sessions import SessionEngine

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    engine = SessionEngine(db, paths)
    make_segment(db, paths, start_ms=start)
    engine.rebuild_day(day)
    first = db.sessions_for_day(day)[0]
    db.execute(
        "UPDATE study_sessions SET summary='AI 复盘已生成', summary_model='deepseek-chat' WHERE id=?",
        (first["id"],),
    )
    make_segment(db, paths, start_ms=start + 300_000)
    engine.rebuild_day(day)
    sessions = db.sessions_for_day(day)
    assert len(sessions) == 1
    assert sessions[0]["id"] == first["id"]
    assert sessions[0]["summary"] == "AI 复盘已生成"
    assert sessions[0]["study_sec"] == 600


def test_job_idempotency_and_recovery(db, paths, make_segment):
    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    seg_id = make_segment(db, paths, start_ms=start, with_job=False)
    job1 = db.create_job("segment", seg_id, f"segment:{seg_id}")
    job2 = db.create_job("segment", seg_id, f"segment:{seg_id}")
    assert job1 == job2
    assert db.claim_job(job1)
    assert not db.claim_job(job1)
    assert db.recover_interrupted_jobs() == 1
    assert db.job(job1)["status"] == "queued"


def test_usage_and_percentiles(db):
    for latency in (1000, 2000, 3000, 4000):
        db.execute(
            "INSERT INTO api_usage(id,requested_at,model,request_kind,input_tokens,output_tokens,latency_ms,status,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (f"u{latency}", now_ms(), "deepseek-flash", "segment", 1000, 100, latency, "success", now_ms()),
        )
    usage = db.usage_today()
    assert usage["requests"] == 4
    assert usage["total_tokens"] == 4400
    avg, p50, p95 = db.latency_percentiles()
    assert avg == 2500
    assert p50 in (2000, 3000)
    assert p95 == 4000
