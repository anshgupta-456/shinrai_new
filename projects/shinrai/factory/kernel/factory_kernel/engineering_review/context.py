"""ReviewContext — the assembled execution record, indexed once.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

Every analyzer in this package is a pure function of this context. Building the
indexes once here (rather than per analyzer) is what keeps the review
deterministic *and* cheap: one pass over the IR snapshots, no re-derivation, and
no second opinion about what an element key means.

**The orchestrator requires no additional inference.** Everything below is read
out of what ADR-0007 and ADR-0008 already persisted. When a signal is absent the
context records a *limitation* rather than guessing — a review that quietly
invents its inputs is worse than one that admits it was partially blind.

!!! note "Why two private imports"
    ``diff_ir`` decides what an element KEY is, and ``trace_report`` decides what
    counts as a grounded SOURCE. Provenance here must agree with both exactly, or
    the review would accuse a stage of inventing an element that the trace's own
    delta calls evidenced. Re-implementing either rule would be a drift bug
    waiting to happen, so the parity is imported rather than copied.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from factory_kernel.concepts import concepts_in_ir, incomplete_concepts
from factory_kernel.dual_path import DualPathResult
from factory_kernel.stage_graph import A_SKETCH_IR, STAGE_SPECS
from factory_kernel.trace import (
    EngineeringReport,
    EngineeringTrace,
    EvidenceRef,
    StageId,
    StageStatus,
    StageTrace,
    diff_ir,
    stage_index,
)
from factory_kernel.trace_report import _element_source as element_source  # parity: see docstring

IRLookup = Callable[[str], "dict[str, Any] | None"]

#: Sources that carry their own justification (mirrors ``trace_report``).
GROUNDED_SOURCES = frozenset({"ocr", "operator", "cv"})


@dataclass(frozen=True)
class IRSnapshot:
    """One Engineering IR version, with its concept projection precomputed."""

    version: int
    stage: StageId
    ir: dict[str, Any]
    concepts: frozenset[str]


@dataclass
class ElementHistory:
    """One IR element's life, reconstructed from the version chain."""

    key: str
    collection: str = ""
    element_type: str = ""
    created_by: StageId | None = None
    created_version: int | None = None
    removed_by: StageId | None = None
    modified_by: list[StageId] = field(default_factory=list)
    #: the element as it stood the last time it was seen
    item: dict[str, Any] = field(default_factory=dict)
    source: str = ""
    evidence: list[EvidenceRef] = field(default_factory=list)

    @property
    def present_at_end(self) -> bool:
        return self.removed_by is None

    @property
    def evidenced(self) -> bool:
        return self.source in GROUNDED_SOURCES or bool(self.evidence)


@dataclass
class ReviewContext:
    """Everything the analyzers read. Assembled by :func:`build_context`."""

    trace: EngineeringTrace
    final_ir: dict[str, Any] | None = None
    ocr_text: str = ""
    dual: DualPathResult | None = None
    report: EngineeringReport | None = None
    page_count: int = 1
    difficulty: str = "unknown"
    readiness: str = ""

    # ── derived ──
    snapshots: list[IRSnapshot] = field(default_factory=list)
    elements: dict[str, ElementHistory] = field(default_factory=dict)
    latest_stages: dict[StageId, StageTrace] = field(default_factory=dict)
    final_concepts: frozenset[str] = frozenset()
    incomplete: dict[str, list[str]] = field(default_factory=dict)
    #: what the reviewer could NOT see, stated plainly
    limitations: list[str] = field(default_factory=list)

    # ── convenience accessors ────────────────────────────────────────────────

    def stage(self, sid: StageId) -> StageTrace | None:
        return self.latest_stages.get(sid)

    def ran(self, sid: StageId) -> bool:
        return sid in self.latest_stages

    def understanding(self, sid: StageId) -> dict[str, Any]:
        st = self.latest_stages.get(sid)
        return (st.understanding or {}) if st else {}

    def confidence(self, sid: StageId) -> float | None:
        st = self.latest_stages.get(sid)
        return st.confidence if st else None

    def warning_codes(self, sid: StageId | None = None) -> set[str]:
        stages = self.trace.stages if sid is None else self.trace.attempts(sid)
        return {w.code for st in stages for w in st.warnings}

    def failed_stages(self) -> list[StageTrace]:
        return [
            st for st in self.latest_stages.values()
            if st.status in (StageStatus.FAIL, StageStatus.BLOCKED)
        ]

    @property
    def metadata(self) -> dict[str, Any]:
        meta = (self.final_ir or {}).get("metadata")
        return meta if isinstance(meta, dict) else {}

    @property
    def manufacturing(self) -> dict[str, Any]:
        mfg = (self.final_ir or {}).get("manufacturing")
        return mfg if isinstance(mfg, dict) else {}

    @property
    def verify_report(self) -> dict[str, Any]:
        vr = self.metadata.get("verify_report")
        return vr if isinstance(vr, dict) else {}

    @property
    def constraint_graph(self) -> dict[str, Any]:
        cg = self.metadata.get("constraint_graph")
        return cg if isinstance(cg, dict) else {}

    @property
    def cad_workspace(self) -> dict[str, Any]:
        ws = self.metadata.get("cad_workspace")
        return ws if isinstance(ws, dict) else {}

    @property
    def part_family(self) -> str:
        return str(
            self.metadata.get("part_family")
            or self.understanding(StageId.MECHANICAL_UNDERSTANDING).get("part_type")
            or "unknown"
        )

    @property
    def has_dual_path(self) -> bool:
        return self.dual is not None and self.dual.ran

    def expected_concepts(self) -> frozenset[str]:
        """Concepts the independent reading asserts, evidence-backed where possible."""
        if not self.has_dual_path:
            return frozenset()
        exp = self.dual.expected  # type: ignore[union-attr]
        return frozenset(exp.evidenced_keys() or exp.keys())

    def elements_in(self, collection: str) -> list[ElementHistory]:
        return sorted(
            (e for e in self.elements.values() if e.collection == collection),
            key=lambda e: e.key,
        )

    def ir_consumers_after(self, version: int | None) -> list[StageId]:
        """Stages that read the Engineering IR at or after ``version``.

        Derived from the declared contract (``requires`` contains ``sketch_ir``)
        intersected with what actually ran — a stage that never ran consumed
        nothing, no matter what it declares.
        """
        if version is None:
            return []
        out: list[StageId] = []
        for sid, st in self.latest_stages.items():
            spec = STAGE_SPECS.get(sid)
            if spec is None or A_SKETCH_IR not in spec.requires:
                continue
            before = st.ir_version_before
            after = st.ir_version_after
            reached = (before is not None and before >= version) or (
                after is not None and after > version
            )
            if reached or (before is None and after is None):
                out.append(sid)
        return sorted(out, key=stage_index)


# ── assembly ──────────────────────────────────────────────────────────────────

def _snapshots(trace: EngineeringTrace, ir_lookup: IRLookup | None) -> list[IRSnapshot]:
    if ir_lookup is None:
        return []
    out: list[IRSnapshot] = []
    for version in trace.ir_versions:
        ir = ir_lookup(version.sha256)
        if isinstance(ir, dict):
            out.append(IRSnapshot(
                version=version.version,
                stage=version.stage,
                ir=ir,
                concepts=frozenset(concepts_in_ir(ir)),
            ))
    return out


def _index_by_key(ir: dict[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
    """key → (collection, item), using the SAME keys ``diff_ir`` produces.

    Built by diffing against an empty IR so the key derivation is literally the
    one the trace records, not a re-implementation of it.
    """
    delta = diff_ir({}, ir)
    out: dict[str, tuple[str, dict[str, Any]]] = {}
    for ref in delta.added:
        items = ir.get(ref.collection) or []
        item = next(
            (i for i in items if isinstance(i, dict) and str(i.get("id") or "") == ref.id),
            None,
        )
        out[ref.key] = (ref.collection, item if isinstance(item, dict) else {})
    return out


def _histories_from_final(final_ir: dict[str, Any] | None) -> dict[str, ElementHistory]:
    """Fallback when no IR snapshots survive: index the final model alone.

    Provenance is genuinely unknown here — nothing records which stage created
    what — so ``created_by`` stays ``None`` and the limitation is declared. But the
    element's own SOURCE is still readable, which is what dimension trust and the
    evidence rules actually need. Going fully blind instead would report a model
    full of unsourced dimensions as "unmeasurable", which is a strictly worse
    answer than "measurable, origin unknown".
    """
    histories: dict[str, ElementHistory] = {}
    if not final_ir:
        return histories
    for key, (collection, item) in _index_by_key(final_ir).items():
        histories[key] = ElementHistory(
            key=key,
            collection=collection,
            element_type=str(
                item.get("feature_type") or item.get("dim_type")
                or item.get("kind") or item.get("type") or collection[:-1]
            ),
            item=item,
            source=element_source(collection, item),
        )
    return histories


def _element_histories(
    trace: EngineeringTrace, snapshots: list[IRSnapshot]
) -> dict[str, ElementHistory]:
    """Walk the version chain once and record who created, changed and removed what."""
    histories: dict[str, ElementHistory] = {}
    if not snapshots:
        return histories

    #: stage → the evidence keys that stage cited, for grounding lookups
    cited: dict[StageId, set[str]] = {}
    for st in trace.stages:
        cited.setdefault(st.stage, set()).update(e.ref for e in st.evidence if e.ref)
    evidence_by_ref: dict[str, list[EvidenceRef]] = {}
    for st in trace.stages:
        for ev in st.evidence:
            if ev.ref:
                evidence_by_ref.setdefault(ev.ref, []).append(ev)

    previous: dict[str, tuple[str, dict[str, Any]]] = {}
    for snap in snapshots:
        current = _index_by_key(snap.ir)

        for key in sorted(current.keys() - previous.keys()):
            collection, item = current[key]
            hist = histories.get(key)
            if hist is None:
                hist = ElementHistory(key=key, collection=collection)
                histories[key] = hist
                hist.created_by = snap.stage
                hist.created_version = snap.version
            else:
                # Re-added after a removal — the later stage restored it.
                hist.removed_by = None
                hist.modified_by.append(snap.stage)
            hist.item = item
            hist.element_type = str(
                item.get("feature_type") or item.get("dim_type")
                or item.get("kind") or item.get("type") or collection[:-1]
            )
            hist.source = element_source(collection, item)
            hist.evidence = list(evidence_by_ref.get(key, ()))
            if not hist.evidence and key in cited.get(snap.stage, set()):
                hist.evidence = [EvidenceRef(kind="constraint", ref=key)]

        for key in sorted(previous.keys() - current.keys()):
            hist = histories.get(key)
            if hist is not None:
                hist.removed_by = snap.stage

        for key in sorted(previous.keys() & current.keys()):
            if previous[key][1] != current[key][1]:
                hist = histories.get(key)
                if hist is not None:
                    hist.modified_by.append(snap.stage)
                    hist.item = current[key][1]
                    hist.source = element_source(current[key][0], current[key][1])

        previous = current

    return histories


def build_context(
    *,
    trace: EngineeringTrace,
    final_ir: dict[str, Any] | None = None,
    ocr_text: str = "",
    dual: DualPathResult | None = None,
    ir_lookup: IRLookup | None = None,
    page_count: int = 1,
    difficulty: str = "unknown",
    readiness: str = "",
) -> ReviewContext:
    """Assemble and index the execution record. Never raises on partial input."""
    snapshots = _snapshots(trace, ir_lookup)
    effective_ir = final_ir if isinstance(final_ir, dict) else (
        snapshots[-1].ir if snapshots else None
    )
    elements = _element_histories(trace, snapshots) or _histories_from_final(effective_ir)

    ctx = ReviewContext(
        trace=trace,
        final_ir=effective_ir,
        ocr_text=ocr_text or "",
        dual=dual,
        report=trace.report,
        page_count=max(1, int(page_count or 1)),
        difficulty=difficulty or "unknown",
        readiness=readiness or "",
        snapshots=snapshots,
        elements=elements,
        latest_stages={st.stage: st for st in trace.latest_per_stage()},
        final_concepts=frozenset(concepts_in_ir(effective_ir)),
        incomplete={c: gaps for c, _, gaps in incomplete_concepts(effective_ir)},
    )

    # ── honest degradation: say what could not be seen ──
    if ir_lookup is None or not snapshots:
        ctx.limitations.append(
            "Engineering IR snapshots were unavailable, so no element can be attributed to "
            "the stage that created it; evidence was read from the final model alone."
        )
    if dual is None:
        ctx.limitations.append(
            "No independent second reading was available, so concept coverage and "
            "near-miss classification fall back to the drawing text alone."
        )
    elif not dual.ran:
        ctx.limitations.append(
            f"The independent reading did not run ({dual.skipped_reason}); "
            "near-miss classification is limited to what the model itself carries."
        )
    if not (ocr_text or "").strip():
        ctx.limitations.append(
            "No drawing text was recovered, so no dimension can be checked against a "
            "source annotation."
        )
    if effective_ir is None:
        ctx.limitations.append(
            "No Engineering IR was committed by this run; the review describes the "
            "execution only, not a reconstructed model."
        )
    return ctx
