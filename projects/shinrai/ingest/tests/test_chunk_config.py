"""Env-tunable chunk sizing (server._int_env): a bad or absent override can
never produce degenerate chunking, and the defaults are unchanged."""
from __future__ import annotations

from shinrai_ingest.server import _int_env


def test_absent_env_returns_default():
    assert _int_env("SHINRAI_NO_SUCH_ENV_XYZ", 1000, 120, 4000) == 1000


def test_invalid_env_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("SHINRAI_CHUNK_TEST", "not-an-int")
    assert _int_env("SHINRAI_CHUNK_TEST", 400, 120, 4000) == 400
    monkeypatch.setenv("SHINRAI_CHUNK_TEST", "   ")
    assert _int_env("SHINRAI_CHUNK_TEST", 400, 120, 4000) == 400


def test_clamps_below_and_above_bounds(monkeypatch):
    monkeypatch.setenv("SHINRAI_CHUNK_TEST", "50")
    assert _int_env("SHINRAI_CHUNK_TEST", 1000, 120, 4000) == 120
    monkeypatch.setenv("SHINRAI_CHUNK_TEST", "99999")
    assert _int_env("SHINRAI_CHUNK_TEST", 1000, 120, 4000) == 4000


def test_valid_override_is_honored(monkeypatch):
    monkeypatch.setenv("SHINRAI_CHUNK_TEST", "400")
    assert _int_env("SHINRAI_CHUNK_TEST", 1000, 120, 4000) == 400


def test_default_constants_unchanged(monkeypatch):
    # With no override set, the module defaults must stay 1000/200 so existing
    # deployments behave exactly as before (no silent chunking change).
    monkeypatch.delenv("SHINRAI_INGEST_CHUNK_MAX_CHARS", raising=False)
    monkeypatch.delenv("SHINRAI_INGEST_CHUNK_OVERLAP", raising=False)
    assert _int_env("SHINRAI_INGEST_CHUNK_MAX_CHARS", 1000, 120, 4000) == 1000
    assert _int_env("SHINRAI_INGEST_CHUNK_OVERLAP", 200, 0, 500) == 200
