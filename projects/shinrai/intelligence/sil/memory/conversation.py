"""Conversation turns + rolling summary adapter (P4-M8)."""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from typing import Any

from sil.dto.memory import ConversationTurn, ConversationWindow, MemoryNamespace
from sil.errors import ValidationError


def summary_every_n() -> int:
    return int(os.environ.get("SIL_MEMORY_SUMMARY_EVERY_N", "6"))


def _assert_ns(ns: MemoryNamespace) -> None:
    if not ns.tenant_id or not ns.product:
        raise ValidationError(
            "sil.memory.unbound_ns",
            "tenant_id and product required for memory namespace",
            field="namespace",
        )
    if ns.product not in {"corporate", "education", "factory"}:
        raise ValidationError(
            "sil.memory.bad_product",
            f"invalid product: {ns.product!r}",
            field="product",
        )


class InMemoryConversationStore:
    """Hermetic product-conversation store (ns-isolated). Not Spark."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # key -> {turns: list[dict], summary: str}
        self._data: dict[str, dict[str, Any]] = {}

    def get_window(self, ns: MemoryNamespace) -> ConversationWindow:
        _assert_ns(ns)
        with self._lock:
            row = self._data.get(ns.conversation_key(), {"turns": [], "summary": ""})
            turns = tuple(
                ConversationTurn(
                    role=str(t["role"]),
                    text=str(t["text"]),
                    turn_index=int(t.get("turn_index", i)),
                )
                for i, t in enumerate(row.get("turns") or [])
            )
            return ConversationWindow(
                turns=turns,
                summary=str(row.get("summary") or ""),
                summary_triggered=False,
            )

    def append_turn(self, ns: MemoryNamespace, turn: ConversationTurn) -> ConversationWindow:
        _assert_ns(ns)
        with self._lock:
            key = ns.conversation_key()
            row = self._data.setdefault(key, {"turns": [], "summary": ""})
            idx = len(row["turns"])
            row["turns"].append(
                {
                    "role": turn.role,
                    "text": turn.text,
                    "turn_index": turn.turn_index if turn.turn_index else idx,
                }
            )
            return self.get_window(ns)

    def set_summary(self, ns: MemoryNamespace, summary: str) -> None:
        _assert_ns(ns)
        with self._lock:
            key = ns.conversation_key()
            row = self._data.setdefault(key, {"turns": [], "summary": ""})
            row["summary"] = summary

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow:
        """Trigger rolling summary when turn count exceeds N (design §17)."""
        window = self.get_window(ns)
        n = summary_every_n()
        if n <= 0 or len(window.turns) < n:
            return window
        # Deterministic extractive summary (no LLM / no Spark) — honesty over flair.
        lines = [f"{t.role}: {t.text[:120]}" for t in window.turns[-n:]]
        summary = " | ".join(lines)
        # Keep last (n//2) raw turns + summary of older
        keep = max(2, n // 2)
        older = window.turns[:-keep] if len(window.turns) > keep else ()
        if older:
            older_bits = [f"{t.role}: {t.text[:80]}" for t in older]
            summary = "SUMMARY: " + " | ".join(older_bits)
        self.set_summary(ns, summary)
        # Persist: replace store turns with tail only
        with self._lock:
            key = ns.conversation_key()
            row = self._data.setdefault(key, {"turns": [], "summary": ""})
            tail = list(row["turns"][-keep:])
            row["turns"] = tail
            row["summary"] = summary
        out = self.get_window(ns)
        return ConversationWindow(
            turns=out.turns,
            summary=out.summary,
            summary_triggered=True,
        )


class HttpConversationStore:
    """Optional product conversation HTTP adapter."""

    def __init__(self, base_url: str | None = None, *, timeout_s: float = 15.0) -> None:
        self.base_url = (
            base_url
            if base_url is not None
            else os.environ.get("SIL_CONVERSATION_STORE_URL", "").strip()
        )
        self.timeout_s = timeout_s
        self._fallback = InMemoryConversationStore()
        self.degraded = False

    def get_window(self, ns: MemoryNamespace) -> ConversationWindow:
        if not self.base_url:
            return self._fallback.get_window(ns)
        try:
            raw = self._request(
                "POST",
                "/v1/conversation/get",
                {
                    "tenant_id": ns.tenant_id,
                    "product": ns.product,
                    "user_id": ns.user_id,
                    "conversation_id": ns.conversation_id,
                },
            )
            turns = tuple(
                ConversationTurn(
                    role=str(t.get("role") or "user"),
                    text=str(t.get("text") or ""),
                    turn_index=int(t.get("turn_index", i)),
                )
                for i, t in enumerate(raw.get("turns") or [])
                if isinstance(t, dict)
            )
            return ConversationWindow(
                turns=turns,
                summary=str(raw.get("summary") or ""),
            )
        except Exception:
            self.degraded = True
            return self._fallback.get_window(ns)

    def append_turn(self, ns: MemoryNamespace, turn: ConversationTurn) -> ConversationWindow:
        if not self.base_url:
            return self._fallback.append_turn(ns, turn)
        try:
            self._request(
                "POST",
                "/v1/conversation/append",
                {
                    "tenant_id": ns.tenant_id,
                    "product": ns.product,
                    "user_id": ns.user_id,
                    "conversation_id": ns.conversation_id,
                    "turn": {
                        "role": turn.role,
                        "text": turn.text,
                        "turn_index": turn.turn_index,
                    },
                },
            )
            return self.get_window(ns)
        except Exception:
            self.degraded = True
            return self._fallback.append_turn(ns, turn)

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow:
        if not self.base_url:
            return self._fallback.maybe_summarize(ns)
        try:
            raw = self._request(
                "POST",
                "/v1/conversation/summarize",
                {
                    "tenant_id": ns.tenant_id,
                    "product": ns.product,
                    "conversation_id": ns.conversation_id,
                    "every_n": summary_every_n(),
                },
            )
            return ConversationWindow(
                turns=tuple(
                    ConversationTurn(
                        role=str(t.get("role") or "user"),
                        text=str(t.get("text") or ""),
                        turn_index=int(t.get("turn_index", i)),
                    )
                    for i, t in enumerate(raw.get("turns") or [])
                    if isinstance(t, dict)
                ),
                summary=str(raw.get("summary") or ""),
                summary_triggered=bool(raw.get("summary_triggered")),
            )
        except Exception:
            self.degraded = True
            return self._fallback.maybe_summarize(ns)

    def _request(self, method: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
        url = self.base_url.rstrip("/") + path
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method=method,
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            parsed = json.loads(resp.read().decode("utf-8") or "{}")
        if not isinstance(parsed, dict):
            raise RuntimeError("conversation store non-object")
        return parsed
