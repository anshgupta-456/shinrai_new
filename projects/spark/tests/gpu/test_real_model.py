"""The gates a placeholder cannot pass. **Run these on hardware; they close M4, M6 and M9.**

Everything else in this suite runs against a fake and proves the *logic* is right. These four
prove the thing that logic was for: that a real model loads, generates text that depends on its
input, frees its memory when interrupted, and leaves nothing behind.

    SPARKGATE_MODEL_GGUF=/path/to/model.gguf gpurun uv run pytest -m gpu -v

Skipped — never failed — when that variable is unset, because "no weights staged on this
machine" is a fact about the machine and not a defect in the code. Every one of them fails
loudly if the variable IS set and the property does not hold.

## Why these assertions and not simpler ones

The temptation is to assert the runner produced output. `EngineRunner` produces output: it
cycles ``("spark", "engine", "runner", "ok")`` forever, and it passes all 19 conformance checks
while doing it. Any gate satisfied by non-empty text is satisfied by a placeholder, which is
precisely how a Phase 2 came to be reported complete against four hardcoded words.

So the assertions here are about properties filler cannot fake:

* **Output depends on input.** Two different prompts must produce different text. A cycling
  constant cannot.
* **KV falls when a generation is abandoned.** Filler holds no KV, so it has nothing to free.
* **Weights are measured, not restated.** The number must come from the artefact.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Final

import pytest
from spark_engine.openai_compat import OpenAICompatRunner, RunnerProfile
from spark_engine.transport import SubprocessTransport

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import LeaseId, ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import unwrap
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    Chunk,
    ExecuteKind,
    ExecuteRequest,
    FinishReason,
    LoadProfile,
    Modality,
    RunnerDescription,
)
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.models.manifest import RunnerKind
from spark.plugins.args import resolve_engine_argv

MODEL_ENV: Final = "SPARKGATE_MODEL_GGUF"
"""Deliberately NOT prefixed `SPARK_` in the way settings are.

`tests/conftest.py` has an autouse fixture that strips every `SPARK_*` variable from the
environment for every test, so a developer's exported settings cannot change what CI sees. That
rule is right and stays — but it silently ate the first version of this variable, and the tests
skipped with "unset" while the shell had plainly set it. A skip that looks like a pass is the
worst possible failure for a hardware gate, so the name was moved out of the fixture's reach
rather than the fixture weakened.

No underscore after `SPARK`, so `startswith("SPARK_")` is False and the fixture leaves it
alone — and for the same reason the settings loader will never mistake it for a field."""
SERVER_ENV: Final = "SPARKGATE_LLAMA_SERVER"
"""Where `llama-server` actually is on this host.

`plugins/args.py` emits a **bare** `llama-server` and relies on PATH, which is correct for the
container — the image installs it at `/opt/llama.cpp/bin` and puts that on PATH — and wrong for
a host where it was built into a checkout. On the H200 it lives at
`~/ansh/llama.cpp/build/bin/llama-server`, which is on nobody's PATH, and the first real run of
these gates failed in one second with `TransportError` for exactly that reason.

So the gate resolves the binary and substitutes argv[0]. That keeps the production argv — every
flag the FA/KV finding turned up — while pointing it at a binary that exists."""

KV_POOL: Final = Bytes(8 * 1024**3)
DIGEST: Final = ModelDigest("sha256:" + "d" * 64)

pytestmark = pytest.mark.gpu


def _gguf() -> Path:
    raw = os.environ.get(MODEL_ENV)
    if not raw:
        pytest.skip(f"{MODEL_ENV} is unset: no weights staged on this machine.")
    path = Path(raw)
    if not path.is_file():
        pytest.skip(f"{MODEL_ENV}={raw} does not exist.")
    return path


def _server() -> str:
    """The `llama-server` to spawn: an explicit override, else PATH, else the known build dir."""
    override = os.environ.get(SERVER_ENV)
    if override:
        if not Path(override).is_file():
            pytest.skip(f"{SERVER_ENV}={override} does not exist.")
        return override

    found = shutil.which("llama-server")
    if found:
        return found

    conventional = Path.home() / "ansh" / "llama.cpp" / "build" / "bin" / "llama-server"
    if conventional.is_file():
        return str(conventional)

    pytest.skip(
        "llama-server is not on PATH and not at ~/ansh/llama.cpp/build/bin/. "
        f"Point {SERVER_ENV} at it."
    )


async def _runner(gguf: Path) -> AsyncIterator[OpenAICompatRunner]:
    """A real runner over a real `llama-server`, torn down whatever happens.

    The argv is the **production** one, resolved by the same function the manager uses — so
    this exercises the flags the FA/KV finding turned up rather than a convenient subset. A
    small context and one slot keep the load quick; the flags that matter are unchanged.
    """
    resolved = resolve_engine_argv(
        RunnerKind.LLAMACPP,
        str(gguf),
        max_context_per_session=2048,
        max_concurrent_sequences=1,
    )
    # argv[0] only. Every flag after it is the production one, so the FA/KV combination this
    # project depends on is exercised rather than a convenient subset.
    argv = (_server(), *resolved[1:])
    transport = SubprocessTransport()
    runner = OpenAICompatRunner(
        RunnerProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=DIGEST,
                runner_kind=RunnerKind.LLAMACPP.value,
                modalities=frozenset({Modality.TEXT}),
                max_context_tokens=Tokens(2048),
                supports_streaming=True,
                supports_cancellation=True,
            ),
            kv_spec=KVTerms.anchor(),
            kv_capacity=KV_POOL,
        ),
        transport,
        SystemClock(),
        TwoTermKVCostModel(),
    )
    try:
        unwrap(
            await runner.load(
                LoadProfile(
                    digest=DIGEST,
                    max_context_tokens=Tokens(2048),
                    kv_pool_bytes=KV_POOL,
                    lease=LeaseId("gate-lease"),
                    fence=1,
                    engine_args=argv,
                    runner_kind=RunnerKind.LLAMACPP.value,
                    modalities=(Modality.TEXT,),
                    kv_bytes_per_token=KVTerms.anchor().kv_bytes_per_token,
                    kv_seq_const_bytes=KVTerms.anchor().kv_seq_const_bytes,
                )
            )
        )
        yield runner
    finally:
        await runner.aclose()


def _request(
    prompt: str, session: str, *, max_output: int = 24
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
            kind=ExecuteKind.GENERATE,
            model=DIGEST,
            session=SessionId(session),
            prompt=prompt,
            est_prompt_tokens=Tokens(16),
            max_output_tokens=Tokens(max_output),
        ),
        ctx,
    )


async def _drain(stream: AsyncIterator[Chunk]) -> list[Chunk]:
    return [chunk async for chunk in stream]


# -- M4: a real model, generating -----------------------------------------------------------


async def test_a_real_model_loads_and_measures_its_own_weights() -> None:
    """**M4's last criterion.** The engine spawns, becomes ready, and reports a measurement.

    ``actual_bytes`` must track the artefact — it is what reconciliation compares against the
    manifest's declaration, and a runner that echoed the declaration back would make that
    comparison meaningless.
    """
    gguf = _gguf()
    async for runner in _runner(gguf):
        stats = await runner.stats()

        assert int(stats.kv_bytes_capacity) > 0, "a loaded runner reports no KV capacity"
        described = await runner.describe()
        assert described.digest == DIGEST

        # **The measurement itself**, which this test is named for and did not check until the
        # 26B run prompted a re-read of it: it asserted only that a load succeeded.
        #
        # `bandwidth_bytes_per_step` is `kv_used + actual_bytes`, and no sequence is live here,
        # so with `kv_used == 0` it *is* `actual_bytes` — observed through the public ABI
        # rather than by reaching into the runner. `actual_bytes` comes from the transport's
        # `measure_weights`, so equality with the artefact on disk is the whole claim:
        # reconciliation compares this figure against the manifest's declaration, and a runner
        # that echoed the declaration back instead would make that comparison meaningless.
        assert int(stats.kv_bytes_used) == 0, "a freshly loaded runner holds no KV"
        assert int(stats.bandwidth_bytes_per_step) == gguf.stat().st_size, (
            "the reported weight footprint does not match the artefact on disk"
        )


async def test_the_output_depends_on_the_input() -> None:
    """**The assertion a placeholder cannot satisfy, and the point of the whole gate.**

    ``EngineRunner`` cycles four constant words and passes every conformance check. Asserting
    non-empty output would therefore pass against it. Two different prompts producing two
    different completions cannot be faked by a constant, which is why this — not "did it emit
    something" — is what proves a model is really behind the ABI.
    """
    gguf = _gguf()
    async for runner in _runner(gguf):
        first = await _drain(runner.execute(*_request("The capital of Japan is", "ses-a")))
        second = await _drain(runner.execute(*_request("2 + 2 =", "ses-b")))

        text_a = "".join(chunk.text for chunk in first)
        text_b = "".join(chunk.text for chunk in second)

        assert text_a.strip(), "the model produced no text at all"
        assert text_b.strip(), "the model produced no text at all"
        assert text_a != text_b, (
            "two different prompts produced identical output — this is what a placeholder "
            f"runner looks like. Got {text_a!r} for both."
        )
        # Every stream ends with exactly one terminal chunk, on real output as on fake.
        for chunks in (first, second):
            finished = [chunk for chunk in chunks if chunk.finish is not None]
            assert len(finished) == 1
            assert chunks[-1].finish in (FinishReason.STOP, FinishReason.LENGTH)


# -- M6-real: KV comes back -----------------------------------------------------------------


async def test_a_cancelled_generation_frees_its_kv_within_a_decode_step() -> None:
    """**M6's one property a fake cannot show**, because a fake holds no KV to free.

    A departed client must not keep a decode slot. The runner closes the transport stream in a
    ``finally``, which drops the HTTP connection, which is how an OpenAI-compatible engine
    learns to stop generating — so cancelling and releasing must return the accounting
    immediately, not at the next TTL sweep.
    """
    gguf = _gguf()
    async for runner in _runner(gguf):
        req, ctx = _request("Write a long story about a river.", "ses-cancel", max_output=512)

        stream = runner.execute(req, ctx)
        assert await anext(aiter(stream)) is not None, "no first token arrived"

        busy = await runner.stats()
        assert int(busy.kv_bytes_used) > 0, "a live sequence occupies no KV"
        assert busy.active_sequences == 1

        ctx.cancel.cancel(CancelReason.CLIENT_GONE)
        tail = await _drain(stream)
        assert tail[-1].finish is FinishReason.CANCELLED

        await runner.release(req.session)
        freed = await runner.stats()

        assert int(freed.kv_bytes_used) == 0, "KV was still held after release"
        assert freed.active_sequences == 0


# -- M9-real: nothing left behind -----------------------------------------------------------


async def test_repeated_generations_leave_nothing_outstanding() -> None:
    """**The exit gate's accounting clause**, against a real engine.

    *"After N such requests, outstanding leases and runner sequences are both zero without the
    TTL sweeper having fired."* Nothing here advances a clock, so a leak cannot be hidden by
    waiting: the assertion is made the instant the last stream closes.
    """
    gguf = _gguf()
    async for runner in _runner(gguf):
        for index in range(5):
            req, ctx = _request(f"Count to {index + 1}.", f"ses-{index}", max_output=16)
            chunks = await _drain(runner.execute(req, ctx))
            assert chunks[-1].finish is not None
            await runner.release(req.session)

        stats = await runner.stats()
        assert int(stats.kv_bytes_used) == 0, f"{int(stats.kv_bytes_used)} bytes still held"
        assert stats.active_sequences == 0, f"{stats.active_sequences} sequences still active"
