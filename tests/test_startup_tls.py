from unittest.mock import Mock
import pytest

@pytest.mark.parametrize("settings,expected", [
    ({"analysis.mode":"local"},False),
    ({"monitor.privacy_mask":True},False),
    ({"privacy.consent_upload":False},False),
    ({"analysis.warm_connection":False},False),
    ({"analysis.ai_enabled":False},False),
    ({},True),
])
def test_startup_only_connects_when_permitted(qapp,db,paths,settings,expected,monkeypatch):
    from studytrace.services.analysis import AnalysisController
    db.set_settings({"analysis.mode":"vision","privacy.consent_upload":True,
                     "analysis.base_url":"https://127.0.0.1",**settings})
    secrets=Mock()
    secrets.get_key.return_value="local-test-placeholder"
    controller=AnalysisController(db,paths,secrets)
    calls=Mock()
    monkeypatch.setattr(controller.client,"list_models",calls)
    try:
        controller._warmup()
        assert calls.call_count==int(expected)
    finally:
        controller.stop()
