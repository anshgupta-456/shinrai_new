"""Engineering Review Orchestrator — the engineering auditor, not a pipeline stage.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.
Builds on ADR-0007 (Engineering Trace) and ADR-0008 (dual-path comparator).

The Pipeline Inspector explains what each stage *did*. This explains what the
execution *means* for the part:

    Feature Recognition   confidence 0.60
    Dimension Assignment  confidence 0.50

becomes

    The bolt circle was only partially recognised. Because feature recognition
    remained uncertain, downstream dimension assignment introduced unsupported
    dimensions. These propagated into CAD generation without verification against
    the drawing. The resulting model is geometrically plausible but should not be
    released for manufacturing.

**Contract.**

* Runs strictly *after* the pipeline. It does not modify, wrap or re-order any
  stage, and the pipeline has no knowledge of it.
* Calls no model and touches no network. Same trace + same IR blobs ⇒
  byte-identical document, apart from ``meta.reviewed_at``.
* Advisory only. ``verify.py`` remains the sole authority on emittable geometry,
  and job readiness is never touched (ADR-0007 rule 3).
* Never retrains anything. It analyses completed executions; the learning report
  is prose for a human backlog.
* Best-effort. A failure anywhere degrades a section and records a limitation
  rather than costing the operator the review.

Usage::

    review = build_review(trace=trace, final_ir=ir, ocr_text=text,
                          dual=dual_path, ir_lookup=lookup)
    save(job_dir, review)
"""
from __future__ import annotations

from .corpus import CapabilityFilter, CorpusReview, aggregate, heatmap_rows
from .model import (
    REVIEW_SCHEMA,
    Assertion,
    Basis,
    ConditionId,
    Correctness,
    Counterfactual,
    ElementProvenance,
    EngineeringReview,
    EngineeringVerdict,
    ExecutiveSummary,
    LearningOpportunity,
    ManufacturingRisk,
    MechanicalFinding,
    MissingInformation,
    NearMissAssessment,
    ObservabilityGap,
    PropagationEdge,
    PropagationGraph,
    PropagationNode,
    Recommendation,
    RecoveryOption,
    RiskBand,
    RootCause,
    RuleViolation,
    Severity,
    TraceRef,
    TrustDashboard,
    TrustLevel,
    TrustMetric,
)
from .orchestrator import REVIEW_FILE, build_review, load, save

__all__ = [
    "REVIEW_FILE",
    "REVIEW_SCHEMA",
    "Assertion",
    "Basis",
    "CapabilityFilter",
    "ConditionId",
    "Correctness",
    "CorpusReview",
    "Counterfactual",
    "ElementProvenance",
    "EngineeringReview",
    "EngineeringVerdict",
    "ExecutiveSummary",
    "LearningOpportunity",
    "ManufacturingRisk",
    "MechanicalFinding",
    "MissingInformation",
    "NearMissAssessment",
    "ObservabilityGap",
    "PropagationEdge",
    "PropagationGraph",
    "PropagationNode",
    "Recommendation",
    "RecoveryOption",
    "RiskBand",
    "RootCause",
    "RuleViolation",
    "Severity",
    "TraceRef",
    "TrustDashboard",
    "TrustLevel",
    "TrustMetric",
    "aggregate",
    "build_review",
    "heatmap_rows",
    "load",
    "save",
]
