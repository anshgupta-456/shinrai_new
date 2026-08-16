"""Concurrency regression tests for the durable RunStores.

The desktop store shares one ``sqlite3.Connection`` across threads
(``check_same_thread=False``). Statement+commit pairs must therefore be
serialized under the store lock. Without it, the GA configuration
(``SIL_STATE_MODE=desktop`` behind ``ThreadingHTTPServer``) failed *every*
concurrent run with InterfaceError / "cannot commit - no transaction is
active" and silently dropped most journal rows.

These tests are the mutation proof: remove the ``with self._lock`` blocks in
``sil/runstore/desktop_sqlite.py`` and they go red.
"""

from __future__ import annotations

import threading
from pathlib import Path

from sil.config import load_sil_config
from sil.dto.dag import DagNode, ExecutionDAG, NodeBudget
from sil.dto.run import NodeResult, RunState
from sil.exec.executor import Executor
from sil.runstore import build_run_store
from sil.runstore.state import SqliteRunStore

_WORKERS = 8
_PER_WORKER = 60


def _desktop_config(tmp_path: Path, name: str = "runs.db"):
    return load_sil_config(
        environ={
            "SIL_STATE_MODE": "desktop",
            "SIL_DESKTOP_STORE": str(tmp_path / name),
            "SIL_DURABLE_PAYLOAD_MODE": "metadata",
            "SIL_RUN_RETENTION_DAYS": "30",
        }
    )


def _state(run_id: str) -> RunState:
    return RunState(
        run_id=run_id,
        status="pending",
        recipe_id="chat.simple",
        recipe_version="1",
        intent="chat",
        product="corporate",
        tenant_id="t1",
        user_id="u1",
    )


def _linear_dag() -> ExecutionDAG:
    def node(nid: str, deps: tuple[str, ...], op: str) -> DagNode:
        return DagNode(
            node_id=nid,
            op=op,  # type: ignore[arg-type]
            deps=deps,
            inputs={},
            budget=NodeBudget(),
            degrade_alternate=None,
            idempotency_key_template="{run_id}:" + nid,
        )

    return ExecutionDAG(
        run_recipe_id="chat.simple",
        recipe_version="1",
        nodes=(
            node("assemble", (), "context.assemble"),
            node("respond", ("assemble",), "respond.stream"),
        ),
        routing_snapshot={},
        tool_allowlist=(),
    )


def _run_threads(target, count: int) -> None:
    threads = [threading.Thread(target=target, args=(i,)) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def test_desktop_store_survives_concurrent_writers(tmp_path: Path) -> None:
    """Parallel append_node / put_idempotency / append_event lose nothing."""
    store = build_run_store(config=_desktop_config(tmp_path))
    store.create(_state("cc"))
    errors: list[str] = []

    def worker(w: int) -> None:
        try:
            for i in range(_PER_WORKER):
                key = f"cc:n{w}_{i}"
                result = NodeResult(
                    node_id=f"n{w}_{i}",
                    status="completed",
                    output={"text": "y" * 40},
                    error=None,
                    attempts=1,
                    idempotency_key=key,
                )
                store.append_node("cc", result)
                store.put_idempotency(key, result)
                store.append_event("cc", {"type": "node_finished", "node_id": f"n{w}_{i}"})
        except Exception as exc:  # pragma: no cover - failure path is the assertion
            errors.append(f"{type(exc).__name__}: {exc}")

    try:
        _run_threads(worker, _WORKERS)
        assert errors == []
        run = store.get("cc")
        assert run is not None
        assert len(run.node_results) == _WORKERS * _PER_WORKER
    finally:
        store.close()


def test_desktop_store_concurrent_writes_are_durable(tmp_path: Path) -> None:
    """Everything written concurrently is still there after reopen."""
    cfg = _desktop_config(tmp_path)
    store = build_run_store(config=cfg)
    store.create(_state("cc"))

    def worker(w: int) -> None:
        for i in range(_PER_WORKER):
            store.append_event("cc", {"type": "token", "w": w, "i": i})

    try:
        _run_threads(worker, _WORKERS)
    finally:
        store.close()

    reopened = build_run_store(config=cfg)
    try:
        run = reopened.get("cc")
        assert run is not None
        assert len(run.events) == _WORKERS * _PER_WORKER
    finally:
        reopened.close()


def test_concurrent_runs_on_shared_desktop_store(tmp_path: Path) -> None:
    """One shared store + many in-flight runs — the ThreadingHTTPServer shape."""
    store = build_run_store(config=_desktop_config(tmp_path))
    dag = _linear_dag()
    outcomes: dict[str, str] = {}

    def request(i: int) -> None:
        run_id = f"req{i}"
        try:
            state = _state(run_id)
            store.create(state)
            outcomes[run_id] = Executor(store=store).run(dag, state).status
        except Exception as exc:  # pragma: no cover - failure path is the assertion
            outcomes[run_id] = f"EXCEPTION:{type(exc).__name__}:{exc}"

    try:
        _run_threads(request, 12)
        assert len(outcomes) == 12
        assert set(outcomes.values()) == {"completed"}, outcomes
    finally:
        store.close()


def test_legacy_sqlite_store_survives_concurrent_writers(tmp_path: Path) -> None:
    """The appliance-transitional store has the same shared-connection hazard."""
    store = SqliteRunStore(tmp_path / "legacy.db")
    store.create(_state("cc"))
    errors: list[str] = []

    def worker(w: int) -> None:
        try:
            for i in range(_PER_WORKER):
                store.append_event("cc", {"type": "token", "w": w, "i": i})
        except Exception as exc:  # pragma: no cover - failure path is the assertion
            errors.append(f"{type(exc).__name__}: {exc}")

    try:
        _run_threads(worker, _WORKERS)
        assert errors == []
        run = store.get("cc")
        assert run is not None
        assert len(run.events) == _WORKERS * _PER_WORKER
    finally:
        store.close()
