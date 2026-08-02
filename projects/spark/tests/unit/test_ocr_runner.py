"""OcrRunner — load / execute / refuse embed+rerank, without a GPU."""

from __future__ import annotations

from typing import Final

import pytest
from spark_engine.ocr import OcrProfile, OcrRunner

from spark.common.cancel import CancelToken
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.errors import ProtocolViolationError
from spark.common.ids import LeaseId, ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import unwrap
from spark.common.units import Bytes, Nanos, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    FinishReason,
    LoadProfile,
    Modality,
    RunnerDescription,
)
from spark.memory.cost import BatchWorkingSetCostModel
from spark.memory.kv_cost import KVTerms

DIGEST: Final = ModelDigest("sha256:" + "o" * 64)


class FakeOcrTransport:
    def __init__(self) -> None:
        self.started: tuple[str, ...] | None = None
        self.warmups = 0
        self.closed = False
        self.texts: list[str] = []

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        self.started = argv
        return Bytes(1_048_576)

    async def warmup(self, prompts: int) -> None:
        self.warmups += prompts

    async def ocr(self, document: str, *, max_tokens: int = 64) -> str:
        del max_tokens
        self.texts.append(document)
        return f"extracted:{document}"

    async def aclose(self) -> None:
        self.closed = True


def _runner(transport: FakeOcrTransport | None = None) -> tuple[OcrRunner, FakeOcrTransport]:
    fake = transport if transport is not None else FakeOcrTransport()
    runner = OcrRunner(
        OcrProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=DIGEST,
                runner_kind="ocr",
                modalities=frozenset({Modality.TEXT, Modality.VISION}),
                max_context_tokens=Tokens(4096),
                supports_streaming=False,
                supports_cancellation=True,
            ),
            kv_spec=KVTerms(kv_bytes_per_token=Bytes(64), kv_seq_const_bytes=Bytes(4096)),
            kv_capacity=Bytes(1 << 30),
        ),
        fake,
        BatchWorkingSetCostModel(),
    )
    return runner, fake


def _ctx() -> RequestContext:
    return RequestContext(
        request_id=RequestId("r1"),
        tenant=TenantId("t1"),
        session=SessionId("s1"),
        workload=WorkloadClass.INTERACTIVE,
        deadline=Deadline(Nanos(10**18)),
        received_at_ns=Nanos(0),
        cancel=CancelToken(),
        attempt=0,
    )


def _profile() -> LoadProfile:
    return LoadProfile(
        digest=DIGEST,
        max_context_tokens=Tokens(4096),
        kv_pool_bytes=Bytes(1 << 30),
        lease=LeaseId("L"),
        fence=1,
        engine_args=("llama-server", "-m", "/models/x.gguf"),
        runner_kind="ocr",
        modalities=(Modality.TEXT, Modality.VISION),
        kv_bytes_per_token=Bytes(64),
        kv_seq_const_bytes=Bytes(4096),
    )


@pytest.mark.asyncio
async def test_load_then_execute_yields_ocr_text_as_a_chunk() -> None:
    runner, fake = _runner()
    unwrap(await runner.load(_profile()))

    req = ExecuteRequest(
        kind=ExecuteKind.OCR,
        model=DIGEST,
        session=SessionId("s1"),
        prompt="invoice page 1",
        est_prompt_tokens=Tokens(4),
        max_output_tokens=Tokens(32),
    )
    chunks = [chunk async for chunk in runner.execute(req, _ctx())]

    assert len(chunks) == 1
    assert chunks[0].text == "extracted:invoice page 1"
    assert chunks[0].finish is FinishReason.STOP
    assert fake.texts == ["invoice page 1"]


@pytest.mark.asyncio
async def test_execute_before_load_is_refused() -> None:
    runner, _ = _runner()
    req = ExecuteRequest(
        kind=ExecuteKind.OCR,
        model=DIGEST,
        session=SessionId("s1"),
        prompt="x",
        est_prompt_tokens=Tokens(1),
        max_output_tokens=Tokens(8),
    )
    with pytest.raises(ProtocolViolationError, match="before load"):
        _ = [chunk async for chunk in runner.execute(req, _ctx())]


@pytest.mark.asyncio
async def test_generate_kind_is_refused() -> None:
    runner, _ = _runner()
    unwrap(await runner.load(_profile()))
    req = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=DIGEST,
        session=SessionId("s1"),
        prompt="x",
        est_prompt_tokens=Tokens(1),
        max_output_tokens=Tokens(8),
    )
    with pytest.raises(ProtocolViolationError, match="OCR"):
        _ = [chunk async for chunk in runner.execute(req, _ctx())]


@pytest.mark.asyncio
async def test_embed_and_rerank_are_refused() -> None:
    runner, _ = _runner()
    unwrap(await runner.load(_profile()))
    req = ExecuteRequest(
        kind=ExecuteKind.EMBED,
        model=DIGEST,
        session=SessionId("s1"),
        prompt="x",
        est_prompt_tokens=Tokens(1),
        max_output_tokens=Tokens(0),
    )
    with pytest.raises(ProtocolViolationError):
        await runner.embed(req, _ctx())
    with pytest.raises(ProtocolViolationError):
        await runner.rerank(req, _ctx())


@pytest.mark.asyncio
async def test_warmup_and_aclose_delegate_to_the_transport() -> None:
    runner, fake = _runner()
    unwrap(await runner.load(_profile()))
    await runner.warmup(2)
    await runner.aclose()
    assert fake.warmups == 2
    assert fake.closed
