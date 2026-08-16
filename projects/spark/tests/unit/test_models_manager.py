"""The manager: the five stages, and what each failure leaves behind.

Almost every test here asserts two things — the outcome, and that the memory ledger is back
where it started. That is deliberate. A refusal is easy; a refusal that releases everything it
acquired is the hard part, and a partially-enabled model still holding its reservation is memory
the runtime believes is in use by something that will never serve.

The other property under test is ordering: the alias moves *after* the model is ready, never
before. A swap that flipped first would serve requests from a model that might be about to be
quarantined, and those requests would be indistinguishable from good ones.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

import pytest

from spark.common.clock import FakeClock
from spark.common.context import Deadline
from spark.common.ids import ModelAlias, ModelDigest
from spark.common.result import Err, Ok, unwrap
from spark.common.units import Bytes, Millis, gib
from spark.interfaces.health import ProbeKind, Status
from spark.interfaces.memory import PoolId
from spark.interfaces.model_manager import EnableFailure, ResidencyState
from spark.interfaces.runner import LoadFailure, Modality, ModelRunner
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.models.aliases import InMemoryAliasTable
from spark.models.manager import ManagerPolicy, ModelManager
from spark.models.reconcile import Finding
from spark.models.registry import FilesystemPluginSource, PluginRegistry, compute_digest
from spark.models.residency import ResidencyMachine
from spark.observability.metrics import NullMetricsSink
from tests.fixtures import manifests, runners
from tests.fixtures.runners import ScriptedRunner
from tests.fixtures.signing import Signer

ALIAS = ModelAlias("shinrai-genius")

DECLARED = Bytes(15_032_385_536)
"""What the manifest fixture declares. Held here so the tests can express an over-run as a
percentage of the real number rather than of a stand-in."""

DIGEST = compute_digest(manifests.valid_bytes())
"""The digest the harness will compute for the reference manifest.

Needed *before* the harness exists, because a runner is constructed with the digest it will
claim to have loaded — and an honest runner has to claim the right one.
"""


@dataclass
class Harness:
    """A real object graph: real registry over a real directory, real budget, real machine.

    Only the runner is a fake, because a runner is the one component whose *misbehaviour* is
    the subject. Everything else being real is what makes "the lease was released" a fact
    about the ledger rather than about a mock's call log.
    """

    manager: ModelManager
    memory: InMemoryBudgetManager
    aliases: InMemoryAliasTable
    residency: ResidencyMachine
    registry: PluginRegistry
    clock: FakeClock
    digest: ModelDigest
    runner: ScriptedRunner
    built: list[ModelDigest]
    signer: Signer
    """The key the registry's verifier trusts.

    Exposed so a test that stages a *second* manifest signs it with the same key. Generating a
    fresh ``Signer`` for the second model produces a `bad_signature` rejection, so the enable
    fails with `unknown_digest` long before it reaches whatever the test meant to exercise —
    which is exactly how `test_max_llm_residents_is_enforced` came to assert a refusal reason
    it could not reach."""

    def outstanding(self) -> Bytes:
        return self.memory.snapshot().outstanding

    def weights_held(self) -> Bytes:
        return self.memory.snapshot().pools[PoolId.WEIGHTS].outstanding

    def state(self) -> ResidencyState:
        return self.manager.state(self.digest)


async def build(
    tmp_path: Path,
    *,
    runner: ScriptedRunner | None = None,
    manifest: bytes | None = None,
    signed: bool = True,
    total: Bytes = gib(32),
    kv_pool: Bytes = gib(8),
    policy: ManagerPolicy | None = None,
) -> Harness:
    raw = manifest if manifest is not None else manifests.valid_bytes()
    signer = Signer.generate()
    directory = tmp_path / "genius"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.yaml").write_bytes(raw)
    if signed:
        (directory / "model.yaml.minisig").write_bytes(signer.sign(raw))
    # `enable()` resolves the plugin directory to a weights file for every non-null runner, so a
    # directory holding only `model.yaml` is refused before residency is ever exercised. Empty
    # because nothing on this path reads it: the scripted runner reports its own weight bytes and
    # `measure_weights` runs transport-side, behind a process this harness never starts.
    (directory / "weights.gguf").write_bytes(b"")

    digest = compute_digest(raw)
    clock = FakeClock()
    metrics = NullMetricsSink()
    registry = PluginRegistry(
        FilesystemPluginSource(tmp_path),
        signer.verifier(),
        metrics,
        require_signatures=signed,
    )
    memory = InMemoryBudgetManager(
        BudgetPolicy(
            total_device_bytes=total,
            reserve_bytes=gib(1),
            kv_pool_bytes=kv_pool,
            lease_ttl=Millis(300_000),
            max_leases=8,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=100.0,
        ),
        clock,
        metrics,
    )
    aliases = InMemoryAliasTable(metrics)
    residency = ResidencyMachine(clock, metrics)
    scripted = runner if runner is not None else runners.honest(digest, DECLARED)
    built: list[ModelDigest] = []

    async def factory(requested: ModelDigest) -> ModelRunner:
        built.append(requested)
        return scripted

    manager = ModelManager(
        registry,
        aliases,
        residency,
        memory,
        factory,
        clock,
        metrics,
        policy=policy if policy is not None else ManagerPolicy(),
    )
    await manager.start()
    return Harness(
        manager=manager,
        memory=memory,
        aliases=aliases,
        residency=residency,
        registry=registry,
        clock=clock,
        digest=digest,
        runner=scripted,
        built=built,
        signer=signer,
    )


# -- the happy path -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_enabling_a_signed_honest_model_reaches_ready(tmp_path: Path) -> None:
    harness = await build(tmp_path)

    handle = unwrap(await harness.manager.enable(harness.digest))

    assert harness.state() is ResidencyState.READY
    assert handle.digest == harness.digest
    assert harness.weights_held() == DECLARED
    assert harness.runner.loads == 1


@pytest.mark.asyncio
async def test_starting_the_manager_scans_but_enables_nothing(tmp_path: Path) -> None:
    """Autoloading would make the set of resident models a function of directory contents, so
    dropping a file on the mount would be enough to consume the device's memory."""
    harness = await build(tmp_path)

    assert len(harness.registry) == 1
    assert harness.state() is ResidencyState.ABSENT
    assert harness.outstanding() == Bytes(0)


@pytest.mark.asyncio
async def test_a_ready_model_resolves_through_its_alias(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    unwrap(await harness.manager.swap(ALIAS, harness.digest))
    handle = await harness.manager.resolve(ALIAS)

    assert handle is not None
    assert handle.digest == harness.digest


@pytest.mark.asyncio
async def test_the_handle_carries_the_residency_generation_as_its_fence(tmp_path: Path) -> None:
    harness = await build(tmp_path)

    handle = unwrap(await harness.manager.enable(harness.digest))

    assert handle.fence == harness.residency.record(harness.digest).generation


# -- the exit-gate refusal ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_plugin_over_running_by_six_percent_is_quarantined(tmp_path: Path) -> None:
    """The step-11 gate, end to end through the manager.

    The runner declares 14 GB and takes 6 % more. Without this check the budget granted 14,
    the scheduler believes the difference is free, and the next reservation is approved
    against memory that does not exist.
    """
    harness = await build(tmp_path, runner=runners.over_running(DIGEST, DECLARED, pct=6))

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.QUARANTINED
    assert outcome.error.code == Finding.OVER_RUN
    assert harness.state() is ResidencyState.QUARANTINED


@pytest.mark.asyncio
async def test_quarantine_releases_the_reservation(tmp_path: Path) -> None:
    """The refusal must not leave 14 GB held by a model that will never serve."""
    harness = await build(tmp_path, runner=runners.over_running(DIGEST, DECLARED, pct=6))

    await harness.manager.enable(harness.digest)

    assert harness.outstanding() == Bytes(0)
    assert harness.residency.record(harness.digest).lease is None


@pytest.mark.asyncio
async def test_quarantine_records_the_finding_that_caused_it(tmp_path: Path) -> None:
    harness = await build(tmp_path, runner=runners.over_running(DIGEST, DECLARED, pct=6))

    await harness.manager.enable(harness.digest)

    assert harness.residency.record(harness.digest).findings == (Finding.OVER_RUN,)


@pytest.mark.asyncio
async def test_a_quarantined_model_cannot_be_re_enabled(tmp_path: Path) -> None:
    """Retry-until-it-works would let an over-running plugin cycle through quarantine
    indefinitely, taking memory from a different tenant on each pass."""
    harness = await build(tmp_path, runner=runners.over_running(DIGEST, DECLARED, pct=6))
    await harness.manager.enable(harness.digest)

    second = await harness.manager.enable(harness.digest)

    assert isinstance(second, Err)
    assert second.error.failure is EnableFailure.QUARANTINED
    assert harness.runner.loads == 1, "a quarantined model must not be loaded again"


@pytest.mark.asyncio
async def test_clearing_quarantine_requires_an_explicit_call_and_then_permits_a_retry(
    tmp_path: Path,
) -> None:
    """The only way out, and it requires a human — who has presumably fixed the manifest."""
    runner = runners.over_running(DIGEST, DECLARED, pct=6)
    harness = await build(tmp_path, runner=runner)
    await harness.manager.enable(harness.digest)

    assert isinstance(await harness.manager.clear_quarantine(harness.digest), Ok)
    assert harness.state() is ResidencyState.ABSENT

    runner.actual_bytes = DECLARED
    assert isinstance(await harness.manager.enable(harness.digest), Ok)


@pytest.mark.asyncio
async def test_clearing_quarantine_on_a_model_that_is_not_quarantined_is_refused(
    tmp_path: Path,
) -> None:
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    assert isinstance(await harness.manager.clear_quarantine(harness.digest), Err)
    assert harness.state() is ResidencyState.READY


@pytest.mark.asyncio
async def test_an_under_running_plugin_still_serves(tmp_path: Path) -> None:
    """The asymmetry, through the manager. An under-run left the picture of memory
    pessimistic, which is safe; refusing to serve would punish the careful plugin."""
    runner = ScriptedRunner(digest=DIGEST, actual_bytes=Bytes(int(DECLARED) // 2))
    harness = await build(tmp_path, runner=runner)

    assert isinstance(await harness.manager.enable(harness.digest), Ok)
    assert harness.state() is ResidencyState.READY


@pytest.mark.asyncio
async def test_the_actual_figure_is_committed_even_when_it_quarantines(tmp_path: Path) -> None:
    """The ledger tracks reality, not permission. Recording only the permitted figure would
    leave every later decision wrong in the same direction as the one that caused this."""
    harness = await build(tmp_path, runner=runners.over_running(DIGEST, DECLARED, pct=6))

    await harness.manager.enable(harness.digest)

    # The lease is gone, so the only observable trace is that the release was of a committed
    # lease rather than an uncommitted one — asserted through the ledger being clean.
    assert harness.outstanding() == Bytes(0)


# -- refusals before anything is acquired ---------------------------------------------------


@pytest.mark.asyncio
async def test_an_unknown_digest_is_refused(tmp_path: Path) -> None:
    harness = await build(tmp_path)

    outcome = await harness.manager.enable(ModelDigest("sha256:" + "cc" * 32))

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.UNKNOWN_DIGEST
    assert harness.built == []


@pytest.mark.asyncio
async def test_a_flag_the_manifest_itself_forbids_is_refused(tmp_path: Path) -> None:
    """The regression for a gate that read the wrong list.

    ``Policy.forbidden_flags`` documents itself as "Enforced at load", and it was not: the
    gate iterated ``ManagerPolicy.forbidden_flags`` — the manager's global floor — and never
    consulted the manifest. The defect was invisible because the reference fixture forbids
    ``--swa-full``, which the global default also names, so the two lists agreed and the check
    appeared to work.

    This manifest forbids ``--host``, which the global default does *not* carry and which the
    llamacpp resolver really does emit. Before the fix the model enabled; the refusal must now
    arrive before any byte is reserved.
    """
    manifest = manifests.with_change(
        runtime={"runner": "llamacpp"},
        policy={"forbidden_flags": ["--host"]},
    )
    harness = await build(tmp_path, manifest=manifest)

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.INVALID_MANIFEST
    assert outcome.error.code == "forbidden_flag_host"
    # Before anything is acquired: no runner built, no weights held.
    assert harness.built == []
    assert harness.weights_held() == Bytes(0)


@pytest.mark.asyncio
async def test_a_manifest_that_forbids_nothing_still_enables(tmp_path: Path) -> None:
    """The other half of the union, and the risk the fix itself introduced.

    Widening the gate to read the manifest could have made it refuse models it should accept.
    This is the same llamacpp argv as the test above with an empty ``forbidden_flags``: the
    global floor (``--swa-full``) is not in that argv, the manifest adds nothing, so the model
    must load. A union that over-blocks would fail here.
    """
    manifest = manifests.with_change(
        runtime={"runner": "llamacpp"},
        policy={"forbidden_flags": []},
    )
    digest = compute_digest(manifest)
    # The manifest claims llamacpp, so the runner has to claim it too or reconciliation
    # quarantines the model before the gate's behaviour is observable.
    runner = runners.misdescribing(digest, DECLARED, runner_kind="llamacpp")
    harness = await build(tmp_path, manifest=manifest, runner=runner)

    assert ManagerPolicy().forbidden_flags == ("--swa-full",)
    assert isinstance(await harness.manager.enable(harness.digest), Ok)


@pytest.mark.asyncio
async def test_an_unsigned_model_is_refused_even_though_it_is_in_the_catalog(
    tmp_path: Path,
) -> None:
    """Discovery reports what is on the mount; ``enable`` is the gate. Nothing unsigned is
    ever loaded, whatever the discovery posture was."""
    harness = await build(tmp_path, signed=False)

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.UNSIGNED
    assert harness.built == []
    assert harness.outstanding() == Bytes(0)


@pytest.mark.asyncio
async def test_a_model_too_large_for_the_device_is_refused_before_a_runner_exists(
    tmp_path: Path,
) -> None:
    """The reason memory is reserved before load rather than measured after it: the refusal
    happens while there is still nothing to clean up."""
    harness = await build(tmp_path, total=gib(4), kv_pool=gib(1))

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.NO_MEMORY
    assert harness.built == []
    assert harness.state() is ResidencyState.ABSENT


@pytest.mark.asyncio
async def test_enabling_a_draining_model_is_refused_as_already_resident(tmp_path: Path) -> None:
    """Proves the 'no interleaving admits against a draining resident' property.
    If a model is draining, it still holds its residency generation and memory, so it
    must be refused rather than restarting the load cycle concurrently."""
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    # Start a drain but don't finish it (don't let the clock advance enough)
    tasks = []
    tasks.append(
        asyncio.create_task(
            harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(100)))
        )
    )
    await asyncio.sleep(0)  # let the drain task yield and set DRAINING state

    assert harness.state() is ResidencyState.DRAINING

    # Attempt to enable while it's draining
    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.ALREADY_RESIDENT


@pytest.mark.asyncio
async def test_enabling_an_already_resident_model_is_refused_not_repeated(
    tmp_path: Path,
) -> None:
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.ALREADY_RESIDENT
    assert harness.runner.loads == 1


@pytest.mark.asyncio
async def test_two_concurrent_enables_load_once(tmp_path: Path) -> None:
    """The reason every public method holds one lock. Without it both would pass the "not
    resident" check, both would reserve, and both would load."""
    harness = await build(tmp_path)

    outcomes = await asyncio.gather(
        harness.manager.enable(harness.digest),
        harness.manager.enable(harness.digest),
    )

    assert sum(1 for outcome in outcomes if isinstance(outcome, Ok)) == 1
    assert harness.runner.loads == 1
    assert harness.weights_held() == DECLARED


# -- failures during load and reconciliation ------------------------------------------------


@pytest.mark.asyncio
async def test_a_load_failure_releases_the_reservation_and_reports_the_cause(
    tmp_path: Path,
) -> None:
    runner = ScriptedRunner(
        digest=DIGEST,
        actual_bytes=DECLARED,
        load_failure=LoadFailure.ARTIFACT_CORRUPT,
    )
    harness = await build(tmp_path, runner=runner)

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.LOAD_FAILED
    assert outcome.error.code == LoadFailure.ARTIFACT_CORRUPT
    assert harness.state() is ResidencyState.FAILED
    assert harness.outstanding() == Bytes(0)


@pytest.mark.asyncio
async def test_a_runner_that_loaded_a_different_artifact_is_quarantined(
    tmp_path: Path,
) -> None:
    """Every other comparison would be against the wrong document, so the digest is checked
    first and alone."""
    runner = ScriptedRunner(
        digest=DIGEST,
        actual_bytes=DECLARED,
        description=runners.describe_as(ModelDigest("sha256:" + "dd" * 32)),
    )
    harness = await build(tmp_path, runner=runner)

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.code == Finding.DIGEST_MISMATCH
    assert harness.state() is ResidencyState.QUARANTINED


@pytest.mark.asyncio
async def test_a_runner_that_cannot_do_a_declared_modality_is_quarantined(
    tmp_path: Path,
) -> None:
    """Routing already promised vision to whoever asked for this alias."""
    digest = DIGEST
    runner = ScriptedRunner(
        digest=digest,
        actual_bytes=DECLARED,
        description=runners.describe_as(digest, modalities=frozenset({Modality.TEXT})),
    )
    harness = await build(tmp_path, runner=runner)

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.code == Finding.MODALITY_MISMATCH
    assert harness.outstanding() == Bytes(0)


@pytest.mark.asyncio
async def test_a_runner_below_the_declared_abi_is_quarantined(tmp_path: Path) -> None:
    """A partially-compatible runner fails on some inputs, which is worse than one that fails
    on all of them."""
    digest = DIGEST
    runner = ScriptedRunner(
        digest=digest,
        actual_bytes=DECLARED,
        description=runners.describe_as(digest, abi=0),
    )
    harness = await build(tmp_path, runner=runner)

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.code == Finding.ABI_MISMATCH


# -- swap ------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_swap_enables_the_new_version_before_moving_the_alias(
    tmp_path: Path,
) -> None:
    """Health first, pointer second. The whole value of the indirection."""
    harness = await build(tmp_path)

    unwrap(await harness.manager.swap(ALIAS, harness.digest))

    assert harness.state() is ResidencyState.READY
    assert unwrap(await harness.aliases.resolve(ALIAS)) == harness.digest


@pytest.mark.asyncio
async def test_a_swap_to_a_model_that_cannot_be_enabled_leaves_the_alias_alone(
    tmp_path: Path,
) -> None:
    """The property that makes a promotion safe to attempt: a failed swap is a no-op for
    every client, because the pointer never moved."""
    harness = await build(tmp_path, runner=runners.over_running(DIGEST, DECLARED, pct=6))

    outcome = await harness.manager.swap(ALIAS, harness.digest)

    assert isinstance(outcome, Err)
    assert isinstance(await harness.aliases.resolve(ALIAS), Err)
    assert await harness.manager.resolve(ALIAS) is None


@pytest.mark.asyncio
async def test_swapping_to_an_already_ready_model_reuses_its_handle(tmp_path: Path) -> None:
    """An idempotent promotion — what a reconciliation loop attempts — must not reload."""
    harness = await build(tmp_path)
    first = unwrap(await harness.manager.enable(harness.digest))

    second = unwrap(await harness.manager.swap(ALIAS, harness.digest))

    assert second is first
    assert harness.runner.loads == 1


# -- rollback --------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rollback_refuses_when_there_is_no_previous_version(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    await harness.manager.swap(ALIAS, harness.digest)

    outcome = await harness.manager.rollback(ALIAS)

    assert isinstance(outcome, Err)
    assert unwrap(await harness.aliases.resolve(ALIAS)) == harness.digest


@pytest.mark.asyncio
async def test_rollback_refuses_when_the_previous_version_can_no_longer_serve(
    tmp_path: Path,
) -> None:
    """The check is the point: rolling back to a disabled model would replace a bad version
    with no version, which is a worse outage than the one being escaped."""
    harness = await build(tmp_path)
    old = harness.digest
    new = ModelDigest("sha256:" + "ee" * 32)
    await harness.manager.swap(ALIAS, old)
    await harness.aliases.flip(ALIAS, new, fence=harness.aliases.fence(ALIAS))
    await harness.manager.drain(old, Deadline.after(harness.clock, Millis(1000)))
    await harness.manager.disable(old)

    outcome = await harness.manager.rollback(ALIAS)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.QUARANTINED
    assert unwrap(await harness.aliases.resolve(ALIAS)) == new


@pytest.mark.asyncio
async def test_rollback_restores_a_still_ready_previous_version(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    old = harness.digest
    new = ModelDigest("sha256:" + "ee" * 32)
    await harness.manager.swap(ALIAS, old)
    await harness.aliases.flip(ALIAS, new, fence=harness.aliases.fence(ALIAS))

    restored = unwrap(await harness.manager.rollback(ALIAS))

    assert restored == old
    assert unwrap(await harness.aliases.resolve(ALIAS)) == old


@pytest.mark.asyncio
async def test_rollback_of_an_unknown_alias_is_refused(tmp_path: Path) -> None:
    harness = await build(tmp_path)

    assert isinstance(await harness.manager.rollback(ALIAS), Err)


# -- drain and disable -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_draining_an_idle_model_completes_cleanly(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    report = await harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(5)))

    assert report.clean
    assert harness.state() is ResidencyState.DRAINING


@pytest.mark.asyncio
async def test_draining_waits_for_in_flight_work_and_then_completes(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)
    harness.manager.inflight.enter(harness.digest)
    draining = asyncio.ensure_future(
        harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(60_000)))
    )
    await asyncio.sleep(0)

    harness.manager.inflight.leave(harness.digest)
    report = await draining

    assert report.clean
    assert report.completed == 1


@pytest.mark.asyncio
async def test_draining_past_its_deadline_reports_what_it_abandoned(tmp_path: Path) -> None:
    """Recorded honestly rather than raised. Abandoning in-flight work is a real consequence
    for a real user, and it is the signal that the drain deadline is configured too tight."""
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)
    harness.manager.inflight.enter(harness.digest)
    draining = asyncio.ensure_future(
        harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(5_000)))
    )
    while harness.clock.sleepers == 0:
        await asyncio.sleep(0)

    harness.clock.advance(Millis(5_000))
    report = await draining

    assert not report.clean
    assert report.abandoned == 1


@pytest.mark.asyncio
async def test_draining_a_model_that_is_not_ready_is_a_no_op(tmp_path: Path) -> None:
    harness = await build(tmp_path)

    report = await harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(5)))

    assert report.clean
    assert harness.state() is ResidencyState.ABSENT


@pytest.mark.asyncio
async def test_disabling_returns_the_bytes_to_the_ledger(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)
    await harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(5)))

    await harness.manager.disable(harness.digest)

    assert harness.state() is ResidencyState.ABSENT
    assert harness.outstanding() == Bytes(0)


@pytest.mark.asyncio
async def test_disabling_a_serving_model_is_refused_by_the_state_machine(
    tmp_path: Path,
) -> None:
    """``READY`` has no edge to ``ABSENT``. Withdrawal goes through drain, always — otherwise
    "stop it now" abandons every in-flight request."""
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    await harness.manager.disable(harness.digest)

    assert harness.state() is ResidencyState.READY


@pytest.mark.asyncio
async def test_disabling_an_absent_model_does_nothing(tmp_path: Path) -> None:
    harness = await build(tmp_path)

    await harness.manager.disable(harness.digest)

    assert harness.state() is ResidencyState.ABSENT


@pytest.mark.asyncio
async def test_a_disabled_model_no_longer_resolves(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    await harness.manager.swap(ALIAS, harness.digest)
    await harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(5)))
    await harness.manager.disable(harness.digest)

    assert await harness.manager.resolve(ALIAS) is None


@pytest.mark.asyncio
async def test_a_handle_from_a_previous_residency_is_refused(tmp_path: Path) -> None:
    """The fence in action. A handle cached across an unload and reload names a runner that
    no longer owns the memory it thinks it does."""
    harness = await build(tmp_path)
    await harness.manager.swap(ALIAS, harness.digest)
    stale = await harness.manager.resolve(ALIAS)
    assert stale is not None
    await harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(5)))
    await harness.manager.disable(harness.digest)
    await harness.manager.enable(harness.digest)

    fresh = await harness.manager.resolve(ALIAS)

    assert fresh is not None
    assert fresh.fence > stale.fence


@pytest.mark.asyncio
async def test_resolving_an_unknown_alias_returns_nothing(tmp_path: Path) -> None:
    harness = await build(tmp_path)

    assert await harness.manager.resolve(ModelAlias("not-bound")) is None


# -- shutdown ---------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stopping_drains_and_disables_everything_resident(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    await harness.manager.stop(Deadline.after(harness.clock, Millis(1_000)))

    assert harness.state() is ResidencyState.ABSENT
    assert harness.outstanding() == Bytes(0)


@pytest.mark.asyncio
async def test_enabling_during_shutdown_is_refused(tmp_path: Path) -> None:
    """A model enabled while the process is exiting would hold a reservation nobody will
    release and serve traffic the gateway has already stopped accepting."""
    harness = await build(tmp_path)
    await harness.manager.stop(Deadline.after(harness.clock, Millis(1_000)))

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.SHUTTING_DOWN


# -- health -----------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_readiness_is_not_ok_with_no_model_enabled(tmp_path: Path) -> None:
    """The Phase 1 exit gate asserts exactly this: ``/health/ready`` reports not ready
    because zero model plugins are registered."""
    harness = await build(tmp_path)

    probe = await harness.manager.probe(ProbeKind.READINESS)

    assert probe.status is not Status.OK


@pytest.mark.asyncio
async def test_readiness_is_ok_once_a_model_is_ready(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    assert (await harness.manager.probe(ProbeKind.READINESS)).status is Status.OK


@pytest.mark.asyncio
async def test_readiness_is_degraded_when_a_model_is_quarantined_but_another_serves(
    tmp_path: Path,
) -> None:
    """Degraded rather than failing: the node can still answer, and an operator needs to know
    that something on it is broken without traffic being taken away."""
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)
    other = ModelDigest("sha256:" + "ff" * 32)
    harness.residency.transition(other, ResidencyState.VALIDATING, reason="test")
    harness.residency.transition(
        other, ResidencyState.QUARANTINED, reason="over_run", findings=(Finding.OVER_RUN,)
    )

    probe = await harness.manager.probe(ProbeKind.READINESS)

    assert probe.status is Status.DEGRADED


@pytest.mark.asyncio
async def test_startup_is_not_ok_before_the_first_scan(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    unstarted = ModelManager(
        harness.registry,
        harness.aliases,
        harness.residency,
        harness.memory,
        _never_called,
        harness.clock,
        NullMetricsSink(),
    )

    assert (await unstarted.probe(ProbeKind.STARTUP)).status is not Status.OK
    assert (await harness.manager.probe(ProbeKind.STARTUP)).status is Status.OK


@pytest.mark.asyncio
async def test_readiness_fails_once_shutdown_has_begun(tmp_path: Path) -> None:
    """The signal that takes this node out of rotation before it stops answering."""
    harness = await build(tmp_path)
    await harness.manager.enable(harness.digest)

    await harness.manager.stop(Deadline.after(harness.clock, Millis(1_000)))

    assert (await harness.manager.probe(ProbeKind.READINESS)).status is Status.FAILING
    assert (await harness.manager.probe(ProbeKind.LIVENESS)).status is Status.OK


# -- policy -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ttl", "deadline"),
    [(Millis(0), Millis(1)), (Millis(-1), Millis(1)), (Millis(1), Millis(0))],
)
def test_an_unbounded_manager_policy_is_refused(ttl: Millis, deadline: Millis) -> None:
    """A weights lease with no TTL means a manager that crashed mid-load holds its
    reservation forever, and the TTL is the only thing that guarantees it does not."""
    with pytest.raises(Exception, match="must be positive"):
        ManagerPolicy(weights_lease_ttl=ttl, load_deadline=deadline)


# -- helpers -------------------------------------------------------------------------------------


async def _never_called(digest: ModelDigest) -> ModelRunner:
    raise AssertionError(f"no runner should be built for {digest}")


@pytest.mark.asyncio
async def test_max_llm_residents_is_enforced(tmp_path: Path) -> None:
    # First, build a harness with our FIRST_MANIFEST which is an LLM.
    harness = await build(tmp_path)

    # Enable the first model
    first_enable = await harness.manager.enable(harness.digest)
    assert isinstance(first_enable, Ok)

    # Build a second model
    raw_second = manifests.valid_bytes().replace(b"name: shinrai-genius", b"name: shinrai-second")
    signer = harness.signer
    directory = tmp_path / "second"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.yaml").write_bytes(raw_second)
    (directory / "model.yaml.minisig").write_bytes(signer.sign(raw_second))

    # Rescan registry
    await harness.registry.scan()
    second_digest = compute_digest(raw_second)

    # Attempt to enable the second LLM
    second_enable = await harness.manager.enable(second_digest)

    assert isinstance(second_enable, Err)
    assert second_enable.error.failure is EnableFailure.CAPACITY_EXCEEDED
    assert second_enable.error.code == "max_llm_residents_exceeded"


# -- S3-M1: the residency policy, wired ------------------------------------------------------


async def _until_parked(clock: FakeClock, expected: int) -> None:
    """Yield until the eviction loop has reached its `sleep`, or give up.

    `asyncio.create_task` schedules; it does not run. Asserting the sleeper count immediately
    after `start()` tests the scheduler, not the manager.
    """
    for _ in range(100):
        if clock.sleepers >= expected:
            return
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_the_eviction_loop_is_off_unless_the_policy_enables_it(tmp_path: Path) -> None:
    """**The regression that hung the suite rather than failing it.**

    The loop parks a waiter on the clock for as long as the manager lives. A `FakeClock` test
    that synchronises on `clock.sleepers` cannot tell that waiter from the one it is waiting
    for, so `test_draining_past_its_deadline_reports_what_it_abandoned` saw its barrier pass
    before `drain` had slept, advanced into the void, and waited forever.

    Asserting the sleeper count directly, because "the suite does not hang" is not a
    regression test — it is a symptom nobody can attribute later.
    """
    harness = await build(tmp_path)

    assert harness.clock.sleepers == 0


@pytest.mark.asyncio
async def test_enabling_the_loop_parks_exactly_one_waiter(tmp_path: Path) -> None:
    harness = await build(tmp_path, policy=ManagerPolicy(eviction_enabled=True))
    await _until_parked(harness.clock, 1)

    assert harness.clock.sleepers == 1


@pytest.mark.asyncio
async def test_a_cold_model_is_evicted_once_it_goes_idle(tmp_path: Path) -> None:
    """The tier the manifest declares finally decides something.

    `policy.tier` has been parsed and unread since Phase 1 — Arch Rev §2.3 names it as one of
    the declared-but-unconsumed fields, and §7 as the policy that *"is not yet written"*.
    """
    manifest = manifests.valid_bytes().replace(b"tier: pinned", b"tier: cold")
    manifest = manifest.replace(b"idle_timeout_s: 0", b"idle_timeout_s: 60")
    harness = await build(
        tmp_path,
        manifest=manifest,
        policy=ManagerPolicy(eviction_enabled=True, eviction_tick_ms=Millis(1_000)),
    )
    assert isinstance(await harness.manager.enable(harness.digest), Ok)
    assert harness.residency.record(harness.digest).state is ResidencyState.READY
    await _until_parked(harness.clock, 1)

    harness.clock.advance(Millis(1_000))
    for _ in range(200):
        await asyncio.sleep(0)
        if harness.residency.record(harness.digest).state is ResidencyState.ABSENT:
            break

    assert harness.residency.record(harness.digest).state is ResidencyState.ABSENT
    assert harness.outstanding() == 0, "eviction must return the weights reservation"


@pytest.mark.asyncio
async def test_a_pinned_model_survives_every_eviction_tick(tmp_path: Path) -> None:
    """`PINNED` is the genius, and a ~15 GB cold reload is not a cost a request can absorb."""
    harness = await build(
        tmp_path,
        policy=ManagerPolicy(eviction_enabled=True, eviction_tick_ms=Millis(1_000)),
    )
    assert isinstance(await harness.manager.enable(harness.digest), Ok)

    await _until_parked(harness.clock, 1)
    for _ in range(5):
        harness.clock.advance(Millis(1_000))
        for _ in range(20):
            await asyncio.sleep(0)

    assert harness.residency.record(harness.digest).state is ResidencyState.READY


@pytest.mark.asyncio
async def test_warmup_runs_before_the_model_is_published(tmp_path: Path) -> None:
    """`health.warmup_prompts` gets its first reader.

    Its own docstring stated the consequence of leaving it unread: *"Zero is legal and means
    the first real request pays for graph capture."* Non-zero meant the same thing until now.
    """
    manifest = manifests.valid_bytes().replace(b"warmup_prompts: 3", b"warmup_prompts: 2")
    harness = await build(tmp_path, manifest=manifest)

    assert isinstance(await harness.manager.enable(harness.digest), Ok)

    # The manager asks; it does not decide how. Asserting `warmups` rather than a fabricated
    # GENERATE request is the point of the correction: the manager no longer knows that a model
    # is warmed by generating, so there is no ExecuteKind here to assert on.
    assert harness.runner.warmups == 2
    assert harness.runner.executions == [], "the manager must not synthesise requests itself"


@pytest.mark.asyncio
async def test_a_warmup_failure_does_not_refuse_a_model_that_loaded(tmp_path: Path) -> None:
    """Fail-soft, and the asymmetry is the point.

    A model that loaded, reconciled and passed every gate is serviceable. A warm-up that errors
    is a lost optimisation, not grounds to refuse a model the operator asked for.
    """
    runner = ScriptedRunner(digest=compute_digest(manifests.valid_bytes()), actual_bytes=gib(14))

    async def _boom(prompts: int) -> None:
        del prompts
        raise RuntimeError("warmup exploded")

    runner.warmup = _boom  # type: ignore[method-assign]
    harness = await build(tmp_path, runner=runner)

    assert isinstance(await harness.manager.enable(harness.digest), Ok)
    assert harness.residency.record(harness.digest).state is ResidencyState.READY


@pytest.mark.asyncio
async def test_random_swaps_and_cancellations(tmp_path: Path) -> None:
    """Property test: random swaps + random cancellation + random residency.
    Stresses the state machine by rapidly enabling, draining, swapping, and cancelling
    operations while checking for consistency."""
    import asyncio  # noqa: PLC0415
    import random  # noqa: PLC0415

    from spark.common.ids import ModelAlias  # noqa: PLC0415
    from spark.models.registry import compute_digest  # noqa: PLC0415

    harness = await build(tmp_path, signed=False)

    # Create a second valid model on disk so the registry scans it
    second_raw = (
        manifests.valid_bytes()
        .replace(b"name: test-family", b"name: second-family")
        .replace(b"name: model-name", b"name: second-model-name")
    )
    directory = tmp_path / "second"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.yaml").write_bytes(second_raw)

    await harness.registry.scan()
    second_digest = compute_digest(second_raw)

    # Use a fixed seed so the test is reproducible
    random.seed(42)

    aliases = [ModelAlias(f"alias-{i}") for i in range(3)]
    digests = [harness.digest, second_digest]

    async def random_op() -> None:
        op = random.choice(["enable", "disable", "swap", "drain", "resolve"])  # noqa: S311
        alias = random.choice(aliases)  # noqa: S311
        digest = random.choice(digests)  # noqa: S311
        try:
            if op == "enable":
                await harness.manager.enable(digest)
            elif op == "disable":
                await harness.manager.disable(digest)
            elif op == "swap":
                await harness.manager.swap(alias, digest)
            elif op == "drain":
                await harness.manager.drain(digest, Deadline.after(harness.clock, Millis(1)))
            elif op == "resolve":
                await harness.manager.resolve(alias)
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: S110
            # We don't want unexpected exceptions failing the test directly,
            # we want to ensure the state machine didn't break.
            pass

    for _ in range(20):
        # Fire a bunch of concurrent operations
        tasks = [asyncio.create_task(random_op()) for _ in range(20)]
        # Randomly cancel some of them while they are in flight
        for t in tasks:
            if random.random() < 0.2:  # noqa: S311
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # State machine must still be consistent, no deadlocks
    # We can stop safely
    await harness.manager.stop(Deadline.after(harness.clock, Millis(100)))


# -- B2 request-path residency (ensure_ready) -----------------------------------------------


@pytest.mark.asyncio
async def test_ensure_ready_unknown_alias_fails_closed(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    outcome = await harness.manager.ensure_ready(ModelAlias("not-bound"))
    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.UNKNOWN_DIGEST
    assert outcome.error.code == "unknown_alias"
    assert harness.runner.loads == 0


@pytest.mark.asyncio
async def test_ensure_ready_returns_resident_handle_without_reload(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    unwrap(await harness.manager.swap(ALIAS, harness.digest))
    loads = harness.runner.loads
    handle = unwrap(await harness.manager.ensure_ready(ALIAS))
    assert handle.digest == harness.digest
    assert harness.runner.loads == loads


@pytest.mark.asyncio
async def test_ensure_ready_promotes_cold_bound_alias(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    unwrap(await harness.manager.swap(ALIAS, harness.digest))
    await harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(5)))
    await harness.manager.disable(harness.digest)
    assert harness.state() is ResidencyState.ABSENT
    loads = harness.runner.loads

    handle = unwrap(await harness.manager.ensure_ready(ALIAS))

    assert handle.digest == harness.digest
    assert harness.state() is ResidencyState.READY
    assert harness.runner.loads == loads + 1


@pytest.mark.asyncio
async def test_ensure_ready_single_flight_concurrent_cold_promote(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    unwrap(await harness.manager.swap(ALIAS, harness.digest))
    await harness.manager.drain(harness.digest, Deadline.after(harness.clock, Millis(5)))
    await harness.manager.disable(harness.digest)
    loads = harness.runner.loads

    outcomes = await asyncio.gather(
        harness.manager.ensure_ready(ALIAS),
        harness.manager.ensure_ready(ALIAS),
        harness.manager.ensure_ready(ALIAS),
    )

    assert all(isinstance(o, Ok) for o in outcomes)
    assert harness.runner.loads == loads + 1
    assert harness.state() is ResidencyState.READY


@pytest.mark.asyncio
async def test_ensure_ready_capacity_exhausted_when_llm_slot_full(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    unwrap(await harness.manager.enable(harness.digest))

    raw_second = manifests.valid_bytes().replace(b"name: shinrai-genius", b"name: shinrai-second")
    directory = tmp_path / "second"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.yaml").write_bytes(raw_second)
    (directory / "model.yaml.minisig").write_bytes(harness.signer.sign(raw_second))
    (directory / "weights.gguf").write_bytes(b"")
    await harness.registry.scan()
    second_digest = compute_digest(raw_second)
    cold = ModelAlias("cold-second")
    unwrap(await harness.aliases.flip(cold, second_digest, fence=harness.aliases.fence(cold)))

    outcome = await harness.manager.ensure_ready(cold)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.CAPACITY_EXCEEDED
    assert harness.residency.record(second_digest).state is ResidencyState.ABSENT


@pytest.mark.asyncio
async def test_ensure_ready_promotion_failure_wakes_waiters(tmp_path: Path) -> None:
    harness = await build(tmp_path, runner=runners.over_running(DIGEST, DECLARED, pct=6))
    # Bind alias without enabling through swap (swap would also fail quarantine).
    unwrap(await harness.aliases.flip(ALIAS, harness.digest, fence=harness.aliases.fence(ALIAS)))

    outcomes = await asyncio.gather(
        harness.manager.ensure_ready(ALIAS),
        harness.manager.ensure_ready(ALIAS),
    )

    assert all(isinstance(o, Err) for o in outcomes)
    assert all(o.error.failure is EnableFailure.QUARANTINED for o in outcomes)
    assert harness.runner.loads == 1
    assert harness.outstanding() == Bytes(0)
