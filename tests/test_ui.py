from __future__ import annotations

import json

from PySide6.QtTest import QTest


def test_main_window_pages_smoke(qapp, db, paths, make_segment):
    from studytrace.db import day_bounds, day_of, now_ms
    from studytrace.ui.main_window import MainWindow

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    seg_id = make_segment(db, paths, start_ms=start)
    db.set_settings({
        "app.onboarding_complete": True,
        "privacy.consent_capture": True,
        "privacy.consent_upload": True,
        "monitor.enabled": False,
    })
    from studytrace.context import AppContext
    ctx = AppContext(paths)
    ctx.sessions.rebuild_day(day)
    window = MainWindow(ctx)
    window.show()
    QTest.qWait(180)
    for key in ("dashboard", "live", "timeline", "report", "data", "settings", "privacy"):
        window.navigate(key)
        QTest.qWait(30)
        assert window.stack.currentWidget() is window.pages[key]
    sessions = ctx.db.sessions_for_day(day)
    if sessions:
        window.navigate("session", session_id=sessions[0]["id"])
        QTest.qWait(50)
        assert window.pages["session"].session_id == sessions[0]["id"]
    privacy_page = window.pages["privacy"]
    assert hasattr(privacy_page, "consent_toggle")
    assert hasattr(privacy_page, "consent_btn")
    pix = window.grab()
    assert not pix.isNull()
    window.hide()
    window.prepare_shutdown()
    ctx.shutdown()


def test_start_recording_and_recap_dialog(qapp, db, paths, make_segment):
    from studytrace.context import AppContext
    from studytrace.db import day_bounds, day_of, now_ms
    from studytrace.ui.recap import RecapCard, RecapDialog
    from PySide6.QtTest import QTest

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    db.set_settings({
        "privacy.consent_capture": True,
        "privacy.consent_upload": False,
        "monitor.enabled": False,
    })
    ctx = AppContext(paths)
    assert ctx.start_recording() is True
    assert ctx.capture.enabled is True
    assert ctx.capture.is_paused() is False
    ctx.stop_recording()
    assert ctx.capture.enabled is False

    dlg = RecapDialog(ctx, day)
    dlg.show()
    QTest.qWait(120)
    assert len(dlg.findChildren(RecapCard)) == 10
    dlg.close()
    ctx.shutdown()
