"""MetricsPort — SIL observability series (design §23 / P4-M10)."""

from __future__ import annotations

import os
import threading
from collections import defaultdict
from typing import Protocol


class MetricsPort(Protocol):
    def inc_runs(
        self,
        *,
        intent: str,
        recipe: str,
        product: str,
        status: str,
    ) -> None: ...

    def observe_node_seconds(self, *, op: str, status: str, seconds: float) -> None: ...

    def inc_degraded(self, *, reason: str) -> None: ...

    def inc_spark_calls(self, *, kind: str, alias: str, code: str) -> None: ...

    def add_tokens_out(self, *, alias: str, tokens: int) -> None: ...

    def inc_citation_verify_fail(self) -> None: ...

    def inc_idempotent_resume(self, *, op: str) -> None: ...

    def snapshot(self) -> dict[str, object]: ...


class InMemoryMetrics:
    """Process-local counters. Enabled when SIL_METRICS_ENABLED is truthy (default on)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.runs_total: dict[tuple[str, str, str, str], int] = defaultdict(int)
        self.node_seconds_sum: dict[tuple[str, str], float] = defaultdict(float)
        self.node_seconds_count: dict[tuple[str, str], int] = defaultdict(int)
        self.degraded_total: dict[str, int] = defaultdict(int)
        self.spark_calls_total: dict[tuple[str, str, str], int] = defaultdict(int)
        self.tokens_out_total: dict[str, int] = defaultdict(int)
        self.citation_verify_fail_total: int = 0
        self.idempotent_resume_total: dict[str, int] = defaultdict(int)
        self.enabled = _metrics_enabled()

    def inc_runs(
        self,
        *,
        intent: str,
        recipe: str,
        product: str,
        status: str,
    ) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.runs_total[(intent, recipe, product, status)] += 1

    def observe_node_seconds(self, *, op: str, status: str, seconds: float) -> None:
        if not self.enabled:
            return
        with self._lock:
            key = (op, status)
            self.node_seconds_sum[key] += max(0.0, seconds)
            self.node_seconds_count[key] += 1

    def inc_degraded(self, *, reason: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.degraded_total[reason] += 1

    def inc_spark_calls(self, *, kind: str, alias: str, code: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.spark_calls_total[(kind, alias, code)] += 1

    def add_tokens_out(self, *, alias: str, tokens: int) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.tokens_out_total[alias] += max(0, tokens)

    def inc_citation_verify_fail(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.citation_verify_fail_total += 1

    def inc_idempotent_resume(self, *, op: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.idempotent_resume_total[op] += 1

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "sil_runs_total": {
                    f"intent={i},recipe={r},product={p},status={s}": n
                    for (i, r, p, s), n in self.runs_total.items()
                },
                "sil_node_seconds": {
                    f"op={op},status={st}": {
                        "sum": self.node_seconds_sum[(op, st)],
                        "count": self.node_seconds_count[(op, st)],
                    }
                    for (op, st) in self.node_seconds_sum
                },
                "sil_degraded_total": dict(self.degraded_total),
                "sil_spark_calls_total": {
                    f"kind={k},alias={a},code={c}": n
                    for (k, a, c), n in self.spark_calls_total.items()
                },
                "sil_tokens_out_total": dict(self.tokens_out_total),
                "sil_citation_verify_fail_total": self.citation_verify_fail_total,
                "sil_idempotent_resume_total": dict(self.idempotent_resume_total),
            }

    def reset(self) -> None:
        with self._lock:
            self.runs_total.clear()
            self.node_seconds_sum.clear()
            self.node_seconds_count.clear()
            self.degraded_total.clear()
            self.spark_calls_total.clear()
            self.tokens_out_total.clear()
            self.citation_verify_fail_total = 0
            self.idempotent_resume_total.clear()


def _metrics_enabled() -> bool:
    raw = os.environ.get("SIL_METRICS_ENABLED", "1").strip().lower()
    return raw not in {"0", "false", "off", "no"}


_GLOBAL = InMemoryMetrics()


def get_metrics() -> InMemoryMetrics:
    return _GLOBAL


def reset_metrics_for_tests() -> None:
    _GLOBAL.reset()
    _GLOBAL.enabled = _metrics_enabled()
