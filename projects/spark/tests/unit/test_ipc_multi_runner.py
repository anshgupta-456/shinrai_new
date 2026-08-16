"""Engine FrameHandler holds one runner per digest (P5 co-residence).

A single ``_runner`` slot made the second LOAD (rerank after embed) fail with
``digest_mismatch`` because EmbeddingRunner compared digests and refused. Proper close
needs genius + embed + rerank resident in one engine process.
"""

from __future__ import annotations

from typing import Any, Final

import pytest
from spark_engine.ipc.server import FrameHandler

from spark.common.clock import SystemClock
from spark.common.ids import LeaseId, ModelDigest
from spark.common.result import is_ok
from spark.common.units import Bytes, Millis, Tokens
from spark.interfaces.engine import Frame, FrameKind
from spark.interfaces.runner import ABI_VERSION, LoadProfile, Modality, RunnerDescription
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.observability.metrics import NullMetricsSink
from spark.plugins.adapters.null import NullPolicy, NullProfile, NullRunner

EMBED: Final = ModelDigest("sha256:" + "e" * 64)
RERANK: Final = ModelDigest("sha256:" + "r" * 64)


def _budget() -> InMemoryBudgetManager:
    clock = SystemClock()
    return InMemoryBudgetManager(
        BudgetPolicy(
            total_device_bytes=Bytes(16 * 1024**3),
            reserve_bytes=Bytes(2 * 1024**3),
            kv_pool_bytes=Bytes(10 * 1024**3),
            lease_ttl=Millis(60_000),
            max_leases=100,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=60.0,
        ),
        clock,
        NullMetricsSink(),
    )


def _null_for(digest: ModelDigest, kind: str) -> NullRunner:
    return NullRunner(
        NullProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=digest,
                runner_kind=kind,
                modalities=frozenset({Modality.TEXT}),
                max_context_tokens=Tokens(8192),
                supports_streaming=True,
                supports_cancellation=True,
            ),
            weight_bytes=Bytes(4096),
            kv_spec=KVTerms.anchor(),
            kv_capacity=Bytes(8 * 1024**3),
        ),
        SystemClock(),
        TwoTermKVCostModel(),
        NullPolicy(tokens_per_chunk=Tokens(1), response_tokens=Tokens(4)),
    )


def _load_payload(digest: ModelDigest, kind: str) -> dict[str, Any]:
    return {
        "digest": str(digest),
        "max_context_tokens": 8192,
        "kv_pool_bytes": 8 * 1024**3,
        "lease": "lease-1",
        "fence": 1,
        "engine_args": ["null"],
        "runner_kind": kind,
        "modalities": ["text"],
        "kv_bytes_per_token": 512,
        "kv_seq_const_bytes": 1024,
    }


@pytest.mark.asyncio
async def test_second_load_of_a_different_digest_stays_resident() -> None:
    """Embed then rerank: both LOADs succeed; both digests remain addressable."""
    replies: list[Frame] = []

    async def send(frame: Frame) -> None:
        replies.append(frame)

    def factory(profile: LoadProfile) -> NullRunner:
        return _null_for(profile.digest, profile.runner_kind)

    handler = FrameHandler(_budget(), SystemClock(), runner_factory=factory)

    await handler.handle(
        Frame("c1", FrameKind.LOAD, _load_payload(EMBED, "embeddings")), send
    )
    await handler.handle(
        Frame("c2", FrameKind.LOAD, _load_payload(RERANK, "rerank")), send
    )

    assert len(replies) == 2
    assert replies[0].kind is FrameKind.RESULT
    assert replies[1].kind is FrameKind.RESULT
    assert str(EMBED) in handler._runners
    assert str(RERANK) in handler._runners
    assert len(handler._runners) == 2


@pytest.mark.asyncio
async def test_load_routes_by_digest_not_last_writer() -> None:
    """DESCRIBE with an explicit digest hits that runner, not whichever loaded last."""
    replies: list[Frame] = []

    async def send(frame: Frame) -> None:
        replies.append(frame)

    handler = FrameHandler(
        _budget(),
        SystemClock(),
        runner_factory=lambda profile: _null_for(profile.digest, profile.runner_kind),
    )
    await handler.handle(
        Frame("c1", FrameKind.LOAD, _load_payload(EMBED, "embeddings")), send
    )
    await handler.handle(
        Frame("c2", FrameKind.LOAD, _load_payload(RERANK, "rerank")), send
    )
    replies.clear()

    await handler.handle(
        Frame("c3", FrameKind.DESCRIBE, {"digest": str(EMBED)}), send
    )
    assert replies[-1].kind is FrameKind.RESULT
    assert replies[-1].payload["digest"] == str(EMBED)

    await handler.handle(
        Frame("c4", FrameKind.DESCRIBE, {"digest": str(RERANK)}), send
    )
    assert replies[-1].kind is FrameKind.RESULT
    assert replies[-1].payload["digest"] == str(RERANK)


@pytest.mark.asyncio
async def test_factory_built_null_accepts_its_own_digest() -> None:
    """Sanity: NullRunner.load is digest-idempotent for the profile it was built with."""
    runner = _null_for(EMBED, "embeddings")
    profile = LoadProfile(
        digest=EMBED,
        max_context_tokens=Tokens(8192),
        kv_pool_bytes=Bytes(8 * 1024**3),
        lease=LeaseId("lease-1"),
        fence=1,
        engine_args=("null",),
        runner_kind="embeddings",
        modalities=(Modality.TEXT,),
        kv_bytes_per_token=Bytes(512),
        kv_seq_const_bytes=Bytes(1024),
    )
    assert is_ok(await runner.load(profile))
    assert is_ok(await runner.load(profile))


def test_remote_rerank_result_requires_tokens() -> None:
    """H200 P5: RESULT without tokens → TypeError → spark.unknown 500 on /v1/rerank."""
    from spark.plugins.adapters.remote import _rerank_result

    parsed = _rerank_result(
        {"scores": [{"index": 0, "score": 0.9}, {"index": 1, "score": 0.1}], "tokens": 14}
    )
    assert len(parsed.scores) == 2
    assert int(parsed.tokens) == 14
    # Missing tokens must still construct (wire may omit on older peers).
    assert int(_rerank_result({"scores": [{"index": 0, "score": 1.0}]}).tokens) == 0
