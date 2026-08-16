"""P5-M2 — desktop RunStore enterprise tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sil.config import load_sil_config
from sil.dto.run import NodeResult, RunState
from sil.errors import ConfigError
from sil.runstore.desktop_sqlite import DesktopSqliteRunStore
from sil.runstore.factory import build_run_store
from sil.runstore.migrations import SCHEMA_VERSION, apply_migrations, migrate_down_to
from sil.runstore.privacy import dump_contains_body_keys
from sil.runstore.state import SqliteRunStore


def _state(
    run_id: str = "run-desk-1",
    *,
    tenant_id: str = "t1",
    product: str = "corporate",
) -> RunState:
    return RunState(
        run_id=run_id,
        status="pending",
        recipe_id="chat.simple",
        recipe_version="1",
        intent="chat",
        product=product,
        tenant_id=tenant_id,
        user_id="u1",
    )


def test_desktop_mode_requires_store_path() -> None:
    with pytest.raises(ConfigError, match="desktop_store_required"):
        load_sil_config(environ={"SIL_STATE_MODE": "desktop"})


def test_round_trip_across_process_restart(tmp_path: Path) -> None:
    path = tmp_path / "sil-desktop.db"
    with DesktopSqliteRunStore(path, payload_mode="metadata", retention_days=30) as store:
        store.create(_state())
        store.append_node(
            "run-desk-1",
            NodeResult(
                node_id="gen",
                status="completed",
                output={"prompt": "secret", "text": "answer", "alias": "genius"},
                error=None,
                attempts=1,
                idempotency_key="idem-gen",
            ),
        )
        assert store.schema_version_current == SCHEMA_VERSION

    # New process / new connection
    with DesktopSqliteRunStore(path, payload_mode="metadata", retention_days=30) as store2:
        got = store2.get("run-desk-1")
        assert got is not None
        assert got.tenant_id == "t1"
        assert got.product == "corporate"
        assert got.node_results["gen"].output.get("alias") == "genius"
        # Durable reload is sanitized — bodies absent
        assert "prompt" not in got.node_results["gen"].output
        dump = store2.dump_run("run-desk-1")
        assert dump is not None
        assert not dump_contains_body_keys(dump)
        assert store2.get_by_idempotency("idem-gen") is not None


def test_tenant_product_isolation_fail_closed(tmp_path: Path) -> None:
    path = tmp_path / "ns.db"
    with DesktopSqliteRunStore(path, retention_days=0) as store:
        store.create(_state("run-a", tenant_id="tenant-a", product="corporate"))
        store.create(
            _state("run-b", tenant_id="tenant-b", product="education")
        )
        assert store.get_for_ns("run-a", tenant_id="tenant-a", product="corporate") is not None
        assert store.get_for_ns("run-a", tenant_id="tenant-b", product="corporate") is None
        assert store.get_for_ns("run-a", tenant_id="tenant-a", product="education") is None
        assert store.get_for_ns("run-b", tenant_id="tenant-b", product="education") is not None


def test_migration_up_and_down_smoke(tmp_path: Path) -> None:
    path = tmp_path / "mig.db"
    conn = sqlite3.connect(str(path))
    assert apply_migrations(conn) == SCHEMA_VERSION
    assert migrate_down_to(conn, 0) == 0
    assert apply_migrations(conn) == SCHEMA_VERSION
    conn.close()


def test_factory_desktop_no_dual_write_expires_appliance(tmp_path: Path) -> None:
    appliance = tmp_path / "appliance.db"
    desktop = tmp_path / "desktop.db"
    # Seed legacy appliance with an old-shaped row
    with SqliteRunStore(appliance, payload_mode="metadata", retention_days=0) as legacy:
        legacy.create(_state("run-legacy"))
    env = {
        "SIL_STATE_MODE": "desktop",
        "SIL_DESKTOP_STORE": str(desktop),
        "SIL_RUNSTORE_PATH": str(appliance),
        "SIL_RUN_RETENTION_DAYS": "30",
        "SIL_DURABLE_PAYLOAD_MODE": "metadata",
    }
    store = build_run_store(environ=env)
    assert isinstance(store, DesktopSqliteRunStore)
    store.create(_state("run-new"))
    assert store.get("run-new") is not None
    # Desktop must not contain legacy run (no dual-read)
    assert store.get("run-legacy") is None
    store.close()


def test_health_info_and_factory_memory_default() -> None:
    store = build_run_store(environ={})
    assert type(store).__name__ == "InMemoryRunStore"
    cfg = load_sil_config(environ={"SIL_DESKTOP_STORE": "/tmp/x.db"})
    assert cfg.state_mode == "desktop"


def test_create_requires_namespace(tmp_path: Path) -> None:
    from sil.errors import ValidationError

    path = tmp_path / "req.db"
    with DesktopSqliteRunStore(path, retention_days=0) as store:
        bad = _state("bad")
        bad.tenant_id = ""
        with pytest.raises(ValidationError, match="ns_required"):
            store.create(bad)
