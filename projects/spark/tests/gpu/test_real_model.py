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
import subprocess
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
from spark.models.manifest import ManifestParser, ModelManifest, RunnerKind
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

SHIPPED_MANIFEST: Final = (
    Path(__file__).resolve().parents[2] / "models" / "gemma-4-26b-a4b-qat" / "model.yaml"
)
"""The manifest a deployment mounts, parsed by the real parser.

These gates priced against `KVTerms.anchor()` until 2026-07-31, which is the one thing they must
not do now that the terms are measured: the anchors are solved values for a different KV
quantization, so the gate would have gone on proving that the runtime honours numbers nobody
serves. M5b's clause is that the ledger tracks REALITY, and reality is what the manifest carries.
"""

ENGINE_PROCESS_FLOOR_BYTES: Final = 670_092_256
"""Once per engine process, and in no manifest field — deliberately.

CUDA context, cuBLAS workspace and llama.cpp's compute buffers. Every manifest field is charged
per token or per sequence, so a once-per-process cost has no honest home there; it belongs to
`SPARK_ENGINE_RESERVE_BYTES`. Measured on the H200 2026-07-31 by separating the two sweeps in
`scripts/measure_kv_coefficients.sh`: 626052064 at `-np 4` and `-np 8` (identical to the byte),
rising to this figure at `-np 1` — the low-end allocator slack the same script shows at small
`-c`. The `-np 1` value is used here because that is the geometry this gate loads.
"""

LEDGER_DEVICE_TOLERANCE: Final = 0.05
"""The phase-2 design's figure: *"agree within 5 %"*. The measured terms reproduce the device
exactly, so this is headroom for allocator drift between llama.cpp builds, not slack the current
numbers need."""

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


def _shipped_manifest() -> ModelManifest:
    return unwrap(ManifestParser().parse(SHIPPED_MANIFEST.read_bytes()))


def _shipped_kv_terms() -> KVTerms:
    """The measured coefficients, straight from the document a deployment mounts."""
    manifest = _shipped_manifest()
    return KVTerms(
        kv_bytes_per_token=manifest.kv_bytes_per_token,
        kv_seq_const_bytes=manifest.kv_seq_const_bytes,
    )


def _require_the_manifests_own_artefact(gguf: Path) -> None:
    """Skip unless the staged weights are the ones the manifest describes.

    `SubprocessTransport.measure_weights` is the artefact's size on disk, and `weight_bytes` was
    recorded from exactly that — so this is an identity check, not an approximation. It guards
    only the gate that compares priced bytes against the card: those numbers are this model's,
    and asserting them against a different artefact would fail for a reason that has nothing to
    do with the property under test. The other gates ask questions any model can answer.
    """
    declared = int(_shipped_manifest().weight_bytes)
    actual = gguf.stat().st_size
    if actual != declared:
        pytest.skip(
            f"{gguf.name} is {actual} bytes; the shipped manifest describes {declared}. "
            "This gate prices against that manifest's measured coefficients."
        )


def _engine_device_bytes(pid: int) -> int | None:
    """Per-process device memory for `pid`, in bytes, or `None` if it is not visible.

    Per-process rather than per-device on purpose: on a shared cluster the device total moves
    when somebody else's job does, and a gate that reads it would fail for reasons that are not
    about this code. `None` — a skip — rather than 0 when the process is absent from the table,
    because "the query returned nothing" and "the process holds no memory" are different facts
    and only one of them is a defect.
    """
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return None
    try:
        result = subprocess.run(  # noqa: S603 — absolute path, fixed argv, no shell, no input
            [smi, "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None

    for line in result.stdout.splitlines():
        reported, _, used = line.partition(",")
        if reported.strip() == str(pid) and used.strip().isdigit():
            return int(used.strip()) * 1024 * 1024  # nvidia-smi reports MiB under `nounits`
    return None


async def _runner(gguf: Path) -> AsyncIterator[OpenAICompatRunner]:
    """The common case: a runner alone, at the small context the M4/M6/M9 gates want."""
    async for runner, _ in _runner_and_transport(gguf):
        yield runner


async def _runner_and_transport(
    gguf: Path,
    *,
    max_context: int = 2048,
    slots: int = 1,
) -> AsyncIterator[tuple[OpenAICompatRunner, SubprocessTransport]]:
    """A real runner over a real `llama-server`, torn down whatever happens.

    The argv is the **production** one, resolved by the same function the manager uses — so
    this exercises the flags the FA/KV finding turned up rather than a convenient subset. A
    small context and one slot keep the load quick; the flags that matter are unchanged.

    The transport comes back too because one gate needs the engine's PID to attribute device
    memory to it. Every other gate takes `_runner` and never sees it.
    """
    resolved = resolve_engine_argv(
        RunnerKind.LLAMACPP,
        str(gguf),
        max_context_per_session=max_context,
        max_concurrent_sequences=slots,
    )
    # argv[0] only. Every flag after it is the production one, so the FA/KV combination this
    # project depends on is exercised rather than a convenient subset.
    argv = (_server(), *resolved[1:])
    terms = _shipped_kv_terms()
    transport = SubprocessTransport()
    runner = OpenAICompatRunner(
        RunnerProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=DIGEST,
                runner_kind=RunnerKind.LLAMACPP.value,
                modalities=frozenset({Modality.TEXT}),
                max_context_tokens=Tokens(max_context),
                supports_streaming=True,
                supports_cancellation=True,
            ),
            kv_spec=terms,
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
                    max_context_tokens=Tokens(max_context),
                    kv_pool_bytes=KV_POOL,
                    lease=LeaseId("gate-lease"),
                    fence=1,
                    engine_args=argv,
                    runner_kind=RunnerKind.LLAMACPP.value,
                    modalities=(Modality.TEXT,),
                    kv_bytes_per_token=terms.kv_bytes_per_token,
                    kv_seq_const_bytes=terms.kv_seq_const_bytes,
                )
            )
        )
        yield runner, transport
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


# -- M5b: the ledger versus the device ------------------------------------------------------


async def test_the_priced_ledger_agrees_with_the_card_within_five_percent() -> None:
    """**M5b's last clause.** *"A ledger that describes memory it did not allocate is the failure
    this milestone exists to detect."*

    The obvious shape of this test is wrong, and the reason is worth stating so nobody rewrites
    it into the obvious shape. You cannot run N requests and watch device memory climb with the
    ledger: llama.cpp allocates its ENTIRE KV cache at startup from `-c` and `-np`. Sessions
    hand out slices of memory the card already gave up, so the device reading does not move when
    a sequence is admitted, and a delta-based test would assert 0 ≈ several hundred megabytes and
    "fail" against an engine behaving correctly.

    What is checkable is the thing the budget actually depends on: that what the manifest PRICES
    for a load equals what that load really took. So this loads at a geometry inside the range
    the coefficients were fitted over, then reconstructs the card's own reading from the manifest
    plus the recorded process floor. It fails on a wrong coefficient, a wrong floor, a
    quantization the resolver stopped emitting, and on a llama.cpp whose allocation granularity
    moved under the pinned commit — which is exactly the set of things that silently invalidate
    a budget.

    `-c 32768 -np 1` is deliberate: 2048 is below the range that was swept, where a fixed
    allocator floor still dominates and the fit is not exact.
    """
    gguf = _gguf()
    _require_the_manifests_own_artefact(gguf)

    async for runner, transport in _runner_and_transport(gguf, max_context=32_768, slots=1):
        pid = transport.pid
        assert pid is not None, "the engine reached READY, so its process must still be running"

        # Serve one real request first. Readiness alone would let this gate pass against an
        # engine that allocated its cache and then could not decode, which is the failure a
        # memory reading looks identical under.
        req, ctx = _request("Say hello.", "ses-ledger", max_output=8)
        assert (await _drain(runner.execute(req, ctx)))[-1].finish is not None
        await runner.release(req.session)

        observed = _engine_device_bytes(pid)
        if observed is None:
            pytest.skip(
                f"nvidia-smi does not report pid {pid}. Outside a GPU allocation NVML is "
                "permission-gated on some hosts, and an unattributable reading is not a result."
            )

        priced = int(TwoTermKVCostModel().admit_estimate(_shipped_kv_terms(), (Tokens(32_768),)))
        expected = int(_shipped_manifest().weight_bytes) + ENGINE_PROCESS_FLOOR_BYTES + priced
        drift = abs(observed - expected) / expected

        assert drift <= LEDGER_DEVICE_TOLERANCE, (
            f"the card reports {observed} bytes for the engine; the manifest prices "
            f"{expected} (weights + process floor + {priced} of KV). That is {drift:.1%} apart, "
            f"over the {LEDGER_DEVICE_TOLERANCE:.0%} the ledger is allowed to drift from the "
            "device. Re-run scripts/measure_kv_coefficients.sh before trusting either number."
        )
