"""Recovery analysis (§11) — the smallest intervention that helps.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

"Re-run the pipeline" is always available and almost always the wrong advice: on
a twelve-page drawing it costs twenty minutes of GPU to re-do the reading that was
already correct. This section answers the useful question instead — *what is the
least work that would move this from unusable to usable?*

Every option is costed from real numbers, not estimates:

* the **blast radius** comes from ``stage_graph.rerun_plan`` — the same declared
  artifact graph the rerun planner uses, so a recommendation can never propose a
  rerun the executor would refuse;
* the **runtime** is the sum of *this run's own* measured stage durations;
* the **benefit** is the §10 counterfactual for the same condition, so a
  recommendation can never promise a gain the counterfactual does not show.

Options are ranked by benefit per second. That ratio is exposed as ``leverage``
so the ordering is auditable rather than asserted.
"""
from __future__ import annotations

from factory_kernel.stage_graph import STAGE_SPECS, rerun_plan
from factory_kernel.trace import STAGE_NAMES, StageId, stage_index

from .context import ReviewContext
from .model import (
    Basis,
    ConditionId,
    Counterfactual,
    MissingInformation,
    PropagationGraph,
    RecoveryKind,
    RecoveryOption,
    RiskBand,
    Severity,
    TrustDashboard,
    TrustDelta,
)
from .propagation import CONDITION_LABELS

#: Leverage for an option that costs no runtime at all (restore a service, ask the
#: operator). It has to outrank every timed option, but it must stay FINITE:
#: ``float("inf")`` is not JSON-compliant, and it silently broke both the API
#: response and the persisted document — the save path swallows its own errors, so
#: the only symptom was a 500 on a job whose review had appeared to succeed.
IMMEDIATE_LEVERAGE = 1_000_000.0

#: Conditions a rerun cannot fix, because the missing input is not in the system.
#: Re-running detection on a sheet that was never read produces the same answer
#: slightly slower.
_HUMAN_ONLY: dict[ConditionId, RecoveryKind] = {
    ConditionId.INFRASTRUCTURE_OUTAGE: RecoveryKind.RESTORE_SERVICE,
    ConditionId.SOURCE_UNREADABLE: RecoveryKind.SUPPLY_DOCUMENT,
}

#: Conditions worth offering an option for even when they are a CONSEQUENCE.
#: An operator confirming a size resolves it whatever caused it to be unsupported,
#: and it is usually the cheapest option on the whole list — excluding it on
#: "fix the cause first" grounds would hide the best answer.
_ALWAYS_ACTIONABLE: frozenset[ConditionId] = frozenset(_HUMAN_ONLY) | {
    ConditionId.UNSUPPORTED_DIMENSION,
}


def _stage_seconds(ctx: ReviewContext, stages: list[StageId]) -> float:
    """Measured cost of re-running these stages, from this run's own timings."""
    total = 0.0
    for sid in stages:
        st = ctx.stage(sid)
        if st is not None:
            total += st.duration_ms
    return round(total / 1000.0, 1)


def _plan_for(ctx: ReviewContext, stage: StageId) -> tuple[list[StageId], list[StageId]]:
    completed = {st.stage for st in ctx.trace.stages}
    if stage not in completed:
        return [stage], []
    plan = rerun_plan(stage, completed=completed)
    rerun = [StageId(v) for v in plan["rerun"]]
    replayed = [StageId(v) for v in plan["replayed"]]
    return rerun, replayed


def _from_condition(
    ctx: ReviewContext,
    condition: ConditionId,
    stage: StageId | None,
    counterfactual: Counterfactual | None,
) -> RecoveryOption | None:
    label = CONDITION_LABELS[condition][0]
    gain = counterfactual.overall_delta if counterfactual else 0.0
    deltas: list[TrustDelta] = list(counterfactual.trust_deltas) if counterfactual else []
    risk_after = counterfactual.risk_after if counterfactual else RiskBand.HIGH

    kind = _HUMAN_ONLY.get(condition)
    if kind is RecoveryKind.RESTORE_SERVICE:
        return RecoveryOption(
            kind=kind, stage=stage,
            title_en="Restore the unavailable service, then re-run",
            title_ja="停止中のサービスを復旧してから再実行",
            detail_en=(
                "No engineering conclusion can be drawn while a required dependency is "
                "down. Nothing else on this list is worth doing first."
            ),
            rerun_stages=[], replayed_stages=[],
            estimated_seconds=0.0,
            expected_gain=deltas, expected_overall_gain=gain,
            expected_risk_after=risk_after,
            leverage=IMMEDIATE_LEVERAGE if gain > 0 else 0.0,
        )
    if kind is RecoveryKind.SUPPLY_DOCUMENT:
        return RecoveryOption(
            kind=kind, stage=stage,
            title_en="Supply the sheets that were never read",
            title_ja="未読の図面を提供",
            detail_en=(
                "Re-reading will return the same result: the pages are not in the system. "
                "Obtain them, then re-run from the reading stage."
            ),
            rerun_stages=[], replayed_stages=[],
            estimated_seconds=0.0,
            expected_gain=deltas, expected_overall_gain=gain,
            expected_risk_after=risk_after,
            leverage=gain,
        )

    if condition is ConditionId.UNSUPPORTED_DIMENSION:
        # Two genuine options here; the operator one is offered because a value the
        # sheet never carried cannot be recovered by reading it again.
        return RecoveryOption(
            kind=RecoveryKind.ASK_OPERATOR, stage=stage,
            title_en="Confirm the unsupported dimensions with the operator",
            title_ja="根拠のない寸法をオペレーターに確認",
            detail_en=(
                "Each confirmed value becomes an explicit human source, which is what these "
                "sizes currently lack. Faster than any re-read and it cannot fail."
            ),
            rerun_stages=[], replayed_stages=[],
            estimated_seconds=0.0,
            expected_gain=deltas, expected_overall_gain=gain,
            expected_risk_after=risk_after,
            leverage=IMMEDIATE_LEVERAGE if gain > 0 else 0.0,
        )

    if stage is None:
        return None

    rerun, replayed = _plan_for(ctx, stage)
    seconds = _stage_seconds(ctx, rerun)
    spec = STAGE_SPECS.get(stage)
    name_en = STAGE_NAMES[stage][0]
    name_ja = STAGE_NAMES[stage][1]
    replay_note = (
        f" {len(replayed)} earlier stage(s) replay from the stored record and are not re-run."
        if replayed else ""
    )
    return RecoveryOption(
        kind=RecoveryKind.RERUN_STAGE, stage=stage,
        title_en=f"Re-run {name_en} only",
        title_ja=f"{name_ja}のみ再実行",
        detail_en=f"Addresses {label.lower()}.{replay_note}",
        rerun_stages=rerun, replayed_stages=replayed,
        estimated_seconds=seconds,
        expected_gain=deltas, expected_overall_gain=gain,
        expected_risk_after=risk_after,
        uses_model=bool(spec and spec.uses_model),
        leverage=round(gain / max(seconds, 1.0), 6),
    )


def _from_missing(
    ctx: ReviewContext, missing: list[MissingInformation]
) -> list[RecoveryOption]:
    """Information nobody can re-derive — it has to be asked for."""
    blocking = [m for m in missing if m.blocking or m.severity is Severity.CRITICAL]
    if not blocking:
        return []
    labels = ", ".join(m.label_en for m in blocking[:4])
    hinted = [m for m in blocking if m.hinted_in_drawing]
    if hinted:
        # Costed like any other rerun. An option that names stages to re-run and
        # then quotes zero seconds would corrupt the benefit-per-second ordering
        # that this whole section is ranked by.
        rerun, replayed = _plan_for(ctx, StageId.DRAWING_UNDERSTANDING)
        return [RecoveryOption(
            kind=RecoveryKind.RERUN_STAGE,
            stage=StageId.DRAWING_UNDERSTANDING,
            title_en=f"Re-read the title block for {', '.join(m.label_en for m in hinted[:3])}",
            title_ja="表題欄の再読取",
            detail_en=(
                "These appear on the sheet but did not reach the part, so the information "
                "exists and only needs to be extracted. Re-reading the sheet invalidates "
                f"everything built from it — {len(rerun)} stage(s) would re-run."
            ),
            rerun_stages=rerun,
            replayed_stages=replayed,
            estimated_seconds=_stage_seconds(ctx, rerun),
            expected_overall_gain=0.0,
            expected_risk_after=RiskBand.HIGH,
            leverage=0.0,
        )]
    return [RecoveryOption(
        kind=RecoveryKind.ASK_OPERATOR,
        title_en=f"Obtain {labels} from the customer",
        title_ja="客先へ不足情報を確認",
        detail_en=(
            "Not present on the drawing, so no amount of re-reading will recover it. "
            "The part cannot be ordered without it."
        ),
        rerun_stages=[], replayed_stages=[],
        estimated_seconds=0.0,
        expected_overall_gain=0.0,
        expected_risk_after=RiskBand.HIGH,
        leverage=0.0,
    )]


def build_recovery(
    ctx: ReviewContext,
    graph: PropagationGraph,
    counterfactuals: list[Counterfactual],
    missing: list[MissingInformation],
    trust: TrustDashboard,
    limit: int = 5,
) -> list[RecoveryOption]:
    """Ranked interventions, cheapest effective one first."""
    by_condition = {c.condition: c for c in counterfactuals}

    options: list[RecoveryOption] = []
    seen: set[tuple[str, str]] = set()
    for node in graph.nodes:
        if node.id is ConditionId.MANUFACTURING_RISK:
            continue
        if not node.is_source and node.id not in _ALWAYS_ACTIONABLE:
            # Repairing a consequence while its cause stands is the advice this
            # section exists to stop giving.
            continue
        option = _from_condition(ctx, node.id, node.owner, by_condition.get(node.id))
        if option is None:
            continue
        signature = (option.kind.value, option.stage.value if option.stage else "")
        if signature in seen:
            continue
        seen.add(signature)
        options.append(option)

    for option in _from_missing(ctx, missing):
        signature = (option.kind.value, option.stage.value if option.stage else "missing")
        if signature not in seen:
            seen.add(signature)
            options.append(option)

    if not options:
        options.append(RecoveryOption(
            kind=RecoveryKind.NONE,
            title_en="No corrective action is indicated",
            title_ja="是正措置は不要です",
            detail_en="Nothing in the record identifies work that would raise engineering trust.",
            basis=Basis.RECOMMENDED,
            expected_risk_after=RiskBand.LOW,
        ))

    options.sort(key=lambda o: (
        -o.leverage,
        -o.expected_overall_gain,
        len(o.rerun_stages),
        stage_index(o.stage) if o.stage else -1,
    ))
    return options[:limit]
