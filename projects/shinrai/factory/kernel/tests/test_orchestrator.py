"""The Engineering Orchestrator + artifact bus (ADR-0007 Phase 4a/4b).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The property under test is the one that makes the whole design sound: a stage
cannot touch an artifact it did not declare, so ``stage_graph``'s requires/produces
can no longer drift from the code without a test going red.
"""
from __future__ import annotations

import asyncio

import pytest

from factory_kernel.artifacts import (
    ArtifactBus,
    MissingArtifact,
    UndeclaredRead,
    UndeclaredWrite,
    has_codec,
    register_json_codec,
)
from factory_kernel.orchestrator import (
    EngineeringOrchestrator,
    StageContext,
    StageOutcome,
)
from factory_kernel.stage_graph import (
    A_CAD_ARTIFACTS,
    A_CAD_PLAN,
    A_CONSTRAINT_GRAPH,
    A_EXTRACTION_PLAN,
    A_FEATURES,
    A_OCR_PAYLOAD,
    A_OCR_TEXT,
    A_PART_FAMILY,
    A_SKETCH_IR,
    A_SOURCE_DOC,
    A_SOURCE_PAGES,
    A_VERIFY_REPORT,
    STAGE_SPECS,
    spec,
)
from factory_kernel.trace import NextAction, StageId, StageStatus
from factory_kernel.trace_store import NullRecorder, TraceRecorder


#: Keys with no codec, captured BEFORE any test registers one, so the
#: persistability assertion below cannot be masked by later registrations.
_OPAQUE_AT_IMPORT = sorted(
    {k for s in STAGE_SPECS.values() for k in (*s.requires, *s.produces)}
    - {k for s in STAGE_SPECS.values() for k in (*s.requires, *s.produces) if has_codec(k)}
)


# ── a fake pipeline that honours the real specs ───────────────────────────────

class FakeStage:
    """Minimal stage that writes a marker for each declared output."""

    def __init__(self, stage_id: StageId, *, log: list[str], **behaviour) -> None:
        self.id = stage_id
        self._log = log
        self._behaviour = behaviour
        self.calls = 0

    def applies(self, ctx: StageContext) -> bool:
        return self._behaviour.get("applies", True)

    async def run(self, ctx: StageContext) -> StageOutcome:
        self.calls += 1
        self._log.append(self.id.value)
        if self._behaviour.get("raises"):
            raise RuntimeError("stage exploded")
        # read everything declared, to prove the contract holds
        for key in spec(self.id).requires:
            ctx.artifacts.get(key)
        for key in spec(self.id).produces:
            ctx.artifacts.set(key, {"by": self.id.value, "attempt": ctx.attempt})
        if self._behaviour.get("terminal") is not None:
            return StageOutcome(terminal=self._behaviour["terminal"])
        if self._behaviour.get("retry_until") and ctx.attempt < self._behaviour["retry_until"]:
            return StageOutcome(next_action=NextAction.RERUN_SELF, retry_hint="try harder")
        return StageOutcome()


def _pipeline(log: list[str], **per_stage) -> EngineeringOrchestrator:
    return EngineeringOrchestrator(
        [FakeStage(sid, log=log, **per_stage.get(sid.value, {})) for sid in STAGE_SPECS]
    )


def _ctx(tmp_path=None) -> StageContext:
    return StageContext(
        job_id="j1", tenant_id="t1", product="factory",
        job_dir=tmp_path, config={"input_fingerprint": "abc"},
    )


def _seeded_bus() -> ArtifactBus:
    bus = ArtifactBus()
    bus.seed(A_SOURCE_DOC, ["page1.png"])
    return bus


# ── the bus contract ──────────────────────────────────────────────────────────

def test_undeclared_read_raises():
    bus = ArtifactBus({A_OCR_TEXT: "hi", A_SKETCH_IR: {}})
    scoped = bus.scoped("feature_recognition", (A_OCR_TEXT,), (A_FEATURES,))
    assert scoped.get(A_OCR_TEXT) == "hi"
    with pytest.raises(UndeclaredRead):
        scoped.get(A_SKETCH_IR)


def test_undeclared_write_raises():
    bus = ArtifactBus()
    scoped = bus.scoped("feature_recognition", (), (A_FEATURES,))
    scoped.set(A_FEATURES, [1])
    with pytest.raises(UndeclaredWrite):
        scoped.set(A_SKETCH_IR, {})


def test_declared_but_absent_requirement_raises_a_distinct_error():
    scoped = ArtifactBus().scoped("x", (A_OCR_TEXT,), ())
    with pytest.raises(MissingArtifact):
        scoped.get(A_OCR_TEXT)
    assert scoped.get(A_OCR_TEXT, None) is None      # explicit default is honoured


def test_probing_an_undeclared_key_raises_rather_than_reporting_false():
    scoped = ArtifactBus().scoped("x", (A_OCR_TEXT,), ())
    assert scoped.has(A_OCR_TEXT) is False
    with pytest.raises(UndeclaredRead):
        scoped.has(A_SKETCH_IR)


def test_bus_records_what_each_stage_actually_touched():
    bus = ArtifactBus({A_OCR_TEXT: "hi"})
    scoped = bus.scoped("s", (A_OCR_TEXT,), (A_FEATURES,))
    scoped.get(A_OCR_TEXT)
    scoped.set(A_FEATURES, [])
    assert ("s", A_OCR_TEXT) in bus.reads
    assert ("s", A_FEATURES) in bus.writes


def test_codec_backed_artifacts_round_trip(tmp_path):
    bus = ArtifactBus({A_OCR_TEXT: "120x80", A_SKETCH_IR: {"units": "mm"}})
    bus.seed(A_SOURCE_DOC, ["a.png", "b.png"])
    assert bus.save(tmp_path)
    back = ArtifactBus.load(tmp_path)
    assert back.peek(A_OCR_TEXT) == "120x80"
    assert back.peek(A_SKETCH_IR)["units"] == "mm"
    assert [p.name for p in back.peek(A_SOURCE_DOC)] == ["a.png", "b.png"]
    assert A_OCR_TEXT in back.replayed


def test_opaque_artifacts_are_not_persisted_rather_than_guessed(tmp_path):
    class Opaque:
        pass

    bus = ArtifactBus({"weird_key": Opaque(), A_OCR_TEXT: "x"})
    bus.save(tmp_path)
    back = ArtifactBus.load(tmp_path)
    assert back.has(A_OCR_TEXT)
    assert not back.has("weird_key")
    assert not has_codec("weird_key")


def test_every_kernel_artifact_key_used_by_a_spec_is_persistable():
    """A key with no codec forces its producer to re-run on every targeted rerun.
    That is an acceptable outcome but must be a DELIBERATE one, so this pins the
    list. Snapshotted at import so later tests registering codecs cannot mask it."""
    # These carry live objects (a dataclass plan, a dispatch verdict, a constraint
    # graph, a designer brief); vision registers codecs for them at import time,
    # so a kernel-only run legitimately sees them as opaque.
    assert _OPAQUE_AT_IMPORT == [
        "constraint_graph", "designer_brief", "dispatch", "extraction_plan",
    ]


# ── orchestration ─────────────────────────────────────────────────────────────

def test_runs_every_stage_in_topological_order(tmp_path):
    log: list[str] = []
    result = asyncio.run(
        _pipeline(log).run(_ctx(tmp_path), bus=_seeded_bus(), recorder=NullRecorder())
    )
    assert log == [
        "drawing_understanding", "mechanical_understanding", "feature_recognition",
        "relationship_constraint", "base_feature", "dimension_assignment",
        "cad_planning", "mechanical_review", "cad_generation", "hitl",
    ]
    assert result.aborted_at is None
    assert len(result.executed) == 10


def test_a_terminal_outcome_stops_the_run(tmp_path):
    log: list[str] = []
    result = asyncio.run(
        _pipeline(log, mechanical_understanding={"terminal": "order_form"})
        .run(_ctx(tmp_path), bus=_seeded_bus(), recorder=NullRecorder())
    )
    assert result.terminal == "order_form"
    assert log == ["drawing_understanding", "mechanical_understanding"]


def test_an_exception_aborts_fail_closed(tmp_path):
    log: list[str] = []
    rec = TraceRecorder(tmp_path, job_id="j1")
    result = asyncio.run(
        _pipeline(log, base_feature={"raises": True})
        .run(_ctx(tmp_path), bus=_seeded_bus(), recorder=rec)
    )
    assert result.aborted_at is StageId.BASE_FEATURE
    assert result.terminal is None
    assert "cad_generation" not in log
    assert rec.trace.latest(StageId.BASE_FEATURE).status is StageStatus.FAIL


def test_a_stage_that_does_not_apply_is_skipped_not_failed(tmp_path):
    log: list[str] = []
    rec = TraceRecorder(tmp_path, job_id="j1")
    asyncio.run(
        _pipeline(log, feature_recognition={"applies": False})
        .run(_ctx(tmp_path), bus=_seeded_bus(), recorder=rec)
    )
    assert "feature_recognition" not in log
    assert rec.trace.latest(StageId.FEATURE_RECOGNITION).status is StageStatus.SKIPPED


def test_missing_upstream_artifact_blocks_rather_than_crashes(tmp_path):
    """Fail-closed: a stage whose requirement was never produced is BLOCKED with a
    named cause, not a KeyError halfway through extraction."""
    log: list[str] = []
    rec = TraceRecorder(tmp_path, job_id="j1")
    orch = _pipeline(log, feature_recognition={"applies": False})
    asyncio.run(orch.run(_ctx(tmp_path), bus=_seeded_bus(), recorder=rec))
    blocked = rec.trace.latest(StageId.RELATIONSHIP_CONSTRAINT)
    assert blocked.status is StageStatus.BLOCKED
    assert "upstream_artifact_missing" in [w.code for w in blocked.warnings]


def test_self_correction_is_bounded_and_both_attempts_are_kept(tmp_path):
    log: list[str] = []
    rec = TraceRecorder(tmp_path, job_id="j1")
    orch = _pipeline(log, feature_recognition={"retry_until": 2})
    asyncio.run(orch.run(_ctx(tmp_path), bus=_seeded_bus(), recorder=rec))
    attempts = rec.trace.attempts(StageId.FEATURE_RECOGNITION)
    assert [a.attempt for a in attempts] == [1, 2]
    assert log.count("feature_recognition") == 2


def test_a_non_retryable_stage_never_retries(tmp_path):
    log: list[str] = []
    assert not spec(StageId.BASE_FEATURE).retryable
    orch = _pipeline(log, base_feature={"retry_until": 5})
    asyncio.run(orch.run(_ctx(tmp_path), bus=_seeded_bus(), recorder=NullRecorder()))
    assert log.count("base_feature") == 1


def test_retry_is_capped_even_when_the_stage_keeps_asking(tmp_path):
    log: list[str] = []
    orch = _pipeline(log, feature_recognition={"retry_until": 99})
    asyncio.run(orch.run(_ctx(tmp_path), bus=_seeded_bus(), recorder=NullRecorder()))
    assert log.count("feature_recognition") == 2      # MAX_ATTEMPTS, not 99


def test_duplicate_or_unknown_stages_are_rejected_at_construction():
    log: list[str] = []
    with pytest.raises(ValueError, match="duplicate"):
        EngineeringOrchestrator([
            FakeStage(StageId.BASE_FEATURE, log=log),
            FakeStage(StageId.BASE_FEATURE, log=log),
        ])


# ── targeted rerun (Phase 4b) ─────────────────────────────────────────────────

def test_targeted_rerun_replays_the_prefix_and_reruns_the_rest(tmp_path):
    """The prompt's requirement: rerun Feature Recognition only — do NOT rerun OCR."""
    log: list[str] = []
    orch = _pipeline(log)
    bus = _seeded_bus()
    asyncio.run(orch.run(_ctx(tmp_path), bus=bus, recorder=NullRecorder()))
    assert len(log) == 10

    log.clear()
    rerun_log: list[str] = []
    orch2 = _pipeline(rerun_log)
    result = asyncio.run(
        orch2.run(_ctx(tmp_path), bus=bus, recorder=NullRecorder(),
                  only=StageId.FEATURE_RECOGNITION)
    )
    assert "drawing_understanding" not in rerun_log
    assert "mechanical_understanding" not in rerun_log
    assert "feature_recognition" in rerun_log
    assert "cad_generation" in rerun_log
    assert StageId.DRAWING_UNDERSTANDING in result.replayed
    assert StageId.FEATURE_RECOGNITION in result.executed


def test_rerun_drops_stale_outputs_so_nothing_serves_last_runs_value(tmp_path):
    log: list[str] = []
    orch = _pipeline(log)
    bus = _seeded_bus()
    asyncio.run(orch.run(_ctx(tmp_path), bus=bus, recorder=NullRecorder()))
    first_ir = bus.peek(A_SKETCH_IR)

    orch2 = _pipeline([])
    asyncio.run(
        orch2.run(_ctx(tmp_path), bus=bus, recorder=NullRecorder(),
                  only=StageId.FEATURE_RECOGNITION)
    )
    assert bus.peek(A_SKETCH_IR) is not first_ir      # regenerated, not reused


def test_rerun_executes_a_prefix_stage_whose_artifacts_could_not_be_restored(tmp_path):
    """Never serve a gap as a replay: if a 'replayed' stage's outputs are absent,
    run it rather than let a downstream stage read nothing."""
    log: list[str] = []
    orch = _pipeline(log)
    bus = _seeded_bus()
    asyncio.run(orch.run(_ctx(tmp_path), bus=bus, recorder=NullRecorder()))

    bus.drop({A_OCR_TEXT})                      # simulate an unrestorable artifact
    rerun_log: list[str] = []
    asyncio.run(
        _pipeline(rerun_log).run(_ctx(tmp_path), bus=bus, recorder=NullRecorder(),
                                 only=StageId.FEATURE_RECOGNITION)
    )
    assert "drawing_understanding" in rerun_log


def test_rerun_survives_a_process_restart_via_the_persisted_bus(tmp_path):
    """The real rerun path: the first run's artifacts come back off disk.

    Registers codecs for the object-backed keys the way ``vision`` does at import,
    so this exercises a fully-restorable pipeline rather than the degraded one a
    kernel-only environment would see.
    """
    for key in ("dispatch", "extraction_plan", "constraint_graph", "designer_brief"):
        register_json_codec(key)

    asyncio.run(_pipeline([]).run(_ctx(tmp_path), bus=_seeded_bus(), recorder=NullRecorder()))

    restored = ArtifactBus.load(tmp_path)
    assert restored.has(A_OCR_TEXT) and restored.has(A_SOURCE_PAGES)

    rerun_log: list[str] = []
    result = asyncio.run(
        _pipeline(rerun_log).run(_ctx(tmp_path), bus=restored, recorder=NullRecorder(),
                                 only=StageId.MECHANICAL_REVIEW)
    )
    assert rerun_log == ["mechanical_review", "cad_generation", "hitl"]
    assert StageId.DIMENSION_ASSIGNMENT in result.replayed


def test_replay_set_matches_the_published_rerun_plan():
    """The plan shown to the operator must be what execution actually does."""
    from factory_kernel.stage_graph import rerun_plan

    orch = EngineeringOrchestrator([FakeStage(sid, log=[]) for sid in STAGE_SPECS])
    rerun, replay = orch.replay_set(StageId.FEATURE_RECOGNITION)
    plan = rerun_plan(StageId.FEATURE_RECOGNITION, completed=set(STAGE_SPECS))
    assert {s.value for s in rerun} == set(plan["rerun"])
    assert {s.value for s in replay} == set(plan["replayed"])
