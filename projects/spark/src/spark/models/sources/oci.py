"""``OciPluginSource`` — a second :class:`~spark.interfaces.plugin.PluginSource`.

Phase 1 §Q3 made a prediction about this milestone that is worth checking rather than
repeating: *"OCI pull becomes a second `PluginSource` implementation in Phase 5. … Phase 5 adds
a class and changes one line of `bootstrap/container.py`."* See §"Was the estimate true" below.

## What this reads

An **OCI image layout** — the standard on-disk form of an OCI artifact:

```text
<root>/oci-layout                 {"imageLayoutVersion": "1.0.0"}
<root>/index.json                 the entry point: one descriptor per tagged artifact
<root>/blobs/sha256/<hex>         content-addressed, immutable
```

Not a registry client, and the choice is deliberate. This product deploys **on-prem, air-gapped,
zero-egress on tenant data**, so the way an OCI artifact actually reaches a client site is as a
layout directory on media or a mount — not as a pull from a network the site does not have. A
registry client is a *transport* for the same bytes, which is why blob access sits behind
:class:`OciBlobStore` rather than being inlined: adding one later changes what supplies bytes,
not what interprets them.

## Signature verification is NOT different here, and that is the abstraction working

The Phase 3 design said signature verification would *"differ by source — cosign for OCI,
minisign for filesystem — with identical refusal semantics"*. On contact with the code that is
wrong, and wrong in the good direction. :class:`~spark.interfaces.plugin.PluginSource` is
specified as *"Enumerates candidates and hands back raw bytes. **Interprets nothing.**"* — and
``PluginRegistry`` takes its verifier as a separate collaborator. So a source cannot verify
anything even if it wanted to, and both sources are verified by **the same validator over the
same bytes**.

Refusal semantics are not merely *similar* across sources; they are the same code. Nothing had
to be written to make that true.

## Why the digest is checked here

``PluginRef.declared_digest`` exists and the filesystem source leaves it ``None``, because a
directory makes no claim about its own contents. An OCI layout does: every blob is addressed by
its digest. Returning bytes whose hash does not match the descriptor that pointed at them would
mean the content-addressing bought nothing, so the mismatch is a refusal — before the manifest
parser ever sees the bytes.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any, Final, Protocol

from spark.common.result import Err, Ok, Outcome
from spark.interfaces.plugin import PluginRef, SourceError, SourceFailure
from spark.models.manifest import MAX_MANIFEST_BYTES

COMPONENT: Final = "models.sources.oci"

LAYOUT_MARKER: Final = "oci-layout"
INDEX_FILENAME: Final = "index.json"
BLOBS_DIR: Final = "blobs"

MANIFEST_MEDIA_TYPE: Final = "application/vnd.shinrai.model.manifest.v1+yaml"
SIGNATURE_MEDIA_TYPE: Final = "application/vnd.shinrai.model.signature.v1+minisig"
"""The two layers this source knows how to find.

Media types rather than layer ordering, because ordering is not a contract: a tool that
rewrites an artifact may reorder its layers without changing what they mean, and a source that
depended on position would break on a repack that changed nothing.
"""

REF_NAME_ANNOTATION: Final = "org.opencontainers.image.ref.name"

_SHA256_PREFIX: Final = "sha256:"


class OciBlobStore(Protocol):
    """Supplies blob bytes for a digest. The seam a registry client would fill.

    One method, because there is one question. Everything else this module does — walking the
    index, matching media types, checking digests — is layout interpretation and is identical
    whether the bytes came from a mount or a network.
    """

    def read_blob(self, digest: str) -> bytes:
        """Raise ``FileNotFoundError`` if absent, ``OSError`` if unreadable."""
        ...


class LayoutBlobStore:
    """Blobs from an on-disk OCI layout: ``<root>/blobs/<algorithm>/<hex>``."""

    __slots__ = ("_root",)

    def __init__(self, root: Path) -> None:
        self._root = root

    def read_blob(self, digest: str) -> bytes:
        algorithm, _, hex_digest = digest.partition(":")
        # Rejected rather than joined. A digest is attacker-influenced input in the sense that
        # matters here — it arrives from a file — and `blobs/sha256/../../etc/passwd` is a path
        # traversal that a naive join would perform without complaint.
        if algorithm != "sha256" or not hex_digest or not _is_hex(hex_digest):
            raise FileNotFoundError(digest)
        return (self._root / BLOBS_DIR / algorithm / hex_digest).read_bytes()


def _is_hex(value: str) -> bool:
    return all(character in "0123456789abcdef" for character in value)


class OciPluginSource:
    """A ``PluginSource`` over an OCI image layout.

    Reads bytes; interprets nothing about what the manifest *means*. The layout itself is
    interpreted — that is what a source is for — but the YAML inside a blob is handed onward
    untouched, so the schema and the ABI are identical under both sources.
    """

    def __init__(
        self,
        root: Path,
        *,
        blobs: OciBlobStore | None = None,
        max_bytes: int = MAX_MANIFEST_BYTES,
    ) -> None:
        self._root = root
        self._blobs = blobs if blobs is not None else LayoutBlobStore(root)
        self._max_bytes = max_bytes

    @property
    def root(self) -> Path:
        return self._root

    async def discover(self) -> tuple[PluginRef, ...]:
        """One ref per descriptor in ``index.json``, sorted, so scans are stable.

        A missing or malformed layout is **empty rather than an error**, matching the
        filesystem source exactly. A node configured with no models is a node that serves
        nothing, which health reports honestly; refusing to start would turn "no models yet"
        into an outage during a rollout — and a source that raised where its sibling returned
        `()` would make the choice of source visible in the boot path, which is the one place
        the two must be indistinguishable.
        """
        return await asyncio.to_thread(self._discover)

    def _discover(self) -> tuple[PluginRef, ...]:
        index = self._read_index()
        if index is None:
            return ()

        refs: list[PluginRef] = []
        for descriptor in index:
            if not isinstance(descriptor, dict):
                continue
            digest = descriptor.get("digest")
            if not isinstance(digest, str) or not digest.startswith(_SHA256_PREFIX):
                continue
            annotations = descriptor.get("annotations")
            name = None
            if isinstance(annotations, dict):
                candidate = annotations.get(REF_NAME_ANNOTATION)
                if isinstance(candidate, str) and candidate:
                    name = candidate
            refs.append(PluginRef(locator=name or digest, declared_digest=None))
        return tuple(sorted(refs, key=lambda ref: ref.locator))

    def _read_index(self) -> list[Any] | None:
        if not (self._root / LAYOUT_MARKER).is_file():
            return None
        try:
            raw = (self._root / INDEX_FILENAME).read_bytes()
        except OSError:
            return None
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        if not isinstance(parsed, dict):
            return None
        manifests = parsed.get("manifests")
        return manifests if isinstance(manifests, list) else None

    async def read_manifest(self, ref: PluginRef) -> Outcome[bytes, SourceError]:
        return await asyncio.to_thread(self._read_layer, ref, MANIFEST_MEDIA_TYPE)

    async def read_signature(self, ref: PluginRef) -> Outcome[bytes, SourceError]:
        return await asyncio.to_thread(self._read_layer, ref, SIGNATURE_MEDIA_TYPE)

    def _fail(self, failure: SourceFailure, ref: PluginRef) -> Err[SourceError]:
        return Err(SourceError(failure=failure, locator=ref.locator))

    def _read_layer(self, ref: PluginRef, media_type: str) -> Outcome[bytes, SourceError]:
        descriptor = self._descriptor_for(ref)
        if descriptor is None:
            return self._fail(SourceFailure.NOT_FOUND, ref)

        artifact = self._read_json_blob(descriptor)
        layers = artifact.get("layers") if artifact is not None else None
        if not isinstance(layers, list):
            return self._fail(SourceFailure.UNREADABLE, ref)

        for layer in layers:
            if not isinstance(layer, dict) or layer.get("mediaType") != media_type:
                continue
            digest = layer.get("digest")
            if not isinstance(digest, str):
                return self._fail(SourceFailure.UNREADABLE, ref)
            size = layer.get("size")
            # Refused unread, on the descriptor's own claim, exactly as the filesystem source
            # refuses on `stat`. Reading first to find out it was too large is the denial of
            # service the cap exists to prevent.
            if isinstance(size, int) and size > self._max_bytes:
                return self._fail(SourceFailure.TOO_LARGE, ref)
            return self._read_verified_blob(digest, ref)

        return self._fail(SourceFailure.NOT_FOUND, ref)

    def _read_verified_blob(self, digest: str, ref: PluginRef) -> Outcome[bytes, SourceError]:
        try:
            payload = self._blobs.read_blob(digest)
        except FileNotFoundError:
            return self._fail(SourceFailure.NOT_FOUND, ref)
        except OSError:
            return self._fail(SourceFailure.UNREADABLE, ref)

        if len(payload) > self._max_bytes:
            return self._fail(SourceFailure.TOO_LARGE, ref)

        # The descriptor's size may lie; the digest cannot. A blob whose content does not hash
        # to the digest that pointed at it means the content-addressing bought nothing, so it is
        # refused before the manifest parser is given the bytes.
        actual = _SHA256_PREFIX + hashlib.sha256(payload).hexdigest()
        if actual != digest:
            return self._fail(SourceFailure.UNREADABLE, ref)
        return Ok(payload)

    def _descriptor_for(self, ref: PluginRef) -> str | None:
        """The artifact-manifest digest this ref names, by tag or by digest."""
        index = self._read_index()
        if index is None:
            return None
        for descriptor in index:
            if not isinstance(descriptor, dict):
                continue
            digest = descriptor.get("digest")
            if not isinstance(digest, str):
                continue
            annotations = descriptor.get("annotations")
            name = annotations.get(REF_NAME_ANNOTATION) if isinstance(annotations, dict) else None
            if ref.locator in (name, digest):
                return digest
        return None

    def _read_json_blob(self, digest: str) -> dict[str, Any] | None:
        try:
            raw = self._blobs.read_blob(digest)
        except OSError:
            return None
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        return parsed if isinstance(parsed, dict) else None
