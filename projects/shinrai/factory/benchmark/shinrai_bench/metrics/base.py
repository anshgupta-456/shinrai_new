"""metrics/base.py — the Metric interface + registry (Phase 5).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A metric turns a scored (``PASS``) prediction into numbers. Two outputs, on purpose:
  * ``MetricResult.scores``       — per-sample headline values → the JSONL row's ``metrics``
  * ``MetricResult.contribution`` — the *sufficient statistics* for corpus aggregation
    (facet pass/applicable, per-feature TP/FP/FN, …), because facet-accuracy and pooled
    F1 aggregate differently and must not be averaged-of-averages.

Metrics dispatch by ``golden_kind`` (a dataset declares which apply) and may require
extra context (e.g. ``geometry_honesty`` needs the full-pipeline job — absent until
Phase 7, so it self-omits). Adding a metric = a subclass + ``@register`` — no runner change.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class MetricResult:
    scores: dict[str, Any]                       # per-sample (→ SampleResult.metrics[name])
    contribution: Any = None                     # sufficient stats for aggregate()


class Metric(ABC):
    """Base metric. Subclasses set :attr:`name` + :attr:`golden_kinds`, and implement
    :meth:`score` (one sample) and :meth:`aggregate` (pool contributions)."""

    name: str = "metric"
    golden_kinds: frozenset[str] = frozenset()

    def __init__(self, *, tol: float = 0.02):
        self.tol = tol

    def applicable(self, golden_kind: str, context: dict[str, Any] | None) -> bool:
        """Gate: does this metric apply to this sample? (golden kind + any required
        context). Override to add context requirements."""
        return golden_kind in self.golden_kinds

    @abstractmethod
    def score(self, golden: dict, prediction: dict,
              context: dict[str, Any] | None = None) -> MetricResult | None:
        """Score one sample. Return ``None`` when not applicable to this sample."""

    @abstractmethod
    def aggregate(self, contributions: list[Any]) -> dict[str, Any]:
        """Pool per-sample contributions into corpus-level numbers."""


_REGISTRY: dict[str, type[Metric]] = {}


def register(cls: type[Metric]) -> type[Metric]:
    _REGISTRY[cls.name] = cls
    return cls


def _load_builtin() -> None:
    from . import eud_facets, geometry_honesty, geometry_prf, pipeline_outcome  # noqa: F401


def build_metrics(cfg, *, tol: float | None = None) -> dict[str, Metric]:
    """Instantiate the metrics named in ``evaluation.metrics`` that are available.
    Unknown names (or metrics whose v1 math didn't import) are skipped with a note."""
    _load_builtin()
    if tol is None:
        tol = float(cfg.get("evaluation.tolerances.number_rel_tol", 0.02))
    wanted = cfg.get("evaluation.metrics") or []
    out: dict[str, Metric] = {}
    for name in wanted:
        cls = _REGISTRY.get(name)
        if cls is None:
            continue
        try:
            out[name] = cls(tol=tol)
        except Exception:  # noqa: BLE001 — a metric that can't init just isn't offered
            continue
    return out


def available_metrics() -> list[str]:
    _load_builtin()
    return sorted(_REGISTRY)


def aggregate_metrics(metrics: dict[str, Metric],
                      contributions: dict[str, list[Any]]) -> dict[str, Any]:
    """Corpus-level rollup for every metric that scored at least one sample."""
    out: dict[str, Any] = {}
    for name, metric in metrics.items():
        contribs = [c for c in contributions.get(name, []) if c is not None]
        if contribs:
            out[name] = metric.aggregate(contribs)
    return out


# small shared helper
def _round(x: Any, n: int = 4) -> Any:
    return round(x, n) if isinstance(x, (int, float)) else x
