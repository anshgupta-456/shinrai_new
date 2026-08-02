"""In-memory / SQLite RunStore (P4-M5)."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from sil.dto.run import NodeResult, NodeStatus, RunState, RunStatus
from sil.errors import ValidationError


class InMemoryRunStore:
    """Thread-safe memory store — default for tests and single-process SIL."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._runs: dict[str, RunState] = {}
        self._idem: dict[str, NodeResult] = {}

    def create(self, state: RunState) -> RunState:
        with self._lock:
            if state.run_id in self._runs:
                raise ValidationError(
                    "sil.run.duplicate",
                    f"run_id already exists: {state.run_id}",
                    field="run_id",
                )
            self._runs[state.run_id] = state
            return state

    def get(self, run_id: str) -> RunState | None:
        with self._lock:
            return self._runs.get(run_id)

    def save(self, state: RunState) -> None:
        with self._lock:
            self._runs[state.run_id] = state

    def append_event(self, run_id: str, event: dict[str, object]) -> None:
        with self._lock:
            run = self._require(run_id)
            run.events.append(dict(event))

    def append_node(self, run_id: str, result: NodeResult) -> None:
        with self._lock:
            run = self._require(run_id)
            run.node_results[result.node_id] = result
            self._idem[result.idempotency_key] = result

    def get_by_idempotency(self, idempotency_key: str) -> NodeResult | None:
        with self._lock:
            return self._idem.get(idempotency_key)

    def put_idempotency(self, idempotency_key: str, result: NodeResult) -> None:
        with self._lock:
            self._idem[idempotency_key] = result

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
    """SQLite-backed store (path from SIL_RUNSTORE_PATH). Still keeps hot cache."""

    def __init__(self, path: str | Path) -> None:
        super().__init__()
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
        out = super().create(state)
        self._persist(out)
        return out

    def save(self, state: RunState) -> None:
        super().save(state)
        self._persist(state)

    def append_event(self, run_id: str, event: dict[str, object]) -> None:
        super().append_event(run_id, event)
        run = self.get(run_id)
        if run:
            self._persist(run)

    def append_node(self, run_id: str, result: NodeResult) -> None:
        super().append_node(run_id, result)
        run = self.get(run_id)
        if run:
            self._persist(run)
        self._conn.execute(
            "INSERT OR REPLACE INTO idem(idempotency_key, payload) VALUES (?, ?)",
            (result.idempotency_key, json.dumps(_node_to_dict(result))),
        )
        self._conn.commit()

    def _persist(self, state: RunState) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO runs(run_id, payload) VALUES (?, ?)",
            (state.run_id, json.dumps(_run_to_dict(state))),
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


def _run_to_dict(s: RunState) -> dict[str, object]:
    return {
        "run_id": s.run_id,
        "status": s.status,
        "recipe_id": s.recipe_id,
        "recipe_version": s.recipe_version,
        "intent": s.intent,
        "product": s.product,
        "tenant_id": s.tenant_id,
        "user_id": s.user_id,
        "node_results": {k: _node_to_dict(v) for k, v in s.node_results.items()},
        "events": s.events,
        "degraded_flags": s.degraded_flags,
        "spark_request_ids": s.spark_request_ids,
        "error": s.error,
        "budgets_consumed": s.budgets_consumed,
    }


def default_run_store() -> InMemoryRunStore:
    import os

    path = os.environ.get("SIL_RUNSTORE_PATH", "").strip()
    if path:
        return SqliteRunStore(path)
    return InMemoryRunStore()


# Re-export status types for convenience
__all__ = [
    "InMemoryRunStore",
    "NodeResult",
    "NodeStatus",
    "RunState",
    "RunStatus",
    "SqliteRunStore",
    "default_run_store",
]
