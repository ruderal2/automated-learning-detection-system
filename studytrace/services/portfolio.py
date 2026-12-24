"""Local exchange of user-entered learning materials and aggregate statistics."""

import csv
from datetime import date
import io
import json
from pathlib import Path
from PySide6.QtCore import QSaveFile, QIODevice
from ..db import add_days

FORMAT = "StudyTrace.learning.v1"
LABELS = {"tasks": "任务", "goals": "目标", "study_notes": "笔记"}
COLUMNS = {
    "tasks": "day,title,minutes,done",
    "goals": "period,start_day,subject,minutes",
    "study_notes": "subject,topic,content,day",
}
KEYS = {
    "tasks": ("day", "title"),
    "goals": ("period", "start_day", "subject"),
    "study_notes": ("subject", "topic"),
}
LIMIT = 16 * 1024 * 1024


def _day(s):
    if (
        type(s) != str
        or len(s) != 10
        or date.fromisoformat(s).isoformat() != s
        or not "1900" <= s[:4] <= "2200"
    ):
        raise ValueError("日期无效")


def _text(v, limit, empty=False):
    if type(v) != str or len(v) > limit or "\x00" in v or (not empty and not v.strip()):
        raise ValueError("文本长度或格式错误")
    v.encode("utf-8")


def _validate(table, row):
    if type(row) != dict or set(row) != set(COLUMNS[table].split(",")):
        raise ValueError("记录字段无法识别")
    _day(row["start_day"] if table == "goals" else row["day"])
    if table != "tasks":
        _text(row["subject"], 80, table == "goals")
    if table == "study_notes":
        _text(row["topic"], 120)
        _text(row["content"], 400)
        return
    if table == "goals":
        if row["period"] not in ("day", "week") or (
            row["period"] == "week" and date.fromisoformat(row["start_day"]).weekday() != 0
        ):
            raise ValueError("目标周期无效")
        maximum = 1440 if row["period"] == "day" else 10080
    else:
        _text(row["title"], 100)
        if type(row["done"]) != int or row["done"] not in (0, 1):
            raise ValueError("任务状态无效")
        maximum = 720
    if type(row["minutes"]) != int or not 1 <= row["minutes"] <= maximum:
        raise ValueError("分钟数超出限制")


def bundle(db):
    return {
        "format": FORMAT,
        **{t: db.query(f"SELECT {cols} FROM {t} ORDER BY rowid") for t, cols in COLUMNS.items()},
    }


def encode(db):
    data = json.dumps(bundle(db), ensure_ascii=False, indent=2).encode("utf-8")
    decode(data)
    return data


def decode(data):
    if len(data) > LIMIT:
        raise ValueError("文件超过 16 MB")
    obj = json.loads(data.decode("utf-8-sig"))
    if type(obj) != dict or set(obj) != {"format", *COLUMNS} or obj.get("format") != FORMAT:
        raise ValueError("请选择学迹导出的学习资料 JSON")
    for t in COLUMNS:
        if type(obj[t]) != list or len(obj[t]) > 50000:
            raise ValueError("记录列表无效或超过五万条")
        for row in obj[t]:
            _validate(t, row)
    return obj


def read_file(path):
    with Path(path).open("rb") as f:
        return decode(f.read(LIMIT + 1))


def key(t, r):
    return tuple(r[k] for k in KEYS[t])


def pending(db, obj):
    current = bundle(db)
    inserts = {}
    for t in COLUMNS:
        existing = {key(t, r) for r in current[t]}
        inserts[t] = []
        for r in obj[t]:
            _validate(t, r)
            k = key(t, r)
            if k not in existing:
                inserts[t].append(r)
                existing.add(k)
    return inserts


def merge(db, obj):
    with db.tx() as conn:
        new = pending(db, obj)
        for t, rows in new.items():
            cols = COLUMNS[t].split(",")
            marks = ",".join("?" for _ in cols)
            conn.executemany(
                f"INSERT INTO {t} ({COLUMNS[t]}) VALUES ({marks})", [tuple(r[k] for k in cols) for r in rows]
            )
    return sum(len(rows) for rows in new.values())


def save(path, data):
    dest = QSaveFile(str(path))
    if not dest.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(dest.errorString())
    if dest.write(data) != len(data):
        dest.cancelWriting()
        raise OSError("写入未完成，原文件已保留")
    if not dest.commit():
        raise OSError(dest.errorString())


def monthly(db, end):
    start = add_days(end, -29)
    days = {
        add_days(start, i): dict(
            study=0, deep=0, interruptions=0, planned=0, done=0, manual=0, attempts=0, hits=0
        )
        for i in range(30)
    }
    queries = [
        """SELECT local_day day,
           SUM(CASE WHEN activity_type='study' THEN foreground_sec ELSE 0 END) study,
           SUM(CASE WHEN activity_type='study' AND focus_score>=70 THEN foreground_sec ELSE 0 END) deep,
           SUM(CASE WHEN activity_type IN ('social','entertainment','other') THEN foreground_sec ELSE 0 END) interruptions
           FROM analysis_segments WHERE local_day BETWEEN ? AND ? AND status IN ('success','inherited')
           AND is_sensitive=0 AND confidence>=0.55 GROUP BY local_day""",
        "SELECT day,COUNT(*) planned,SUM(done) done FROM tasks WHERE day BETWEEN ? AND ? GROUP BY day",
        "SELECT day,SUM(elapsed) manual FROM focus_runs WHERE day BETWEEN ? AND ? AND kind='focus' AND status='done' GROUP BY day",
        "SELECT day,COUNT(*) attempts,SUM(correct) hits FROM practice WHERE day BETWEEN ? AND ? GROUP BY day",
    ]
    for query in queries:
        for row in db.query(query, (start, end)):
            day = row.pop("day")
            if day in days:
                days[day].update(row)
    return days


def csv_bytes(days):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "日期",
            "学习秒数",
            "深度专注秒数",
            "打断秒数",
            "任务数",
            "完成任务数",
            "独立计时秒数",
            "答题次数",
            "答对次数（含自评）",
        ]
    )
    for day, r in days.items():
        writer.writerow(
            [
                day,
                *[
                    r[k]
                    for k in (
                        "study",
                        "deep",
                        "interruptions",
                        "planned",
                        "done",
                        "manual",
                        "attempts",
                        "hits",
                    )
                ],
            ]
        )
    return output.getvalue().encode("utf-8-sig")
