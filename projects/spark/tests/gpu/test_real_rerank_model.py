"""S3-M8's hardware gate — a real reranker, on a real device.

Skipped, never failed, when no reranker is staged: "no weights on this machine" is a fact
about the machine, not a defect in the code. Every assertion fails loudly if the variable IS
set and the property does not hold.

    SPARKGATE_RERANK_GGUF=/path/to/reranker.gguf gpurun -g 1 uv run pytest -m gpu \\
        tests/gpu/test_real_rerank_model.py -v
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Final

import pytest
from spark_engine.rerank import RerankProfile, RerankRunner
from spark_engine.rerank_transport import SubprocessRerankTransport
from tests.fixtures import manifests

from spark.common.cancel import CancelToken
from spark.common.clock import SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import LeaseId, ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import unwrap
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    LoadProfile,
    Modality,
    RunnerDescription,
)
from spark.memory.cost import resolve_cost_model
from spark.models.manifest import ManifestParser

MODEL_ENV: Final = "SPARKGATE_RERANK_GGUF"
SERVER_ENV: Final = "SPARKGATE_RERANK_SERVER"
PORT_ENV: Final = "SPARKGATE_RERANK_PORT"
_DEFAULT_PORT: Final = "8138"

DIGEST: Final = ModelDigest("sha256:" + "r" * 64)

pytestmark = pytest.mark.gpu


def _gguf() -> Path:
    raw = os.environ.get(MODEL_ENV)
    if not raw:
        pytest.skip(f"{MODEL_ENV} is unset: no reranker weights staged on this machine.")
    path = Path(raw)
    if not path.is_file():
        pytest.skip(f"{MODEL_ENV}={raw} does not exist.")
    return path


def _server() -> str:
    override = os.environ.get(SERVER_ENV)
    if override and Path(override).is_file():
        return override
    found = shutil.which("llama-server")
    if found:
        return found
    conventional = Path.home() / "ansh" / "llama.cpp" / "build" / "bin" / "llama-server"
    if conventional.is_file():
        return str(conventional)
    pytest.skip(f"no rerank server found; point {SERVER_ENV} at one.")


def _port() -> str:
    return os.environ.get(PORT_ENV, _DEFAULT_PORT)


def _device_bytes(pid: int) -> int | None:
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return None
    result = subprocess.run(  # noqa: S603
        [smi, "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        reported, _, used = line.partition(",")
        if reported.strip() == str(pid) and used.strip().isdigit():
            return int(used.strip()) * 1024 * 1024
    return None


def _runner(gguf: Path) -> tuple[RerankRunner, SubprocessRerankTransport, LoadProfile]:
    manifest = unwrap(ManifestParser().parse(manifests.rerank_bytes()))
    # Patch weight_bytes to the staged artefact so reconciliation cannot quarantine a size
    # placeholder before the operator measures it into a shipped manifest.
    transport = SubprocessRerankTransport()
    runner = RerankRunner(
        RerankProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=DIGEST,
                runner_kind="rerank",
                modalities=frozenset({Modality.TEXT, Modality.RERANK}),
                max_context_tokens=Tokens(8192),
                supports_streaming=False,
                supports_cancellation=True,
            ),
            kv_spec=manifest,
            kv_capacity=Bytes(1 << 30),
        ),
        transport,
        resolve_cost_model(manifest.resources.cost_model),
    )
    profile = LoadProfile(
        digest=DIGEST,
        max_context_tokens=Tokens(8192),
        kv_pool_bytes=Bytes(1 << 30),
        lease=LeaseId("L"),
        fence=1,
        engine_args=(
            _server(),
            "-m",
            str(gguf),
            "--reranking",
            "--host",
            "127.0.0.1",
            "--port",
            _port(),
        ),
        runner_kind="rerank",
        modalities=(Modality.TEXT, Modality.RERANK),
        kv_bytes_per_token=manifest.kv_bytes_per_token,
        kv_seq_const_bytes=manifest.kv_seq_const_bytes,
    )
    return runner, transport, profile


def _request(
    query: str, passages: tuple[str, ...], session: str
) -> tuple[ExecuteRequest, RequestContext]:
    clock = SystemClock()
    ctx = RequestContext(
        request_id=RequestId(f"req-{session}"),
        tenant=TenantId("gate"),
        session=SessionId(session),
        workload=WorkloadClass.INTERACTIVE,
        deadline=Deadline.after(clock, Millis(120_000)),
        received_at_ns=Nanos(clock.now_ns()),
        cancel=CancelToken(),
        attempt=0,
    )
    return (
        ExecuteRequest(
            kind=ExecuteKind.RERANK,
            model=DIGEST,
            session=SessionId(session),
            prompt=query,
            passages=passages,
            est_prompt_tokens=Tokens(max(1, len(query) // 4)),
            max_output_tokens=Tokens(0),
        ),
        ctx,
    )


async def test_a_real_rerank_model_loads_and_measures_itself() -> None:
    runner, transport, profile = _runner(_gguf())
    try:
        result = unwrap(await runner.load(profile))
        assert int(result.actual_bytes) > 0, "a load that measured nothing loaded nothing"
    finally:
        await runner.aclose()
        await transport.aclose()


async def test_the_output_depends_on_the_input() -> None:
    """**The property a placeholder cannot fake.** Two passage sets must score differently."""
    runner, transport, profile = _runner(_gguf())
    try:
        unwrap(await runner.load(profile))
        first = await runner.rerank(
            *_request("what is a GPU runtime", ("spark gpu plane", "banana bread recipe"), "s1")
        )
        second = await runner.rerank(
            *_request("banana bread", ("spark gpu plane", "banana bread recipe"), "s2")
        )

        assert len(first.scores) == 2
        assert len(second.scores) == 2
        assert [s.score for s in first.scores] != [s.score for s in second.scores]
    finally:
        await runner.aclose()
        await transport.aclose()


async def test_the_reservation_is_never_smaller_than_what_the_device_takes() -> None:
    """Safety direction only — same bar as the embedding gate."""
    runner, transport, profile = _runner(_gguf())
    try:
        weights = int(unwrap(await runner.load(profile)).actual_bytes)
        pid = transport.pid
        assert pid is not None, "the engine loaded, so its process must be running"

        baseline = _device_bytes(pid)
        if baseline is None:
            pytest.skip(f"nvidia-smi does not report pid {pid}; an unattributable reading.")
        assert baseline >= weights, (
            f"the card reports {baseline} for a {weights}-byte artefact: the weights are not "
            "resident, so nothing below measures what it claims to"
        )

        for index in range(4):
            passages = (f"passage a {index}", f"passage b {index}")
            await runner.rerank(*_request(f"query {index}", passages, f"s{index}"))

        after = _device_bytes(pid)
        assert after is not None
        reserved = int((await runner.stats()).kv_bytes_used)
        actually_took = after - baseline

        assert actually_took <= reserved, (
            f"admitting 4 requests took {actually_took} device bytes; the ledger reserved "
            f"{reserved}. Under-reserving is the direction that ends in an out-of-memory kill — "
            "re-measure the rerank manifest's coefficients rather than widening this."
        )
    finally:
        await runner.aclose()
        await transport.aclose()


async def test_releasing_returns_the_working_set() -> None:
    runner, transport, profile = _runner(_gguf())
    try:
        unwrap(await runner.load(profile))
        req, ctx = _request("hello", ("world",), "s1")
        await runner.rerank(req, ctx)
        assert int((await runner.stats()).kv_bytes_used) > 0

        await runner.release(req.session)

        stats = await runner.stats()
        assert int(stats.kv_bytes_used) == 0
        assert stats.active_sequences == 0
    finally:
        await runner.aclose()
        await transport.aclose()
