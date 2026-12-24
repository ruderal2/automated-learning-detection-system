from studytrace.context import AppContext


def test_startup_recovery(qapp, paths):
    ctx = AppContext(paths)
    assert not ctx.previous_unclean
    ctx.capture.set_enabled(True)
    ctx.capture.pause(10)
    ctx.shutdown()
    assert not paths.crash_marker.exists()
    paths.crash_marker.write_text("123")
    ctx = AppContext(paths)
    assert ctx.startup_summary()["previous_unclean"]
    assert ctx.capture.current_status()["state"] == "paused"
    ctx.use_local_recovery()
    assert ctx.db.setting("analysis.mode") == "local"
    assert ctx.capture.current_status()["state"] == "off"
    ctx.shutdown()
    ctx.on_lock()
    ctx.on_resume()
    ctx._daily_maintenance()
