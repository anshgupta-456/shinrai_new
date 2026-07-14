"""geometry_prf — per-feature precision / recall / F1 of the extracted geometry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Wraps v1's verified ``bench_metrics.score_geometry`` (TP/FP/FN per feature:
entity_kinds · holes · dims · extrude) and ``aggregate``. Per-sample: per-feature F1
+ macro-F1. Corpus: POOLED precision/recall/F1 per feature (tp/fp/fn summed, not
averaged) + macro-F1 — the statistically honest rollup.
"""
from __future__ import annotations

from typing import Any

from ._v1 import V1_OK, v1_aggregate, v1_score_geometry
from .base import Metric, MetricResult, register


@register
class GeometryPrfMetric(Metric):
    name = "geometry_prf"
    golden_kinds = frozenset({"sketchir"})

    def __init__(self, *, tol: float = 0.02):
        if not V1_OK:
            raise RuntimeError("v1 bench_metrics unavailable")
        super().__init__(tol=tol)

    def score(self, golden: dict, prediction: dict,
              context: dict[str, Any] | None = None) -> MetricResult | None:
        if not golden:                     # needs ground truth; unlabeled → not applicable
            return None
        per = v1_score_geometry(golden, prediction, self.tol)   # {feature: Counts}
        f1s = [c.f1 for c in per.values()]
        macro = sum(f1s) / len(f1s) if f1s else 0.0
        scores: dict[str, Any] = {"macro_f1": round(macro, 4)}
        scores.update({f"{feat}_f1": round(c.f1, 4) for feat, c in per.items()})
        return MetricResult(scores=scores, contribution=per)

    def aggregate(self, contributions: list[dict[str, Any]]) -> dict[str, Any]:
        agg = v1_aggregate(contributions)   # {feature: Counts} pooled
        per_feature = {
            feat: {
                "precision": round(c.precision, 4),
                "recall": round(c.recall, 4),
                "f1": round(c.f1, 4),
                "tp": c.tp, "fp": c.fp, "fn": c.fn,
            }
            for feat, c in agg.items()
        }
        macro = sum(c.f1 for c in agg.values()) / len(agg) if agg else 0.0
        return {"macro_f1": round(macro, 4), "per_feature": per_feature}
