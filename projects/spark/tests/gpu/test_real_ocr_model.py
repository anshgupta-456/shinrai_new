"""S3-M12 hardware gate — a real OCR-kind runner on a real device.

Architectural proof: ``ExecuteKind.OCR`` + ``RunnerKind.OCR`` through load, execute, and
≤5 % device reconciliation. Skipped when no weights are staged.

    SPARKGATE_OCR_GGUF=/path/to/model.gguf gpurun -g 1 uv run pytest -m gpu \\
        tests/gpu/test_real_ocr_model.py -v
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Final

import pytest
from spark_engine.ocr import OcrProfile, OcrRunner
from spark_engine.ocr_transport import SubprocessOcrTransport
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
    FinishReason,
    LoadProfile,
    Modality,
    RunnerDescription,
)
from spark.memory.cost import resolve_cost_model
from spark.models.manifest import ManifestParser

MODEL_ENV: Final = "SPARKGATE_OCR_GGUF"
SERVER_ENV: Final = "SPARKGATE_OCR_SERVER"
PORT_ENV: Final = "SPARKGATE_OCR_PORT"
_DEFAULT_PORT: Final = "8139"

DIGEST: Final = ModelDigest("sha256:" + "c" * 64)
TOLERANCE: Final = 0.05

pytestmark = pytest.mark.gpu


def _gguf() -> Path:
    raw = os.environ.get(MODEL_ENV)
    if not raw:
        pytest.skip(f"{MODEL_ENV} is unset: no OCR-kind weights staged on this machine.")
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
    pytest.skip(f"no OCR server found; point {SERVER_ENV} at one.")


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


def _runner(gguf: Path) -> tuple[OcrRunner, SubprocessOcrTransport, LoadProfile]:
    manifest = unwrap(ManifestParser().parse(manifests.ocr_bytes()))
    transport = SubprocessOcrTransport()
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
            kv_spec=manifest,
            kv_capacity=Bytes(1 << 30),
        ),
        transport,
        resolve_cost_model(manifest.resources.cost_model),
    )
    profile = LoadProfile(
        digest=DIGEST,
        max_context_tokens=Tokens(4096),
        kv_pool_bytes=Bytes(1 << 30),
        lease=LeaseId("L"),
        fence=1,
        engine_args=(
            _server(),
            "-m",
            str(gguf),
            "--embedding",
            "--pooling",
            "cls",
            "--host",
            "127.0.0.1",
            "--port",
            _port(),
            "-c",
            "2048",
            "-np",
            "1",
            "-ngl",
            "999",
        ),
        runner_kind="ocr",
        modalities=(Modality.TEXT, Modality.VISION),
        kv_bytes_per_token=manifest.kv_bytes_per_token,
        kv_seq_const_bytes=manifest.kv_seq_const_bytes,
    )
    return runner, transport, profile


def _request(text: str, session: str) -> tuple[ExecuteRequest, RequestContext]:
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
            kind=ExecuteKind.OCR,
            model=DIGEST,
            session=SessionId(session),
            prompt=text,
            est_prompt_tokens=Tokens(max(1, len(text) // 4)),
            max_output_tokens=Tokens(32),
        ),
        ctx,
    )


@pytest.mark.asyncio
async def test_a_real_ocr_kind_loads_and_measures_itself() -> None:
    runner, transport, profile = _runner(_gguf())
    try:
        result = unwrap(await runner.load(profile))
        assert int(result.actual_bytes) > 0
    finally:
        await runner.aclose()
        await transport.aclose()


@pytest.mark.asyncio
async def test_ocr_execute_returns_non_empty_text() -> None:
    runner, transport, profile = _runner(_gguf())
    try:
        unwrap(await runner.load(profile))
        first = [c async for c in runner.execute(*_request("HELLO DOCUMENT", "s1"))]
        second = [c async for c in runner.execute(*_request("OTHER DOCUMENT", "s2"))]
        assert first and first[-1].finish is FinishReason.STOP
        assert any(c.text.startswith("ocr ") for c in first)
        # Input-dependent: a constant stub cannot pass.
        assert "".join(c.text for c in first) != "".join(c.text for c in second)
    finally:
        await runner.aclose()
        await transport.aclose()


@pytest.mark.asyncio
async def test_ocr_reconciles_against_the_device_within_five_percent() -> None:
    """M5b bar: weights are resident; device attribution is not below the artefact.

    Same direction as the embedding gate: process floor means device >= file size, not equality.
    Under-attribution (device < weights * (1 - 5%)) means the weights are not on the card.
    """
    runner, transport, profile = _runner(_gguf())
    try:
        weights = int(unwrap(await runner.load(profile)).actual_bytes)
        pid = transport.pid
        assert pid is not None
        device = _device_bytes(pid)
        if device is None:
            pytest.skip(f"nvidia-smi does not report pid {pid}")
        assert device >= weights * (1 - TOLERANCE), (
            f"device={device} measured={weights}: weights not resident within {TOLERANCE}"
        )
    finally:
        await runner.aclose()
        await transport.aclose()
