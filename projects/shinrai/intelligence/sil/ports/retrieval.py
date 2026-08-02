"""RetrievalPort protocol (stub until dual-adapter fills OAD-P4-2)."""

from __future__ import annotations

from typing import Any, Protocol


class RetrievalPort(Protocol):
    def search(self, query: str, *, doc_ids: list[str] | None = None) -> list[dict[str, Any]]: ...

    def index_check(self, doc_ids: list[str]) -> dict[str, bool]: ...


class NullRetrieval:
    """Fail-soft empty retrieval for executor fixtures."""

    def search(self, query: str, *, doc_ids: list[str] | None = None) -> list[dict[str, Any]]:
        del query, doc_ids
        return []

    def index_check(self, doc_ids: list[str]) -> dict[str, bool]:
        return {d: True for d in doc_ids}
