"""Run/node tracing — no raw prompts in attributes (P4-M10 / design §23)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Span:
    name: str
    span_id: str
    parent_id: str | None
    start_mono: float
    end_mono: float | None = None
    attrs: dict[str, Any] = field(default_factory=dict)
    children: list[Span] = field(default_factory=list)

    @property
    def duration_s(self) -> float:
        end = self.end_mono if self.end_mono is not None else time.monotonic()
        return max(0.0, end - self.start_mono)

    def end(self, **attrs: Any) -> None:
        self.end_mono = time.monotonic()
        # Strip prompt-like keys if accidentally passed.
        for banned in ("prompt", "message", "text", "body", "content"):
            attrs.pop(banned, None)
        self.attrs.update(attrs)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "span_id": self.span_id,
            "parent_id": self.parent_id,
            "duration_s": self.duration_s,
            "attrs": dict(self.attrs),
            "children": [c.as_dict() for c in self.children],
        }


class Tracer:
    """Minimal in-process tracer. Correlate run_id ↔ Spark request ids via attrs."""

    def __init__(self) -> None:
        self._spans: list[Span] = []

    def start_run(self, run_id: str, *, recipe_id: str = "", intent: str = "") -> Span:
        span = Span(
            name="sil.run",
            span_id=str(uuid.uuid4()),
            parent_id=None,
            start_mono=time.monotonic(),
            attrs={"run_id": run_id, "recipe_id": recipe_id, "intent": intent},
        )
        self._spans.append(span)
        return span

    def start_node(self, parent: Span, *, node_id: str, op: str) -> Span:
        span = Span(
            name="sil.node",
            span_id=str(uuid.uuid4()),
            parent_id=parent.span_id,
            start_mono=time.monotonic(),
            attrs={"node_id": node_id, "op": op},
        )
        parent.children.append(span)
        return span

    def snapshot(self) -> list[dict[str, Any]]:
        return [s.as_dict() for s in self._spans]


_TRACER = Tracer()


def get_tracer() -> Tracer:
    return _TRACER
