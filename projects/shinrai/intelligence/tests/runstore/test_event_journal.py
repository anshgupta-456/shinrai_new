"""Schema v3 run-event journal (append-only), and what must not regress with it.

Events used to be rewritten into `runs.payload` on every append, which made the
cost per event grow with the number of events already stored. They now live in
their own table — so these tests pin the three properties that move could have
broken: durability/ordering, privacy sanitization, and retention reach.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from sil.config import load_sil_config
from sil.dto.run import RunState
from sil.observability.disk_auditor import audit_desktop_store
from sil.runstore import build_run_store
from sil.runstore.migrations import (
    SCHEMA_VERSION,
    apply_migrations,
    get_schema_version,
    migrate_down_to,
)


def _cfg(path: Path):
    return load_sil_config(
        environ={
            "SIL_STATE_MODE": "desktop",
            "SIL_DESKTOP_STORE": str(path),
            "SIL_DURABLE_PAYLOAD_MODE": "metadata",
            "SIL_RUN_RETENTION_DAYS": "30",
        }
    )


def _state(run_id: str = "r1") -> RunState:
    return RunState(
        run_id=run_id,
        status="running",
        recipe_id="chat.simple",
        recipe_version="1",
        intent="chat",
        product="corporate",
        tenant_id="t1",
        user_id="u1",
    )


def test_events_survive_restart_in_order(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path / "runs.db")
    store = build_run_store(config=cfg)
    store.create(_state())
    for i in range(200):
        store.append_event("r1", {"type": "token", "i": i})
    store.close()

    reopened = build_run_store(config=cfg)
    try:
        run = reopened.get("r1")
        assert run is not None
        assert len(run.events) == 200
        assert [e["i"] for e in run.events] == list(range(200))
    finally:
        reopened.close()


def test_event_rows_are_sanitized(tmp_path: Path) -> None:
    """metadata mode must strip bodies on the journal path too."""
    db = tmp_path / "runs.db"
    store = build_run_store(config=_cfg(db))
    store.create(_state())
    store.append_event("r1", {"type": "token", "text": "raw body", "i": 0})
    store.close()

    conn = sqlite3.connect(str(db))
    try:
        (payload,) = conn.execute("SELECT payload FROM run_events").fetchone()
    finally:
        conn.close()
    assert "raw body" not in payload
    assert json.loads(payload)["type"] == "token"


def test_auditor_scans_the_event_table(tmp_path: Path) -> None:
    """Mutation proof: a body leak in run_events must fail the audit."""
    db = tmp_path / "runs.db"
    cfg = _cfg(db)
    store = build_run_store(config=cfg)
    store.create(_state())
    store.append_event("r1", {"type": "token", "i": 0})
    store.close()
    assert audit_desktop_store(db, config=cfg).ok

    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "INSERT OR REPLACE INTO run_events(run_id, seq, tenant_id, product, payload)"
            " VALUES ('r1', 9999, 't1', 'corporate', ?)",
            (json.dumps({"type": "token", "prompt": "raw prompt body"}),),
        )
        conn.commit()
    finally:
        conn.close()

    report = audit_desktop_store(db, config=cfg)
    assert not report.ok
    assert any(f.table == "run_events" for f in report.findings)


def test_retention_gc_clears_event_rows(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    cfg = _cfg(db)
    store = build_run_store(config=cfg)
    store.create(_state())
    for i in range(20):
        store.append_event("r1", {"type": "token", "i": i})
    assert store.gc_expired(now="2099-01-01T00:00:00Z") == 1
    store.close()

    conn = sqlite3.connect(str(db))
    try:
        (count,) = conn.execute("SELECT COUNT(*) FROM run_events").fetchone()
    finally:
        conn.close()
    assert count == 0


def test_v2_store_upgrades_and_keeps_inline_events(tmp_path: Path) -> None:
    """Runs written before v3 still carry their events inside the payload."""
    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db))
    apply_migrations(conn)
    migrate_down_to(conn, 2)
    assert get_schema_version(conn) == 2
    conn.execute(
        "INSERT INTO runs(run_id, tenant_id, product, status, created_at, updated_at, payload)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "legacy",
            "t1",
            "corporate",
            "completed",
            "2099-01-01T00:00:00Z",
            "2099-01-01T00:00:00Z",
            json.dumps(
                {
                    "run_id": "legacy",
                    "status": "completed",
                    "tenant_id": "t1",
                    "product": "corporate",
                    "events": [{"type": "done", "status": "completed"}],
                }
            ),
        ),
    )
    conn.commit()
    conn.close()

    store = build_run_store(config=_cfg(db))
    try:
        assert store.schema_version == SCHEMA_VERSION
        run = store.get("legacy")
        assert run is not None
        assert run.events == [{"type": "done", "status": "completed"}]
    finally:
        store.close()
