from __future__ import annotations

import datetime as dt
import logging
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

from .config import DEFAULTS, coerce, validate
from .paths import AppPaths

log = logging.getLogger(__name__)

SCHEMA_VERSION = 5

SCHEMA = r"""
CREATE TABLE IF NOT EXISTS schema_migrations (
  version     INTEGER PRIMARY KEY,
  applied_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, title TEXT NOT NULL,
    minutes INTEGER NOT NULL CHECK(minutes BETWEEN 1 AND 720), done INTEGER NOT NULL DEFAULT 0 CHECK(done IN(0,1))
);
CREATE INDEX IF NOT EXISTS tasks_day ON tasks(day);
CREATE TABLE IF NOT EXISTS focus_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK(kind IN ('focus','break')),
    duration INTEGER NOT NULL, elapsed INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'paused' CHECK(status IN ('paused','done'))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_timer ON focus_runs(status) WHERE status='paused';
CREATE INDEX IF NOT EXISTS focus_task ON focus_runs(task_id,kind,status);
CREATE TABLE IF NOT EXISTS journal (
    day TEXT PRIMARY KEY, wins TEXT NOT NULL, questions TEXT NOT NULL, next_step TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS study_notes (
    subject TEXT, topic TEXT, content TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(subject,topic)
);
CREATE TABLE IF NOT EXISTS goals (
    period TEXT, start_day TEXT, subject TEXT, minutes INTEGER NOT NULL CHECK(minutes>0),
    PRIMARY KEY(period,start_day,subject)
);
CREATE TABLE IF NOT EXISTS practice (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, subject TEXT NOT NULL, topic TEXT NOT NULL,
    correct INTEGER NOT NULL, due TEXT NOT NULL, streak INTEGER NOT NULL, question TEXT, answer TEXT,
    source_day TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS practice_topic ON practice(subject,topic,id);
CREATE TABLE IF NOT EXISTS revisions (
    batch TEXT, day TEXT, segment_id TEXT REFERENCES analysis_segments(id) ON DELETE CASCADE,
    before_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nudges (
    at INTEGER PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
  key         TEXT PRIMARY KEY,
  value_json  TEXT NOT NULL,
  updated_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL UNIQUE,
  color       TEXT NOT NULL DEFAULT '#146C5A',
  parent_id   TEXT REFERENCES subjects(id) ON DELETE SET NULL,
  is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0,1)),
  created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS app_rules (
  id          TEXT PRIMARY KEY,
  match_type  TEXT NOT NULL CHECK (match_type IN ('app','title','domain')),
  pattern     TEXT NOT NULL,
  category    TEXT NOT NULL DEFAULT 'other',
  action      TEXT NOT NULL CHECK (action IN ('pause','allow','flag')),
  enabled     INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
  note        TEXT NOT NULL DEFAULT '',
  created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_app_rules_enabled ON app_rules(enabled, match_type);

CREATE TABLE IF NOT EXISTS capture_samples (
  id              TEXT PRIMARY KEY,
  captured_at     INTEGER NOT NULL,
  local_day       TEXT NOT NULL,
  app_name        TEXT NOT NULL DEFAULT '',
  process_name    TEXT NOT NULL DEFAULT '',
  exe_path        TEXT NOT NULL DEFAULT '',
  window_title    TEXT NOT NULL DEFAULT '',
  url_host        TEXT NOT NULL DEFAULT '',
  window_rect_json TEXT NOT NULL DEFAULT '{}',
  monitor_id      TEXT NOT NULL DEFAULT '',
  capture_mode    TEXT NOT NULL DEFAULT 'window'
                    CHECK (capture_mode IN ('window','display','region')),
  fullscreen      INTEGER NOT NULL DEFAULT 0 CHECK (fullscreen IN (0,1)),
  file_path       TEXT,
  thumb_path      TEXT,
  width           INTEGER NOT NULL DEFAULT 0,
  height          INTEGER NOT NULL DEFAULT 0,
  phash           TEXT NOT NULL DEFAULT '',
  ocr_text        TEXT NOT NULL DEFAULT '',
  ocr_confidence  REAL NOT NULL DEFAULT 0 CHECK (ocr_confidence BETWEEN 0 AND 1),
  capture_status  TEXT NOT NULL DEFAULT 'ok'
                    CHECK (capture_status IN ('ok','protected','failed','skipped')),
  is_private      INTEGER NOT NULL DEFAULT 0 CHECK (is_private IN (0,1)),
  gap_before_ms   INTEGER NOT NULL DEFAULT 0,
  created_at      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_samples_day_time ON capture_samples(local_day, captured_at);
CREATE INDEX IF NOT EXISTS idx_samples_captured_at ON capture_samples(captured_at);
CREATE INDEX IF NOT EXISTS idx_samples_phash ON capture_samples(phash);
CREATE INDEX IF NOT EXISTS idx_samples_file ON capture_samples(file_path);

CREATE TABLE IF NOT EXISTS analysis_segments (
  id              TEXT PRIMARY KEY,
  started_at      INTEGER NOT NULL,
  ended_at        INTEGER NOT NULL,
  local_day       TEXT NOT NULL,
  app_name        TEXT NOT NULL DEFAULT '',
  window_title    TEXT NOT NULL DEFAULT '',
  window_key      TEXT NOT NULL DEFAULT '',
  status          TEXT NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued','running','success','inherited','invalid_json','failed','skipped','local_only')),
  activity_type   TEXT NOT NULL DEFAULT 'unknown'
                    CHECK (activity_type IN ('study','work','entertainment','social','other','unknown')),
  subject_id      TEXT REFERENCES subjects(id) ON DELETE SET NULL,
  subject_raw     TEXT NOT NULL DEFAULT 'unknown',
  topic           TEXT NOT NULL DEFAULT '',
  focus_score     INTEGER NOT NULL DEFAULT 0 CHECK (focus_score BETWEEN 0 AND 100),
  engagement      TEXT NOT NULL DEFAULT 'unknown'
                    CHECK (engagement IN ('active','passive','away','unknown')),
  confidence      REAL NOT NULL DEFAULT 0 CHECK (confidence BETWEEN 0 AND 1),
  summary         TEXT NOT NULL DEFAULT '',
  evidence_json   TEXT NOT NULL DEFAULT '[]',
  distractions_json TEXT NOT NULL DEFAULT '[]',
  is_sensitive    INTEGER NOT NULL DEFAULT 0 CHECK (is_sensitive IN (0,1)),
  suggested_subject TEXT NOT NULL DEFAULT '',
  prompt_version  TEXT NOT NULL DEFAULT '',
  model           TEXT NOT NULL DEFAULT '',
  analysis_origin TEXT NOT NULL DEFAULT 'api'
                    CHECK (analysis_origin IN ('api','inherited','manual')),
  raw_response    TEXT,
  error_code      TEXT,
  error_message   TEXT,
  attempt_count   INTEGER NOT NULL DEFAULT 0,
  input_tokens    INTEGER NOT NULL DEFAULT 0,
  output_tokens   INTEGER NOT NULL DEFAULT 0,
  latency_ms      INTEGER NOT NULL DEFAULT 0,
  foreground_sec  INTEGER NOT NULL DEFAULT 0,
  idle_sec        INTEGER NOT NULL DEFAULT 0,
  window_switches INTEGER NOT NULL DEFAULT 0,
  keyframe_paths_json TEXT NOT NULL DEFAULT '[]',
  upload_bytes    INTEGER NOT NULL DEFAULT 0,
  uploaded_frames INTEGER NOT NULL DEFAULT 0,
  uploaded_at     INTEGER NOT NULL DEFAULT 0,
  preview_approved INTEGER NOT NULL DEFAULT 0,
  created_at      INTEGER NOT NULL,
  updated_at      INTEGER NOT NULL,
  CHECK (ended_at > started_at)
);
CREATE INDEX IF NOT EXISTS idx_segments_day ON analysis_segments(local_day, started_at);
CREATE INDEX IF NOT EXISTS idx_segments_status ON analysis_segments(status);
CREATE INDEX IF NOT EXISTS idx_segments_subject ON analysis_segments(subject_id);
CREATE INDEX IF NOT EXISTS idx_segments_updated ON analysis_segments(updated_at);

CREATE TABLE IF NOT EXISTS segment_frames (
  segment_id  TEXT NOT NULL REFERENCES analysis_segments(id) ON DELETE CASCADE,
  sample_id   TEXT NOT NULL REFERENCES capture_samples(id) ON DELETE CASCADE,
  ord         INTEGER NOT NULL DEFAULT 0,
  role        TEXT NOT NULL DEFAULT 'context'
                CHECK (role IN ('first','change','maxdiff','context')),
  PRIMARY KEY (segment_id, sample_id)
);
CREATE INDEX IF NOT EXISTS idx_segment_frames_sample ON segment_frames(sample_id);

CREATE TABLE IF NOT EXISTS study_sessions (
  id              TEXT PRIMARY KEY,
  local_day       TEXT NOT NULL,
  started_at      INTEGER NOT NULL,
  ended_at        INTEGER NOT NULL,
  duration_sec    INTEGER NOT NULL DEFAULT 0,
  study_sec       INTEGER NOT NULL DEFAULT 0,
  focused_sec     INTEGER NOT NULL DEFAULT 0,
  distraction_sec INTEGER NOT NULL DEFAULT 0,
  unknown_sec     INTEGER NOT NULL DEFAULT 0,
  work_sec        INTEGER NOT NULL DEFAULT 0,
  subject_id      TEXT REFERENCES subjects(id) ON DELETE SET NULL,
  title           TEXT NOT NULL DEFAULT '',
  summary         TEXT NOT NULL DEFAULT '',
  summary_model   TEXT NOT NULL DEFAULT '',
  focus_score     INTEGER NOT NULL DEFAULT 0 CHECK (focus_score BETWEEN 0 AND 100),
  confidence      REAL NOT NULL DEFAULT 0 CHECK (confidence BETWEEN 0 AND 1),
  status          TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active','closed','deleted')),
  user_edited     INTEGER NOT NULL DEFAULT 0 CHECK (user_edited IN (0,1)),
  is_dirty        INTEGER NOT NULL DEFAULT 1 CHECK (is_dirty IN (0,1)),
  created_at      INTEGER NOT NULL,
  updated_at      INTEGER NOT NULL,
  CHECK (ended_at >= started_at)
);
CREATE INDEX IF NOT EXISTS idx_sessions_day ON study_sessions(local_day, started_at);
CREATE INDEX IF NOT EXISTS idx_sessions_subject ON study_sessions(subject_id);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON study_sessions(status);

CREATE TABLE IF NOT EXISTS session_segments (
  session_id  TEXT NOT NULL REFERENCES study_sessions(id) ON DELETE CASCADE,
  segment_id  TEXT NOT NULL REFERENCES analysis_segments(id) ON DELETE CASCADE,
  ord         INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (session_id, segment_id)
);
CREATE INDEX IF NOT EXISTS idx_session_segments_seg ON session_segments(segment_id);

CREATE TABLE IF NOT EXISTS analysis_jobs (
  id              TEXT PRIMARY KEY,
  kind            TEXT NOT NULL CHECK (kind IN ('segment','session','daily','weekly')),
  target_id       TEXT NOT NULL,
  status          TEXT NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued','running','success','failed','dead','cancelled')),
  priority        INTEGER NOT NULL DEFAULT 5,
  attempts        INTEGER NOT NULL DEFAULT 0,
  max_attempts    INTEGER NOT NULL DEFAULT 5,
  next_attempt_at INTEGER NOT NULL DEFAULT 0,
  last_error      TEXT,
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at      INTEGER NOT NULL,
  updated_at      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_due ON analysis_jobs(status, next_attempt_at, priority);
CREATE INDEX IF NOT EXISTS idx_jobs_target ON analysis_jobs(kind, target_id);

CREATE TABLE IF NOT EXISTS api_usage (
  id              TEXT PRIMARY KEY,
  requested_at    INTEGER NOT NULL,
  model           TEXT NOT NULL,
  request_kind    TEXT NOT NULL,
  segment_id      TEXT,
  image_count     INTEGER NOT NULL DEFAULT 0,
  input_tokens    INTEGER NOT NULL DEFAULT 0,
  output_tokens   INTEGER NOT NULL DEFAULT 0,
  estimated_cost_micros INTEGER NOT NULL DEFAULT 0,
  latency_ms      INTEGER NOT NULL DEFAULT 0,
  http_status     INTEGER,
  status          TEXT NOT NULL DEFAULT 'success'
                    CHECK (status IN ('success','error','timeout','rate_limited')),
  created_at      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_time ON api_usage(requested_at);
CREATE INDEX IF NOT EXISTS idx_usage_segment ON api_usage(segment_id);

CREATE TABLE IF NOT EXISTS corrections (
  id          TEXT PRIMARY KEY,
  target_type TEXT NOT NULL CHECK (target_type IN ('segment','session')),
  target_id   TEXT NOT NULL,
  field       TEXT NOT NULL,
  old_value   TEXT NOT NULL DEFAULT '',
  new_value   TEXT NOT NULL DEFAULT '',
  created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_corrections_target ON corrections(target_type, target_id);

CREATE TABLE IF NOT EXISTS audit_events (
  id          TEXT PRIMARY KEY,
  occurred_at INTEGER NOT NULL,
  event_type  TEXT NOT NULL,
  detail_json TEXT NOT NULL DEFAULT '{}',
  created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_events(occurred_at);

CREATE TABLE IF NOT EXISTS daily_rollups (
  local_day       TEXT PRIMARY KEY,
  study_sec       INTEGER NOT NULL DEFAULT 0,
  focused_sec     INTEGER NOT NULL DEFAULT 0,
  distraction_sec INTEGER NOT NULL DEFAULT 0,
  unknown_sec     INTEGER NOT NULL DEFAULT 0,
  work_sec        INTEGER NOT NULL DEFAULT 0,
  sessions_count  INTEGER NOT NULL DEFAULT 0,
  avg_focus       REAL NOT NULL DEFAULT 0,
  data_version    INTEGER NOT NULL DEFAULT 1,
  updated_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
  id            TEXT PRIMARY KEY,
  kind          TEXT NOT NULL CHECK (kind IN ('daily','weekly')),
  period_key    TEXT NOT NULL,
  period_start  INTEGER NOT NULL,
  period_end    INTEGER NOT NULL,
  payload_json  TEXT NOT NULL,
  narrative     TEXT NOT NULL DEFAULT '',
  model         TEXT NOT NULL DEFAULT '',
  data_version  INTEGER NOT NULL DEFAULT 1,
  version       INTEGER NOT NULL DEFAULT 1,
  generated_at  INTEGER NOT NULL,
  UNIQUE (kind, period_key, version)
);
CREATE INDEX IF NOT EXISTS idx_reports_period ON reports(kind, period_key, version DESC);

CREATE TABLE IF NOT EXISTS daily_recaps (
  id            TEXT PRIMARY KEY,
  day           TEXT NOT NULL,
  payload_json  TEXT NOT NULL,
  model         TEXT NOT NULL DEFAULT '',
  generated_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_daily_recaps_day ON daily_recaps(day, generated_at DESC);

CREATE TABLE IF NOT EXISTS app_state (
  key         TEXT PRIMARY KEY,
  value_json  TEXT NOT NULL,
  updated_at  INTEGER NOT NULL
);
"""


def now_ms() -> int:
    return int(dt.datetime.now().timestamp() * 1000)


def day_of(ts_ms: int) -> str:
    return dt.datetime.fromtimestamp(ts_ms / 1000).astimezone().strftime("%Y-%m-%d")


def day_bounds(day: str) -> tuple[int, int]:
    start = dt.datetime.strptime(day, "%Y-%m-%d").astimezone()
    end = start + dt.timedelta(days=1)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def add_days(day: str, n: int) -> str:
    d = dt.datetime.strptime(day, "%Y-%m-%d").date() + dt.timedelta(days=n)
    return d.isoformat()


def week_start(day: str) -> str:
    d = dt.date.fromisoformat(day)
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def week_key(day: str) -> str:
    d = dt.date.fromisoformat(week_start(day))
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _rows(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


class Database:
    """Single writer, WAL SQLite access layer.

    All application writes happen on the Qt main thread. Read queries from UI
    pages also run there; they are indexed and intentionally small. Long file
    operations are the only work moved off-thread.
    """

    def __init__(self, paths: AppPaths):
        self.paths = paths
        self.paths.ensure()
        self._lock = threading.RLock()
        self._closed = False
        self.conn = sqlite3.connect(
            str(paths.db), timeout=5.0, isolation_level=None, check_same_thread=False
        )
        self.conn.row_factory = sqlite3.Row
        self._configure()
        self._migrate()
        self._seed()

    def _configure(self) -> None:
        c = self.conn
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=5000")
        c.execute("PRAGMA temp_store=MEMORY")
        c.execute("PRAGMA cache_size=-8192")
        c.execute("PRAGMA mmap_size=33554432")
        c.execute("PRAGMA wal_autocheckpoint=500")
        c.execute("PRAGMA journal_size_limit=67108864")

    def _migrate(self) -> None:
        version = 0
        try:
            row = self.conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
            version = int(row["v"] or 0) if row else 0
        except sqlite3.DatabaseError:
            version = 0

        if self.paths.db.exists() and self.paths.db.stat().st_size > 0 and version < SCHEMA_VERSION:
            backup = self.paths.backups / f"pre-migrate-v{version or 0}-{now_ms()}.db"
            try:
                self.conn.execute("VACUUM INTO ?", (str(backup),))
                log.info("Pre-migration backup created: %s", backup.name)
            except sqlite3.Error as exc:
                log.warning("Pre-migration backup failed: %s", exc)
                if version:
                    raise

        if version < SCHEMA_VERSION:
            with self._lock:
                # executescript() manages its own transaction. The schema is
                # idempotent, and the version marker is written only after all
                # statements have been accepted by SQLite.
                self.conn.executescript(SCHEMA)
                columns = {r[1] for r in self.conn.execute("PRAGMA table_info(capture_samples)")}
                if "sample_sec" not in columns:
                    self.conn.execute("ALTER TABLE capture_samples ADD COLUMN sample_sec INTEGER DEFAULT 0")
                self.conn.execute(
                    "INSERT OR REPLACE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, now_ms()),
                )

    def _seed(self) -> None:
        ts = now_ms()
        subjects = [
            ("subj-math", "数学", "#146C5A"),
            ("subj-english", "英语", "#4D6BFE"),
            ("subj-cs", "计算机", "#8A5A2B"),
            ("subj-product", "产品设计", "#B87A2A"),
            ("subj-reading", "阅读", "#6B5BD2"),
            ("subj-other", "其他", "#7A817C"),
        ]
        rules = [
            ("rule-password", "app", r"1Password|Bitwarden|KeePass|LastPass|密码管理器", "security", "pause", "密码管理器"),
            ("rule-bank", "title", r"银行|网银|支付|支付宝|微信支付|银行卡", "finance", "pause", "金融页面"),
            ("rule-incognito", "title", r"无痕|隐私浏览|InPrivate|Incognito|隐私模式", "privacy", "pause", "私密浏览"),
            ("rule-chat", "app", r"^WeChat$|^QQ$|Telegram|Discord", "social", "flag", "聊天应用只记录元数据"),
            ("rule-video", "title", r"bilibili|哔哩哔哩|抖音|YouTube", "media", "flag", "视频平台交给 AI 判断"),
            ("rule-desktoppet", "title", r"桌宠|桌面宠物|dsh-pet|desktop\s*pet|shimeji|live2d|bongo\s*cat|desktop\s*goose", "other", "pause", "桌面宠物/桌宠窗口不采集"),
        ]
        with self._lock:
            self.conn.execute("BEGIN")
            try:
                for sid, name, color in subjects:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO subjects(id,name,color,created_at) VALUES (?,?,?,?)",
                        (sid, name, color, ts),
                    )
                for rid, mt, pattern, category, action, note in rules:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO app_rules(id,match_type,pattern,category,action,note,created_at)"
                        " VALUES (?,?,?,?,?,?,?)",
                        (rid, mt, pattern, category, action, note, ts),
                    )
                self.conn.execute(
                    "INSERT OR IGNORE INTO settings(key,value_json,updated_at) VALUES ('app.version','\"1.0.5\"',?)",
                    (ts,),
                )
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise

    # ------------------------------------------------------------------ basics
    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except Exception:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.conn.execute(sql, params)

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return _rows(self.conn.execute(sql, params).fetchall())

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        with self._lock:
            return _row(self.conn.execute(sql, params).fetchone())

    def scalar(self, sql: str, params: Sequence[Any] = (), default: Any = 0) -> Any:
        row = self.query_one(sql, params)
        if not row:
            return default
        value = next(iter(row.values()), default)
        return default if value is None else value

    # ------------------------------------------------------------------ settings
    def setting(self, key: str, default: Any = None) -> Any:
        if self._closed:
            return DEFAULTS.get(key, default)
        row = self.query_one("SELECT value_json FROM settings WHERE key=?", (key,))
        if not row:
            return DEFAULTS.get(key, default)
        try:
            import json

            value = json.loads(row["value_json"])
        except Exception:
            value = DEFAULTS.get(key, default)
        return coerce(key, value)

    def set_setting(self, key: str, value: Any) -> None:
        import json

        value = validate(key, value)
        with self._lock:
            self.conn.execute(
                "INSERT INTO settings(key,value_json,updated_at) VALUES (?,?,?)"
                " ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
                (key, json.dumps(value, ensure_ascii=False), now_ms()),
            )

    def set_settings(self, values: dict[str, Any]) -> None:
        import json

        ts = now_ms()
        with self.tx() as c:
            for key, value in values.items():
                value = validate(key, value)
                c.execute(
                    "INSERT INTO settings(key,value_json,updated_at) VALUES (?,?,?)"
                    " ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
                    (key, json.dumps(value, ensure_ascii=False), ts),
                )

    def settings_all(self) -> dict[str, Any]:
        import json

        result = dict(DEFAULTS)
        for row in self.query("SELECT key,value_json FROM settings"):
            try:
                result[row["key"]] = json.loads(row["value_json"])
            except Exception:
                pass
        return result

    # ------------------------------------------------------------------ app state
    def state(self, key: str, default: Any = None) -> Any:
        import json

        row = self.query_one("SELECT value_json FROM app_state WHERE key=?", (key,))
        if not row:
            return default
        try:
            return json.loads(row["value_json"])
        except Exception:
            return default

    def set_state(self, key: str, value: Any) -> None:
        import json

        with self._lock:
            self.conn.execute(
                "INSERT INTO app_state(key,value_json,updated_at) VALUES (?,?,?)"
                " ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
                (key, json.dumps(value, ensure_ascii=False), now_ms()),
            )

    # ------------------------------------------------------------------ rules/subjects
    def rules(self, enabled_only: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM app_rules"
        if enabled_only:
            sql += " WHERE enabled=1"
        sql += " ORDER BY match_type, pattern"
        return self.query(sql)

    def add_rule(self, match_type: str, pattern: str, action: str, category: str = "other", note: str = "") -> str:
        rid = "rule-" + uuid.uuid4().hex[:12]
        self.execute(
            "INSERT INTO app_rules(id,match_type,pattern,category,action,note,created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (rid, match_type, pattern, category, action, note, now_ms()),
        )
        return rid

    def update_rule(self, rid: str, **fields: Any) -> None:
        allowed = {k: v for k, v in fields.items() if k in {"match_type", "pattern", "category", "action", "enabled", "note"}}
        if not allowed:
            return
        assignments = ", ".join(f"{k}=?" for k in allowed)
        self.execute(f"UPDATE app_rules SET {assignments} WHERE id=?", (*allowed.values(), rid))

    def delete_rule(self, rid: str) -> None:
        self.execute("DELETE FROM app_rules WHERE id=?", (rid,))

    def subjects(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM subjects WHERE is_archived=0 ORDER BY name")

    def ensure_subject(self, name: str) -> str:
        name = (name or "").strip()[:40]
        if not name or name.lower() == "unknown":
            return "subj-other"
        row = self.query_one("SELECT id FROM subjects WHERE name=?", (name,))
        if row:
            return str(row["id"])
        sid = "subj-" + uuid.uuid4().hex[:10]
        self.execute(
            "INSERT INTO subjects(id,name,color,created_at) VALUES (?,?,?,?)",
            (sid, name, "#7A817C", now_ms()),
        )
        return sid

    # ------------------------------------------------------------------ samples
    def insert_sample(self, s: dict[str, Any]) -> None:
        self.execute(
            """INSERT INTO capture_samples(
                id,captured_at,local_day,app_name,process_name,exe_path,window_title,url_host,
                window_rect_json,monitor_id,capture_mode,fullscreen,file_path,thumb_path,width,height,
                phash,ocr_text,ocr_confidence,capture_status,is_private,gap_before_ms,created_at,sample_sec
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                s["id"], s["captured_at"], s["local_day"], s.get("app_name", ""),
                s.get("process_name", ""), s.get("exe_path", ""), s.get("window_title", ""),
                s.get("url_host", ""), s.get("window_rect_json", "{}"), s.get("monitor_id", ""),
                s.get("capture_mode", "window"), int(bool(s.get("fullscreen", 0))),
                s.get("file_path"), s.get("thumb_path"), int(s.get("width", 0)), int(s.get("height", 0)),
                s.get("phash", ""), s.get("ocr_text", "")[:4000], float(s.get("ocr_confidence", 0)),
                s.get("capture_status", "ok"), int(bool(s.get("is_private", 0))),
                int(s.get("gap_before_ms", 0)), now_ms(), int(s.get("sample_sec") or self.setting("monitor.interval_sec", 30)),
            ),
        )

    def last_sample(self) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM capture_samples ORDER BY captured_at DESC LIMIT 1")

    def samples_between(self, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM capture_samples WHERE captured_at>=? AND captured_at<? ORDER BY captured_at",
            (start_ms, end_ms),
        )

    def samples_with_files(self, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM capture_samples WHERE captured_at>=? AND captured_at<? AND file_path IS NOT NULL"
            " ORDER BY captured_at",
            (start_ms, end_ms),
        )

    def sample(self, sample_id: str) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM capture_samples WHERE id=?", (sample_id,))

    def recent_samples(self, limit: int = 6) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM capture_samples WHERE capture_status='ok' ORDER BY captured_at DESC LIMIT ?",
            (limit,),
        )

    def recent_samples_with_thumbs(self, limit: int = 6) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM capture_samples WHERE capture_status='ok' AND thumb_path IS NOT NULL"
            " AND thumb_path!='' ORDER BY captured_at DESC LIMIT ?",
            (limit,),
        )

    def samples_for_day(self, day: str, limit: int = 1000) -> list[dict[str, Any]]:
        start, end = day_bounds(day)
        return self.query(
            "SELECT * FROM capture_samples WHERE captured_at>=? AND captured_at<? ORDER BY captured_at LIMIT ?",
            (start, end, limit),
        )

    def screen_seconds(self, day: str, interval_sec: int | None = None) -> int:
        start, end = day_bounds(day)
        rows = self.query(
            "SELECT captured_at,sample_sec FROM capture_samples WHERE captured_at>=? AND captured_at<? "
            "AND capture_status='ok' ORDER BY captured_at", (start, end))
        fallback = int(interval_sec or self.setting("monitor.interval_sec", 30))
        limit = min(end, now_ms())
        total = 0
        for i, row in enumerate(rows):
            stop = min(limit, rows[i+1]["captured_at"]) if i+1 < len(rows) else limit
            period = interval_sec or row["sample_sec"] or fallback
            total += max(0, min(stop-row["captured_at"], period*1000))
        return total // 1000

    def insert_segment(self, s: dict[str, Any], frames: Sequence[tuple[str, int, str]] = ()) -> None:
        with self.tx() as c:
            c.execute(
                """INSERT INTO analysis_segments(
                    id,started_at,ended_at,local_day,app_name,window_title,window_key,status,
                    activity_type,subject_raw,topic,focus_score,engagement,confidence,summary,
                    evidence_json,distractions_json,is_sensitive,suggested_subject,prompt_version,
                    model,analysis_origin,raw_response,error_code,error_message,attempt_count,
                    input_tokens,output_tokens,latency_ms,foreground_sec,idle_sec,window_switches,
                    keyframe_paths_json,upload_bytes,uploaded_frames,uploaded_at,preview_approved,
                    created_at,updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    s["id"], s["started_at"], s["ended_at"], s["local_day"], s.get("app_name", ""),
                    s.get("window_title", ""), s.get("window_key", ""), s.get("status", "queued"),
                    s.get("activity_type", "unknown"), s.get("subject_raw", "unknown"), s.get("topic", ""),
                    int(s.get("focus_score", 0)), s.get("engagement", "unknown"),
                    float(s.get("confidence", 0)), s.get("summary", ""), s.get("evidence_json", "[]"),
                    s.get("distractions_json", "[]"), int(bool(s.get("is_sensitive", 0))),
                    s.get("suggested_subject", ""), s.get("prompt_version", ""), s.get("model", ""),
                    s.get("analysis_origin", "api"), s.get("raw_response"), s.get("error_code"),
                    s.get("error_message"), int(s.get("attempt_count", 0)), int(s.get("input_tokens", 0)),
                    int(s.get("output_tokens", 0)), int(s.get("latency_ms", 0)),
                    int(s.get("foreground_sec", 0)), int(s.get("idle_sec", 0)),
                    int(s.get("window_switches", 0)), s.get("keyframe_paths_json", "[]"),
                    int(s.get("upload_bytes", 0)), int(s.get("uploaded_frames", 0)),
                    int(s.get("uploaded_at", 0)), int(s.get("preview_approved", 0)),
                    now_ms(), now_ms(),
                ),
            )
            for sample_id, ord_, role in frames:
                c.execute(
                    "INSERT OR IGNORE INTO segment_frames(segment_id,sample_id,ord,role) VALUES (?,?,?,?)",
                    (s["id"], sample_id, ord_, role),
                )

    def segment(self, segment_id: str) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM analysis_segments WHERE id=?", (segment_id,))

    def segments_between(self, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM analysis_segments WHERE started_at<? AND ended_at>? ORDER BY started_at",
            (end_ms, start_ms),
        )

    def segments_for_day(self, day: str) -> list[dict[str, Any]]:
        start, end = day_bounds(day)
        return self.query(
            "SELECT * FROM analysis_segments WHERE local_day=? AND started_at>=? AND started_at<?"
            " ORDER BY started_at",
            (day, start, end),
        )

    def analyzed_segments_for_day(self, day: str) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM analysis_segments WHERE local_day=? AND status IN ('success','inherited')"
            " ORDER BY started_at",
            (day,),
        )

    def recent_segments(self, limit: int = 8) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM analysis_segments ORDER BY started_at DESC LIMIT ?", (limit,)
        )

    def previous_segment(self, before_ms: int) -> dict[str, Any] | None:
        return self.query_one(
            "SELECT * FROM analysis_segments WHERE ended_at<=? AND status IN ('success','inherited')"
            " ORDER BY ended_at DESC LIMIT 1",
            (before_ms,),
        )

    def segment_frames(self, segment_id: str) -> list[dict[str, Any]]:
        return self.query(
            "SELECT sf.*, s.captured_at, s.file_path, s.thumb_path, s.app_name, s.window_title, s.phash"
            " FROM segment_frames sf JOIN capture_samples s ON s.id=sf.sample_id"
            " WHERE sf.segment_id=? ORDER BY sf.ord",
            (segment_id,),
        )

    def update_segment(self, segment_id: str, **fields: Any) -> None:
        allowed = {
            "status", "activity_type", "subject_raw", "topic", "focus_score", "engagement",
            "confidence", "summary", "evidence_json", "distractions_json", "is_sensitive",
            "suggested_subject", "prompt_version", "model", "analysis_origin", "raw_response",
            "error_code", "error_message", "attempt_count", "input_tokens", "output_tokens",
            "latency_ms", "keyframe_paths_json", "upload_bytes", "uploaded_frames", "uploaded_at",
            "preview_approved", "subject_id", "started_at", "ended_at", "foreground_sec", "idle_sec", "window_switches",
        }
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return
        fields["updated_at"] = now_ms()
        assignments = ", ".join(f"{k}=?" for k in fields)
        self.execute(f"UPDATE analysis_segments SET {assignments} WHERE id=?", (*fields.values(), segment_id))

    def complete_segment(
        self,
        segment_id: str,
        job_id: str,
        result: dict[str, Any],
        usage: dict[str, Any],
        uploaded_frames: int,
        upload_bytes: int,
        keyframe_paths_json: str,
        audit_detail: dict[str, Any],
    ) -> None:
        import json

        ts = now_ms()
        with self.tx() as c:
            c.execute(
                """UPDATE analysis_segments SET status=?, activity_type=?, subject_raw=?, topic=?,
                   focus_score=?, engagement=?, confidence=?, summary=?, evidence_json=?,
                   distractions_json=?, is_sensitive=?, suggested_subject=?, prompt_version=?, model=?,
                   analysis_origin=?, raw_response=?, error_code=NULL, error_message=NULL,
                   input_tokens=?, output_tokens=?, latency_ms=?, keyframe_paths_json=?,
                   upload_bytes=?, uploaded_frames=?, uploaded_at=?, updated_at=? WHERE id=?""",
                (
                    result["status"], result["activity_type"], result["subject_raw"], result["topic"],
                    result["focus_score"], result["engagement"], result["confidence"], result["summary"],
                    json.dumps(result["evidence"], ensure_ascii=False),
                    json.dumps(result["distractions"], ensure_ascii=False),
                    int(bool(result["is_sensitive"])), result.get("suggested_subject", ""),
                    result["prompt_version"], result["model"], "api", result.get("raw_response", "")[:262144],
                    int(result.get("input_tokens", 0)), int(result.get("output_tokens", 0)),
                    int(result.get("latency_ms", 0)), keyframe_paths_json, int(upload_bytes),
                    int(uploaded_frames), ts if uploaded_frames else 0, ts, segment_id,
                ),
            )
            c.execute(
                """INSERT INTO api_usage(id,requested_at,model,request_kind,segment_id,image_count,
                   input_tokens,output_tokens,estimated_cost_micros,latency_ms,http_status,status,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    uuid.uuid4().hex, ts, usage.get("model", ""), "segment", segment_id,
                    int(uploaded_frames), int(usage.get("input_tokens", 0)),
                    int(usage.get("output_tokens", 0)), int(usage.get("estimated_cost_micros", 0)),
                    int(usage.get("latency_ms", 0)), usage.get("http_status", 200),
                    "success", ts,
                ),
            )
            c.execute(
                "UPDATE analysis_jobs SET status='success', updated_at=?, last_error=NULL WHERE id=?",
                (ts, job_id),
            )
            c.execute(
                "INSERT INTO audit_events(id,occurred_at,event_type,detail_json,created_at) VALUES (?,?,?,?,?)",
                (uuid.uuid4().hex, ts, "upload", json.dumps(audit_detail, ensure_ascii=False), ts),
            )

    def mark_segment_skipped(self, segment_id: str, reason: str, job_id: str | None = None) -> None:
        with self.tx() as c:
            c.execute(
                "UPDATE analysis_segments SET status='skipped', error_code=?, error_message=?, updated_at=? WHERE id=?",
                (reason[:80], reason[:500], now_ms(), segment_id),
            )
            if job_id:
                c.execute("UPDATE analysis_jobs SET status='cancelled', updated_at=? WHERE id=?", (now_ms(), job_id))

    # ------------------------------------------------------------------ jobs
    def create_job(
        self,
        kind: str,
        target_id: str,
        idempotency_key: str,
        priority: int = 5,
        max_attempts: int = 4,
    ) -> str:
        job_id = "job-" + uuid.uuid4().hex[:16]
        try:
            self.execute(
                "INSERT INTO analysis_jobs(id,kind,target_id,status,priority,attempts,max_attempts,"
                "next_attempt_at,idempotency_key,created_at,updated_at) VALUES (?,?,?,'queued',?,0,?,0,?,?,?)",
                (job_id, kind, target_id, priority, max_attempts, idempotency_key, now_ms(), now_ms()),
            )
        except sqlite3.IntegrityError:
            row = self.query_one("SELECT id FROM analysis_jobs WHERE idempotency_key=?", (idempotency_key,))
            return str(row["id"]) if row else job_id
        return job_id

    def due_jobs(self, limit: int = 2) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM analysis_jobs WHERE status='queued' AND next_attempt_at<=?"
            " ORDER BY priority ASC, next_attempt_at ASC, created_at ASC LIMIT ?",
            (now_ms(), limit),
        )

    def claim_job(self, job_id: str) -> bool:
        ts = now_ms()
        with self._lock:
            cur = self.conn.execute(
                "UPDATE analysis_jobs SET status='running', attempts=attempts+1, updated_at=?"
                " WHERE id=? AND status='queued'",
                (ts, job_id),
            )
            return cur.rowcount == 1

    def fail_job(
        self,
        job_id: str,
        error: str,
        retryable: bool,
        next_attempt_at: int,
        dead: bool = False,
    ) -> None:
        if dead or not retryable:
            self.execute(
                "UPDATE analysis_jobs SET status=?, last_error=?, updated_at=? WHERE id=?",
                ("dead" if dead else "failed", error[:800], now_ms(), job_id),
            )
            return
        self.execute(
            "UPDATE analysis_jobs SET status='queued', last_error=?, next_attempt_at=?, updated_at=? WHERE id=?",
            (error[:800], next_attempt_at, now_ms(), job_id),
        )

    def job(self, job_id: str) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM analysis_jobs WHERE id=?", (job_id,))

    def requeue_job(self, job_id: str, delay_ms: int = 0) -> None:
        ts = now_ms()
        self.execute(
            "UPDATE analysis_jobs SET status='queued', next_attempt_at=?, updated_at=? WHERE id=? AND status='running'",
            (ts + max(0, delay_ms), ts, job_id),
        )

    def fail_segment(self, segment_id: str, code: str, message: str, *, invalid_json: bool = False) -> None:
        status = "invalid_json" if invalid_json else "failed"
        self.execute(
            "UPDATE analysis_segments SET status=?, error_code=?, error_message=?, updated_at=? WHERE id=?",
            (status, code[:80], message[:500], now_ms(), segment_id),
        )

    def record_usage_error(self, usage: dict[str, Any]) -> None:
        ts = now_ms()
        self.execute(
            "INSERT INTO api_usage(id,requested_at,model,request_kind,segment_id,image_count,"
            "input_tokens,output_tokens,estimated_cost_micros,latency_ms,http_status,status,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                uuid.uuid4().hex, ts, usage.get("model", ""), usage.get("request_kind", "segment"),
                usage.get("segment_id"), int(usage.get("image_count", 0)),
                int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)),
                int(usage.get("estimated_cost_micros", 0)), int(usage.get("latency_ms", 0)),
                usage.get("http_status"), usage.get("status", "error"), ts,
            ),
        )

    def set_segment_subject(self, segment_id: str, subject: str) -> None:
        try:
            sid = self.ensure_subject(subject)
            self.execute(
                "UPDATE analysis_segments SET subject_id=?, subject_raw=?, updated_at=? WHERE id=?",
                (sid, subject[:40], now_ms(), segment_id),
            )
        except Exception:
            pass

    def recent_corrections(self, limit: int = 3) -> list[dict[str, Any]]:
        return self.query(
            "SELECT target_type,target_id,field,old_value,new_value FROM corrections"
            " WHERE created_at>=? ORDER BY created_at DESC LIMIT ?",
            (now_ms() - 30 * 86400_000, limit),
        )

    def queue_counts(self) -> dict[str, int]:
        if self._closed:
            return {}
        rows = self.query("SELECT status, COUNT(*) AS n FROM analysis_jobs GROUP BY status")
        return {r["status"]: int(r["n"]) for r in rows}

    def recover_interrupted_jobs(self) -> int:
        ts = now_ms()
        with self.tx() as c:
            n = c.execute(
                "UPDATE analysis_jobs SET status='queued', next_attempt_at=?, updated_at=?"
                " WHERE status='running'",
                (ts, ts),
            ).rowcount
            c.execute(
                "UPDATE analysis_segments SET status='queued', updated_at=? WHERE status='running'",
                (ts,),
            )
        return int(n)

    def retry_failed_jobs(self, limit: int = 20) -> int:
        ts = now_ms()
        with self.tx() as c:
            rows = c.execute(
                "SELECT id, target_id FROM analysis_jobs WHERE status IN ('failed','dead') ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            for row in rows:
                c.execute(
                    "UPDATE analysis_jobs SET status='queued', attempts=0, next_attempt_at=?, updated_at=?, last_error=NULL WHERE id=?",
                    (ts, ts, row["id"]),
                )
                c.execute(
                    "UPDATE analysis_segments SET status='queued', error_code=NULL, error_message=NULL, updated_at=? WHERE id=?",
                    (ts, row["target_id"]),
                )
        return len(rows)

    # ------------------------------------------------------------------ usage
    def usage_between(self, start_ms: int, end_ms: int) -> dict[str, Any]:
        row = self.query_one(
            "SELECT COUNT(*) AS requests, COALESCE(SUM(input_tokens),0) AS input_tokens,"
            " COALESCE(SUM(output_tokens),0) AS output_tokens, COALESCE(SUM(image_count),0) AS images,"
            " COALESCE(SUM(estimated_cost_micros),0) AS cost_micros"
            " FROM api_usage WHERE requested_at>=? AND requested_at<?",
            (start_ms, end_ms),
        ) or {}
        return dict(row)

    def usage_today(self, day: str | None = None) -> dict[str, Any]:
        day = day or day_of(now_ms())
        start, end = day_bounds(day)
        data = self.usage_between(start, end)
        data["total_tokens"] = int(data.get("input_tokens", 0)) + int(data.get("output_tokens", 0))
        return data

    def latency_percentiles(self, day: str | None = None) -> tuple[int, int, int]:
        start, end = day_bounds(day or day_of(now_ms()))
        rows = self.query(
            "SELECT latency_ms FROM api_usage WHERE requested_at>=? AND requested_at<? AND latency_ms>0"
            " ORDER BY latency_ms",
            (start, end),
        )
        values = [int(r["latency_ms"]) for r in rows]
        if not values:
            return 0, 0, 0

        def pct(p: float) -> int:
            idx = min(len(values) - 1, max(0, int(round((len(values) - 1) * p))))
            return values[idx]

        return int(sum(values) / len(values)), pct(0.5), pct(0.95)

    def usage_days(self, days: int = 7) -> list[dict[str, Any]]:
        today = day_of(now_ms())
        out = []
        for i in range(days - 1, -1, -1):
            day = add_days(today, -i)
            u = self.usage_today(day)
            out.append({"day": day, **u})
        return out

    # ------------------------------------------------------------------ reports
    def save_recap(self, day: str, payload_json: str, model: str) -> None:
        self.execute(
            "INSERT INTO daily_recaps(id,day,payload_json,model,generated_at) VALUES (?,?,?,?,?)",
            ("recap-" + uuid.uuid4().hex[:14], day, payload_json, model, now_ms()),
        )
        self.execute(
            "DELETE FROM daily_recaps WHERE day=? AND id NOT IN ("
            "SELECT id FROM daily_recaps WHERE day=? ORDER BY generated_at DESC LIMIT 12)",
            (day, day),
        )

    def latest_recap(self, day: str) -> dict[str, Any] | None:
        return self.query_one(
            "SELECT * FROM daily_recaps WHERE day=? ORDER BY generated_at DESC LIMIT 1",
            (day,),
        )

    def latest_report(self, kind: str, period_key: str) -> dict[str, Any] | None:
        return self.query_one(
            "SELECT * FROM reports WHERE kind=? AND period_key=? ORDER BY version DESC LIMIT 1",
            (kind, period_key),
        )

    def save_report(
        self,
        kind: str,
        period_key: str,
        period_start: int,
        period_end: int,
        payload_json: str,
        narrative: str,
        model: str,
    ) -> str:
        version = int(
            self.scalar(
                "SELECT COALESCE(MAX(version),0)+1 FROM reports WHERE kind=? AND period_key=?",
                (kind, period_key),
                1,
            )
        )
        report_id = "report-" + uuid.uuid4().hex[:14]
        self.execute(
            "INSERT INTO reports(id,kind,period_key,period_start,period_end,payload_json,narrative,"
            "model,data_version,version,generated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (report_id, kind, period_key, period_start, period_end, payload_json, narrative, model, 1, version, now_ms()),
        )
        # Keep a short history for comparison without letting repeated clicks
        # grow the database indefinitely.
        self.execute(
            "DELETE FROM reports WHERE kind=? AND period_key=? AND version<=?",
            (kind, period_key, version - 12),
        )
        return report_id

    # ------------------------------------------------------------------ audit/corrections
    def audit(self, event_type: str, detail: dict[str, Any] | None = None) -> None:
        import json

        self.execute(
            "INSERT INTO audit_events(id,occurred_at,event_type,detail_json,created_at) VALUES (?,?,?,?,?)",
            (uuid.uuid4().hex, now_ms(), event_type, json.dumps(detail or {}, ensure_ascii=False), now_ms()),
        )

    def audits(self, limit: int = 30) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM audit_events ORDER BY occurred_at DESC LIMIT ?", (limit,))

    def uploads_since(self, start_ms: int) -> dict[str, Any]:
        import json

        rows = self.query(
            "SELECT detail_json FROM audit_events WHERE event_type='upload' AND occurred_at>=?",
            (start_ms,),
        )
        frames = 0
        segments = 0
        for row in rows:
            try:
                data = json.loads(row["detail_json"])
            except Exception:
                continue
            frames += int(data.get("frames", 0))
            segments += 1
        return {"segments": segments, "frames": frames}

    def confirm_segment_as_study(self, segment_id: str) -> None:
        from .services.learning import revise
        revise(self, [segment_id], "study")

    def correct_segment(self, segment_id: str, field: str, value: Any) -> None:
        seg = self.segment(segment_id)
        if not seg:
            return
        if field == "activity_type":
            from .services.learning import revise
            revise(self, [segment_id], value)
            return
        allowed = {"subject_raw", "topic"}
        if field not in allowed:
            return
        old = str(seg.get(field, ""))
        new = str(value)
        with self.tx() as c:
            c.execute(
                "INSERT INTO corrections(id,target_type,target_id,field,old_value,new_value,created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (uuid.uuid4().hex, "segment", segment_id, field, old, new, now_ms()),
            )
            subject_id = None
            if field == "subject_raw":
                subject_id = self.ensure_subject(new)
            if subject_id:
                c.execute(
                    f"UPDATE analysis_segments SET {field}=?, subject_id=?, analysis_origin='manual', updated_at=? WHERE id=?",
                    (new, subject_id, now_ms(), segment_id),
                )
            else:
                c.execute(
                    f"UPDATE analysis_segments SET {field}=?, analysis_origin='manual', updated_at=? WHERE id=?",
                    (new, now_ms(), segment_id),
                )

    # ------------------------------------------------------------------ aggregate views
    def day_view(self, day: str) -> dict[str, Any]:
        start, end = day_bounds(day)
        segments = self.analyzed_segments_for_day(day)
        study = focused = distraction = unknown = work = 0
        entertainment = social = other = 0
        low_confidence = 0
        for seg in segments:
            dur = int(seg.get("foreground_sec") or 0)
            if dur <= 0:
                continue
            activity = seg.get("activity_type") or "unknown"
            conf = float(seg.get("confidence") or 0)
            if conf < 0.55 or activity == "unknown" or bool(seg.get("is_sensitive")):
                unknown += dur
                low_confidence += 1
                continue
            if activity == "study":
                study += dur
                if int(seg.get("focus_score") or 0) >= 70:
                    focused += dur
            elif activity == "work":
                work += dur
            elif activity == "entertainment":
                entertainment += dur
                distraction += dur
            elif activity == "social":
                social += dur
                distraction += dur
            elif activity == "other":
                other += dur
                distraction += dur
            else:
                unknown += dur
        sessions = self.sessions_for_day(day)
        total_screen = self.screen_seconds(day)
        studied_sessions = [s for s in sessions if int(s.get("study_sec") or 0) > 0]
        avg_focus = 0
        if studied_sessions:
            weighted = sum(int(s["focus_score"]) * int(s["study_sec"]) for s in studied_sessions)
            denom = sum(int(s["study_sec"]) for s in studied_sessions)
            avg_focus = int(round(weighted / denom)) if denom else 0
        by_hour = [0] * 24
        for seg in segments:
            if (seg.get("activity_type") == "study" and float(seg.get("confidence") or 0) >= 0.55
                    and not seg.get("is_sensitive")):
                h = dt.datetime.fromtimestamp(int(seg["started_at"]) / 1000).astimezone().hour
                by_hour[h] += int(seg.get("foreground_sec") or 0)
        subjects: dict[str, int] = {}
        for seg in segments:
            if seg.get("activity_type") == "study" and float(seg.get("confidence") or 0) >= 0.55 and not seg.get("is_sensitive"):
                name = (seg.get("subject_raw") or "未分类").strip() or "未分类"
                subjects[name] = subjects.get(name, 0) + int(seg.get("foreground_sec") or 0)
        top_subjects = sorted(subjects.items(), key=lambda kv: kv[1], reverse=True)[:5]
        queue = self.queue_counts()
        return {
            "day": day,
            "start_ms": start,
            "end_ms": end,
            "screen_sec": total_screen,
            "study_sec": study,
            "focused_sec": focused,
            "distraction_sec": distraction,
            "entertainment_sec": entertainment,
            "social_sec": social,
            "other_sec": other,
            "unknown_sec": unknown,
            "work_sec": work,
            "sessions_count": len(studied_sessions),
            "avg_focus": avg_focus,
            "by_hour": by_hour,
            "subjects": top_subjects,
            "low_confidence": low_confidence,
            "segments": segments,
            "sessions": sessions,
            "queue": queue,
        }

    def sessions_for_day(self, day: str) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM study_sessions WHERE local_day=? AND status!='deleted' ORDER BY started_at",
            (day,),
        )

    def sessions_between(self, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM study_sessions WHERE started_at<? AND ended_at>? AND status!='deleted' ORDER BY started_at",
            (end_ms, start_ms),
        )

    def session(self, session_id: str) -> dict[str, Any] | None:
        return self.query_one(
            "SELECT * FROM study_sessions WHERE id=? AND status!='deleted'", (session_id,)
        )

    def session_segments(self, session_id: str) -> list[dict[str, Any]]:
        return self.query(
            "SELECT s.*, ss.ord FROM session_segments ss JOIN analysis_segments s ON s.id=ss.segment_id"
            " WHERE ss.session_id=? ORDER BY ss.ord",
            (session_id,),
        )

    def session_frames(self, session_id: str, limit: int = 6) -> list[dict[str, Any]]:
        return self.query(
            "SELECT DISTINCT s.* FROM session_segments ss"
            " JOIN segment_frames sf ON sf.segment_id=ss.segment_id"
            " JOIN capture_samples s ON s.id=sf.sample_id"
            " WHERE ss.session_id=? AND s.thumb_path IS NOT NULL"
            " ORDER BY s.captured_at DESC LIMIT ?",
            (session_id, limit),
        )

    def recent_sessions(self, limit: int = 5) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM study_sessions WHERE status!='deleted' ORDER BY started_at DESC LIMIT ?",
            (limit,),
        )

    def search_sessions(self, text: str, limit: int = 12) -> list[dict[str, Any]]:
        q = f"%{(text or '').strip()}%"
        return self.query(
            "SELECT * FROM study_sessions WHERE status!='deleted' AND (title LIKE ? OR summary LIKE ?)"
            " ORDER BY started_at DESC LIMIT ?",
            (q, q, limit),
        )

    def week_view(self, any_day: str) -> dict[str, Any]:
        start_day = week_start(any_day)
        days = []
        totals = {
            "study_sec": 0, "focused_sec": 0, "distraction_sec": 0,
            "entertainment_sec": 0, "social_sec": 0, "other_sec": 0,
            "unknown_sec": 0, "work_sec": 0, "screen_sec": 0,
        }
        subjects: dict[str, int] = {}
        interruption_apps: dict[str, int] = {}
        sessions: list[dict[str, Any]] = []
        for i in range(7):
            day = add_days(start_day, i)
            v = self.day_view(day)
            days.append({
                "day": day,
                "study_sec": v["study_sec"],
                "focused_sec": v["focused_sec"],
                "distraction_sec": v["distraction_sec"],
                "entertainment_sec": v["entertainment_sec"],
                "social_sec": v["social_sec"],
                "other_sec": v["other_sec"],
                "unknown_sec": v["unknown_sec"],
                "work_sec": v["work_sec"],
                "screen_sec": v["screen_sec"],
                "sessions_count": v["sessions_count"],
            })
            for key in totals:
                totals[key] += int(v.get(key, 0))
            for name, sec in v["subjects"]:
                subjects[name] = subjects.get(name, 0) + int(sec)
            sessions.extend(v["sessions"])
        seg_start = day_bounds(start_day)[0]
        seg_end = day_bounds(add_days(start_day, 7))[0]
        for seg in self.query(
            "SELECT app_name, foreground_sec FROM analysis_segments WHERE activity_type IN"
            " ('entertainment','social') AND confidence>=0.55 AND started_at>=? AND started_at<?",
            (seg_start, seg_end),
        ):
            app = (seg["app_name"] or "其他").replace(".exe", "")
            interruption_apps[app] = interruption_apps.get(app, 0) + int(seg["foreground_sec"] or 0)
        prev_start = day_bounds(add_days(start_day, -7))[0]
        prev_end = day_bounds(start_day)[0]
        prev_study = sum(
            int(s["study_sec"] or 0)
            for s in self.sessions_between(prev_start, prev_end)
        )
        return {
            "week_start": start_day,
            "week_key": week_key(any_day),
            "days": days,
            "sessions": sorted(sessions, key=lambda s: int(s["study_sec"]), reverse=True)[:5],
            "totals": totals,
            "subjects": sorted(subjects.items(), key=lambda kv: kv[1], reverse=True)[:6],
            "interruption_apps": sorted(interruption_apps.items(), key=lambda kv: kv[1], reverse=True)[:5],
            "prev_study_sec": prev_study,
            "avg_focus": int(round(sum(int(s["focus_score"]) * int(s["study_sec"]) for s in sessions) /
                                   max(1, sum(int(s["study_sec"]) for s in sessions)))),
        }

    def daily_rollup(self, day: str) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM daily_rollups WHERE local_day=?", (day,))

    # ------------------------------------------------------------------ maintenance
    def storage_stats(self) -> dict[str, int]:
        def dir_size(path: Path) -> int:
            total = 0
            if not path.exists():
                return 0
            for root, _dirs, files in os.walk(path):
                for name in files:
                    try:
                        total += (Path(root) / name).stat().st_size
                    except OSError:
                        pass
            return total

        return {
            "raw_frames": dir_size(self.paths.frames),
            "keyframes": dir_size(self.paths.keyframes),
            "thumbs": dir_size(self.paths.thumbs),
            "database": self.paths.db.stat().st_size if self.paths.db.exists() else 0,
            "exports": dir_size(self.paths.exports),
            "logs": dir_size(self.paths.logs),
        }

    def table_counts(self) -> dict[str, int]:
        if self._closed:
            return {}
        out = {}
        for table in (
            "capture_samples", "analysis_segments", "study_sessions", "analysis_jobs",
            "api_usage", "audit_events", "reports", "practice", "goals", "study_notes", "revisions", "nudges", "tasks", "focus_runs", "journal",
        ):
            out[table] = int(self.scalar(f"SELECT COUNT(*) FROM {table}", (), 0))
        return out

    def backup_to(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.conn.execute("VACUUM INTO ?", (str(path),))
        self.audit("backup", {"path": path.name})
        return path

    def optimize(self) -> None:
        try:
            self.conn.execute("PRAGMA optimize")
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.conn.execute("PRAGMA shrink_memory")
        except sqlite3.Error as exc:
            log.warning("SQLite optimize failed: %s", exc)

    def integrity_check(self) -> str:
        try:
            row = self.conn.execute("PRAGMA quick_check").fetchone()
            return str(row[0]) if row else "unknown"
        except sqlite3.Error as exc:
            return f"error: {exc}"

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            with self._lock:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                self.conn.close()
        except Exception:
            log.exception("Error while closing database")

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
