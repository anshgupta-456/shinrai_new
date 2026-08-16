"""Workspace facts adapter — per (tenant, product); compact only (P4-M8)."""

from __future__ import annotations

import threading

from sil.dto.memory import (
    MemoryBlock,
    MemoryFact,
    MemoryNamespace,
    MemoryRecallResult,
)
from sil.errors import ValidationError
from sil.memory.conversation import _assert_ns


class WorkspaceStore:
    """In-process workspace facts. Explicit writes only."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # ns_key -> {fact_key: MemoryFact}
        self._facts: dict[str, dict[str, MemoryFact]] = {}

    def recall(self, ns: MemoryNamespace) -> MemoryRecallResult:
        _assert_ns(ns)
        with self._lock:
            bucket = self._facts.get(ns.key(), {})
            blocks = tuple(
                MemoryBlock(
                    lane="workspace",
                    text=f"{f.key}: {f.value}",
                    source_key=f.key,
                )
                for f in bucket.values()
                if f.tenant_id == ns.tenant_id and f.product == ns.product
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
        # Compact: reject huge dumps (silent model dump guard).
        if len(fact.value) > 2000:
            raise ValidationError(
                "sil.memory.too_large",
                "workspace fact value exceeds 2000 chars",
                field="value",
            )
        with self._lock:
            bucket = self._facts.setdefault(ns.key(), {})
            bucket[fact.key] = fact
