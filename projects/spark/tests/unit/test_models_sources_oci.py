"""S3-M10 — the OCI plugin source, read against a real layout on disk."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spark.common.result import Err, Ok
from spark.interfaces.plugin import PluginRef, SourceFailure
from spark.models.sources.oci import LayoutBlobStore, OciPluginSource
from tests.fixtures import manifests
from tests.fixtures.oci import build_layout

pytestmark = pytest.mark.asyncio


def _source(root: Path) -> OciPluginSource:
    return OciPluginSource(root)


# -- discovery ------------------------------------------------------------------------------


async def test_a_layout_yields_one_ref_per_tagged_artifact(tmp_path: Path) -> None:
    build_layout(tmp_path, name="genius:1.0", manifest=manifests.valid_bytes())
    build_layout(tmp_path, name="probe:1.0", manifest=manifests.valid_bytes())

    refs = await _source(tmp_path).discover()

    assert [ref.locator for ref in refs] == ["genius:1.0", "probe:1.0"]


async def test_discovery_is_sorted_so_scans_are_stable(tmp_path: Path) -> None:
    """Same reason the filesystem source sorts: an unstable scan order makes two runs of the
    same mount produce different logs and different rejection orderings."""
    for name in ("zeta:1", "alpha:1", "mid:1"):
        build_layout(tmp_path, name=name, manifest=manifests.valid_bytes())

    refs = await _source(tmp_path).discover()

    assert [ref.locator for ref in refs] == sorted(ref.locator for ref in refs)


async def test_a_missing_layout_is_empty_rather_than_an_error(tmp_path: Path) -> None:
    """**Identical to the filesystem source, and that is the requirement.**

    A node configured with no models serves nothing, which health reports honestly. A source
    that raised where its sibling returns `()` would make the choice of source visible in the
    boot path — the one place the two must be indistinguishable.
    """
    assert await _source(tmp_path / "absent").discover() == ()


async def test_a_directory_without_the_layout_marker_is_not_a_layout(tmp_path: Path) -> None:
    build_layout(tmp_path, manifest=manifests.valid_bytes(), write_marker=False)

    assert await _source(tmp_path).discover() == ()


async def test_a_malformed_index_is_empty_rather_than_a_crash(tmp_path: Path) -> None:
    build_layout(tmp_path, manifest=manifests.valid_bytes())
    (tmp_path / "index.json").write_text("{not json")

    assert await _source(tmp_path).discover() == ()


# -- reading layers -------------------------------------------------------------------------


async def test_the_manifest_layer_is_returned_byte_for_byte(tmp_path: Path) -> None:
    """The digest and the signature are both over these exact bytes, so anything that
    round-trips them through a parser would be verifying a different thing."""
    raw = manifests.valid_bytes()
    build_layout(tmp_path, manifest=raw)
    (ref,) = await _source(tmp_path).discover()

    outcome = await _source(tmp_path).read_manifest(ref)

    assert isinstance(outcome, Ok)
    assert outcome.value == raw


async def test_the_signature_layer_is_found_by_media_type_not_by_position(
    tmp_path: Path,
) -> None:
    """Layer ordering is not a contract. A tool that repacks an artifact may reorder layers
    without changing what they mean, and a source keyed on position would break on a repack
    that changed nothing."""
    build_layout(tmp_path, manifest=manifests.valid_bytes(), signature=b"signature-bytes")
    (ref,) = await _source(tmp_path).discover()

    outcome = await _source(tmp_path).read_signature(ref)

    assert isinstance(outcome, Ok)
    assert outcome.value == b"signature-bytes"


async def test_an_artifact_without_a_signature_layer_reports_not_found(tmp_path: Path) -> None:
    """`NOT_FOUND`, the same code the filesystem source returns for an absent `.minisig`, so
    the registry's unsigned handling is reached identically under both sources."""
    build_layout(tmp_path, manifest=manifests.valid_bytes(), signature=None)
    (ref,) = await _source(tmp_path).discover()

    outcome = await _source(tmp_path).read_signature(ref)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.NOT_FOUND


async def test_an_unknown_ref_is_not_found(tmp_path: Path) -> None:
    build_layout(tmp_path, manifest=manifests.valid_bytes())

    outcome = await _source(tmp_path).read_manifest(PluginRef("absent:9", None))

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.NOT_FOUND


async def test_an_artifact_can_be_addressed_by_digest_as_well_as_by_tag(tmp_path: Path) -> None:
    """Content addressing is the point of the format; a ref that names a digest must work."""
    digest = build_layout(tmp_path, manifest=manifests.valid_bytes())

    outcome = await _source(tmp_path).read_manifest(PluginRef(digest, None))

    assert isinstance(outcome, Ok)


# -- the refusals that matter ----------------------------------------------------------------


async def test_a_blob_that_does_not_match_its_digest_is_refused(tmp_path: Path) -> None:
    """**The refusal content-addressing exists for.**

    Returning bytes whose hash does not match the descriptor that pointed at them would mean
    the addressing bought nothing. Refused *before* the manifest parser sees the bytes, because
    a tampered manifest that parses is worse than one that does not.
    """
    build_layout(tmp_path, manifest=manifests.valid_bytes(), corrupt_manifest_blob=True)
    (ref,) = await _source(tmp_path).discover()

    outcome = await _source(tmp_path).read_manifest(ref)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.UNREADABLE


async def test_an_oversized_layer_is_refused_on_its_declared_size(tmp_path: Path) -> None:
    """Refused unread, exactly as the filesystem source refuses on `stat`. Reading first to
    find out it was too large is the denial of service the cap exists to prevent."""
    build_layout(
        tmp_path, manifest=manifests.valid_bytes(), declared_manifest_size=1024 * 1024 * 64
    )
    (ref,) = await _source(tmp_path).discover()

    outcome = await _source(tmp_path).read_manifest(ref)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.TOO_LARGE


async def test_an_oversized_blob_is_refused_even_when_the_descriptor_lies(
    tmp_path: Path,
) -> None:
    """The descriptor's size may lie; the measured length cannot."""
    big = b"x" * 4096
    build_layout(tmp_path, manifest=big, declared_manifest_size=1)
    (ref,) = await _source(tmp_path).discover()

    outcome = await OciPluginSource(tmp_path, max_bytes=1024).read_manifest(ref)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.TOO_LARGE


async def test_a_missing_blob_is_not_found(tmp_path: Path) -> None:
    build_layout(tmp_path, manifest=manifests.valid_bytes())
    (ref,) = await _source(tmp_path).discover()
    for blob in (tmp_path / "blobs" / "sha256").iterdir():
        if len(blob.read_bytes()) == len(manifests.valid_bytes()):
            blob.unlink()

    outcome = await _source(tmp_path).read_manifest(ref)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.NOT_FOUND


# -- the blob store -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "digest",
    [
        "sha256:../../etc/passwd",
        "sha256:..",
        "../../../etc/passwd",
        "md5:abc",
        "sha256:",
        "sha256:NOTHEX",
    ],
)
async def test_a_malformed_digest_cannot_traverse_out_of_the_blob_directory(
    tmp_path: Path, digest: str
) -> None:
    """**Rejected rather than joined.**

    A digest arrives from a file, and `blobs/sha256/../../etc/passwd` is a traversal a naive
    join performs without complaint. The shape is validated before it reaches the filesystem.
    """
    with pytest.raises(FileNotFoundError):
        LayoutBlobStore(tmp_path).read_blob(digest)


async def test_an_artifact_manifest_that_is_not_json_is_unreadable(tmp_path: Path) -> None:
    build_layout(tmp_path, manifest=manifests.valid_bytes())
    index = json.loads((tmp_path / "index.json").read_text())
    digest = index["manifests"][0]["digest"].removeprefix("sha256:")
    (tmp_path / "blobs" / "sha256" / digest).write_bytes(b"{not json")
    (ref,) = await _source(tmp_path).discover()

    outcome = await _source(tmp_path).read_manifest(ref)

    assert isinstance(outcome, Err)
    # UNREADABLE, not NOT_FOUND: the artifact is present and its content is wrong, which is a
    # different thing for an operator to act on than an artifact that is not there.
    assert outcome.error.failure is SourceFailure.UNREADABLE
