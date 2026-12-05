"""Seed a throwaway database with realistic UI content for screenshots/tests.

Run:
  python tools/seed_demo.py <data-root>
"""
from __future__ import annotations

import datetime as dt
import io
import os
import sys
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from studytrace.db import Database, day_of, now_ms  # noqa: E402
from studytrace.paths import AppPaths  # noqa: E402

FONT = "C:/Windows/Fonts/msyh.ttc"
MONO = "C:/Windows/Fonts/consola.ttf"


def _font(size: int, mono: bool = False):
    try:
        return ImageFont.truetype(MONO if mono else FONT, size)
    except Exception:
        return ImageFont.load_default()


def make_frame(title: str, topic: str, kind: str, idx: int) -> Image.Image:
    img = Image.new("RGB", (1280, 720), "#F3F2ED")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 1280, 44), fill="#1E2623")
    d.ellipse((16, 16, 26, 26), fill="#C9736C")
    d.ellipse((32, 16, 42, 26), fill="#D6C08A")
    d.ellipse((48, 16, 58, 26), fill="#86CBB4")
    d.text((76, 13), f"{title}  ·  {topic}", font=_font(16), fill="#D7E0DA")
    if kind == "code":
        d.rectangle((0, 44, 1280, 720), fill="#18201D")
        d.rectangle((0, 44, 56, 720), fill="#141B19")
        y = 76
        for i in range(1, 17):
            d.text((18, y), f"{i:02d}", font=_font(15, True), fill="#4F5E57")
            code = [
                "from studytrace import pipeline",
                "def analyze_window(frame):",
                "    if frame.is_private: return None",
                "    result = client.analyze(frame)",
                "    return result.subject",
            ][i % 5]
            d.text((80, y), code, font=_font(16, True), fill="#B7C6BE" if i % 5 else "#86CBB4")
            y += 36
        d.text((860, 100), "学习终端", font=_font(28), fill="#D7E0DA")
        d.text((860, 150), "线性代数 · 特征值", font=_font(18), fill="#86CBB4")
        d.text((860, 220), "Aα = λα", font=_font(32, True), fill="#D6C08A")
        d.text((860, 280), "det(A − λI) = 0", font=_font(26, True), fill="#D6C08A")
        d.text((860, 355), "当前页：5.3 特征值与特征向量", font=_font(16), fill="#8FA198")
    elif kind == "video":
        d.rectangle((0, 44, 1280, 720), fill="#111D1A")
        d.rectangle((160, 110, 1120, 600), fill="#1E302A")
        d.text((240, 180), "线性代数 第 5 章", font=_font(24), fill="#8FA198")
        d.text((240, 245), "特征值与特征向量", font=_font(48), fill="#E8F0EA")
        d.text((240, 330), "Aα = λα", font=_font(64, True), fill="#A8D4C3")
        d.rectangle((240, 460, 700, 470), fill="#3A4F47")
        d.rectangle((240, 460, 480, 470), fill="#A8D4C3")
        d.text((240, 520), "18:42 / 52:10", font=_font(16), fill="#8FA198")
        d.text((960, 520), "B 站 · 大学课程", font=_font(15), fill="#8FA198")
    else:
        d.rectangle((0, 44, 1280, 720), fill="#FFFEFA")
        d.rectangle((0, 44, 220, 720), fill="#F8F7F2")
        d.text((28, 80), "课程目录", font=_font(15), fill="#6D7670")
        for i, text in enumerate(("5.3 特征值", "5.4 相似矩阵", "5.5 二次型")):
            d.text((28, 120 + i * 38), text, font=_font(14), fill="#6D7670")
        d.text((280, 92), "LINEAR ALGEBRA", font=_font(12), fill="#98A09A")
        d.text((280, 124), "特征值与特征向量", font=_font(38), fill="#1C2421")
        d.text((280, 190), "第五讲 · 相似对角化", font=_font(16), fill="#6D7670")
        d.rectangle((280, 260, 830, 380), fill="#F0F7F4")
        d.text((310, 292), "Aα = λα", font=_font(42, True), fill="#146C5A")
        d.text((310, 345), "det(A − λI) = 0", font=_font(22, True), fill="#146C5A")
        d.text((880, 92), "课程笔记", font=_font(16), fill="#6D7670")
        for i in range(8):
            width = 320 if i % 3 else 260
            d.rectangle((880, 140 + i * 34, 880 + width, 146 + i * 34), fill="#E4E2D8")
        d.rectangle((880, 450, 1180, 490), fill="#DDDCD4")
        d.text((900, 460), "敏感区已被本地遮罩", font=_font(14), fill="#6D7670")
    d.text((24, 684), f"学迹演示画面 · 片段 {idx:02d}", font=_font(12), fill="#98A09A")
    return img


def seed(root: Path):
    paths = AppPaths(root)
    paths.ensure()
    db = Database(paths)
    settings = {
        "app.onboarding_complete": True,
        "privacy.consent_capture": True,
        "privacy.consent_upload": True,
        "privacy.consent_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "monitor.enabled": False,
        "analysis.mode": "vision",
        "analysis.ai_enabled": False,
    }
    db.set_settings(settings)
    today = day_of(now_ms())
    base = dt.datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)

    plans = [
        ("07:10", 3, "study", "线性代数", "特征值与特征向量", 88, 0.91, "video",
         "观看特征值定义的讲解，同步整理 Aα=λα 的推导。",
         ["PPT 标题为 5.3 特征值与特征向量", "画面出现 Aα=λα 与特征多项式", "课程进度 18:42 / 52:10"]),
        ("07:25", 3, "study", "线性代数", "相似对角化例题", 92, 0.93, "note",
         "在做相似对角化的例题，笔记中出现了特征向量矩阵。",
         ["笔记窗口有 P⁻¹AP 推导", "例题标号 5.3", "同一课程目录一直可见"]),
        ("09:10", 2, "study", "英语", "TED 精听与跟读", 76, 0.82, "video",
         "在听一段英文演讲，并暂停跟读，窗口标题是 TED 精听。",
         ["视频标题为 TED 精听训练", "字幕区出现 transcript", "浏览器标签包含学习计划"]),
        ("10:10", 2, "study", "计算机", "SQLite WAL 事务实验", 91, 0.94, "code",
         "在 VS Code 中运行 SQLite WAL 与事务实验，调试输出正常。",
         ["编辑器打开 db.py", "终端显示 WAL 模式", "侧栏文件为 studytrace"]),
        ("12:10", 1, "entertainment", "视频", "短视频信息流", 18, 0.89, "video",
         "在视频平台浏览推荐信息流，没有与学习主题相关的画面。",
         ["页面为推荐信息流", "标题包含短视频", "没有课程或笔记窗口"]),
        ("12:35", 2, "study", "产品设计", "用户访谈编码", 84, 0.87, "note",
         "在整理用户访谈编码，给研究笔记打了主题标签。",
         ["窗口标题为用户访谈", "笔记中有编码标签", "打开了研究计划表"]),
    ]
    sample_count = 0
    for plan_idx, (time_s, count, activity, subject, topic, focus, conf, kind, summary, evidence) in enumerate(plans):
        h, m = map(int, time_s.split(":"))
        start = base.replace(hour=h, minute=m)
        for seg_i in range(count):
            seg_start = start + dt.timedelta(minutes=5 * seg_i)
            seg_ms = int(seg_start.timestamp() * 1000)
            seg_id = "seg-" + uuid.uuid4().hex[:16]
            frames = []
            sample_id = None
            for i in range(10):
                t = seg_ms + i * 30_000
                sid = "smp-" + uuid.uuid4().hex[:20]
                file_rel = None
                thumb_rel = None
                if i in (0, 4):
                    img = make_frame(subject, topic, kind, plan_idx * 10 + seg_i)
                    day_dir = paths.day_dir(paths.frames, t)
                    day_dir.mkdir(parents=True, exist_ok=True)
                    fname = f"{seg_id}-{i}.jpg"
                    img.save(day_dir / fname, quality=82)
                    file_rel = paths.relative(day_dir / fname)
                    tdir = paths.day_dir(paths.thumbs, t)
                    tdir.mkdir(parents=True, exist_ok=True)
                    img.thumbnail((320, 320))
                    img.save(tdir / fname.replace(".jpg", ".webp"), "WEBP", quality=75)
                    thumb_rel = paths.relative(tdir / fname.replace(".jpg", ".webp"))
                    sample_id = sid
                    frames.append((sid, len(frames), "first" if i == 0 else "maxdiff"))
                db.insert_sample({
                    "id": sid, "captured_at": t, "local_day": today,
                    "app_name": {"video": "Chrome", "code": "VS Code", "note": "Obsidian"}[kind],
                    "process_name": {"video": "chrome.exe", "code": "Code.exe", "note": "Obsidian.exe"}[kind],
                    "window_title": f"{subject} · {topic}",
                    "url_host": "youtube.com" if kind == "video" else "",
                    "window_rect_json": "{}", "capture_mode": "window",
                    "fullscreen": int(kind == "video"), "file_path": file_rel,
                    "thumb_path": thumb_rel, "width": 1280, "height": 720,
                    "phash": f"{plan_idx:04x}{seg_i:04x}{i:08x}", "capture_status": "ok",
                    "is_private": int(activity != "study"), "gap_before_ms": 30000,
                })
                sample_count += 1
            status = "success"
            seg = {
                "id": seg_id, "started_at": seg_ms, "ended_at": seg_ms + 300_000,
                "local_day": today, "app_name": {"video": "Chrome", "code": "VS Code", "note": "Obsidian"}[kind],
                "window_title": f"{subject} · {topic}", "window_key": f"wk{plan_idx}{seg_i}",
                "status": status, "activity_type": activity, "subject_raw": subject,
                "topic": topic, "focus_score": max(0, focus - seg_i * 2),
                "engagement": "active" if activity == "study" else "passive",
                "confidence": conf, "summary": summary,
                "evidence_json": __import__("json").dumps(evidence, ensure_ascii=False),
                "distractions_json": "[]", "suggested_subject": subject,
                "prompt_version": "segment-v1.5", "model": "deepseek-flash",
                "analysis_origin": "api", "foreground_sec": 300, "idle_sec": 0,
                "window_switches": 1,
                "keyframe_paths_json": __import__("json").dumps([f[0] for f in frames]),
                "uploaded_frames": 2, "upload_bytes": 240000,
                "raw_response": "{}",
            }
            db.insert_segment(seg, frames)
    # Build sessions through the real engine.
    from studytrace.services.sessions import SessionEngine
    engine = SessionEngine(db, paths)
    engine.rebuild_day(today)
    # A few API usage rows for the cost card.
    for i, (tokens, images) in enumerate(((3100, 2), (2800, 2), (2950, 2))):
        db.execute(
            "INSERT INTO api_usage(id,requested_at,model,request_kind,segment_id,image_count,"
            "input_tokens,output_tokens,estimated_cost_micros,latency_ms,http_status,status,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, now_ms() - i * 400000, "deepseek-flash", "segment", None,
             images, tokens - 450, 450, 0, 1420 + i * 90, 200, "success", now_ms()),
        )
    db.optimize()
    print(f"seeded {paths.root} samples={sample_count} day={today}")
    print("sessions:", db.sessions_for_day(today))
    db.close()


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".demo"
    seed(root)
