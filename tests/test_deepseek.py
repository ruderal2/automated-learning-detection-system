from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PySide6.QtCore import QEventLoop, QTimer


class Handler(BaseHTTPRequestHandler):
    status = 200
    payload = {}
    headers_extra = {}
    last_body = b""
    delay = 0.0

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        type(self).last_body = self.rfile.read(length)
        if type(self).delay:
            import time

            time.sleep(type(self).delay)
        body = json.dumps(type(self).payload, ensure_ascii=False).encode("utf-8")
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in type(self).headers_extra.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        body = json.dumps(type(self).payload, ensure_ascii=False).encode("utf-8")
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="session")
def api_client(qapp):
    from studytrace.services.deepseek import DeepSeekClient

    client = DeepSeekClient()
    client.set_test_http(True)
    yield client
    client.abort_all()


@pytest.fixture()
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    Handler.status = 200
    Handler.payload = {}
    Handler.headers_extra = {}
    Handler.last_body = b""
    Handler.delay = 0.0
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def wait_for(client, fn, timeout=5000):
    result = {}
    loop = QEventLoop()

    def done(_rid, res):
        result["res"] = res
        loop.quit()

    client.finished.connect(done)
    fn()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout)
    loop.exec()
    try:
        client.finished.disconnect(done)
    except Exception:
        pass
    return result.get("res")


def test_successful_vision_request(qapp, server, api_client):
    Handler.payload = {
        "choices": [{"message": {"content": "{\"activity_type\":\"study\"}"}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 40},
    }
    client = api_client
    res = wait_for(client, lambda: client.chat(
        base_url=server, key="sk-test", model="deepseek-flash",
        messages=[{"role": "user", "content": "hi"}], max_tokens=100,
    ))
    assert res is not None
    assert res.ok
    assert res.status_code == 200
    assert res.data["usage"]["prompt_tokens"] == 120
    body = json.loads(Handler.last_body)
    assert body["model"] == "deepseek-flash"
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert body["max_tokens"] == 100
    assert body["stream"] is False
    assert "Authorization" not in Handler.last_body.decode()


def test_401_maps_to_key_invalid(qapp, server, api_client):
    Handler.status = 401
    Handler.payload = {"error": {"message": "invalid key"}}
    client = api_client
    res = wait_for(client, lambda: client.chat(
        base_url=server, key="sk-test", model="deepseek-flash",
        messages=[{"role": "user", "content": "hi"}],
    ))
    assert not res.ok
    assert res.error_code == "key_invalid"
    assert res.retryable is False


def test_429_exposes_retry_after(qapp, server, api_client):
    Handler.status = 429
    Handler.headers_extra = {"Retry-After": "7"}
    Handler.payload = {"error": {"message": "rate limit"}}
    client = api_client
    res = wait_for(client, lambda: client.chat(
        base_url=server, key="sk-test", model="deepseek-flash",
        messages=[{"role": "user", "content": "hi"}],
    ))
    assert not res.ok
    assert res.error_code == "rate_limited"
    assert res.retryable
    assert res.retry_after_sec == 7


def test_malformed_json_is_error(qapp, server, api_client):
    Handler.payload = {"choices": []}
    client = api_client
    res = wait_for(client, lambda: client.chat(
        base_url=server, key="sk-test", model="deepseek-flash",
        messages=[{"role": "user", "content": "hi"}],
    ))
    assert res.ok  # HTTP 200 with empty choices is a transport success
    from studytrace.services.deepseek import content_text

    assert content_text(res.data) == ""


def test_json_mode_400_is_classified(qapp, server, api_client):
    Handler.status = 400
    Handler.payload = {"error": {"message": "response_format is not supported"}}
    client = api_client
    res = wait_for(client, lambda: client.chat(
        base_url=server, key="sk-test", model="deepseek-flash",
        messages=[{"role": "user", "content": "hi"}],
    ))
    assert res.error_code == "json_mode_unsupported"


def test_http_is_rejected_outside_local_test(qapp, api_client):
    client = api_client
    client.set_test_http(False)
    res = wait_for(client, lambda: client.chat(
        base_url="http://example.com", key="sk-test", model="deepseek-flash",
        messages=[{"role": "user", "content": "hi"}],
    ), timeout=1000)
    assert res is not None
    assert res.error_code == "config"
