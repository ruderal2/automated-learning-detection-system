"""Local search. Fixed SQL sources and bound literal input, no persistent search history."""

from ..utils import fmt_duration

SOURCES = {
    "会话": ("study_sessions", "local_day", "title,summary,id,study_sec", "status!='deleted'", "started_at"),
    "任务": ("tasks", "day", "title,id,minutes,done", "1", "id"),
    "笔记": ("study_notes", "day", "topic,subject,content", "1", "rowid"),
    "手记": ("journal", "day", "wins,questions,next_step", "1", "day"),
}
FIELDS = {
    "会话": ("title", "summary"),
    "任务": ("title",),
    "笔记": ("topic", "subject", "content"),
    "手记": ("wins", "questions", "next_step"),
}


def snippet(text, key):
    text = " ".join(text.split())
    pos = text.casefold().find(key.casefold()) if key else 0
    start = max(0, pos - 10)
    end = start + 40
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def result(kind, row, key):
    day = row["stamp"]
    if kind == "任务":
        title = snippet(row["title"], key)
        detail = ("已完成" if row["done"] else "待完成") + f" · 计划 {row['minutes']} 分钟"
        page, args = "plan", dict(task_day=day, task_id=row["id"])
    elif kind == "手记":
        title = snippet(" · ".join(row[k] for k in FIELDS[kind] if row[k]), key) if key else "查看当天手记"
        detail = "学习手记"
        page, args = "dashboard", dict(anchor_day=day, open_journal=True)
    elif kind == "笔记":
        title = snippet(row["subject"] + " · " + row["topic"], key)
        detail = snippet(row["content"], key)
        page, args = "review", dict(note_subject=row["subject"], note_topic=row["topic"])
    else:
        title = snippet(row["title"] or "未命名学习", key)
        detail = fmt_duration(row["study_sec"]) + "  " + snippet(row["summary"] or "", key)
        page, args = "session", dict(session_id=row["id"])
    return dict(kind=kind, day=day, title=title, detail=detail, page=page, args=args)


def find(db, text, category="全部"):
    key = text.strip()[:120]
    rows = []
    for kind, (table, date, projection, where, order) in SOURCES.items():
        if category not in ("全部", kind):
            continue
        cols = (date, *FIELDS[kind])
        match = " OR ".join(f"instr(lower({c}),lower(?))>0" for c in cols)
        limit = 12 if category == "全部" else 50
        sql = f"SELECT {date} stamp,{projection} FROM {table} WHERE {where}"
        params = ()
        if key:
            sql += " AND (" + match + ")"
            params = (key,) * len(cols)
        sql += f" ORDER BY {date} DESC, {order} DESC LIMIT ?"
        rows.extend(result(kind, r, key) for r in db.query(sql, (*params, limit)))
    return sorted(rows, key=lambda r: r["day"], reverse=True)
