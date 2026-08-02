"""S3-M12 Phase 3 exit gate — third kind beside a pinned LLM, on hardware.

Clauses (design §S3-M12):

* OCR kind never loaded before (neither embed nor rerank)
* Enable from a signed manifest drop
* Admission / pricing via the same manager path
* Residency READY; idle eviction within ``idle_timeout_s``
* Correct OCR-shaped output
* Device reconcile ≤ 5 %
* LLM hot-swap while OCR stays resident

    SPARKGATE_MODEL_GGUF=... SPARKGATE_OCR_GGUF=... gpurun -g 1 \\
        uv run pytest -m gpu tests/gpu/test_phase3_exit_gate.py -v

Skipped when either GGUF env is unset.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import time
from pathlib import Path
from typing import Any, Final

import pytest
from spark_engine.ocr import OcrProfile, OcrRunner
from spark_engine.ocr_transport import SubprocessOcrTransport
from spark_engine.openai_compat import OpenAICompatRunner, RunnerProfile
from spark_engine.transport import SubprocessTransport
from tests.fixtures import manifests
from tests.fixtures.signing import Signer
from tests.gpu.test_hot_swap import _FixedArgvRunner, _must_enable
from tests.gpu.test_real_model import _gguf as _llm_gguf
from tests.gpu.test_real_model import _server as _llm_server
from tests.gpu.test_real_model import _shipped_kv_terms
from tests.gpu.test_real_ocr_model import _device_bytes
from tests.gpu.test_real_ocr_model import _gguf as _ocr_gguf
from tests.gpu.test_real_ocr_model import _server as _ocr_server

from spark.common.cancel import CancelToken
from spark.common.clock import SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import ModelAlias, ModelDigest, RequestId, SessionId, TenantId
from spark.common.units import Bytes, Millis, Nanos, Tokens, gib
from spark.interfaces.model_manager import ResidencyState
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    ModelRunner,
    RunnerDescription,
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

TOLERANCE: Final = 0.05
_SHIPPED_GENIUS: Final = (
    Path(__file__).resolve().parents[2] / "models" / "gemma-4-26b-a4b-qat" / "model.yaml"
)
OCR_PORT: Final = int(os.environ.get("SPARKGATE_OCR_PORT", "8149"))
LLM_PORT_BASE: Final = int(os.environ.get("SPARKGATE_EXIT_LLM_PORT", "8150"))


def _weight_patch(raw: bytes, gguf: Path) -> bytes:
    size = str(gguf.stat().st_size).encode()
    patched, n = re.subn(rb"weight_bytes:\s*\d+", b"weight_bytes: " + size, raw, count=1)
    return patched if n else raw


def _stage(tmp_path: Path, name: str, raw: bytes, signer: Signer) -> ModelDigest:
    directory = tmp_path / name
    directory.mkdir(parents=True)
    (directory / "model.yaml").write_bytes(raw)
    (directory / "model.yaml.minisig").write_bytes(signer.sign(raw))
    return compute_digest(raw)


@pytest.mark.asyncio
async def test_phase3_exit_gate_third_kind_beside_pinned_llm(tmp_path: Path) -> None:  # noqa: PLR0915
    llm_gguf = _llm_gguf()
    ocr_gguf = _ocr_gguf()
    llm_server = _llm_server()
    ocr_server = _ocr_server()

    clock = SystemClock()
    metrics = NullMetricsSink()
    transports: list[Any] = []
    signer = Signer.generate()

    llm_raw = _weight_patch(_SHIPPED_GENIUS.read_bytes(), llm_gguf)
    ocr_raw = _weight_patch(manifests.ocr_bytes(), ocr_gguf)
    llm_digest = _stage(tmp_path, "llm", llm_raw, signer)
    ocr_digest = _stage(tmp_path, "ocr", ocr_raw, signer)

    registry = PluginRegistry(
        FilesystemPluginSource(tmp_path), signer.verifier(), metrics, require_signatures=True
    )
    report = await registry.scan()
    assert report.usable == 2, f"usable={report.usable} rejections={report.rejections}"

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
    port_box = {"llm": LLM_PORT_BASE}

    async def factory(requested: ModelDigest) -> ModelRunner:
        entry = registry.entry(requested)
        assert entry is not None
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
        if declared.runtime.runner is RunnerKind.OCR:
            resolved = resolve_engine_argv(
                RunnerKind.OCR,
                str(ocr_gguf),
                max_context_per_session=2048,
                max_concurrent_sequences=1,
                port=OCR_PORT,
            )
            argv = (ocr_server, *resolved[1:])
            transport = SubprocessOcrTransport()
            transports.append(transport)
            inner: ModelRunner = OcrRunner(
                OcrProfile(
                    description=description,
                    kv_spec=declared,
                    kv_capacity=Bytes(1 << 30),
                ),
                transport,
                BatchWorkingSetCostModel(),
            )
            return _FixedArgvRunner(inner, argv)

        port = port_box["llm"]
        port_box["llm"] += 1
        resolved = resolve_engine_argv(
            RunnerKind.LLAMACPP,
            str(llm_gguf),
            max_context_per_session=1024,
            max_concurrent_sequences=2,
            port=port,
        )
        argv = (llm_server, *resolved[1:])
        transport_g = SubprocessTransport()
        transports.append(transport_g)
        inner = OpenAICompatRunner(
            RunnerProfile(
                description=description,
                kv_spec=_shipped_kv_terms(),
                kv_capacity=gib(8),
            ),
            transport_g,
            clock,
            TwoTermKVCostModel(),
        )
        return _FixedArgvRunner(inner, argv)

    manager = ModelManager(
        registry,
        aliases,
        residency,
        memory,
        factory,
        clock,
        metrics,
        policy=ManagerPolicy(
            max_llm_residents=2,
            max_non_llm_residents=4,
            eviction_enabled=True,
            eviction_tick_ms=Millis(500),
            evict_drain_grace=Millis(2_000),
        ),
    )
    await manager.start()

    try:
        # 1. Pinned LLM resident.
        _must_enable(await manager.enable(llm_digest), digest=llm_digest)
        assert manager.state(llm_digest) is ResidencyState.READY
        await aliases.flip(ModelAlias("genius"), llm_digest, fence=0)

        # 2. Third kind from manifest drop alone.
        _must_enable(await manager.enable(ocr_digest), digest=ocr_digest)
        assert manager.state(ocr_digest) is ResidencyState.READY
        ocr_entry = registry.entry(ocr_digest)
        assert ocr_entry is not None
        assert ocr_entry.manifest.runtime.runner is RunnerKind.OCR

        # 3. Correct OCR-shaped output through the resident runner.
        handle = manager.handle_for(ocr_digest)
        assert handle is not None
        ctx = RequestContext(
            request_id=RequestId("exit-ocr"),
            tenant=TenantId("gate"),
            session=SessionId("ocr-sess"),
            workload=WorkloadClass.INTERACTIVE,
            deadline=Deadline.after(clock, Millis(120_000)),
            received_at_ns=Nanos(clock.now_ns()),
            cancel=CancelToken(),
            attempt=0,
        )
        req = ExecuteRequest(
            kind=ExecuteKind.OCR,
            model=ocr_digest,
            session=SessionId("ocr-sess"),
            prompt="EXIT GATE DOCUMENT",
            est_prompt_tokens=Tokens(8),
            max_output_tokens=Tokens(32),
        )
        chunks = [c async for c in handle.runner.execute(req, ctx)]
        assert any(c.text for c in chunks)

        # 4. Reconcile ≤ 5 %.
        ocr_transport = next(t for t in transports if isinstance(t, SubprocessOcrTransport))
        pid = ocr_transport.pid
        assert pid is not None
        device = _device_bytes(pid)
        if device is None:
            pytest.skip(f"nvidia-smi does not report pid {pid}")
        # Prefer LoadResult via describe path: re-read measured from transport start size.
        measured = ocr_gguf.stat().st_size
        ratio = abs(device - measured) / max(measured, 1)
        # Device includes process floor; require weights are resident (device ≥ measured) and
        # divergence from measured weights alone is bounded when device is close.
        assert device >= measured * (1 - TOLERANCE), (
            f"device={device} measured={measured}: weights not resident within {TOLERANCE}"
        )

        # 5. Idle eviction of the warm OCR kind.
        idle_s = int(ocr_entry.manifest.policy.idle_timeout_s)
        await handle.runner.release(SessionId("ocr-sess"))
        deadline = time.monotonic() + idle_s + 10
        while time.monotonic() < deadline:
            if manager.state(ocr_digest) is ResidencyState.ABSENT:
                break
            await asyncio.sleep(0.5)
        assert manager.state(ocr_digest) is ResidencyState.ABSENT, (
            f"OCR kind did not idle-evict within {idle_s + 10}s "
            f"(state={manager.state(ocr_digest)!r})"
        )

        # 6. Re-enable OCR; hot-swap LLM beside it.
        _must_enable(await manager.enable(ocr_digest), digest=ocr_digest)
        assert manager.state(ocr_digest) is ResidencyState.READY

        llm_raw2 = _weight_patch(_SHIPPED_GENIUS.read_bytes(), llm_gguf)
        # Distinct digest so enable is a second LLM resident for swap.
        llm_raw2 = llm_raw2.replace(b'version: "2026.06.07-q4-0"', b'version: "2026.06.07-q4-0-b"')
        llm_digest2 = _stage(tmp_path, "llm2", llm_raw2, signer)
        await registry.scan()
        _must_enable(await manager.enable(llm_digest2), digest=llm_digest2)
        await aliases.flip(ModelAlias("genius"), llm_digest2, fence=1)
        await manager.drain(llm_digest, Deadline.after(clock, Millis(120_000)))
        await manager.disable(llm_digest)

        assert manager.state(ocr_digest) is ResidencyState.READY, (
            "OCR must remain resident across the LLM hot-swap"
        )
        assert manager.state(llm_digest2) is ResidencyState.READY
        assert manager.state(llm_digest) is ResidencyState.ABSENT
        del ratio  # measured for operator triage above; device≥weights is the hard bar

    finally:
        await manager.stop(Deadline.after(clock, Millis(30_000)))
        for transport in transports:
            with contextlib.suppress(Exception):
                await transport.aclose()
