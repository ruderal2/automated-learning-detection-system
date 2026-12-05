from __future__ import annotations

import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

REDACT_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+"),
    re.compile(r"(?i)(api[_-]?key|token|secret)\s*[:=]\s*[\"']?[^\s,\"']+"),
    re.compile(r"data:image/[^;]+;base64,[A-Za-z0-9+/=]+"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
]


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        for pattern in REDACT_PATTERNS:
            message = pattern.sub("[REDACTED]", message)
        record.msg = message
        record.args = ()
        if record.exc_text:
            for pattern in REDACT_PATTERNS:
                record.exc_text = pattern.sub("[REDACTED]", record.exc_text)
        return True


def configure_logging(paths, verbose: bool = False) -> Path:
    paths.ensure()
    log_path = paths.logs / "studytrace.log"
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    fmt = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    file_handler = RotatingFileHandler(
        log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    file_handler.addFilter(RedactionFilter())
    root.addHandler(file_handler)

    if not getattr(sys, "frozen", False) or os.environ.get("STUDYTRACE_CONSOLE"):
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(fmt)
        console.addFilter(RedactionFilter())
        root.addHandler(console)

    logging.getLogger("PySide6").setLevel(logging.WARNING)
    return log_path


def install_exception_hooks(paths, on_fatal=None) -> None:
    import threading
    import traceback

    def _handle(exc_type, exc_value, exc_tb, *, thread_name: str = "main") -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        for pattern in REDACT_PATTERNS:
            text = pattern.sub("[REDACTED]", text)
        logging.getLogger("crash").critical(
            "Unhandled exception in %s\n%s", thread_name, text
        )
        try:
            crash_file = paths.logs / "last-crash.txt"
            crash_file.write_text(text, encoding="utf-8")
        except OSError:
            pass
        if on_fatal is not None:
            try:
                on_fatal(text)
            except Exception:
                pass

    sys.excepthook = lambda t, v, tb: _handle(t, v, tb)

    def thread_hook(args):
        _handle(args.exc_type, args.exc_value, args.exc_traceback, thread_name=args.thread.name)

    threading.excepthook = thread_hook
