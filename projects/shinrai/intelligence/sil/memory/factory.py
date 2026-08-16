"""MemoryPort factory — desktop SQLite vs in-process (P5-M6)."""

from __future__ import annotations

from sil.config import SilConfig, load_sil_config
from sil.memory.conversation import HttpConversationStore, InMemoryConversationStore
from sil.memory.desktop_sqlite import (
    DesktopConversationStore,
    DesktopSemanticStore,
    DesktopSqliteMemoryBackend,
    DesktopWorkspaceStore,
)
from sil.memory.semantic import SemanticStore
from sil.memory.service import MemoryService
from sil.memory.workspace import WorkspaceStore
from sil.ports.memory import MemoryPort


def build_memory_port(
    *,
    environ: dict[str, str] | None = None,
    config: SilConfig | None = None,
) -> MemoryService:
    """Construct MemoryPort for the process.

    - ``desktop`` → SQLite lanes co-located at ``SIL_DESKTOP_STORE`` (no Hermes SessionDB)
    - otherwise → HttpConversationStore (falls back in-memory) + in-process workspace/semantic
    """
    cfg = config or load_sil_config(environ=environ)
    if cfg.state_mode == "desktop":
        backend = DesktopSqliteMemoryBackend(cfg.desktop_store_path)
        return MemoryService(
            conversation=DesktopConversationStore(backend),
            workspace=DesktopWorkspaceStore(backend),
            semantic=DesktopSemanticStore(backend),
        )
    return MemoryService(
        conversation=HttpConversationStore(),
        workspace=WorkspaceStore(),
        semantic=SemanticStore(),
    )


def default_memory_port(*, environ: dict[str, str] | None = None) -> MemoryPort:
    return build_memory_port(environ=environ)


def memory_backend_name(port: MemoryPort | MemoryService) -> str:
    """Observability helper for /health."""
    if isinstance(port, MemoryService):
        conv = port.conversation
        if isinstance(conv, DesktopConversationStore):
            return "desktop_sqlite"
        if isinstance(conv, InMemoryConversationStore):
            return "memory"
        if isinstance(conv, HttpConversationStore):
            return "http_or_memory"
    return type(port).__name__
