"""The shipped manifests, driven through the real ``ModelManager`` to ``READY``.

`test_shipped_manifests.py` proves the documents parse. This proves they *work*: the real
registry discovers them, the real signature check accepts them, the real budget reserves their
declared weight bytes, the real reconciler compares the runner's report against their claims,
and the alias flips. Everything except the runner itself is production code.

**This is the M4 criterion that has teeth.** *"A second, non-Gemma manifest enables with zero
diff outside `/models`"* is not a statement about YAML validity — it is a statement that model
identity lives in configuration, and the only way to demonstrate it is to enable two genuinely
different models through one unchanged code path. Both tests below call the same helper with
nothing but a different directory name.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.common.result import Err, unwrap
from spark.common.units import Bytes
from spark.interfaces.model_manager import ResidencyState
from spark.models.manifest import ManifestParser, ModelManifest
from spark.models.registry import compute_digest
from tests.fixtures import runners
from tests.unit.test_models_manager import build

MODELS_DIR = Path(__file__).parent.parent.parent / "models"
PARSER = ManifestParser()

GENIUS = "gemma-4-26b-a4b-qat"
PROBE = "null-probe"


def _shipped(name: str) -> tuple[bytes, ModelManifest]:
    raw = (MODELS_DIR / name / "model.yaml").read_bytes()
    return raw, unwrap(PARSER.parse(raw))


async def _enable_shipped(tmp_path: Path, name: str) -> ResidencyState:
    """Enable a shipped manifest with an honest runner built from its own declarations.

    The runner is constructed to agree with the manifest — the same runner kind, the same
    context ceiling, the same weight bytes. That is not making the test easy: it is what an
    *honest* engine does, and the manifest's job is to describe it correctly. A mismatch here
    would mean the manifest describes something no conforming runner could be.
    """
    raw, manifest = _shipped(name)
    digest = compute_digest(raw)
    runner = runners.honest(digest, Bytes(int(manifest.weight_bytes)))
    runner.description = runners.describe_as(
        digest,
        abi=int(manifest.runtime.min_abi),
        kind=manifest.runtime.runner.value,
        modalities=frozenset(manifest.capabilities.modalities),
        max_context=int(manifest.capabilities.max_context),
    )
    harness = await build(tmp_path, manifest=raw, runner=runner)
    unwrap(await harness.manager.enable(harness.digest))
    return harness.state()


@pytest.mark.asyncio
async def test_the_genius_manifest_reaches_ready(tmp_path: Path) -> None:
    """The product model, through the whole residency path.

    Notably this exercises the forbidden-flags gate against a **real** argv: the genius resolves
    to a full llama.cpp command line, and the first end-to-end run of this manifest was refused
    because it forbade `-fa` while the resolver emits `-fa on`. Reaching READY is the assertion
    that no such contradiction remains.
    """
    assert await _enable_shipped(tmp_path, GENIUS) is ResidencyState.READY


@pytest.mark.asyncio
async def test_the_probe_manifest_reaches_ready_with_no_source_change(tmp_path: Path) -> None:
    """The M4 criterion. Same helper, same production code, different directory.

    The probe differs from the genius in runner kind, attention, tier, architecture, modality
    set, language set, context size and forbidden flags. If any of those required a branch in
    Python, this test could not share a code path with the one above.
    """
    assert await _enable_shipped(tmp_path, PROBE) is ResidencyState.READY


@pytest.mark.asyncio
async def test_a_runner_that_disagrees_with_the_shipped_manifest_is_quarantined(
    tmp_path: Path,
) -> None:
    """The reconciler is what makes the manifest's claims load-bearing rather than decorative.

    Same manifest, same everything — except the runner reports a different family. The model
    must be refused, because a runner that loaded whatever it was handed means the capabilities
    the router then trusts belong to the wrong model.
    """
    raw, manifest = _shipped(GENIUS)
    digest = compute_digest(raw)
    runner = runners.honest(digest, Bytes(int(manifest.weight_bytes)))
    runner.description = runners.describe_as(
        digest,
        abi=int(manifest.runtime.min_abi),
        kind="vllm",  # the manifest says llamacpp
        modalities=frozenset(manifest.capabilities.modalities),
        max_context=int(manifest.capabilities.max_context),
    )
    harness = await build(tmp_path, manifest=raw, runner=runner)

    outcome = await harness.manager.enable(harness.digest)

    assert isinstance(outcome, Err)
    assert harness.state() is ResidencyState.QUARANTINED


@pytest.mark.asyncio
async def test_the_genius_weight_reservation_matches_its_declaration(tmp_path: Path) -> None:
    """The declared bytes are what the budget actually withholds.

    `weight_bytes` is reconciled against what the runner reports at load, so a wrong value
    either quarantines a healthy model or withholds memory nothing uses. Asserting the ledger
    ties the manifest number to a real reservation rather than to a parsed field.
    """
    raw, manifest = _shipped(GENIUS)
    digest = compute_digest(raw)
    runner = runners.honest(digest, Bytes(int(manifest.weight_bytes)))
    runner.description = runners.describe_as(
        digest,
        abi=int(manifest.runtime.min_abi),
        kind=manifest.runtime.runner.value,
        modalities=frozenset(manifest.capabilities.modalities),
        max_context=int(manifest.capabilities.max_context),
    )
    harness = await build(tmp_path, manifest=raw, runner=runner)
    unwrap(await harness.manager.enable(harness.digest))

    assert int(harness.weights_held()) == int(manifest.weight_bytes)
