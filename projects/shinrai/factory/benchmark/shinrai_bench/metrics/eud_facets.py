"""eud_facets — per-facet accuracy of the Vision → EUD extraction.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Wraps v1's verified ``eud_accuracy.score_one`` (units · view · entity_kinds ·
entity_count · hole_count · dims · primary_op). A facet is scored only when it
applies to the drawing (``None`` = N/A). Per-sample: the facet booleans + the
drawing's facet-accuracy. Corpus: per-facet pass-rate + overall facet accuracy
(sum of passes / sum of applicable — NOT an average of per-drawing rates).
"""
from __future__ import annotations

from typing import Any

from ._v1 import FACET_ORDER, V1_OK, v1_score_one
from .base import Metric, MetricResult, register


@register
class EudFacetsMetric(Metric):
    name = "eud_facets"
    golden_kinds = frozenset({"sketchir"})

    def __init__(self, *, tol: float = 0.02):
        if not V1_OK:
            raise RuntimeError("v1 eud_accuracy unavailable")
        super().__init__(tol=tol)

    def score(self, golden: dict, prediction: dict,
              context: dict[str, Any] | None = None) -> MetricResult | None:
        if not golden:                     # needs ground truth; unlabeled → not applicable
            return None
        facets = v1_score_one(golden, prediction, self.tol)
        applicable = {f: facets.get(f) for f in FACET_ORDER if facets.get(f) is not None}
        passed = sum(1 for v in applicable.values() if v)
        acc = round(passed / len(applicable), 4) if applicable else None
        scores: dict[str, Any] = {"facet_accuracy": acc}
        scores.update({f: (1.0 if applicable[f] else 0.0) for f in applicable})
        # contribution: {facet: (pass, applicable=1)}
        contribution = {f: (1 if applicable[f] else 0, 1) for f in applicable}
        return MetricResult(scores=scores, contribution=contribution)

    def aggregate(self, contributions: list[dict[str, tuple[int, int]]]) -> dict[str, Any]:
        totals: dict[str, list[int]] = {}
        for c in contributions:
            for facet, (p, a) in c.items():
                t = totals.setdefault(facet, [0, 0])
                t[0] += p
                t[1] += a
        per_facet = {f: {"pass_rate": round(p / a, 4), "n": a}
                     for f, (p, a) in totals.items() if a}
        overall_pass = sum(p for p, _ in totals.values())
        overall_app = sum(a for _, a in totals.values())
        return {
            "overall_facet_accuracy": round(overall_pass / overall_app, 4) if overall_app else 0.0,
            "scored_facets": overall_app,
            "per_facet": {f: per_facet[f] for f in FACET_ORDER if f in per_facet},
        }
