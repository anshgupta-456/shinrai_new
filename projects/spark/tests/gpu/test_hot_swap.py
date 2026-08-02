"""S3-M9 — hot-swap under live traffic, on a real device.

Proves a model can be replaced while requests are executing: zero request loss, zero orphaned
residency. Parametrized over generate / embed / rerank so each ABI method survives a swap.

## Why argv is patched

``ModelManager.enable`` resolves ``engine_args`` from ``manifest.runtime.runner`` + the
registry **locator** (the directory that holds ``model.yaml``). That locator is not a GGUF
path, so a production-shaped enable against a test fixture directory cannot boot
``llama-server``. The factory therefore wraps the runner so ``load`` substitutes the argv
built from the staged GGUF — the same substitution ``test_real_model`` makes for argv[0].
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import random
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any, Final

import pytest
from spark_engine.embedding import EmbeddingProfile, EmbeddingRunner
from spark_engine.embedding_transport import SubprocessEmbeddingTransport
from spark_engine.openai_compat import OpenAICompatRunner, RunnerProfile
from spark_engine.rerank import RerankProfile, RerankRunner
from spark_engine.rerank_transport import SubprocessRerankTransport
from spark_engine.transport import SubprocessTransport
from tests.fixtures import manifests
from tests.fixtures.signing import Signer
from tests.gpu.test_real_embedding_model import _gguf as _embedding_gguf
from tests.gpu.test_real_embedding_model import _server as _embedding_server
from tests.gpu.test_real_model import (
    _drain,
    _gguf,
    _request,
    _server,
    _shipped_kv_terms,
)

from spark.common.clock import SystemClock
from spark.common.context import Deadline, RequestContext
from spark.common.ids import ModelAlias, ModelDigest, SessionId
from spark.common.result import is_ok
from spark.common.units import Bytes, Millis, Tokens, gib
from spark.interfaces.model_manager import ResidencyState
from spark.interfaces.runner import (
    ABI_VERSION,
    Chunk,
    EmbeddingResult,
    ExecuteKind,
    ExecuteRequest,
    LoadProfile,
    ModelRunner,
    ReleaseReceipt,
    RerankResult,
    RunnerDescription,
    RunnerStats,
)
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.memory.cost import BatchWorkingSetCostModel
from spark.memory.kv_cost import TwoTermKVCostModel
from spark.models.aliases import InMemoryAliasTable
from spark.models.manager import ManagerPolicy, ModelManager
from spark.models.manifest import RunnerKind
from spark.models.registry import FilesystemPluginSource, PluginRegistry, compute_digest
from spark.models.residency import ResidencyMachine
from spark.observability.metrics import NullMetricsSink
from spark.plugins.args import resolve_engine_argv

pytestmark = pytest.mark.gpu

RERANK_MODEL_ENV: Final = "SPARKGATE_RERANK_GGUF"
RERANK_SERVER_ENV: Final = "SPARKGATE_RERANK_SERVER"
RERANK_PORT_ENV: Final = "SPARKGATE_RERANK_PORT"
_DEFAULT_RERANK_PORT: Final = "8138"

_SHIPPED_GENIUS: Final = (
    Path(__file__).resolve().parents[2] / "models" / "gemma-4-26b-a4b-qat" / "model.yaml"
)


class _FixedArgvRunner:
    """Delegates to a real runner but forces ``engine_args`` on load."""

    def __init__(self, inner: ModelRunner, engine_args: tuple[str, ...]) -> None:
        self._inner = inner
        self._engine_args = engine_args

    async def describe(self) -> RunnerDescription:
        return await self._inner.describe()

    async def load(self, profile: LoadProfile) -> Any:
        return await self._inner.load(replace(profile, engine_args=self._engine_args))

    def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        return self._inner.execute(req, ctx)

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        return await self._inner.embed(req, ctx)

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        return await self._inner.rerank(req, ctx)

    async def warmup(self, prompts: int) -> None:
        await self._inner.warmup(prompts)

    async def release(self, session: SessionId) -> ReleaseReceipt:
        return await self._inner.release(session)

    async def stats(self) -> RunnerStats:
        return await self._inner.stats()


def _rerank_gguf() -> Path:
    raw = os.environ.get(RERANK_MODEL_ENV)
    if not raw:
        pytest.skip(f"{RERANK_MODEL_ENV} is unset: no reranker weights staged on this machine.")
    path = Path(raw)
    if not path.is_file():
        pytest.skip(f"{RERANK_MODEL_ENV}={raw} does not exist.")
    return path


def _rerank_server() -> str:
    override = os.environ.get(RERANK_SERVER_ENV)
    if override and Path(override).is_file():
        return override
    return _server()


def _stage_pair(tmp_path: Path, raw: bytes, signer: Signer) -> tuple[ModelDigest, ModelDigest]:
    # Two digests, same weights contract: only the metadata name differs.
    # enable() refuses unsigned catalog entries even when the registry admits them.
    if b"name: gemma-4-26b-a4b-qat" in raw:
        raw2 = raw.replace(b"name: gemma-4-26b-a4b-qat", b"name: gemma-4-26b-a4b-qat-b", 1)
    elif b"name: shinrai-embed" in raw:
        raw2 = raw.replace(b"name: shinrai-embed", b"name: shinrai-embed-b", 1)
    elif b"name: shinrai-rerank" in raw:
        raw2 = raw.replace(b"name: shinrai-rerank", b"name: shinrai-rerank-b", 1)
    else:
        raw2 = raw.replace(b"name: ", b"name: alt-", 1)

    dir1 = tmp_path / "model1"
    dir1.mkdir(parents=True)
    (dir1 / "model.yaml").write_bytes(raw)
    (dir1 / "model.yaml.minisig").write_bytes(signer.sign(raw))

    dir2 = tmp_path / "model2"
    dir2.mkdir(parents=True)
    (dir2 / "model.yaml").write_bytes(raw2)
    (dir2 / "model.yaml.minisig").write_bytes(signer.sign(raw2))

    return compute_digest(raw), compute_digest(raw2)


def _weight_patch(raw: bytes, gguf: Path) -> bytes:
    """Reconcile declared weight_bytes against the staged artefact (5 % gate)."""
    size = str(gguf.stat().st_size).encode()
    patched, n = re.subn(rb"weight_bytes:\s*\d+", b"weight_bytes: " + size, raw, count=1)
    return patched if n else raw


def _must_enable(outcome: Any, *, digest: ModelDigest) -> None:
    """``unwrap`` alone hides EnableError.failure/code — surface them for H200 triage."""
    if is_ok(outcome):
        return
    err = outcome.error
    raise AssertionError(
        f"enable({digest}) refused: failure={getattr(err, 'failure', type(err).__name__)} "
        f"code={getattr(err, 'code', err)!r}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["generate", "embed", "rerank", "repeated"])
async def test_hot_swap_under_live_traffic(tmp_path: Path, kind: str) -> None:  # noqa: PLR0915
    """S3-M9: Hot Swap Under Live Traffic."""
    clock = SystemClock()
    metrics = NullMetricsSink()
    transports: list[Any] = []

    if kind in ("generate", "repeated"):
        gguf = _gguf()
        server = _server()
        raw = _weight_patch(_SHIPPED_GENIUS.read_bytes(), gguf)
        runner_kind = RunnerKind.LLAMACPP
        port_base = 8140
    elif kind == "embed":
        gguf = _embedding_gguf()
        server = _embedding_server()
        raw = _weight_patch(manifests.embedding_bytes(), gguf)
        runner_kind = RunnerKind.EMBEDDINGS
        port_base = 8142
    else:
        gguf = _rerank_gguf()
        server = _rerank_server()
        raw = _weight_patch(manifests.rerank_bytes(), gguf)
        runner_kind = RunnerKind.RERANK
        port_base = int(os.environ.get(RERANK_PORT_ENV, _DEFAULT_RERANK_PORT))

    signer = Signer.generate()
    digest1, digest2 = _stage_pair(tmp_path, raw, signer)

    registry = PluginRegistry(
        FilesystemPluginSource(tmp_path), signer.verifier(), metrics, require_signatures=True
    )
    report = await registry.scan()
    assert report.usable == 2, (
        f"expected 2 signed plugins, got usable={report.usable} rejections={report.rejections}"
    )
    for digest in (digest1, digest2):
        entry = registry.entry(digest)
        assert entry is not None and entry.signed, f"{digest} missing or unsigned after scan"

    memory = InMemoryBudgetManager(
        BudgetPolicy(
            total_device_bytes=gib(64),
            reserve_bytes=gib(1),
            kv_pool_bytes=gib(16),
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
    port_box = {"n": port_base}

    async def real_factory(requested: ModelDigest) -> ModelRunner:
        # Description MUST match the staged manifest: reconcile quarantines on modality,
        # context, streaming, or runner_kind disagreement. Argv still uses a small -c for
        # speed; that is independent of what describe() reports.
        entry = registry.entry(requested)
        assert entry is not None, f"factory asked for unknown digest {requested}"
        declared = entry.manifest
        description = RunnerDescription(
            abi_version=ABI_VERSION,
            digest=requested,
            runner_kind=declared.runtime.runner.value,
            modalities=frozenset(declared.capabilities.modalities),
            max_context_tokens=declared.max_context_tokens,
            supports_streaming=declared.streams,
            supports_cancellation=True,
        )

        port = port_box["n"]
        port_box["n"] += 1
        resolved = resolve_engine_argv(
            runner_kind,
            str(gguf),
            max_context_per_session=1024,
            max_concurrent_sequences=2,
            port=port,
        )
        argv = (server, *resolved[1:])

        if kind in ("generate", "repeated"):
            transport = SubprocessTransport()
            transports.append(transport)
            inner: ModelRunner = OpenAICompatRunner(
                RunnerProfile(
                    description=description,
                    kv_spec=_shipped_kv_terms(),
                    kv_capacity=gib(8),
                ),
                transport,
                clock,
                TwoTermKVCostModel(),
            )
        elif kind == "embed":
            transport_e = SubprocessEmbeddingTransport()
            transports.append(transport_e)
            inner = EmbeddingRunner(
                EmbeddingProfile(
                    description=description,
                    kv_spec=declared,
                    kv_capacity=Bytes(1 << 30),
                ),
                transport_e,
                BatchWorkingSetCostModel(),
            )
        else:
            transport_r = SubprocessRerankTransport()
            transports.append(transport_r)
            inner = RerankRunner(
                RerankProfile(
                    description=description,
                    kv_spec=declared,
                    kv_capacity=Bytes(1 << 30),
                ),
                transport_r,
                BatchWorkingSetCostModel(),
            )
        return _FixedArgvRunner(inner, argv)

    manager = ModelManager(
        registry,
        aliases,
        residency,
        memory,
        real_factory,
        clock,
        metrics,
        # Hot-swap overlaps two residents of the same class until drain completes.
        policy=ManagerPolicy(max_llm_residents=2, max_non_llm_residents=4),
    )
    await manager.start()

    try:
        alias = ModelAlias("live-model")
        _must_enable(await manager.enable(digest1), digest=digest1)
        await aliases.flip(alias, digest1, fence=0)

        tasks: list[asyncio.Task[Any]] = []
        n_requests = 40 if kind in ("embed", "rerank") else 120

        for i in range(n_requests):
            req, ctx = _request(f"Request {i}", f"sess-{i}", max_output=16)
            if kind == "embed":
                req = ExecuteRequest(
                    kind=ExecuteKind.EMBED,
                    model=digest1,
                    session=ctx.session or SessionId(f"sess-{i}"),
                    prompt="Hello world",
                    est_prompt_tokens=Tokens(16),
                    max_output_tokens=Tokens(0),
                )
            elif kind == "rerank":
                req = ExecuteRequest(
                    kind=ExecuteKind.RERANK,
                    model=digest1,
                    session=ctx.session or SessionId(f"sess-{i}"),
                    prompt="Query",
                    passages=("Hello world", "Other passage"),
                    est_prompt_tokens=Tokens(16),
                    max_output_tokens=Tokens(0),
                )
            req = replace(req, model=digest1)

            async def run_req(req: ExecuteRequest = req, ctx: Any = ctx) -> int:
                await asyncio.sleep(random.uniform(0, 1.0))  # noqa: S311
                handle = await manager.resolve(alias)
                if not handle:
                    raise RuntimeError("Failed to resolve")
                runner = handle.runner
                if req.kind is ExecuteKind.EMBED:
                    embedded = await runner.embed(req, ctx)
                    assert len(embedded.embeddings) > 0
                elif req.kind is ExecuteKind.RERANK:
                    # A distinct name per kind. Reusing one `result` binding pinned it to
                    # `EmbeddingResult` from the first branch, so the reranking branch read
                    # `.scores` off a type that has none as far as the checker was concerned.
                    ranked = await runner.rerank(req, ctx)
                    assert len(ranked.scores) > 0
                else:
                    chunks = await _drain(runner.execute(req, ctx))
                    assert len(chunks) > 0
                return 0

            tasks.append(asyncio.create_task(run_req()))

        await asyncio.sleep(1.0)

        async def _retire(old: ModelDigest) -> None:
            # drain stops admission; disable is the only legal edge to ABSENT (no READY→ABSENT).
            await manager.drain(old, Deadline.after(clock, Millis(120_000)))
            await manager.disable(old)

        _must_enable(await manager.enable(digest2), digest=digest2)
        await aliases.flip(alias, digest2, fence=1)
        await _retire(digest1)

        if kind == "repeated":
            await asyncio.sleep(0.5)
            _must_enable(await manager.enable(digest1), digest=digest1)
            await aliases.flip(alias, digest1, fence=2)
            await _retire(digest2)

            await asyncio.sleep(0.5)
            _must_enable(await manager.enable(digest2), digest=digest2)
            await aliases.flip(alias, digest2, fence=3)
            await _retire(digest1)

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for res in results:
            assert not isinstance(res, Exception), f"Request failed: {res}"

        assert manager.state(digest1) is ResidencyState.ABSENT
        assert manager.state(digest2) is ResidencyState.READY

    finally:
        await manager.stop(Deadline.after(clock, Millis(5000)))
        for transport in transports:
            with contextlib.suppress(Exception):
                await transport.aclose()
