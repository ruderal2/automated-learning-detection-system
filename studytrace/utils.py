from __future__ import annotations

import datetime as dt


def fmt_duration(seconds: int | float, compact: bool = False) -> str:
    seconds = max(0, int(seconds or 0))
    minutes = seconds // 60
    h, m = divmod(minutes, 60)
    if compact:
        return f"{h}h {m:02d}m" if h else f"{m}m"
    if h:
        return f"{h} 小时 {m:02d} 分"
    if m:
        return f"{m} 分钟"
    return f"{seconds} 秒"


def fmt_hm(seconds: int | float) -> str:
    seconds = max(0, int(seconds or 0))
    h, m = divmod(seconds // 60, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


def fmt_clock(seconds: int | float) -> str:
    seconds = max(0, int(seconds or 0))
    h, m, s = seconds // 3600, (seconds % 3600) // 60, seconds % 60
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def fmt_bytes(n: int | float) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def fmt_time(ts_ms: int | float) -> str:
    if not ts_ms:
        return "--:--"
    return dt.datetime.fromtimestamp(float(ts_ms) / 1000).astimezone().strftime("%H:%M")


def fmt_datetime(ts_ms: int | float) -> str:
    if not ts_ms:
        return "—"
    return dt.datetime.fromtimestamp(float(ts_ms) / 1000).astimezone().strftime("%m-%d %H:%M")


def fmt_date_cn(day: str) -> str:
    try:
        d = dt.date.fromisoformat(day)
        weekdays = "一二三四五六日"
        return f"{d.month} 月 {d.day} 日 · 周{weekdays[d.weekday()]}"
    except Exception:
        return day


def fmt_week_range(start_day: str, end_day: str) -> str:
    try:
        a = dt.date.fromisoformat(start_day)
        b = dt.date.fromisoformat(end_day)
        return f"{a.month} 月 {a.day} 日 – {b.month} 月 {b.day} 日"
    except Exception:
        return f"{start_day} – {end_day}"


def fmt_relative(ts_ms: int | float) -> str:
    if not ts_ms:
        return "从未"
    delta = max(0, int(dt.datetime.now().timestamp() * 1000 - float(ts_ms)))
    sec = delta // 1000
    if sec < 60:
        return "刚刚"
    if sec < 3600:
        return f"{sec // 60} 分钟前"
    if sec < 86400:
        return f"{sec // 3600} 小时前"
    return f"{sec // 86400} 天前"


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def truncate(text: str, length: int = 60) -> str:
    text = (text or "").strip()
    return text if len(text) <= length else text[: length - 1] + "…"
