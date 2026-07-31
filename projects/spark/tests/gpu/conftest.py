"""Fixtures for the engine-side tier.

The runner and budget here are the ones the engine process actually serves, built the way its
composition root builds them — from a profile, with an injected clock and cost model.
Constructing them ad hoc in each test is how the earlier versions came to be exercised only by
tests shaped around whatever they happened to do.
"""

from __future__ import annotations

from typing import Final

import pytest
from spark_engine.memory import CudaBudgetManager
from spark_engine.runner import EnginePolicy, EngineProfile, EngineRunner

from spark.common.clock import Clock, SystemClock
from spark.common.units import Bytes, Millis, Tokens
from spark.interfaces.runner import ABI_VERSION, Modality, RunnerDescription
from spark.memory.budget import BudgetPolicy
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.observability.metrics import NullMetricsSink

ENGINE_DIGEST: Final = "sha256:" + "e" * 64
"""A well-formed digest.

``"mock-digest"`` is not one, and the runner that used it could never have refused a foreign
digest — the comparison was between two things neither of which was an identity.
"""

WEIGHT_BYTES: Final = Bytes(4 * 1024**3)

ENGINE_DESCRIPTION: Final = RunnerDescription(
    abi_version=ABI_VERSION,
    digest=ENGINE_DIGEST,  # type: ignore[arg-type]  # a digest-shaped literal
    runner_kind="engine",
    # Non-empty. An empty modality set makes capability matching refuse every request, which
    # presents as "no route" rather than as the misconfiguration it is.
    modalities=frozenset({Modality.TEXT}),
    max_context_tokens=Tokens(8192),
    supports_streaming=True,
    supports_cancellation=True,
)


def engine_policy() -> BudgetPolicy:
    return BudgetPolicy(
        total_device_bytes=Bytes(16 * 1024**3),
        reserve_bytes=Bytes(2 * 1024**3),
        kv_pool_bytes=Bytes(10 * 1024**3),
        lease_ttl=Millis(60_000),
        max_leases=100,
        overrun_tolerance_pct=5.0,
        max_tenant_share_pct=60.0,
    )


def engine_profile() -> EngineProfile:
    return EngineProfile(
        description=ENGINE_DESCRIPTION,
        weight_bytes=WEIGHT_BYTES,
        kv_spec=KVTerms.anchor(),
        kv_capacity=Bytes(8 * 1024**3),
    )


def build_engine_runner(clock: Clock | None = None, *, response_tokens: int = 8) -> EngineRunner:
    the_clock = clock if clock is not None else SystemClock()
    return EngineRunner(
        engine_profile(),
        the_clock,
        TwoTermKVCostModel(),
        EnginePolicy(tokens_per_chunk=Tokens(1), response_tokens=Tokens(response_tokens)),
    )


@pytest.fixture
def budget() -> CudaBudgetManager:
    return CudaBudgetManager(engine_policy(), SystemClock(), NullMetricsSink())


@pytest.fixture
def runner() -> EngineRunner:
    return build_engine_runner()
