"""Manual focus timer, independent of screenshots and measured study duration."""

import time
from PySide6.QtCore import QObject, QTimer, Signal
from ..db import now_ms, day_of


class FocusTimer(QObject):
    changed = Signal()
    finished = Signal(str)

    def __init__(self, db, clock=time.monotonic):
        super().__init__()
        self.db = db
        self.clock = clock
        self.ticker = QTimer(self)
        self.ticker.setInterval(500)
        self.ticker.timeout.connect(self.tick)
        self.row = db.query_one("SELECT * FROM focus_runs WHERE status='paused' ORDER BY id DESC LIMIT 1")
        self.running = False
        self.anchor = 0.0
        self.last_saved = 0
        self.pending_task = None

    def elapsed(self):
        if not self.row:
            return 0
        delta = int(self.clock() - self.anchor) if self.running else 0
        return min(self.row["duration"], self.row["elapsed"] + max(0, delta))

    def remaining(self):
        return self.row["duration"] - self.elapsed() if self.row else 0

    def display(self):
        m, s = divmod(self.remaining(), 60)
        return f"{m:02}:{s:02}"

    def start(self, minutes, task_id=None, kind="focus"):
        if self.row or not 1 <= minutes <= 180 or kind not in ("focus", "break"):
            raise ValueError("请先结束当前计时，再开始新的一轮")
        sid = self.db.execute(
            "INSERT INTO focus_runs(day,task_id,kind,duration) VALUES(?,?,?,?)",
            (day_of(now_ms()), task_id, kind, minutes * 60),
        ).lastrowid
        self.row = self.db.query_one("SELECT * FROM focus_runs WHERE id=?", (sid,))
        if kind == "focus":
            self.pending_task = None
        self.resume()

    def resume(self):
        if not self.row or self.running:
            return
        self.anchor = self.clock()
        self.last_saved = self.row["elapsed"]
        self.running = True
        self.ticker.start()
        self.changed.emit()

    def reset(self):
        self.running = False
        self.row = None
        self.ticker.stop()
        self.changed.emit()

    def reconcile(self):
        if self.row and not self.db.scalar(
            "SELECT 1 FROM focus_runs WHERE id=? AND status='paused'", (self.row["id"],)
        ):
            self.reset()

    def tick(self):
        if not self.running:
            return
        elapsed = self.elapsed()
        if elapsed >= self.row["duration"]:
            msg = (
                "专注时间到，可以休息一下。" if self.row["kind"] == "focus" else "休息结束，可以开始下一轮。"
            )
            updated = self.db.execute(
                "UPDATE focus_runs SET status='done',day=?,elapsed=duration WHERE id=? AND status='paused'",
                (day_of(now_ms()), self.row["id"]),
            ).rowcount
            if updated and self.row["kind"] == "focus":
                self.pending_task = self.row["task_id"]
            self.reset()
            if updated:
                self.finished.emit(msg)
            return
        if elapsed - self.last_saved >= 10:
            if not self.db.execute(
                "UPDATE focus_runs SET elapsed=? WHERE id=?", (elapsed, self.row["id"])
            ).rowcount:
                self.reset()
                return
            self.last_saved = elapsed
        self.changed.emit()

    def pause(self):
        if not self.running:
            return
        if not self.remaining():
            self.tick()
            return
        self.row["elapsed"] = self.elapsed()
        self.ticker.stop()
        self.running = False
        self.db.execute("UPDATE focus_runs SET elapsed=? WHERE id=?", (self.row["elapsed"], self.row["id"]))
        self.changed.emit()

    def cancel(self):
        if self.row:
            self.db.execute("DELETE FROM focus_runs WHERE id=? AND status='paused'", (self.row["id"],))
            self.reset()

    def today(self):
        return self.db.query_one(
            """SELECT COUNT(*) rounds,COALESCE(SUM(elapsed),0) seconds FROM focus_runs
            WHERE day=? AND status='done' AND kind='focus'""",
            (day_of(now_ms()),),
        )
