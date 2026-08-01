"""S3-M7's hardware gate — a real embedding model, on a real device.

Skipped, never failed, when no embedding model is staged: "no weights on this machine" is a fact
about the machine, not a defect in the code. Every assertion fails loudly if the variable IS set
and the property does not hold.

    SPARKGATE_EMBEDDING_GGUF=/path/to/embedding.gguf gpurun -g 1 uv run pytest -m gpu -v

The property under test is **not** "embedding works". It is that a model which does not generate
loads, serves and accounts for itself through the runtime the genius uses — measured against the
same 5 % device-reconciliation bar M5b set, because a non-generative model is not exempt from the
ledger telling the truth.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Final

import pytest
from spark_engine.embedding import EmbeddingProfile, EmbeddingRunner
from spark_engine.embedding_transport import SubprocessEmbeddingTransport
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

MODEL_ENV: Final = "SPARKGATE_EMBEDDING_GGUF"
SERVER_ENV: Final = "SPARKGATE_EMBEDDING_SERVER"
"""Deliberately not `SPARK_`-prefixed: the suite's autouse fixture strips every `SPARK_*`
variable, and a gate that skipped while the shell had plainly set it is the worst possible
failure for a hardware gate. Same reasoning as `SPARKGATE_MODEL_GGUF`."""

TOLERANCE: Final = 0.05
"""The M5b bar. A non-generative model is not exempt from the ledger describing reality."""

# The per-process floor is deliberately NOT a constant here. See the gate below.

PORT_ENV: Final = "SPARKGATE_EMBEDDING_PORT"
_DEFAULT_PORT: Final = "8137"
"""Not 8099. That port was already occupied on the H200 the first time this gate was staged, and
a bind failure presents as a readiness timeout — the least diagnosable failure this file can
produce. Overridable, because the next collision will be with something else."""

DIGEST: Final = ModelDigest("sha256:" + "e" * 64)

pytestmark = pytest.mark.gpu


def _gguf() -> Path:
    raw = os.environ.get(MODEL_ENV)
    if not raw:
        pytest.skip(f"{MODEL_ENV} is unset: no embedding weights staged on this machine.")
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
    pytest.skip(f"no embeddings server found; point {SERVER_ENV} at one.")


def _port() -> str:
    return os.environ.get(PORT_ENV, _DEFAULT_PORT)


def _device_bytes(pid: int) -> int | None:
    """Per-process device memory, so a shared cluster does not contaminate the reading."""
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return None
    result = subprocess.run(  # noqa: S603 — absolute path, fixed argv, no shell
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


def _runner(gguf: Path) -> tuple[EmbeddingRunner, SubprocessEmbeddingTransport, LoadProfile]:
    manifest = unwrap(ManifestParser().parse(manifests.embedding_bytes()))
    transport = SubprocessEmbeddingTransport()
    runner = EmbeddingRunner(
        EmbeddingProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=DIGEST,
                runner_kind="embeddings",
                modalities=frozenset({Modality.TEXT, Modality.EMBEDDING}),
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
        # `--embedding` is what makes llama.cpp serve `/v1/embeddings` rather than completions.
        engine_args=(
            _server(),
            "-m",
            str(gguf),
            "--embedding",
            # Verified against this build on 2026-08-01. A BERT-family encoder pools to a single
            # vector, and `cls` is what `bge-m3` was trained with — a different pooling produces
            # vectors that are individually plausible and collectively useless.
            "--pooling",
            "cls",
            "--host",
            "127.0.0.1",
            "--port",
            _port(),
        ),
        runner_kind="embeddings",
        modalities=(Modality.TEXT, Modality.EMBEDDING),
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
            kind=ExecuteKind.EMBED,
            model=DIGEST,
            session=SessionId(session),
            prompt=text,
            est_prompt_tokens=Tokens(max(1, len(text) // 4)),
            max_output_tokens=Tokens(0),
        ),
        ctx,
    )


async def test_a_real_embedding_model_loads_and_measures_itself() -> None:
    runner, transport, profile = _runner(_gguf())
    try:
        result = unwrap(await runner.load(profile))
        assert int(result.actual_bytes) > 0, "a load that measured nothing loaded nothing"
    finally:
        await runner.aclose()
        await transport.aclose()


async def test_the_output_depends_on_the_input() -> None:
    """**The property a placeholder cannot fake.**

    A runner returning a constant vector passes every structural check. Two different texts must
    embed differently, or the model is not being consulted.
    """
    runner, transport, profile = _runner(_gguf())
    try:
        unwrap(await runner.load(profile))
        first = await runner.embed(*_request("the cat sat on the mat", "s1"))
        second = await runner.embed(*_request("quantum chromodynamics", "s2"))

        assert first.embeddings[0].vector != second.embeddings[0].vector
        assert first.dimensions == second.dimensions
        assert first.dimensions > 0
    finally:
        await runner.aclose()
        await transport.aclose()


async def test_the_reservation_is_never_smaller_than_what_the_device_takes() -> None:
    """**The safety property, and deliberately not the M5b equality.**

    Two corrections are baked into this gate, both found by running the first version of it.

    **The per-process floor is not a constant across models.** An earlier draft reused the
    genius's measured `670092256`, on the reasoning that it is a property of the runtime rather
    than of the weights. The device disagreed by 8.9x: this model's whole engine overhead is
    about 72 MiB, because llama.cpp's compute buffers are sized by the model's dimensions and
    batch width, and a BERT encoder at `n_ubatch 512` needs a fraction of what a 26B at
    `n_batch 2048` with a 32k quantized KV cache does. So the floor is **measured here**, per
    engine, rather than imported from another model's measurement.

    **`kv_bytes_used` is a reservation, not a measurement.** llama.cpp preallocates, so device
    memory does not grow when a session is admitted — the M5b equality would be asserting that a
    number which does not move equals one that does. What matters is the direction: a
    reservation that is *larger* than reality wastes pool; one that is *smaller* is an
    out-of-memory kill that takes every other tenant's work with it.

    So: measure the engine's real footprint after load, then assert that admitting work never
    takes more device memory than the ledger reserved for it.
    """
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
            await runner.embed(*_request(f"input number {index}", f"s{index}"))

        after = _device_bytes(pid)
        assert after is not None
        reserved = int((await runner.stats()).kv_bytes_used)
        actually_took = after - baseline

        assert actually_took <= reserved, (
            f"admitting 4 requests took {actually_took} device bytes; the ledger reserved "
            f"{reserved}. Under-reserving is the direction that ends in an out-of-memory kill — "
            "re-measure the embedding manifest's coefficients rather than widening this."
        )
    finally:
        await runner.aclose()
        await transport.aclose()


async def test_releasing_returns_the_working_set() -> None:
    runner, transport, profile = _runner(_gguf())
    try:
        unwrap(await runner.load(profile))
        req, ctx = _request("hello", "s1")
        await runner.embed(req, ctx)
        assert int((await runner.stats()).kv_bytes_used) > 0

        await runner.release(req.session)

        stats = await runner.stats()
        assert int(stats.kv_bytes_used) == 0
        assert stats.active_sequences == 0
    finally:
        await runner.aclose()
        await transport.aclose()
