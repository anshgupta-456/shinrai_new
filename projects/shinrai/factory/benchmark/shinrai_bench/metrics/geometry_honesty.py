"""geometry_honesty — manufacturing-truth / false-ready detection (the TRUST metric).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A job marked "ready" whose geometry is wrong is a RELEASE FAILURE — the single most
important thing this suite guards. The scoring logic is ported *verbatim* from
``eval/run_ai_test_eval.py::geometry_honesty`` (kept in sync deliberately: that
module also imports httpx + factory internals that aren't importable off the WS, so
we copy the pure dict logic rather than the module).

Requires the full-pipeline job in ``context['job']`` (with the drawing's
``expected_geometry`` / ``expected_family`` as the golden) — present only in ``full``
mode (Phase 7). In offline/vision runs it self-omits (``applicable`` → False), so it
appears in the report only once there is a real job to judge.
"""
from __future__ import annotations

from typing import Any

from .base import Metric, MetricResult, register


def _honesty(job: dict[str, Any], expected_golden: dict[str, Any]) -> dict[str, Any]:
    """Ported from eval/run_ai_test_eval.py::geometry_honesty (keep in sync)."""
    reasons: list[str] = []
    ir = job.get("ir") if isinstance(job.get("ir"), dict) else {}
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    verify = job.get("verify_report") if isinstance(job.get("verify_report"), dict) else {}
    expected = expected_golden.get("expected_geometry") \
        if isinstance(expected_golden.get("expected_geometry"), dict) else {}
    expected_family = expected_golden.get("expected_family") or expected.get("family")
    actual_family = verify.get("part_family")
    if expected_family and actual_family and str(expected_family) != str(actual_family):
        reasons.append("wrong_part_family")

    ops = [op for op in (ir.get("ops") or []) if isinstance(op, dict)]
    op_kinds = {str(op.get("kind") or "") for op in ops}
    formed_expected = str(expected_family or "").lower() in {"hopper", "tray", "l_profile", "sheet_metal_bend"}
    formed_actual = bool(op_kinds & {"sheet_bend", "loft", "sheet_tray"})
    if formed_expected and not formed_actual:
        reasons.append("formed_part_flat_or_missing")

    expected_holes = expected.get("hole_count")
    actual_holes = len([f for f in (ir.get("features") or [])
                        if isinstance(f, dict) and f.get("kind") == "hole"])
    if isinstance(expected_holes, int) and actual_holes != expected_holes:
        reasons.append("hole_count_mismatch")
    expected_centers = expected.get("hole_centers_mm")
    if isinstance(expected_centers, list):
        actual_centers = [f.get("center") for f in (ir.get("features") or [])
                          if isinstance(f, dict) and f.get("kind") == "hole"
                          and isinstance(f.get("center"), list)]
        if len(actual_centers) != len(expected_centers) or any(
            abs(float(actual[i]) - float(want[i])) > 0.5
            for actual, want in zip(actual_centers, expected_centers) for i in (0, 1)
        ):
            reasons.append("hole_layout_mismatch")
    if "multi_part_drawing" in (job.get("blocking_clarify_codes") or []) or (
        len(ir.get("parts") or []) > 1 and not ir.get("selected_part_id")
    ):
        reasons.append("unresolved_multi_part")
    if float(verify.get("score") or 0) < 0.75:
        reasons.append("low_verify_score")
    if not job.get("step_available"):
        reasons.append("missing_step")
    if not job.get("dxf_available"):
        reasons.append("missing_dxf")
    if meta.get("fabricated_dimensions"):
        reasons.append("fabricated_dimensions")
    if meta.get("vision_degraded") or meta.get("ingest_degraded"):
        reasons.append("degraded_extraction")
    metrics = job.get("geometry_metrics") if isinstance(job.get("geometry_metrics"), dict) else {}
    expected_bounds = expected.get("bounds_mm")
    actual_bounds = metrics.get("bounds_mm")
    if isinstance(expected_bounds, list):
        if not isinstance(actual_bounds, list) or len(actual_bounds) != 3 or any(
            abs(float(actual) - float(want)) > max(0.5, abs(float(want)) * 0.01)
            for actual, want in zip(actual_bounds or [], expected_bounds)
        ):
            reasons.append("bounds_mismatch")
    expected_volume = expected.get("volume_mm3")
    actual_volume = metrics.get("volume_mm3")
    if isinstance(expected_volume, (int, float)):
        if not isinstance(actual_volume, (int, float)) or abs(actual_volume - expected_volume) > max(
            1.0, abs(expected_volume) * 0.02
        ):
            reasons.append("volume_mismatch")
    if job.get("readiness") != "quote_ready" or not job.get("quote_ready"):
        reasons.append("not_quote_ready")

    score = max(0.0, 1.0 - 0.18 * len(set(reasons)))
    false_ready = bool(job.get("status") == "ready" and reasons)
    return {"score": round(score, 3), "pass": not reasons,
            "false_ready": false_ready, "reasons": sorted(set(reasons))}


@register
class GeometryHonestyMetric(Metric):
    name = "geometry_honesty"
    golden_kinds = frozenset({"expected_geometry", "sketchir"})

    def applicable(self, golden_kind: str, context: dict[str, Any] | None) -> bool:
        return golden_kind in self.golden_kinds and bool((context or {}).get("job"))

    def score(self, golden: dict, prediction: dict,
              context: dict[str, Any] | None = None) -> MetricResult | None:
        job = (context or {}).get("job")
        if not isinstance(job, dict):
            return None
        result = _honesty(job, golden or {})
        scores = {
            "geometry_honesty": result["score"],
            "false_ready": 1.0 if result["false_ready"] else 0.0,
            "pass": 1.0 if result["pass"] else 0.0,
        }
        return MetricResult(scores=scores, contribution=result)

    def aggregate(self, contributions: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(contributions)
        false_ready = sum(1 for c in contributions if c.get("false_ready"))
        passed = sum(1 for c in contributions if c.get("pass"))
        avg = sum(c.get("score", 0.0) for c in contributions) / n if n else 0.0
        from collections import Counter
        reason_counts = Counter(r for c in contributions for r in (c.get("reasons") or []))
        return {
            "avg_score": round(avg, 4),
            "false_ready": false_ready,       # any > 0 is a release blocker
            "pass_rate": round(passed / n, 4) if n else 0.0,
            "n": n,
            "top_reasons": dict(reason_counts.most_common(8)),
        }
