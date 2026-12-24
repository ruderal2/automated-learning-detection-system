from studytrace.services import learning as l
from studytrace.db import add_days

day = "2026-12-20"


def test_early_drill(db):
    db.execute("INSERT INTO study_notes VALUES('英语','Apple','Apple 是苹果的英文名称',?)", (day,))
    node, q, a, _ = l.questions(l.knowledge(db, day))[0]
    assert l.grade(db, node, day, q, a, True) == add_days(day, 3)
    assert l.grade(db, node, day, q, a, True) == add_days(day, 3)
    row = l.knowledge(db, day)[0]
    assert row["streak"] == 1 and row["total"] == 2
    assert l.schedule([row], day) == [0, 0, 0, 1, 0, 0, 0]
    assert l.grade(db, node, day, q, a, False) == add_days(day, 1)


def test_same_subject_options():
    cards = [
        dict(subject=s, topic=t, summary=t + "的含义是什么呢")
        for s, t in [("物理", "惯性"), ("物理", "动量"), ("数学", "导数")]
    ]
    deck = l.questions(cards)
    assert set(deck[0][3]) == {"惯性", "动量"}
    assert not deck[2][3]


def test_missing_notes():
    rows = [
        dict(summary=x, due=day) for x in ("本地识别 · 物理", "手动确认 · 数学", "", "法拉第电磁感应定律")
    ]
    assert l.schedule(rows, day)[0] == 1


def test_latest_content(db, paths, make_segment):
    from studytrace.db import day_bounds

    t = day_bounds(day)[0]
    first = make_segment(db, paths, start_ms=t)
    second = make_segment(db, paths, start_ms=t + 300000)
    db.update_segment(first, summary="Z old")
    db.update_segment(second, summary="A new")
    row = l.knowledge(db, day)[0]
    assert row["summary"] == "A new" and row["seconds"] == 600
