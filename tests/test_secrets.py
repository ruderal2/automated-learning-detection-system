from __future__ import annotations

import os

from studytrace.security import SecretStore


def test_dpapi_round_trip(paths):
    if os.name != "nt":
        return
    store = SecretStore(paths.secrets)
    assert not store.has_key()
    store.set_key("sk-test-1234567890abcd")
    assert store.has_key()
    assert store.get_key() == "sk-test-1234567890abcd"
    assert "abcd" in store.masked()

    fresh = SecretStore(paths.secrets)
    assert fresh.get_key() == "sk-test-1234567890abcd"

    raw = paths.secrets.read_bytes()
    assert b"sk-test" not in raw

    fresh.clear()
    assert not paths.secrets.exists()
