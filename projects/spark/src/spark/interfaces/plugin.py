"""Where plugins come from, and how they are proven before they are trusted.

Separated from ``model_manager`` because *finding* an artifact and *deciding what it
is* are different jobs with different failure modes: a filesystem read that fails is
operational, a signature that fails is a security event.

Both protocols are generic in the manifest type. That is what lets ``interfaces``
remain a leaf module while the concrete schema lives in ``models``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from spark.common.ids import ModelDigest
from spark.common.result import Outcome


class SourceFailure(StrEnum):
    NOT_FOUND = "not_found"
    UNREADABLE = "unreadable"
    TOO_LARGE = "too_large"
    """A manifest large enough to be a denial-of-service is refused unread."""
    TRANSPORT = "transport"


@dataclass(frozen=True, slots=True)
class PluginRef:
    """A candidate location. Explicitly *not* yet a model.

    Discovery yields refs; only validation and signature verification turn one into
    something the registry will admit.
    """

    locator: str
    declared_digest: ModelDigest | None


@dataclass(frozen=True, slots=True)
class SourceError:
    failure: SourceFailure
    locator: str


@dataclass(frozen=True, slots=True)
class ManifestError:
    """A schema failure, located precisely enough to fix without guessing."""

    field_path: str
    code: str


@dataclass(frozen=True, slots=True)
class SignatureError:
    code: str
    """Never says which key or which byte differed — that is an oracle."""


class PluginSource(Protocol):
    """Enumerates candidates and hands back raw bytes. Interprets nothing."""

    async def discover(self) -> tuple[PluginRef, ...]: ...

    async def read_manifest(self, ref: PluginRef) -> Outcome[bytes, SourceError]: ...

    async def read_signature(self, ref: PluginRef) -> Outcome[bytes, SourceError]: ...


class PluginValidator[M](Protocol):
    """Parses and verifies. Generic in the manifest type ``M``."""

    def parse(self, raw: bytes) -> Outcome[M, ManifestError]:
        """Strict: unknown fields are a failure, not a warning.

        A manifest is a memory-safety input — it determines how many bytes the runtime
        will grant a process. Silently ignoring an unrecognised field means silently
        ignoring the one that was meant to constrain it.
        """

    def verify(self, raw: bytes, signature: bytes) -> Outcome[None, SignatureError]:
        """Over the exact bytes that were parsed, never over a re-serialisation."""
