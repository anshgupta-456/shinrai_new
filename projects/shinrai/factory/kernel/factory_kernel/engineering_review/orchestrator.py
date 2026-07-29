"""The Engineering Review Orchestrator — composition and persistence.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

Not a pipeline stage. This runs **after** the pipeline has finished, reads only
what the run already persisted, and produces the document a senior mechanical
engineer would sign. It calls no model, touches no network, and cannot change job
status, readiness or geometry (ADR-0007 rule 3).

Analyzers run in dependency order, and the order is the argument:

    near miss  →  trust  →  propagation  →  root cause
                                         →  counterfactual  →  recovery
    provenance →  rules  →  risk  →  verdict

Near misses come first because they are what makes Feature Trust a *graded*
number rather than a pass rate. Trust comes before propagation because a
counterfactual is a re-scoring of the ladder. Risk comes last of the analytic
steps because it consumes everything, and the verdict is written from the risk.

Every step is wrapped: an analyzer that raises degrades its own section to empty
and records a limitation, rather than costing the operator the whole review. That
is the same best-effort contract the trace and the dual path already carry — an
observability failure must never look like an engineering verdict.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, TypeVar

from factory_kernel.dual_path import DualPathResult
from factory_kernel.trace import EngineeringTrace

from .context import ReviewContext, build_context
from .diagnosis import diagnose
from .model import (
    EngineeringReview,
    ExecutiveSummary,
    ManufacturingRisk,
    PropagationGraph,
    ReviewMeta,
    RiskBand,
    RootCause,
    TrustDashboard,
)
from .nearmiss import assess
from .profile import build_learning, build_profile
from .propagation import build_counterfactuals, build_graph, build_root_cause
from .provenance import build_artifact_flow, build_element_provenance, build_observability
from .recovery import build_recovery
from .risk import build_risk
from .rules import missing_information, validate
from .trust import build_trust
from .verdict import build_summary, build_verdict

REVIEW_FILE = "engineering_review.json"

T = TypeVar("T")


def _safe(ctx: ReviewContext, label: str, fn: Callable[[], T], fallback: T) -> T:
    """Run one analyzer. A failure costs its section, never the review."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 — best-effort by contract
        ctx.limitations.append(
            f"The {label} analysis could not be completed ({type(exc).__name__}); "
            "that section is omitted rather than estimated."
        )
        return fallback


def build_review(
    *,
    trace: EngineeringTrace,
    final_ir: dict[str, Any] | None = None,
    ocr_text: str = "",
    dual: DualPathResult | None = None,
    ir_lookup: Callable[[str], "dict[str, Any] | None"] | None = None,
    page_count: int = 1,
    difficulty: str = "unknown",
    readiness: str = "",
) -> EngineeringReview:
    """Review one completed execution.

    Deterministic: the same trace and the same IR blobs produce a byte-identical
    document apart from ``meta.reviewed_at``.
    """
    ctx = build_context(
        trace=trace, final_ir=final_ir, ocr_text=ocr_text, dual=dual,
        ir_lookup=ir_lookup, page_count=page_count, difficulty=difficulty,
        readiness=readiness,
    )

    if not trace.stages:
        return EngineeringReview(
            meta=_meta(ctx, trace),
            skipped_reason="the run recorded no stages, so there is nothing to review",
        )

    near = _safe(ctx, "near-miss", lambda: assess(ctx), [])
    trust: TrustDashboard = _safe(
        ctx, "engineering trust", lambda: build_trust(ctx, near), TrustDashboard()
    )
    graph: PropagationGraph = _safe(
        ctx, "failure propagation", lambda: build_graph(ctx, near), PropagationGraph()
    )
    root: RootCause = _safe(
        ctx, "root cause", lambda: build_root_cause(ctx, graph), RootCause()
    )

    elements = _safe(ctx, "element provenance", lambda: build_element_provenance(ctx), [])
    artifacts = _safe(ctx, "artifact flow", lambda: build_artifact_flow(ctx), [])
    observability = _safe(ctx, "observability", lambda: build_observability(ctx), [])

    violations = _safe(ctx, "engineering rule", lambda: validate(ctx), [])
    missing = _safe(ctx, "missing information", lambda: missing_information(ctx), [])
    blocking_missing = sum(1 for m in missing if m.blocking)

    risk: ManufacturingRisk = _safe(
        ctx, "manufacturing risk",
        lambda: build_risk(ctx, trust, violations, blocking_missing),
        ManufacturingRisk(band=RiskBand.HIGH),
    )

    counterfactuals = _safe(
        ctx, "counterfactual",
        lambda: build_counterfactuals(
            ctx, near, graph, trust,
            blocking_violations=[v for v in violations if v.blocking],
            blocking_missing=blocking_missing,
        ),
        [],
    )
    recovery = _safe(
        ctx, "recovery",
        lambda: build_recovery(ctx, graph, counterfactuals, missing, trust),
        [],
    )

    findings = _safe(
        ctx, "mechanical diagnosis",
        lambda: diagnose(ctx, near, trust, graph, violations, missing),
        [],
    )
    profile = _safe(ctx, "capability profile", lambda: build_profile(ctx, near, trust), None)
    best_gain = max((c.overall_delta for c in counterfactuals), default=0.0)
    learning = _safe(
        ctx, "learning report",
        lambda: build_learning(ctx, profile, root, trust, best_gain) if profile else [],
        [],
    )

    summary: ExecutiveSummary = _safe(
        ctx, "executive summary",
        lambda: build_summary(ctx, trust, risk, root),
        ExecutiveSummary(),
    )
    verdict = _safe(
        ctx, "engineering verdict",
        lambda: build_verdict(ctx, trust, risk, root, near, violations, missing),
        None,
    )

    review = EngineeringReview(
        meta=_meta(ctx, trace),
        summary=summary,
        root_cause=root,
        propagation=graph,
        trust=trust,
        findings=findings,
        near_misses=near,
        element_provenance=elements,
        artifact_flow=artifacts,
        rule_violations=violations,
        counterfactuals=counterfactuals,
        recovery=recovery,
        missing_information=missing,
        observability=observability,
        learning=learning,
        risk=risk,
    )
    if profile is not None:
        review.capability = profile
    if verdict is not None:
        review.verdict = verdict
    # Limitations are collected THROUGHOUT, so the meta block is stamped last.
    review.meta.limitations_en = list(ctx.limitations)
    return review


def _meta(ctx: ReviewContext, trace: EngineeringTrace) -> ReviewMeta:
    from .profile import _drawing_type

    try:
        drawing_type = _drawing_type(ctx)
    except Exception:  # noqa: BLE001
        drawing_type = "unclassified drawing"
    return ReviewMeta(
        job_id=trace.job_id,
        trace_id=trace.trace_id,
        pipeline_sha=trace.pipeline_sha,
        drawing_type=drawing_type,
        difficulty=ctx.difficulty,
        part_family=ctx.part_family,
        page_count=ctx.page_count,
        total_duration_ms=round(trace.total_duration_ms(), 1),
        stages_run=len(ctx.latest_stages),
        limitations_en=list(ctx.limitations),
    )


# ── persistence ───────────────────────────────────────────────────────────────

def save(job_dir: Path, review: EngineeringReview) -> bool:
    """Persist beside the trace. Best-effort — never raises.

    Written atomically via a temp file so a crash mid-write cannot leave a
    half-parsed document that the corpus aggregator would silently skip.
    """
    try:
        root = Path(job_dir) / "trace"
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / (REVIEW_FILE + ".tmp")
        tmp.write_text(
            json.dumps(review.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(root / REVIEW_FILE)
        return True
    except Exception:  # noqa: BLE001
        return False


def load(job_dir: Path) -> EngineeringReview | None:
    try:
        path = Path(job_dir) / "trace" / REVIEW_FILE
        if not path.is_file():
            return None
        return EngineeringReview.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return None
