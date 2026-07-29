"""The Engineering Orchestrator — stage execution, replay, and targeted rerun.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-trace-observability.md §4/§6 · ADR-0007 Phase 4a/4b.

This is the control flow. Instead of one long function calling extraction steps in
sequence, an ordered list of :class:`Stage` objects each declare what they consume
and produce, and this module runs them against an enforced :class:`ArtifactBus`.

What that buys, and could not be had otherwise:

* **The dependency graph stops being a claim.** A stage that reads an undeclared
  artifact raises, so ``rerun_plan`` cannot silently drift from the code.
* **Targeted rerun becomes executable.** Stages before the target restore their
  artifacts from the persisted bus; the target and its transitive dependents run
  live. Nothing else re-runs.
* **Self-correction becomes bounded and visible.** A stage asking to retry gets
  exactly one extra attempt, recorded as its own :class:`StageTrace`, instead of a
  repair hidden inside an ``if``.

Kernel-level and dependency-free: it knows nothing about drawings, OCR, or CAD. The
Factory stages live in ``vision/factory_stages.py``.

**Fail-closed is preserved.** An unexpected exception aborts the run exactly as the
sequential pipeline did; a stage may end the run early by returning a terminal
outcome (the early ``return``s of the old function body, made explicit).
"""
from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from factory_kernel.artifacts import ArtifactBus, ScopedBus
from factory_kernel.stage_graph import (
    STAGE_SPECS,
    StageSpec,
    execution_order,
    invalidation_set,
    spec,
)
from factory_kernel.trace import (
    EngineeringTrace,
    NextAction,
    StageId,
    StageStatus,
    stage_index,
)
from factory_kernel.trace_store import NullRecorder, StageRecorder, TraceRecorder

#: Bounded self-correction. One extra attempt by default — enough to absorb the
#: repair loops the pipeline already had, far short of an unbounded retry storm.
MAX_ATTEMPTS = max(1, int(os.environ.get("FACTORY_TRACE_MAX_ATTEMPTS", "2")))


@dataclass
class StageOutcome:
    """What a stage reports back. Every field is optional: a stage that only
    produces artifacts and says nothing still yields a valid trace entry."""

    status: StageStatus = StageStatus.PASS
    next_action: NextAction = NextAction.PROCEED
    #: set to end the run here — the explicit form of the old early ``return``
    terminal: Any = None
    #: guidance carried into a ``rerun_self`` attempt
    retry_hint: str | None = None


@runtime_checkable
class Stage(Protocol):
    """One pipeline stage. Implementations wrap existing functions — the point is
    to own *sequencing and contracts*, not to reimplement extraction."""

    id: StageId

    async def run(self, ctx: StageContext) -> StageOutcome: ...

    def applies(self, ctx: StageContext) -> bool:
        """False when the stage is legitimately not part of this drawing's path
        (e.g. the VLM lane when Pipeline A already cleared its confidence gate)."""
        ...


@dataclass
class StageContext:
    """Everything a stage may touch. ``artifacts`` is scoped to the running stage,
    so the declaration in :mod:`stage_graph` is enforced rather than trusted."""

    job_id: str
    tenant_id: str | None
    product: str
    job_dir: Path | None
    config: dict[str, Any] = field(default_factory=dict)

    #: bound per stage by the orchestrator before ``run``
    artifacts: ScopedBus = None  # type: ignore[assignment]
    trace: StageRecorder = None  # type: ignore[assignment]
    attempt: int = 1
    retry_hint: str | None = None

    #: free-form run-scoped state that is NOT an inter-stage artifact
    #: (ingest errors, timing flags) — never used to pass geometry between stages.
    notes: dict[str, Any] = field(default_factory=dict)


@dataclass
class OrchestratorResult:
    """The run's outcome plus the evidence for how it got there."""

    terminal: Any
    trace: EngineeringTrace
    bus: ArtifactBus
    executed: list[StageId] = field(default_factory=list)
    replayed: list[StageId] = field(default_factory=list)
    skipped: list[StageId] = field(default_factory=list)
    aborted_at: StageId | None = None


class EngineeringOrchestrator:
    """Runs stages in pipeline order against an enforced artifact bus."""

    def __init__(self, stages: Sequence[Stage]) -> None:
        unknown = [s.id for s in stages if s.id not in STAGE_SPECS]
        if unknown:
            raise ValueError(f"stages without a StageSpec: {unknown}")
        duplicates = {s.id for s in stages if sum(1 for o in stages if o.id is s.id) > 1}
        if duplicates:
            raise ValueError(f"duplicate stages: {sorted(d.value for d in duplicates)}")
        by_id = {s.id: s for s in stages}
        # Topological over the artifact graph — NOT presentation order. Raises
        # CyclicStageGraph if the declarations cannot be satisfied in any order,
        # which is a build-time failure rather than a mid-run surprise.
        self.stages = [by_id[sid] for sid in execution_order(set(by_id))]

    def _spec(self, stage: Stage) -> StageSpec:
        return spec(stage.id)

    def replay_set(self, target: StageId) -> tuple[set[StageId], set[StageId]]:
        """(rerun, replay) for a targeted rerun of ``target``."""
        rerun = {target} | invalidation_set(target)
        replay = {s.id for s in self.stages} - rerun
        return rerun, replay

    async def run(
        self,
        ctx: StageContext,
        *,
        bus: ArtifactBus | None = None,
        recorder: TraceRecorder | None = None,
        only: StageId | None = None,
    ) -> OrchestratorResult:
        """Execute the pipeline.

        ``only`` runs a targeted rerun: that stage plus its transitive dependents
        execute live, everything before it replays from ``bus``. A stage whose
        artifacts are not all restorable is re-executed rather than skipped — a
        stale artifact served as fresh is the one failure this must never allow.
        """
        rec = recorder or NullRecorder()
        bus = bus if bus is not None else ArtifactBus()
        result = OrchestratorResult(terminal=None, trace=rec.trace, bus=bus)

        rerun_ids: set[StageId] | None = None
        if only is not None:
            rerun_ids, _ = self.replay_set(only)
            bus.drop(self._stale_keys(rerun_ids))

        for stage in self.stages:
            sspec = self._spec(stage)

            if rerun_ids is not None and stage.id not in rerun_ids:
                # Replay: only legitimate when every declared output is actually back.
                if all(bus.has(k) for k in sspec.produces):
                    result.replayed.append(stage.id)
                    continue
                # Not restorable — fall through and execute rather than serve a gap.

            ctx.artifacts = bus.scoped(stage.id.value, sspec.requires, sspec.produces)
            ctx.attempt = 1
            ctx.retry_hint = None

            if not self._requirements_met(bus, sspec):
                rec.block(
                    stage.id,
                    code="upstream_artifact_missing",
                    en=f"{stage.id.value} requires {sorted(set(sspec.requires) - bus.keys())}, "
                       "which no upstream stage produced.",
                    ja="上流ステージの成果物が不足しているため、この段階を実行できません。",
                )
                result.skipped.append(stage.id)
                continue

            if not stage.applies(ctx):
                rec.skip(
                    stage.id,
                    reason_en=f"{stage.id.value} does not apply to this drawing's path.",
                    reason_ja="この図面の経路では、この段階は適用されません。",
                )
                result.skipped.append(stage.id)
                continue

            outcome = await self._run_with_retry(stage, sspec, ctx, rec, bus)
            result.executed.append(stage.id)

            if outcome.status is StageStatus.FAIL and outcome.terminal is None:
                result.aborted_at = stage.id
                break
            if outcome.terminal is not None:
                result.terminal = outcome.terminal
                break

        if ctx.job_dir is not None:
            bus.save(ctx.job_dir)
        return result

    def _stale_keys(self, rerun_ids: set[StageId]) -> set[str]:
        """Artifacts a targeted rerun must discard.

        An artifact is stale only when **every** stage that produces it is
        re-running. ``sketch_ir`` is refined by Base Feature, Dimension Assignment
        and Mechanical Review; rerunning only Mechanical Review must keep the
        version Dimension Assignment left behind — that value is its *input*.
        Dropping every key the rerun set touches would delete it and force the
        whole upstream chain to re-execute, quietly defeating targeted rerun.
        """
        stale: set[str] = set()
        for sid in rerun_ids:
            for key in spec(sid).produces:
                producers = {s.id for s in self.stages if key in spec(s.id).produces}
                if producers <= rerun_ids:
                    stale.add(key)
        return stale

    def _requirements_met(self, bus: ArtifactBus, sspec: StageSpec) -> bool:
        return all(bus.has(key) for key in sspec.requires)

    async def _run_with_retry(
        self,
        stage: Stage,
        sspec: StageSpec,
        ctx: StageContext,
        rec: TraceRecorder,
        bus: ArtifactBus,
    ) -> StageOutcome:
        """Run a stage, honouring a single bounded ``rerun_self`` request."""
        outcome = StageOutcome()
        limit = MAX_ATTEMPTS if sspec.retryable else 1
        for attempt in range(1, limit + 1):
            ctx.attempt = attempt
            ctx.artifacts = bus.scoped(stage.id.value, sspec.requires, sspec.produces)
            try:
                with rec.stage(stage.id) as st:
                    ctx.trace = st
                    st.set_cache_key(_cache_key(ctx, sspec))
                    outcome = await stage.run(ctx)
                    st.set_status(outcome.status)
                    st.set_next_action(outcome.next_action)
                    if attempt > 1 and ctx.retry_hint:
                        st.note(
                            f"Retry attempt {attempt} with hint: {ctx.retry_hint}",
                            ja=f"再試行 {attempt} 回目（ヒント: {ctx.retry_hint}）",
                            kind="heuristic",
                        )
            except Exception as exc:  # noqa: BLE001 — recorded by rec.stage, then handled
                # Fail-closed: an unexpected error aborts, exactly as before.
                return StageOutcome(
                    status=StageStatus.FAIL,
                    next_action=NextAction.ABORT,
                    retry_hint=f"{type(exc).__name__}: {exc}",
                )

            if outcome.next_action is not NextAction.RERUN_SELF or attempt >= limit:
                break
            ctx.retry_hint = outcome.retry_hint
        return outcome


def _cache_key(ctx: StageContext, sspec: StageSpec) -> str:
    """Identity of this stage's inputs — the fingerprint a future cache would key
    on. Recorded now so a rerun can show what changed."""
    import hashlib

    digest = hashlib.sha256()
    digest.update(str(ctx.config.get("input_fingerprint", "")).encode("utf-8"))
    digest.update(sspec.id.value.encode("utf-8"))
    for key in sorted(sspec.requires):
        digest.update(key.encode("utf-8"))
    return digest.hexdigest()[:16]
