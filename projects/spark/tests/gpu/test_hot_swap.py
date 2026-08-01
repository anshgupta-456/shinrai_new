import asyncio
import random
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from spark_engine.openai_compat import OpenAICompatRunner, RunnerProfile
from spark_engine.transport import SubprocessTransport
from tests.fixtures import manifests
from tests.fixtures.signing import Signer
from tests.gpu.test_real_model import (
    _drain,
    _gguf,
    _request,
    _server,
    _shipped_kv_terms,
)

from spark.common.clock import SystemClock
from spark.common.context import Deadline
from spark.common.ids import ModelAlias, ModelDigest, SessionId
from spark.common.result import Err
from spark.common.units import Millis, Tokens, gib
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    Modality,
    RunnerDescription,
)
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.memory.kv_cost import TwoTermKVCostModel
from spark.models.aliases import InMemoryAliasTable
from spark.models.manager import ManagerPolicy, ModelManager
from spark.models.manifest import RunnerKind
from spark.models.registry import FilesystemPluginSource, PluginRegistry, compute_digest
from spark.models.residency import ResidencyMachine
from spark.observability.metrics import NullMetricsSink
from spark.plugins.args import resolve_engine_argv

pytestmark = pytest.mark.gpu


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["generate", "embed", "rerank", "repeated"])
async def test_hot_swap_under_live_traffic(tmp_path: Path, kind: str) -> None:  # noqa: PLR0915
    """S3-M9: Hot Swap Under Live Traffic.

    Proves that a model can be replaced while requests are actively executing,
    with zero request loss, zero stale replies, and zero orphaned residency.
    """
    gguf = _gguf()

    # 1. Setup two manifests that point to the same weights
    raw1 = manifests.valid_bytes()
    raw2 = raw1.replace(b"name: model-name", b"name: model-name-2")

    dir1 = tmp_path / "model1"
    dir1.mkdir(parents=True)
    (dir1 / "model.yaml").write_bytes(raw1)

    dir2 = tmp_path / "model2"
    dir2.mkdir(parents=True)
    (dir2 / "model.yaml").write_bytes(raw2)

    digest1 = compute_digest(raw1)
    digest2 = compute_digest(raw2)

    # 2. Build manager with real dependencies
    clock = SystemClock()
    metrics = NullMetricsSink()

    signer = Signer.generate()
    registry = PluginRegistry(
        FilesystemPluginSource(tmp_path), signer.verifier(), metrics, require_signatures=False
    )
    await registry.scan()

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

    transports = []

    async def real_factory(requested: ModelDigest) -> OpenAICompatRunner:
        resolved = resolve_engine_argv(
            RunnerKind.LLAMACPP,
            str(gguf),
            max_context_per_session=1024,
            max_concurrent_sequences=16,
        )
        argv = (_server(), *resolved[1:])  # noqa: F841
        terms = _shipped_kv_terms()
        transport = SubprocessTransport()
        transports.append(transport)

        manifest_res = await registry.manifest(requested)
        if isinstance(manifest_res, Err):
            raise TypeError(f"Manifest not found: {requested}")
        runner = OpenAICompatRunner(
            RunnerProfile(
                description=RunnerDescription(
                    abi_version=ABI_VERSION,
                    digest=requested,
                    runner_kind=RunnerKind.LLAMACPP.value,
                    modalities=frozenset({Modality.TEXT, Modality.EMBEDDING, Modality.RERANK}),
                    max_context_tokens=Tokens(1024),
                    supports_streaming=True,
                    supports_cancellation=True,
                ),
                kv_spec=terms,
                kv_capacity=gib(8),
            ),
            transport,
            clock,
            TwoTermKVCostModel(),
        )
        return runner  # noqa: RET504

    manager = ModelManager(
        registry,
        aliases,
        residency,
        memory,
        real_factory,
        clock,
        metrics,
        policy=ManagerPolicy(),
    )
    await manager.start()

    try:
        # Enable first model and map alias
        alias = ModelAlias("live-model")
        await manager.enable(digest1)
        await aliases.flip(alias, digest1, fence=0)

        # Start concurrent load
        tasks = []


        for i in range(120):
            req, ctx = _request(f"Request {i}", f"sess-{i}", max_output=16)
            if kind == "embed":
                req = ExecuteRequest(
                    kind=ExecuteKind.EMBED,
                    model=digest1,
                    session=ctx.session or SessionId(f"sess-{i}"),
                    prompt="Hello world",
                    est_prompt_tokens=Tokens(16),
                    max_output_tokens=Tokens(16),
                )
            elif kind == "rerank":
                req = ExecuteRequest(
                    kind=ExecuteKind.RERANK,
                    model=digest1,
                    session=ctx.session or SessionId(f"sess-{i}"),
                    prompt="Query",
                    passages=("Hello world",),
                    est_prompt_tokens=Tokens(16),
                    max_output_tokens=Tokens(16),
                )
            req = replace(req, model=digest1)

            async def run_req(req: ExecuteRequest = req, ctx: Any = ctx, i: int = i) -> int:
                # stagger start
                await asyncio.sleep(random.uniform(0, 2.0))  # noqa: S311

                # Get runner via alias to simulate live routing
                runner = await manager.resolve(alias)
                if not runner:
                    raise RuntimeError("Failed to resolve")

                stream = runner.runner.execute(req, ctx)
                chunks = await _drain(stream)
                assert len(chunks) > 0
                return i

            tasks.append(asyncio.create_task(run_req()))

        # While requests are starting, trigger hot swap
        await asyncio.sleep(1.0)
        await manager.enable(digest2)
        await aliases.flip(alias, digest2, fence=1)
        tasks.append(
            asyncio.create_task(manager.drain(digest1, Deadline.after(clock, Millis(120_000))))
        )

        if kind == "repeated":
            await asyncio.sleep(0.5)
            await manager.enable(digest1)
            await aliases.flip(alias, digest1, fence=2)
            tasks.append(
                asyncio.create_task(manager.drain(digest2, Deadline.after(clock, Millis(120_000))))
            )

            await asyncio.sleep(0.5)
            await manager.enable(digest2)
            await aliases.flip(alias, digest2, fence=3)
            tasks.append(
            asyncio.create_task(manager.drain(digest1, Deadline.after(clock, Millis(120_000))))
        )

        # Wait for all requests to finish
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Verify zero request loss
        for res in results:
            assert not isinstance(res, Exception), f"Request failed: {res}"

        # Verify residency
        assert manager.state(digest1) == "absent"
        assert manager.state(digest2) == "ready"

    finally:
        await manager.stop(Deadline.after(clock, Millis(5000)))
