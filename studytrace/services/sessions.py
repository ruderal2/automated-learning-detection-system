from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from typing import Any, Sequence

from PySide6.QtCore import QObject, Signal

from ..db import Database, add_days, day_bounds, day_of, now_ms
from ..paths import AppPaths

log = logging.getLogger(__name__)

MAX_GAP_MS = 10 * 60 * 1000
MAX_DISTRACTION_SEC = 10 * 60
MIN_STUDY_SEC = 60


def _segments_by_day(db: Database, day: str) -> list[dict[str, Any]]:
    return db.analyzed_segments_for_day(day)


def _group_segments(segments: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_end = 0
    distraction_accum = 0
    for seg in sorted(segments, key=lambda s: int(s["started_at"])):
        if seg.get("is_sensitive"):
            continue
        activity = seg.get("activity_type", "unknown")
        conf = float(seg.get("confidence") or 0)
        if activity == "study" and conf >= 0.55:
            if current and int(seg["started_at"]) - current_end > MAX_GAP_MS:
                groups.append(current)
                current = []
                distraction_accum = 0
            if current and distraction_accum >= MAX_DISTRACTION_SEC:
                groups.append(current)
                current = []
                distraction_accum = 0
            current.append(seg)
            current_end = int(seg["ended_at"])
        else:
            if not current:
                continue
            gap = int(seg["started_at"]) - current_end
            if gap > MAX_GAP_MS:
                groups.append(current)
                current = []
                distraction_accum = 0
                continue
            current.append(seg)
            current_end = int(seg["ended_at"])
            if activity in {"entertainment", "social", "other"}:
                distraction_accum += int(seg.get("foreground_sec") or 0)
            if distraction_accum >= MAX_DISTRACTION_SEC:
                groups.append(current)
                current = []
                distraction_accum = 0
    if current:
        groups.append(current)
    return groups


class SessionEngine(QObject):
    sessions_changed = Signal(str)

    def __init__(self, db: Database, paths: AppPaths, parent: QObject | None = None):
        super().__init__(parent)
        self.db = db
        self.paths = paths

    def rebuild_day(self, day: str) -> int:
        segments = _segments_by_day(self.db, day)
        groups = _group_segments(segments)
        built = []
        for group in groups:
            if not group:
                continue
            study = [s for s in group if s.get("activity_type") == "study" and float(s.get("confidence") or 0) >= 0.55]
            if sum(int(s.get("foreground_sec") or 0) for s in study) < MIN_STUDY_SEC:
                continue
            built.append(self._build_session(group))
        if not built:
            self._delete_sessions_for_day(day)
            self.rebuild_rollup(day)
            self.sessions_changed.emit(day)
            return 0

        # Preserve a user's title/summary when the same first segment still
        # anchors the rebuilt session.
        existing = {}
        for row in self.db.sessions_for_day(day):
            first = self.db.query_one(
                "SELECT segment_id FROM session_segments WHERE session_id=? ORDER BY ord LIMIT 1",
                (row["id"],),
            )
            if first:
                existing[first["segment_id"]] = row

        with self.db.tx() as c:
            c.execute("DELETE FROM study_sessions WHERE local_day=?", (day,))
            for sess in built:
                old = existing.get(sess["_first_segment"])
                if old:
                    # Keep a stable session id and any generated/user-edited
                    # narrative when new segments extend the same session.
                    sess["id"] = old["id"]
                    if old.get("summary"):
                        sess["summary"] = old["summary"]
                        sess["summary_model"] = old.get("summary_model") or ""
                    if old.get("user_edited"):
                        sess["title"] = old.get("title") or sess["title"]
                        sess["summary"] = old.get("summary") or sess["summary"]
                        sess["user_edited"] = 1
                sid = sess.pop("_first_segment")
                c.execute(
                    """INSERT INTO study_sessions(
                        id,local_day,started_at,ended_at,duration_sec,study_sec,focused_sec,
                        distraction_sec,unknown_sec,work_sec,subject_id,title,summary,summary_model,
                        focus_score,confidence,status,user_edited,is_dirty,created_at,updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        sess["id"], sess["local_day"], sess["started_at"], sess["ended_at"],
                        sess["duration_sec"], sess["study_sec"], sess["focused_sec"],
                        sess["distraction_sec"], sess["unknown_sec"], sess["work_sec"],
                        sess["subject_id"], sess["title"], sess["summary"], sess["summary_model"],
                        sess["focus_score"], sess["confidence"], sess["status"],
                        sess["user_edited"], 0, now_ms(), now_ms(),
                    ),
                )
                for ord_, seg in enumerate(sess["_segments"]):
                    c.execute(
                        "INSERT INTO session_segments(session_id,segment_id,ord) VALUES (?,?,?)",
                        (sess["id"], seg["id"], ord_),
                    )
        self.rebuild_rollup(day)
        self.sessions_changed.emit(day)
        log.info("Rebuilt %d sessions for %s", len(built), day)
        return len(built)

    def _delete_sessions_for_day(self, day: str) -> None:
        self.db.execute("DELETE FROM study_sessions WHERE local_day=?", (day,))

    def _build_session(self, group: list[dict[str, Any]]) -> dict[str, Any]:
        first = int(group[0]["started_at"])
        last = int(group[-1]["ended_at"])
        study = focused = distraction = unknown = work = 0
        subject_weights: dict[str, int] = {}
        topic_weights: dict[str, int] = {}
        focus_weighted = 0.0
        conf_weighted = 0.0
        total_weight = 0
        for seg in group:
            dur = max(0, int(seg.get("foreground_sec") or 0))
            if dur <= 0:
                continue
            total_weight += dur
            activity = seg.get("activity_type") or "unknown"
            conf = float(seg.get("confidence") or 0)
            if activity == "study" and conf >= 0.55 and not seg.get("is_sensitive"):
                study += dur
                focus_weighted += int(seg.get("focus_score") or 0) * dur
                conf_weighted += conf * dur
                if int(seg.get("focus_score") or 0) >= 70:
                    focused += dur
                name = (seg.get("subject_raw") or "未分类").strip() or "未分类"
                subject_weights[name] = subject_weights.get(name, 0) + dur
                topic = (seg.get("topic") or "").strip()
                if topic and topic != "unknown":
                    topic_weights[topic] = topic_weights.get(topic, 0) + dur
            elif activity == "work":
                work += dur
            elif activity in {"entertainment", "social", "other"}:
                distraction += dur
            else:
                unknown += dur
        subject = max(subject_weights.items(), key=lambda kv: kv[1])[0] if subject_weights else "未分类"
        topic = max(topic_weights.items(), key=lambda kv: kv[1])[0] if topic_weights else ""
        title = f"{subject} · {topic}" if topic else subject
        if title == "未分类":
            title = (group[0].get("window_title") or "未命名学习")[:60]
        focus = int(round(focus_weighted / study)) if study else 0
        confidence = round(conf_weighted / total_weight, 3) if total_weight else 0.0
        is_active = last >= now_ms() - 15 * 60_000
        return {
            "id": "sess-" + uuid.uuid4().hex[:16],
            "local_day": day_of(first),
            "started_at": first,
            "ended_at": last,
            "duration_sec": max(0, int((last - first) / 1000)),
            "study_sec": study,
            "focused_sec": focused,
            "distraction_sec": distraction,
            "unknown_sec": unknown,
            "work_sec": work,
            "subject_id": self.db.ensure_subject(subject),
            "title": title[:80],
            "summary": "",
            "summary_model": "",
            "focus_score": focus,
            "confidence": confidence,
            "status": "active" if is_active else "closed",
            "user_edited": 0,
            "_first_segment": group[0]["id"],
            "_segments": group,
        }

    def rebuild_rollup(self, day: str) -> None:
        try:
            view = self.db.day_view(day)
            self.db.execute(
                "INSERT INTO daily_rollups(local_day,study_sec,focused_sec,distraction_sec,unknown_sec,"
                "work_sec,sessions_count,avg_focus,data_version,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(local_day) DO UPDATE SET study_sec=excluded.study_sec,"
                "focused_sec=excluded.focused_sec,distraction_sec=excluded.distraction_sec,"
                "unknown_sec=excluded.unknown_sec,work_sec=excluded.work_sec,"
                "sessions_count=excluded.sessions_count,avg_focus=excluded.avg_focus,updated_at=excluded.updated_at",
                (
                    day, view["study_sec"], view["focused_sec"], view["distraction_sec"],
                    view["unknown_sec"], view["work_sec"], view["sessions_count"],
                    view["avg_focus"], 1, now_ms(),
                ),
            )
        except Exception:
            log.exception("Could not rebuild daily rollup for %s", day)

    def rebuild_recent(self, days: int = 2) -> None:
        today = day_of(now_ms())
        for i in range(days):
            self.rebuild_day(add_days(today, -i))
        self.close_stale(1)

    def close_stale(self, days: int = 2) -> int:
        cutoff = now_ms() - 15 * 60_000
        with self.db.tx() as c:
            n = c.execute(
                "UPDATE study_sessions SET status='closed', updated_at=? WHERE status='active' AND ended_at<?",
                (now_ms(), cutoff),
            ).rowcount
        return int(n)

    def update_session_text(self, session_id: str, title: str | None = None, summary: str | None = None) -> None:
        fields = []
        params: list[Any] = []
        if title is not None:
            fields.append("title=?")
            params.append(title.strip()[:80])
        if summary is not None:
            fields.append("summary=?")
            params.append(summary.strip()[:1000])
        if not fields:
            return
        fields.extend(["user_edited=1", "updated_at=?"])
        params.append(now_ms())
        params.append(session_id)
        self.db.execute(f"UPDATE study_sessions SET {', '.join(fields)} WHERE id=?", params)

    def set_session_summary(self, session_id: str, summary: str, model: str) -> None:
        self.db.execute(
            "UPDATE study_sessions SET summary=?, summary_model=?, updated_at=? WHERE id=?",
            (summary.strip()[:1200], model, now_ms(), session_id),
        )

    def active_session(self) -> dict[str, Any] | None:
        return self.db.query_one(
            "SELECT * FROM study_sessions WHERE status='active' AND ended_at>=? ORDER BY ended_at DESC LIMIT 1",
            (now_ms() - 15 * 60_000,),
        )

    def subject_summary(self, day: str) -> list[dict[str, Any]]:
        view = self.db.day_view(day)
        total = max(1, sum(sec for _name, sec in view["subjects"]))
        out = []
        palette = ["#146C5A", "#4D6BFE", "#B87A2A", "#6B5BD2", "#7A817C", "#339C84"]
        for i, (name, sec) in enumerate(view["subjects"]):
            out.append({
                "name": name,
                "sec": sec,
                "pct": sec / total,
                "color": palette[i % len(palette)],
            })
        return out
