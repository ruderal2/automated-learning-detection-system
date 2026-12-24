"""Local week comparison using the same weekdays for both periods."""

import csv
import io

from ..db import add_days, week_start
from ..utils import fmt_duration
from .portfolio import monthly


def compare_weeks(db, anchor, today):
    start = min(week_start(anchor), week_start(today))
    end = min(add_days(start, 6), today)
    days = monthly(db, end)
    result = []
    for offset in (0, -7):
        a, b = add_days(start, offset), add_days(end, offset)
        span = [r for d, r in days.items() if a <= d <= b]
        row = {k: sum(r[k] for r in span) for k in span[0]}
        row.update(
            start=a,
            end=b,
            days=len(span),
            journal=db.scalar("SELECT COUNT(*) FROM journal WHERE day BETWEEN ? AND ?", (a, b)),
        )
        result.append(row)
    return result


def ratio(row, key, total):
    return f"{row[key]}/{row[total]}" if row[total] else "—"


def columns(row):
    return (
        fmt_duration(row["study"]),
        fmt_duration(row["deep"]),
        fmt_duration(row["manual"]),
        ratio(row, "done", "planned"),
        ratio(row, "hits", "attempts"),
        f"{row['journal']} 天",
    )


def export_comparison(pair):
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(
        [
            "开始日期",
            "结束日期",
            "学习秒数",
            "深度专注秒数",
            "手动专注秒数",
            "任务数",
            "完成任务数",
            "练习次数",
            "答对次数（含自评）",
            "手记天数",
        ]
    )
    for row in pair:
        writer.writerow(
            [
                row[k]
                for k in (
                    "start",
                    "end",
                    "study",
                    "deep",
                    "manual",
                    "planned",
                    "done",
                    "attempts",
                    "hits",
                    "journal",
                )
            ]
        )
    return text.getvalue().encode("utf-8-sig")
