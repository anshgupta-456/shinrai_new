"""Desktop-local SQLite MemoryPort backends (P5-M6).

Co-located with RunStore under ``SIL_DESKTOP_STORE`` (schema v2+).
Hermes SessionDB is never opened — SIL chat resume is product/desktop-owned.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sil.dto.memory import (
    ConversationTurn,
    ConversationWindow,
    MemoryBlock,
    MemoryFact,
    MemoryNamespace,
    MemoryRecallResult,
)
from sil.errors import ValidationError
from sil.memory.conversation import _assert_ns, summary_every_n
from sil.runstore.migrations import apply_migrations


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class DesktopSqliteMemoryBackend:
    """Shared WAL connection for conversation / workspace / semantic lanes."""

    backend_name = "desktop_sqlite"

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            apply_migrations(self._conn)
        from sil.runstore.migrations import get_schema_version

        self.schema_version_current = get_schema_version(self._conn)

    def health_info(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "path": str(self.path),
            "schema_version": self.schema_version_current,
            "hermes_sessiondb": False,
        }

    def close(self) -> None:
        with self._lock:
            if getattr(self, "_closed", False):
                return
            self._conn.close()
            self._closed = True


class DesktopConversationStore:
    """Durable conversation turns + rolling summary — not Hermes SessionDB."""

    def __init__(self, backend: DesktopSqliteMemoryBackend) -> None:
        self._b = backend

    def health_info(self) -> dict[str, Any]:
        return self._b.health_info()

    def close(self) -> None:
        self._b.close()

    def get_window(self, ns: MemoryNamespace) -> ConversationWindow:
        _assert_ns(ns)
        key = ns.conversation_key()
        with self._b._lock:
            meta = self._b._conn.execute(
                "SELECT summary FROM memory_conversation_meta WHERE conversation_key = ?",
                (key,),
            ).fetchone()
            rows = self._b._conn.execute(
                """
                SELECT role, text, turn_index FROM memory_conversation_turns
                WHERE conversation_key = ? AND tenant_id = ? AND product = ?
                ORDER BY turn_index ASC
                """,
                (key, ns.tenant_id, ns.product),
            ).fetchall()
        turns = tuple(
            ConversationTurn(
                role=str(r["role"]),
                text=str(r["text"]),
                turn_index=int(r["turn_index"]),
            )
            for r in rows
        )
        return ConversationWindow(
            turns=turns,
            summary=str(meta["summary"]) if meta else "",
            summary_triggered=False,
        )

    def append_turn(self, ns: MemoryNamespace, turn: ConversationTurn) -> ConversationWindow:
        _assert_ns(ns)
        key = ns.conversation_key()
        cid = ns.conversation_id or "_"
        now = _utc_now_iso()
        with self._b._lock:
            self._b._conn.execute(
                """
                INSERT INTO memory_conversation_meta(
                  conversation_key, tenant_id, product, conversation_id, summary, updated_at
                ) VALUES (?, ?, ?, ?, '', ?)
                ON CONFLICT(conversation_key) DO UPDATE SET updated_at = excluded.updated_at
                """,
                (key, ns.tenant_id, ns.product, cid, now),
            )
            row = self._b._conn.execute(
                "SELECT COUNT(*) AS c FROM memory_conversation_turns WHERE conversation_key = ?",
                (key,),
            ).fetchone()
            idx = turn.turn_index if turn.turn_index else int(row["c"] if row else 0)
            self._b._conn.execute(
                """
                INSERT INTO memory_conversation_turns(
                  conversation_key, tenant_id, product, turn_index, role, text
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (key, ns.tenant_id, ns.product, idx, turn.role, turn.text),
            )
            self._b._conn.commit()
        return self.get_window(ns)

    def set_summary(self, ns: MemoryNamespace, summary: str) -> None:
        _assert_ns(ns)
        key = ns.conversation_key()
        cid = ns.conversation_id or "_"
        now = _utc_now_iso()
        with self._b._lock:
            self._b._conn.execute(
                """
                INSERT INTO memory_conversation_meta(
                  conversation_key, tenant_id, product, conversation_id, summary, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(conversation_key) DO UPDATE SET
                  summary = excluded.summary,
                  updated_at = excluded.updated_at
                """,
                (key, ns.tenant_id, ns.product, cid, summary, now),
            )
            self._b._conn.commit()

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow:
        window = self.get_window(ns)
        n = summary_every_n()
        if n <= 0 or len(window.turns) < n:
            return window
        keep = max(2, n // 2)
        older = window.turns[:-keep] if len(window.turns) > keep else ()
        if older:
            older_bits = [f"{t.role}: {t.text[:80]}" for t in older]
            summary = "SUMMARY: " + " | ".join(older_bits)
        else:
            lines = [f"{t.role}: {t.text[:120]}" for t in window.turns[-n:]]
            summary = " | ".join(lines)
        key = ns.conversation_key()
        with self._b._lock:
            self._b._conn.execute(
                "DELETE FROM memory_conversation_turns WHERE conversation_key = ?",
                (key,),
            )
            for i, t in enumerate(window.turns[-keep:]):
                self._b._conn.execute(
                    """
                    INSERT INTO memory_conversation_turns(
                      conversation_key, tenant_id, product, turn_index, role, text
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (key, ns.tenant_id, ns.product, i, t.role, t.text),
                )
            self._b._conn.commit()
        self.set_summary(ns, summary)
        out = self.get_window(ns)
        return ConversationWindow(
            turns=out.turns,
            summary=out.summary,
            summary_triggered=True,
        )


class DesktopWorkspaceStore:
    def __init__(self, backend: DesktopSqliteMemoryBackend) -> None:
        self._b = backend

    def recall(self, ns: MemoryNamespace) -> MemoryRecallResult:
        _assert_ns(ns)
        with self._b._lock:
            rows = self._b._conn.execute(
                """
                SELECT fact_key, value FROM memory_workspace_facts
                WHERE ns_key = ? AND tenant_id = ? AND product = ?
                """,
                (ns.key(), ns.tenant_id, ns.product),
            ).fetchall()
        blocks = tuple(
            MemoryBlock(
                lane="workspace",
                text=f"{r['fact_key']}: {r['value']}",
                source_key=str(r["fact_key"]),
            )
            for r in rows
        )
        return MemoryRecallResult(blocks=blocks, ok=True)

    def write(self, ns: MemoryNamespace, fact: MemoryFact) -> None:
        _assert_ns(ns)
        if fact.tenant_id != ns.tenant_id or fact.product != ns.product:
            raise ValidationError(
                "sil.memory.ns_mismatch",
                "fact tenant/product must match namespace",
                field="fact",
            )
        if fact.lane != "workspace":
            raise ValidationError(
                "sil.memory.wrong_lane",
                "workspace store only accepts workspace lane",
                field="lane",
            )
        if len(fact.value) > 2000:
            raise ValidationError(
                "sil.memory.too_large",
                "workspace fact value exceeds 2000 chars",
                field="value",
            )
        now = _utc_now_iso()
        with self._b._lock:
            self._b._conn.execute(
                """
                INSERT INTO memory_workspace_facts(
                  ns_key, tenant_id, product, fact_key, value, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(ns_key, fact_key) DO UPDATE SET
                  value = excluded.value,
                  updated_at = excluded.updated_at
                """,
                (ns.key(), ns.tenant_id, ns.product, fact.key, fact.value, now),
            )
            self._b._conn.commit()


class DesktopSemanticStore:
    """Local semantic lane for desktop — optional GBrain HTTP is not required."""

    def __init__(self, backend: DesktopSqliteMemoryBackend) -> None:
        self._b = backend
        self.degraded = False

    def recall(
        self, ns: MemoryNamespace, *, query: str, top_k: int = 5
    ) -> MemoryRecallResult:
        _assert_ns(ns)
        with self._b._lock:
            rows = self._b._conn.execute(
                """
                SELECT fact_key, value FROM memory_semantic_facts
                WHERE ns_key = ? AND tenant_id = ? AND product = ?
                ORDER BY id ASC
                """,
                (ns.key(), ns.tenant_id, ns.product),
            ).fetchall()
        q = query.lower().strip()
        scored: list[tuple[float, sqlite3.Row]] = []
        for r in rows:
            hay = f"{r['fact_key']} {r['value']}".lower()
            score = 1.0 if q and q in hay else (0.1 if not q else 0.0)
            if score > 0 or not q:
                scored.append((score if q else 0.5, r))
        scored.sort(key=lambda x: -x[0])
        blocks = tuple(
            MemoryBlock(
                lane="semantic",
                text=str(r["value"]),
                source_key=str(r["fact_key"]),
                score=s,
            )
            for s, r in scored[:top_k]
        )
        return MemoryRecallResult(blocks=blocks, ok=True)

    def write(self, ns: MemoryNamespace, fact: MemoryFact) -> None:
        _assert_ns(ns)
        if fact.tenant_id != ns.tenant_id or fact.product != ns.product:
            raise ValidationError(
                "sil.memory.ns_mismatch",
                "fact tenant/product must match namespace",
                field="fact",
            )
        if fact.lane != "semantic":
            raise ValidationError(
                "sil.memory.wrong_lane",
                "semantic store only accepts semantic lane",
                field="lane",
            )
        now = _utc_now_iso()
        with self._b._lock:
            self._b._conn.execute(
                """
                INSERT INTO memory_semantic_facts(
                  ns_key, tenant_id, product, fact_key, value, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ns.key(), ns.tenant_id, ns.product, fact.key, fact.value, now),
            )
            self._b._conn.commit()
