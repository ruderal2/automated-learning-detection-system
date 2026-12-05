from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STUDYTRACE_CONSOLE", "1")

from PySide6.QtWidgets import QApplication  # noqa: E402

from studytrace.db import Database, day_of, now_ms  # noqa: E402
from studytrace.paths import AppPaths  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    return app


@pytest.fixture()
def paths(tmp_path):
    p = AppPaths(tmp_path / "studytrace")
    p.ensure()
    return p


@pytest.fixture()
def db(paths):
    d = Database(paths)
    yield d
    d.close()


def make_sample(db: Database, paths: AppPaths, *, ts_ms: int, title: str = "线性代数", private: bool = False,
                with_file: bool = True, sid: str | None = None, day: str | None = None):
    import uuid
    sid = sid or "smp-" + uuid.uuid4().hex[:16]
    file_rel = thumb_rel = None
    if with_file:
        from PIL import Image

        img = Image.new("RGB", (640, 360), "#22302A")
        day_dir = paths.day_dir(paths.frames, ts_ms)
        day_dir.mkdir(parents=True, exist_ok=True)
        f = day_dir / f"{sid}.jpg"
        img.save(f, quality=80)
        file_rel = paths.relative(f)
        tdir = paths.day_dir(paths.thumbs, ts_ms)
        tdir.mkdir(parents=True, exist_ok=True)
        img.thumbnail((160, 160))
        t = tdir / f"{sid}.webp"
        img.save(t, "WEBP", quality=70)
        thumb_rel = paths.relative(t)
    db.insert_sample({
        "id": sid, "captured_at": ts_ms, "local_day": day or day_of(ts_ms),
        "app_name": "VS Code", "process_name": "Code.exe", "window_title": title,
        "file_path": file_rel, "thumb_path": thumb_rel, "width": 640, "height": 360,
        "phash": f"{ts_ms % 100000000:016x}", "capture_status": "ok",
        "is_private": int(private), "gap_before_ms": 30000,
    })
    return sid


def _make_segment(db: Database, paths: AppPaths, *, start_ms: int, activity: str = "study",
                 subject: str = "线性代数", topic: str = "特征值", confidence: float = 0.9,
                 focus: int = 88, frames: bool = True, with_job: bool = False):
    import uuid
    seg_id = "seg-" + uuid.uuid4().hex[:16]
    sample_ids = []
    if frames:
        for i in range(2):
            sample_ids.append(make_sample(
                db, paths, ts_ms=start_ms + i * 30000,
                title=f"{subject} · {topic}", day=day_of(start_ms),
            ))
    db.insert_segment({
        "id": seg_id, "started_at": start_ms, "ended_at": start_ms + 300000,
        "local_day": day_of(start_ms), "app_name": "VS Code",
        "window_title": f"{subject} · {topic}", "window_key": "wk-" + seg_id,
        "status": "success", "activity_type": activity, "subject_raw": subject,
        "topic": topic, "focus_score": focus, "engagement": "active",
        "confidence": confidence,
        "summary": f"在整理 {topic} 的推导。",
        "evidence_json": json.dumps(["画面出现公式", "标题与主题一致"], ensure_ascii=False),
        "distractions_json": "[]", "suggested_subject": subject,
        "model": "deepseek-flash", "analysis_origin": "api",
        "foreground_sec": 300, "idle_sec": 0, "window_switches": 1,
        "raw_response": "{}",
    }, [(sid, i, "first" if i == 0 else "maxdiff") for i, sid in enumerate(sample_ids)])
    if with_job:
        db.create_job("segment", seg_id, f"segment:{seg_id}")
    return seg_id


@pytest.fixture()
def make_segment():
    return _make_segment


@pytest.fixture()
def sample_factory():
    return make_sample
