from __future__ import annotations

import json
import os
from pathlib import Path


def locator_path() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "StudyTrace" / "location.json"
    return Path.home() / ".studytrace-location.json"


def read_data_root() -> Path | None:
    path = locator_path()
    try:
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        raw = str(data.get("root", "")).strip()
        if not raw:
            return None
        root = Path(raw).expanduser()
        if not root.is_absolute():
            return None
        # If an external drive is disconnected, do not silently create an empty
        # database there and make the user think history was lost. Fall back to
        # the normal local root until the configured volume is available.
        if not root.exists():
            return None
        return root.resolve()
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def write_data_root(root: Path) -> None:
    path = locator_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"root": str(root.resolve()), "updated_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds")}
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def clear_data_root() -> None:
    try:
        locator_path().unlink(missing_ok=True)
    except OSError:
        pass
