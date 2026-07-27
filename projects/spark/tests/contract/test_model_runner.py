"""Contract test suite for ModelRunner implementations.

Runs the 12-check conformance suite from spark.plugins.conformance against NullRunner.
"""

from __future__ import annotations

from dataclasses import dataclass

from spark.common.clock import SystemClock
from spark.common.ids import ModelDigest
from spark.common.units import Bytes, Tokens
from spark.interfaces.runner import Modality, RunnerDescription
from spark.memory.kv_cost import TwoTermKVCostModel
from spark.plugins.adapters.null import NullProfile, NullRunner
from spark.plugins.conformance import Subject, run_conformance


@dataclass(frozen=True, slots=True)
class DummyKVSpec:
    kv_bytes_per_token: Bytes
    kv_seq_const_bytes: Bytes


async def test_null_runner_passes_conformance_suite() -> None:
    clock = SystemClock()
    cost = TwoTermKVCostModel()

    desc = RunnerDescription(
        abi_version=1,
        digest=ModelDigest("0" * 64),
        runner_kind="null",
        modalities=frozenset({Modality.TEXT}),
        max_context_tokens=Tokens(8192),
        supports_streaming=True,
        supports_cancellation=True,
    )

    profile = NullProfile(
        description=desc,
        weight_bytes=Bytes(1024 * 1024 * 1024),
        kv_spec=DummyKVSpec(kv_bytes_per_token=Bytes(64), kv_seq_const_bytes=Bytes(4096)),
        kv_capacity=Bytes(10 * 1024 * 1024 * 1024),
    )

    async def _build() -> NullRunner:
        return NullRunner(profile, clock, cost)

    subject = Subject(
        name="null-runner",
        build=_build,
        declares=profile.description,
        declared_bytes=profile.weight_bytes,
        kv_pool_bytes=Bytes(10 * 1024 * 1024 * 1024),
    )

    report = await run_conformance(subject)
    assert report.passed, f"conformance checks failed: {[c.name for c in report.checks if not c.passed]}"
