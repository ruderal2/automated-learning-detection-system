from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal

from .. import win32
from ..db import Database

log = logging.getLogger(__name__)


class AutostartService(QObject):
    changed = Signal(bool)

    def __init__(self, db: Database, parent: QObject | None = None):
        super().__init__(parent)
        self.db = db
        self._enabled = bool(db.setting("app.autostart", False))

    @property
    def enabled(self) -> bool:
        return self._enabled

    def apply_saved(self) -> None:
        if self._enabled:
            win32.set_autostart(True)

    def set_enabled(self, enabled: bool) -> bool:
        ok = win32.set_autostart(bool(enabled))
        if ok:
            self._enabled = bool(enabled)
            self.db.set_setting("app.autostart", bool(enabled))
            self.db.audit("autostart", {"enabled": bool(enabled)})
            self.changed.emit(self._enabled)
        return ok
