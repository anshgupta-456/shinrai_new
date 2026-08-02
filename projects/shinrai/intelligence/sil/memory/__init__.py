"""MemoryPort façade (P4-M8 / P5-M6) — no Spark persistence."""

from __future__ import annotations

from sil.memory.conversation import HttpConversationStore, InMemoryConversationStore
from sil.memory.factory import build_memory_port, memory_backend_name
from sil.memory.service import MemoryService

__all__ = [
    "HttpConversationStore",
    "InMemoryConversationStore",
    "MemoryService",
    "build_memory_port",
    "default_memory_port",
    "memory_backend_name",
]


def default_memory_port(
    *, environ: dict[str, str] | None = None
) -> MemoryService:
    return build_memory_port(environ=environ)
