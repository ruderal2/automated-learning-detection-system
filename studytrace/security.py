from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

_CRYPTPROTECT_UI_FORBIDDEN = 0x01
_ENTROPY = b"StudyTrace/v1/DeepSeek"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _DATA_BLOB:
    buf = ctypes.create_string_buffer(data)
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _blob_bytes(blob: _DATA_BLOB) -> bytes:
    if not blob.pbData or not blob.cbData:
        return b""
    return ctypes.string_at(blob.pbData, blob.cbData)


def dpapi_encrypt(plaintext: bytes) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI is only available on Windows")
    data_in = _blob(plaintext)
    entropy = _blob(_ENTROPY)
    data_out = _DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(data_in),
        "StudyTrace DeepSeek key",
        ctypes.byref(entropy),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(data_out),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return _blob_bytes(data_out)
    finally:
        ctypes.windll.kernel32.LocalFree(data_out.pbData)


def dpapi_decrypt(ciphertext: bytes) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI is only available on Windows")
    data_in = _blob(ciphertext)
    entropy = _blob(_ENTROPY)
    data_out = _DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(data_in),
        None,
        ctypes.byref(entropy),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(data_out),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return _blob_bytes(data_out)
    finally:
        ctypes.windll.kernel32.LocalFree(data_out.pbData)


class SecretStore:
    """API key storage encrypted with Windows DPAPI (current user).

    The key is held in memory only for the duration of the process. It is never
    written to the database, logs, exports or crash reports.
    """

    MAGIC = b"STK1"

    def __init__(self, path: Path):
        self.path = path
        self._cache: str | None = None
        self._loaded = False

    def has_key(self) -> bool:
        return bool(self.get_key())

    def get_key(self) -> str:
        if self._loaded:
            return self._cache or ""
        self._loaded = True
        if not self.path.exists():
            return ""
        try:
            raw = self.path.read_bytes()
            if not raw.startswith(self.MAGIC):
                log.warning("Secret file has an unknown format; ignoring it")
                return ""
            self._cache = dpapi_decrypt(raw[len(self.MAGIC) :]).decode("utf-8").strip()
        except Exception as exc:  # noqa: BLE001 - intentionally fail closed
            log.warning("Could not decrypt the local API key: %s", type(exc).__name__)
            self._cache = ""
        return self._cache or ""

    def set_key(self, key: str) -> None:
        key = (key or "").strip()
        if not key:
            self.clear()
            return
        payload = self.MAGIC + dpapi_encrypt(key.encode("utf-8"))
        tmp = self.path.with_suffix(".bin.tmp")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)
        self._cache = key
        self._loaded = True

    def clear(self) -> None:
        self._cache = ""
        self._loaded = True
        try:
            if self.path.exists():
                self.path.unlink()
        except OSError:
            log.warning("Could not remove secret file")

    def masked(self) -> str:
        key = self.get_key()
        if not key:
            return ""
        if len(key) <= 8:
            return "••••"
        return f"sk-…{key[-4:]}"

    def forget(self) -> None:
        """Best-effort removal of the in-memory copy at shutdown."""
        self._cache = ""
        self._loaded = False
