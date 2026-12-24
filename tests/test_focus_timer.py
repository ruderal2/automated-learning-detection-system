from studytrace.services.focus_timer import FocusTimer
from studytrace.services.retention import RetentionService
from studytrace.db import now_ms, day_of
from studytrace.ui.planner import add_task
import pytest


def test_pause_and_restore(qapp, db):
    tick = [0]
    c = FocusTimer(db, lambda: tick[0])
    c.start(1)
    tick[0] += 19
    c.pause()
    tick[0] += 300
    restored = FocusTimer(db, lambda: tick[0])
    assert not restored.running and restored.display() == "00:41"
    restored.resume()
    tick[0] += 42
    restored.tick()
    restored.tick()
    assert restored.today() == dict(rounds=1, seconds=60)
    assert not db.setting("monitor.enabled")
    assert db.day_view(day_of(now_ms()))["study_sec"] == 0


def test_cancellation_and_break(qapp, db):
    tick = [0]
    c = FocusTimer(db, lambda: tick[0])
    c.start(5)
    with pytest.raises(ValueError):
        c.start(1)
    c.cancel()
    c.start(5, kind="break")
    tick[0] += 300
    c.tick()
    assert c.today()["rounds"] == 0 and not c.row


def test_lock_and_suspend(qapp, paths):
    from studytrace.context import AppContext

    ctx = AppContext(paths)
    ctx.focus.start(2)
    ctx.on_lock()
    assert not ctx.focus.running
    ctx.on_unlock()
    ctx.focus.resume()
    ctx.on_suspend()
    assert not ctx.focus.running
    ctx.on_resume()
    ctx.shutdown()


def test_focus_deletion(qapp, db, paths):
    day = day_of(now_ms())
    add_task(db, day, "复习", 25)
    c = FocusTimer(db)
    c.start(25, db.scalar("select id from tasks"))
    RetentionService(db, paths).delete_day(day)
    c.reconcile()
    assert not c.row and not c.running
