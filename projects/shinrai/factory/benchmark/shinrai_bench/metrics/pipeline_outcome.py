"""pipeline_outcome — the drawing's outcome bucket.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Two levels, one metric:
  * offline / vision_eud — what is computable from golden + prediction: is the
    geometry correct? (v1's ``bench_metrics._geometry_correct``: right entity kinds +
    right hole count + all golden numbers present) → ``geometry_ok`` / ``geometry_wrong``.
  * full (Phase 7) — when the pipeline result is in ``context['job']``, use the real
    lifecycle bucket (``ready`` / ``needs_clarify`` / ``verify_fail`` / ``wrong_cad``).

Corpus: the outcome distribution + the geometry-OK rate.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from ._v1 import V1_OK, v1_geometry_correct
from .base import Metric, MetricResult, register

_OK_LABELS = {"geometry_ok", "ready"}


@register
class PipelineOutcomeMetric(Metric):
    name = "pipeline_outcome"
    golden_kinds = frozenset({"sketchir", "expected_geometry"})

    def __init__(self, *, tol: float = 0.02):
        if not V1_OK:
            raise RuntimeError("v1 bench_metrics unavailable")
        super().__init__(tol=tol)

    def _label_from_job(self, job: dict, golden: dict, prediction: dict) -> str:
        status = str(job.get("status") or "")
        if status == "needs_clarify" or job.get("clarify"):
            return "needs_clarify"
        if status == "ready" or job.get("quote_ready"):
            # ready but geometry wrong = wrong_cad — only when the golden is a SketchIR
            # (has entities to compare); expected_geometry goldens leave this to
            # geometry_honesty.
            if prediction and golden.get("entities") and not v1_geometry_correct(golden, prediction, self.tol):
                return "wrong_cad"
            return "ready"
        return "verify_fail"

    def score(self, golden: dict, prediction: dict,
              context: dict[str, Any] | None = None) -> MetricResult | None:
        job = (context or {}).get("job")
        if job is not None:
            label = self._label_from_job(job, golden, prediction)
        else:
            correct = v1_geometry_correct(golden, prediction or {}, self.tol)
            label = "geometry_ok" if correct else "geometry_wrong"
        scores = {"outcome": label, "geometry_ok": 1.0 if label in _OK_LABELS else 0.0}
        return MetricResult(scores=scores, contribution={"label": label})

    def aggregate(self, contributions: list[dict[str, Any]]) -> dict[str, Any]:
        counts = Counter(c["label"] for c in contributions)
        total = sum(counts.values())
        ok = sum(counts.get(lbl, 0) for lbl in _OK_LABELS)
        return {
            "distribution": dict(counts),
            "geometry_ok_rate": round(ok / total, 4) if total else 0.0,
            "n": total,
        }
