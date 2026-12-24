from __future__ import annotations

import hashlib
import json
from . import learning
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from ..db import Database, day_of, now_ms
from ..paths import AppPaths
from . import images, privacy, recognition

log = logging.getLogger(__name__)


@dataclass
class SegmentStats:
    foreground_sec: int
    idle_sec: int
    window_switches: int
    app_name: str
    window_title: str
    process_name: str
    visual_signature: str


def compute_stats(samples: Sequence[dict], start_ms: int, end_ms: int, interval_sec: int) -> SegmentStats:
    span = max(0, int((end_ms - start_ms) / 1000))
    if not samples:
        return SegmentStats(0, span, 0, "", "", "", "")
    total = 0.0
    weighted_app: dict[str, float] = {}
    weighted_title: dict[str, float] = {}
    weighted_proc: dict[str, float] = {}
    switches = 0
    last_key = None
    for i, sample in enumerate(samples):
        interval_sec = sample.get("sample_sec") or interval_sec
        t = max(start_ms, int(sample["captured_at"]))
        if i + 1 < len(samples):
            next_t = min(end_ms, int(samples[i + 1]["captured_at"]))
        else:
            next_t = min(end_ms, t + interval_sec * 1000)
        gap = next_t - t
        if gap >= 0:
            dur = min(gap, interval_sec * 1000) / 1000.0
            total += dur
            weighted_app[sample.get("app_name") or ""] = weighted_app.get(sample.get("app_name") or "", 0) + dur
            weighted_title[sample.get("window_title") or ""] = weighted_title.get(sample.get("window_title") or "", 0) + dur
            weighted_proc[sample.get("process_name") or ""] = weighted_proc.get(sample.get("process_name") or "", 0) + dur
            window_key = (sample.get("process_name"), sample.get("window_title"))
            if last_key is not None and window_key != last_key:
                switches += 1
            last_key = window_key
    total = min(total, float(span))
    app = max(weighted_app.items(), key=lambda kv: kv[1])[0] if weighted_app else ""
    title = max(weighted_title.items(), key=lambda kv: kv[1])[0] if weighted_title else ""
    proc = max(weighted_proc.items(), key=lambda kv: kv[1])[0] if weighted_proc else ""
    sig = hashlib.sha1("|".join(sorted({str(s.get("phash") or "") for s in samples})).encode()).hexdigest()[:16]
    return SegmentStats(
        foreground_sec=int(round(total)),
        idle_sec=max(0, span - int(round(total))),
        window_switches=switches,
        app_name=app,
        window_title=title,
        process_name=proc,
        visual_signature=sig,
    )


def window_key(stats: SegmentStats) -> str:
    raw = f"{stats.process_name}|{stats.window_title[:120]}|{stats.visual_signature}".encode("utf-8", "replace")
    return hashlib.sha1(raw).hexdigest()[:20]


class SegmentBuilder(QObject):
    """Turns capture samples into five-minute analysis segments."""

    segment_created = Signal(dict)
    status_changed = Signal(str)

    def __init__(self, db: Database, paths: AppPaths, parent: QObject | None = None):
        super().__init__(parent)
        self.db = db
        self.paths = paths
        self._window_start_ms = now_ms()
        self._interval_sec = int(db.setting("analysis.interval_sec", 300))
        self._running = False
        self._timer = QTimer(self)
        self._timer.setInterval(10_000)
        self._timer.timeout.connect(self._tick)
        self._last_manual_ms = 0

    @property
    def current_window_start(self) -> int:
        return self._window_start_ms

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._window_start_ms = now_ms()
        self._timer.start()
        log.info("Segment builder started")

    def stop(self) -> None:
        self._running = False
        self._timer.stop()

    def reload_settings(self) -> None:
        self._interval_sec = max(120, int(self.db.setting("analysis.interval_sec", 300)))

    def reset_window(self) -> None:
        self._window_start_ms = now_ms()

    def _tick(self) -> None:
        if not self._running:
            return
        now = now_ms()
        interval = self._interval_sec * 1000
        if now - self._window_start_ms < interval:
            return
        # If the machine slept or monitoring was paused for a long time, do not
        # manufacture a study block spanning the gap.
        if now - self._window_start_ms > interval * 2.5:
            self._window_start_ms = now
            self.status_changed.emit("时间跳变，已重置片段窗口")
            return
        self.build_for_window(self._window_start_ms, min(self._window_start_ms + interval, now))
        self._window_start_ms += interval
        if now - self._window_start_ms > interval:
            self._window_start_ms = now

    def finalize_current(self, *, min_foreground_sec: int = 60) -> dict[str, Any] | None:
        now = now_ms()
        if now - self._window_start_ms < 30_000:
            self._window_start_ms = now
            return None
        seg = self.build_for_window(
            self._window_start_ms, now, min_foreground_sec=min_foreground_sec, final=True
        )
        self._window_start_ms = now
        return seg

    def build_for_window(
        self,
        start_ms: int,
        end_ms: int,
        *,
        min_foreground_sec: int = 60,
        manual: bool = False,
        final: bool = False,
    ) -> dict[str, Any] | None:
        if end_ms - start_ms < 20_000:
            return None
        samples = [s for s in self.db.samples_between(start_ms, end_ms) if s.get("capture_status") == "ok"]
        if not samples:
            return None
        interval = max(10, int(self.db.setting("monitor.interval_sec", 30)))
        stats = compute_stats(samples, start_ms, end_ms, interval)
        if stats.foreground_sec < min_foreground_sec:
            log.debug("Segment skipped: foreground %ss < %ss", stats.foreground_sec, min_foreground_sec)
            return None

        # Split at privacy boundaries and reliable activity changes. Short
        # fragments are kept local and never create extra vision requests.
        groups = []
        rules = self.db.setting("learning.rules", "")
        media = self.db.setting("analysis.local_media_recognition", True)
        for sample in samples:
            kind = (recognition.local_media_kind(sample) if media else "") or learning.offline_subject(sample,rules)
            key = (sample["local_day"], sample["is_private"], kind or sample.get("process_name"))
            if not groups or key != groups[-1][0]:
                groups.append((key, []))
            groups[-1][1].append(sample)
        result = None
        for idx, (_, chunk) in enumerate(groups):
            a = chunk[0]["captured_at"] if idx or day_of(start_ms)!=chunk[0]["local_day"] else start_ms
            b = groups[idx+1][1][0]["captured_at"] if idx+1<len(groups) else end_ms
            if b<=a:
                continue
            part = compute_stats(chunk,a,b,interval)
            if part.foreground_sec<=0:
                continue
            if idx:
                part.window_switches += 1
            result = self._save(chunk,part,a,b,manual,rules)
        return result

    def _save(self, samples, stats, start_ms, end_ms, manual, rules):
        seg_id = "seg-" + uuid.uuid4().hex[:16]
        mode = str(self.db.setting("analysis.mode", "vision"))
        upload_images = bool(self.db.setting("privacy.upload_keyframes", True))
        mask = bool(self.db.setting("monitor.privacy_mask", False))
        public_samples = [s for s in samples if not int(s.get("is_private") or 0)]
        if stats.foreground_sec < 60 or not public_samples or mode == "local" or mask or not bool(
            self.db.setting("privacy.consent_upload", False)
        ):
            local_only = True
        else:
            local_only = False
        max_frames = max(1, min(3, int(self.db.setting("analysis.max_frames", 2))))
        selected = images.select_keyframes(public_samples, max_frames) if mode == "vision" and upload_images and not local_only else []
        has_images = bool(selected) and not local_only
        effective_mode = "vision" if has_images else ("text" if not local_only else "local")
        wk = window_key(stats)

        inherited = False
        local_classified = False
        previous = self.db.previous_segment(start_ms)
        if (
            previous
            and effective_mode != "local"
            and previous.get("window_key") == wk
            and start_ms - int(previous.get("ended_at") or 0) <= self._interval_sec * 2000
            and (previous.get("status") in {"success", "inherited"})
            and not previous.get("is_sensitive")
            and previous.get("analysis_origin")!="manual"
            and previous.get("confidence",0)>=0.55
            and not manual
            and self.db.scalar("SELECT COUNT(*) FROM analysis_segments WHERE status='inherited' AND window_key=? AND started_at>=?",
                               (wk, start_ms-3*self._interval_sec*1000)) < 2
        ):
            inherited = True
            status = "inherited"
        else:
            status = "local_only" if local_only else "queued"

        seg = {
            "id": seg_id,
            "started_at": start_ms,
            "ended_at": end_ms,
            "local_day": day_of(start_ms),
            "app_name": stats.app_name,
            "window_title": privacy.sanitize_title(
                stats.window_title, bool(self.db.setting("privacy.redact_titles", True))
            ),
            "window_key": wk,
            "status": status,
            "foreground_sec": stats.foreground_sec,
            "idle_sec": stats.idle_sec,
            "window_switches": stats.window_switches,
            "prompt_version": str(self.db.setting("analysis.prompt_version", "segment-v1.6")),
        }
        frames = [
            (sample["id"], idx, role) for idx, (sample, role) in enumerate(selected)
        ]
        if bool(self.db.setting("analysis.local_media_recognition", True)):
            local_kind = recognition.local_media_kind(samples[0])
            if local_kind in {"entertainment", "social"}:
                local_classified = True
                # Strong local signals can still populate distraction statistics
                # without uploading anything. This is especially useful in
                # pure-local/privacy-mask mode.
                is_ent = local_kind == "entertainment"
                seg.update({
                    "status": "success",
                    "activity_type": local_kind,
                    "subject_raw": "娱乐" if is_ent else "社交",
                    "topic": "短视频/游戏/影视" if is_ent else "聊天/社交信息流",
                    "focus_score": 10 if is_ent else 18,
                    "engagement": "passive",
                    "confidence": 0.82,
                    "summary": (
                        "窗口/应用命中本地娱乐规则，画面以视频、游戏或影视内容为主。"
                        if is_ent else
                        "窗口/应用命中本地社交规则，当前是聊天或社交信息流。"
                    ),
                    "evidence_json": (
                        '["应用或窗口命中本地娱乐规则", "该片段未上传云端"]'
                        if is_ent else
                        '["应用或窗口命中本地社交规则", "该片段未上传云端"]'
                    ),
                    "distractions_json": "[]",
                    "is_sensitive": 0,
                    "suggested_subject": "娱乐" if is_ent else "社交",
                    "model": "local-rules",
                    "analysis_origin": "manual",
                    "raw_response": None,
                    "keyframe_paths_json": "[]",
                    "prompt_version": "local-rules-v1",
                })
                status = "success"
        if local_only and not local_classified and public_samples and not mask:
            subject = learning.offline_subject(samples[0], rules)
            if subject and not recognition.platform_console(seg):
                score, note = learning.focus(seg)
                title = subject + " · 本地学习"
                seg.update(status="success", activity_type="study", confidence=0.72, subject_raw=subject,
                           topic=title, suggested_subject=subject, focus_score=score, model="local-study",
                           analysis_origin="manual", summary=f"本地识别 · {subject}",
                           evidence_json=json.dumps(["标题或应用匹配学习规则",note],ensure_ascii=False))
                local_classified = True
                status = "success"
        if local_only and not local_classified:
            seg.update(status="success", activity_type="unknown", confidence=0.0, analysis_origin="manual",
                       summary="仅本地 · 可在时间线确认分类", model="local-unknown")
            status = "success"
        if local_classified:
            inherited = False
        if inherited and previous and not local_classified:
            seg.update({
                "activity_type": previous.get("activity_type", "unknown"),
                "subject_raw": previous.get("subject_raw", "unknown"),
                "topic": previous.get("topic", ""),
                "focus_score": previous.get("focus_score", 0),
                "engagement": previous.get("engagement", "unknown"),
                "confidence": float(previous["confidence"]),
                "summary": previous.get("summary", ""),
                "evidence_json": previous.get("evidence_json", "[]"),
                "distractions_json": previous.get("distractions_json", "[]"),
                "suggested_subject": previous.get("suggested_subject", ""),
                "model": previous.get("model", ""),
                "analysis_origin": "inherited",
                "raw_response": None,
                "keyframe_paths_json": "[]",
            })
        self.db.insert_segment(seg, frames)
        if status == "queued":
            self.db.create_job(
                "segment", seg_id, f"segment:{seg_id}", priority=1 if manual else 4, max_attempts=4
            )
        if inherited:
            self.db.update_segment(seg_id, status="inherited", analysis_origin="inherited")
        self.segment_created.emit(seg)
        log.info(
            "Segment %s mode=%s status=%s fg=%ss frames=%d",
            seg_id, effective_mode, status, stats.foreground_sec, len(frames),
        )
        return seg

    def manual_analyze(self) -> dict[str, Any] | None:
        now = now_ms()
        if now - self._last_manual_ms < 8000:
            return None
        start = max(self._window_start_ms, now - self._interval_sec * 1000)
        seg = self.build_for_window(start, now, min_foreground_sec=60, manual=True, final=True)
        self._last_manual_ms = now
        if seg:
            self._window_start_ms = now
        return seg

    def pending_count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM analysis_segments WHERE status='queued'", (), 0))
