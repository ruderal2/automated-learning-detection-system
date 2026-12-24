from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from studytrace.context import AppContext
from studytrace.services.search import find
from studytrace.ui.widgets import SearchDialog
from studytrace.ui.planner import add_task
from studytrace.ui.journal import save_entry
from studytrace.ui.main_window import MainWindow
from studytrace.db import day_of, day_bounds, now_ms


def test_literal_and_keyboard(db, qapp):
    add_task(db, "2026-12-14", "进度 %_ Test", 30)
    save_entry(db, "2026-12-15", "另一天", "题目", "")
    assert len(find(db, "%_")) == 1
    assert not find(db, "%_", "笔记")
    assert not find(db, "' OR 1=1 --")
    dlg = SearchDialog(db, initial="test")
    assert dlg.list.count() == 1
    dlg.input.clear()
    QTest.keyClick(dlg.input, Qt.Key.Key_Down)
    assert dlg.list.currentRow() == 1
    dlg.input.setText("题目")
    QTest.keyClick(dlg.input, Qt.Key.Key_Return)
    assert dlg.selected["args"] == {"anchor_day": "2026-12-15", "open_journal": True}
    dlg.deleteLater()


def test_search_routes(qapp, paths, make_segment, monkeypatch):
    ctx = AppContext(paths)
    db = ctx.db
    day = day_of(now_ms())
    make_segment(db, paths, start_ms=day_bounds(day)[0] + 28800000, frames=False)
    ctx.sessions.rebuild_day(day)
    add_task(db, day, "练习", 20)
    save_entry(db, day, "手记内容", "", "")
    db.execute("INSERT INTO study_notes VALUES('数学','导数','极限',?)", (day,))
    hits = find(db, day)
    assert {h["kind"] for h in hits} == {"会话", "任务", "手记", "笔记"}
    win = MainWindow(ctx)
    win.show()
    QTest.qWait(150)
    opened = []
    from studytrace.ui.pages.dashboard import DashboardPage

    monkeypatch.setattr(DashboardPage, "open_journal", lambda self: opened.append(self.day))
    for hit in hits:
        win.navigate(hit["page"], **hit["args"])
        QTest.qWait(30)
        assert win.stack.currentWidget() is win.pages[hit["page"]]
    assert opened == [day]
    assert win.pages["review"].tree.currentItem().text(0) == "导数"
    assert win.pages["plan"].planner.day == day
    win.hide()
    win.prepare_shutdown()
    ctx.shutdown()
