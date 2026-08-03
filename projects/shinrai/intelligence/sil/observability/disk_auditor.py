"""Desktop SIL disk auditor (P5-M9) — fail-closed on durable prompt-body leaks.

Scopes the run journal (`runs` / `idem` payloads) only. Product MemoryPort
conversation text is intentional and is not scanned with BODY_KEYS.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sil.config import DurablePayloadMode, SilConfig, load_sil_config
from sil.runstore.privacy import dump_contains_body_keys


@dataclass(frozen=True, slots=True)
class AuditFinding:
    code: str
    message: str
    run_id: str = ""
    table: str = ""


@dataclass(slots=True)
class AuditReport:
    ok: bool
    path: str
    durable_payload_mode: DurablePayloadMode
    run_retention_days: int
    run_count: int = 0
    idem_count: int = 0
    expired_run_count: int = 0
    findings: list[AuditFinding] = field(default_factory=list)
    schema_version: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "path": self.path,
            "durable_payload_mode": self.durable_payload_mode,
            "run_retention_days": self.run_retention_days,
            "run_count": self.run_count,
            "idem_count": self.idem_count,
            "expired_run_count": self.expired_run_count,
            "schema_version": self.schema_version,
            "findings": [
                {
                    "code": f.code,
                    "message": f.message,
                    "run_id": f.run_id,
                    "table": f.table,
                }
                for f in self.findings
            ],
        }


def _parse_iso(raw: str) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def audit_desktop_store(
    path: str | Path,
    *,
    config: SilConfig | None = None,
    environ: dict[str, str] | None = None,
    now: datetime | None = None,
) -> AuditReport:
    """Scan a desktop SIL SQLite file. Fail-closed when metadata/redacted mode leaks bodies."""
    cfg = config or load_sil_config(environ=environ)
    db_path = Path(path)
    findings: list[AuditFinding] = []
    if not db_path.is_file():
        findings.append(
            AuditFinding(
                code="sil.audit.missing_store",
                message=f"desktop store not found: {db_path}",
            )
        )
        return AuditReport(
            ok=False,
            path=str(db_path),
            durable_payload_mode=cfg.durable_payload_mode,
            run_retention_days=cfg.run_retention_days,
            findings=findings,
        )

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        schema_version = 0
        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is not None:
            try:
                schema_version = int(row["value"])
            except (TypeError, ValueError):
                schema_version = 0

        runs = conn.execute(
            "SELECT run_id, tenant_id, product, created_at, payload FROM runs"
        ).fetchall()
        idem_rows = conn.execute("SELECT idempotency_key, run_id, payload FROM idem").fetchall()

        now_dt = now or datetime.now(UTC)
        expired = 0
        if cfg.run_retention_days > 0:
            cutoff = now_dt - timedelta(days=cfg.run_retention_days)
            for r in runs:
                created = _parse_iso(str(r["created_at"] or ""))
                if created is not None and created < cutoff:
                    expired += 1

        enforce = cfg.durable_payload_mode in {"metadata", "redacted"}
        for r in runs:
            payload = _load_json(r["payload"])
            if enforce and dump_contains_body_keys(payload):
                findings.append(
                    AuditFinding(
                        code="sil.audit.body_leak",
                        message="durable run payload contains forbidden body keys",
                        run_id=str(r["run_id"]),
                        table="runs",
                    )
                )
            if not str(r["tenant_id"] or "").strip() or not str(r["product"] or "").strip():
                findings.append(
                    AuditFinding(
                        code="sil.audit.unbound_ns",
                        message="run row missing tenant_id or product",
                        run_id=str(r["run_id"]),
                        table="runs",
                    )
                )

        for r in idem_rows:
            payload = _load_json(r["payload"])
            if enforce and dump_contains_body_keys(payload):
                findings.append(
                    AuditFinding(
                        code="sil.audit.body_leak",
                        message="durable idempotency payload contains forbidden body keys",
                        run_id=str(r["run_id"] or ""),
                        table="idem",
                    )
                )

        # Schema v3 moved run events out of `runs.payload` into their own table.
        # Without scanning it the auditor would stop seeing the frames it was
        # written to police.
        for r in _event_rows(conn):
            payload = _load_json(r["payload"])
            if enforce and dump_contains_body_keys(payload):
                findings.append(
                    AuditFinding(
                        code="sil.audit.body_leak",
                        message="durable run event payload contains forbidden body keys",
                        run_id=str(r["run_id"] or ""),
                        table="run_events",
                    )
                )
            if not str(r["tenant_id"] or "").strip() or not str(r["product"] or "").strip():
                findings.append(
                    AuditFinding(
                        code="sil.audit.unbound_ns",
                        message="run event row missing tenant_id or product",
                        run_id=str(r["run_id"] or ""),
                        table="run_events",
                    )
                )

        ok = len(findings) == 0
        return AuditReport(
            ok=ok,
            path=str(db_path),
            durable_payload_mode=cfg.durable_payload_mode,
            run_retention_days=cfg.run_retention_days,
            run_count=len(runs),
            idem_count=len(idem_rows),
            expired_run_count=expired,
            findings=findings,
            schema_version=schema_version,
        )
    finally:
        conn.close()


def _event_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Run event journal rows; empty on pre-v3 stores that lack the table."""
    try:
        return conn.execute(
            "SELECT run_id, tenant_id, product, payload FROM run_events"
        ).fetchall()
    except sqlite3.OperationalError:
        return []


def _load_json(raw: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"_unparseable": True, "raw": raw[:80]}
