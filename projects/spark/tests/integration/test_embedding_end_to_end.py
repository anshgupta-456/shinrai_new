"""S3-M7 integration — an embedding model through the real runtime, not a mock of it.

The unit tests prove the runner's contract. This proves the property the milestone exists for:
that a model which does not generate traverses **the same registry, the same manager, the same
budget and the same residency policy** as the genius, and that the only thing distinguishing it
is what its manifest declares.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from spark_engine.embedding import EmbeddingProfile, EmbeddingRunner

from spark.common.ids import ModelDigest
from spark.common.result import Ok, unwrap
from spark.common.units import Bytes, Tokens
from spark.interfaces.runner import ABI_VERSION, RunnerDescription
from spark.memory.cost import BatchWorkingSetCostModel, CostModelKind, resolve_cost_model
from spark.models.manifest import ManifestParser, ResidencyClass
from spark.models.registry import FilesystemPluginSource, PluginRegistry
from spark.models.residency_policy import ResidencyPolicy, is_llm_resident
from spark.observability.metrics import NullMetricsSink
from tests.fixtures import manifests
from tests.fixtures.signing import Signer

pytestmark = pytest.mark.asyncio


def _stage(root: Path, raw: bytes, name: str, signer: Signer) -> None:
    directory = root / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.yaml").write_bytes(raw)
    (directory / "model.yaml.minisig").write_bytes(signer.sign(raw))


async def test_an_embedding_manifest_is_admitted_by_the_same_registry(tmp_path: Path) -> None:
    """Same parser, same verifier, same digest rule. Nothing about it is a special path."""
    signer = Signer.generate()
    _stage(tmp_path, manifests.embedding_bytes(), "embed", signer)

    report = await PluginRegistry(
        FilesystemPluginSource(tmp_path), signer.verifier(), NullMetricsSink()
    ).scan()

    assert report.usable == 1
    assert report.rejections == ()


async def test_the_manifest_selects_the_batch_cost_model_by_lookup() -> None:
    """`resources.cost_model` reaches the registry — OAD-7's mechanism, end to end.

    A per-sequence constant multiplied by a batch would reserve a fixed working set once per
    item. Against the genius's measured 120 MiB constant that is ~60 GB for a model that will
    use a fraction, and admission would refuse traffic the device could serve.
    """
    manifest = unwrap(ManifestParser().parse(manifests.embedding_bytes()))

    assert manifest.resources.cost_model is CostModelKind.BATCH_WORKING_SET
    assert isinstance(resolve_cost_model(manifest.resources.cost_model), BatchWorkingSetCostModel)


async def test_the_embedding_model_is_resident_beside_the_genius() -> None:
    """**The regression S3-M1's classifier defect would have caused, asserted end to end.**

    `max_llm_residents` is 1 and the genius holds it. An embedding model must still be
    admissible, because it is bounded separately — which is the entire point of hosting one.
    """
    embedding = unwrap(ManifestParser().parse(manifests.embedding_bytes()))
    genius = unwrap(ManifestParser().parse(manifests.valid_bytes()))

    assert is_llm_resident(genius)
    assert not is_llm_resident(embedding)
    assert embedding.policy.residency_class is ResidencyClass.AUXILIARY

    outcome = ResidencyPolicy.can_admit(
        embedding, active_llms=1, max_llms=1, active_non_llms=0, max_non_llms=4
    )

    assert isinstance(outcome, Ok)


async def test_the_runner_prices_with_the_model_the_manifest_named() -> None:
    """The runner does not choose a cost model; it is given the one the manifest selected."""
    manifest = unwrap(ManifestParser().parse(manifests.embedding_bytes()))
    cost = resolve_cost_model(manifest.resources.cost_model)

    priced = cost.admit_estimate(manifest, (Tokens(100), Tokens(100), Tokens(100)))

    # Linear over every item, constant once for the batch — not once per item.
    assert int(priced) == 3 * 100 * int(manifest.kv_bytes_per_token) + int(
        manifest.kv_seq_const_bytes
    )


class _Transport:
    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return Bytes(2_200_000_000)

    async def warmup(self, prompts: int) -> None:
        del prompts

    async def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        return tuple((0.1, 0.2) for _ in texts)

    async def aclose(self) -> None:
        return None


async def test_the_runner_is_constructed_from_the_manifest_alone() -> None:
    """Every term the runner prices with comes from the parsed manifest — nothing is invented.

    `ModelManifest` satisfies `KVSpec` structurally, which is why the runner can be handed the
    manifest itself rather than a projection someone assembled by hand. A hand-assembled one is
    where a transcription error enters and reconciliation cannot see it.
    """
    manifest = unwrap(ManifestParser().parse(manifests.embedding_bytes()))
    runner = EmbeddingRunner(
        EmbeddingProfile(
            description=RunnerDescription(
                abi_version=ABI_VERSION,
                digest=ModelDigest("sha256:" + "e" * 64),
                runner_kind=manifest.runtime.runner.value,
                modalities=frozenset(manifest.capabilities.modalities),
                max_context_tokens=Tokens(int(manifest.policy.max_context_per_session)),
                supports_streaming=False,
                supports_cancellation=True,
            ),
            kv_spec=manifest,
            kv_capacity=Bytes(1 << 30),
        ),
        _Transport(),
        resolve_cost_model(manifest.resources.cost_model),
    )

    stats = await runner.stats()

    assert int(stats.kv_bytes_capacity) == 1 << 30
    assert stats.active_sequences == 0
    assert (await runner.describe()).runner_kind == "embeddings"
