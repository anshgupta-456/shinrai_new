"""Semantic memory adapter — GBrain /memory/* lane (not doc RAG) (P4-M8)."""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from typing import Any

from sil.dto.memory import (
    MemoryBlock,
    MemoryFact,
    MemoryNamespace,
    MemoryRecallResult,
)
from sil.errors import ValidationError
from sil.memory.conversation import _assert_ns


class SemanticStore:
    """
    Semantic memory separate from doc RAG.
    In-memory for hermetic tests; optional HTTP to SIL_GBRAIN_MEMORY_URL.
    """

    def __init__(self, base_url: str | None = None, *, timeout_s: float = 15.0) -> None:
        self.base_url = (
            base_url
            if base_url is not None
            else os.environ.get("SIL_GBRAIN_MEMORY_URL", "").strip()
        )
        self.timeout_s = timeout_s
        self._lock = threading.RLock()
        self._local: dict[str, list[MemoryFact]] = {}
        self.degraded = False

    def recall(
        self, ns: MemoryNamespace, *, query: str, top_k: int = 5
    ) -> MemoryRecallResult:
        _assert_ns(ns)
        if self.base_url:
            try:
                return self._http_recall(ns, query=query, top_k=top_k)
            except Exception:
                self.degraded = True
                # fall through to local
        with self._lock:
            facts = [
                f
                for f in self._local.get(ns.key(), [])
                if f.tenant_id == ns.tenant_id and f.product == ns.product
            ]
        # Naive lexical filter — not doc RAG fusion.
        q = query.lower().strip()
        scored: list[tuple[float, MemoryFact]] = []
        for f in facts:
            hay = f"{f.key} {f.value}".lower()
            score = 1.0 if q and q in hay else (0.1 if not q else 0.0)
            if score > 0 or not q:
                scored.append((score if q else 0.5, f))
        scored.sort(key=lambda x: -x[0])
        blocks = tuple(
            MemoryBlock(
                lane="semantic",
                text=f.value,
                source_key=f.key,
                score=s,
            )
            for s, f in scored[:top_k]
        )
        flags = ("memory_degraded",) if self.degraded else ()
        return MemoryRecallResult(blocks=blocks, degraded_flags=flags, ok=True)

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
        if self.base_url:
            try:
                self._http_write(ns, fact)
                return
            except Exception:
                self.degraded = True
        with self._lock:
            self._local.setdefault(ns.key(), []).append(fact)

    def _http_recall(
        self, ns: MemoryNamespace, *, query: str, top_k: int
    ) -> MemoryRecallResult:
        raw = self._request(
            "/memory/search",
            {
                "tenant_id": ns.tenant_id,
                "product": ns.product,
                "query": query,
                "top_k": top_k,
                "lane": "semantic",
            },
        )
        blocks = []
        for item in raw.get("results") or []:
            if not isinstance(item, dict):
                continue
            blocks.append(
                MemoryBlock(
                    lane="semantic",
                    text=str(item.get("text") or item.get("value") or ""),
                    source_key=str(item.get("key") or ""),
                    score=float(item.get("score") or 0.0),
                )
            )
        return MemoryRecallResult(blocks=tuple(blocks), ok=True)

    def _http_write(self, ns: MemoryNamespace, fact: MemoryFact) -> None:
        self._request(
            "/memory/write",
            {
                "tenant_id": ns.tenant_id,
                "product": ns.product,
                "key": fact.key,
                "value": fact.value,
                "lane": "semantic",
            },
        )

    def _request(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        url = self.base_url.rstrip("/") + path
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                parsed = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"memory HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"memory connection: {exc.reason}") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("memory non-object")
        return parsed
