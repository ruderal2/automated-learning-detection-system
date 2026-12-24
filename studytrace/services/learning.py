"""Local learning tools. All durations in seconds, timestamps in milliseconds."""

import datetime as dt
import json
import re
import uuid
from collections import defaultdict

from ..db import add_days, day_of, week_start

LABELS = dict(study="学习", work="工作", entertainment="娱乐", social="社交", other="其他", unknown="未知")


def focus(seg, base=None):
    duration = max(1, int(seg.get("foreground_sec", 0)))
    idle = int(seg.get("idle_sec", 0))
    active = round(25 * duration / (duration + idle))
    steady = max(0, 15 - round(3 * seg.get("window_switches", 0) * 300 / max(60, duration)))
    if base is None:
        return round(
            (active + steady) * 2.5
        ), f"本地估算 · 活跃 {active}/25，窗口稳定 {steady}/15，折算为百分制"
    model = round(0.6 * base)
    return model + active + steady, f"专注构成 · 模型 {model}/60，活跃 {active}/25，窗口稳定 {steady}/15"


def offline_subject(sample, rules):
    text = " ".join(
        sample.get(k) or "" for k in ("window_title", "process_name", "app_name", "url_host")
    ).lower()
    for rule in re.split("[，,；;]", rules):
        term, _, subject = rule.partition("=")
        if term.strip() and term.strip().lower() in text:
            return (subject.strip() or term.strip())[:40]
    for name, pattern in (
        ("数学", r"高等数学|线性代数|微积分|高数|概率论|数学课"),
        ("英语", r"英语|雅思|托福|四六级|背单词|anki\.exe"),
        ("计算机", r"数据结构|算法课|计算机网络|编程课|leetcode|力扣"),
        (
            "课程学习",
            r"中国大学mooc|学堂在线|学银在线|icourse163\.org|coursera\.org|khanacademy\.org|课后习题|第\d+讲|考研真题|课程讲义",
        ),
    ):
        if re.search(pattern, text):
            return name
    return ""


def revise(db, ids, kind, subject="", topic="", span=None):
    if kind not in LABELS or not ids:
        raise ValueError("请选择待修改的片段")
    batch = uuid.uuid4().hex
    with db.tx() as c:
        for sid in ids:
            s = db.segment(sid)
            if not s or s["is_sensitive"] or s["status"] not in ("local_only", "success", "inherited"):
                raise ValueError("只能修正已完成或仅本地的非敏感片段")
            title = (subject.strip() or (s["subject_raw"] if s["activity_type"] == kind else "") or "未分类")[
                :40
            ]
            if kind != "study":
                title = LABELS[kind]
            changes = dict(
                activity_type=kind,
                subject_raw=title,
                subject_id=db.ensure_subject(title),
                suggested_subject=title,
                topic=topic.strip()[:100],
                analysis_origin="manual",
                confidence=1.0,
                status="success",
                engagement="unknown",
                model="manual",
                distractions_json="[]",
                summary=f"手动确认 · {title}",
                error_code=None,
                error_message=None,
            )
            if span is not None:
                a, b = span
                if len(ids) != 1 or a < s["started_at"] or b > s["ended_at"] or b - a < 1000:
                    raise ValueError("拖动范围须在原片段内，至少保留 1 秒")
                fraction = (b - a) / (s["ended_at"] - s["started_at"])
                seconds = min((b - a) // 1000, round(s["foreground_sec"] * fraction))
                changes.update(
                    started_at=a,
                    ended_at=b,
                    foreground_sec=seconds,
                    idle_sec=(b - a) // 1000 - seconds,
                    window_switches=round(s["window_switches"] * fraction),
                )
            score, note = focus({**s, **changes})
            changes.update(
                focus_score=score if kind == "study" else 0,
                evidence_json=json.dumps(
                    ["用户已修正分类"] + ([note] if kind == "study" else []), ensure_ascii=False
                ),
            )
            snapshot = {k: s[k] for k in changes}
            c.execute(
                "INSERT INTO revisions VALUES(?,?,?,?)", (batch, s["local_day"], sid, json.dumps(snapshot))
            )
            db.update_segment(sid, **changes)
            c.execute("DELETE FROM daily_recaps WHERE day=?", (s["local_day"],))
            c.execute(
                "UPDATE study_sessions SET summary='' WHERE local_day=? AND user_edited=0", (s["local_day"],)
            )


def undo(db, day):
    batch = db.scalar("SELECT batch FROM revisions WHERE day=? ORDER BY rowid DESC LIMIT 1", (day,))
    if not batch:
        return False
    with db.tx() as c:
        for r in db.query("SELECT * FROM revisions WHERE batch=?", (batch,)):
            db.update_segment(r["segment_id"], **json.loads(r["before_json"]))
        c.execute("DELETE FROM revisions WHERE batch=?", (batch,))
        c.execute("DELETE FROM daily_recaps WHERE day=?", (day,))
        c.execute("UPDATE study_sessions SET summary='' WHERE local_day=? AND user_edited=0", (day,))
    return True


def goals(db, day):
    rows = db.query(
        "SELECT * FROM goals WHERE (start_day=? AND period='day') OR (start_day=? AND period='week') ORDER BY period,subject",
        (day, week_start(day)),
    )
    for g in rows:
        last = day if g["period"] == "day" else add_days(g["start_day"], 6)
        g["actual"] = db.scalar(
            """SELECT COALESCE(SUM(foreground_sec),0) FROM analysis_segments
            WHERE local_day BETWEEN ? AND ? AND activity_type='study' AND status IN ('success','inherited')
            AND confidence>=0.55 AND is_sensitive=0 AND (?='' OR subject_raw=?)""",
            (g["start_day"], last, g["subject"], g["subject"]),
        )
    return rows


def knowledge(db, day, daily=False):
    rows = db.query(
        """WITH ranked AS (
        SELECT subject_raw AS subject, topic, local_day AS source_day, summary,
        SUM(foreground_sec) OVER (PARTITION BY subject_raw,topic) AS seconds,
        ROW_NUMBER() OVER (PARTITION BY subject_raw,topic ORDER BY
          CASE WHEN summary='' OR summary LIKE '手动确认%' OR summary LIKE '本地识别%' THEN 1 ELSE 0 END,
          started_at DESC,id DESC) AS rn
        FROM analysis_segments WHERE status IN ('success','inherited') AND activity_type='study'
        AND confidence>=0.55 AND is_sensitive=0 AND topic NOT IN ('','unknown','未分类')
        AND local_day<=? AND (?=0 OR local_day=?))
        SELECT subject,topic,source_day,summary,seconds FROM ranked WHERE rn=1 ORDER BY source_day DESC,seconds DESC""",
        (day, int(daily), day),
    )
    history = {
        (r["subject"], r["topic"]): r
        for r in db.query("""SELECT p.*, t.total,t.hits FROM practice p
        JOIN (SELECT max(id) latest,count(*) total,sum(correct) hits FROM practice
        GROUP BY subject,topic) t ON p.id=t.latest""")
    }
    notes = {(n["subject"], n["topic"]): n for n in db.query("SELECT * FROM study_notes")}
    idx = {(r["subject"], r["topic"]): r for r in rows}
    for key, n in notes.items():
        if key not in idx:
            if daily and n["day"] != day:
                continue
            rows.append(
                dict(
                    subject=n["subject"],
                    topic=n["topic"],
                    summary=n["content"],
                    seconds=0,
                    source_day=n["day"],
                )
            )
        else:
            idx[key].update(summary=n["content"], source_day=n["day"])
    for row in rows:
        h = history.get((row["subject"], row["topic"]), {})
        row.update({k: h.get(k, 0) for k in ("total", "hits", "streak")})
        row.update(
            last_day=h.get("day"),
            due=h.get("due", day),
            wrong=h.get("correct") == 0,
            last_question=h.get("question")
            if h.get("answer") == row["topic"]
            and h.get("question", "").replace("____", row["topic"]) == row["summary"]
            else None,
            last_answer=h.get("answer"),
        )
    return sorted(rows, key=lambda r: (r["due"], not r["wrong"], -r["seconds"]))


def reviewable(row):
    clue = row["summary"].strip()
    return bool(clue) and not clue.startswith(("手动确认", "本地识别"))


def schedule(rows, day):
    counts = [0] * 7
    for row in rows:
        if reviewable(row):
            gap = (dt.date.fromisoformat(row["due"]) - dt.date.fromisoformat(day)).days
            if gap < 7:
                counts[max(0, gap)] += 1
    return counts


def questions(nodes):
    """Make verifiable exercises only from the student's own topic/summary pairs."""
    import random

    deck = []
    topics = defaultdict(set)
    for r in nodes:
        topics[r["subject"]].add(r["topic"])
    for n in nodes:
        if not reviewable(n):
            continue
        answer = n["topic"]
        clue = n["summary"] or ""
        if n.get("wrong") and n.get("last_question"):
            deck.append((n, n["last_question"], n["last_answer"], []))
            continue
        alternatives = sorted(t for t in topics[n["subject"]] if t != answer and t not in clue)
        if clue.startswith(("手动确认", "本地识别")):
            continue
        if answer in clue and len(clue.replace(answer, "").strip()) >= 5:
            task = clue.replace(answer, "____")
            opts = (
                random.sample(alternatives, min(3, len(alternatives))) + [answer]
                if alternatives and n.get("streak", 0) == 0
                else []
            )
            random.shuffle(opts)
            deck.append((n, task, answer, opts))
        elif clue and not clue.startswith(("手动确认", "本地识别")):
            deck.append((n, f"回忆「{answer}」的要点，并用自己的话复述。", clue, None))
    return deck


def grade(db, node, day, question, answer, correct):
    prior = db.query_one(
        "SELECT streak,due FROM practice WHERE subject=? AND topic=? ORDER BY id DESC LIMIT 1",
        (node["subject"], node["topic"]),
    )
    if correct and prior and prior["due"] > day:
        # Extra drills count towards accuracy, but never delay a scheduled review.
        streak, due = prior["streak"], prior["due"]
    else:
        streak = ((prior["streak"] if prior else 0) + 1) if correct else 0
        due = add_days(day, (1, 3, 7, 14, 30)[min(streak, 4)])
    db.execute(
        """INSERT INTO practice(day,subject,topic,correct,due,streak,question,answer,source_day)
                  VALUES(?,?,?,?,?,?,?,?,?)""",
        (
            day,
            node["subject"],
            node["topic"],
            int(correct),
            due,
            streak,
            question if "____" in question else "",
            answer,
            node["source_day"],
        ),
    )
    return due


def profile(db, now):
    day = day_of(now)
    since = add_days(day, -13)
    rows = db.query(
        """SELECT started_at,ended_at,local_day,activity_type,foreground_sec,focus_score,window_switches
        FROM analysis_segments WHERE local_day>=? AND ended_at<=? AND is_sensitive=0
        AND status IN ('success','inherited') AND confidence>=0.55 ORDER BY started_at""",
        (since, now),
    )
    bins = defaultdict(lambda: [0, 0, set()])
    breaks = defaultdict(int)
    recovery, runs = [], []
    last = None
    run = 0
    interrupted = None
    for r in rows:
        start, sec = r["started_at"], r["foreground_sec"]
        if last and (start - last > 90000 or day_of(last - 1) != r["local_day"]):
            if run:
                runs.append(run)
            run, interrupted = 0, None
        hour = dt.datetime.fromtimestamp(start / 1000).hour
        if r["activity_type"] == "study":
            if interrupted is not None:
                recovery.append((start - interrupted) // 1000)
                interrupted = None
            run += sec
            item = bins[hour]
            item[0] += sec
            item[1] += r["focus_score"] * sec
            item[2].add(r["local_day"])
        else:
            if r["activity_type"] in ("social", "entertainment", "other"):
                breaks[hour] += sec
                if run:
                    interrupted = start
            else:
                interrupted = None
            if run:
                runs.append(run)
            run = 0
        last = r["ended_at"]
    if run:
        runs.append(run)
    eligible = {h: pts / dur for h, (dur, pts, days) in bins.items() if dur >= 1200 and len(days) >= 2}
    recent = [r for r in rows if now - r["ended_at"] <= 600000]
    return dict(
        bins=bins,
        breaks=breaks,
        best=max(eligible, key=eligible.get, default=None),
        average=round(sum(runs) / len(runs)) if runs else 0,
        count=len(runs),
        recovery=round(sum(recovery) / len(recovery)) if recovery else None,
        current=run if last and now - last <= 360000 else 0,
        switches=sum(r["window_switches"] for r in recent),
        distracted=sum(r["activity_type"] in ("entertainment", "social") for r in recent),
        last=last,
    )


def reminder_results(db, now):
    """Compare complete windows around return-to-task notifications."""
    records = db.query(
        "SELECT at FROM nudges WHERE kind='return' AND at BETWEEN ? AND ?",
        (now - 14 * 86400000, now - 600000),
    )
    pairs = []
    for record in records:
        t = record["at"]
        totals = [0.0, 0.0]
        seen = [0.0, 0.0]
        for s in db.query(
            """SELECT * FROM analysis_segments WHERE started_at<? AND ended_at>?
                AND status IN ('success','inherited') AND is_sensitive=0 AND confidence>=0.55""",
            (t + 600000, t - 600000),
        ):
            a, b = s["started_at"], s["ended_at"]
            for i, start in enumerate([t - 600000, t]):
                fraction = max(0, min(b, start + 600000) - max(a, start)) / (b - a)
                dur = fraction * s["foreground_sec"]
                seen[i] += dur
                if s["activity_type"] == "study":
                    totals[i] += dur
        if min(seen) >= 300:
            pairs.append(totals)
    if not pairs:
        return "积累提醒前后各 10 分钟的有效记录后，可查看返回任务提醒前后的学习时间。"
    before, after = [sum(col) / 60 / len(pairs) for col in zip(*pairs)]
    return f"近 14 天共 {len(pairs)} 次可对比的返回任务提醒。前后各 10 分钟内，平均学习时间从 {before:.1f} 分钟变为 {after:.1f} 分钟。"


def reminder(db, now):
    if not db.setting("coach.enabled", False):
        return ""
    cooldown = int(db.setting("coach.cooldown", 45)) * 60000
    last = db.scalar("SELECT max(at) FROM nudges")
    if last and now - last < cooldown:
        return ""
    p = profile(db, now)
    if not p["last"] or now - p["last"] > 360000:
        return ""
    target = db.setting("coach.break_minutes", 0) or (
        max(25, min(60, round(p["average"] / 60))) if p["count"] >= 3 else 40
    )
    kind, text = "", ""
    if p["distracted"] >= db.setting("coach.threshold", 3) or (p["distracted"] and p["switches"] >= 8):
        kind, text = "return", "最近 10 分钟多次切换或分心，试着回到当前任务，专注 20 分钟。"
    elif p["current"] >= target * 60:
        kind, text = "rest", f"已连续学习约 {round(p['current'] / 60)} 分钟，可以休息 5 分钟。"
    if text:
        db.execute("INSERT INTO nudges VALUES (?,?,?)", (now, day_of(now), kind))
    return text
