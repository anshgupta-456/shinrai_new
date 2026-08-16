"""Desktop-local SQLite RunStore (P5-M2) — enterprise deployable journal.

Portable to Desktop Stage 1 catalog later via ``SIL_DESKTOP_STORE`` path boundary.
Hot cache for live DAG; durable rows are OAD-P5-4 sanitized and reload across restart.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sil.config import DurablePayloadMode, SilConfig
from sil.dto.run import NodeResult, NodeStatus, RunState, RunStatus
from sil.errors import ValidationError
from sil.runstore.migrations import SCHEMA_VERSION, apply_migrations
from sil.runstore.privacy import sanitize_event, sanitize_node_result
from sil.runstore.state import (
    InMemoryRunStore,
    _node_to_dict,
    _parse_iso,
    _run_to_durable_dict,
    _utc_now_iso,
)


def _run_status(raw: str) -> RunStatus:
    allowed: set[str] = {
        "pending",
        "running",
        "completed",
        "failed",
        "cancelled",
        "clarifying",
    }
    if raw in allowed:
        return raw  # type: ignore[return-value]
    return "failed"


def _node_status(raw: str) -> NodeStatus:
    allowed: set[str] = {
        "pending",
        "running",
        "completed",
        "failed",
        "cancelled",
        "skipped",
    }
    if raw in allowed:
        return raw  # type: ignore[return-value]
    return "failed"


def run_state_from_durable(payload: dict[str, Any]) -> RunState:
    """Rehydrate RunState from a durable (sanitized) JSON payload."""
    nodes: dict[str, NodeResult] = {}
    raw_nodes = payload.get("node_results") or {}
    if isinstance(raw_nodes, dict):
        for nid, nd in raw_nodes.items():
            if not isinstance(nd, dict):
                continue
            nodes[str(nid)] = NodeResult(
                node_id=str(nd.get("node_id") or nid),
                status=_node_status(str(nd.get("status") or "completed")),
                output=dict(nd.get("output") or {}),
                error=nd.get("error") if isinstance(nd.get("error"), str) else None,
                attempts=int(nd.get("attempts") or 0),
                idempotency_key=str(nd.get("idempotency_key") or ""),
            )
    events = payload.get("events") or []
    if not isinstance(events, list):
        events = []
    budgets = payload.get("budgets_consumed") or {}
    if not isinstance(budgets, dict):
        budgets = {}
    return RunState(
        run_id=str(payload.get("run_id") or ""),
        status=_run_status(str(payload.get("status") or "failed")),
        recipe_id=str(payload.get("recipe_id") or ""),
        recipe_version=str(payload.get("recipe_version") or ""),
        intent=str(payload.get("intent") or ""),
        product=str(payload.get("product") or ""),
        tenant_id=str(payload.get("tenant_id") or ""),
        user_id=str(payload.get("user_id") or ""),
        node_results=nodes,
        events=[e for e in events if isinstance(e, dict)],
        degraded_flags=[str(x) for x in (payload.get("degraded_flags") or [])],
        spark_request_ids=[str(x) for x in (payload.get("spark_request_ids") or [])],
        error=payload.get("error") if isinstance(payload.get("error"), str) else None,
        budgets_consumed={str(k): int(v) for k, v in budgets.items()},
        created_at=str(payload.get("created_at") or ""),
        updated_at=str(payload.get("updated_at") or ""),
    )


class DesktopSqliteRunStore(InMemoryRunStore):
    """Enterprise desktop RunStore: WAL SQLite + migrations + tenant indexes."""

    backend_name = "desktop_sqlite"

    def __init__(
        self,
        path: str | Path,
        *,
        payload_mode: DurablePayloadMode | None = None,
        retention_days: int | None = None,
        config: SilConfig | None = None,
    ) -> None:
        super().__init__(
            payload_mode=payload_mode,
            retention_days=retention_days,
            config=config,
        )
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self.schema_version = apply_migrations(self._conn)
        self._load_all()

    @property
    def schema_version_current(self) -> int:
        return self.schema_version

    def _load_all(self) -> None:
        with self._lock:
            self._runs.clear()
            self._idem.clear()
            for row in self._conn.execute(
                "SELECT run_id, payload FROM runs ORDER BY created_at ASC"
            ):
                data = json.loads(row[1])
                state = run_state_from_durable(data)
                if state.run_id:
                    self._runs[state.run_id] = state
            # Schema v3 events live in their own table. Rows written before the
            # migration still carry their events inside the run payload, so only
            # replace the list when this run actually has journalled event rows.
            events_by_run: dict[str, list[dict[str, Any]]] = {}
            for run_id, payload in self._conn.execute(
                "SELECT run_id, payload FROM run_events ORDER BY run_id ASC, seq ASC"
            ):
                try:
                    parsed = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict):
                    events_by_run.setdefault(str(run_id), []).append(parsed)
            for run_id, events in events_by_run.items():
                journalled = self._runs.get(run_id)
                if journalled is not None:
                    journalled.events = events
            for row in self._conn.execute(
                "SELECT idempotency_key, payload FROM idem"
            ):
                data = json.loads(row[1])
                if not isinstance(data, dict):
                    continue
                node = NodeResult(
                    node_id=str(data.get("node_id") or ""),
                    status=_node_status(str(data.get("status") or "completed")),
                    output=dict(data.get("output") or {}),
                    error=data.get("error") if isinstance(data.get("error"), str) else None,
                    attempts=int(data.get("attempts") or 0),
                    idempotency_key=str(data.get("idempotency_key") or row[0]),
                )
                self._idem[str(row[0])] = node

    def create(self, state: RunState) -> RunState:
        if not state.tenant_id or not state.product:
            raise ValidationError(
                "sil.run.ns_required",
                "tenant_id and product are required for desktop store",
                field="tenant_id",
            )
        with self._lock:
            out = super().create(state)
            self._persist(out)
            return out

    def save(self, state: RunState) -> None:
        with self._lock:
            super().save(state)
            self._persist(state)

    def append_event(self, run_id: str, event: dict[str, object]) -> None:
        with self._lock:
            super().append_event(run_id, event)
            run = self._runs.get(run_id)
            if run is None:
                return
            # One INSERT per event instead of rewriting the whole run payload.
            seq = len(run.events) - 1
            self._conn.execute(
                "INSERT OR REPLACE INTO run_events("
                "run_id, seq, tenant_id, product, payload"
                ") VALUES (?, ?, ?, ?, ?)",
                (
                    run.run_id,
                    seq,
                    run.tenant_id,
                    run.product,
                    json.dumps(sanitize_event(dict(event), mode=self._payload_mode)),
                ),
            )
            self._conn.execute(
                "UPDATE runs SET status = ?, updated_at = ? WHERE run_id = ?",
                (run.status, run.updated_at or _utc_now_iso(), run.run_id),
            )
            self._conn.commit()

    def append_node(self, run_id: str, result: NodeResult) -> None:
        with self._lock:
            super().append_node(run_id, result)
            run = self._runs.get(run_id)
            if run:
                self._persist(run)
                durable = sanitize_node_result(result, mode=self._payload_mode)
                self._conn.execute(
                    "INSERT OR REPLACE INTO idem("
                    "idempotency_key, tenant_id, product, run_id, payload"
                    ") VALUES (?, ?, ?, ?, ?)",
                    (
                        durable.idempotency_key,
                        run.tenant_id,
                        run.product,
                        run.run_id,
                        json.dumps(_node_to_dict(durable)),
                    ),
                )
                self._conn.commit()

    def put_idempotency(self, idempotency_key: str, result: NodeResult) -> None:
        with self._lock:
            super().put_idempotency(idempotency_key, result)
            # Namespace from matching run if present in cache.
            tenant_id = ""
            product = ""
            run_id = ""
            for run in self._runs.values():
                if result.node_id in run.node_results or any(
                    n.idempotency_key == idempotency_key
                    for n in run.node_results.values()
                ):
                    tenant_id = run.tenant_id
                    product = run.product
                    run_id = run.run_id
                    break
            durable = sanitize_node_result(result, mode=self._payload_mode)
            self._conn.execute(
                "INSERT OR REPLACE INTO idem("
                "idempotency_key, tenant_id, product, run_id, payload"
                ") VALUES (?, ?, ?, ?, ?)",
                (
                    idempotency_key,
                    tenant_id,
                    product,
                    run_id,
                    json.dumps(_node_to_dict(durable)),
                ),
            )
            self._conn.commit()

    def get_for_ns(
        self,
        run_id: str,
        *,
        tenant_id: str,
        product: str,
    ) -> RunState | None:
        """Fail-closed tenant×product isolation: wrong ns → not found."""
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return None
            if run.tenant_id != tenant_id or run.product != product:
                return None
            return run

    def gc_expired(self, *, now: str | None = None) -> int:
        with self._lock:
            removed = self._gc_expired_unlocked(now=now or _utc_now_iso())
            if removed:
                # Delete expired from SQL by rewritten set.
                keep_ids = set(self._runs.keys())
                rows = self._conn.execute("SELECT run_id FROM runs").fetchall()
                for (rid,) in rows:
                    if rid not in keep_ids:
                        self._conn.execute("DELETE FROM runs WHERE run_id = ?", (rid,))
                        # Retention must reach the event journal too, or expired
                        # run frames would outlive their run row.
                        self._conn.execute(
                            "DELETE FROM run_events WHERE run_id = ?", (rid,)
                        )
                # Rebuild idem from hot cache.
                self._conn.execute("DELETE FROM idem")
                for key, node in self._idem.items():
                    durable = sanitize_node_result(node, mode=self._payload_mode)
                    tenant_id = ""
                    product = ""
                    run_id = ""
                    for run in self._runs.values():
                        if key in {n.idempotency_key for n in run.node_results.values()}:
                            tenant_id = run.tenant_id
                            product = run.product
                            run_id = run.run_id
                            break
                    self._conn.execute(
                        "INSERT INTO idem("
                        "idempotency_key, tenant_id, product, run_id, payload"
                        ") VALUES (?, ?, ?, ?, ?)",
                        (
                            key,
                            tenant_id,
                            product,
                            run_id,
                            json.dumps(_node_to_dict(durable)),
                        ),
                    )
                self._conn.commit()
            return removed

    def expire_legacy_appliance(self, appliance_path: str | Path) -> int:
        """OAD-P5-2: expire/GC rows in a legacy appliance DB; never dual-write.

        Opens the legacy path read-write, deletes expired runs by retention, and
        returns the number removed. New runs must use this desktop store only.
        """
        path = Path(appliance_path)
        if not path.is_file():
            return 0
        conn = sqlite3.connect(str(path), check_same_thread=False)
        try:
            # Legacy schema: runs(run_id, payload) without indexes.
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "runs" not in tables:
                return 0
            if self._retention_days <= 0:
                return 0
            now_dt = datetime.now(UTC)
            cutoff = now_dt - timedelta(days=self._retention_days)
            removed = 0
            for rid, payload in conn.execute("SELECT run_id, payload FROM runs"):
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    conn.execute("DELETE FROM runs WHERE run_id = ?", (rid,))
                    removed += 1
                    continue
                created = _parse_iso(str(data.get("created_at") or ""))
                if created is not None and created < cutoff:
                    conn.execute("DELETE FROM runs WHERE run_id = ?", (rid,))
                    removed += 1
            if "idem" in tables and removed:
                # Best-effort: leave orphan idem; retention will shrink over time.
                pass
            conn.commit()
            return removed
        finally:
            conn.close()

    def close(self) -> None:
        with self._lock:
            if getattr(self, "_closed", False):
                return
            self._conn.close()
            self._closed = True

    def __enter__(self) -> DesktopSqliteRunStore:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def health_info(self) -> dict[str, object]:
        return {
            "backend": self.backend_name,
            "path": str(self.path),
            "schema_version": self.schema_version,
            "schema_target": SCHEMA_VERSION,
            "run_count": len(self._runs),
            "durable_payload_mode": self._payload_mode,
            "run_retention_days": self._retention_days,
        }

    def _persist(self, state: RunState) -> None:
        # Callers hold ``self._lock``; re-entering it here keeps the method safe
        # standalone. The connection is shared across threads (check_same_thread=False),
        # so every statement+commit pair must be serialized — sqlite3 raises
        # InterfaceError / "cannot commit - no transaction is active" otherwise.
        with self._lock:
            # Events are journalled separately (schema v3) — keeping them out of
            # this blob is what makes append_event O(1).
            durable = _run_to_durable_dict(
                state, mode=self._payload_mode, include_events=False
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO runs("
                "run_id, tenant_id, product, status, created_at, updated_at, payload"
                ") VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    state.run_id,
                    state.tenant_id,
                    state.product,
                    state.status,
                    state.created_at or _utc_now_iso(),
                    state.updated_at or _utc_now_iso(),
                    json.dumps(durable),
                ),
            )
            self._conn.commit()


__all__ = [
    "DesktopSqliteRunStore",
    "SCHEMA_VERSION",
    "run_state_from_durable",
]
