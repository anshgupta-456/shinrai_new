"""Versioned schema migrations for desktop RunStore + MemoryPort (P5-M2 / P5-M6)."""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 3

_MIGRATIONS: dict[int, str] = {
    1: """
    CREATE TABLE IF NOT EXISTS schema_meta (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS runs (
      run_id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL,
      product TEXT NOT NULL,
      status TEXT NOT NULL,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      payload TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_runs_tenant_product
      ON runs(tenant_id, product);
    CREATE INDEX IF NOT EXISTS idx_runs_created_at
      ON runs(created_at);
    CREATE TABLE IF NOT EXISTS idem (
      idempotency_key TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL,
      product TEXT NOT NULL,
      run_id TEXT,
      payload TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_idem_ns
      ON idem(tenant_id, product);
    """,
    2: """
    CREATE TABLE IF NOT EXISTS memory_conversation_meta (
      conversation_key TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL,
      product TEXT NOT NULL,
      conversation_id TEXT NOT NULL,
      summary TEXT NOT NULL DEFAULT '',
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_mem_conv_ns
      ON memory_conversation_meta(tenant_id, product);
    CREATE TABLE IF NOT EXISTS memory_conversation_turns (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      conversation_key TEXT NOT NULL,
      tenant_id TEXT NOT NULL,
      product TEXT NOT NULL,
      turn_index INTEGER NOT NULL,
      role TEXT NOT NULL,
      text TEXT NOT NULL,
      UNIQUE(conversation_key, turn_index)
    );
    CREATE INDEX IF NOT EXISTS idx_mem_turns_ns
      ON memory_conversation_turns(tenant_id, product);
    CREATE TABLE IF NOT EXISTS memory_workspace_facts (
      ns_key TEXT NOT NULL,
      tenant_id TEXT NOT NULL,
      product TEXT NOT NULL,
      fact_key TEXT NOT NULL,
      value TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      PRIMARY KEY (ns_key, fact_key)
    );
    CREATE INDEX IF NOT EXISTS idx_mem_ws_ns
      ON memory_workspace_facts(tenant_id, product);
    CREATE TABLE IF NOT EXISTS memory_semantic_facts (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ns_key TEXT NOT NULL,
      tenant_id TEXT NOT NULL,
      product TEXT NOT NULL,
      fact_key TEXT NOT NULL,
      value TEXT NOT NULL,
      created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_mem_sem_ns
      ON memory_semantic_facts(tenant_id, product);
    """,
    # v3: append-only run event journal.
    #
    # Events used to live inside `runs.payload`, so every appended event rewrote
    # the whole run row — O(n^2) JSON serialization + one commit per event over a
    # growing blob (measured 0.37ms/event at 50 events, 3.43ms/event at 800).
    # One INSERT per event makes it O(1); `runs.payload` no longer carries them.
    3: """
    CREATE TABLE IF NOT EXISTS run_events (
      run_id TEXT NOT NULL,
      seq INTEGER NOT NULL,
      tenant_id TEXT NOT NULL,
      product TEXT NOT NULL,
      payload TEXT NOT NULL,
      PRIMARY KEY (run_id, seq)
    );
    CREATE INDEX IF NOT EXISTS idx_run_events_ns
      ON run_events(tenant_id, product);
    """,
}


def get_schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_meta'"
    ).fetchone()
    if row is None:
        return 0
    ver = conn.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    if ver is None:
        return 0
    try:
        return int(ver[0])
    except (TypeError, ValueError):
        return 0


def apply_migrations(conn: sqlite3.Connection) -> int:
    """Apply pending migrations up to SCHEMA_VERSION. Returns final version."""
    current = get_schema_version(conn)
    for version in range(current + 1, SCHEMA_VERSION + 1):
        sql = _MIGRATIONS.get(version)
        if sql is None:
            raise RuntimeError(f"missing migration for schema version {version}")
        conn.executescript(sql)
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('schema_version', ?)",
            (str(version),),
        )
        conn.commit()
    return get_schema_version(conn)


def migrate_down_to(conn: sqlite3.Connection, target: int) -> int:
    """Smoke-only down-migration: wipe schema tables when target < current.

    Enterprise deploys never call this in production — tests only.
    """
    if target < 0:
        raise ValueError("target schema version must be >= 0")
    current = get_schema_version(conn)
    if target >= current:
        return current
    # Drop newer tables first when stepping down.
    if current >= 3 and target < 3:
        conn.executescript("DROP TABLE IF EXISTS run_events;")
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('schema_version', '2')"
        )
        conn.commit()
        current = 2
        if target == 2:
            return 2
    if current >= 2 and target < 2:
        conn.executescript(
            """
            DROP TABLE IF EXISTS memory_semantic_facts;
            DROP TABLE IF EXISTS memory_workspace_facts;
            DROP TABLE IF EXISTS memory_conversation_turns;
            DROP TABLE IF EXISTS memory_conversation_meta;
            """
        )
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('schema_version', '1')"
        )
        conn.commit()
        current = 1
        if target == 1:
            return 1
    # v1 → 0: drop application tables (keep file).
    conn.executescript(
        """
        DROP TABLE IF EXISTS idem;
        DROP TABLE IF EXISTS runs;
        DROP TABLE IF EXISTS schema_meta;
        """
    )
    conn.commit()
    if target == 0:
        return 0
    return apply_migrations(conn)
