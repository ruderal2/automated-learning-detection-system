import csv
import json
import pytest
from studytrace.services import portfolio as p
from studytrace.db import day_bounds, add_days
from studytrace.ui.planner import add_task
from studytrace.services.retention import RetentionService

DAY = "2026-12-08"


def populate(db):
    add_task(db, DAY, "复习高数", 30)
    db.execute("INSERT INTO goals VALUES('day',?,'数学',120)", (DAY,))
    db.execute("INSERT INTO study_notes VALUES('数学','导数','导数表示瞬时变化率。',?)", (DAY,))


def test_roundtrip(db, paths, make_segment, tmp_path):
    populate(db)
    make_segment(db, paths, start_ms=day_bounds(DAY)[0], topic="不应导出的窗口内容")
    dest = tmp_path / "资料.json"
    data = p.encode(db)
    assert "不应导出" not in data.decode("utf8")
    p.save(dest, data)
    obj = p.read_file(dest)
    RetentionService(db, paths).delete_all_data()
    assert p.merge(db, obj) == 3
    assert p.merge(db, obj) == 0
    assert p.bundle(db) == obj


def test_keep_local_changes(db):
    populate(db)
    obj = p.bundle(db)
    db.execute("UPDATE tasks SET done=1")
    db.execute("UPDATE goals SET minutes=10")
    db.execute("UPDATE study_notes SET content='本地笔记'")
    assert p.merge(db, obj) == 0
    assert db.scalar("SELECT done FROM tasks") == 1
    assert db.scalar("SELECT content FROM study_notes") == "本地笔记"
    assert db.scalar("SELECT minutes FROM goals") == 10


@pytest.mark.parametrize(
    "field,value", [("minutes", True), ("minutes", 721), ("done", "1"), ("day", "2026-02-31"), ("title", "")]
)
def test_bad_data(db, field, value):
    populate(db)
    obj = p.bundle(db)
    obj["tasks"][0][field] = value
    with pytest.raises(ValueError):
        p.decode(json.dumps(obj).encode())


def test_rollback_on_error(db):
    populate(db)
    obj = p.bundle(db)
    db.execute("DELETE FROM tasks")
    db.execute("DELETE FROM goals")
    db.execute("CREATE TRIGGER fail_test BEFORE INSERT ON goals BEGIN SELECT RAISE(ABORT,'test'); END")
    import sqlite3

    with pytest.raises(sqlite3.IntegrityError):
        p.merge(db, obj)
    assert db.scalar("SELECT count(*) FROM tasks") == 0


def test_summary_csv(db, paths, make_segment):
    populate(db)
    t = day_bounds(DAY)[0]
    make_segment(db, paths, start_ms=t)
    make_segment(db, paths, start_ms=t + 300000, activity="social")
    make_segment(db, paths, start_ms=t + 600000, confidence=0.4)
    db.execute(
        "INSERT INTO focus_runs(day,kind,duration,elapsed,status) VALUES(?,'focus',1500,1500,'done')", (DAY,)
    )
    days = p.monthly(db, DAY)
    assert len(days) == 30 and days[DAY]["study"] == 300 and days[DAY]["manual"] == 1500
    assert days[DAY]["interruptions"] == 300 and days[DAY]["planned"] == 1
    assert list(days)[0] == add_days(DAY, -29)
    raw = p.csv_bytes(days).decode("utf-8-sig")
    assert len(list(csv.reader(raw.splitlines()))) == 31 and "复习高数" not in raw
