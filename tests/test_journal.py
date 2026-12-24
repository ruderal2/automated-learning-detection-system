import pytest
from studytrace.ui.journal import JournalDialog, save_entry
from studytrace.services.retention import RetentionService


def test_journal(db, paths):
    day = "2026-12-31"
    save_entry(db, day, "复习", "", "练习", 20)
    save_entry(db, day, "实验", "为什么", "练习", 40)
    assert db.table_counts()["journal"] == 1
    assert db.scalar("SELECT wins FROM journal") == "实验"
    assert db.query("SELECT day, minutes FROM tasks") == [{"day": "2027-01-01", "minutes": 20}]
    service = RetentionService(db, paths)
    service.delete_day(day)
    assert not db.table_counts()["journal"] and db.table_counts()["tasks"]
    save_entry(db, day, "复习", "", "")
    service.delete_all_data()
    assert not db.table_counts()["journal"]


def test_journal_dialog(db, qapp):
    day = "2026-12-17"
    dlg = JournalDialog(db, day)
    dlg.wins.setPlainText("积分")
    dlg.schedule.setChecked(True)
    dlg.save()
    assert not dlg.result() and not db.table_counts()["journal"]
    dlg.step.setText("换元练习")
    dlg.save()
    assert dlg.result() and db.table_counts()["tasks"] == 1
    assert JournalDialog(db, day).wins.toPlainText() == "积分"
    with pytest.raises(ValueError):
        save_entry(db, day, " " * 5, "", "")
    assert db.scalar("SELECT wins FROM journal") == "积分"
