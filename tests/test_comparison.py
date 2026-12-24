from studytrace.services.comparison import compare_weeks, columns, export_comparison
from studytrace.db import day_bounds
from conftest import _make_segment


def test_same_days(db, paths):
    today = "2026-12-17"
    for day in ("2026-12-10", "2026-12-11", "2026-12-17"):
        _make_segment(db, paths, start_ms=day_bounds(day)[0] + 7200000, frames=False)
    db.execute("INSERT INTO journal VALUES(?, '个人内容', '', '')", (today,))
    db.execute("INSERT INTO tasks(day,title,minutes) VALUES('2026-12-18','保密',20)")
    db.execute(
        "INSERT INTO focus_runs(day,kind,duration,elapsed,status) VALUES(?,'focus',120,120,'done')", (today,)
    )
    a, b = compare_weeks(db, "2026-12-14", today)
    assert a["study"] == b["study"] == 300
    assert a["manual"] == 120 and b["manual"] == 0
    assert a["journal"] == 1 and b["journal"] == 0
    assert a["days"] == b["days"] == 4 and b["end"] == "2026-12-10"
    assert columns(a)[3:5] == ("—", "—")
    data = export_comparison([a, b]).decode("utf-8-sig")
    assert "个人内容" not in data and len(data.splitlines()) == 3
    historical, _ = compare_weeks(db, "2026-12-08", today)
    assert historical["days"] == 7 and historical["study"] == 600


def test_monday_and_year(db):
    a, b = compare_weeks(db, "2027-01-04", "2027-01-04")
    assert a["days"] == b["days"] == 1 and b["end"] == "2026-12-28"
