"""S3-M10 integration — the real registry, over a real OCI layout, end to end.

The unit tests prove the source reads the format; the contract suite proves both sources behave
alike. This proves the thing those cannot: that a manifest delivered as an OCI artifact reaches
`READY`-eligible state through the **same registry, the same parser and the same verifier** as
one delivered on a mount, and that the security controls fire identically.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.models.registry import FilesystemPluginSource, PluginRegistry
from spark.models.sources.oci import OciPluginSource
from spark.observability.metrics import NullMetricsSink
from tests.fixtures import manifests
from tests.fixtures.oci import build_layout
from tests.fixtures.signing import Signer

pytestmark = pytest.mark.asyncio


def _registry(source: object, signer: Signer, *, require_signatures: bool = True) -> PluginRegistry:
    return PluginRegistry(
        source,  # type: ignore[arg-type]  # both sources satisfy PluginSource structurally
        signer.verifier(),
        NullMetricsSink(),
        require_signatures=require_signatures,
    )


async def test_a_signed_oci_artifact_is_admitted(tmp_path: Path) -> None:
    raw = manifests.valid_bytes()
    signer = Signer.generate()
    build_layout(tmp_path, manifest=raw, signature=signer.sign(raw))

    report = await _registry(OciPluginSource(tmp_path), signer).scan()

    assert report.usable == 1
    assert report.rejections == ()
    assert report.entries[0].signed is True


async def test_the_same_manifest_gets_the_same_digest_from_either_source(
    tmp_path: Path,
) -> None:
    """**The identity property, and the reason it is not obvious.**

    The digest is the hash of the exact manifest bytes, not of the container that carried them.
    If an OCI-delivered artifact hashed differently from the same file on a mount, then moving a
    deployment from one source to the other would silently re-identify every model — aliases
    would break, signatures would not verify, and nothing would say why.
    """
    raw = manifests.valid_bytes()
    signer = Signer.generate()

    directory = tmp_path / "fs" / "genius"
    directory.mkdir(parents=True)
    (directory / "model.yaml").write_bytes(raw)
    (directory / "model.yaml.minisig").write_bytes(signer.sign(raw))
    build_layout(tmp_path / "oci", manifest=raw, signature=signer.sign(raw))

    from_fs = await _registry(FilesystemPluginSource(tmp_path / "fs"), signer).scan()
    from_oci = await _registry(OciPluginSource(tmp_path / "oci"), signer).scan()

    assert from_fs.entries[0].digest == from_oci.entries[0].digest


async def test_an_unsigned_oci_artifact_is_refused_under_production_rules(
    tmp_path: Path,
) -> None:
    """The signature gate is the registry's, not the source's — so it fires identically here.

    The Phase 3 design said verification would *"differ by source — cosign for OCI, minisign for
    filesystem"*. It does not and cannot: `PluginSource` interprets nothing, and the verifier is
    a separate collaborator. This test is what makes that concrete rather than asserted.
    """
    raw = manifests.valid_bytes()
    signer = Signer.generate()
    build_layout(tmp_path, manifest=raw, signature=None)

    report = await _registry(OciPluginSource(tmp_path), signer).scan()

    assert report.usable == 0
    assert report.rejections != ()


async def test_an_artifact_signed_by_the_wrong_key_is_refused(tmp_path: Path) -> None:
    raw = manifests.valid_bytes()
    trusted = Signer.generate()
    attacker = Signer.generate()
    build_layout(tmp_path, manifest=raw, signature=attacker.sign(raw))

    report = await _registry(OciPluginSource(tmp_path), trusted).scan()

    assert report.usable == 0


async def test_a_tampered_blob_never_reaches_the_parser(tmp_path: Path) -> None:
    """Content addressing refuses it one layer earlier than the signature would.

    Both would catch it. That the digest check fires first is what keeps malformed bytes out of
    the parser entirely, rather than relying on the parser to be robust against them.
    """
    raw = manifests.valid_bytes()
    signer = Signer.generate()
    build_layout(tmp_path, manifest=raw, signature=signer.sign(raw), corrupt_manifest_blob=True)

    report = await _registry(OciPluginSource(tmp_path), signer).scan()

    assert report.usable == 0
    assert report.rejections != ()


async def test_two_artifacts_in_one_layout_are_both_admitted(tmp_path: Path) -> None:
    """A layout is a multi-model delivery unit, which is most of why it is worth supporting."""
    first = manifests.valid_bytes()
    second = manifests.valid_bytes().replace(b"name: shinrai-genius", b"name: shinrai-second")
    signer = Signer.generate()
    build_layout(tmp_path, name="a:1", manifest=first, signature=signer.sign(first))
    build_layout(tmp_path, name="b:1", manifest=second, signature=signer.sign(second))

    report = await _registry(OciPluginSource(tmp_path), signer).scan()

    assert report.usable == 2
