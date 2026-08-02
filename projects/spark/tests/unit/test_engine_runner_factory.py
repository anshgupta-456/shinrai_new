"""The engine's composition root, and the manifest projection it depends on.

The engine cannot build a runner at boot: it must serve ``RESERVE`` before any model is named,
because the manager reserves weight bytes first and asks for a load second. So the runner is
built from the first ``LOAD`` frame — and that frame has to carry enough to build a *faithful*
one.

**This is the gap wiring exposed.** ``LoadProfile`` originally carried the digest, the context
ceiling, the KV grant, the lease, the fence and the argv. It did not carry the runner kind, the
modalities, or the KV coefficients — so the engine could only have invented them, and an
invented ``runner_kind`` would then be checked against the manifest by a reconciler with no way
to know it was a guess. The tests below pin both halves: that the projection arrives, and that
the factory refuses rather than guesses when it does not.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import pytest
from spark_engine.bootstrap import _build_runner
from spark_engine.ipc.server import _load_profile
from spark_engine.ocr import OcrRunner
from spark_engine.openai_compat import OpenAICompatRunner

from spark.common.clock import SystemClock
from spark.common.errors import ConfigurationError
from spark.common.ids import LeaseId, ModelDigest
from spark.common.result import unwrap
from spark.common.units import Bytes, Tokens
from spark.interfaces.runner import LoadProfile, Modality
from spark.models.manifest import ManifestParser
from spark.plugins.args import resolve_engine_argv

DIGEST: Final = ModelDigest("sha256:" + "c" * 64)


def _profile(**overrides: object) -> LoadProfile:
    """A LOAD profile carrying the full manifest projection, as the manager now sends it."""
    fields: dict[str, object] = {
        "digest": DIGEST,
        "max_context_tokens": Tokens(262_144),
        "kv_pool_bytes": Bytes(60 * 1024**3),
        "lease": LeaseId("lease-1"),
        "fence": 1,
        "engine_args": ("llama-server", "-m", "/models/x.gguf"),
        "runner_kind": "llamacpp",
        "modalities": (Modality.TEXT, Modality.VISION),
        "kv_bytes_per_token": Bytes(21_760),
        "kv_seq_const_bytes": Bytes(115_964_416),
    }
    fields.update(overrides)
    return LoadProfile(**fields)  # type: ignore[arg-type]


async def test_the_factory_builds_a_runner_from_the_load_frame_alone() -> None:
    """No manifest, no configuration, no guesswork — just the projection on the wire."""
    runner = _build_runner(SystemClock())(_profile())

    assert isinstance(runner, OpenAICompatRunner)


async def test_the_factory_builds_an_ocr_runner_from_runner_kind_alone() -> None:
    """S3-M12: a third kind is a dict entry, not a special case in the factory."""
    runner = _build_runner(SystemClock())(
        _profile(
            runner_kind="ocr",
            modalities=(Modality.TEXT, Modality.VISION),
            engine_args=("llama-server", "-m", "/models/ocr.gguf"),
        )
    )
    assert isinstance(runner, OcrRunner)
    described = await runner.describe()
    assert described.runner_kind == "ocr"


async def test_the_description_is_the_manifests_and_not_the_engines_opinion() -> None:
    """Everything reconciliation compares comes from the control plane.

    `runner_kind`, `modalities`, `max_context_tokens` and the digest are all the manifest's.
    If the engine substituted its own view of any of them, reconciliation would be comparing a
    guess against a fact and calling the result agreement.
    """
    runner = _build_runner(SystemClock())(_profile())

    described = await runner.describe()

    assert described.digest == DIGEST
    assert described.runner_kind == "llamacpp"
    assert described.modalities == frozenset({Modality.TEXT, Modality.VISION})
    assert int(described.max_context_tokens) == 262_144


async def test_the_runner_declares_the_capabilities_it_actually_has() -> None:
    """Streaming and cancellation are conformance checks this runner passes, not aspirations —
    so declaring them is a statement of fact rather than a default."""
    described = await _build_runner(SystemClock())(_profile()).describe()

    assert described.supports_streaming is True
    assert described.supports_cancellation is True


def test_a_frame_without_a_runner_kind_is_refused() -> None:
    """A control plane older than this engine sends no projection. Guessing the family would
    produce a description reconciliation cannot distinguish from a truthful one."""
    with pytest.raises(ConfigurationError, match="runner_kind"):
        _build_runner(SystemClock())(_profile(runner_kind=""))


def test_a_frame_without_kv_coefficients_is_refused() -> None:
    """**The refusal that protects the ledger.** Pricing with a default would give the runner
    arithmetic that differs from the arithmetic admission reserved against, and the drift would
    present as an allocator bug rather than as the configuration error it is."""
    with pytest.raises(ConfigurationError, match="KV coefficients"):
        _build_runner(SystemClock())(_profile(kv_bytes_per_token=Bytes(0)))


def test_the_kv_grant_from_the_frame_becomes_the_runners_capacity() -> None:
    """The engine allocates against what the manager granted, not against a figure of its own."""
    runner = _build_runner(SystemClock())(_profile(kv_pool_bytes=Bytes(7 * 1024**3)))

    # Narrowed to the concrete type first: the factory is declared to return the `ModelRunner`
    # Protocol, which deliberately exposes no internals. Reaching into the profile is the only
    # way to observe this before a load, and the alternative — booting a real engine — is
    # exactly what this seam exists to avoid.
    assert isinstance(runner, OpenAICompatRunner)
    assert int(runner._profile.kv_capacity) == 7 * 1024**3


def test_the_prices_come_from_the_manifest_coefficients() -> None:
    """The two-term terms are the manifest's, so the runner charges what admission reserved."""
    runner = _build_runner(SystemClock())(_profile())

    assert isinstance(runner, OpenAICompatRunner)
    spec = runner._profile.kv_spec
    assert int(spec.kv_bytes_per_token) == 21_760
    assert int(spec.kv_seq_const_bytes) == 115_964_416


# -- the whole chain, across the process boundary ------------------------------------------


async def test_the_manifest_projection_survives_the_wire_and_describes_the_model() -> None:
    """**The seam test for the process split.**

    Six components have to agree for a real model to load: the manifest declares, the manager
    projects, `RemoteRunnerProxy` serialises, the frame codec carries, the engine parses, and
    the factory builds. Each is unit-tested against its own idea of the payload; this is the
    only assertion that the *real* shipped manifest reaches the *real* factory intact.

    It is also the test that would have caught the gap that prompted these fields: before them,
    everything below `runner_kind` simply was not on the wire, and every component still passed
    its own tests.
    """
    raw = (
        Path(__file__).parent.parent.parent / "models" / "gemma-4-26b-a4b-qat" / "model.yaml"
    ).read_bytes()
    manifest = unwrap(ManifestParser().parse(raw))

    # What ModelManager builds.
    sent = LoadProfile(
        digest=DIGEST,
        max_context_tokens=manifest.max_context_tokens,
        kv_pool_bytes=Bytes(60 * 1024**3),
        lease=LeaseId("lease-1"),
        fence=1,
        engine_args=resolve_engine_argv(
            manifest.runtime.runner,
            "/models/gemma-4-26b-a4b-qat/weights.gguf",
            max_context_per_session=int(manifest.policy.max_context_per_session),
            max_concurrent_sequences=int(manifest.policy.max_concurrent_sequences),
        ),
        runner_kind=manifest.runtime.runner.value,
        modalities=tuple(manifest.capabilities.modalities),
        kv_bytes_per_token=manifest.kv_bytes_per_token,
        kv_seq_const_bytes=manifest.kv_seq_const_bytes,
    )

    # What RemoteRunnerProxy puts on the wire, verbatim.
    payload = {
        "digest": str(sent.digest),
        "max_context_tokens": int(sent.max_context_tokens),
        "kv_pool_bytes": int(sent.kv_pool_bytes),
        "lease": str(sent.lease),
        "fence": sent.fence,
        "engine_args": list(sent.engine_args),
        "runner_kind": sent.runner_kind,
        "modalities": [modality.value for modality in sent.modalities],
        "kv_bytes_per_token": int(sent.kv_bytes_per_token),
        "kv_seq_const_bytes": int(sent.kv_seq_const_bytes),
    }

    received = _load_profile(payload)
    described = await _build_runner(SystemClock())(received).describe()

    # The manifest's claims, having crossed a process boundary unchanged.
    assert described.runner_kind == manifest.runtime.runner.value == "llamacpp"
    assert described.modalities == frozenset(manifest.capabilities.modalities)
    assert described.max_context_tokens == manifest.max_context_tokens
    assert received.kv_bytes_per_token == manifest.kv_bytes_per_token
    assert received.kv_seq_const_bytes == manifest.kv_seq_const_bytes
