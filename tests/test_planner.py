from studytrace.ui.planner import WeekPlanner, add_task, tasks, carry
from studytrace.services.retention import RetentionService
import pytest


def test_move_only_unfinished(db):
    add_task(db, "2026-12-31", "数学", 30)
    db.execute("UPDATE tasks SET done=1")
    add_task(db, "2026-12-31", "英语", 20)
    assert carry(db, "2027-01-01") == 1
    assert carry(db, "2027-01-01") == 0
    assert tasks(db, "2027-01-01")[0]["title"] == "英语"
    assert tasks(db, "2026-12-31")[0]["done"] == 1
    assert db.day_view("2026-12-31")["study_sec"] == 0


def test_task_retention(db, paths):
    with pytest.raises(ValueError):
        add_task(db, "2026-12-31", " ", 1)
    add_task(db, "2026-12-31", "第 1 章", 15)
    add_task(db, "2027-01-02", "第 2 章", 15)
    service = RetentionService(db, paths)
    service.delete_day("2026-12-31")
    assert not tasks(db, "2026-12-31") and len(tasks(db, "2027-01-02")) == 1
    service.delete_all_data()
    assert not db.scalar("SELECT count(*) FROM tasks")


def test_week_ui(db, qapp):
    p = WeekPlanner(db)
    p.open("2026-12-31")
    p.title.setText("画函数图像")
    p.create()
    p.toggle(tasks(db, p.day)[0])
    assert tasks(db, p.day)[0]["done"] == 1
    p.move(7)
    assert p.day == "2027-01-07"
    p.deleteLater()
