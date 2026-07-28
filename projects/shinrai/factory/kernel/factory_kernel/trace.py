"""Engineering Trace — the stage-attributable record of one pipeline run.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-trace-observability.md · ADR-0007.

Every pipeline stage publishes what it received, what it understood, what it
produced, its confidence AND the basis of that confidence, its assumptions,
uncertainties, reasoning, warnings, evidence, and its Engineering IR delta. The
trace is what turns "the CAD is wrong" into "the chamfer was lost at Feature
Recognition, between IR_v2 and IR_v3".

Three rules make this observability rather than theater — they are enforced here
and must not be relaxed by any consumer:

1. **The trace is write-only.** No gate may read it. A stage's self-reported
   confidence must never soften ``verify.py``, job readiness, or the HITL
   ``validated_projection``.
2. **Trace failure never fails the job.** The recorder is best-effort
   (:mod:`factory_kernel.trace_store` swallows I/O errors), like the existing
   clarify-preview path.
3. **``confidence_basis`` is required whenever a confidence is reported.** A
   number with no stated derivation is exactly the failure mode this module
   exists to remove, so the model refuses to store one.

IR snapshots are content-addressed: a stage that changes nothing links to the
existing sha rather than duplicating the payload.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

TRACE_SCHEMA = "engineering-trace/v1"


# ── stage identity ────────────────────────────────────────────────────────────

class StageId(str, Enum):
    """The ten orchestrator domains. Order here IS pipeline order — the report
    walks it to find the earliest root cause."""

    DRAWING_UNDERSTANDING = "drawing_understanding"
    MECHANICAL_UNDERSTANDING = "mechanical_understanding"
    BASE_FEATURE = "base_feature"
    FEATURE_RECOGNITION = "feature_recognition"
    DIMENSION_ASSIGNMENT = "dimension_assignment"
    RELATIONSHIP_CONSTRAINT = "relationship_constraint"
    CAD_PLANNING = "cad_planning"
    CAD_GENERATION = "cad_generation"
    MECHANICAL_REVIEW = "mechanical_review"
    HITL = "hitl"


#: Pipeline order — index in this tuple is the stage's position.
STAGE_ORDER: tuple[StageId, ...] = tuple(StageId)

STAGE_NAMES: dict[StageId, tuple[str, str]] = {
    StageId.DRAWING_UNDERSTANDING: ("Drawing Understanding", "図面理解"),
    StageId.MECHANICAL_UNDERSTANDING: ("Mechanical Understanding", "機械的理解"),
    StageId.BASE_FEATURE: ("Base Feature", "基本フィーチャ"),
    StageId.FEATURE_RECOGNITION: ("Feature Recognition", "フィーチャ認識"),
    StageId.DIMENSION_ASSIGNMENT: ("Dimension Assignment", "寸法割当"),
    StageId.RELATIONSHIP_CONSTRAINT: ("Relationship & Constraint", "関係・拘束"),
    StageId.CAD_PLANNING: ("CAD Planning", "CAD計画"),
    StageId.CAD_GENERATION: ("CAD Generation", "CAD生成"),
    StageId.MECHANICAL_REVIEW: ("Mechanical Review", "機械レビュー"),
    StageId.HITL: ("Operator Review", "オペレーター確認"),
}


def stage_index(stage: StageId) -> int:
    return STAGE_ORDER.index(stage)


class StageStatus(str, Enum):
    PASS = "pass"           #: ran, produced its output, no error-severity warning
    DEGRADED = "degraded"   #: ran but with a warning that survives downstream
    FAIL = "fail"           #: could not produce its output
    SKIPPED = "skipped"     #: not applicable to this drawing (e.g. VLM skipped by Pipeline A)
    BLOCKED = "blocked"     #: refused to run — an upstream gate stopped it (fail-closed)


class NextAction(str, Enum):
    PROCEED = "proceed"
    RERUN_SELF = "rerun_self"
    ASK_OPERATOR = "ask_operator"
    ESCALATE = "escalate"
    ABORT = "abort"


class Verdict(str, Enum):
    """Review findings are labelled by how they were established."""

    CONFIRMED = "CONFIRMED"   #: a deterministic check on stored evidence
    PLAUSIBLE = "PLAUSIBLE"   #: a model judgement — opinion, visibly labelled


class FaultClass(str, Enum):
    """Why a stage went wrong — the distinction that keeps a downed sidecar from
    being reported as a wrong engineering assumption.

    ``shinrai_bench.status_taxonomy`` already draws this line for the benchmark;
    the product trace now draws the same one, so "which stage should we improve"
    is never answered with "the one that was waiting on a dead service".
    """

    ENGINEERING = "engineering"        #: the stage misread the drawing
    INFRASTRUCTURE = "infrastructure"  #: a dependency was unreachable or errored
    #: a consequence of an upstream infrastructure fault — real, but not this
    #: stage's fault, and never a root cause
    CASCADE = "cascade"


# ── stage payload parts ───────────────────────────────────────────────────────

class ReasoningNote(BaseModel):
    """One step of a stage's stated reasoning. ``kind`` records how it was
    produced so a derivation is never mistaken for a model's narration."""

    model_config = ConfigDict(extra="ignore")
    kind: str = "derivation"        # derivation | heuristic | model
    text_en: str = ""
    text_ja: str = ""


class Assumption(BaseModel):
    """Something the stage decided without direct evidence. ``basis`` says what
    it leaned on; ``reversible`` says whether a later stage or the operator can
    undo it without rerunning this one."""

    model_config = ConfigDict(extra="ignore")
    code: str
    statement_en: str = ""
    statement_ja: str = ""
    basis: str = ""                 # "default" | "ocr:<span>" | "part_family" | ...
    impact: str = "unknown"         # cosmetic | dimensional | structural | unknown
    reversible: bool = True


class Uncertainty(BaseModel):
    """Something the stage could NOT decide, and what would resolve it."""

    model_config = ConfigDict(extra="ignore")
    code: str
    statement_en: str = ""
    statement_ja: str = ""
    affected: list[str] = Field(default_factory=list)   # element keys
    resolution: str = "ask"         # ask | retry | ignore


class TraceWarning(BaseModel):
    """A stage-level warning. ``code`` reuses the existing clarify/verify
    vocabulary so the debug UI and the operator surfaces speak one language."""

    model_config = ConfigDict(extra="ignore")
    code: str
    severity: str = "warn"          # info | warn | error
    message_en: str = ""
    message_ja: str = ""


class EvidenceRef(BaseModel):
    """A pointer back to the source. The kernel still owns coordinates — this
    only REFERS to a bbox already established by a deterministic extractor; it
    never introduces one (TRUST law)."""

    model_config = ConfigDict(extra="ignore")
    kind: str = "ocr_span"          # ocr_span | bbox | page | constraint | past_job
    page: int | None = None
    bbox: list[float] | None = None
    text: str = ""
    ref: str = ""                   # element key / constraint id / job id


class ModelCall(BaseModel):
    """Provenance of an LLM/VLM call — so a bad stage can be traced to a model,
    an endpoint, or a prompt version rather than to 'the AI'."""

    model_config = ConfigDict(extra="ignore")
    backend: str = ""
    model_id: str = ""
    url: str = ""
    prompt_version: str = ""
    tokens_in: int | None = None
    tokens_out: int | None = None
    latency_ms: float | None = None


class StageIO(BaseModel):
    """What a stage received / produced. Refs, never blobs — the trace stays
    shippable in one API response."""

    model_config = ConfigDict(extra="ignore")
    refs: list[str] = Field(default_factory=list)      # artifact keys, ir versions, file paths
    summary: dict[str, Any] = Field(default_factory=dict)


# ── Engineering IR versions + deltas ──────────────────────────────────────────

#: Collections diffed element-wise. Matches ``engineering_ir._COLLECTIONS`` so
#: element keys line up 1:1 with the HITL envelope.
DIFF_COLLECTIONS = ("entities", "features", "dimensions", "relationships", "ops")

_COLLECTION_PREFIX = {
    "entities": "entity",
    "features": "feature",
    "dimensions": "dimension",
    "relationships": "relationship",
    "ops": "op",
}

#: Top-level scalars worth diffing. ``metadata`` is deliberately EXCLUDED — it
#: carries ocr_text and a fresh verify_report on nearly every stage, and diffing
#: it would drown the engineering signal it is supposed to expose.
DIFF_SCALARS = ("units", "view", "selected_part_id")

#: Manufacturing block fields (ADR-0006) diffed as scalars under "manufacturing.".
DIFF_MANUFACTURING = (
    "material", "surface_finish", "tolerance", "heat_treatment",
    "part_name", "part_number", "drawing_number", "revision",
)


class ElementRef(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str                        # "feature:h3"
    collection: str
    id: str
    type: str = ""


class FieldChange(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str                        # element key, or "" for a top-level scalar
    path: str                       # "params.diameter" | "units"
    before: Any = None
    after: Any = None


class IRDelta(BaseModel):
    """Exactly what one stage changed about the Engineering IR."""

    model_config = ConfigDict(extra="ignore")
    added: list[ElementRef] = Field(default_factory=list)
    removed: list[ElementRef] = Field(default_factory=list)
    modified: list[FieldChange] = Field(default_factory=list)
    counts_before: dict[str, int] = Field(default_factory=dict)
    counts_after: dict[str, int] = Field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.modified)

    def summary(self) -> str:
        return f"+{len(self.added)} −{len(self.removed)} ~{len(self.modified)}"


class IRVersion(BaseModel):
    """A content-addressed SketchIR snapshot. ``sha256`` is over canonical JSON,
    so a stage that changes nothing reuses the previous version's blob."""

    model_config = ConfigDict(extra="ignore")
    version: int
    stage: StageId
    attempt: int = 1
    sha256: str
    path: str = ""                  # trace/ir/{sha256}.json, relative to job_dir
    created_at: str


def canonical_ir_json(ir: dict[str, Any]) -> str:
    return json.dumps(ir, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def ir_sha256(ir: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_ir_json(ir).encode("utf-8")).hexdigest()


def _element_key(collection: str, item: dict[str, Any], index: int) -> str:
    prefix = _COLLECTION_PREFIX[collection]
    return f"{prefix}:{item.get('id') or index}"


def _element_type(item: dict[str, Any], collection: str) -> str:
    return str(
        item.get("feature_type") or item.get("dim_type")
        or item.get("kind") or item.get("type") or collection[:-1]
    )


def _index_collection(ir: dict[str, Any], collection: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(ir.get(collection) or []):
        if isinstance(item, dict):
            out[_element_key(collection, item, index)] = item
    return out


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    """Flatten a nested dict into dotted paths. Lists compare whole (a list of
    coordinates is one engineering fact, not N)."""
    if not isinstance(value, dict):
        return {prefix: value}
    out: dict[str, Any] = {}
    for key, val in value.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(val, dict):
            out.update(_flatten(val, path))
        else:
            out[path] = val
    return out


def diff_ir(before: dict[str, Any] | None, after: dict[str, Any]) -> IRDelta:
    """Compute the Engineering IR delta between two snapshots.

    The FIRST version of a job has no ``before``; every element is an addition,
    which is correct — the base-feature stage really does add them all.
    """
    delta = IRDelta()
    before = before or {}

    for collection in DIFF_COLLECTIONS:
        old = _index_collection(before, collection)
        new = _index_collection(after, collection)
        delta.counts_before[collection] = len(old)
        delta.counts_after[collection] = len(new)

        for key in new.keys() - old.keys():
            item = new[key]
            delta.added.append(ElementRef(
                key=key, collection=collection,
                id=str(item.get("id") or key.split(":", 1)[-1]),
                type=_element_type(item, collection),
            ))
        for key in old.keys() - new.keys():
            item = old[key]
            delta.removed.append(ElementRef(
                key=key, collection=collection,
                id=str(item.get("id") or key.split(":", 1)[-1]),
                type=_element_type(item, collection),
            ))
        for key in old.keys() & new.keys():
            flat_old = _flatten(old[key])
            flat_new = _flatten(new[key])
            for path in sorted(flat_old.keys() | flat_new.keys()):
                ov, nv = flat_old.get(path), flat_new.get(path)
                if ov != nv:
                    delta.modified.append(FieldChange(key=key, path=path, before=ov, after=nv))

    for field in DIFF_SCALARS:
        ov, nv = before.get(field), after.get(field)
        if ov != nv:
            delta.modified.append(FieldChange(key="", path=field, before=ov, after=nv))

    mfg_old = before.get("manufacturing") if isinstance(before.get("manufacturing"), dict) else {}
    mfg_new = after.get("manufacturing") if isinstance(after.get("manufacturing"), dict) else {}
    for field in DIFF_MANUFACTURING:
        ov, nv = mfg_old.get(field), mfg_new.get(field)
        if ov != nv:
            delta.modified.append(
                FieldChange(key="", path=f"manufacturing.{field}", before=ov, after=nv)
            )

    delta.added.sort(key=lambda r: r.key)
    delta.removed.sort(key=lambda r: r.key)
    delta.modified.sort(key=lambda c: (c.key, c.path))
    return delta


# ── stage trace ───────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StageTrace(BaseModel):
    """One stage, one attempt. Reruns APPEND a new attempt; nothing is
    overwritten, so two attempts of the same stage can be diffed."""

    model_config = ConfigDict(extra="ignore")

    stage: StageId
    attempt: int = 1
    status: StageStatus = StageStatus.PASS
    actor: str = "pipeline"         # "pipeline" | "operator:<id>"

    started_at: str = Field(default_factory=_now)
    ended_at: str | None = None
    duration_ms: float = 0.0

    input: StageIO = Field(default_factory=StageIO)
    output: StageIO = Field(default_factory=StageIO)

    understanding: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = None
    confidence_basis: str = ""

    reasoning: list[ReasoningNote] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
    uncertainties: list[Uncertainty] = Field(default_factory=list)
    warnings: list[TraceWarning] = Field(default_factory=list)

    ir_delta: IRDelta | None = None
    ir_version_before: int | None = None
    ir_version_after: int | None = None

    evidence: list[EvidenceRef] = Field(default_factory=list)
    model: ModelCall | None = None
    next_action: NextAction = NextAction.PROCEED
    cache_key: str = ""
    error: str | None = None

    @model_validator(mode="after")
    def _require_confidence_basis(self) -> StageTrace:
        """A confidence with no stated derivation is the failure mode this whole
        module exists to remove — refuse to store one."""
        if self.confidence is not None and not self.confidence_basis.strip():
            raise ValueError(
                f"stage {self.stage.value}: confidence={self.confidence} requires a "
                "confidence_basis (how it was computed)"
            )
        return self

    @property
    def name_en(self) -> str:
        return STAGE_NAMES[self.stage][0]

    @property
    def name_ja(self) -> str:
        return STAGE_NAMES[self.stage][1]

    def has_error(self) -> bool:
        return self.status is StageStatus.FAIL or any(
            w.severity == "error" for w in self.warnings
        )


# ── review + report ───────────────────────────────────────────────────────────

class ReviewQuestion(str, Enum):
    """The five questions the Mechanical Engineering Reviewer asks of every stage."""

    INTENT_LOST = "intent_lost"
    INFORMATION_INVENTED = "information_invented"
    FEATURE_MISSED = "feature_missed"
    DRAWING_MISUNDERSTOOD = "drawing_misunderstood"
    DOWNSTREAM_IMPOSSIBLE = "downstream_impossible"


class ReviewFinding(BaseModel):
    model_config = ConfigDict(extra="ignore")
    stage: StageId
    question: ReviewQuestion
    code: str
    severity: str = "warn"          # info | warn | error
    verdict: Verdict = Verdict.PLAUSIBLE
    #: only ENGINEERING findings are eligible to be the root cause
    fault_class: FaultClass = FaultClass.ENGINEERING
    statement_en: str = ""
    statement_ja: str = ""
    evidence: list[EvidenceRef] = Field(default_factory=list)
    confidence: float | None = None


class RecommendedAction(BaseModel):
    model_config = ConfigDict(extra="ignore")
    stage: StageId | None = None
    action: NextAction = NextAction.PROCEED
    rationale_en: str = ""
    rationale_ja: str = ""


class EngineeringReport(BaseModel):
    """Root-cause analysis — a pure function of the trace.

    ``earliest_root_cause`` names the first stage that made a wrong *engineering*
    decision. When the run was blocked by a dead dependency instead, it stays
    ``None`` and ``blocked_by_infrastructure`` names the stage that lost its
    input — because "improve Feature Recognition" is the wrong instruction when
    the OCR sidecar was never running.
    """

    model_config = ConfigDict(extra="ignore")
    stage_verdicts: dict[str, StageStatus] = Field(default_factory=dict)
    findings: list[ReviewFinding] = Field(default_factory=list)
    earliest_root_cause: StageId | None = None
    root_cause_finding: ReviewFinding | None = None
    #: first stage whose dependency failed; set when the run never got a fair run
    blocked_by_infrastructure: StageId | None = None
    infrastructure_faults: list[ReviewFinding] = Field(default_factory=list)
    overall_en: str = ""
    overall_ja: str = ""
    recommended_action: RecommendedAction = Field(default_factory=RecommendedAction)
    reviewed_at: str = Field(default_factory=_now)


# ── the trace ─────────────────────────────────────────────────────────────────

class EngineeringTrace(BaseModel):
    model_config = ConfigDict(extra="ignore")

    schema_version: str = TRACE_SCHEMA
    trace_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    job_id: str = ""
    tenant_id: str | None = None
    pipeline_sha: str | None = None
    input_fingerprint: str = ""

    started_at: str = Field(default_factory=_now)
    ended_at: str | None = None

    stages: list[StageTrace] = Field(default_factory=list)
    ir_versions: list[IRVersion] = Field(default_factory=list)
    report: EngineeringReport | None = None

    # ── queries ──
    def latest(self, stage: StageId) -> StageTrace | None:
        """Most recent attempt of a stage."""
        for st in reversed(self.stages):
            if st.stage is stage:
                return st
        return None

    def attempts(self, stage: StageId) -> list[StageTrace]:
        return [st for st in self.stages if st.stage is stage]

    def latest_per_stage(self) -> list[StageTrace]:
        """One entry per stage, latest attempt, in pipeline order."""
        seen: dict[StageId, StageTrace] = {}
        for st in self.stages:
            seen[st.stage] = st
        return [seen[s] for s in STAGE_ORDER if s in seen]

    def ir_version(self, version: int) -> IRVersion | None:
        for iv in self.ir_versions:
            if iv.version == version:
                return iv
        return None

    def next_ir_version(self) -> int:
        return len(self.ir_versions) + 1

    def total_duration_ms(self) -> float:
        return sum(st.duration_ms for st in self.stages)

    def to_public(self, *, verbosity: str = "summary") -> dict[str, Any]:
        """Serialise for the API. ``summary`` drops the per-stage raw output
        payloads (the debug UI fetches those per stage on demand)."""
        data = self.model_dump(mode="json")
        if verbosity == "full":
            return data
        for st in data.get("stages") or []:
            io = st.get("output") or {}
            io["summary"] = {
                k: v for k, v in (io.get("summary") or {}).items()
                if not isinstance(v, (dict, list)) or len(str(v)) < 512
            }
        return data
