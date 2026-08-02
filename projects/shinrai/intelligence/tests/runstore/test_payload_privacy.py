"""P5-M1 — durable payload privacy + retention mutation tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sil.config import load_sil_config
from sil.dto.run import NodeResult, RunState
from sil.errors import ConfigError
from sil.runstore.privacy import dump_contains_body_keys
from sil.runstore.state import InMemoryRunStore, SqliteRunStore, default_run_store


def _state(run_id: str = "run-priv-1") -> RunState:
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


def _fat_node(node_id: str = "ctx") -> NodeResult:
    return NodeResult(
        node_id=node_id,
        status="completed",
        output={
            "prompt": "SYSTEM: secret tenant data\nUSER: hello",
            "text": "model completion with secrets",
            "content": "also body",
            "alias": "genius",
            "token_count": 42,
            "digest": "abc123",
        },
        error=None,
        attempts=1,
        idempotency_key=f"idem-{node_id}",
    )


def test_default_mode_is_metadata() -> None:
    cfg = load_sil_config(environ={})
    assert cfg.durable_payload_mode == "metadata"
    assert cfg.run_retention_days == 30


def test_invalid_mode_fail_closed() -> None:
    with pytest.raises(ConfigError, match="durable_payload_mode"):
        load_sil_config(environ={"SIL_DURABLE_PAYLOAD_MODE": "everything"})


def test_metadata_strips_bodies_from_store_dump() -> None:
    store = InMemoryRunStore(payload_mode="metadata", retention_days=0)
    store.create(_state())
    store.append_node("run-priv-1", _fat_node())
    # Hot get keeps bodies for live DAG execution
    hot = store.get("run-priv-1")
    assert hot is not None
    assert "prompt" in hot.node_results["ctx"].output
    # Durable dump strips bodies
    dump = store.dump_run("run-priv-1")
    assert dump is not None
    assert not dump_contains_body_keys(dump)
    node = dump["node_results"]["ctx"]
    assert isinstance(node, dict)
    out = node["output"]
    assert isinstance(out, dict)
    assert "prompt" not in out
    assert "text" not in out
    assert "content" not in out
    assert out.get("alias") == "genius"
    assert out.get("token_count") == 42
    assert out.get("digest") == "abc123"


def test_mutation_full_off_bodies_absent() -> None:
    """Mutation: full mode unset / metadata ⇒ bodies absent even if handler wrote them."""
    store = default_run_store(environ={})  # default metadata
    store.create(_state("run-mut"))
    store.append_node("run-mut", _fat_node("gen"))
    dump = store.dump_run("run-mut")
    assert dump is not None
    assert not dump_contains_body_keys(dump)


def test_redacted_mode_placeholders() -> None:
    store = InMemoryRunStore(payload_mode="redacted", retention_days=0)
    store.create(_state("run-red"))
    store.append_node("run-red", _fat_node("gen"))
    dump = store.dump_run("run-red")
    assert dump is not None
    out = dump["node_results"]["gen"]["output"]  # type: ignore[index]
    prompt = "SYSTEM: secret tenant data\nUSER: hello"
    assert out["prompt"] == f"[redacted:{len(prompt)}]"
    assert out["text"].startswith("[redacted:")
    assert out["alias"] == "genius"


def test_full_mode_keeps_bodies() -> None:
    store = InMemoryRunStore(payload_mode="full", retention_days=0)
    store.create(_state("run-full"))
    store.append_node("run-full", _fat_node("gen"))
    dump = store.dump_run("run-full")
    assert dump is not None
    out = dump["node_results"]["gen"]["output"]  # type: ignore[index]
    assert out["prompt"].startswith("SYSTEM:")
    assert out["text"] == "model completion with secrets"


def test_event_bodies_stripped() -> None:
    store = InMemoryRunStore(payload_mode="metadata", retention_days=0)
    store.create(_state("run-ev"))
    store.append_event(
        "run-ev",
        {"type": "token", "text": "secret token stream", "index": 1},
    )
    dump = store.dump_run("run-ev")
    assert dump is not None
    assert not dump_contains_body_keys(dump)
    ev = dump["events"][0]
    assert isinstance(ev, dict)
    assert "text" not in ev
    assert ev.get("type") == "token"
    assert ev.get("index") == 1


def test_retention_gc_deletes_expired_keeps_fresh() -> None:
    store = InMemoryRunStore(payload_mode="metadata", retention_days=7)
    old = _state("run-old")
    old.created_at = (
        datetime.now(UTC) - timedelta(days=30)
    ).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    # Bypass create() GC timestamp fill by inserting via unlocked path: create
    # preserves non-empty created_at; retention_days>0 GC runs on create of peers.
    store.create(old)
    assert store.get("run-old") is not None

    fresh = _state("run-new")
    store.create(fresh)
    # Creating the fresh run triggers GC → old (30d) should already be gone.
    assert store.get("run-old") is None
    assert store.get("run-new") is not None

    # Explicit GC is a no-op when nothing else is expired.
    assert store.gc_expired() == 0
    assert store.get("run-new") is not None


def test_sqlite_dump_also_sanitized(tmp_path: Path) -> None:
    path = tmp_path / "runs.db"
    with SqliteRunStore(path, payload_mode="metadata", retention_days=0) as store:
        store.create(_state("run-sql"))
        store.append_node("run-sql", _fat_node("gen"))
        row = store._conn.execute(
            "SELECT payload FROM runs WHERE run_id = ?", ("run-sql",)
        ).fetchone()
        assert row is not None
        payload = json.loads(row[0])
        assert not dump_contains_body_keys(payload)
        idem_row = store._conn.execute(
            "SELECT payload FROM idem WHERE idempotency_key = ?", ("idem-gen",)
        ).fetchone()
        assert idem_row is not None
        idem_payload = json.loads(idem_row[0])
        assert "prompt" not in idem_payload.get("output", {})
