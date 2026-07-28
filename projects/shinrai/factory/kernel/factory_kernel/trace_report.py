"""Root-cause analysis over an Engineering Trace — the deterministic reviewer.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-trace-observability.md §5 · ADR-0007.

The Mechanical Engineering Reviewer asks five questions of every stage. This
module answers them from **stored evidence only** — every finding it emits is
``CONFIRMED``. The optional 26B pass (``vision/mechanical_reviewer.py``) adds
``PLAUSIBLE`` findings on top; a model opinion never outranks a deterministic
check, and neither can change geometry or readiness.

    Did this stage lose engineering intent?      → ir_delta.removed
    Did this stage invent information?           → added element with no evidence
    Did it miss obvious manufacturing features?  → OCR feature token with no IR element
    Did it misunderstand the drawing?            → parity/verify disagreement at this stage
    Did it make downstream CAD impossible?       → a later stage failed on this stage's output

**Root cause = the earliest stage carrying a CONFIRMED error-severity finding.**
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Any

from factory_kernel.concepts import concept_tokens_in_text
from factory_kernel.trace import (
    STAGE_ORDER,
    EngineeringReport,
    EngineeringTrace,
    EvidenceRef,
    FaultClass,
    NextAction,
    RecommendedAction,
    ReviewFinding,
    ReviewQuestion,
    StageId,
    StageStatus,
    StageTrace,
    Verdict,
    stage_index,
)

#: Warning codes that mean a DEPENDENCY failed, not that the drawing was misread.
#: A stage waiting on a dead sidecar has made no engineering claim to be wrong
#: about, so these can never be a root cause — they get their own section and a
#: "restore the service" recommendation.
_INFRA_CODES = frozenset({
    "ingest_degraded", "ingest_failed", "qa_unavailable", "vision_unavailable",
    "upstream_artifact_missing", "preview_unavailable", "step_compile_unavailable",
    "render_unavailable", "pipeline_timeout", "mesh_unavailable",
})

#: Substrings that identify a transport/service failure inside a free-form code
#: (the vision lane stuffs raw errors like "vision_request_failed: 501 " in).
_INFRA_PATTERNS = (
    "request_failed", "connection", "unreachable", "timeout", "timed out",
    "econnrefused", "econnreset", "_unavailable", "502", "503", "504",
)


def is_infrastructure_code(code: str) -> bool:
    """True when a warning code describes a dependency failure.

    Deliberately generous: mis-labelling an engineering error as infra only loses
    a root cause (visible, someone re-reads the ladder), while mis-labelling infra
    as engineering sends someone to rewrite a stage that was never given input.
    """
    text = (code or "").strip().lower()
    if not text:
        return False
    return text in _INFRA_CODES or any(p in text for p in _INFRA_PATTERNS)

IRLookup = Callable[[str], "dict[str, Any] | None"]

#: Sources that carry their own justification. An element added from OCR or by
#: the operator is grounded by definition; anything else needs cited evidence.
_GROUNDED_SOURCES = frozenset({"ocr", "operator", "cv"})

#: Concept tokens live in ONE place (factory_kernel.concepts.CONCEPT_TOKENS) so the
#: Tier-0 check here and the Tier-1 reasoner can never drift apart (ADR-0008 §1).


def _element_source(collection: str, item: dict[str, Any]) -> str:
    """Provenance of one IR element.

    Honours BOTH signals the codebase uses: the explicit ``source`` field that
    ``SemanticFeature``/``SemanticDimension`` carry (ADR-0006), and the older
    merge-layer convention that an OCR-harvested dimension carries an ``ocr_``
    id prefix — the same inference ``engineering_ir._infer_source`` makes. Missing
    the second one would accuse ``merge.py`` of inventing every number it read.
    """
    explicit = str(item.get("source") or "").strip().lower()
    if explicit:
        return explicit
    if collection == "dimensions" and str(item.get("id") or "").startswith("ocr_"):
        return "ocr"
    return ""


def _feature_types_in_ir(ir: dict[str, Any] | None) -> set[str]:
    """Every feature type the IR carries — realised or merely proposed. A
    carried-but-unrealised feature is NOT a detection failure (ADR-0006), so it
    counts as detected here."""
    if not ir:
        return set()
    out: set[str] = set()
    for item in ir.get("features") or []:
        if isinstance(item, dict):
            out.add(str(item.get("feature_type") or item.get("kind") or "").lower())
    for item in ir.get("dimensions") or []:
        if isinstance(item, dict):
            out.add(str(item.get("dim_type") or item.get("kind") or "").lower())
    for rel in ir.get("relationships") or []:
        if isinstance(rel, dict):
            out.add(str(rel.get("type") or rel.get("kind") or "").lower())
    return {t for t in out if t}


def _ocr_feature_expectations(ocr_text: str) -> list[tuple[str, str]]:
    """(concept_key, matched token) for every concept the drawing text names.

    Delegates to the shared vocabulary so Tier 0 and Tier 1 read the same list.
    """
    return concept_tokens_in_text(ocr_text)


def _ir_producing_stages(trace: EngineeringTrace) -> list[StageTrace]:
    return [st for st in trace.stages if st.ir_version_after is not None]


def _detection_stage(trace: EngineeringTrace) -> StageId:
    """Which stage owns feature detection for this run. Prefers the dedicated
    stage; falls back to the first IR-producing stage while Base/Feature/
    Dimension remain fused (design Part 2, Phase 6)."""
    if trace.latest(StageId.FEATURE_RECOGNITION) is not None:
        return StageId.FEATURE_RECOGNITION
    producers = _ir_producing_stages(trace)
    return producers[0].stage if producers else StageId.DRAWING_UNDERSTANDING


# ── the five deterministic checks ─────────────────────────────────────────────

def _check_intent_lost(trace: EngineeringTrace) -> list[ReviewFinding]:
    """A stage that removed IR elements destroyed engineering information that a
    previous stage had established."""
    out: list[ReviewFinding] = []
    for st in trace.stages:
        removed = list(st.ir_delta.removed) if st.ir_delta else []
        if not removed:
            continue
        # Operator rejection is a decision, not a loss.
        if st.actor.startswith("operator"):
            continue
        listing = ", ".join(f"{r.type} {r.key}" for r in removed[:6])
        out.append(ReviewFinding(
            stage=st.stage,
            question=ReviewQuestion.INTENT_LOST,
            code="elements_removed",
            severity="error" if any(r.collection == "features" for r in removed) else "warn",
            verdict=Verdict.CONFIRMED,
            statement_en=(
                f"{len(removed)} element(s) present in IR_v{st.ir_version_before} "
                f"are absent from IR_v{st.ir_version_after}: {listing}"
            ),
            statement_ja=(
                f"IR_v{st.ir_version_before} に存在した要素 {len(removed)} 件が "
                f"IR_v{st.ir_version_after} で失われました: {listing}"
            ),
            evidence=[EvidenceRef(kind="constraint", ref=r.key, text=r.type) for r in removed[:6]],
        ))
    return out


def _check_information_invented(
    trace: EngineeringTrace, ir_lookup: IRLookup | None
) -> list[ReviewFinding]:
    """An element that appeared with neither a grounded source nor cited evidence
    was invented — the TRUST violation this pipeline must never commit."""
    out: list[ReviewFinding] = []
    if ir_lookup is None:
        return out
    for st in trace.stages:
        if not st.ir_delta or not st.ir_delta.added or st.ir_version_after is None:
            continue
        version = trace.ir_version(st.ir_version_after)
        ir = ir_lookup(version.sha256) if version else None
        if not ir:
            continue
        cited = {e.ref for e in st.evidence if e.ref}
        ungrounded: list[str] = []
        for ref in st.ir_delta.added:
            items = ir.get(ref.collection) or []
            item = next(
                (i for i in items if isinstance(i, dict) and str(i.get("id") or "") == ref.id),
                None,
            )
            if item is None:
                continue
            source = _element_source(ref.collection, item)
            if source in _GROUNDED_SOURCES or ref.key in cited:
                continue
            # A vision-proposed topology is expected and honest; a vision-proposed
            # NUMBER is not (OCR owns numbers).
            if ref.collection == "dimensions" and source not in _GROUNDED_SOURCES:
                ungrounded.append(ref.key)
        if ungrounded:
            listing = ", ".join(ungrounded[:6])
            out.append(ReviewFinding(
                stage=st.stage,
                question=ReviewQuestion.INFORMATION_INVENTED,
                code="ungrounded_dimension",
                severity="error",
                verdict=Verdict.CONFIRMED,
                statement_en=(
                    f"{len(ungrounded)} dimension(s) were added without an OCR source or "
                    f"cited evidence: {listing}. OCR owns numbers."
                ),
                statement_ja=(
                    f"OCR 由来でも根拠付きでもない寸法 {len(ungrounded)} 件が追加されました: {listing}。"
                    "数値は OCR が権威です。"
                ),
                evidence=[EvidenceRef(kind="constraint", ref=k) for k in ungrounded[:6]],
            ))
    return out


def _check_feature_missed(
    trace: EngineeringTrace, ocr_text: str, ir_lookup: IRLookup | None
) -> list[ReviewFinding]:
    """The drawing text names a manufacturing feature the IR never carried."""
    if not ocr_text.strip() or not trace.ir_versions:
        return []
    final = trace.ir_versions[-1]
    ir = ir_lookup(final.sha256) if ir_lookup else None
    present = _feature_types_in_ir(ir)
    stage = _detection_stage(trace)
    out: list[ReviewFinding] = []
    for feature_type, token in _ocr_feature_expectations(ocr_text):
        if feature_type in present:
            continue
        out.append(ReviewFinding(
            stage=stage,
            question=ReviewQuestion.FEATURE_MISSED,
            code=f"missing_{feature_type}",
            severity="error",
            verdict=Verdict.CONFIRMED,
            statement_en=(
                f"The drawing text carries '{token}' ({feature_type}), but no "
                f"{feature_type} feature reached the Engineering IR."
            ),
            statement_ja=(
                f"図面テキストに「{token}」（{feature_type}）がありますが、"
                f"{feature_type} フィーチャが Engineering IR に到達していません。"
            ),
            evidence=[EvidenceRef(kind="ocr_span", text=token)],
        ))
    return out


def _check_drawing_misunderstood(trace: EngineeringTrace) -> list[ReviewFinding]:
    """A stage whose own warnings say the IR disagrees with the drawing."""
    parity_codes = {
        "topology_mismatch", "dimension_mismatch", "feature_count_underfit",
        "ocr_underfit", "qa_drawing_mismatch", "degraded_flat_plate",
        "degraded_disk", "degraded_shaft",
    }
    out: list[ReviewFinding] = []
    for st in trace.stages:
        hits = [w for w in st.warnings if w.code in parity_codes]
        if not hits:
            continue
        codes = ", ".join(sorted({w.code for w in hits}))
        out.append(ReviewFinding(
            stage=st.stage,
            question=ReviewQuestion.DRAWING_MISUNDERSTOOD,
            code="parity_disagreement",
            severity="error" if any(w.severity == "error" for w in hits) else "warn",
            verdict=Verdict.CONFIRMED,
            statement_en=f"The IR disagrees with the drawing at this stage: {codes}.",
            statement_ja=f"この段階で IR と図面が一致していません: {codes}。",
        ))
    return out


def _check_infrastructure(trace: EngineeringTrace) -> list[ReviewFinding]:
    """Stages whose DEPENDENCY failed. Reported, never blamed.

    Also catches the quieter case the first live run exposed: a stage that
    completed with `degraded` status but produced nothing usable (Drawing
    Understanding read 0 of 1 pages at confidence 0.00 because the OCR sidecar
    was down). Status alone would have ranked it below a later hard failure.
    """
    out: list[ReviewFinding] = []
    for st in trace.stages:
        codes = [w.code for w in st.warnings if is_infrastructure_code(w.code)]
        starved = (
            st.confidence == 0.0
            and st.status in (StageStatus.DEGRADED, StageStatus.FAIL, StageStatus.BLOCKED)
        )
        if not codes and not starved:
            continue
        detail = ", ".join(sorted(set(codes))) or "produced no usable output"
        out.append(ReviewFinding(
            stage=st.stage,
            question=ReviewQuestion.DOWNSTREAM_IMPOSSIBLE,
            code="infrastructure_fault",
            severity="error",
            verdict=Verdict.CONFIRMED,
            fault_class=FaultClass.INFRASTRUCTURE,
            statement_en=(
                f"{st.name_en} could not do its job because a dependency failed: {detail}"
                + (f" (confidence {st.confidence:.2f} — no usable output)" if starved else "")
            ),
            statement_ja=(
                f"依存サービスの障害により {st.name_ja} を実行できませんでした: {detail}"
            ),
        ))
    return out


def _first_infrastructure_stage(findings: Iterable[ReviewFinding]) -> StageId | None:
    infra = [f for f in findings if f.fault_class is FaultClass.INFRASTRUCTURE]
    return min(infra, key=lambda f: stage_index(f.stage)).stage if infra else None


def _demote_cascade(
    findings: list[ReviewFinding], blocked_at: StageId | None
) -> list[ReviewFinding]:
    """Engineering findings at or after an infrastructure block are consequences.

    You cannot judge whether Feature Recognition misread a drawing when it was
    handed zero characters of OCR text. Those findings stay visible — silently
    dropping them would hide real signal — but they are re-classed CASCADE so
    they can never be selected as the root cause.
    """
    if blocked_at is None:
        return findings
    cutoff = stage_index(blocked_at)
    out: list[ReviewFinding] = []
    for f in findings:
        if f.fault_class is FaultClass.ENGINEERING and stage_index(f.stage) >= cutoff:
            out.append(f.model_copy(update={"fault_class": FaultClass.CASCADE}))
        else:
            out.append(f)
    return out


def _check_downstream_impossible(trace: EngineeringTrace) -> list[ReviewFinding]:
    """A stage failed or was blocked; the last stage to touch the IR before it
    produced the input it could not use."""
    out: list[ReviewFinding] = []
    producers = _ir_producing_stages(trace)
    for st in trace.stages:
        if st.status not in (StageStatus.FAIL, StageStatus.BLOCKED):
            continue
        upstream = [p for p in producers if stage_index(p.stage) < stage_index(st.stage)]
        if not upstream:
            continue
        culprit = upstream[-1]
        if culprit.stage is st.stage:
            continue
        reason = st.error or ", ".join(w.code for w in st.warnings) or st.status.value
        out.append(ReviewFinding(
            stage=culprit.stage,
            question=ReviewQuestion.DOWNSTREAM_IMPOSSIBLE,
            code="downstream_blocked",
            severity="error",
            verdict=Verdict.CONFIRMED,
            statement_en=(
                f"{culprit.name_en} produced IR_v{culprit.ir_version_after}, on which "
                f"{st.name_en} could not proceed ({reason})."
            ),
            statement_ja=(
                f"{culprit.name_ja} が生成した IR_v{culprit.ir_version_after} では "
                f"{st.name_ja} を実行できませんでした（{reason}）。"
            ),
        ))
    return out


# ── the report ────────────────────────────────────────────────────────────────

def _stage_verdicts(trace: EngineeringTrace) -> dict[str, StageStatus]:
    return {st.stage.value: st.status for st in trace.latest_per_stage()}


def _earliest_root_cause(
    trace: EngineeringTrace, findings: Iterable[ReviewFinding]
) -> tuple[StageId | None, ReviewFinding | None]:
    """Earliest stage (pipeline order) with a CONFIRMED error-severity finding.

    Falls back to the earliest hard-failed stage, so a run that crashed before
    any finding could be computed still attributes.
    """
    # Only ENGINEERING findings may be a root cause. Infrastructure faults and
    # their cascades are reported separately — blaming a stage for a dead
    # sidecar sends someone to rewrite code that was never given input.
    engineering = [f for f in findings if f.fault_class is FaultClass.ENGINEERING]
    confirmed = [
        f for f in engineering
        if f.verdict is Verdict.CONFIRMED and f.severity == "error"
    ]
    if confirmed:
        best = min(confirmed, key=lambda f: (stage_index(f.stage), f.code))
        return best.stage, best
    plausible = [f for f in engineering if f.severity == "error"]
    if plausible:
        best = min(plausible, key=lambda f: (stage_index(f.stage), f.code))
        return best.stage, best

    # Fall back to a hard-failed stage only when no infrastructure fault explains
    # it — otherwise the earliest FAIL is just the loudest victim of the outage.
    if any(f.fault_class is FaultClass.INFRASTRUCTURE for f in findings):
        return None, None
    failed = [
        st for st in trace.latest_per_stage()
        if st.status in (StageStatus.FAIL, StageStatus.BLOCKED)
    ]
    if failed:
        return min(failed, key=lambda st: stage_index(st.stage)).stage, None
    return None, None


def _recommended_action(
    trace: EngineeringTrace,
    root: StageId | None,
    finding: ReviewFinding | None,
    blocked_at: StageId | None = None,
) -> RecommendedAction:
    if root is None and blocked_at is not None:
        st = trace.latest(blocked_at)
        name_en = st.name_en if st else blocked_at.value
        name_ja = st.name_ja if st else blocked_at.value
        return RecommendedAction(
            stage=blocked_at,
            action=NextAction.ESCALATE,
            rationale_en=(
                f"Restore the dependency {name_en} needs, then re-run. No engineering "
                "root cause can be assigned while a required service is down."
            ),
            rationale_ja=(
                f"{name_ja} が必要とする依存サービスを復旧してから再実行してください。"
                "必要なサービスが停止している間は技術的な根本原因を特定できません。"
            ),
        )
    if root is None:
        return RecommendedAction(
            action=NextAction.PROCEED,
            rationale_en="No stage introduced a confirmed engineering error.",
            rationale_ja="確定的な技術エラーを導入した段階はありません。",
        )
    st = trace.latest(root)
    name_en = st.name_en if st else root.value
    name_ja = st.name_ja if st else root.value
    if st is not None and st.status is StageStatus.BLOCKED:
        action = NextAction.ASK_OPERATOR
    elif finding is not None and finding.question is ReviewQuestion.FEATURE_MISSED:
        action = NextAction.RERUN_SELF
    elif finding is not None and finding.question is ReviewQuestion.INFORMATION_INVENTED:
        action = NextAction.ASK_OPERATOR
    else:
        action = NextAction.RERUN_SELF
    detail_en = f" ({finding.code})" if finding else ""
    return RecommendedAction(
        stage=root,
        action=action,
        rationale_en=f"Rerun {name_en} — the earliest stage carrying a confirmed error{detail_en}.",
        rationale_ja=f"確定エラーを持つ最初の段階「{name_ja}」を再実行してください{detail_en}。",
    )


def build_report(
    trace: EngineeringTrace,
    *,
    ocr_text: str = "",
    ir_lookup: IRLookup | None = None,
    extra_findings: Iterable[ReviewFinding] = (),
) -> EngineeringReport:
    """Deterministic Engineering Report. ``extra_findings`` carries PLAUSIBLE
    model judgements from the optional 26B reviewer — they are ranked below the
    CONFIRMED checks and can never displace one."""
    findings: list[ReviewFinding] = []
    findings += _check_intent_lost(trace)
    findings += _check_information_invented(trace, ir_lookup)
    findings += _check_feature_missed(trace, ocr_text, ir_lookup)
    findings += _check_drawing_misunderstood(trace)
    findings += _check_downstream_impossible(trace)
    findings += _check_infrastructure(trace)
    findings += list(extra_findings)

    # An outage upstream makes every engineering judgement below it unfair —
    # re-class those as CASCADE before anything is selected as root cause.
    blocked_at = _first_infrastructure_stage(findings)
    findings = _demote_cascade(findings, blocked_at)
    findings.sort(key=lambda f: (stage_index(f.stage), f.verdict.value, f.code))

    root, root_finding = _earliest_root_cause(trace, findings)
    verdicts = _stage_verdicts(trace)
    infra = [f for f in findings if f.fault_class is FaultClass.INFRASTRUCTURE]

    if root is None and blocked_at is not None:
        st = trace.latest(blocked_at)
        label_en = st.name_en if st else blocked_at.value
        label_ja = st.name_ja if st else blocked_at.value
        codes = ", ".join(sorted({f.code for f in infra}))
        overall_en = (
            f"Blocked by infrastructure at {label_en} ({codes}) — no engineering "
            "root cause could be determined; downstream failures are consequences."
        )
        overall_ja = (
            f"{label_ja} でインフラ障害により停止しました（{codes}）。"
            "技術的な根本原因は特定できません。以降の失敗はその結果です。"
        )
    elif root is None:
        overall_en = "No stage introduced a confirmed engineering error."
        overall_ja = "確定的な技術エラーを導入した段階はありません。"
    else:
        st = trace.latest(root)
        label_en = st.name_en if st else root.value
        label_ja = st.name_ja if st else root.value
        detail_en = root_finding.statement_en if root_finding else "the stage did not complete"
        detail_ja = root_finding.statement_ja if root_finding else "この段階は完了しませんでした"
        overall_en = f"Earliest root cause: {label_en} — {detail_en}"
        overall_ja = f"最初の根本原因: {label_ja} — {detail_ja}"

    return EngineeringReport(
        stage_verdicts=verdicts,
        findings=findings,
        earliest_root_cause=root,
        root_cause_finding=root_finding,
        blocked_by_infrastructure=blocked_at if root is None else None,
        infrastructure_faults=infra,
        overall_en=overall_en,
        overall_ja=overall_ja,
        recommended_action=_recommended_action(trace, root, root_finding, blocked_at),
    )


def stage_ladder(trace: EngineeringTrace) -> list[dict[str, Any]]:
    """Compact per-stage rows for the debug UI left rail and the CLI."""
    rows: list[dict[str, Any]] = []
    for stage in STAGE_ORDER:
        st = trace.latest(stage)
        if st is None:
            continue
        rows.append({
            "stage": stage.value,
            "name_en": st.name_en,
            "name_ja": st.name_ja,
            "status": st.status.value,
            "attempt": st.attempt,
            "attempts": len(trace.attempts(stage)),
            "confidence": st.confidence,
            "confidence_basis": st.confidence_basis,
            "duration_ms": round(st.duration_ms, 1),
            "delta": st.ir_delta.summary() if st.ir_delta else None,
            "ir_version_after": st.ir_version_after,
            "warnings": [w.code for w in st.warnings],
        })
    return rows
