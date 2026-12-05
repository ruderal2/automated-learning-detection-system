from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PySide6.QtCore import QEventLoop, QTimer


class AnalysisHandler(BaseHTTPRequestHandler):
    content = ""
    status = 200
    calls = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        type(self).calls.append(body)
        payload = {
            "choices": [{"message": {"content": type(self).content}}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 120},
        }
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture()
def analysis_server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), AnalysisHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    AnalysisHandler.calls = []
    AnalysisHandler.status = 200
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def _wait_signal(obj, signal, timeout=6000, start=None):
    loop = QEventLoop()
    captured = {}

    def handler(*args):
        captured["args"] = args
        loop.quit()

    signal.connect(handler)
    if start is not None:
        start()
    QTimer.singleShot(timeout, loop.quit)
    loop.exec()
    try:
        signal.disconnect(handler)
    except Exception:
        pass
    return captured.get("args")


def _queue_segment(db, paths, make_segment):
    day = "2026-12-04"
    start = 1796342400000
    seg_id = make_segment(db, paths, start_ms=start, with_job=False)
    db.update_segment(seg_id, status="queued")
    job = db.create_job("segment", seg_id, f"segment:{seg_id}")
    return seg_id, job


def _settings(db, server, *, preview=False, consent=True):
    db.set_settings({
        "analysis.mode": "vision",
        "analysis.ai_enabled": True,
        "privacy.consent_upload": consent,
        "monitor.privacy_mask": False,
        "privacy.upload_keyframes": True,
        "analysis.base_url": server,
        "analysis.max_frames": 2,
        "analysis.upload_preview": preview,
        "analysis.warm_connection": False,
        "analysis.daily_budget_tokens": 500000,
    })


def test_controller_vision_round_trip(qapp, analysis_server, db, paths, make_segment):
    from studytrace.services.analysis import AnalysisController
    from studytrace.services.deepseek import DeepSeekClient
    from studytrace.security import SecretStore

    day = "2026-12-04"
    start = 1796342400000  # fixed day; sample day helper uses local date
    seg_id = make_segment(db, paths, start_ms=start, with_job=False)
    db.update_segment(seg_id, status="queued")
    # The fixture writes samples with today's local_day; not relevant to analysis.
    job = db.create_job("segment", seg_id, f"segment:{seg_id}")
    db.set_settings({
        "analysis.mode": "vision",
        "analysis.ai_enabled": True,
        "privacy.consent_upload": True,
        "monitor.privacy_mask": False,
        "privacy.upload_keyframes": True,
        "analysis.base_url": analysis_server,
        "analysis.max_frames": 2,
        "analysis.upload_preview": False,
        "analysis.warm_connection": False,
        "analysis.daily_budget_tokens": 500000,
    })
    secrets = SecretStore(paths.secrets)
    secrets.set_key("sk-test-key")
    AnalysisHandler.content = json.dumps({
        "activity_type": "study", "subject": "线性代数", "topic": "特征值",
        "focus_score": 90, "engagement": "active", "confidence": 0.92,
        "summary": "在推导特征值。", "evidence": ["画面出现公式", "标题一致"],
        "distractions": [], "is_sensitive": False, "suggested_subject": "线性代数",
    }, ensure_ascii=False)
    client = DeepSeekClient()
    client.set_test_http(True)
    ctl = AnalysisController(db, paths, secrets, client=client)
    ctl.start()
    try:
        result = _wait_signal(ctl, ctl.segment_analyzed, timeout=8000)
        assert result, "analysis did not finish"
        seg = db.segment(seg_id)
        assert seg["status"] == "success", seg
        assert seg["activity_type"] == "study"
        assert seg["input_tokens"] == 900
        assert seg["uploaded_frames"] == 2
        job_row = db.job(job)
        assert job_row["status"] == "success"
        assert AnalysisHandler.calls, "server received no request"
        body = json.loads(AnalysisHandler.calls[0])
        assert body["model"] == "deepseek-flash"
        content = body["messages"][1]["content"]
        assert any(isinstance(p, dict) and p.get("type") == "image_url" for p in content)
        assert db.usage_today()["requests"] >= 1
        assert db.latency_percentiles()[0] >= 0
    finally:
        ctl.shutdown()
        client.abort_all()
        ctl.deleteLater()
        client.deleteLater()
        secrets.clear()
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()


def test_controller_requires_consent(qapp, analysis_server, db, paths, make_segment):
    from studytrace.services.analysis import AnalysisController
    from studytrace.services.deepseek import DeepSeekClient
    from studytrace.security import SecretStore

    seg_id, job = _queue_segment(db, paths, make_segment)
    _settings(db, analysis_server, consent=False)
    secrets = SecretStore(paths.secrets)
    secrets.set_key("sk-test-key")
    client = DeepSeekClient()
    client.set_test_http(True)
    ctl = AnalysisController(db, paths, secrets, client=client)
    ctl.start()
    try:
        from PySide6.QtTest import QTest

        QTest.qWait(600)
        assert AnalysisHandler.calls == []
        assert ctl._state()["state"] == "consent_required"
        assert db.segment(seg_id)["status"] == "queued"
    finally:
        ctl.shutdown()
        client.abort_all()
        secrets.clear()
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication

        ctl.deleteLater()
        client.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()


def test_controller_upload_preview_then_approve(qapp, analysis_server, db, paths, make_segment):
    from studytrace.services.analysis import AnalysisController
    from studytrace.services.deepseek import DeepSeekClient
    from studytrace.security import SecretStore

    seg_id, _job = _queue_segment(db, paths, make_segment)
    _settings(db, analysis_server, preview=True, consent=True)
    AnalysisHandler.content = json.dumps({
        "activity_type": "study", "subject": "线性代数", "topic": "特征值",
        "focus_score": 90, "engagement": "active", "confidence": 0.92,
        "summary": "在推导特征值。", "evidence": ["画面出现公式", "标题一致"],
        "distractions": [], "is_sensitive": False, "suggested_subject": "线性代数",
    }, ensure_ascii=False)
    secrets = SecretStore(paths.secrets)
    secrets.set_key("sk-test-key")
    client = DeepSeekClient()
    client.set_test_http(True)
    ctl = AnalysisController(db, paths, secrets, client=client)
    preview = _wait_signal(ctl, ctl.preview_requested, timeout=5000, start=ctl.start)
    try:
        assert preview is not None
        info = preview[0]
        assert info["segment_id"] == seg_id
        assert info["paths"]
        ctl.resolve_preview(seg_id, True)
        result = _wait_signal(ctl, ctl.segment_analyzed, timeout=7000)
        assert result is not None
        assert db.segment(seg_id)["status"] == "success"
        assert db.segment(seg_id)["preview_approved"] == 1
    finally:
        ctl.shutdown()
        client.abort_all()
        secrets.clear()
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication

        ctl.deleteLater()
        client.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()
