from types import SimpleNamespace
from studytrace.ui.planner import add_task, progress, next_round
from studytrace.ui.focus_panel import FocusPanel
from studytrace.services.focus_timer import FocusTimer
from studytrace.db import day_of, now_ms


def test_follow_up(db, qapp):
    day = day_of(now_ms())
    add_task(db, day, "练习", 200)
    tid = progress(db, day)[0]["id"]
    t = [0]
    timer = FocusTimer(db, lambda: t[0])
    panel = FocusPanel(SimpleNamespace(focus=timer, db=db))
    panel.start_task(tid)
    assert timer.remaining() == 180 * 60
    t[0] += 180 * 60
    timer.tick()
    row = progress(db, day)[0]
    assert row["spent"] == 180 and not row["done"]
    assert not panel.result.isHidden()
    assert next_round(db, tid) == 20
    panel.again()
    assert timer.remaining() == 1200 and panel.result.isHidden()
    t[0] += 1200
    timer.tick()
    assert next_round(db, tid) == 25
    panel.complete()
    assert progress(db, day)[0]["done"]
    assert not next_round(db, tid)
    assert db.day_view(day)["study_sec"] == 0
    panel.deleteLater()


def test_deleted_task(db, qapp):
    add_task(db, "2026-12-16", "函数", 10)
    tid = progress(db, "2026-12-16")[0]["id"]
    t = [0]
    timer = FocusTimer(db, lambda: t[0])
    panel = FocusPanel(SimpleNamespace(focus=timer, db=db))
    panel.start_task(tid)
    db.execute("DELETE FROM tasks")
    t[0] = 600
    timer.tick()
    assert panel.result.isHidden() and timer.today()["seconds"] == 600
    panel.deleteLater()
