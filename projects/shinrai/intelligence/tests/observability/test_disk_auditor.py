"""P5-M9 — desktop disk auditor fail-closed on body leaks."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sil.config import load_sil_config
from sil.observability.disk_auditor import audit_desktop_store
from sil.runstore import build_run_store
from sil.runstore.migrations import apply_migrations


def _seed_clean_run(db: Path) -> None:
    cfg = load_sil_config(
        environ={
            "SIL_STATE_MODE": "desktop",
            "SIL_DESKTOP_STORE": str(db),
            "SIL_DURABLE_PAYLOAD_MODE": "metadata",
            "SIL_RUN_RETENTION_DAYS": "30",
        }
    )
    store = build_run_store(config=cfg)
    from sil.dto.run import RunState

    store.create(
        RunState(
            run_id="run-clean",
            status="completed",
            recipe_id="chat.simple",
            recipe_version="1",
            intent="chat",
            product="corporate",
            tenant_id="t1",
            user_id="u1",
        )
    )
    store.close()


def test_auditor_passes_clean_desktop_store(tmp_path: Path) -> None:
    db = tmp_path / "clean.db"
    _seed_clean_run(db)
    cfg = load_sil_config(
        environ={
            "SIL_STATE_MODE": "desktop",
            "SIL_DESKTOP_STORE": str(db),
            "SIL_DURABLE_PAYLOAD_MODE": "metadata",
        }
    )
    report = audit_desktop_store(db, config=cfg)
    assert report.ok is True
    assert report.run_count >= 1
    assert report.findings == []


def test_auditor_fails_closed_on_prompt_body(tmp_path: Path) -> None:
    db = tmp_path / "leak.db"
    conn = sqlite3.connect(str(db))
    apply_migrations(conn)
    payload = {
        "run_id": "run-leak",
        "status": "completed",
        "tenant_id": "t1",
        "product": "corporate",
        "node_results": {
            "gen": {
                "node_id": "gen",
                "status": "completed",
                "output": {"prompt": "SECRET USER PROMPT", "alias": "genius"},
            }
        },
        "events": [],
        "created_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "updated_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    conn.execute(
        """
        INSERT INTO runs(run_id, tenant_id, product, status, created_at, updated_at, payload)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "run-leak",
            "t1",
            "corporate",
            "completed",
            payload["created_at"],
            payload["updated_at"],
            json.dumps(payload),
        ),
    )
    conn.commit()
    conn.close()

    cfg = load_sil_config(
        environ={
            "SIL_STATE_MODE": "desktop",
            "SIL_DESKTOP_STORE": str(db),
            "SIL_DURABLE_PAYLOAD_MODE": "metadata",
        }
    )
    report = audit_desktop_store(db, config=cfg)
    assert report.ok is False
    assert any(f.code == "sil.audit.body_leak" for f in report.findings)


def test_auditor_counts_expired_runs(tmp_path: Path) -> None:
    db = tmp_path / "aged.db"
    conn = sqlite3.connect(str(db))
    apply_migrations(conn)
    old = (datetime.now(UTC) - timedelta(days=90)).replace(microsecond=0)
    old_iso = old.isoformat().replace("+00:00", "Z")
    payload = {
        "run_id": "run-old",
        "status": "completed",
        "tenant_id": "t1",
        "product": "corporate",
        "node_results": {},
        "events": [],
        "created_at": old_iso,
        "updated_at": old_iso,
    }
    conn.execute(
        """
        INSERT INTO runs(run_id, tenant_id, product, status, created_at, updated_at, payload)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        ("run-old", "t1", "corporate", "completed", old_iso, old_iso, json.dumps(payload)),
    )
    conn.commit()
    conn.close()

    cfg = load_sil_config(
        environ={
            "SIL_STATE_MODE": "desktop",
            "SIL_DESKTOP_STORE": str(db),
            "SIL_DURABLE_PAYLOAD_MODE": "metadata",
            "SIL_RUN_RETENTION_DAYS": "30",
        }
    )
    report = audit_desktop_store(db, config=cfg)
    assert report.ok is True
    assert report.expired_run_count == 1


def test_cli_exit_codes(tmp_path: Path) -> None:
    from scripts.ci_sil_disk_auditor import main

    db = tmp_path / "cli.db"
    _seed_clean_run(db)
    assert main(["--path", str(db), "--json"]) == 0

    conn = sqlite3.connect(str(db))
    row = conn.execute("SELECT run_id, payload FROM runs LIMIT 1").fetchone()
    assert row is not None
    run_id, raw = row[0], row[1]
    payload = json.loads(raw)
    payload.setdefault("node_results", {})["x"] = {
        "node_id": "x",
        "status": "completed",
        "output": {"prompt": "leak"},
    }
    conn.execute(
        "UPDATE runs SET payload = ? WHERE run_id = ?",
        (json.dumps(payload), run_id),
    )
    conn.commit()
    conn.close()
    assert main(["--path", str(db)]) == 1
