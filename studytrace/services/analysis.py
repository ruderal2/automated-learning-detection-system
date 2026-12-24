from __future__ import annotations

import dataclasses
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from ..db import Database, day_of, now_ms
from ..paths import AppPaths
from ..security import SecretStore
from . import images, prompts, recognition
from .deepseek import (
    ApiResult, DeepSeekClient, content_text, extract_usage, finish_reason,
    message_for, reasoning_text,
)

log = logging.getLogger(__name__)


@dataclass
class PreparedUpload:
    image_paths: list[str]
    upload_bytes: int
    width: int = 0
    height: int = 0


class PrepSignals(QObject):
    done = Signal(str, object)
    failed = Signal(str, str)


class KeyframePrepTask(QRunnable):
    def __init__(
        self,
        segment_id: str,
        frames: list[dict[str, Any]],
        paths: AppPaths,
        out_dir: Path,
        *,
        max_edge: int,
        quality: int,
        masks: list[dict],
    ):
        super().__init__()
        self.segment_id = segment_id
        self.frames = frames
        self.paths = paths
        self.out_dir = out_dir
        self.max_edge = max_edge
        self.quality = quality
        self.masks = masks
        self.signals = PrepSignals()

    @Slot()
    def run(self) -> None:
        try:
            prepared: list[str] = []
            total = 0
            width = height = 0
            for idx, frame in enumerate(self.frames):
                rel = frame.get("file_path")
                source = self.paths.resolve_safe(rel)
                if source is None or not source.exists():
                    continue
                item = images.prepare_keyframe(
                    source,
                    self.out_dir,
                    f"{self.segment_id}-{idx}.jpg",
                    max_edge=self.max_edge,
                    quality=self.quality,
                    masks=self.masks,
                )
                if item.bytes > 8 * 1024 * 1024:
                    raise ValueError("keyframe_too_large")
                prepared.append(self.paths.relative(item.path))
                total += item.bytes
                width, height = item.width, item.height
            self.signals.done.emit(self.segment_id, PreparedUpload(prepared, total, width, height))
        except Exception as exc:  # noqa: BLE001
            log.exception("Keyframe preparation failed")
            self.signals.failed.emit(self.segment_id, str(exc))


def _data_url(path: Path) -> str:
    import base64

    data = path.read_bytes()
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def _json_safe_rules(corrections: list[dict[str, Any]]) -> list[str]:
    rules: list[str] = []
    for row in corrections:
        if row.get("field") == "activity_type":
            rules.append(f"用户曾把 {row.get('old_value')} 纠正为 {row.get('new_value')}")
        elif row.get("field") == "subject_raw":
            rules.append(f"主题曾被修正为 {row.get('new_value')}")
    return rules[:3]


class AnalysisController(QObject):
    state_changed = Signal(dict)
    segment_analyzed = Signal(dict)
    banner = Signal(str, str)
    preview_requested = Signal(dict)
    budget_notice = Signal()
    log_event = Signal(str)

    def __init__(
        self,
        db: Database,
        paths: AppPaths,
        secrets: SecretStore,
        client: DeepSeekClient | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.db = db
        self.paths = paths
        self.secrets = secrets
        self.client = client or DeepSeekClient(self)
        self.client.finished.connect(self._on_api_finished)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._pool.setExpiryTimeout(10_000)
        self._prep_active = 0
        self._prep_active_job: dict[str, dict[str, Any]] = {}
        self._prep_tasks: dict[str, KeyframePrepTask] = {}
        self._active: dict[str, dict[str, Any]] = {}
        self._preview_waiting: dict[str, dict[str, Any]] = {}
        self._timer = QTimer(self)
        self._timer.setInterval(2500)
        self._timer.timeout.connect(self._pump)
        self._running = False
        self._stopping = False
        self._last_budget_notice = ""
        self._last_state_emit = 0.0
        self._pump_scheduled = False
        self._test_models_connected = False

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._timer.start()
        self._warmup()
        self._pump()
        log.info("Analysis controller started")

    def stop(self) -> None:
        self._stopping = True
        self._running = False
        self._timer.stop()
        self.client.abort_all()
        self._pool.waitForDone(2000)
        self._prep_tasks.clear()
        log.info("Analysis controller stopped")

    def _warmup(self) -> None:
        if not self.db.setting("analysis.warm_connection", True) or self._blocked_reason():
            return
        key = self.secrets.get_key()
        if not key:
            return
        base = str(self.db.setting("analysis.base_url", "https://api.deepseek.com"))
        try:
            self.client.list_models(base_url=base, key=key)
        except Exception:
            pass

    def wake(self) -> None:
        if not self._running or self._stopping:
            return
        if self._pump_scheduled:
            return
        self._pump_scheduled = True
        QTimer.singleShot(120, self._scheduled_pump)

    @Slot()
    def _scheduled_pump(self) -> None:
        self._pump_scheduled = False
        self._pump()

    @Slot()
    def _pump(self) -> None:
        if not self._running or self._stopping:
            return
        self._check_budget()
        state = self._state()
        if state["blocked_reason"]:
            if time.monotonic() - self._last_state_emit > 3:
                self.state_changed.emit(state)
            return
        max_conc = max(1, int(self.db.setting("analysis.max_concurrency", 2)))
        free = max_conc - len(self._active) - self._prep_active
        if free <= 0:
            return
        jobs = self.db.due_jobs(limit=free * 3)
        if not jobs:
            if time.monotonic() - self._last_state_emit > 3:
                self.state_changed.emit(state)
            return
        started = 0
        for job in jobs:
            if started >= free:
                break
            if job["target_id"] in self._preview_waiting:
                continue
            if not self.db.claim_job(job["id"]):
                continue
            started += 1
            self._start_job(self.db.job(job["id"]) or job)
        self.state_changed.emit(self._state())

    # ------------------------------------------------------------------ state
    def _blocked_reason(self) -> str:
        if not self.db.setting("analysis.ai_enabled", True):
            return "ai_disabled"
        mode = str(self.db.setting("analysis.mode", "vision"))
        if mode == "local":
            return "local_mode"
        if not bool(self.db.setting("privacy.consent_upload", False)):
            return "consent_required"
        if bool(self.db.setting("monitor.privacy_mask", False)):
            return "privacy_mask"
        if not self.secrets.get_key():
            return "no_key"
        circuit = int(self.db.setting("ai.circuit_until", 0) or 0)
        if circuit > now_ms():
            return "circuit"
        usage = self.db.usage_today()
        budget = int(self.db.setting("analysis.daily_budget_tokens", 500000))
        if int(usage.get("total_tokens", 0)) >= budget:
            return "budget"
        return ""

    def _state(self) -> dict[str, Any]:
        usage = self.db.usage_today()
        budget = max(1, int(self.db.setting("analysis.daily_budget_tokens", 500000)))
        total = int(usage.get("total_tokens", 0))
        avg, p50, p95 = self.db.latency_percentiles()
        reason = self._blocked_reason()
        labels = {
            "": "运行中",
            "no_key": "未配置 Key",
            "local_mode": "纯本地模式",
            "ai_disabled": "AI 已暂停",
            "circuit": "服务熔断中",
            "budget": "预算已用尽",
            "consent_required": "未同意上传",
            "privacy_mask": "隐私遮罩",
        }
        return {
            "state": reason or "running",
            "label": labels.get(reason, "等待中"),
            "blocked_reason": reason,
            "has_key": bool(self.secrets.get_key()),
            "mode": str(self.db.setting("analysis.mode", "vision")),
            "active": len(self._active),
            "preparing": self._prep_active,
            "queue": self.db.queue_counts(),
            "usage": usage,
            "budget": budget,
            "budget_pct": min(1.0, total / budget) if budget else 0.0,
            "circuit_until": int(self.db.setting("ai.circuit_until", 0) or 0),
            "last_error": str(self.db.setting("ai.last_error", "") or ""),
            "latency_avg": avg,
            "latency_p50": p50,
            "latency_p95": p95,
        }

    def _check_budget(self) -> None:
        usage = self.db.usage_today()
        total = int(usage.get("total_tokens", 0))
        budget = int(self.db.setting("analysis.daily_budget_tokens", 500000))
        if budget <= 0:
            return
        pct = total / budget
        today = day_of(now_ms())
        noticed = str(self.db.setting("ai.budget_notice_day", "") or "")
        if pct >= 0.8 and noticed != today:
            self.db.set_setting("ai.budget_notice_day", today)
            self.db.audit("budget_notice", {"used": total, "budget": budget})
            self.budget_notice.emit()
        if pct >= 1.0:
            self._last_budget_notice = today

    # ------------------------------------------------------------------ dispatch
    def _start_job(self, job: dict[str, Any]) -> None:
        segment_id = job["target_id"]
        seg = self.db.segment(segment_id)
        if not seg:
            self.db.fail_job(job["id"], "segment_missing", False, 0, dead=True)
            return
        if seg.get("status") in {"skipped", "local_only", "success", "inherited"}:
            self.db.fail_job(job["id"], f"segment_{seg.get('status')}", False, 0, dead=True)
            return
        mode = str(self.db.setting("analysis.mode", "vision"))
        if mode == "local":
            self.db.mark_segment_skipped(segment_id, "local_mode", job["id"])
            self._decrease_and_wake()
            return
        if not self.secrets.get_key():
            self.db.requeue_job(job["id"])
            self.state_changed.emit(self._state())
            return

        use_images = (
            mode == "vision"
            and bool(self.db.setting("privacy.upload_keyframes", True))
            and not bool(self.db.setting("monitor.privacy_mask", False))
            and not bool(seg.get("is_sensitive"))
        )
        existing = _load_json_list(seg.get("keyframe_paths_json"))
        if use_images and existing:
            valid = [p for p in existing if (self.paths.resolve_safe(p) or Path()).exists()]
            if valid:
                if bool(self.db.setting("analysis.upload_preview", False)) and not int(
                    seg.get("preview_approved") or 0
                ):
                    # App restarted while a preview was pending: never bypass
                    # explicit consent for the already-prepared keyframes.
                    self._preview_waiting[segment_id] = {
                        "job": job, "segment": seg, "paths": valid,
                        "upload_bytes": int(seg.get("upload_bytes") or 0),
                    }
                    self.db.requeue_job(job["id"])
                    self.preview_requested.emit({
                        "segment_id": segment_id,
                        "title": seg.get("window_title", ""),
                        "paths": valid,
                        "bytes": int(seg.get("upload_bytes") or 0),
                    })
                    self.state_changed.emit(self._state())
                    return
                self._send_request(
                    job, seg, valid, int(seg.get("upload_bytes") or 0), image_mode="vision"
                )
                return
        if use_images:
            frames = self.db.segment_frames(segment_id)
            frames = [f for f in frames if f.get("file_path")]
            if frames:
                self._prep_active += 1
                out_dir = self.paths.day_dir(self.paths.keyframes, int(seg["started_at"]))
                task = KeyframePrepTask(
                    segment_id, frames, self.paths, out_dir,
                    max_edge=int(self.db.setting("analysis.image_max_edge", 1152)),
                    quality=int(self.db.setting("analysis.jpeg_quality", 78)),
                    masks=list(self.db.setting("privacy.mask_regions", []) or []),
                )
                task.signals.done.connect(self._on_prep_done)
                task.signals.failed.connect(self._on_prep_failed)
                task.setAutoDelete(False)
                self._prep_active_job[segment_id] = job
                self._prep_tasks[segment_id] = task
                self._pool.start(task)
                self.state_changed.emit(self._state())
                return
        # No usable image (or text mode): use metadata-only analysis.
        self._send_request(job, seg, [], 0, image_mode="text")

    @Slot(str, object)
    def _on_prep_done(self, segment_id: str, prepared: PreparedUpload) -> None:
        self._prep_active = max(0, self._prep_active - 1)
        self._prep_tasks.pop(segment_id, None)
        job = self._prep_active_job.pop(segment_id, None)
        if self._stopping or not self._running:
            return
        seg = self.db.segment(segment_id)
        if not job or not seg:
            self._decrease_and_wake()
            return
        if not prepared.image_paths:
            self._send_request(job, seg, [], 0, image_mode="text")
            return
        self.db.update_segment(
            segment_id,
            keyframe_paths_json=json.dumps(prepared.image_paths, ensure_ascii=False),
            upload_bytes=prepared.upload_bytes,
        )
        if bool(self.db.setting("analysis.upload_preview", False)) and not int(seg.get("preview_approved") or 0):
            self._preview_waiting[segment_id] = {
                "job": job, "segment": seg, "paths": prepared.image_paths,
                "upload_bytes": prepared.upload_bytes,
            }
            self.db.requeue_job(job["id"])
            self.preview_requested.emit({
                "segment_id": segment_id,
                "title": seg.get("window_title", ""),
                "paths": prepared.image_paths,
                "bytes": prepared.upload_bytes,
            })
            self.state_changed.emit(self._state())
            return
        self._send_request(job, seg, prepared.image_paths, prepared.upload_bytes, image_mode="vision")

    @Slot(str, str)
    def _on_prep_failed(self, segment_id: str, error: str) -> None:
        self._prep_active = max(0, self._prep_active - 1)
        self._prep_tasks.pop(segment_id, None)
        job = self._prep_active_job.pop(segment_id, None)
        if self._stopping or not self._running:
            return
        if job:
            self.db.fail_job(job["id"], "keyframe_error:" + error, False, 0, dead=True)
        self.db.fail_segment(segment_id, "keyframe_error", error)
        self._decrease_and_wake()

    @Slot(str, bool)
    def resolve_preview(self, segment_id: str, approved: bool) -> None:
        item = self._preview_waiting.pop(segment_id, None)
        if not item:
            return
        job = item["job"]
        if approved:
            self.db.update_segment(segment_id, preview_approved=1)
            self.db.requeue_job(job["id"])
            self.wake()
        else:
            self.db.mark_segment_skipped(segment_id, "user_rejected_upload", job["id"])
            self.db.audit("upload_rejected", {"segment_id": segment_id})
            self._decrease_and_wake()

    def _send_request(
        self,
        job: dict[str, Any],
        seg: dict[str, Any],
        image_paths: list[str],
        upload_bytes: int,
        *,
        image_mode: str,
        repair_ctx: dict[str, Any] | None = None,
    ) -> None:
        if self._stopping or not self._running:
            self.db.requeue_job(job["id"])
            return
        if (
            not bool(self.db.setting("privacy.consent_upload", False))
            or bool(self.db.setting("monitor.privacy_mask", False))
            or str(self.db.setting("analysis.mode", "vision")) == "local"
        ):
            self.db.requeue_job(job["id"])
            self.state_changed.emit(self._state())
            return
        key = self.secrets.get_key()
        if not key:
            self.db.requeue_job(job["id"])
            self._decrease_and_wake()
            return
        mode = image_mode
        image_data: list[str] = []
        try:
            if mode == "vision":
                for rel in image_paths:
                    path = self.paths.resolve_safe(rel)
                    if path is None or not path.exists():
                        continue
                    image_data.append(_data_url(path))
                if not image_data:
                    mode = "text"
        except OSError:
            mode = "text"
            image_data = []

        prev = self.db.query_one(
            "SELECT subject_raw FROM analysis_segments WHERE status IN ('success','inherited')"
            " AND subject_raw!='' AND subject_raw!='unknown' ORDER BY ended_at DESC LIMIT 1"
        )
        previous_subject = str(prev["subject_raw"]) if prev else ""
        user_rules = _json_safe_rules(self.db.recent_corrections(3))
        pack = prompts.observation_pack(
            seg, previous_subject=previous_subject, user_rules=user_rules,
            redact=bool(self.db.setting("privacy.redact_titles", True)),
        )
        # Hard guard for the documented 48 MiB request body limit. Our keyframes
        # are ~150-450 KB; if a custom quality produced huge files, degrade to
        # metadata-only instead of building an oversized request.
        if sum(len(x) for x in image_data) + len(json.dumps(pack, ensure_ascii=False)) > 44 * 1024 * 1024:
            image_data = []
            mode = "text"
        messages = prompts.build_messages(pack, image_data, text_only=(mode == "text"))
        model = str(self.db.setting(
            "analysis.model_vision" if mode == "vision" else "analysis.model_text",
            "deepseek-flash" if mode == "vision" else "deepseek-chat",
        ))
        base = str(self.db.setting("analysis.base_url", "https://api.deepseek.com"))
        timeout = int(self.db.setting("analysis.timeout_sec", 25))
        max_tokens = int(self.db.setting("analysis.max_tokens", 520))
        if repair_ctx is not None:
            messages = [
                {"role": "system", "content": (
                    "你是 JSON 修复器。把用户提供的模型输出修复为符合给定字段的合法 JSON。"
                    "不得新增事实，不得改变 activity_type/focus_score 等已有值；无法修复时输出 "
                    "{\"error\":\"unrepairable\"}。只输出 JSON。"
                )},
                {"role": "user", "content": (
                    "字段：activity_type, subject, topic, focus_score, engagement, confidence, "
                    "summary, evidence(2-4), distractions, is_sensitive, suggested_subject。\n"
                    "待修复内容：\n" + str(repair_ctx.get("raw", ""))[:12000]
                )},
            ]
            model = str(self.db.setting("analysis.model_text", "deepseek-chat"))
            image_data = []
            mode = "text"
        input_est, _ = prompts.estimate_tokens(pack, len(image_data), max_tokens)
        prior = repair_ctx or {}
        context = {
            "job": job, "segment": seg,
            "image_count": int(prior.get("image_count", len(image_data))),
            "upload_bytes": int(prior.get("upload_bytes", upload_bytes)),
            "image_paths": list(prior.get("image_paths", image_paths)),
            "pack": pack, "model": model, "started": time.perf_counter(),
            "input_est": input_est, "no_json_retry": False,
            "repair_attempted": repair_ctx is not None,
            "prior_tokens": prior.get("prior_tokens", (0, 0)),
            "original_latency": prior.get("original_latency", 0),
            "kind": "repair" if repair_ctx else "segment",
            "image_mode": mode,
            "original_image_mode": prior.get("original_image_mode", mode),
        }
        req_id = self.client.chat(
            base_url=base,
            key=key,
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            timeout_sec=timeout,
            json_mode=True,
            kind=context["kind"],
            context=context,
        )
        self._active[req_id] = context
        log.info(
            "DeepSeek request %s segment=%s mode=%s images=%d max_tokens=%d",
            req_id, seg.get("id"), mode, len(image_data), max_tokens,
        )
        self.state_changed.emit(self._state())

    # ------------------------------------------------------------------ responses
    def _on_api_finished(self, req_id: str, result: ApiResult) -> None:
        if self._stopping:
            return
        context = self._active.pop(req_id, None)
        if not context:
            return
        job = context["job"]
        seg = context["segment"]
        if not result.ok:
            if result.error_code == "json_mode_unsupported" and not context.get("no_json_retry"):
                context["no_json_retry"] = True
                # Rebuild without response_format. We intentionally keep the
                # same parsed messages and no images change.
                key = self.secrets.get_key()
                if key:
                    messages = self._messages_for_retry(context)
                    new_id = self.client.chat_without_json_mode(
                        base_url=str(self.db.setting("analysis.base_url", "https://api.deepseek.com")),
                        key=key,
                        model=context["model"],
                        messages=messages,
                        max_tokens=int(self.db.setting("analysis.max_tokens", 520)),
                        timeout_sec=int(self.db.setting("analysis.timeout_sec", 25)),
                        kind=context["kind"],
                        context=context,
                    )
                    self._active[new_id] = context
                    log.info("Retrying request without JSON mode: %s", new_id)
                    return
            self._handle_api_failure(context, result)
            return

        text = content_text(result.data)
        if not text:
            # Some OpenAI-compatible providers ignore thinking=disabled. Use
            # reasoning_content only as a parse candidate; the schema must still
            # validate, so a truncated thought cannot become a false result.
            text = reasoning_text(result.data)
        if not text:
            reason = "empty_content"
            if finish_reason(result.data) == "length":
                reason = "empty_content_token_limit"
            self._handle_parse_failure(context, result, reason)
            return
        try:
            parsed = prompts.parse_segment_json(text, model=result.model)
        except prompts.ParseError as exc:
            if not context.get("repair_attempted"):
                self._request_repair(context, result, text, str(exc))
                return
            self._handle_parse_failure(context, result, str(exc))
            return
        parsed = recognition.apply_local_guard(context["segment"], parsed)
        self._complete_success(context, result, parsed)

    def _messages_for_retry(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        image_data: list[str] = []
        if context.get("image_mode") == "vision":
            for rel in context.get("image_paths", []):
                path = self.paths.resolve_safe(rel)
                if path and path.exists():
                    image_data.append(_data_url(path))
        return prompts.build_messages(
            context["pack"], image_data, text_only=(context.get("image_mode") != "vision")
        )

    def _request_repair(self, context: dict[str, Any], result: ApiResult, raw: str, error: str) -> None:
        key = self.secrets.get_key()
        if not key:
            self._handle_parse_failure(context, result, error)
            return
        usage_in, usage_out = extract_usage(result.data)
        prior = context.get("prior_tokens", (0, 0))
        context["prior_tokens"] = (prior[0] + usage_in, prior[1] + usage_out)
        context["original_latency"] = (context.get("original_latency", 0) or 0) + result.latency_ms
        repair_ctx = {
            "raw": raw,
            "prior_tokens": context["prior_tokens"],
            "original_latency": context["original_latency"],
            "image_count": context.get("image_count", 0),
            "upload_bytes": context.get("upload_bytes", 0),
            "image_paths": context.get("image_paths", []),
            "original_image_mode": context.get("image_mode", "text"),
        }
        self.db.audit("json_repair", {"segment_id": context["segment"]["id"], "error": error[:120]})
        self._send_request(
            context["job"], context["segment"], context.get("image_paths", []),
            int(context.get("upload_bytes", 0)), image_mode="text", repair_ctx=repair_ctx,
        )

    def _complete_success(self, context: dict[str, Any], result: ApiResult, parsed: prompts.SegmentResult) -> None:
        input_tokens, output_tokens = extract_usage(result.data)
        prior = context.get("prior_tokens", (0, 0))
        input_tokens += prior[0]
        output_tokens += prior[1]
        latency = result.latency_ms + int(context.get("original_latency", 0) or 0)
        parsed.input_tokens = input_tokens
        parsed.output_tokens = output_tokens
        parsed.latency_ms = latency
        parsed.model = result.model or context.get("model", "")
        if parsed.is_sensitive:
            parsed.raw_response = ""
            parsed.summary = ""
            parsed.evidence = []
            parsed.topic = ""
            parsed.distractions = []
        if parsed.activity_type=="study" and not parsed.is_sensitive:
            from .learning import focus
            parsed.focus_score, reason = focus(context["segment"], parsed.focus_score)
            parsed.evidence = [reason, *parsed.evidence]
        data = dataclasses.asdict(parsed)
        usage = {
            "model": parsed.model, "input_tokens": input_tokens, "output_tokens": output_tokens,
            "latency_ms": latency, "http_status": result.status_code,
            "estimated_cost_micros": _estimate_cost_micros(
                input_tokens, output_tokens,
                float(self.db.setting("analysis.price_input_per_m", 0.0)),
                float(self.db.setting("analysis.price_output_per_m", 0.0)),
            ),
        }
        uploaded_mode = context.get("original_image_mode", context.get("image_mode"))
        keyframes = json.dumps(context.get("image_paths", []), ensure_ascii=False) if uploaded_mode == "vision" else "[]"
        try:
            self.db.complete_segment(
                context["segment"]["id"], context["job"]["id"], data, usage,
                context.get("image_count", 0), context.get("upload_bytes", 0),
                keyframes,
                {
                    "segment_id": context["segment"]["id"],
                    "frames": context.get("image_count", 0),
                    "bytes": context.get("upload_bytes", 0),
                    "model": parsed.model,
                    "mode": context.get("image_mode", "text"),
                },
            )
            if parsed.subject_raw and parsed.subject_raw != "unknown":
                self.db.set_segment_subject(context["segment"]["id"], parsed.subject_raw)
            self.db.set_setting("ai.fail_streak", 0)
            self.db.set_setting("ai.circuit_until", 0)
            self.db.set_setting("ai.last_error", "")
            self.db.set_setting("ai.last_success_at", now_ms())
        except Exception:
            log.exception("Could not persist analysis result")
            self.banner.emit("分析结果保存失败，已保留原始响应。", "error")
            return
        self.segment_analyzed.emit(self.db.segment(context["segment"]["id"]) or {})
        log.info(
            "Analysis success segment=%s status=%s tokens=%s+%s latency=%sms",
            context["segment"]["id"], parsed.status, input_tokens, output_tokens, latency,
        )
        self._decrease_and_wake()

    def _handle_parse_failure(self, context: dict[str, Any], result: ApiResult, error: str) -> None:
        input_tokens, output_tokens = extract_usage(result.data)
        prior = context.get("prior_tokens", (0, 0))
        self.db.fail_segment(context["segment"]["id"], "invalid_json", error, invalid_json=True)
        try:
            self.db.update_segment(context["segment"]["id"], raw_response=(result.raw or "")[:262144])
        except Exception:
            pass
        self.db.fail_job(context["job"]["id"], "invalid_json:" + error, False, 0, dead=True)
        self.db.record_usage_error({
            "model": result.model, "request_kind": "segment",
            "segment_id": context["segment"]["id"], "image_count": context.get("image_count", 0),
            "input_tokens": input_tokens + prior[0], "output_tokens": output_tokens + prior[1],
            "latency_ms": result.latency_ms, "http_status": result.status_code, "status": "error",
        })
        self._record_failure_circuit("invalid_json")
        self.banner.emit("AI 返回格式异常，已保留原始片段，可手动重试。", "warn")
        self._decrease_and_wake()

    def _handle_api_failure(self, context: dict[str, Any], result: ApiResult) -> None:
        job = context["job"]
        seg = context["segment"]
        attempts = int(job.get("attempts") or 1)
        max_attempts = int(job.get("max_attempts") or 4)
        message = result.error_message or message_for(result.error_code)
        input_est = int(context.get("input_est", 0))
        self.db.record_usage_error({
            "model": context.get("model", ""), "request_kind": context.get("kind", "segment"),
            "segment_id": seg["id"], "image_count": context.get("image_count", 0),
            "input_tokens": input_est, "output_tokens": 0,
            "latency_ms": result.latency_ms, "http_status": result.status_code,
            "status": "timeout" if result.error_code == "timeout" else (
                "rate_limited" if result.error_code == "rate_limited" else "error"
            ),
        })
        self.db.set_setting("ai.last_error", f"{result.error_code}:{message}"[:300])
        log.warning("DeepSeek error segment=%s code=%s status=%s", seg.get("id"), result.error_code, result.status_code)

        if result.error_code in {"key_invalid", "balance", "permission", "model_not_found"}:
            self.db.fail_job(job["id"], result.error_code, False, 0, dead=True)
            self.db.fail_segment(seg["id"], result.error_code, message)
            self.db.set_setting("ai.circuit_until", now_ms() + 3600_000)
            self.db.audit("ai_blocked", {"code": result.error_code})
            self.banner.emit(message, "error")
            self.state_changed.emit(self._state())
            self._decrease_and_wake()
            return

        if result.retryable and attempts < max_attempts:
            backoff = _backoff_ms(attempts, result.retry_after_sec)
            self.db.fail_job(job["id"], f"{result.error_code}:{message}", True, now_ms() + backoff)
            self.db.update_segment(
                seg["id"], status="queued", error_code=result.error_code,
                error_message=message[:500], attempt_count=attempts,
            )
            self._record_failure_circuit(result.error_code)
            self.log_event.emit(f"{message}（{backoff // 1000}s 后重试）")
            self._decrease_and_wake(delay=min(5000, backoff))
            return

        self.db.fail_job(job["id"], result.error_code, False, 0, dead=True)
        self.db.fail_segment(seg["id"], result.error_code, message)
        self._record_failure_circuit(result.error_code)
        self.banner.emit(message, "error")
        self._decrease_and_wake()

    def _record_failure_circuit(self, code: str) -> None:
        streak = int(self.db.setting("ai.fail_streak", 0)) + 1
        self.db.set_setting("ai.fail_streak", streak)
        if streak >= 4:
            self.db.set_setting("ai.circuit_until", now_ms() + 15 * 60_000)
            self.db.audit("circuit_open", {"streak": streak, "code": code})
            self.banner.emit("连续分析失败，AI 已暂停 15 分钟；本地采集不受影响。", "warn")
        self.state_changed.emit(self._state())

    def _decrease_and_wake(self, delay: int = 250) -> None:
        self.state_changed.emit(self._state())
        QTimer.singleShot(max(120, delay), self.wake)

    # ------------------------------------------------------------------ controls
    def set_ai_enabled(self, enabled: bool) -> None:
        self.db.set_setting("analysis.ai_enabled", bool(enabled))
        self.db.audit("ai_enabled" if enabled else "ai_disabled", {})
        if enabled:
            self.clear_block()
        self.state_changed.emit(self._state())
        self.wake()

    def clear_block(self) -> None:
        self.db.set_setting("ai.circuit_until", 0)
        self.db.set_setting("ai.fail_streak", 0)
        self.db.set_setting("ai.last_error", "")
        self.db.audit("ai_unblocked", {})
        self.wake()

    def retry_failed(self) -> int:
        count = self.db.retry_failed_jobs(20)
        self.clear_block()
        self.wake()
        return count

    def notify_settings_changed(self) -> None:
        self.wake()
        self.state_changed.emit(self._state())

    def shutdown(self) -> None:
        self.stop()


def _load_json_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    try:
        parsed = json.loads(value or "[]")
        return [str(v) for v in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


def _backoff_ms(attempt: int, retry_after_sec: int = 0) -> int:
    base_ms = [5000, 20000, 60000, 120000]
    idx = max(0, min(len(base_ms) - 1, attempt - 1))
    delay = base_ms[idx]
    if retry_after_sec:
        delay = max(delay, retry_after_sec * 1000)
    return min(delay, 180_000)


def _estimate_cost_micros(input_tokens: int, output_tokens: int, input_per_m: float, output_per_m: float) -> int:
    # Prices are entered in the user's currency per million tokens. We store
    # micro-units so the UI can show a local estimate without hard-coded prices.
    return int(round((input_tokens / 1_000_000.0) * input_per_m * 1_000_000
                     + (output_tokens / 1_000_000.0) * output_per_m * 1_000_000))
