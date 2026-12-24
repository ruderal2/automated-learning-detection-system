from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlsplit

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)

log = logging.getLogger(__name__)

ERROR_MESSAGES = {
    "key_invalid": "API Key 无效，请重新填写",
    "balance": "账户余额不足，AI 分析已暂停",
    "permission": "当前 Key 没有调用权限",
    "model_not_found": "模型不可用，请在设置中更换",
    "bad_request": "请求格式异常，请更新应用",
    "payload_too_large": "图片过大，已超出接口限制",
    "rate_limited": "请求过多，稍后自动重试",
    "server_error": "DeepSeek 服务暂不可用，已排队",
    "timeout": "网络超时，稍后自动重试",
    "network": "网络不可用，任务已排队",
    "invalid_json": "分析结果格式异常，可手动重试",
    "json_mode_unsupported": "当前模型不支持 JSON 模式，已降级重试",
    "redirect": "API 返回了不受信任的重定向",
    "config": "DeepSeek 配置不完整",
    "cancelled": "请求已取消",
}


def message_for(code: str) -> str:
    return ERROR_MESSAGES.get(code, "分析失败，请稍后重试")


@dataclass
class ApiResult:
    ok: bool
    status_code: int = 0
    data: dict[str, Any] = field(default_factory=dict)
    raw: str = ""
    error_code: str = ""
    error_message: str = ""
    retryable: bool = False
    retry_after_sec: int = 0
    latency_ms: int = 0
    model: str = ""
    request_kind: str = ""
    context: Any = None


class DeepSeekClient(QObject):
    """Async DeepSeek client built on Qt's network stack.

    QNetworkAccessManager runs on the UI thread's event loop. There are no
    Python request threads to join at shutdown, and a reply can be aborted
    immediately when the app is closing or the network goes away.
    """

    finished = Signal(str, object)
    models_result = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.manager = QNetworkAccessManager(self)
        try:
            self.manager.setTransferTimeout(30_000)
        except Exception:
            pass
        self._active: dict[str, QNetworkReply] = {}
        self._counter = 0
        self._test_allow_http = False

    # ------------------------------------------------------------------ config
    def _validate_url(self, base_url: str) -> str:
        raw = (base_url or "").strip().rstrip("/")
        if raw.endswith("/chat/completions"):
            raw = raw[: -len("/chat/completions")]
        if not raw:
            raise ValueError("empty base URL")
        parts = urlsplit(raw)
        if parts.scheme not in {"https"}:
            host = (parts.hostname or "").lower()
            if not (self._test_allow_http and parts.scheme == "http" and host in {"127.0.0.1", "localhost"}):
                raise ValueError("只允许 HTTPS 的 DeepSeek API 地址")
        if not parts.hostname:
            raise ValueError("invalid base URL")
        if parts.username or parts.password:
            raise ValueError("base URL must not contain credentials")
        return raw

    def endpoint(self, base_url: str, path: str) -> QUrl:
        base = self._validate_url(base_url)
        if not path.startswith("/"):
            path = "/" + path
        return QUrl(base + path)

    def _request(self, base_url: str, path: str, key: str, payload: dict[str, Any] | None = None,
                 *, method: str = "POST", timeout_sec: int = 25, kind: str = "segment",
                 context: Any = None) -> str:
        self._counter += 1
        req_id = f"req-{self._counter}"
        try:
            url = self.endpoint(base_url, path)
            if not key:
                raise ValueError("missing key")
        except ValueError as exc:
            result = ApiResult(
                ok=False, error_code="config", error_message=str(exc), context=context,
                request_kind=kind,
            )
            QTimer.singleShot(0, lambda: self.finished.emit(req_id, result))
            return req_id

        request = QNetworkRequest(url)
        request.setRawHeader(b"Authorization", QByteArray(f"Bearer {key}".encode("utf-8")))
        request.setRawHeader(b"Content-Type", b"application/json")
        request.setRawHeader(b"Accept", b"application/json")
        request.setRawHeader(b"User-Agent", b"StudyTrace/1.0 (Windows)")
        request.setRawHeader(b"X-Client", b"StudyTrace/1.0")
        try:
            request.setTransferTimeout(max(8000, min(90_000, int(timeout_sec * 1000))))
        except Exception:
            pass
        try:
            request.setAttribute(
                QNetworkRequest.Attribute.RedirectPolicyAttribute,
                QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
            )
        except Exception:
            pass

        started = time.perf_counter()
        if method == "GET":
            reply = self.manager.get(request)
        else:
            body = QByteArray(json.dumps(payload or {}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            reply = self.manager.post(request, body)
        self._active[req_id] = reply
        timer = QTimer(reply)
        timer.setSingleShot(True)
        timer.timeout.connect(reply.abort)
        timer.start(max(8000, int(timeout_sec * 1000)) + 1200)
        reply.finished.connect(
            lambda r=reply, rid=req_id, k=kind, ctx=context, t0=started, model=(payload or {}).get("model", ""):
            self._on_finished(rid, r, k, ctx, t0, model)
        )
        return req_id

    def _on_finished(self, req_id: str, reply: QNetworkReply, kind: str, context: Any,
                     started: float, model: str) -> None:
        self._active.pop(req_id, None)
        latency = int((time.perf_counter() - started) * 1000)
        status = int(reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0)
        try:
            raw_bytes = bytes(reply.readAll())
        except Exception:
            raw_bytes = b""
        raw = raw_bytes.decode("utf-8", "replace")
        error = reply.error()
        reply.deleteLater()

        if error == QNetworkReply.NetworkError.OperationCanceledError and not status:
            code, retryable = "timeout", True
        elif error != QNetworkReply.NetworkError.NoError and not status:
            code, retryable = "network", True
        elif 300 <= status < 400:
            code, retryable = "redirect", False
        elif status in (401, 403, 402, 404):
            code, retryable = {401: "key_invalid", 403: "permission", 402: "balance", 404: "model_not_found"}[status], False
        elif status == 400:
            code, retryable = "bad_request", False
            if "response_format" in raw.lower() or "json" in raw.lower():
                code = "json_mode_unsupported"
        elif status == 413:
            code, retryable = "payload_too_large", False
        elif status == 429:
            code, retryable = "rate_limited", True
        elif status >= 500:
            code, retryable = "server_error", True
        elif error == QNetworkReply.NetworkError.TimeoutError:
            code, retryable = "timeout", True
        elif status == 200:
            code, retryable = "", False
        else:
            code, retryable = "network", True

        data: dict[str, Any] = {}
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    data = parsed
            except Exception:
                pass
        if code and not data:
            api_msg = ""
            try:
                err = data.get("error") or {}
                api_msg = err.get("message", "") if isinstance(err, dict) else ""
            except Exception:
                api_msg = ""
            if api_msg:
                code = code
                if code == "bad_request" and ("json" in api_msg.lower()):
                    code = "json_mode_unsupported"
        retry_after = 0
        header = reply.rawHeader("Retry-After")
        try:
            retry_after = int(bytes(header).decode("ascii"))
        except Exception:
            retry_after = 0
        result = ApiResult(
            ok=(status == 200 and not code and bool(data)),
            status_code=status,
            data=data,
            raw=raw[:262144],
            error_code=code,
            error_message=message_for(code) if code else "",
            retryable=retryable,
            retry_after_sec=retry_after,
            latency_ms=latency,
            model=model,
            request_kind=kind,
            context=context,
        )
        if not result.ok and not result.error_code:
            result.error_code = "network"
            result.error_message = "响应为空或不是合法 JSON"
            result.retryable = True
        self.finished.emit(req_id, result)

    # ------------------------------------------------------------------ public
    def chat(
        self,
        *,
        base_url: str,
        key: str,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 500,
        temperature: float = 0.2,
        json_mode: bool = True,
        timeout_sec: int = 25,
        kind: str = "segment",
        context: Any = None,
        disable_thinking: bool = True,
    ) -> str:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if disable_thinking:
            # DeepSeek thinking mode defaults to on for deepseek-flash. It can
            # consume the entire max_tokens budget in reasoning_content and
            # return an empty content field, which is unusable for our strict
            # JSON contract. Screen classification does not need chain-of-thought.
            payload["thinking"] = {"type": "disabled"}
        return self._request(
            base_url, "/chat/completions", key, payload,
            timeout_sec=timeout_sec, kind=kind, context=context,
        )

    def chat_without_json_mode(self, *, base_url: str, key: str, model: str,
                               messages: list[dict[str, Any]], max_tokens: int,
                               timeout_sec: int, kind: str, context: Any,
                               disable_thinking: bool = True) -> str:
        return self.chat(
            base_url=base_url, key=key, model=model, messages=messages,
            max_tokens=max_tokens, timeout_sec=timeout_sec, json_mode=False, kind=kind, context=context,
            disable_thinking=disable_thinking,
        )

    def list_models(self, *, base_url: str, key: str, test_http: bool = False) -> str:
        self._test_allow_http = test_http
        self._counter += 1
        req_id = f"models-{self._counter}"
        try:
            url = self.endpoint(base_url, "/models")
        except ValueError as exc:
            QTimer.singleShot(0, lambda error=str(exc): self.models_result.emit(
                {"ok": False, "error": error, "models": [], "latency_ms": 0}
            ))
            return req_id
        request = QNetworkRequest(url)
        request.setRawHeader(b"Authorization", QByteArray(f"Bearer {key}".encode("utf-8")))
        request.setRawHeader(b"Accept", b"application/json")
        request.setRawHeader(b"User-Agent", b"StudyTrace/1.0 (Windows)")
        request.setRawHeader(b"X-Client", b"StudyTrace/1.0")
        try:
            request.setTransferTimeout(12_000)
        except Exception:
            pass
        started = time.perf_counter()
        reply = self.manager.get(request)
        self._active[req_id] = reply
        timer = QTimer(reply)
        timer.setSingleShot(True)
        timer.timeout.connect(reply.abort)
        timer.start(13_000)

        def done():
            self._active.pop(req_id, None)
            status = int(reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0)
            latency = int((time.perf_counter() - started) * 1000)
            raw = bytes(reply.readAll()).decode("utf-8", "replace")
            err = reply.error()
            reply.deleteLater()
            models: list[str] = []
            if status == 200:
                try:
                    data = json.loads(raw)
                    models = [str(m.get("id")) for m in data.get("data", []) if m.get("id")]
                except Exception:
                    models = []
            self.models_result.emit({
                "ok": status == 200,
                "status": status,
                "models": models,
                "latency_ms": latency,
                "error": "" if status == 200 else (raw[:300] or str(err)),
            })

        reply.finished.connect(done)
        return req_id

    def abort_all(self) -> None:
        for reply in list(self._active.values()):
            try:
                reply.abort()
            except Exception:
                pass
        self._active.clear()

    def set_test_http(self, enabled: bool) -> None:
        self._test_allow_http = enabled


def extract_usage(data: dict[str, Any]) -> tuple[int, int]:
    usage = data.get("usage") or {}
    try:
        return int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
    except Exception:
        return 0, 0


def content_text(data: dict[str, Any]) -> str:
    try:
        choices = data.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    except Exception:
        return ""
    return ""


def reasoning_text(data: dict[str, Any]) -> str:
    """Fallback for endpoints that ignore thinking=disabled.

    It is only used when content is empty; the JSON parser still has to accept
    it, so a truncated chain-of-thought cannot silently become a result.
    """
    try:
        choices = data.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        value = message.get("reasoning_content")
        return value if isinstance(value, str) else ""
    except Exception:
        return ""


def finish_reason(data: dict[str, Any]) -> str:
    try:
        return str((data.get("choices") or [{}])[0].get("finish_reason") or "")
    except Exception:
        return ""
