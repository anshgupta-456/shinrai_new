"""Both plugin sources, against one suite.

Phase 1 §Q3's claim was that adding an OCI source would be *"a class"* — which is only true if
the registry above it cannot tell the difference. That is a **contract** claim, not a unit one,
so it is tested by running the same assertions against both implementations rather than by
reading each in isolation.

Every test here is parameterised over the two sources. A behaviour that holds for one and not
the other fails, which is the property that makes the source a deployment choice instead of a
code path.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from spark.common.result import Err, Ok
from spark.interfaces.plugin import PluginRef, PluginSource, SourceFailure
from spark.models.registry import FilesystemPluginSource
from spark.models.sources.oci import OciPluginSource
from tests.fixtures import manifests
from tests.fixtures.oci import build_layout

pytestmark = pytest.mark.asyncio

type Staged = tuple[PluginSource, PluginRef | None]
type Builder = Callable[[Path, bytes, bytes | None], Staged]


def _stage_filesystem(root: Path, manifest: bytes, signature: bytes | None) -> Staged:
    directory = root / "model-a"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.yaml").write_bytes(manifest)
    if signature is not None:
        (directory / "model.yaml.minisig").write_bytes(signature)
    return FilesystemPluginSource(root), None


def _stage_oci(root: Path, manifest: bytes, signature: bytes | None) -> Staged:
    build_layout(root, name="model-a:1", manifest=manifest, signature=signature)
    return OciPluginSource(root), None


SOURCES: list[tuple[str, Builder]] = [
    ("filesystem", _stage_filesystem),
    ("oci", _stage_oci),
]


@pytest.mark.parametrize(("name", "stage"), SOURCES, ids=[n for n, _ in SOURCES])
async def test_an_empty_root_discovers_nothing_rather_than_raising(
    tmp_path: Path, name: str, stage: Builder
) -> None:
    """A node with no models serves nothing; it does not fail to boot.

    A source that raised here would make the choice of source visible in the boot path — the
    one place the two must be indistinguishable.
    """
    del name
    source, _ = stage(tmp_path / "staged", manifests.valid_bytes(), None)
    from typing import Any
    empty = (source.__class__)(tmp_path / "empty")  # type: ignore[call-arg]

    assert await empty.discover() == ()


@pytest.mark.parametrize(("name", "stage"), SOURCES, ids=[n for n, _ in SOURCES])
async def test_a_staged_model_is_discovered_exactly_once(
    tmp_path: Path, name: str, stage: Builder
) -> None:
    del name
    source, _ = stage(tmp_path, manifests.valid_bytes(), b"sig")

    assert len(await source.discover()) == 1


@pytest.mark.parametrize(("name", "stage"), SOURCES, ids=[n for n, _ in SOURCES])
async def test_the_manifest_comes_back_byte_for_byte(
    tmp_path: Path, name: str, stage: Builder
) -> None:
    """**The property the whole design rests on.**

    The digest is the hash of these bytes and the signature is over these bytes. A source that
    normalised, re-encoded or round-tripped them through a parser would produce a different
    digest and a signature that no longer verified — and the two sources would disagree about
    the identity of the same model.
    """
    del name
    raw = manifests.valid_bytes()
    source, _ = stage(tmp_path, raw, b"sig")
    (ref,) = await source.discover()

    outcome = await source.read_manifest(ref)

    assert isinstance(outcome, Ok)
    assert outcome.value == raw


@pytest.mark.parametrize(("name", "stage"), SOURCES, ids=[n for n, _ in SOURCES])
async def test_the_signature_comes_back_byte_for_byte(
    tmp_path: Path, name: str, stage: Builder
) -> None:
    del name
    source, _ = stage(tmp_path, manifests.valid_bytes(), b"signature-bytes")
    (ref,) = await source.discover()

    outcome = await source.read_signature(ref)

    assert isinstance(outcome, Ok)
    assert outcome.value == b"signature-bytes"


@pytest.mark.parametrize(("name", "stage"), SOURCES, ids=[n for n, _ in SOURCES])
async def test_an_absent_signature_is_not_found_under_both_sources(
    tmp_path: Path, name: str, stage: Builder
) -> None:
    """Identical failure codes, not merely similar ones.

    The registry's unsigned handling branches on this code. If the two sources reported an
    absent signature differently, `require_signatures` would mean different things depending on
    where the artifact came from — which is the security control quietly changing shape.
    """
    del name
    source, _ = stage(tmp_path, manifests.valid_bytes(), None)
    (ref,) = await source.discover()

    outcome = await source.read_signature(ref)

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.NOT_FOUND


@pytest.mark.parametrize(("name", "stage"), SOURCES, ids=[n for n, _ in SOURCES])
async def test_an_unknown_ref_is_not_found_under_both_sources(
    tmp_path: Path, name: str, stage: Builder
) -> None:
    del name
    source, _ = stage(tmp_path, manifests.valid_bytes(), b"sig")

    outcome = await source.read_manifest(PluginRef("nothing-here", None))

    assert isinstance(outcome, Err)
    assert outcome.error.failure is SourceFailure.NOT_FOUND


@pytest.mark.parametrize(("name", "stage"), SOURCES, ids=[n for n, _ in SOURCES])
async def test_the_error_carries_the_locator_that_was_asked_for(
    tmp_path: Path, name: str, stage: Builder
) -> None:
    """An operator reading a rejection needs to know which artifact it was about."""
    del name
    source, _ = stage(tmp_path, manifests.valid_bytes(), b"sig")

    outcome = await source.read_manifest(PluginRef("nothing-here", None))

    assert isinstance(outcome, Err)
    assert outcome.error.locator == "nothing-here"
