"""An ephemeral runtime home keeps no request dump or transcript between runs (VENDOR.md 11h).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

2026-11-08: the runtimes run on a shared GPU server that must store none of the user's data. With
SHINRAI_SESSIONDB_EPHEMERAL=1 the purge after a history-supplied run already unlinked state.db; but a model call that
fails for good writes ``sessions/request_dump_<session>_<time>.json`` — the WHOLE request, the user's messages and
excerpts included — and that file outlived the purge. Now, once no run is active, the ephemeral purge removes the
session files too. Only while ephemeral, and never while another run might still be writing.

Run with the hermes venv (it imports the real api_server):
  cd projects/shinrai/agents/hermes && .venv/Scripts/python -m pytest ../shinrai/tests/test_stateless_purge.py
"""
from __future__ import annotations

import os
import sys
import types
from pathlib import Path

import pytest

_HERMES = Path(__file__).resolve().parents[2] / "hermes"
if str(_HERMES) not in sys.path:
    sys.path.insert(0, str(_HERMES))

api_server = pytest.importorskip("gateway.platforms.api_server")


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    (home / "sessions").mkdir(parents=True)
    (home / "state.db").write_text("db")
    (home / "sessions" / "request_dump_abc_20261108_120000_000001.json").write_text('{"messages": ["the user\'s mail"]}')
    (home / "sessions" / "session_abc.json").write_text("{}")
    (home / "sessions" / "session_abc.jsonl").write_text("{}\n")
    (home / "config.yaml").write_text("model: x\n")
    return home


def _adapter(active: bool = False):
    return types.SimpleNamespace(
        _session_db=None,
        _active_run_agents={"other": object()} if active else {},
        _active_run_tasks={},
        _sessiondb_ephemeral_enabled=api_server.APIServerAdapter._sessiondb_ephemeral_enabled,
    )


def _purge(adapter, session_id="abc"):
    api_server.APIServerAdapter._purge_after_stateless_run(adapter, session_id)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    h = _home(tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(h))
    return h


def test_ephemeral_idle_purge_removes_dumps_and_transcripts(home, monkeypatch):
    monkeypatch.setenv("SHINRAI_SESSIONDB_EPHEMERAL", "1")
    _purge(_adapter())
    assert not (home / "state.db").exists()
    assert sorted(p.name for p in (home / "sessions").iterdir()) == []
    assert (home / "config.yaml").exists(), "the home's own configuration stays"


def test_not_while_another_run_is_active(home, monkeypatch):
    monkeypatch.setenv("SHINRAI_SESSIONDB_EPHEMERAL", "1")
    _purge(_adapter(active=True))
    assert (home / "sessions" / "request_dump_abc_20261108_120000_000001.json").exists()


def test_a_normal_home_keeps_its_files(home, monkeypatch):
    monkeypatch.delenv("SHINRAI_SESSIONDB_EPHEMERAL", raising=False)
    _purge(_adapter())
    assert (home / "state.db").exists()
    assert len(list((home / "sessions").iterdir())) == 3


def test_a_symlinked_sessions_dir_is_not_followed(home, monkeypatch, tmp_path):
    if os.name == "nt":
        pytest.skip("symlinks need privileges on Windows")
    monkeypatch.setenv("SHINRAI_SESSIONDB_EPHEMERAL", "1")
    outside = tmp_path / "outside"
    outside.mkdir()
    keep = outside / "request_dump_keep.json"
    keep.write_text("{}")
    for p in (home / "sessions").iterdir():
        p.unlink()
    (home / "sessions").rmdir()
    (home / "sessions").symlink_to(outside, target_is_directory=True)
    _purge(_adapter())
    assert keep.exists()
