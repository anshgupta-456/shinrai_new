"""In-memory / SQLite RunStore (P4-M5 / P5-M1 privacy + retention).

Hot working set keeps full node outputs for live DAG execution.
Durable projections (SQLite payload, ``dump_run``) apply OAD-P5-4 sanitization.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sil.config import DurablePayloadMode, SilConfig
from sil.dto.run import NodeResult, NodeStatus, RunState, RunStatus
from sil.errors import ValidationError
from sil.runstore.privacy import sanitize_event, sanitize_node_result


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class InMemoryRunStore:
    """Thread-safe memory store — default for tests and single-process SIL."""

    def __init__(
        self,
        *,
        payload_mode: DurablePayloadMode | None = None,
        retention_days: int | None = None,
        config: SilConfig | None = None,
    ) -> None:
        cfg = config or SilConfig()
        self._payload_mode: DurablePayloadMode = payload_mode or cfg.durable_payload_mode
        self._retention_days = (
            retention_days if retention_days is not None else cfg.run_retention_days
        )
        self._lock = threading.RLock()
        self._runs: dict[str, RunState] = {}
        self._idem: dict[str, NodeResult] = {}

    @property
    def payload_mode(self) -> DurablePayloadMode:
        return self._payload_mode

    @property
    def retention_days(self) -> int:
        return self._retention_days

    def create(self, state: RunState) -> RunState:
        with self._lock:
            self._gc_expired_unlocked(now=_utc_now_iso())
            if state.run_id in self._runs:
                raise ValidationError(
                    "sil.run.duplicate",
                    f"run_id already exists: {state.run_id}",
                    field="run_id",
                )
            now = _utc_now_iso()
            if not state.created_at:
                state.created_at = now
            state.updated_at = now
            self._runs[state.run_id] = state
            return state

    def get(self, run_id: str) -> RunState | None:
        with self._lock:
            return self._runs.get(run_id)

    def save(self, state: RunState) -> None:
        with self._lock:
            state.updated_at = _utc_now_iso()
            self._runs[state.run_id] = state

    def append_event(self, run_id: str, event: dict[str, object]) -> None:
        with self._lock:
            run = self._require(run_id)
            # Hot path keeps the event; durable dump/SQLite sanitize separately.
            run.events.append(dict(event))
            run.updated_at = _utc_now_iso()

    def append_node(self, run_id: str, result: NodeResult) -> None:
        with self._lock:
            run = self._require(run_id)
            run.node_results[result.node_id] = result
            self._idem[result.idempotency_key] = result
            run.updated_at = _utc_now_iso()

    def get_by_idempotency(self, idempotency_key: str) -> NodeResult | None:
        with self._lock:
            return self._idem.get(idempotency_key)

    def put_idempotency(self, idempotency_key: str, result: NodeResult) -> None:
        with self._lock:
            self._idem[idempotency_key] = result

    def gc_expired(self, *, now: str | None = None) -> int:
        with self._lock:
            return self._gc_expired_unlocked(now=now or _utc_now_iso())

    def dump_run(self, run_id: str) -> dict[str, object] | None:
        """Durable projection of a run (sanitized per payload mode)."""
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return None
            return _run_to_durable_dict(run, mode=self._payload_mode)

    def _gc_expired_unlocked(self, *, now: str) -> int:
        if self._retention_days <= 0:
            return 0
        now_dt = _parse_iso(now) or datetime.now(UTC)
        cutoff = now_dt - timedelta(days=self._retention_days)
        expired: list[str] = []
        for rid, run in self._runs.items():
            created = _parse_iso(run.created_at)
            if created is not None and created < cutoff:
                expired.append(rid)
        for rid in expired:
            run = self._runs.pop(rid)
            for nr in run.node_results.values():
                self._idem.pop(nr.idempotency_key, None)
        return len(expired)

    def _require(self, run_id: str) -> RunState:
        run = self._runs.get(run_id)
        if run is None:
            raise ValidationError(
                "sil.run.not_found",
                f"unknown run_id: {run_id}",
                field="run_id",
            )
        return run


class SqliteRunStore(InMemoryRunStore):
    """SQLite-backed store (path from SIL_RUNSTORE_PATH). Hot cache + durable sanitize."""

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
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
        )
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS idem ("
            "idempotency_key TEXT PRIMARY KEY, payload TEXT NOT NULL)"
        )
        self._conn.commit()

    def create(self, state: RunState) -> RunState:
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
            if run:
                self._persist(run)

    def append_node(self, run_id: str, result: NodeResult) -> None:
        with self._lock:
            super().append_node(run_id, result)
            run = self._runs.get(run_id)
            if run:
                self._persist(run)
            durable = sanitize_node_result(result, mode=self._payload_mode)
            self._conn.execute(
                "INSERT OR REPLACE INTO idem(idempotency_key, payload) VALUES (?, ?)",
                (durable.idempotency_key, json.dumps(_node_to_dict(durable))),
            )
            self._conn.commit()

    def put_idempotency(self, idempotency_key: str, result: NodeResult) -> None:
        with self._lock:
            super().put_idempotency(idempotency_key, result)
            durable = sanitize_node_result(result, mode=self._payload_mode)
            self._conn.execute(
                "INSERT OR REPLACE INTO idem(idempotency_key, payload) VALUES (?, ?)",
                (idempotency_key, json.dumps(_node_to_dict(durable))),
            )
            self._conn.commit()

    def gc_expired(self, *, now: str | None = None) -> int:
        with self._lock:
            removed = self._gc_expired_unlocked(now=now or _utc_now_iso())
            if removed:
                self._conn.execute("DELETE FROM runs")
                self._conn.execute("DELETE FROM idem")
                for run in self._runs.values():
                    self._conn.execute(
                        "INSERT INTO runs(run_id, payload) VALUES (?, ?)",
                        (
                            run.run_id,
                            json.dumps(
                                _run_to_durable_dict(run, mode=self._payload_mode)
                            ),
                        ),
                    )
                for key, node in self._idem.items():
                    durable = sanitize_node_result(node, mode=self._payload_mode)
                    self._conn.execute(
                        "INSERT INTO idem(idempotency_key, payload) VALUES (?, ?)",
                        (key, json.dumps(_node_to_dict(durable))),
                    )
                self._conn.commit()
            return removed

    def close(self) -> None:
        with self._lock:
            if getattr(self, "_closed", False):
                return
            self._conn.close()
            self._closed = True

    def __enter__(self) -> SqliteRunStore:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _persist(self, state: RunState) -> None:
        # The connection is shared across threads (check_same_thread=False), so
        # statement+commit must be serialized under the store lock.
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO runs(run_id, payload) VALUES (?, ?)",
                (
                    state.run_id,
                    json.dumps(_run_to_durable_dict(state, mode=self._payload_mode)),
                ),
            )
            self._conn.commit()


def _node_to_dict(n: NodeResult) -> dict[str, object]:
    return {
        "node_id": n.node_id,
        "status": n.status,
        "output": n.output,
        "error": n.error,
        "attempts": n.attempts,
        "idempotency_key": n.idempotency_key,
    }


def _run_to_durable_dict(
    s: RunState,
    *,
    mode: DurablePayloadMode,
    include_events: bool = True,
) -> dict[str, object]:
    """Serialize a run for durable storage / privacy dump (sanitized).

    ``include_events=False`` is used by the desktop store, where events live in
    their own append-only table (schema v3) instead of being rewritten into this
    payload on every append.
    """
    durable_nodes = {
        k: sanitize_node_result(v, mode=mode) for k, v in s.node_results.items()
    }
    durable_events = (
        [sanitize_event(e, mode=mode) for e in s.events] if include_events else []
    )
    return {
        "run_id": s.run_id,
        "status": s.status,
        "recipe_id": s.recipe_id,
        "recipe_version": s.recipe_version,
        "intent": s.intent,
        "product": s.product,
        "tenant_id": s.tenant_id,
        "user_id": s.user_id,
        "node_results": {k: _node_to_dict(v) for k, v in durable_nodes.items()},
        "events": durable_events,
        "degraded_flags": s.degraded_flags,
        "spark_request_ids": s.spark_request_ids,
        "error": s.error,
        "budgets_consumed": s.budgets_consumed,
        "created_at": s.created_at,
        "updated_at": s.updated_at,
    }


def default_run_store(*, environ: dict[str, str] | None = None) -> InMemoryRunStore:
    """Delegate to factory (P5-M2). Kept for import compatibility."""
    from sil.runstore.factory import build_run_store

    return build_run_store(environ=environ)


__all__ = [
    "InMemoryRunStore",
    "NodeResult",
    "NodeStatus",
    "RunState",
    "RunStatus",
    "SqliteRunStore",
    "default_run_store",
]
