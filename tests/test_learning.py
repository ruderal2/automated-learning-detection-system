import pytest
from studytrace.db import day_bounds, day_of, add_days, now_ms, week_start
from studytrace.services import learning as l
from studytrace.services.segments import SegmentBuilder
from studytrace.services.retention import RetentionService

DAY = add_days(day_of(now_ms()), -1)
T = day_bounds(DAY)[0] + 9 * 3600000


@pytest.mark.parametrize("gap", [15, 30, 60])
def test_saved_interval(db, paths, sample_factory, gap):
    db.set_setting("monitor.interval_sec", gap)
    for i in range(4):
        sample_factory(db, paths, ts_ms=T + i * gap * 1000, with_file=False)
    db.set_setting("monitor.interval_sec", 30)
    assert db.screen_seconds(DAY) == 4 * gap


def test_split_and_offline(db, paths, sample_factory):
    db.set_settings({"analysis.mode": "local", "learning.rules": "算法讲座=计算机"})
    for i, title in enumerate(["算法讲座", "算法讲座", "抖音", "抖音", "高数", "高数"]):
        sample_factory(db, paths, ts_ms=T + i * 30000, title=title, with_file=False)
    SegmentBuilder(db, paths).build_for_window(T, T + 180000)
    v = db.day_view(DAY)
    assert v["study_sec"] == 120 and v["entertainment_sec"] == 60
    assert len(v["segments"]) == 3 and v["segments"][0]["subject_raw"] == "计算机"
    assert not db.query("SELECT * FROM analysis_jobs")


def test_mixed_private_local(db, paths, sample_factory):
    db.set_settings({"analysis.mode": "vision", "privacy.consent_upload": True})
    for i in range(6):
        sample_factory(
            db, paths, ts_ms=T + i * 30000, title="个人文档" if i < 3 else "普通窗口", private=i < 3
        )
    SegmentBuilder(db, paths).build_for_window(T, T + 180000)
    rows = db.segments_for_day(DAY)
    assert len(rows) == 2 and rows[0]["activity_type"] == "unknown"
    assert rows[1]["status"] == "queued" and "个人" not in rows[1]["window_title"]
    assert len(db.query("SELECT * FROM analysis_jobs")) == 1


def test_static_reading_recheck(db, paths, sample_factory):
    db.set_settings({"analysis.mode": "vision", "privacy.consent_upload": True})
    builder = SegmentBuilder(db, paths)
    for i in range(4):
        start = T + i * 300000
        for j in range(10):
            sid = sample_factory(db, paths, ts_ms=start + j * 30000, with_file=False)
            db.execute("UPDATE capture_samples SET phash='identical' WHERE id=?", (sid,))
        seg = builder.build_for_window(start, start + 300000)
        if i == 0:
            db.update_segment(
                seg["id"], status="success", confidence=0.61, activity_type="study", analysis_origin="api"
            )
        elif i < 3:
            assert seg["status"] == "inherited" and seg["confidence"] == 0.61
        else:
            assert seg["status"] == "queued"


def test_batch_revision(db, paths, make_segment):
    ids = [
        make_segment(
            db,
            paths,
            start_ms=T + i * 300000,
            activity="entertainment",
            subject="娱乐",
            topic="短视频",
            focus=10,
        )
        for i in range(2)
    ]
    l.revise(db, ids, "study", "英语", "听力")
    s = db.segment(ids[0])
    assert s["focus_score"] > 10 and s["subject_raw"] == "英语" and "短视频" not in s["summary"]
    assert db.day_view(DAY)["study_sec"] == 600
    assert l.undo(db, DAY)
    assert db.segment(ids[0])["topic"] == "短视频" and db.day_view(DAY)["study_sec"] == 0
    l.revise(db, ids[:1], "study", span=(T + 10000, T + 90000))
    assert db.segment(ids[0])["foreground_sec"] == 80
    assert l.undo(db, DAY) and db.segment(ids[0])["foreground_sec"] == 300
    with pytest.raises(ValueError):
        l.revise(db, [ids[0], "invalid"], "study")
    assert db.segment(ids[0])["activity_type"] == "entertainment"


def test_goals(db, paths, make_segment):
    make_segment(db, paths, start_ms=T, subject="物理")
    make_segment(db, paths, start_ms=T + 300000, subject="英语")
    db.execute("INSERT INTO goals VALUES('day',?,'物理',20)", (DAY,))
    db.execute("INSERT INTO goals VALUES('week',?,'',120)", (week_start(DAY),))
    assert [g["actual"] for g in l.goals(db, DAY)] == [300, 600]


def test_review_schedule(db, paths, make_segment):
    make_segment(db, paths, start_ms=T)
    node, q, a, opts = l.questions(l.knowledge(db, DAY))[0]
    assert "____" in q and not opts
    assert l.grade(db, node, DAY, q, a, False) == add_days(DAY, 1)
    assert l.knowledge(db, DAY)[0]["wrong"]
    assert l.grade(db, node, add_days(DAY, 1), q, a, True) == add_days(DAY, 4)
    assert l.grade(db, node, add_days(DAY, 4), q, a, True) == add_days(DAY, 11)
    assert l.knowledge(db, DAY)[0]["hits"] == 2
    RetentionService(db, paths).delete_day(DAY)
    assert not l.knowledge(db, DAY) and not db.query("SELECT * FROM practice")


def test_profile_and_coach(db, paths, make_segment):
    for day in [T - 86400000, T]:
        for i, activity in enumerate(["study", "study", "social", "study"]):
            make_segment(db, paths, start_ms=day + i * 300000, activity=activity)
    end = T + 1200000
    p = l.profile(db, end)
    assert p["best"] == 9 and p["recovery"] == 300
    assert not l.reminder(db, end)
    db.set_settings({"coach.enabled": True, "coach.break_minutes": 5})
    assert "休息" in l.reminder(db, end)
    assert not l.reminder(db, end + 30000)
    RetentionService(db, paths).delete_all_data()
    assert db.scalar("SELECT COUNT(*) FROM nudges") == 0


def test_review_ui(qapp, db, paths, make_segment):
    from studytrace.ui.pages.coach import Quiz

    make_segment(db, paths, start_ms=T)
    deck = l.questions(l.knowledge(db, DAY, daily=True))
    dlg = Quiz(db, deck, None)
    dlg.show()
    dlg.entry.setText(deck[0][2])
    dlg.check()
    assert dlg.hits == 1 and dlg.scored
    dlg.advance()
    assert db.scalar("SELECT count(*) FROM practice") == 1
    dlg.close()


def test_privacy_text():
    from studytrace.services.redaction import sensitive

    assert sensitive("邮箱 test @ sample.org")
    assert sensitive("手机号 138 1234 5678")
    assert not sensitive("学习微积分")
