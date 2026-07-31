"""What models exist: a read-only directory, parsed strictly and verified before trusted.

Phase 1's ``PluginSource`` is a filesystem mount (design Q3). Phase 5 adds an OCI source, and
the reason that will be a new class rather than a rewrite is visible here: nothing in this
module knows how the bytes arrived. It receives bytes, parses them with the one strict parser,
verifies them against configured keys, and refuses everything that fails.

Three properties are worth stating because each is easy to lose in a refactor.

**Discovery never trusts.** ``discover`` reports what is on the mount, including artifacts
that are unsigned or unparseable, because an operator who dropped a broken manifest needs to
see it listed with a reason rather than to watch it silently not appear. Nothing in a
``DiscoveredPlugin`` is a permission; ``enable`` is the gate.

**The digest is the identity, and it is computed here.** A manifest cannot name its own
digest — that would be a document asserting its own content address — so the digest is the
hash of the exact bytes read. Two files with different whitespace are different models, which
is correct: the signature is over bytes, so anything else would let a resigned-looking
artifact inherit trust.

**Verification is over the bytes that were parsed.** Not over a re-serialisation of the parsed
object, which would drift from the file the moment pydantic changed a default or a key order.
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from spark.common.errors import ConfigurationError
from spark.common.ids import ModelDigest
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.model_manager import DiscoveredPlugin
from spark.interfaces.plugin import (
    ManifestError,
    PluginRef,
    PluginSource,
    SignatureError,
    SourceError,
    SourceFailure,
)
from spark.models.manifest import (
    MAX_MANIFEST_BYTES,
    ManifestCode,
    ManifestParser,
    ModelManifest,
)
from spark.models.signing import SignatureVerifier
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

COMPONENT: Final = "models.registry"

MANIFEST_FILENAME: Final = "model.yaml"
SIGNATURE_SUFFIX: Final = ".minisig"
"""The layout an operator sees: one directory per model, containing ``model.yaml`` and
``model.yaml.minisig``. Flat rather than nested because a mount an operator has to navigate
is a mount whose contents get moved around, and a moved file changes nothing about the digest
but everything about whether the runtime finds it."""

DISCOVERED: Final = metric_name("plugins", "discovered_total")
REJECTED: Final = metric_name("plugins", "rejected_total")
AVAILABLE: Final = metric_name("plugins", "available")

_DIGEST_PREFIX: Final = "sha256:"


@dataclass(frozen=True, slots=True)
class Rejection:
    """A candidate that will not be admitted, and why. Kept, not discarded.

    An operator who dropped a manifest onto the mount and cannot find it in the admin listing
    has no way to tell a typo from a mount problem from a signature failure. Reporting the
    rejection turns that from a support ticket into a line of output.
    """

    locator: str
    code: str
    detail: str = ""
    """A field path for a schema failure. Never a message and never file content — this is
    reachable from an admin API, and the manifest is the operator's file, not the tenant's."""


@dataclass(frozen=True, slots=True)
class RegistryEntry:
    """An artifact that parsed, verified, and may be enabled."""

    digest: ModelDigest
    locator: str
    manifest: ModelManifest
    raw: bytes
    """The exact bytes. Retained because the digest and the signature are both over these,
    and a later re-verification that used anything else would be verifying a different
    thing."""

    signed: bool

    @property
    def declared_bytes(self) -> Bytes:
        return self.manifest.weight_bytes


@dataclass(frozen=True, slots=True)
class DiscoveryReport:
    """Everything the last scan found: what is usable and what is not."""

    entries: tuple[RegistryEntry, ...]
    rejections: tuple[Rejection, ...]

    @property
    def usable(self) -> int:
        return len(self.entries)


class FilesystemPluginSource:
    """A ``PluginSource`` over a mounted directory. Reads bytes; interprets nothing.

    Separate from the registry because *finding* an artifact and *deciding what it is* have
    different failure modes: an unreadable mount is operational and pages someone, while a
    malformed manifest is an authoring mistake and does not.
    """

    def __init__(self, root: Path, *, max_bytes: int = MAX_MANIFEST_BYTES) -> None:
        self._root = root
        self._max_bytes = max_bytes

    @property
    def root(self) -> Path:
        return self._root

    async def discover(self) -> tuple[PluginRef, ...]:
        """One ref per directory containing a ``model.yaml``. Sorted, so scans are stable.

        A missing root is empty rather than an error. A node configured with no models is a
        node that serves nothing, which health will report honestly; refusing to start would
        turn "no models yet" into an outage during a rollout.
        """
        if not self._root.is_dir():
            return ()
        return tuple(
            PluginRef(locator=str(path.parent), declared_digest=None)
            for path in sorted(self._root.glob(f"*/{MANIFEST_FILENAME}"))
            if path.is_file()
        )

    async def read_manifest(self, ref: PluginRef) -> Outcome[bytes, SourceError]:
        return await asyncio.to_thread(self._read, Path(ref.locator) / MANIFEST_FILENAME, ref)

    async def read_signature(self, ref: PluginRef) -> Outcome[bytes, SourceError]:
        path = Path(ref.locator) / f"{MANIFEST_FILENAME}{SIGNATURE_SUFFIX}"
        return await asyncio.to_thread(self._read, path, ref)

    def _read(self, path: Path, ref: PluginRef) -> Outcome[bytes, SourceError]:
        # Off the event loop: the mount may be network-backed, and a stalled read on the
        # loop thread stops every in-flight request rather than one discovery scan.
        try:
            if path.stat().st_size > self._max_bytes:
                return Err(SourceError(failure=SourceFailure.TOO_LARGE, locator=ref.locator))
            return Ok(path.read_bytes())
        except FileNotFoundError:
            return Err(SourceError(failure=SourceFailure.NOT_FOUND, locator=ref.locator))
        except OSError:
            return Err(SourceError(failure=SourceFailure.UNREADABLE, locator=ref.locator))


class PluginRegistry:
    """A ``ModelRegistry``. Scans a source, verifies, and holds what survived.

    Held in memory and rebuilt by ``scan`` rather than consulted lazily per request. Lazy
    reads would put a filesystem stat on the routing path and make the set of available
    models depend on when it was last asked — so two requests a millisecond apart could
    disagree about whether a model exists.
    """

    def __init__(
        self,
        source: PluginSource,
        verifier: SignatureVerifier,
        metrics: MetricsSink,
        *,
        parser: ManifestParser | None = None,
        require_signatures: bool = True,
        logger: Any | None = None,
    ) -> None:
        self._source = source
        self._verifier = verifier
        self._metrics = metrics
        self._parser = parser if parser is not None else ManifestParser()
        self._require_signatures = require_signatures
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._entries: dict[ModelDigest, RegistryEntry] = {}
        self._rejections: tuple[Rejection, ...] = ()
        self._lock = asyncio.Lock()

    async def scan(self) -> DiscoveryReport:
        """Re-read the mount and replace the catalog atomically.

        Replaced wholesale rather than merged: a model whose directory was removed must
        disappear, and merging would leave it enabled forever because nothing would ever
        tell the registry it was gone. Residency handles the live consequence — a digest that
        vanished from the catalog is still loaded, and evicting it is the manager's call, not
        a side effect of a scan.
        """
        refs = await self._source.discover()
        entries: dict[ModelDigest, RegistryEntry] = {}
        rejections: list[Rejection] = []

        for ref in refs:
            outcome = await self._admit(ref)
            if isinstance(outcome, Err):
                rejections.append(outcome.error)
                self._metrics.counter(REJECTED, {"code": outcome.error.code}).inc()
                self._log.warning(
                    "plugin_rejected",
                    component=COMPONENT,
                    code=outcome.error.code,
                    detail=outcome.error.detail,
                )
                continue
            entry = outcome.value
            if entry.digest in entries:
                # The same bytes in two directories. Not an error — a mount can legitimately
                # carry a copy — but only one locator can be reported, so the first sorted
                # one wins and the duplicate is recorded so it is not a mystery.
                rejections.append(Rejection(locator=entry.locator, code="duplicate_digest"))
                continue
            entries[entry.digest] = entry

        async with self._lock:
            self._entries = entries
            self._rejections = tuple(rejections)

        self._metrics.gauge(AVAILABLE, {}).set(len(entries))
        self._metrics.counter(DISCOVERED, {}).inc(len(entries))
        self._log.info(
            "registry_scanned",
            component=COMPONENT,
            # `source` because there is now more than one, and an operator reading a scan that
            # found nothing needs to know which one looked. `root` is read defensively: it is a
            # property of the sources that have a location, not of the protocol, and a registry
            # client would have none — the log must not be the thing that constrains the seam.
            source=type(self._source).__name__,
            root=str(getattr(self._source, "root", "")),
            usable=len(entries),
            rejected=len(rejections),
        )
        return DiscoveryReport(entries=tuple(entries.values()), rejections=tuple(rejections))

    async def discover(self) -> tuple[DiscoveredPlugin, ...]:
        """The ``ModelRegistry`` view: what exists, whether it is signed, and how big.

        Deliberately not a re-scan. A protocol method that hits the disk every call invites a
        caller to use it as a liveness check on the mount, and the answer to "what models
        exist" must not depend on how recently someone asked.
        """
        return tuple(
            DiscoveredPlugin(
                digest=entry.digest,
                locator=entry.locator,
                signed=entry.signed,
                declared_bytes=entry.declared_bytes,
            )
            for entry in sorted(self._entries.values(), key=lambda item: item.digest)
        )

    async def manifest(self, digest: ModelDigest) -> Outcome[ModelManifest, ManifestError]:
        entry = self._entries.get(digest)
        if entry is None:
            return Err(ManifestError(field_path="", code=ManifestCode.MISSING_FIELD))
        return Ok(entry.manifest)

    async def verify_signature(self, digest: ModelDigest) -> Outcome[None, SignatureError]:
        """Re-verify on demand, over the retained bytes.

        Separate from ``manifest`` so that a caller handling only one of them cannot confuse
        a parse failure with a trust failure — the first is an authoring mistake and the
        second is a security event, and they route to different people.
        """
        entry = self._entries.get(digest)
        if entry is None:
            return Err(SignatureError(code="unknown_digest"))
        signature = await self._source.read_signature(
            PluginRef(locator=entry.locator, declared_digest=digest)
        )
        if isinstance(signature, Err):
            return Err(SignatureError(code="signature_unreadable"))
        return self._verifier.verify(entry.raw, signature.value)

    def entry(self, digest: ModelDigest) -> RegistryEntry | None:
        return self._entries.get(digest)

    def digests(self) -> tuple[ModelDigest, ...]:
        return tuple(sorted(self._entries))

    def rejections(self) -> tuple[Rejection, ...]:
        return self._rejections

    def __len__(self) -> int:
        return len(self._entries)

    def clear(self) -> None:
        """Clear all entries and rejections, typically on engine restart."""
        self._entries.clear()
        self._rejections = ()
        self._metrics.gauge(AVAILABLE, {}).set(0)

    async def _admit(self, ref: PluginRef) -> Outcome[RegistryEntry, Rejection]:
        raw = await self._source.read_manifest(ref)
        if isinstance(raw, Err):
            return Err(Rejection(locator=ref.locator, code=raw.error.failure))

        parsed = self._parser.parse(raw.value)
        if isinstance(parsed, Err):
            return Err(
                Rejection(
                    locator=ref.locator,
                    code=parsed.error.code,
                    detail=parsed.error.field_path,
                )
            )

        digest = compute_digest(raw.value)
        signed = await self._verify(ref, raw.value)
        if isinstance(signed, Err):
            if self._require_signatures:
                # The security event, logged at error rather than warning: an artifact on the
                # mount that does not verify is either a botched release or someone with
                # write access to the model directory, and both deserve attention.
                self._log.error(
                    "plugin_signature_rejected",
                    component=COMPONENT,
                    code=signed.error.code,
                    digest=digest,
                )
                return Err(Rejection(locator=ref.locator, code=signed.error.code))
            self._log.warning(
                "plugin_unsigned_admitted",
                component=COMPONENT,
                code=signed.error.code,
                digest=digest,
            )

        return Ok(
            RegistryEntry(
                digest=digest,
                locator=ref.locator,
                manifest=parsed.value,
                raw=raw.value,
                signed=not isinstance(signed, Err),
            )
        )

    async def _verify(self, ref: PluginRef, raw: bytes) -> Outcome[None, SignatureError]:
        signature = await self._source.read_signature(ref)
        if isinstance(signature, Err):
            return Err(SignatureError(code="signature_missing"))
        return self._verifier.verify(raw, signature.value)


def compute_digest(raw: bytes) -> ModelDigest:
    """``sha256:`` over the exact manifest bytes.

    The manifest, not the weights. That is a deliberate and limited claim: this digest
    identifies the *contract* — the numbers the budget trusts and the capabilities routing
    promises — and it is what the signature covers. Binding the weights is the manifest's own
    job, through a field the runner checks at load; a control plane that hashed multi-gigabyte
    weight files on every scan would make discovery cost minutes.
    """
    return ModelDigest(_DIGEST_PREFIX + hashlib.sha256(raw).hexdigest())


def require_directory(path: Path) -> Path:
    """Fail at startup if the configured plugin root is not a directory.

    A misconfigured root is indistinguishable at runtime from a mount with no models, and the
    two need opposite responses: one is a deployment error and the other is a normal state.
    """
    if not path.is_dir():
        raise ConfigurationError(f"plugin root is not a directory: {path}")
    return path
