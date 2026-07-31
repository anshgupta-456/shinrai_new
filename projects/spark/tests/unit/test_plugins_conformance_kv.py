"""Tests for the new M1 KV/bandwidth conformance checks in isolation.

These tests prove that the two new checks (`cancellation_frees_kv_within_the_bound` and
`stats_report_bandwidth`) pass on the conforming `NullRunner`, and fail correctly when
a runner violates the contract.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import override

import pytest

from spark.common.clock import SystemClock
from spark.common.ids import ModelDigest, SessionId
from spark.common.units import Bytes, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    Modality,
    ReleaseReceipt,
    RunnerDescription,
    RunnerStats,
)
from spark.interfaces.runner import ModelRunner as _ModelRunner
from spark.memory.kv_cost import TwoTermKVCostModel
from spark.plugins.adapters.null import NullProfile, NullRunner
from spark.plugins.conformance import (
    ConformanceViolationError,
    Subject,
    _cancellation_frees_kv_within_the_bound,
    _stats_report_bandwidth,
)


@dataclass(frozen=True, slots=True)
class DummyKVSpec:
    kv_bytes_per_token: Bytes
    kv_seq_const_bytes: Bytes


def _make_subject(build_fn: Callable[[], Awaitable[_ModelRunner]]) -> Subject:
    desc = RunnerDescription(
        abi_version=ABI_VERSION,
        digest=ModelDigest("0" * 64),
        runner_kind="test",
        modalities=frozenset({Modality.TEXT}),
        max_context_tokens=Tokens(8192),
        supports_streaming=True,
        supports_cancellation=True,
    )
    return Subject(
        name="test-runner",
        build=build_fn,
        declares=desc,
        declared_bytes=Bytes(1024),
        clock=SystemClock(),
    )


def _make_null_runner() -> NullRunner:
    desc = RunnerDescription(
        abi_version=ABI_VERSION,
        digest=ModelDigest("0" * 64),
        runner_kind="test",
        modalities=frozenset({Modality.TEXT}),
        max_context_tokens=Tokens(8192),
        supports_streaming=True,
        supports_cancellation=True,
    )
    profile = NullProfile(
        description=desc,
        weight_bytes=Bytes(1024),
        kv_spec=DummyKVSpec(kv_bytes_per_token=Bytes(64), kv_seq_const_bytes=Bytes(4096)),
        kv_capacity=Bytes(1024 * 1024),
    )
    return NullRunner(profile, SystemClock(), TwoTermKVCostModel())


class LeakyNullRunner(NullRunner):
    """A runner that does not free KV when told to.

    Broken in exactly **one** way, which is what makes it a usable mutant. The earlier
    version also returned ``None`` instead of a ``ReleaseReceipt``, so it violated the ABI's
    return contract as well as leaking — and a mutant that fails two ways cannot show which
    failure the conformance check actually detects. It still reports the release honestly,
    with ``freed_bytes=0`` because nothing was freed; the sequence stays resident, which is
    the leak the suite must catch.
    """

    @override
    async def release(self, session: SessionId) -> ReleaseReceipt:
        return ReleaseReceipt(
            session=session,
            freed_bytes=Bytes(0),
            zeroized=False,
            released_at_ns=self._clock.now_ns(),
        )


class ZeroBandwidthNullRunner(NullRunner):
    """A runner that does not report bandwidth."""

    @override
    async def stats(self) -> RunnerStats:
        stats = await super().stats()
        return replace(stats, bandwidth_bytes_per_step=Bytes(0))


class ConformingBandwidthNullRunner(NullRunner):
    """A runner that correctly reports bandwidth."""

    @override
    async def stats(self) -> RunnerStats:
        stats = await super().stats()
        return replace(stats, bandwidth_bytes_per_step=Bytes(100))


@pytest.mark.asyncio
async def test_cancellation_frees_kv_passes_on_conforming() -> None:
    async def _build() -> NullRunner:
        return _make_null_runner()

    subject = _make_subject(_build)
    await _cancellation_frees_kv_within_the_bound(subject)


@pytest.mark.asyncio
async def test_cancellation_frees_kv_fails_on_leaky() -> None:
    async def _build() -> LeakyNullRunner:
        return LeakyNullRunner(_make_null_runner()._profile, SystemClock(), TwoTermKVCostModel())

    subject = _make_subject(_build)
    with pytest.raises(ConformanceViolationError, match="release did not synchronously free KV"):
        await _cancellation_frees_kv_within_the_bound(subject)


@pytest.mark.asyncio
async def test_stats_report_bandwidth_passes_on_conforming() -> None:
    async def _build() -> ConformingBandwidthNullRunner:
        return ConformingBandwidthNullRunner(
            _make_null_runner()._profile, SystemClock(), TwoTermKVCostModel()
        )

    subject = _make_subject(_build)
    await _stats_report_bandwidth(subject)


@pytest.mark.asyncio
async def test_stats_report_bandwidth_fails_on_zero() -> None:
    async def _build() -> ZeroBandwidthNullRunner:
        return ZeroBandwidthNullRunner(
            _make_null_runner()._profile, SystemClock(), TwoTermKVCostModel()
        )

    subject = _make_subject(_build)
    with pytest.raises(ConformanceViolationError, match="runner reported 0 bandwidth"):
        await _stats_report_bandwidth(subject)
