"""The engine process composition root.

Phase 2 M2 wires the transport, the authority and a runner. **The device and the CUDA
budget are M3**; until then this boots against whatever authority and runner it is handed,
which is what lets the fake engine in ``tests/fixtures/engine.py`` reuse the entire real
dispatch path rather than reimplementing it.

The device leaf is behind its own Protocol, and it **fails closed**: a probe that cannot
measure raises, the process exits, and the supervisor reports a spawn failure. The one thing
this file must never do is start against an invented device.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from typing import Final

from spark.common.clock import Clock, SystemClock
from spark.common.errors import ConfigurationError
from spark.common.units import Bytes, Millis
from spark.interfaces.engine import DeviceReport
from spark.interfaces.memory import MemoryBudgetManager
from spark.interfaces.runner import (
    ABI_VERSION,
    LoadProfile,
    ModelRunner,
    RunnerDescription,
)
from spark.memory.cost import BatchWorkingSetCostModel
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.observability.logging import get_logger
from spark_engine.embedding import EmbeddingProfile, EmbeddingRunner
from spark_engine.embedding_transport import SubprocessEmbeddingTransport
from spark_engine.ipc.server import (
    FrameHandler,
    RunnerFactory,
    run_until_cancelled,
    serve,
)
from spark_engine.ocr import OcrProfile, OcrRunner
from spark_engine.ocr_transport import SubprocessOcrTransport
from spark_engine.openai_compat import OpenAICompatRunner, RunnerProfile
from spark_engine.rerank import RerankProfile, RerankRunner
from spark_engine.rerank_transport import SubprocessRerankTransport
from spark_engine.transport import SubprocessTransport

COMPONENT: Final = "spark_engine.bootstrap"
"""The engine's logs carry the same redaction allow-list as the control plane's, which is why
``spark.observability`` is one of the five subpackages the engine's import contract permits."""

ADDRESS_ENV: Final = "SPARK_ENGINE_ADDRESS"

DEVICE_OVERRIDE_ENV: Final = "SPARK_ENGINE_DEVICE"
"""A JSON ``DeviceReport``, for hosts with no GPU.

Deliberately awkward. The point is that running without a device is a decision visible in the
environment rather than a fallback hidden in an exception handler."""

RESERVE_BYTES_ENV: Final = "SPARK_ENGINE_RESERVE_BYTES"
KV_POOL_BYTES_ENV: Final = "SPARK_ENGINE_KV_POOL_BYTES"
"""Stated pool sizes, in bytes, overriding the derived fractions below.

**These exist because the fractions violate the budget doctrine and the fractions are the
fallback, not the intent.** ``config/base.toml`` states it plainly: *"Every number is stated
rather than derived — a budget computed from a 'total memory' probe changes when the host
does, without review."* The engine, however, is the budget **authority** (feasibility review
B1) and had no way to be told anything: it multiplied whatever the probe measured by the
constants below, so moving the same image to a larger card silently redistributed gigabytes
with nobody reviewing it.

Observed on the H200 2026-07-30: the fractions turned a 150.1 GB measurement into
``reserve=8.1 GB`` / ``kv_pool=80.5 GB``, while the operator-facing override block in
``config/base.toml`` documented 6 GB / 90 GB for the same machine. Two plausible budgets, and
the one that governed was the one nobody had written down.

Set both, or neither. Setting one alone is refused rather than silently mixed."""

_RESERVE_FRACTION: Final = 0.054
"""6 GB of a 112 GB device — the DGX Spark's reviewed margin, expressed as a ratio so it at
least scales rather than under-reserving outright on a bigger card. A fallback for when the
stated value is absent, not a substitute for stating it."""

_KV_FRACTION: Final = 0.536
"""60 GB of a 112 GB device. Provisional — M5b adopts the engine's real pre-allocated figure
once the KV coefficients are measured, and this only has to be sane until then."""


def _stated_pools(total: int) -> tuple[Bytes, Bytes, str]:
    """Resolve ``(reserve, kv_pool, source)``, preferring stated bytes over derived fractions.

    Fails closed on anything incoherent. A budget is the one input where a plausible-looking
    wrong number is worse than a refusal: it is handed out to callers as though it had been
    reviewed, and the first symptom is an out-of-memory kill under load.
    """
    reserve_raw = os.environ.get(RESERVE_BYTES_ENV)
    kv_raw = os.environ.get(KV_POOL_BYTES_ENV)

    if reserve_raw is None and kv_raw is None:
        return (
            Bytes(int(total * _RESERVE_FRACTION)),
            Bytes(int(total * _KV_FRACTION)),
            "derived_fractions",
        )
    if reserve_raw is None or kv_raw is None:
        missing = RESERVE_BYTES_ENV if reserve_raw is None else KV_POOL_BYTES_ENV
        raise RuntimeError(
            f"{missing} is unset while the other pool was stated explicitly. Set both or "
            "neither — mixing a stated pool with a derived one produces a split nobody chose."
        )

    try:
        reserve, kv_pool = int(reserve_raw), int(kv_raw)
    except ValueError as exc:
        raise RuntimeError(
            f"{RESERVE_BYTES_ENV}/{KV_POOL_BYTES_ENV} must be integer byte counts, "
            f"got {reserve_raw!r}/{kv_raw!r}"
        ) from exc

    if reserve <= 0 or kv_pool <= 0:
        raise RuntimeError(
            f"pool sizes must be positive: reserve={reserve}, kv_pool={kv_pool}. Zero is not "
            "'no limit' — it is a pool that can never be used."
        )
    if reserve + kv_pool > total:
        raise RuntimeError(
            f"stated pools exceed the measured device: reserve={reserve} + kv_pool={kv_pool} "
            f"> allocatable={total}. The device cannot honour this budget."
        )
    return Bytes(reserve), Bytes(kv_pool), "stated_env"


def address_from_env() -> str | tuple[str, int]:
    """Read the address the supervisor assigned.

    No default. An engine that picks its own address when the environment is unset would bind
    somewhere the supervisor is not looking, and present as a connect timeout rather than as
    the configuration error it is.
    """
    raw = os.environ.get(ADDRESS_ENV)
    if not raw:
        raise RuntimeError(f"{ADDRESS_ENV} is not set; the supervisor assigns it")
    if ":" in raw and not raw.startswith("/") and "\\" not in raw:
        host, _, port = raw.rpartition(":")
        return (host, int(port))
    return raw


async def boot(
    *,
    budget: MemoryBudgetManager,
    device: DeviceReport,
    clock: Clock | None = None,
    runner: ModelRunner | None = None,
    runner_factory: RunnerFactory | None = None,
    device_probe: Callable[[], DeviceReport] | None = None,
    address: str | tuple[str, int] | None = None,
) -> None:
    """Bind and serve until cancelled.

    ``runner`` and ``runner_factory`` are alternatives: an already-built runner for tests and
    the fake engine, or a factory for production, where nothing can be built until a ``LOAD``
    frame names a model.

    ``device_probe`` optionally re-reads NVML on each SNAPSHOT so used/free HBM stay current;
    when omitted, SNAPSHOT may still publish handshake-cached used/free if the report has them.
    """
    handler = FrameHandler(
        budget,
        clock if clock is not None else SystemClock(),
        device=device,
        device_probe=device_probe,
        runner=runner,
        runner_factory=runner_factory,
    )
    server = await serve(address if address is not None else address_from_env(), handler)
    await run_until_cancelled(server)


async def main() -> None:
    """The real entrypoint. Measures the device, then serves.

    **Nothing here invents a device.** ``NvmlDeviceProbe`` raises when it cannot measure, and
    that exception is allowed to reach the top and kill the process. The supervisor sees the
    child exit and reports ``SPAWN_FAILED``, which is the honest outcome: a runtime that
    cannot measure its GPU has no business admitting work against one.

    A host with no GPU that nonetheless wants to run the engine sets ``SPARK_ENGINE_DEVICE``
    to a JSON device report and gets :class:`StaticDeviceProbe`. That is deliberately awkward
    and deliberately explicit — the fabrication is a decision someone made, visible in the
    environment, rather than a silent fallback inside an exception handler.
    """
    import json  # noqa: PLC0415 — one call, on the boot path

    from spark.common.clock import SystemClock  # noqa: PLC0415
    from spark.interfaces.engine import DeviceReport  # noqa: PLC0415
    from spark.memory.budget import BudgetPolicy  # noqa: PLC0415
    from spark.observability.metrics import NullMetricsSink  # noqa: PLC0415
    from spark_engine.device import DeviceProbe, NvmlDeviceProbe, StaticDeviceProbe  # noqa: PLC0415
    from spark_engine.memory import CudaBudgetManager  # noqa: PLC0415

    clock = SystemClock()

    probe: DeviceProbe
    override = os.environ.get(DEVICE_OVERRIDE_ENV)
    probe = (
        StaticDeviceProbe(DeviceReport.from_payload(json.loads(override)))
        if override
        else NvmlDeviceProbe()
    )
    device = probe.probe()

    # `total_device_bytes` is the *measured* device, never a configured constant — the
    # supervisor re-checks it against the API's `total_device_bytes` at the handshake and
    # refuses the boot if the two disagree beyond tolerance. The POOLS are a policy decision
    # and so prefer stated bytes, falling back to the provisional fractions.
    total = int(device.allocatable_bytes)
    reserve_bytes, kv_pool_bytes, pool_source = _stated_pools(total)
    policy = BudgetPolicy(
        total_device_bytes=device.allocatable_bytes,
        reserve_bytes=reserve_bytes,
        kv_pool_bytes=kv_pool_bytes,
        lease_ttl=Millis(60_000),
        max_leases=4096,
        overrun_tolerance_pct=5.0,
        max_tenant_share_pct=60.0,
    )
    # Logged before the budget starts handing anything out, and it names its SOURCE. "Which of
    # the two documented budgets is this process actually using" was unanswerable from the
    # outside, and the answer turned out to be the undocumented one.
    get_logger(COMPONENT).info(
        "engine_budget_resolved",
        component=COMPONENT,
        pool_source=pool_source,
        allocatable_bytes=total,
        reserve_bytes=int(reserve_bytes),
        kv_pool_bytes=int(kv_pool_bytes),
        unpooled_bytes=total - int(reserve_bytes) - int(kv_pool_bytes),
    )
    budget = CudaBudgetManager(policy, clock, NullMetricsSink())
    await budget.start()

    # No runner is bound YET, and none can be: the engine serves `RESERVE` before any model is
    # named, because the manager reserves weight bytes first and asks for a load second. Until
    # a LOAD arrives, runner frames are refused with `no_runner_resident`, which is the honest
    # answer. The factory below is what turns that first LOAD into a real engine.
    await boot(
        budget=budget,
        device=device,
        clock=clock,
        runner_factory=_build_runner(clock),
        # Live NVML on SNAPSHOT — control plane never imports pynvml; it only sees wire fields.
        device_probe=probe.probe,
    )


def _build_runner(clock: Clock) -> RunnerFactory:
    """The production runner factory: a real engine behind the OpenAI-compatible ABI.

    Everything the runner reports about itself comes from the ``LoadProfile`` the control plane
    sent, never from anything decided here. That is the whole point of the manifest projection
    those fields carry: the engine allocates, the manifest describes, and reconciliation on the
    other side compares the two. A default invented at this point would be compared against the
    manifest by a reconciler that had no way to know it was a guess.
    """

    def factory(profile: LoadProfile) -> ModelRunner:
        if not profile.runner_kind:
            raise ConfigurationError(
                "LOAD carried no runner_kind: the control plane is older than this engine, and "
                "a runner that guessed its own family would be reconciled against the manifest "
                "as though it had been told"
            )
        if profile.kv_bytes_per_token <= 0:
            raise ConfigurationError(
                "LOAD carried no KV coefficients: pricing with a default would give the runner "
                "arithmetic that differs from the arithmetic admission reserved against"
            )

        build = _RUNNER_BUILDERS.get(profile.runner_kind)
        if build is None:
            # Fails closed. A runner kind this engine cannot build must be refused, not served
            # by whichever implementation happened to be the default — dispatching an embedding
            # model through a completion runner is the failure the dispatch registry removed
            # from the scheduler, and it must not reappear here.
            raise ConfigurationError(
                f"no runner is registered for runner_kind={profile.runner_kind!r}"
            )
        runner: ModelRunner = build(profile, clock)
        return runner

    return factory


def _build_completion_runner(profile: LoadProfile, clock: Clock) -> ModelRunner:
    """An OpenAI-compatible completion endpoint. The Phase 2 runner, unchanged."""
    return OpenAICompatRunner(
        RunnerProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=profile.digest,
                runner_kind=profile.runner_kind,
                modalities=frozenset(profile.modalities),
                max_context_tokens=profile.max_context_tokens,
                # This runner streams and observes cancellation — both are conformance
                # checks it passes, not aspirations.
                supports_streaming=True,
                supports_cancellation=True,
            ),
            kv_spec=KVTerms(
                kv_bytes_per_token=profile.kv_bytes_per_token,
                kv_seq_const_bytes=profile.kv_seq_const_bytes,
            ),
            kv_capacity=profile.kv_pool_bytes,
        ),
        SubprocessTransport(),
        clock,
        TwoTermKVCostModel(),
    )


def _build_embedding_runner(profile: LoadProfile, clock: Clock) -> ModelRunner:
    """An OpenAI-compatible embeddings endpoint — S3-M7.

    Priced with :class:`BatchWorkingSetCostModel` because its working set is per request, not
    per sequence. That is the *only* difference in how this runner is constructed, and it comes
    from the manifest by registry lookup rather than from anything decided here.
    """
    del clock  # embedding is not streamed, so nothing here measures a step
    return EmbeddingRunner(
        EmbeddingProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=profile.digest,
                runner_kind=profile.runner_kind,
                modalities=frozenset(profile.modalities),
                max_context_tokens=profile.max_context_tokens,
                # It does not stream — an embedding has nothing incremental to send — and it
                # observes cancellation before the forward pass.
                supports_streaming=False,
                supports_cancellation=True,
            ),
            kv_spec=KVTerms(
                kv_bytes_per_token=profile.kv_bytes_per_token,
                kv_seq_const_bytes=profile.kv_seq_const_bytes,
            ),
            kv_capacity=profile.kv_pool_bytes,
        ),
        SubprocessEmbeddingTransport(),
        BatchWorkingSetCostModel(),
    )


def _build_rerank_runner(profile: LoadProfile, clock: Clock) -> ModelRunner:
    """A Jina/Cohere-compatible reranking endpoint — S3-M8.

    Peer of :func:`_build_embedding_runner`: same cost model (working set is per request), same
    construction shape, different transport and ABI method. The only thing that selects this
    builder is ``runner_kind`` on the LOAD frame.
    """
    del clock
    return RerankRunner(
        RerankProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=profile.digest,
                runner_kind=profile.runner_kind,
                modalities=frozenset(profile.modalities),
                max_context_tokens=profile.max_context_tokens,
                supports_streaming=False,
                supports_cancellation=True,
            ),
            kv_spec=KVTerms(
                kv_bytes_per_token=profile.kv_bytes_per_token,
                kv_seq_const_bytes=profile.kv_seq_const_bytes,
            ),
            kv_capacity=profile.kv_pool_bytes,
        ),
        SubprocessRerankTransport(),
        BatchWorkingSetCostModel(),
    )


def _build_ocr_runner(profile: LoadProfile, clock: Clock) -> ModelRunner:
    """An OCR-shaped text extraction endpoint — S3-M12.

    Peer of the embedding and rerank builders: same cost model, same construction shape,
    different transport. Text returns through ``execute`` → ``Chunk``, so the ABI does not
    move. The only thing that selects this builder is ``runner_kind`` on the LOAD frame.
    """
    return OcrRunner(
        OcrProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=profile.digest,
                runner_kind=profile.runner_kind,
                modalities=frozenset(profile.modalities),
                max_context_tokens=profile.max_context_tokens,
                supports_streaming=False,
                supports_cancellation=True,
            ),
            kv_spec=KVTerms(
                kv_bytes_per_token=profile.kv_bytes_per_token,
                kv_seq_const_bytes=profile.kv_seq_const_bytes,
            ),
            kv_capacity=profile.kv_pool_bytes,
        ),
        SubprocessOcrTransport(),
        BatchWorkingSetCostModel(),
        # OCR returns text through ``execute``, so it owes ``Chunk``'s completion contract —
        # including a terminal ``DEADLINE``, which needs a clock to detect.
        clock,
    )


_RUNNER_BUILDERS: Final[dict[str, Callable[[LoadProfile, Clock], ModelRunner]]] = {
    "llamacpp": _build_completion_runner,
    "vllm": _build_completion_runner,
    "embeddings": _build_embedding_runner,
    "rerank": _build_rerank_runner,
    "ocr": _build_ocr_runner,
}
"""Which implementation serves which declared runner kind.

A table, resolved by lookup — the same mechanism as the cost-model and dispatch registries, and
the reason a future kind is a dict entry rather than an edit to `factory`. `runner_kind` is the
manifest field whose stated purpose is naming *"the runner families the ABI is known to be
satisfiable by"*, so keying on it here is that field's intended use and not a branch on a model.

**Keyed by string, not by `RunnerKind`.** The engine may not import `spark.models` — the
import-linter contract *"the engine depends on the contract, not on the control plane"* forbids
it, and it caught the first version of this table. `LoadProfile.runner_kind` crosses the process
boundary as a `str` for exactly that reason: the wire contract carries the value, not the enum.
"""


if __name__ == "__main__":
    asyncio.run(main())
