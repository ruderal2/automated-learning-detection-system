from __future__ import annotations

from pathlib import Path


def test_location_round_trip_and_default_root(monkeypatch, tmp_path):
    from studytrace import location, paths

    appdata = tmp_path / "roaming"
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.delenv("STUDYTRACE_HOME", raising=False)
    target = tmp_path / "moved-data"
    target.mkdir()
    location.write_data_root(target)
    assert location.read_data_root() == target.resolve()
    assert paths.default_root() == target.resolve()
    location.clear_data_root()
    assert location.read_data_root() is None
