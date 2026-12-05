from __future__ import annotations


def test_onboarding_local_mode_finish(qapp, paths):
    from studytrace.context import AppContext
    from studytrace.ui.onboarding import OnboardingDialog

    ctx = AppContext(paths)
    dlg = OnboardingDialog(ctx)
    dlg._select_mode("local")
    dlg.consent_upload.setChecked(False)
    dlg.key_edit.clear()
    dlg._finish()
    try:
        assert dlg.completed
        assert ctx.db.setting("app.onboarding_complete") is True
        assert ctx.db.setting("analysis.mode") == "local"
        assert ctx.db.setting("privacy.consent_capture") is True
        assert ctx.db.setting("monitor.enabled") is True
        assert ctx.db.setting("privacy.consent_upload") is False
    finally:
        dlg.deleteLater()
        ctx.shutdown()
