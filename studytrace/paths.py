from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def application_dir() -> Path:
    if _is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def is_portable() -> bool:
    return (application_dir() / "portable.flag").exists()


def default_root() -> Path:
    """Return the data root.

    Priority:
      1. STUDYTRACE_HOME (portable/testing)
      2. portable.flag next to the executable -> <exe dir>/StudyTraceData
      3. user-chosen location from %APPDATA%/StudyTrace/location.json
      4. %LOCALAPPDATA%/StudyTrace
    """
    override = os.environ.get("STUDYTRACE_HOME", "").strip()
    if override:
        return Path(override).expanduser().resolve()

    base = application_dir()
    if (base / "portable.flag").exists():
        return base / "StudyTraceData"

    from .location import read_data_root

    custom = read_data_root()
    if custom is not None:
        return custom

    local = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if local:
        return Path(local) / "StudyTrace"
    return Path.home() / ".studytrace"


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @classmethod
    def default(cls) -> "AppPaths":
        return cls(default_root())

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def db(self) -> Path:
        return self.data / "studytrace.db"

    @property
    def frames(self) -> Path:
        return self.root / "frames"

    @property
    def keyframes(self) -> Path:
        return self.root / "keyframes"

    @property
    def thumbs(self) -> Path:
        return self.root / "thumbs"

    @property
    def exports(self) -> Path:
        return self.root / "exports"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def tmp(self) -> Path:
        return self.root / "tmp"

    @property
    def trash(self) -> Path:
        return self.root / "trash"

    @property
    def secrets(self) -> Path:
        return self.root / "secrets.bin"

    @property
    def config_file(self) -> Path:
        return self.root / "config.json"

    @property
    def crash_marker(self) -> Path:
        return self.root / "running.marker"

    def ensure(self) -> None:
        for p in (
            self.root,
            self.data,
            self.frames,
            self.keyframes,
            self.thumbs,
            self.exports,
            self.logs,
            self.backups,
            self.tmp,
            self.trash,
        ):
            p.mkdir(parents=True, exist_ok=True)

    def relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root.resolve()).as_posix()

    def resolve_safe(self, relative: str | None) -> Path | None:
        """Resolve a DB-stored relative path and guarantee it stays in the root."""
        if not relative:
            return None
        try:
            candidate = (self.root / relative).resolve()
            candidate.relative_to(self.root.resolve())
            return candidate
        except (ValueError, OSError):
            return None

    def day_dir(self, base: Path, ts_ms: int) -> Path:
        import datetime as _dt

        d = _dt.datetime.fromtimestamp(ts_ms / 1000)
        return base / f"{d:%Y}" / f"{d:%m}" / f"{d:%d}"
