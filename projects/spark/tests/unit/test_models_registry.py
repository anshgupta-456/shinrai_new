"""Discovery over a real mount: what is found, what is refused, and what the digest means.

These tests write actual files into ``tmp_path`` rather than faking the source. The registry's
whole job is to be the boundary between a directory anyone with write access can change and a
set of numbers the budget manager trusts, and a fake filesystem removes the part of that which
is interesting — whitespace, duplicates, unreadable paths, a signature that does not match the
file next to it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.common.result import Err, Ok, unwrap
from spark.interfaces.plugin import PluginRef, SourceFailure
from spark.models.manifest import ManifestCode
from spark.models.registry import (
    FilesystemPluginSource,
    PluginRegistry,
    compute_digest,
    require_directory,
)
from spark.models.signing import AcceptUnsigned, RefuseUnsigned, SigningFailure
from spark.observability.metrics import NullMetricsSink
from tests.fixtures import manifests
from tests.fixtures.signing import Signer


def place(root: Path, name: str, manifest: bytes, signature: bytes | None = None) -> Path:
    """Write one model directory the way an operator would."""
    directory = root / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.yaml").write_bytes(manifest)
    if signature is not None:
        (directory / "model.yaml.minisig").write_bytes(signature)
    return directory


def registry(
    root: Path,
    signer: Signer | None = None,
    *,
    require_signatures: bool = True,
) -> PluginRegistry:
    verifier = signer.verifier() if signer is not None else RefuseUnsigned()
    return PluginRegistry(
        FilesystemPluginSource(root),
        verifier,
        NullMetricsSink(),
        require_signatures=require_signatures,
    )


# -- the happy path -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_signed_manifest_is_admitted(tmp_path: Path) -> None:
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    place(tmp_path, "genius", raw, signer.sign(raw))

    report = await registry(tmp_path, signer).scan()

    assert report.usable == 1
    assert report.rejections == ()
    assert report.entries[0].signed
    assert report.entries[0].digest == compute_digest(raw)


@pytest.mark.asyncio
async def test_the_digest_is_over_the_exact_bytes_on_disk(tmp_path: Path) -> None:
    """Two files differing only in whitespace are different models.

    That is correct rather than pedantic: the signature is over bytes, so any looser identity
    would let an artifact that merely *looks* re-signed inherit the original's trust.
    """
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    spaced = raw.replace(b"kind: ModelPlugin", b"kind: ModelPlugin ")
    place(tmp_path, "a", raw, signer.sign(raw))
    place(tmp_path, "b", spaced, signer.sign(spaced))

    report = await registry(tmp_path, signer).scan()

    assert report.usable == 2
    assert len({entry.digest for entry in report.entries}) == 2


@pytest.mark.asyncio
async def test_the_retained_bytes_are_the_ones_verification_uses(tmp_path: Path) -> None:
    """Re-verification must not run over a re-serialisation of the parsed object, which drifts
    the moment pydantic changes a default or a key order."""
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    place(tmp_path, "genius", raw, signer.sign(raw))
    catalog = registry(tmp_path, signer)
    await catalog.scan()
    digest = catalog.digests()[0]

    assert catalog.entry(digest) is not None
    assert catalog.entry(digest).raw == raw  # type: ignore[union-attr]
    assert isinstance(await catalog.verify_signature(digest), Ok)


@pytest.mark.asyncio
async def test_the_parsed_manifest_is_available_by_digest(tmp_path: Path) -> None:
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    place(tmp_path, "genius", raw, signer.sign(raw))
    catalog = registry(tmp_path, signer)
    await catalog.scan()

    manifest = unwrap(await catalog.manifest(catalog.digests()[0]))

    assert manifest.metadata.name == "shinrai-genius-26b"


@pytest.mark.asyncio
async def test_an_unknown_digest_is_refused_rather_than_raising(tmp_path: Path) -> None:
    catalog = registry(tmp_path)

    assert isinstance(await catalog.manifest(compute_digest(b"nothing")), Err)
    assert isinstance(await catalog.verify_signature(compute_digest(b"nothing")), Err)


# -- refusal ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_unsigned_manifest_is_rejected_when_signatures_are_required(
    tmp_path: Path,
) -> None:
    """The default posture. An artifact on the mount with no signature is either a botched
    release or someone with write access to the model directory."""
    place(tmp_path, "genius", manifests.valid_bytes())

    report = await registry(tmp_path).scan()

    assert report.usable == 0
    assert report.rejections[0].code == "signature_missing"


@pytest.mark.asyncio
async def test_a_manifest_signed_by_the_wrong_key_is_rejected(tmp_path: Path) -> None:
    real = Signer.generate(key_id=b"\x01" * 8)
    stranger = Signer.generate(key_id=b"\x09" * 8)
    raw = manifests.valid_bytes()
    place(tmp_path, "genius", raw, stranger.sign(raw))

    report = await registry(tmp_path, real).scan()

    assert report.usable == 0
    assert report.rejections[0].code == SigningFailure.UNKNOWN_KEY


@pytest.mark.asyncio
async def test_a_manifest_edited_after_signing_is_rejected(tmp_path: Path) -> None:
    """The attack the signature exists to stop: raise ``weight_bytes`` after the release, and
    the budget grants memory the device does not have."""
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    signature = signer.sign(raw)
    place(tmp_path, "genius", raw.replace(b"15032385536", b"25032385536"), signature)

    report = await registry(tmp_path, signer).scan()

    assert report.usable == 0
    assert report.rejections[0].code == SigningFailure.BAD_SIGNATURE


@pytest.mark.asyncio
async def test_a_malformed_manifest_is_rejected_with_the_offending_field(
    tmp_path: Path,
) -> None:
    """The rejection has to name the field. An operator who dropped a manifest and cannot see
    why it did not appear has a support ticket instead of a typo."""
    signer = Signer.generate()
    broken = manifests.with_change(resources={"weight_bytes": -1})
    place(tmp_path, "genius", broken, signer.sign(broken))

    report = await registry(tmp_path, signer).scan()

    assert report.usable == 0
    assert report.rejections[0].code == ManifestCode.OUT_OF_RANGE
    assert report.rejections[0].detail == "resources.weight_bytes"


@pytest.mark.asyncio
async def test_a_manifest_is_parsed_before_its_signature_is_checked(tmp_path: Path) -> None:
    """Order matters for the report, not for safety: a document that is not a manifest should
    be reported as malformed rather than as a trust failure, because those two findings route
    to different people."""
    signer = Signer.generate()
    place(tmp_path, "genius", b"not a manifest at all\n")

    report = await registry(tmp_path, signer).scan()

    assert report.rejections[0].code == ManifestCode.NOT_A_MAPPING


@pytest.mark.asyncio
async def test_an_oversized_manifest_is_refused_before_it_is_parsed(tmp_path: Path) -> None:
    """A size check before the parser, because the parser is the expensive part and the file
    is attacker-controlled."""
    signer = Signer.generate()
    place(tmp_path, "genius", b"x" * 4096)
    source = FilesystemPluginSource(tmp_path, max_bytes=1024)
    catalog = PluginRegistry(source, signer.verifier(), NullMetricsSink())

    report = await catalog.scan()

    assert report.rejections[0].code == SourceFailure.TOO_LARGE


@pytest.mark.asyncio
async def test_the_same_bytes_in_two_directories_admit_once_and_report_the_duplicate(
    tmp_path: Path,
) -> None:
    """A copied mount is not an error, but only one locator can be reported — so the
    duplicate is recorded rather than silently dropped."""
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    place(tmp_path, "a", raw, signer.sign(raw))
    place(tmp_path, "b", raw, signer.sign(raw))

    report = await registry(tmp_path, signer).scan()

    assert report.usable == 1
    assert [rejection.code for rejection in report.rejections] == ["duplicate_digest"]


# -- development posture --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_manifest_with_no_signature_file_is_never_marked_signed(
    tmp_path: Path,
) -> None:
    """Even with verification disabled entirely.

    ``signed`` records a fact about the artifact, not the posture of the process that read it.
    A development registry that marked unsigned files as signed would make the flag useless
    exactly where it is load-bearing: ``enable`` refuses anything unsigned regardless of how
    permissive discovery was.
    """
    place(tmp_path, "genius", manifests.valid_bytes())
    catalog = PluginRegistry(
        FilesystemPluginSource(tmp_path),
        AcceptUnsigned(i_accept_unsigned_models=True),
        NullMetricsSink(),
        require_signatures=False,
    )

    report = await catalog.scan()

    assert report.usable == 1
    assert not report.entries[0].signed


@pytest.mark.asyncio
async def test_signatures_optional_admits_an_artifact_that_would_otherwise_be_refused(
    tmp_path: Path,
) -> None:
    """The development path: it lands in the catalog with the truth attached, rather than not
    appearing at all. Reporting and refusing are different jobs."""
    signer = Signer.generate()
    place(tmp_path, "genius", manifests.valid_bytes())

    strict = await registry(tmp_path, signer).scan()
    lenient = await registry(tmp_path, signer, require_signatures=False).scan()

    assert strict.usable == 0
    assert lenient.usable == 1
    assert not lenient.entries[0].signed


# -- the mount itself ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_absent_mount_yields_no_models_rather_than_an_error(tmp_path: Path) -> None:
    """A node with no models serves nothing, which health reports honestly. Refusing to start
    would turn "no models yet" into an outage during a rollout."""
    report = await registry(tmp_path / "does-not-exist").scan()

    assert report.usable == 0
    assert report.rejections == ()


@pytest.mark.asyncio
async def test_a_directory_without_a_manifest_is_not_discovered(tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "README").write_text("scratch")

    assert await FilesystemPluginSource(tmp_path).discover() == ()


@pytest.mark.asyncio
async def test_discovery_is_sorted_so_two_scans_agree(tmp_path: Path) -> None:
    """Ordering decides which of two duplicate directories wins, so an unstable scan would
    make the catalog depend on filesystem iteration order."""
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    for name in ("z", "m", "a"):
        place(
            tmp_path, name, raw.replace(b"genius-26b", f"genius-{name}".encode()), signer.sign(raw)
        )

    refs = await FilesystemPluginSource(tmp_path).discover()

    assert [Path(ref.locator).name for ref in refs] == ["a", "m", "z"]


@pytest.mark.asyncio
async def test_a_missing_file_is_reported_as_not_found(tmp_path: Path) -> None:
    source = FilesystemPluginSource(tmp_path)

    outcome = await source.read_manifest(PluginRef(locator=str(tmp_path), declared_digest=None))

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.NOT_FOUND


@pytest.mark.asyncio
async def test_a_rescan_replaces_the_catalog_rather_than_merging_it(tmp_path: Path) -> None:
    """A model whose directory was removed must disappear. Merging would leave it enabled
    forever, because nothing would ever tell the registry it was gone."""
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    directory = place(tmp_path, "genius", raw, signer.sign(raw))
    catalog = registry(tmp_path, signer)
    await catalog.scan()
    assert len(catalog) == 1

    (directory / "model.yaml").unlink()
    (directory / "model.yaml.minisig").unlink()
    await catalog.scan()

    assert len(catalog) == 0
    assert catalog.digests() == ()


@pytest.mark.asyncio
async def test_the_discovered_view_does_not_touch_the_disk(tmp_path: Path) -> None:
    """``discover`` on the protocol reports the catalog, not the mount. A protocol method that
    hit the disk each call would invite use as a mount liveness check, and "what models exist"
    must not depend on how recently someone asked."""
    signer = Signer.generate()
    raw = manifests.valid_bytes()
    place(tmp_path, "genius", raw, signer.sign(raw))
    catalog = registry(tmp_path, signer)
    await catalog.scan()

    place(tmp_path, "second", raw.replace(b"genius-26b", b"genius-two"), signer.sign(raw))

    assert len(await catalog.discover()) == 1


def test_a_misconfigured_plugin_root_fails_at_startup(tmp_path: Path) -> None:
    """A root that is not a directory is indistinguishable at runtime from a mount with no
    models, and the two need opposite responses."""
    with pytest.raises(Exception, match="plugin root"):
        require_directory(tmp_path / "nope")

    assert require_directory(tmp_path) == tmp_path
