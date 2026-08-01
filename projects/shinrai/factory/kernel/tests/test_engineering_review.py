"""Engineering Review Orchestrator — behaviour tests.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

These pin the properties that make the review trustworthy rather than merely
present: it is deterministic, it never blames a stage for a dead dependency, it
cannot rate a level above the geometry supporting it, it distinguishes a near
miss from a failure, it writes in engineering register, and it degrades honestly
when the record is partial.
"""
from __future__ import annotations

import json

from factory_kernel.dual_path import run_dual_path
from factory_kernel.engineering_review import (
    CapabilityFilter,
    ConditionId,
    Correctness,
    RiskBand,
    Severity,
    TrustLevel,
    aggregate,
    build_review,
    load,
    save,
)
from factory_kernel.engineering_review.diagnosis import FORBIDDEN_VOCABULARY
from factory_kernel.engineering_review.propagation import (
    CONDITION_RANK,
    MECHANISMS,
)
from factory_kernel.engineering_review.trust import SUPPORTS, build_trust
from factory_kernel.trace import (
    EngineeringTrace,
    IRVersion,
    StageId,
    StageIO,
    StageStatus,
    StageTrace,
    TraceWarning,
    diff_ir,
    ir_sha256,
)
from factory_kernel.trace_report import build_report

# ── fixtures as module-level constants (no conftest, matching the suite) ──────

OCR_TEXT = "FLANGE PLATE SPHC 3.2t\n8-φ9 THRU P.C.D 120\n120 x 120\nC5 面取り\n材質 SPHC"

BASE_IR: dict = {
    "units": "mm",
    "entities": [{"id": "plate", "kind": "rect", "w": 120, "h": 120}],
    "features": [],
    "dimensions": [{"id": "ocr_w", "dim_type": "linear", "value": 120, "source": "ocr"}],
    "relationships": [],
    "ops": [{"kind": "extrude", "height": 3.2}],
    "metadata": {"part_family": "plate"},
}

#: seven of eight holes, plus a dimension nothing on the drawing supports
PARTIAL_IR: dict = json.loads(json.dumps(BASE_IR))
PARTIAL_IR["features"] = [
    {"id": f"h{i}", "feature_type": "hole", "diameter": 9, "center": [10 * i, 10]}
    for i in range(1, 8)
]
PARTIAL_IR["dimensions"].append({"id": "d_h", "dim_type": "linear", "value": 60})

FINAL_IR: dict = json.loads(json.dumps(PARTIAL_IR))
FINAL_IR["metadata"]["verify_report"] = {
    "ok": False, "score": 0.55, "issues": [{"code": "feature_count_underfit"}],
}

CLEAN_IR: dict = {
    "units": "mm",
    "entities": [{"id": "plate", "kind": "rect", "w": 100, "h": 100}],
    "features": [],
    "dimensions": [{"id": "ocr_w", "dim_type": "linear", "value": 100, "source": "ocr"}],
    "relationships": [],
    "ops": [{"kind": "extrude", "height": 3.0}],
    "manufacturing": {
        "material": "SPHC", "tolerance": "±0.1", "surface_finish": "none",
        "heat_treatment": "none", "drawing_number": "D-1",
    },
    "metadata": {
        "part_family": "plate",
        "verify_report": {"ok": True, "score": 1.0, "issues": []},
    },
}

_BLOBS = {ir_sha256(ir): ir for ir in (BASE_IR, PARTIAL_IR, FINAL_IR, CLEAN_IR)}


def ir_lookup(sha: str):
    return _BLOBS.get(sha)


def _stage(sid, *, status=StageStatus.PASS, conf=None, basis="", before=None, after=None,
           understanding=None, warnings=(), inputs=(), outputs=(), duration=1000.0):
    return StageTrace(
        stage=sid, status=status, confidence=conf, confidence_basis=basis,
        ir_version_before=before, ir_version_after=after,
        understanding=dict(understanding or {}), duration_ms=duration,
        input=StageIO(refs=list(inputs)), output=StageIO(refs=list(outputs)),
        warnings=[TraceWarning(code=c) for c in warnings],
    )


def underfit_trace() -> EngineeringTrace:
    """A run that read the drawing correctly and then lost engineering content."""
    trace = EngineeringTrace(job_id="deadbeef", pipeline_sha="abc123")
    trace.stages = [
        _stage(StageId.DRAWING_UNDERSTANDING, conf=1.0, basis="pages read / expected",
               understanding={"pages_expected": 1, "pages_read": 1,
                              "ocr_chars": len(OCR_TEXT), "ocr_text": OCR_TEXT,
                              "document_type": "drawing"},
               inputs=["source_doc"], outputs=["ocr_text", "ocr_payload", "source_pages"]),
        _stage(StageId.MECHANICAL_UNDERSTANDING, conf=0.9, basis="documented lane prior",
               understanding={"part_type": "plate"},
               inputs=["ocr_text"], outputs=["extraction_plan"]),
        _stage(StageId.FEATURE_RECOGNITION, conf=0.60, basis="min per-feature self-report",
               inputs=["ocr_text", "extraction_plan"], outputs=[]),
        _stage(StageId.RELATIONSHIP_CONSTRAINT, conf=0.7, basis="resolved / required",
               understanding={"constraints": 2, "unresolved": ["pcd_120"]},
               inputs=["ocr_text", "features"], outputs=["constraint_graph"]),
        _stage(StageId.BASE_FEATURE, conf=0.95, basis="resolved constraints",
               after=1, inputs=["constraint_graph"], outputs=["sketch_ir"]),
        _stage(StageId.CAD_PLANNING, conf=0.8, basis="evidence coverage",
               understanding={"next_action": "proceed"},
               inputs=["constraint_graph"], outputs=["cad_plan"]),
        _stage(StageId.DIMENSION_ASSIGNMENT, conf=0.50, basis="share OCR-bound",
               before=1, after=2, inputs=["ocr_payload", "sketch_ir"],
               outputs=["dimensions", "sketch_ir"]),
        _stage(StageId.MECHANICAL_REVIEW, conf=0.55, basis="verify score",
               before=2, after=3, warnings=["feature_count_underfit"],
               inputs=["sketch_ir"], outputs=["verify_report", "sketch_ir"]),
        _stage(StageId.CAD_GENERATION, conf=1.0, basis="both emitters compiled",
               inputs=["sketch_ir", "cad_plan", "verify_report"], outputs=["cad_artifacts"]),
    ]
    snapshots = (BASE_IR, PARTIAL_IR, FINAL_IR)
    for index, ir in enumerate(snapshots, start=1):
        producer = next(s for s in trace.stages if s.ir_version_after == index)
        trace.ir_versions.append(IRVersion(
            version=index, stage=producer.stage, sha256=ir_sha256(ir),
            created_at="2026-07-29T00:00:00Z",
        ))
        producer.ir_delta = diff_ir(None if index == 1 else snapshots[index - 2], ir)
    trace.report = build_report(trace, ocr_text=OCR_TEXT, ir_lookup=ir_lookup)
    return trace


def underfit_review():
    trace = underfit_trace()
    dual = run_dual_path(drawing_id="deadbeef", trace=trace, final_ir=FINAL_IR,
                         ocr_text=OCR_TEXT, page_count=1, difficulty="standard",
                         ir_lookup=ir_lookup)
    return build_review(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT, dual=dual,
                        ir_lookup=ir_lookup, page_count=1, difficulty="standard",
                        readiness="review_required")


def outage_trace() -> EngineeringTrace:
    """The OCR sidecar was down: the run never got a fair chance."""
    trace = EngineeringTrace(job_id="cafe")
    trace.stages = [
        _stage(StageId.DRAWING_UNDERSTANDING, status=StageStatus.DEGRADED, conf=0.0,
               basis="pages read / expected",
               understanding={"pages_expected": 2, "pages_read": 0},
               warnings=["ingest_failed"], inputs=["source_doc"]),
        _stage(StageId.FEATURE_RECOGNITION, status=StageStatus.FAIL, conf=0.0,
               basis="min per-feature self-report", inputs=["ocr_text"]),
    ]
    trace.report = build_report(trace)
    return trace


# ── determinism ───────────────────────────────────────────────────────────────

def test_the_same_execution_record_produces_a_byte_identical_review():
    """One record, reviewed twice. Only the review timestamp may differ.

    The trace is built ONCE on purpose: a second ``EngineeringTrace`` would carry
    a fresh random ``trace_id``, and the test would be measuring the trace
    constructor rather than the reviewer.
    """
    trace = underfit_trace()
    dual = run_dual_path(drawing_id="deadbeef", trace=trace, final_ir=FINAL_IR,
                         ocr_text=OCR_TEXT, page_count=1, difficulty="standard",
                         ir_lookup=ir_lookup)
    kwargs = dict(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT, dual=dual,
                  ir_lookup=ir_lookup, page_count=1, difficulty="standard",
                  readiness="review_required")
    a = build_review(**kwargs).model_dump(mode="json")
    b = build_review(**kwargs).model_dump(mode="json")
    a["meta"]["reviewed_at"] = b["meta"]["reviewed_at"] = ""
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_the_review_never_calls_a_model_so_it_needs_no_network_or_lookup():
    trace = underfit_trace()
    review = build_review(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT)
    assert review.ran
    assert review.trust.metrics


# ── §2 root cause ─────────────────────────────────────────────────────────────

def test_a_dead_dependency_is_never_blamed_on_an_engineering_stage():
    review = build_review(trace=outage_trace(), page_count=2)
    assert review.root_cause.stage is None
    assert review.root_cause.condition is ConditionId.INFRASTRUCTURE_OUTAGE
    assert "outage" in review.summary.headline_en.lower()


def test_the_root_cause_names_the_earliest_condition_nothing_upstream_explains():
    review = underfit_review()
    node = review.propagation.node(review.root_cause.condition)
    assert node is not None
    assert node.is_source, "root cause must be a source of the propagation graph"


def test_a_disagreement_with_the_trace_reviewer_is_reported_not_hidden():
    review = underfit_review()
    # Whatever the two conclude, the review must always carry the other verdict
    # and state explicitly whether they agree.
    assert review.root_cause.agrees_with_trace_report == (
        review.root_cause.trace_report_stage is None
        or review.root_cause.trace_report_stage is review.root_cause.stage
    )


# ── §3 propagation ────────────────────────────────────────────────────────────

def test_every_declared_mechanism_runs_forward_so_the_graph_cannot_cycle():
    for source, target in MECHANISMS:
        assert CONDITION_RANK[source] < CONDITION_RANK[target]


def test_every_propagation_edge_states_why_propagation_occurred():
    review = underfit_review()
    assert review.propagation.edges
    for edge in review.propagation.edges:
        assert edge.mechanism_en.strip(), f"{edge.source}->{edge.target} has no mechanism"
        assert 0.0 <= edge.confidence <= 1.0


def test_propagation_only_connects_conditions_the_record_supports():
    review = underfit_review()
    present = {n.id for n in review.propagation.nodes}
    for edge in review.propagation.edges:
        assert edge.source in present and edge.target in present


def test_the_primary_chain_ends_at_manufacturing_risk_when_risk_was_reached():
    review = underfit_review()
    if review.propagation.node(ConditionId.MANUFACTURING_RISK) is not None:
        assert review.propagation.primary_chain[-1] is ConditionId.MANUFACTURING_RISK


# ── §4/§6 geometry-first trust ────────────────────────────────────────────────

def test_a_level_is_never_rated_above_the_levels_that_support_it():
    review = underfit_review()
    scores = {m.level: m for m in review.trust.metrics}
    for level, supports in SUPPORTS.items():
        metric = scores[level]
        if not metric.measured:
            continue
        for support in supports:
            if not scores[support].measured:
                continue
            assert metric.effective <= scores[support].effective + 1e-9, (
                f"{level.value} ({metric.effective}) exceeds its support "
                f"{support.value} ({scores[support].effective})"
            )


def test_a_clamped_level_names_the_level_that_clamped_it():
    review = underfit_review()
    for metric in review.trust.metrics:
        if metric.effective < metric.local - 1e-9:
            assert metric.capped_by is not None
        if metric.capped_by is not None:
            assert metric.effective <= metric.local + 1e-9


def test_weak_geometry_drags_every_downstream_level_down():
    """The load-bearing rule: a dimension cannot be trusted on untrusted geometry."""
    broken = {
        "units": None, "entities": [], "features": [], "relationships": [], "ops": [],
        "dimensions": [{"id": "ocr_w", "dim_type": "linear", "value": 120, "source": "ocr"}],
        "metadata": {},
    }
    trace = underfit_trace()
    strong = build_review(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT,
                          ir_lookup=ir_lookup)
    weak = build_review(trace=trace, final_ir=broken, ocr_text=OCR_TEXT)

    assert weak.trust.score(TrustLevel.GEOMETRY_INTEGRITY) < \
        strong.trust.score(TrustLevel.GEOMETRY_INTEGRITY)
    # Dimension trust is locally PERFECT in the broken IR (its one dimension is
    # OCR-sourced) — it must still fall, because the geometry beneath it did.
    assert weak.trust.score(TrustLevel.DIMENSION_TRUST) < 1.0
    assert weak.trust.metric(TrustLevel.DIMENSION_TRUST).capped_by is not None


def test_an_unmeasurable_level_is_marked_unmeasured_and_never_cascades_as_failure():
    review = build_review(trace=outage_trace(), page_count=2)
    unmeasured = [m for m in review.trust.metrics if not m.measured]
    assert unmeasured, "an outage run must leave levels unmeasured"
    for metric in unmeasured:
        assert metric.capped_by is None
        assert metric.band() == "grey"


def test_every_trust_metric_states_how_it_was_measured():
    review = underfit_review()
    for metric in review.trust.metrics:
        assert metric.basis_en.strip(), f"{metric.level.value} has no stated basis"


# ── §5 mechanical register ────────────────────────────────────────────────────

def test_findings_are_written_for_a_mechanical_engineer_not_an_ai_engineer():
    review = underfit_review()
    assert review.findings
    for finding in review.findings:
        lowered = finding.statement_en.lower()
        for word in FORBIDDEN_VOCABULARY:
            assert word not in lowered, (
                f"finding {finding.code!r} uses machine-learning vocabulary "
                f"({word!r}): {finding.statement_en}"
            )


def test_every_finding_carries_its_epistemic_basis():
    review = underfit_review()
    for finding in review.findings:
        assert finding.basis is not None
        assert finding.statement_en.strip()


# ── §7 near miss ──────────────────────────────────────────────────────────────

def test_seven_of_eight_holes_is_a_near_miss_not_a_failure():
    review = underfit_review()
    holes = next((n for n in review.near_misses if n.concept == "through_hole"), None)
    assert holes is not None
    assert holes.outcome is Correctness.NEAR_MISS
    assert 0.5 <= holes.completion < 1.0
    assert holes.shortfall_en


def test_a_concept_the_drawing_names_and_the_model_lacks_is_incorrect():
    review = underfit_review()
    chamfer = next((n for n in review.near_misses if n.concept == "chamfer"), None)
    assert chamfer is not None
    assert chamfer.outcome is Correctness.INCORRECT
    assert chamfer.completion == 0.0


def test_near_miss_completion_feeds_feature_trust_rather_than_a_pass_rate():
    review = underfit_review()
    feature = review.trust.metric(TrustLevel.FEATURE_TRUST)
    assert feature is not None and feature.measured
    # Partial credit: strictly between "all wrong" and "all right".
    assert 0.0 < feature.local < 1.0


# ── §8 provenance ─────────────────────────────────────────────────────────────

def test_an_unsourced_dimension_is_traced_to_the_stage_that_introduced_it():
    review = underfit_review()
    row = next((e for e in review.element_provenance if e.key == "dimension:d_h"), None)
    assert row is not None
    assert row.created_by is StageId.DIMENSION_ASSIGNMENT
    assert not row.evidenced
    assert row.risk.value == "critical"
    assert StageId.CAD_GENERATION in row.consumers


def test_an_ocr_sourced_dimension_carries_no_provenance_risk():
    review = underfit_review()
    row = next((e for e in review.element_provenance if e.key == "dimension:ocr_w"), None)
    assert row is not None
    assert row.evidenced
    assert row.risk.value == "none"


def test_declared_and_actual_artifact_flow_are_both_reported():
    review = underfit_review()
    features = next((a for a in review.artifact_flow if a.key == "features"), None)
    assert features is not None
    assert StageId.FEATURE_RECOGNITION in features.declared_producers
    assert StageId.FEATURE_RECOGNITION not in features.actual_producers


# ── §9 rules ──────────────────────────────────────────────────────────────────

def test_a_dimension_without_drawing_evidence_is_a_blocking_violation():
    review = underfit_review()
    violation = next(
        (v for v in review.rule_violations if v.code == "dimension_without_drawing_evidence"),
        None,
    )
    assert violation is not None
    assert violation.blocking
    assert violation.severity is Severity.CRITICAL
    assert violation.responsible_stage is StageId.DIMENSION_ASSIGNMENT


def test_every_rule_violation_carries_a_consequence_and_a_repair():
    review = underfit_review()
    assert review.rule_violations
    for violation in review.rule_violations:
        assert violation.consequence_en.strip(), f"{violation.code} has no consequence"
        assert violation.repair_en.strip(), f"{violation.code} has no repair"


def test_a_clean_model_raises_no_blocking_violation():
    trace = EngineeringTrace(job_id="clean")
    trace.stages = [
        _stage(StageId.DRAWING_UNDERSTANDING, conf=1.0, basis="pages",
               understanding={"pages_expected": 1, "pages_read": 1, "ocr_chars": 40}),
        _stage(StageId.CAD_GENERATION, conf=1.0, basis="emit"),
    ]
    review = build_review(trace=trace, final_ir=CLEAN_IR, ocr_text="SPHC 3.2t",
                          readiness="quote_ready")
    assert not review.blocking_violations()
    assert review.risk.band in (RiskBand.LOW, RiskBand.MODERATE)


# ── §10 counterfactual ────────────────────────────────────────────────────────

def test_a_counterfactual_reports_a_real_recomputed_score_not_an_estimate():
    review = underfit_review()
    assert review.counterfactuals
    for cf in review.counterfactuals:
        assert 0.0 <= cf.overall_after <= 1.0
        assert cf.overall_before == review.trust.overall
        for delta in cf.trust_deltas:
            assert delta.after >= delta.before - 1e-9


def test_counterfactuals_are_ranked_by_how_much_they_would_help():
    review = underfit_review()
    deltas = [c.overall_delta for c in review.counterfactuals]
    assert deltas == sorted(deltas, reverse=True)


# ── §11 recovery ──────────────────────────────────────────────────────────────

def test_recovery_leads_with_the_smallest_effective_intervention():
    """A full rerun may appear — it is sometimes the only route — but never first.

    The list is ranked by benefit per second, so the option that buys the most
    engineering trust for the least GPU has to come out on top. Asserting that no
    large option exists would be the wrong invariant: re-reading the drawing
    really does invalidate everything downstream, and pretending otherwise would
    make the estimate a lie.
    """
    review = underfit_review()
    assert review.recovery
    leverages = [o.leverage for o in review.recovery]
    assert leverages == sorted(leverages, reverse=True)
    assert len(review.recovery[0].rerun_stages) < len(StageId)


def test_a_recovery_option_never_understates_its_blast_radius():
    review = underfit_review()
    for option in review.recovery:
        if not option.rerun_stages:
            continue
        # Every stage it claims to rerun must be one the dependency graph agrees
        # is invalidated — an option cannot promise a narrower rerun than reality.
        assert option.stage in option.rerun_stages
        assert not set(option.rerun_stages) & set(option.replayed_stages)


def test_recovery_runtime_is_measured_from_this_run_rather_than_guessed():
    review = underfit_review()
    trace = underfit_trace()
    for option in review.recovery:
        if not option.rerun_stages:
            continue
        expected = sum(
            (trace.latest(s).duration_ms if trace.latest(s) else 0.0)
            for s in option.rerun_stages
        ) / 1000.0
        assert abs(option.estimated_seconds - expected) < 0.11


def test_an_outage_recommends_restoring_the_service_before_anything_else():
    review = build_review(trace=outage_trace(), page_count=2)
    assert review.recovery
    assert review.recovery[0].kind.value == "restore_service"


def test_every_review_survives_strict_json_encoding():
    """The API and the persisted file both go through strict JSON.

    A zero-cost recovery option once carried ``leverage=float("inf")`` to outrank
    every timed option. ``model_dump`` accepts that; ``json.dumps`` does not — so
    the outage path returned 500 from the route and silently wrote nothing to
    disk, because the save helper swallows its own errors by contract. Object-level
    assertions could not see it. This encodes the boundary the transport actually
    enforces.
    """
    for review in (underfit_review(), build_review(trace=outage_trace(), page_count=2)):
        json.dumps(review.model_dump(mode="json"), allow_nan=False)
        json.dumps(review.to_public(), allow_nan=False)


# ── §12 missing information ───────────────────────────────────────────────────

def test_a_specification_the_drawing_states_but_the_model_lacks_is_an_extraction_gap():
    review = underfit_review()
    material = next((m for m in review.missing_information if m.key == "material"), None)
    assert material is not None
    assert material.hinted_in_drawing, "材質 SPHC is in the drawing text"
    assert "extraction gap" in material.manufacturing_effect_en


def test_a_part_with_no_threads_is_not_asked_for_a_thread_specification():
    trace = EngineeringTrace(job_id="plain")
    trace.stages = [_stage(StageId.CAD_GENERATION, conf=1.0, basis="emit")]
    review = build_review(trace=trace, final_ir=CLEAN_IR, ocr_text="SPHC")
    assert not any(m.key == "thread_specification" for m in review.missing_information)


# ── §13/§16 capability + learning ─────────────────────────────────────────────

def test_unmeasured_capability_is_never_reported_as_a_weakness():
    review = underfit_review()
    weak = {n.concept for n in review.capability.weaknesses}
    strong = {n.concept for n in review.capability.strengths}
    assert not (set(review.capability.unmeasured) & (weak | strong))


def test_the_learning_report_proposes_a_change_without_retraining_anything():
    review = underfit_review()
    for item in review.learning:
        assert item.suggested_improvement_en.strip()
        assert "retrain" not in item.suggested_improvement_en.lower()


# ── §15 observability ─────────────────────────────────────────────────────────

def test_a_stage_that_publishes_nothing_is_reported_as_unattributable():
    review = underfit_review()
    gap = next(
        (g for g in review.observability if g.stage is StageId.FEATURE_RECOGNITION), None
    )
    assert gap is not None
    assert gap.published_artifacts == []
    assert gap.declared_artifacts
    assert gap.recommendation_en.strip()


# ── §17/§18 risk + verdict ────────────────────────────────────────────────────

def test_manufacturing_risk_is_never_lower_than_a_blocking_violation_allows():
    review = underfit_review()
    if review.blocking_violations():
        assert review.risk.band in (RiskBand.HIGH, RiskBand.UNACCEPTABLE)


def test_the_review_reports_the_geometry_check_verdict_rather_than_replacing_it():
    review = underfit_review()
    assert review.risk.verify_ok is False
    assert any(r.code == "verify_not_passed" for r in review.risk.reasons)


def test_a_passing_geometry_check_that_the_review_still_doubts_is_stated_out_loud():
    """The two answer different questions; a silent disagreement would be the bug."""
    ir = json.loads(json.dumps(FINAL_IR))
    ir["metadata"]["verify_report"] = {"ok": True, "score": 1.0, "issues": []}
    trace = underfit_trace()
    review = build_review(trace=trace, final_ir=ir, ocr_text=OCR_TEXT, ir_lookup=ir_lookup)
    if review.risk.band in (RiskBand.HIGH, RiskBand.UNACCEPTABLE):
        assert any(r.code == "verify_passed_review_disagrees" for r in review.risk.reasons)


def test_the_verdict_reads_as_prose_and_states_what_it_signs_off_on():
    review = underfit_review()
    assert review.verdict.paragraphs_en
    assert review.verdict.scope_en.strip()
    for paragraph in review.verdict.paragraphs_en:
        assert paragraph.endswith(("." , "。")), f"not a sentence: {paragraph!r}"


def test_the_verdict_never_claims_authority_it_does_not_have():
    review = underfit_review()
    joined = " ".join(review.verdict.paragraphs_en).lower()
    assert "approved for manufacturing" not in joined


# ── honest degradation ────────────────────────────────────────────────────────

def test_a_run_with_no_stages_is_skipped_rather_than_reviewed_as_passing():
    review = build_review(trace=EngineeringTrace(job_id="empty"))
    assert not review.ran
    assert review.skipped_reason


def test_a_partial_record_is_reported_as_a_limitation_rather_than_assumed_complete():
    trace = underfit_trace()
    review = build_review(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT)
    assert review.meta.limitations_en, "missing IR snapshots must be declared"
    assert any("snapshot" in limit.lower() for limit in review.meta.limitations_en)


def test_the_verdict_declares_when_the_reviewer_was_partially_blind():
    trace = underfit_trace()
    review = build_review(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT)
    assert any("partial record" in p.lower() for p in review.verdict.paragraphs_en)


# ── persistence + corpus ──────────────────────────────────────────────────────

def test_a_review_round_trips_through_disk_unchanged(tmp_path):
    review = underfit_review()
    assert save(tmp_path, review)
    restored = load(tmp_path)
    assert restored is not None
    assert restored.model_dump(mode="json") == review.model_dump(mode="json")


def test_loading_an_absent_review_returns_none_rather_than_raising(tmp_path):
    assert load(tmp_path) is None


def test_the_corpus_heatmap_gates_a_rate_that_has_too_few_drawings():
    corpus = aggregate([underfit_review()])
    assert corpus.drawings == 1
    for cell in corpus.cells:
        assert not cell.sufficient
        assert cell.band() == "grey"


def test_a_corpus_filter_is_applied_to_whole_reviews_before_aggregation():
    review = underfit_review()
    matched = aggregate([review], selector=CapabilityFilter(difficulty="standard"))
    missed = aggregate([review], selector=CapabilityFilter(difficulty="complex"))
    assert matched.drawings_matched == 1
    assert missed.drawings_matched == 0
    assert missed.drawings == 1, "the unfiltered total stays visible"


def test_the_corpus_view_separates_near_misses_from_outright_failures():
    corpus = aggregate([underfit_review()])
    holes = next((c for c in corpus.cells if c.concept == "through_hole"), None)
    assert holes is not None
    assert holes.near_miss == 1
    assert holes.incorrect == 0


# ── advisory contract ─────────────────────────────────────────────────────────

def test_the_review_never_mutates_the_trace_or_the_engineering_ir():
    trace = underfit_trace()
    before_trace = trace.model_dump(mode="json")
    before_ir = json.dumps(FINAL_IR, sort_keys=True)
    build_review(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT, ir_lookup=ir_lookup)
    assert trace.model_dump(mode="json") == before_trace
    assert json.dumps(FINAL_IR, sort_keys=True) == before_ir


def test_a_failing_analyzer_costs_its_section_not_the_whole_review(monkeypatch):
    import factory_kernel.engineering_review.orchestrator as orch

    def boom(*_args, **_kwargs):
        raise RuntimeError("analyzer exploded")

    monkeypatch.setattr(orch, "validate", boom)
    review = build_review(trace=underfit_trace(), final_ir=FINAL_IR, ocr_text=OCR_TEXT,
                          ir_lookup=ir_lookup)
    assert review.ran
    assert review.rule_violations == []
    assert any("rule" in limit for limit in review.meta.limitations_en)


def test_trust_is_a_pure_function_of_the_record():
    trace = underfit_trace()
    review = build_review(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT,
                          ir_lookup=ir_lookup)
    from factory_kernel.engineering_review.context import build_context

    ctx = build_context(trace=trace, final_ir=FINAL_IR, ocr_text=OCR_TEXT,
                        ir_lookup=ir_lookup)
    again = build_trust(ctx, review.near_misses)
    assert again.overall == review.trust.overall
