from __future__ import annotations

import datetime as dt
import html
import json
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter

from ..db import Database, add_days, day_bounds, day_of, now_ms, week_key, week_start
from ..paths import AppPaths
from ..security import SecretStore
from . import prompts
from .deepseek import DeepSeekClient, content_text

log = logging.getLogger(__name__)


def fmt_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} 秒"
    minutes = seconds // 60
    h, m = divmod(minutes, 60)
    if h:
        return f"{h} 小时 {m:02d} 分"
    return f"{m} 分钟"


def fmt_hm(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, m = divmod(seconds // 60, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


def local_daily_narrative(day: str, payload: dict[str, Any]) -> str:
    study = int(payload.get("study_sec", 0))
    if study <= 0:
        return "今天还没有完成分析的记录。开始学习后，关键帧会在本地聚合，并由你选择的分析模式处理。"
    focus = payload.get("avg_focus", 0)
    sessions = payload.get("sessions", [])
    top = sessions[0] if sessions else None
    subjects = payload.get("subjects", [])
    subject_text = "、".join(name for name, _sec in subjects[:2]) if subjects else "尚未归类的主题"
    parts = [
        f"今天累计学习 {fmt_duration(study)}，加权专注度 {focus}。",
        f"主要投入在 {subject_text}。",
    ]
    if top:
        parts.append(f"最长的一段是《{top.get('title') or '未命名学习'}》，{fmt_duration(int(top.get('study_sec') or 0))}。")
    distraction = int(payload.get("distraction_sec", 0))
    if distraction:
        parts.append(f"另有 {fmt_duration(distraction)} 的娱乐/社交记录，可作为下一次调整的线索。")
    return "".join(parts)


def local_weekly_insights(payload: dict[str, Any]) -> str:
    totals = payload.get("totals", {})
    study = int(totals.get("study_sec", 0))
    days = payload.get("days", [])
    active_days = [d for d in days if int(d.get("study_sec", 0)) >= 600]
    best = max(days, key=lambda d: int(d.get("study_sec", 0))) if days else None
    distract = int(totals.get("distraction_sec", 0))
    if study <= 0:
        return "1. 本周还没有分析记录，暂无足够数据形成洞察。\n2. 先完成一次 5 分钟片段分析。\n3. 建议在设置中确认分析模式与 API Key。"
    lines = [f"1. 本周学习 {fmt_duration(study)}，分布在 {len(active_days)} 天。"]
    if best:
        lines.append(
            f"2. {dt.date.fromisoformat(best['day']).strftime('%m月%d日')} 是投入最高的一天，"
            f"学习 {fmt_duration(int(best.get('study_sec', 0)))}；可能与当天连续的整块时间有关。"
        )
    else:
        lines.append("2. 本周尚未形成稳定的学习日。")
    if distract > 0:
        lines.append(
            f"3. 娱乐/社交共 {fmt_duration(distract)}；可以把手机移出视线 15 分钟，观察下一段学习是否更连续。"
        )
    else:
        lines.append("3. 本周没有明显的娱乐/社交记录；保持一次只开一个学习窗口，减少切换成本。")
    return "\n".join(lines[:3])


def _safe_json_list(value: Any) -> list[str]:
    try:
        data = json.loads(value or "[]")
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()]
    except Exception:
        pass
    return []


def _clip(text: Any, limit: int) -> str:
    value = " ".join(str(text or "").split())
    return value[:limit]


def _focus_hour_text(by_hour: list[Any]) -> str:
    try:
        values = [int(x or 0) for x in by_hour]
        if not values or max(values) <= 0:
            return ""
        hour = values.index(max(values))
        return f"{hour:02d}:00–{hour + 1:02d}:00"
    except Exception:
        return ""


def local_recap_questions(payload: dict[str, Any], limit: int = 10) -> list[dict[str, str]]:
    """Build simple, factual flashcards from local screen-derived summaries."""
    questions: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(question: str, answer: str) -> None:
        q = _clip(question, 160)
        a = _clip(answer, 400)
        if not q or not a or q in seen or len(questions) >= limit:
            return
        seen.add(q)
        questions.append({"question": q, "answer": a})

    for seg in payload.get("segments", []):
        topic = _clip(seg.get("topic"), 80)
        subject = _clip(seg.get("subject"), 40)
        summary = _clip(seg.get("summary"), 240)
        evidence = [str(x) for x in seg.get("evidence", []) if str(x).strip()]
        label = topic or subject or "这段记录"
        if summary:
            add(f"「{label}」这一段主要讲了什么？", summary)
        if evidence:
            add(f"在「{label}」里，你看到了哪些具体线索？", "；".join(evidence[:3]))
        if topic and subject:
            add(f"「{topic}」属于哪个学科？", subject)
        if len(questions) >= limit:
            break

    stats = [
        (
            "今天累计学习了多长时间？",
            fmt_duration(int(payload.get("study_sec", 0))),
            int(payload.get("study_sec", 0)) > 0,
        ),
        (
            "今天在屏幕前一共记录了多久？",
            fmt_duration(int(payload.get("screen_sec", 0))),
            int(payload.get("screen_sec", 0)) > 0,
        ),
        (
            "今天有几个学习会话？",
            f"{int(payload.get('sessions_count', 0))} 个",
            int(payload.get("sessions_count", 0)) > 0,
        ),
    ]
    subjects = payload.get("subjects") or []
    if subjects:
        stats.append((
            "今天投入最多的学科是什么？",
            f"{subjects[0][0]}（{fmt_duration(int(subjects[0][1]))}）",
            True,
        ))
    sessions = payload.get("sessions") or []
    if sessions:
        top = max(sessions, key=lambda s: int(s.get("study_sec") or 0))
        stats.append((
            "今天最长的一段学习主题是什么？",
            f"{top.get('title') or '未命名学习'}（{fmt_duration(int(top.get('study_sec') or 0))}）",
            True,
        ))
    if int(payload.get("distraction_sec", 0)) > 0:
        stats.append((
            "今天娱乐/社交大约占多久？",
            fmt_duration(int(payload.get("distraction_sec", 0))),
            True,
        ))
    if int(payload.get("unknown_sec", 0)) > 0:
        stats.append((
            "今天还有多少屏幕时间待确认？",
            fmt_duration(int(payload.get("unknown_sec", 0))),
            True,
        ))
    stats.append((
        "今天一共分析了多少段屏幕记录？",
        f"{int(payload.get('segments_count', 0))} 段",
        int(payload.get("segments_count", 0)) > 0,
    ))
    for question, answer, enabled in stats:
        if enabled:
            add(question, answer)

    if len(questions) < limit:
        topics = []
        for seg in payload.get("segments", []):
            topic = _clip(seg.get("topic"), 60)
            if topic and topic not in topics:
                topics.append(topic)
        for topic in topics:
            add(f"今天记录过的主题「{topic}」是什么？", topic)
            if len(questions) >= limit:
                break
    if len(questions) < limit and payload.get("segments"):
        first = payload["segments"][0]
        last = payload["segments"][-1]
        generics = [
            ("今天第一次记录到的主题是什么？", _clip(first.get("topic") or first.get("subject"), 120)),
            ("今天最后一次记录到的主题是什么？", _clip(last.get("topic") or last.get("subject"), 120)),
            ("今天有没有娱乐/社交记录？", "有" if int(payload.get("distraction_sec", 0)) > 0 else "没有"),
            ("今天最专注的时段是几点？", _focus_hour_text(payload.get("by_hour") or [])),
            ("今天主要出现了哪些学科？", "、".join(str(x[0]) for x in (payload.get("subjects") or [])[:4]) or "暂无学科归类"),
            ("今天的学习记录主要集中在哪个主题？", _clip((payload.get("subjects") or [["暂无"]])[0][0], 80)),
        ]
        for question, answer in generics:
            if answer and answer != "暂无":
                add(question, answer)
    return questions[:limit]


class ReportService(QObject):
    narrative_ready = Signal(str, str, str)  # kind, period_key, narrative
    recap_ready = Signal(str, str)  # day, recap payload json
    session_summary_ready = Signal(str, str)  # session_id, summary
    error = Signal(str)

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
        self.client.finished.connect(self._on_finished)
        self._pending: dict[str, dict[str, Any]] = {}
        self._recap_pending: set[str] = set()

    # ------------------------------------------------------------------ payloads
    def daily_payload(self, day: str) -> dict[str, Any]:
        view = self.db.day_view(day)
        sessions = view["sessions"][:6]
        payload = {
            "kind": "daily",
            "day": day,
            "generated_at": now_ms(),
            "screen_sec": view["screen_sec"],
            "study_sec": view["study_sec"],
            "focused_sec": view["focused_sec"],
            "distraction_sec": view["distraction_sec"],
            "unknown_sec": view["unknown_sec"],
            "work_sec": view["work_sec"],
            "sessions_count": view["sessions_count"],
            "avg_focus": view["avg_focus"],
            "by_hour": view["by_hour"],
            "subjects": view["subjects"],
            "sessions": [
                {
                    "id": s["id"], "title": s["title"], "study_sec": s["study_sec"],
                    "focus": s["focus_score"], "started_at": s["started_at"],
                    "ended_at": s["ended_at"], "summary": s["summary"],
                }
                for s in sessions
            ],
        }
        report = self.db.latest_report("daily", day)
        payload["narrative"] = report["narrative"] if report else ""
        payload["narrative_model"] = report["model"] if report else ""
        payload["narrative_at"] = report["generated_at"] if report else 0
        return payload

    def recap_payload(self, day: str) -> dict[str, Any]:
        """Text-only recap source. Raw frames never leave the machine."""
        view = self.db.day_view(day)
        segments: list[dict[str, Any]] = []
        for seg in self.db.analyzed_segments_for_day(day):
            if seg.get("status") not in {"success", "inherited"}:
                continue
            activity = str(seg.get("activity_type") or "unknown")
            confidence = float(seg.get("confidence") or 0)
            if activity == "unknown" or confidence < 0.55 or bool(seg.get("is_sensitive")):
                continue
            topic = _clip(seg.get("topic") or seg.get("subject_raw") or "", 100)
            summary = _clip(seg.get("summary") or "", 280)
            evidence = _safe_json_list(seg.get("evidence_json"))
            subject = _clip(seg.get("subject_raw") or "", 60)
            if not (topic or summary or evidence):
                continue
            started = dt.datetime.fromtimestamp(int(seg.get("started_at") or 0) / 1000).astimezone()
            segments.append({
                "time": started.strftime("%H:%M"),
                "activity": activity,
                "subject": subject,
                "topic": topic,
                "summary": summary,
                "evidence": evidence[:3],
                "minutes": max(1, int(seg.get("foreground_sec") or 0) // 60),
            })
        segments = segments[:24]
        return {
            "kind": "recap",
            "day": day,
            "generated_at": now_ms(),
            "screen_sec": view["screen_sec"],
            "study_sec": view["study_sec"],
            "focused_sec": view["focused_sec"],
            "distraction_sec": view["distraction_sec"],
            "unknown_sec": view["unknown_sec"],
            "sessions_count": view["sessions_count"],
            "avg_focus": view["avg_focus"],
            "by_hour": view["by_hour"],
            "subjects": view["subjects"],
            "sessions": [
                {"id": s["id"], "title": s.get("title") or "", "study_sec": int(s.get("study_sec") or 0)}
                for s in view["sessions"][:8]
            ],
            "segments_count": len(segments),
            "segments": segments,
        }

    def latest_recap(self, day: str) -> dict[str, Any] | None:
        report = self.db.latest_recap(day)
        if not report:
            return None
        try:
            payload = json.loads(report.get("payload_json") or "{}")
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        questions = payload.get("questions")
        if not isinstance(questions, list) or not questions:
            return None
        return payload

    def generate_recap(self, day: str, use_ai: bool = True) -> dict[str, Any]:
        payload = self.recap_payload(day)
        questions = local_recap_questions(payload)
        payload["questions"] = questions
        payload["source"] = "local"
        payload["pending"] = False
        if questions:
            self._save_recap(day, payload, "local")
        if use_ai and questions and self._ai_available() and day not in self._recap_pending:
            payload["pending"] = True
            self._request_recap(day, payload)
        return payload

    def _save_recap(self, day: str, payload: dict[str, Any], model: str) -> None:
        self.db.save_recap(day, json.dumps(payload, ensure_ascii=False), model)

    def _request_recap(self, day: str, payload: dict[str, Any]) -> None:
        key = self.secrets.get_key()
        if not key:
            return
        ai_payload = {k: v for k, v in payload.items()
                      if k not in {"questions", "pending", "source"}}
        context = {"kind": "recap", "period_key": day, "payload": payload}
        req_id = self.client.chat(
            base_url=str(self.db.setting("analysis.base_url", "https://api.deepseek.com")),
            key=key,
            model=str(self.db.setting("analysis.model_text", "deepseek-chat")),
            messages=prompts.build_recap_messages(ai_payload),
            max_tokens=1000,
            temperature=0.4,
            json_mode=True,
            timeout_sec=40,
            kind="recap",
            context=context,
        )
        self._pending[req_id] = context
        self._recap_pending.add(day)

    def _finish_recap(self, context: dict[str, Any], result) -> None:
        day = context["period_key"]
        self._recap_pending.discard(day)
        payload = context["payload"]
        try:
            questions = prompts.parse_recap_json(content_text(result.data))
        except prompts.ParseError as exc:
            self.error.emit(f"每日回顾生成失败：{exc}")
            return
        local = local_recap_questions(payload)
        merged: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in questions + local:
            q = _clip(item.get("question"), 160)
            if not q or q in seen:
                continue
            seen.add(q)
            merged.append({"question": q, "answer": _clip(item.get("answer"), 400)})
            if len(merged) >= 10:
                break
        payload["questions"] = merged
        payload["source"] = "ai"
        payload["pending"] = False
        payload["model"] = result.model
        payload["generated_at"] = now_ms()
        self._save_recap(day, payload, result.model)
        self.db.audit("report_recap", {"day": day, "model": result.model, "questions": len(merged)})
        self.recap_ready.emit(day, json.dumps(payload, ensure_ascii=False))

    def weekly_payload(self, anchor_day: str) -> dict[str, Any]:
        view = self.db.week_view(anchor_day)
        from .comparison import compare_weeks
        pair = compare_weeks(self.db, anchor_day, day_of(now_ms()))
        view["prev_study_sec"] = pair[1]["study"]
        view["comparison"] = pair
        report = self.db.latest_report("weekly", view["week_key"])
        payload = {
            "kind": "weekly",
            "week_key": view["week_key"],
            "week_start": view["week_start"],
            "week_end": add_days(view["week_start"], 6),
            "generated_at": now_ms(),
            **view,
            "narrative": report["narrative"] if report else "",
            "narrative_model": report["model"] if report else "",
            "narrative_at": report["generated_at"] if report else 0,
        }
        return payload

    # ------------------------------------------------------------------ generation
    def generate_daily(self, day: str, use_ai: bool = True) -> dict[str, Any]:
        payload = self.daily_payload(day)
        narrative = local_daily_narrative(day, payload)
        self.db.save_report(
            "daily", day, day_bounds(day)[0], day_bounds(day)[1],
            json.dumps(payload, ensure_ascii=False), narrative, "local",
        )
        payload["narrative"] = narrative
        payload["narrative_model"] = "local"
        payload["pending"] = False
        if use_ai and self._ai_available():
            self._request_narrative("daily", day, payload, prompts.build_summary_messages(
                {"day": day, "study_sec": payload["study_sec"], "sessions": payload["sessions"][:5],
                 "subjects": payload["subjects"][:3], "distraction_sec": payload["distraction_sec"],
                 "avg_focus": payload["avg_focus"]}
            ), max_tokens=420)
            payload["pending"] = True
        return payload

    def generate_weekly(self, anchor_day: str, use_ai: bool = True) -> dict[str, Any]:
        payload = self.weekly_payload(anchor_day)
        narrative = local_weekly_insights(payload)
        self.db.save_report(
            "weekly", payload["week_key"], day_bounds(payload["week_start"])[0],
            day_bounds(add_days(payload["week_start"], 7))[0],
            json.dumps(payload, ensure_ascii=False), narrative, "local",
        )
        payload["narrative"] = narrative
        payload["narrative_model"] = "local"
        payload["pending"] = False
        if use_ai and self._ai_available():
            ai_payload = {
                "week": payload["week_key"],
                "days": payload["days"],
                "totals": payload["totals"],
                "subjects": payload["subjects"][:5],
                "sessions": [
                    {"title": s["title"], "study_sec": s["study_sec"], "focus": s["focus_score"]}
                    for s in payload["sessions"][:5]
                ],
                "interruptions": payload["interruption_apps"],
                "prev_study_sec": payload["prev_study_sec"],
                "comparison_days": payload["comparison"][0]["days"],
            }
            self._request_narrative("weekly", payload["week_key"], payload,
                                    prompts.build_weekly_messages(ai_payload), max_tokens=520)
            payload["pending"] = True
        return payload

    def generate_session_summary(self, session_id: str) -> bool:
        session = self.db.session(session_id)
        if not session:
            return False
        if not self._ai_available():
            return False
        segments = self.db.session_segments(session_id)
        payload = {
            "session": {
                "title": session.get("title"),
                "duration_min": int(session.get("study_sec") or 0) // 60,
                "focus": session.get("focus_score"),
                "segments": [
                    {
                        "topic": s.get("topic") or s.get("subject_raw"),
                        "focus": s.get("focus_score"),
                        "minutes": int(s.get("foreground_sec") or 0) // 60,
                    }
                    for s in segments
                ],
                "distractions": [
                    s.get("distractions_json") for s in segments if s.get("distractions_json")
                ][:3],
            }
        }
        key = self.secrets.get_key()
        if not key:
            return False
        context = {"kind": "session", "session_id": session_id}
        req_id = self.client.chat(
            base_url=str(self.db.setting("analysis.base_url", "https://api.deepseek.com")),
            key=key,
            model=str(self.db.setting("analysis.model_text", "deepseek-chat")),
            messages=prompts.build_summary_messages(payload),
            max_tokens=320,
            temperature=0.3,
            json_mode=False,
            timeout_sec=35,
            kind="session",
            context=context,
        )
        self._pending[req_id] = context
        return True

    def _ai_available(self) -> bool:
        return (
            bool(self.secrets.get_key())
            and bool(self.db.setting("privacy.consent_upload", False))
            and str(self.db.setting("analysis.mode", "vision")) != "local"
            and bool(self.db.setting("analysis.generate_summaries", True))
            and not bool(self.db.setting("monitor.privacy_mask", False))
        )

    def _request_narrative(self, kind: str, period_key: str, payload: dict[str, Any],
                           messages: list[dict[str, Any]], max_tokens: int) -> None:
        key = self.secrets.get_key()
        if not key:
            return
        context = {"kind": kind, "period_key": period_key, "payload": payload}
        req_id = self.client.chat(
            base_url=str(self.db.setting("analysis.base_url", "https://api.deepseek.com")),
            key=key,
            model=str(self.db.setting("analysis.model_text", "deepseek-chat")),
            messages=messages,
            max_tokens=max_tokens,
            temperature=0.3,
            json_mode=False,
            timeout_sec=35,
            kind=kind,
            context=context,
        )
        self._pending[req_id] = context

    def _on_finished(self, req_id: str, result) -> None:
        context = self._pending.pop(req_id, None)
        if not context:
            return
        if not result.ok:
            if context.get("kind") == "recap":
                self._recap_pending.discard(context.get("period_key", ""))
            self.error.emit(result.error_message or "总结生成失败")
            return
        text = content_text(result.data).strip()
        if not text:
            if context.get("kind") == "recap":
                self._recap_pending.discard(context.get("period_key", ""))
            self.error.emit("总结为空")
            return
        kind = context["kind"]
        if kind == "recap":
            self._finish_recap(context, result)
            return
        if kind == "session":
            session_id = context["session_id"]
            self.db.execute(
                "UPDATE study_sessions SET summary=?, summary_model=?, updated_at=? WHERE id=?",
                (text[:1200], result.model, now_ms(), session_id),
            )
            self.db.audit("session_summary", {"session_id": session_id, "model": result.model})
            self.session_summary_ready.emit(session_id, text[:1200])
            return
        period_key = context["period_key"]
        payload = context["payload"]
        text = text[:1200]
        if kind == "daily":
            start, end = day_bounds(period_key)
        else:
            start = day_bounds(payload["week_start"])[0]
            end = day_bounds(add_days(payload["week_start"], 7))[0]
        self.db.save_report(
            kind, period_key, start, end,
            json.dumps(payload, ensure_ascii=False), text, result.model,
        )
        self.db.audit("report_ai", {"kind": kind, "period": period_key, "model": result.model})
        self.narrative_ready.emit(kind, period_key, text)

    # ------------------------------------------------------------------ export
    def export_markdown(self, kind: str, anchor_day: str, path: Path | None = None) -> Path:
        if kind == "daily":
            payload = self.daily_payload(anchor_day)
            title = f"学迹日报 · {anchor_day}"
            default = self.paths.exports / f"学迹日报-{anchor_day}.md"
            body = self._daily_markdown(payload)
        else:
            payload = self.weekly_payload(anchor_day)
            title = f"学迹周报 · {payload['week_key']}"
            default = self.paths.exports / f"学迹周报-{payload['week_key']}.md"
            body = self._weekly_markdown(payload)
        target = path or default
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")
        self.db.audit("export", {"kind": kind, "format": "md"})
        return target

    def export_pdf(self, kind: str, anchor_day: str, path: Path | None = None) -> Path:
        if kind == "daily":
            payload = self.daily_payload(anchor_day)
            default = self.paths.exports / f"学迹日报-{anchor_day}.pdf"
            title = f"学迹日报 · {anchor_day}"
            html_body = self._daily_html(payload)
        else:
            payload = self.weekly_payload(anchor_day)
            default = self.paths.exports / f"学迹周报-{payload['week_key']}.pdf"
            title = f"学迹周报 · {payload['week_key']}"
            html_body = self._weekly_html(payload)
        target = path or default
        target.parent.mkdir(parents=True, exist_ok=True)
        doc = QTextDocument()
        doc.setDefaultStyleSheet(
            "body{font-family:'Microsoft YaHei UI';color:#1C2421;font-size:10pt;line-height:1.6;}"
            "h1{font-size:20pt;font-weight:600;margin:0 0 4pt 0;}h2{font-size:13pt;margin:14pt 0 4pt 0;}"
            ".muted{color:#6D7670;font-size:9pt}.metric{font-size:16pt;font-weight:600;}"
            "table{border-collapse:collapse;width:100%;}td,th{padding:4pt 6pt;border-bottom:1px solid #E5E3DA;text-align:left;}"
            ".ai{background:#E9EDFF;padding:8pt;border-left:2px solid #4D6BFE;}"
        )
        doc.setHtml(f"<h1>{html.escape(title)}</h1>{html_body}")
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(target))
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        doc.print_(printer)
        self.db.audit("export", {"kind": kind, "format": "pdf"})
        return target

    def _daily_markdown(self, p: dict[str, Any]) -> str:
        rows = "\n".join(
            f"| {s.get('title', '')} | {fmt_duration(int(s.get('study_sec') or 0))} | {s.get('focus', 0)} |"
            for s in p.get("sessions", [])
        )
        return (
            f"- 学习时长：**{fmt_duration(p.get('study_sec', 0))}**\n"
            f"- 专注时长：{fmt_duration(p.get('focused_sec', 0))}\n"
            f"- 娱乐/社交：{fmt_duration(p.get('distraction_sec', 0))}\n"
            f"- 待确认：{fmt_duration(p.get('unknown_sec', 0))}\n\n"
            f"## AI 总结\n\n> {p.get('narrative') or '尚未生成'}\n\n"
            f"## 会话\n\n| 主题 | 学习时长 | 专注 |\n|---|---|---|\n{rows}\n"
        )

    def _weekly_markdown(self, p: dict[str, Any]) -> str:
        days = "\n".join(
            f"| {d['day']} | {fmt_duration(d['study_sec'])} | {fmt_duration(d['distraction_sec'])} |"
            for d in p.get("days", [])
        )
        return (
            f"- 本周学习：**{fmt_duration(p['totals'].get('study_sec', 0))}**\n"
            f"- 日均：{fmt_duration(p['totals'].get('study_sec', 0) // 7)}\n"
            f"- 专注：{fmt_duration(p['totals'].get('focused_sec', 0))}\n\n"
            f"## 洞察\n\n{(p.get('narrative') or '尚未生成')}\n\n"
            f"## 每日\n\n| 日期 | 学习 | 娱乐/社交 |\n|---|---|---|\n{days}\n"
        )

    def _daily_html(self, p: dict[str, Any]) -> str:
        rows = "".join(
            f"<tr><td>{html.escape(str(s.get('title', '')))}</td>"
            f"<td>{fmt_duration(int(s.get('study_sec') or 0))}</td><td>{s.get('focus', 0)}</td></tr>"
            for s in p.get("sessions", [])
        )
        return (
            f"<p class='muted'>{p['day']} · 学迹本地统计</p>"
            f"<p class='metric'>{fmt_duration(p.get('study_sec', 0))}</p><p class='muted'>学习时长</p>"
            f"<table><tr><td>专注</td><td>{fmt_duration(p.get('focused_sec', 0))}</td></tr>"
            f"<tr><td>娱乐/社交</td><td>{fmt_duration(p.get('distraction_sec', 0))}</td></tr>"
            f"<tr><td>待确认</td><td>{fmt_duration(p.get('unknown_sec', 0))}</td></tr></table>"
            f"<h2>总结</h2><div class='ai'>{html.escape(p.get('narrative') or '尚未生成')}</div>"
            f"<h2>会话</h2><table><tr><th>主题</th><th>学习时长</th><th>专注</th></tr>{rows}</table>"
        )

    def _weekly_html(self, p: dict[str, Any]) -> str:
        rows = "".join(
            f"<tr><td>{d['day']}</td><td>{fmt_duration(d['study_sec'])}</td>"
            f"<td>{fmt_duration(d['distraction_sec'])}</td></tr>" for d in p.get("days", [])
        )
        return (
            f"<p class='muted'>{p['week_start']} 至 {p['week_end']}</p>"
            f"<p class='metric'>{fmt_duration(p['totals'].get('study_sec', 0))}</p><p class='muted'>本周学习</p>"
            f"<h2>洞察</h2><div class='ai'>{html.escape(p.get('narrative') or '尚未生成')}</div>"
            f"<h2>每日</h2><table><tr><th>日期</th><th>学习</th><th>娱乐/社交</th></tr>{rows}</table>"
        )

    def shutdown(self) -> None:
        self.client.abort_all()
