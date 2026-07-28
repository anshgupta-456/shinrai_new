"""Engineering Review — the document a senior mechanical engineer would sign.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.
Extends ADR-0007 (Engineering Trace) and ADR-0008 (dual-path comparator).

This module owns the TYPES only. The analysis lives in the sibling modules and is
composed by :mod:`factory_kernel.engineering_review.orchestrator`.

Three rules shape every type here:

1. **Every assertion is labelled by how it was established.** :class:`Basis` is not
   decoration — it is the difference between "the trace records 0 of 4 pages read"
   (OBSERVED), "no OCR span supports this dimension" (VERIFIED, a check was run),
   "the constraint graph is therefore incomplete" (INFERRED) and "re-run OCR"
   (RECOMMENDED). A reader must never have to guess which one they are looking at.
2. **Every conclusion is traceable.** :class:`TraceRef` points back at the stage,
   IR version, artifact, element or finding it came from. A statement with no
   ``provenance`` is a statement nobody can check, and this subsystem exists
   precisely because "the CAD looks wrong" was untraceable.
3. **Advisory only.** Nothing here may change geometry, readiness or job status
   (ADR-0007 rule 3). The review reports; ``verify.py`` still rules.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from factory_kernel.trace import EvidenceRef, StageId

REVIEW_SCHEMA = "engineering-review/v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── epistemics ────────────────────────────────────────────────────────────────

class Basis(str, Enum):
    """How an assertion was established. The reader's trust calibration.

    The ordering is deliberate: OBSERVED is the strongest (it is a fact recorded
    by the run itself), RECOMMENDED the weakest (it is an opinion about the
    future). Nothing in this subsystem may present an INFERRED conclusion with the
    typography of an OBSERVED fact.
    """

    #: read directly out of the execution record — a stage said so
    OBSERVED = "observed"
    #: a deterministic check was run against stored evidence and returned a verdict
    VERIFIED = "verified"
    #: an engineering conclusion drawn from observed facts by a stated rule
    INFERRED = "inferred"
    #: a proposed action — never a statement about what happened
    RECOMMENDED = "recommended"


class Severity(str, Enum):
    INFO = "info"
    ADVISORY = "advisory"
    MAJOR = "major"
    CRITICAL = "critical"


#: Rank for sorting and for "worst wins" aggregation.
SEVERITY_RANK: dict[Severity, int] = {
    Severity.INFO: 0,
    Severity.ADVISORY: 1,
    Severity.MAJOR: 2,
    Severity.CRITICAL: 3,
}


class RiskBand(str, Enum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    UNACCEPTABLE = "UNACCEPTABLE"


RISK_RANK: dict[RiskBand, int] = {
    RiskBand.LOW: 0,
    RiskBand.MODERATE: 1,
    RiskBand.HIGH: 2,
    RiskBand.UNACCEPTABLE: 3,
}


class Recommendation(str, Enum):
    """The disposition of the reconstructed model. Deliberately manufacturing
    language, not pipeline language."""

    RELEASE = "release"                      #: fit for manufacture as reconstructed
    RELEASE_WITH_REVIEW = "release_with_review"   #: quotation ok, human check before cutting
    HUMAN_REVIEW_REQUIRED = "human_review_required"
    REJECT = "reject"                        #: not fit for manufacture


class TraceRefKind(str, Enum):
    STAGE = "stage"
    IR_VERSION = "ir_version"
    IR_ELEMENT = "ir_element"
    ARTIFACT = "artifact"
    FINDING = "finding"
    OCR_SPAN = "ocr_span"
    CONCEPT = "concept"
    RULE = "rule"


class TraceRef(BaseModel):
    """A pointer from a review statement back to what it was derived from.

    Never introduces coordinates: a ``bbox`` here is only ever copied from an
    :class:`~factory_kernel.trace.EvidenceRef` a deterministic extractor already
    established (the TRUST law — nothing in the review layer draws geometry).
    """

    model_config = ConfigDict(extra="ignore")
    kind: TraceRefKind
    #: stage id / artifact key / element key ("dimension:d_h") / rule code
    ref: str
    stage: StageId | None = None
    ir_version: int | None = None
    detail_en: str = ""


class Assertion(BaseModel):
    """One labelled, traceable statement. The atom of the whole review."""

    model_config = ConfigDict(extra="ignore")
    basis: Basis
    statement_en: str
    statement_ja: str = ""
    provenance: list[TraceRef] = Field(default_factory=list)

    @property
    def checkable(self) -> bool:
        """A statement nobody can check is a statement the review should not make."""
        return bool(self.provenance)


# ── §6 engineering trust ──────────────────────────────────────────────────────

class TrustLevel(str, Enum):
    """The geometry-first ladder. Order IS the dependency order: a level can never
    be more trustworthy than the levels that support it (§4)."""

    DRAWING_INTERPRETATION = "drawing_interpretation"
    GEOMETRY_INTEGRITY = "geometry_integrity"
    TOPOLOGY = "topology"
    FEATURE_TRUST = "feature_trust"
    DIMENSION_TRUST = "dimension_trust"
    CONSTRAINT_TRUST = "constraint_trust"
    MANUFACTURABILITY = "manufacturability"
    ASSEMBLY_READINESS = "assembly_readiness"


#: Presentation + dependency order. Index is the ladder position.
TRUST_ORDER: tuple[TrustLevel, ...] = tuple(TrustLevel)

TRUST_LABELS: dict[TrustLevel, tuple[str, str]] = {
    TrustLevel.DRAWING_INTERPRETATION: ("Drawing Interpretation", "図面読取"),
    TrustLevel.GEOMETRY_INTEGRITY: ("Geometry Integrity", "形状整合性"),
    TrustLevel.TOPOLOGY: ("Topology", "位相"),
    TrustLevel.FEATURE_TRUST: ("Feature Trust", "フィーチャ信頼度"),
    TrustLevel.DIMENSION_TRUST: ("Dimension Trust", "寸法信頼度"),
    TrustLevel.CONSTRAINT_TRUST: ("Constraint Trust", "拘束信頼度"),
    TrustLevel.MANUFACTURABILITY: ("Manufacturability", "製造可能性"),
    TrustLevel.ASSEMBLY_READINESS: ("Assembly Readiness", "組立準備度"),
}


def trust_index(level: TrustLevel) -> int:
    return TRUST_ORDER.index(level)


class TrustMetric(BaseModel):
    """One rung of the ladder.

    ``local`` is what this level's own evidence supports. ``effective`` is what it
    is allowed to claim once the levels beneath it are taken into account — a
    dimension cannot be more trustworthy than the geometry it is measured on. Both
    are reported: collapsing them would hide *why* a number is low, which is the
    single most useful thing a reviewer needs to know.
    """

    model_config = ConfigDict(extra="ignore")
    level: TrustLevel
    label_en: str = ""
    label_ja: str = ""
    local: float = 0.0
    effective: float = 0.0
    #: the upstream level that bound ``effective`` below ``local``, when one did
    capped_by: TrustLevel | None = None
    #: how ``local`` was computed — the same discipline ADR-0007 imposes on stages
    basis_en: str = ""
    supporting: list[Assertion] = Field(default_factory=list)
    contradicting: list[Assertion] = Field(default_factory=list)
    downstream_impact_en: str = ""
    #: False when nothing in the run could measure this level; the score is then a
    #: floor, not a measurement, and the UI must say so rather than paint a band
    measured: bool = True

    @property
    def capped(self) -> bool:
        return self.capped_by is not None

    def band(self) -> str:
        if not self.measured:
            return "grey"
        if self.effective >= 0.85:
            return "green"
        return "amber" if self.effective >= 0.60 else "red"


class TrustDashboard(BaseModel):
    model_config = ConfigDict(extra="ignore")
    metrics: list[TrustMetric] = Field(default_factory=list)
    overall: float = 0.0
    #: the first level (bottom-up) whose effective score fell below the ladder gate
    weakest_level: TrustLevel | None = None
    narrative_en: str = ""
    narrative_ja: str = ""

    def metric(self, level: TrustLevel) -> TrustMetric | None:
        return next((m for m in self.metrics if m.level is level), None)

    def score(self, level: TrustLevel) -> float:
        m = self.metric(level)
        return m.effective if m else 0.0


# ── §7 near-miss ──────────────────────────────────────────────────────────────

class Correctness(str, Enum):
    """Four-way outcome. Pass/fail hides the most actionable case: the pipeline
    that was one hole short of correct."""

    CORRECT = "correct"
    NEAR_MISS = "near_miss"
    INCORRECT = "incorrect"
    #: present in the model with nothing in the drawing supporting it
    UNSUPPORTED = "unsupported"


class NearMissAssessment(BaseModel):
    model_config = ConfigDict(extra="ignore")
    concept: str
    label_en: str = ""
    outcome: Correctness = Correctness.INCORRECT
    #: 0..1 — how close this concept came to being fully correct
    completion: float = 0.0
    reason_en: str = ""
    reason_ja: str = ""
    #: what specifically is short — "7 of 8 holes", "diameter missing"
    shortfall_en: str = ""
    owner: StageId | None = None
    provenance: list[TraceRef] = Field(default_factory=list)


# ── §8 provenance ─────────────────────────────────────────────────────────────

class ProvenanceRisk(str, Enum):
    NONE = "none"
    LOW = "low"
    ELEVATED = "elevated"
    CRITICAL = "critical"


class ElementProvenance(BaseModel):
    """One Engineering IR element, from creation to consumption.

    This is what makes "``d_h`` was introduced without evidence and then used by
    CAD Generation" a *derived* statement rather than an accusation.
    """

    model_config = ConfigDict(extra="ignore")
    key: str                              # "dimension:d_h"
    collection: str = ""
    element_type: str = ""
    created_by: StageId | None = None
    created_at_version: int | None = None
    #: the element's own ``source`` field, or the merge-layer ``ocr_`` convention
    source: str = ""
    evidenced: bool = False
    evidence: list[EvidenceRef] = Field(default_factory=list)
    #: stages that modified it after creation
    modified_by: list[StageId] = Field(default_factory=list)
    #: stages that read the IR after this element existed — its consumers
    consumers: list[StageId] = Field(default_factory=list)
    #: True when it was created and later removed — a loss, not an output
    removed_by: StageId | None = None
    survives_to_cad: bool = False
    risk: ProvenanceRisk = ProvenanceRisk.NONE
    risk_reason_en: str = ""


class ArtifactFlow(BaseModel):
    """One inter-stage artifact: who declared it, who actually published it, who
    consumed it. Declared-vs-actual divergence is the point — a stage that
    promises ``features`` and publishes nothing cannot be measured."""

    model_config = ConfigDict(extra="ignore")
    key: str
    declared_producers: list[StageId] = Field(default_factory=list)
    actual_producers: list[StageId] = Field(default_factory=list)
    declared_consumers: list[StageId] = Field(default_factory=list)
    actual_consumers: list[StageId] = Field(default_factory=list)
    seeded: bool = False
    orphaned: bool = False          #: produced, never consumed
    unsourced: bool = False         #: consumed, never produced
    undeclared: bool = False        #: published without being declared in STAGE_SPECS


class ObservabilityGap(BaseModel):
    """§15 — a stage the run cannot measure independently.

    A stage that mutates the Engineering IR but publishes no artifact is invisible
    to attribution: when its output is wrong, blame lands on whoever published
    next. That is a defect in the *pipeline's* design, reported here so it is
    fixed rather than worked around.
    """

    model_config = ConfigDict(extra="ignore")
    stage: StageId
    stage_name_en: str = ""
    mutated_ir: bool = False
    published_artifacts: list[str] = Field(default_factory=list)
    declared_artifacts: list[str] = Field(default_factory=list)
    attribution_possible: bool = False
    issue_en: str = ""
    recommendation_en: str = ""


# ── §9 engineering rules ──────────────────────────────────────────────────────

class RuleViolation(BaseModel):
    """A breach of an engineering rule, with the consequence and the repair.

    ``responsible_stage`` is derived from IR delta history — the stage that
    actually introduced the offending element — never from where the symptom
    surfaced.
    """

    model_config = ConfigDict(extra="ignore")
    code: str
    title_en: str = ""
    title_ja: str = ""
    severity: Severity = Severity.ADVISORY
    basis: Basis = Basis.VERIFIED
    responsible_stage: StageId | None = None
    subject: str = ""                       # element key / entity id / concept
    detail_en: str = ""
    consequence_en: str = ""
    consequence_ja: str = ""
    repair_en: str = ""
    repair_ja: str = ""
    #: True when this alone makes the model unfit to manufacture
    blocking: bool = False
    provenance: list[TraceRef] = Field(default_factory=list)


# ── §12 missing information ───────────────────────────────────────────────────

class MissingInformation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str                                # material | tolerance | datum | ...
    label_en: str = ""
    label_ja: str = ""
    severity: Severity = Severity.ADVISORY
    #: how its absence changes what can be manufactured — the whole point
    manufacturing_effect_en: str = ""
    manufacturing_effect_ja: str = ""
    #: True when the drawing text hints at it but nothing reached the model
    hinted_in_drawing: bool = False
    blocking: bool = False
    provenance: list[TraceRef] = Field(default_factory=list)


# ── §5 mechanical diagnosis ───────────────────────────────────────────────────

class MechanicalFinding(BaseModel):
    """A finding phrased the way a design engineer would phrase it.

    Deliberately free of pipeline vocabulary: "chamfer detected but not verified",
    never "vision confidence 0.60". The confidence still exists — it sits in
    ``provenance`` where an engineer who wants it can find it.
    """

    model_config = ConfigDict(extra="ignore")
    code: str
    statement_en: str
    statement_ja: str = ""
    severity: Severity = Severity.ADVISORY
    basis: Basis = Basis.VERIFIED
    subject: str = ""
    owner: StageId | None = None
    provenance: list[TraceRef] = Field(default_factory=list)


# ── §2 / §3 root cause + propagation ──────────────────────────────────────────

class ConditionId(str, Enum):
    """Engineering conditions, not stages. A propagation graph over stages would
    only re-tell the pipeline; over conditions it tells the failure story."""

    INFRASTRUCTURE_OUTAGE = "infrastructure_outage"
    SOURCE_UNREADABLE = "source_unreadable"
    EVIDENCE_GAP = "evidence_gap"
    GEOMETRY_UNRESOLVED = "geometry_unresolved"
    TOPOLOGY_UNVERIFIED = "topology_unverified"
    FEATURE_ABSENT = "feature_absent"
    FEATURE_INCOMPLETE = "feature_incomplete"
    UNSUPPORTED_DIMENSION = "unsupported_dimension"
    CONSTRAINT_INCOMPLETE = "constraint_incomplete"
    PLAN_UNSTABLE = "plan_unstable"
    GEOMETRY_UNVERIFIED = "geometry_unverified"
    MANUFACTURING_RISK = "manufacturing_risk"


class PropagationNode(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: ConditionId
    label_en: str = ""
    label_ja: str = ""
    owner: StageId | None = None
    severity: Severity = Severity.ADVISORY
    #: 0..1 — how strongly the evidence supports this condition having occurred
    confidence: float = 0.0
    basis: Basis = Basis.VERIFIED
    detail_en: str = ""
    provenance: list[TraceRef] = Field(default_factory=list)
    #: True when nothing upstream in this graph explains it — a leverage point
    is_source: bool = False
    is_terminal: bool = False


class PropagationEdge(BaseModel):
    """Why one condition produced the next. An edge with no stated mechanism is a
    correlation drawn as a causal arrow, which is exactly the failure mode this
    subsystem replaces."""

    model_config = ConfigDict(extra="ignore")
    source: ConditionId
    target: ConditionId
    mechanism_en: str
    mechanism_ja: str = ""
    confidence: float = 0.0
    basis: Basis = Basis.INFERRED
    evidence: list[TraceRef] = Field(default_factory=list)


class PropagationGraph(BaseModel):
    model_config = ConfigDict(extra="ignore")
    nodes: list[PropagationNode] = Field(default_factory=list)
    edges: list[PropagationEdge] = Field(default_factory=list)
    #: longest source→terminal path — the failure story in one line
    primary_chain: list[ConditionId] = Field(default_factory=list)

    def node(self, cid: ConditionId) -> PropagationNode | None:
        return next((n for n in self.nodes if n.id is cid), None)


class RootCause(BaseModel):
    """§2 — the first stage that INTRODUCED the problem, not where it surfaced."""

    model_config = ConfigDict(extra="ignore")
    stage: StageId | None = None
    stage_name_en: str = ""
    stage_name_ja: str = ""
    condition: ConditionId | None = None
    issue_en: str = ""
    issue_ja: str = ""
    evidence_en: str = ""
    impact_en: str = ""
    impact_ja: str = ""
    severity: Severity = Severity.ADVISORY
    basis: Basis = Basis.INFERRED
    provenance: list[TraceRef] = Field(default_factory=list)
    #: what the ADR-0007 deterministic reviewer independently concluded, and
    #: whether the two agree — a disagreement is information, not an error
    trace_report_stage: StageId | None = None
    agrees_with_trace_report: bool = True
    #: set when a dead dependency means no engineering root cause can be assigned
    blocked_by_infrastructure: StageId | None = None


# ── §10 counterfactual ────────────────────────────────────────────────────────

class TrustDelta(BaseModel):
    model_config = ConfigDict(extra="ignore")
    level: TrustLevel
    label_en: str = ""
    before: float = 0.0
    after: float = 0.0

    @property
    def delta(self) -> float:
        return round(self.after - self.before, 4)


class Counterfactual(BaseModel):
    """"What would have happened if this stage had succeeded?"

    Computable rather than speculative: the trust ladder is a pure function, so
    neutralising a condition and recomputing gives a real number. It is still an
    INFERENCE about a run that did not happen, and is labelled as one.
    """

    model_config = ConfigDict(extra="ignore")
    condition: ConditionId
    stage: StageId | None = None
    premise_en: str = ""
    premise_ja: str = ""
    chain_en: list[str] = Field(default_factory=list)
    trust_deltas: list[TrustDelta] = Field(default_factory=list)
    overall_before: float = 0.0
    overall_after: float = 0.0
    risk_before: RiskBand = RiskBand.HIGH
    risk_after: RiskBand = RiskBand.HIGH
    basis: Basis = Basis.INFERRED

    @property
    def overall_delta(self) -> float:
        return round(self.overall_after - self.overall_before, 4)


# ── §11 recovery ──────────────────────────────────────────────────────────────

class RecoveryKind(str, Enum):
    RERUN_STAGE = "rerun_stage"
    ASK_OPERATOR = "ask_operator"
    RESTORE_SERVICE = "restore_service"
    SUPPLY_DOCUMENT = "supply_document"
    NONE = "none"


class RecoveryOption(BaseModel):
    """The SMALLEST intervention that moves the needle. Ranked by benefit per
    second of GPU, because "re-run the pipeline" is always available and almost
    always the wrong advice."""

    model_config = ConfigDict(extra="ignore")
    kind: RecoveryKind
    stage: StageId | None = None
    title_en: str = ""
    title_ja: str = ""
    detail_en: str = ""
    #: stages that must rerun, from the artifact dependency graph
    rerun_stages: list[StageId] = Field(default_factory=list)
    replayed_stages: list[StageId] = Field(default_factory=list)
    #: measured from THIS run's own stage durations, not a guess
    estimated_seconds: float = 0.0
    expected_gain: list[TrustDelta] = Field(default_factory=list)
    expected_overall_gain: float = 0.0
    expected_risk_after: RiskBand = RiskBand.HIGH
    uses_model: bool = False
    basis: Basis = Basis.RECOMMENDED
    #: benefit per second — the ranking key, exposed so the ordering is auditable
    leverage: float = 0.0


# ── §13 / §16 capability + learning ───────────────────────────────────────────

class CapabilityNote(BaseModel):
    model_config = ConfigDict(extra="ignore")
    concept: str
    label_en: str = ""
    stage: StageId | None = None
    outcome: Correctness = Correctness.CORRECT
    detail_en: str = ""


class CapabilityProfile(BaseModel):
    """§13 — what this drawing proved this pipeline is and is not good at."""

    model_config = ConfigDict(extra="ignore")
    drawing_type: str = "unknown"
    difficulty: str = "unknown"
    strengths: list[CapabilityNote] = Field(default_factory=list)
    weaknesses: list[CapabilityNote] = Field(default_factory=list)
    #: concepts nothing in this run could measure — a labelling worklist, not a fail
    unmeasured: list[str] = Field(default_factory=list)
    summary_en: str = ""


class LearningOpportunity(BaseModel):
    """§16 — structured feedback for the engineers improving SHINRAI.

    Explicitly NOT training data and explicitly not a model update: this
    subsystem analyses completed executions and never retrains anything.
    """

    model_config = ConfigDict(extra="ignore")
    drawing_type: str = "unknown"
    weak_capability: str = ""
    failure_pattern_en: str = ""
    suggested_improvement_en: str = ""
    expected_improvement_en: str = ""
    expected_trust_gain: float = 0.0
    target_level: TrustLevel | None = None
    stage: StageId | None = None
    basis: Basis = Basis.RECOMMENDED


# ── §17 manufacturing risk ────────────────────────────────────────────────────

class RiskReason(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str
    statement_en: str
    statement_ja: str = ""
    severity: Severity = Severity.MAJOR
    provenance: list[TraceRef] = Field(default_factory=list)


class ManufacturingRisk(BaseModel):
    model_config = ConfigDict(extra="ignore")
    band: RiskBand = RiskBand.HIGH
    reasons: list[RiskReason] = Field(default_factory=list)
    recommendation: Recommendation = Recommendation.HUMAN_REVIEW_REQUIRED
    recommendation_en: str = ""
    recommendation_ja: str = ""
    #: mirrors verify.py's own verdict so the review can never contradict the
    #: authority silently — if they differ, the review says so out loud
    verify_ok: bool | None = None
    readiness: str = ""


# ── §1 / §18 summary + verdict ────────────────────────────────────────────────

class ExecutiveSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status_en: str = ""
    status_ja: str = ""
    engineering_trust: float = 0.0
    risk: RiskBand = RiskBand.HIGH
    recommendation: Recommendation = Recommendation.HUMAN_REVIEW_REQUIRED
    recommendation_en: str = ""
    recommendation_ja: str = ""
    headline_en: str = ""
    headline_ja: str = ""


class EngineeringVerdict(BaseModel):
    """§18 — the signed-off conclusion, as prose.

    Composed from the analysis rather than templated onto it: every paragraph is
    generated only when the facts that justify it are present, so an unqualified
    sentence never appears on a run that did not earn it.
    """

    model_config = ConfigDict(extra="ignore")
    paragraphs_en: list[str] = Field(default_factory=list)
    paragraphs_ja: list[str] = Field(default_factory=list)
    disposition: Recommendation = Recommendation.HUMAN_REVIEW_REQUIRED
    #: what the reviewer would be signing off on — stated plainly
    scope_en: str = ""
    scope_ja: str = ""


# ── the document ──────────────────────────────────────────────────────────────

class ReviewMeta(BaseModel):
    model_config = ConfigDict(extra="ignore")
    job_id: str = ""
    trace_id: str = ""
    pipeline_sha: str | None = None
    drawing_type: str = "unknown"
    difficulty: str = "unknown"
    part_family: str = "unknown"
    page_count: int = 0
    total_duration_ms: float = 0.0
    stages_run: int = 0
    reviewed_at: str = Field(default_factory=_now)
    #: honest degradation flags — what the reviewer could NOT see
    limitations_en: list[str] = Field(default_factory=list)


class EngineeringReview(BaseModel):
    """The complete engineering review of one completed execution.

    A pure function of the execution record: same trace + same IR blobs ⇒ byte-identical
    document apart from ``meta.reviewed_at``. No model is called, no network is
    touched, and nothing here can alter the job.
    """

    model_config = ConfigDict(extra="ignore")

    schema_version: str = REVIEW_SCHEMA
    meta: ReviewMeta = Field(default_factory=ReviewMeta)

    summary: ExecutiveSummary = Field(default_factory=ExecutiveSummary)       # §1
    root_cause: RootCause = Field(default_factory=RootCause)                  # §2
    propagation: PropagationGraph = Field(default_factory=PropagationGraph)   # §3
    trust: TrustDashboard = Field(default_factory=TrustDashboard)             # §4/§6
    findings: list[MechanicalFinding] = Field(default_factory=list)           # §5
    near_misses: list[NearMissAssessment] = Field(default_factory=list)       # §7
    element_provenance: list[ElementProvenance] = Field(default_factory=list)  # §8
    artifact_flow: list[ArtifactFlow] = Field(default_factory=list)           # §8
    rule_violations: list[RuleViolation] = Field(default_factory=list)        # §9
    counterfactuals: list[Counterfactual] = Field(default_factory=list)       # §10
    recovery: list[RecoveryOption] = Field(default_factory=list)              # §11
    missing_information: list[MissingInformation] = Field(default_factory=list)  # §12
    capability: CapabilityProfile = Field(default_factory=CapabilityProfile)  # §13
    observability: list[ObservabilityGap] = Field(default_factory=list)       # §15
    learning: list[LearningOpportunity] = Field(default_factory=list)         # §16
    risk: ManufacturingRisk = Field(default_factory=ManufacturingRisk)        # §17
    verdict: EngineeringVerdict = Field(default_factory=EngineeringVerdict)   # §18

    #: set when the review could not be computed from the record at all
    skipped_reason: str = ""

    @property
    def ran(self) -> bool:
        return not self.skipped_reason

    def blocking_violations(self) -> list[RuleViolation]:
        return [v for v in self.rule_violations if v.blocking]

    def to_public(self) -> dict[str, Any]:
        """Serialise for the API. Adds the derived fields the UI would otherwise
        have to recompute — and recomputing them in the browser is how a debug
        surface starts disagreeing with the evaluator."""
        data = self.model_dump(mode="json")
        data["ran"] = self.ran
        data["blocking_violation_count"] = len(self.blocking_violations())
        data["trust_bands"] = {
            m.level.value: m.band() for m in self.trust.metrics
        }
        return data
