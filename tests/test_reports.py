from __future__ import annotations

import json
from pathlib import Path

from studytrace.db import add_days, day_bounds, day_of, now_ms


def test_reports_build_export_markdown_and_pdf(db, paths, make_segment, qapp):
    from studytrace.services.reports import ReportService
    from studytrace.security import SecretStore

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    svc = ReportService(db, paths, SecretStore(paths.secrets))
    payload = svc.generate_daily(day, use_ai=False)
    assert payload["study_sec"] == 300
    assert payload["narrative"]
    assert payload["pending"] is False

    md = svc.export_markdown("daily", day)
    assert md.exists()
    assert "学迹日报" in md.read_text(encoding="utf-8")

    pdf = svc.export_pdf("daily", day)
    assert pdf.exists()
    assert pdf.stat().st_size > 500
    assert pdf.read_bytes().startswith(b"%PDF")
    svc.shutdown()


def test_local_recap_has_ten_simple_questions(db, paths, make_segment, qapp):
    from studytrace.services.reports import ReportService, local_recap_questions
    from studytrace.security import SecretStore

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    svc = ReportService(db, paths, SecretStore(paths.secrets))
    payload = svc.generate_recap(day, use_ai=False)
    assert payload["source"] == "local"
    assert len(payload["questions"]) == 10
    assert all(q["question"] and q["answer"] for q in payload["questions"])
    assert svc.latest_recap(day)["questions"][0]["question"]
    assert len(local_recap_questions(payload)) == 10
    svc.shutdown()


def test_week_aggregates_and_previous_week(db, paths, make_segment, qapp):
    from studytrace.services.reports import ReportService
    from studytrace.security import SecretStore

    day = day_of(now_ms())
    start = day_bounds(day)[0] + 8 * 3600_000
    make_segment(db, paths, start_ms=start)
    svc = ReportService(db, paths, SecretStore(paths.secrets))
    payload = svc.generate_weekly(day, use_ai=False)
    assert payload["totals"]["study_sec"] == 300
    assert payload["days"]
    assert payload["week_key"].startswith("20")
    assert payload["narrative"]
    svc.shutdown()
