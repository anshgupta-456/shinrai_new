"""The inter-stage artifact bus — what makes requires/produces a contract.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-trace-observability.md §4 · ADR-0007 Phase 4a.

Before this module, ``StageSpec.requires``/``produces`` were hand-written assertions
*about* the pipeline. Nothing checked them, so a reordered pipeline would make the
rerun planner confidently return a wrong invalidation set.

The bus fixes that by construction: a stage receives a **scoped view** that can only
read keys it declared in ``requires`` and only write keys it declared in ``produces``.
An undeclared access raises. The graph can no longer drift from the code without a
test going red.

It is also what makes targeted rerun possible: artifacts with a registered codec
persist next to the trace, so stages before the rerun target replay from cache
instead of re-running. Artifacts with no codec are **opaque** — honest about being
unrestorable, which forces their producer to re-run rather than serving a stale value.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ARTIFACTS_DIR = "artifacts"

#: distinguishes "no default supplied" from an explicit ``default=None``
_MISSING = object()


class UndeclaredRead(KeyError):
    """A stage read an artifact it did not declare in ``requires``."""


class UndeclaredWrite(KeyError):
    """A stage wrote an artifact it did not declare in ``produces``."""


class MissingArtifact(KeyError):
    """A declared requirement was never produced — an upstream stage did not run."""


# ── codecs ────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ArtifactCodec:
    """How one artifact key survives to disk and back.

    ``encode`` must return a JSON-safe value. A key with no registered codec is
    *opaque*: it lives in memory for the run but cannot be replayed, and the rerun
    planner reports that honestly instead of pretending.
    """

    encode: Callable[[Any], Any]
    decode: Callable[[Any], Any]


_CODECS: dict[str, ArtifactCodec] = {}


def register_codec(key: str, encode: Callable[[Any], Any], decode: Callable[[Any], Any]) -> None:
    """Register persistence for an artifact key.

    The kernel registers the plain-data keys; the vision layer registers its own
    dataclasses (extraction plan, dispatch result) at import time, so the kernel
    never has to import vision.
    """
    _CODECS[key] = ArtifactCodec(encode=encode, decode=decode)


def has_codec(key: str) -> bool:
    return key in _CODECS


def _identity(value: Any) -> Any:
    return value


def _encode_paths(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return [str(p) for p in value]
    return str(value)


def _decode_paths(value: Any) -> Any:
    if isinstance(value, list):
        return [Path(p) for p in value]
    return Path(value)


def register_json_codec(key: str) -> None:
    """Plain JSON-safe artifact (dict / list / str / number / bool / None)."""
    register_codec(key, _identity, _identity)


def register_path_codec(key: str) -> None:
    """Filesystem paths — stored as strings, restored as ``Path``."""
    register_codec(key, _encode_paths, _decode_paths)


# ── the bus ───────────────────────────────────────────────────────────────────

class ArtifactBus:
    """The run's shared artifact store. Stages never touch this directly — they
    get a :class:`ScopedBus` bound to their own declaration."""

    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        self._data: dict[str, Any] = dict(initial or {})
        #: keys restored from a previous run rather than produced this run
        self.replayed: set[str] = set()
        #: every (stage, key) access, for auditing what a stage really touched
        self.reads: list[tuple[str, str]] = []
        self.writes: list[tuple[str, str]] = []

    # ── plain access (orchestrator-level, not stage-level) ──
    def has(self, key: str) -> bool:
        return key in self._data

    def peek(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def seed(self, key: str, value: Any) -> None:
        """Place an artifact with no producing stage (the source document)."""
        self._data[key] = value

    def keys(self) -> set[str]:
        return set(self._data)

    def drop(self, keys: set[str]) -> None:
        """Invalidate artifacts whose producer is about to rerun."""
        for key in keys:
            self._data.pop(key, None)
            self.replayed.discard(key)

    def scoped(self, stage_id: str, requires: tuple[str, ...], produces: tuple[str, ...]) -> ScopedBus:
        return ScopedBus(self, stage_id, frozenset(requires), frozenset(produces))

    # ── persistence ──
    def restorable(self, keys: set[str]) -> bool:
        """True when every key has a codec — i.e. a rerun can replay them."""
        return all(has_codec(k) for k in keys)

    def opaque_keys(self) -> set[str]:
        return {k for k in self._data if not has_codec(k)}

    def save(self, job_dir: Path) -> bool:
        """Persist every codec-backed artifact. Best-effort, like the trace itself."""
        try:
            out: dict[str, Any] = {}
            for key, value in self._data.items():
                codec = _CODECS.get(key)
                if codec is None:
                    continue
                try:
                    encoded = codec.encode(value)
                    json.dumps(encoded, default=str)   # prove it round-trips
                except Exception:  # noqa: BLE001 — a bad codec must not lose the run
                    continue
                out[key] = encoded
            path = Path(job_dir) / "trace" / ARTIFACTS_DIR
            path.mkdir(parents=True, exist_ok=True)
            tmp = path / "artifacts.json.tmp"
            tmp.write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
            tmp.replace(path / "artifacts.json")
            return True
        except Exception:  # noqa: BLE001
            return False

    @classmethod
    def load(cls, job_dir: Path) -> ArtifactBus:
        """Restore a persisted bus. Unknown keys are dropped rather than guessed."""
        bus = cls()
        try:
            path = Path(job_dir) / "trace" / ARTIFACTS_DIR / "artifacts.json"
            if not path.is_file():
                return bus
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return bus
        for key, encoded in (raw or {}).items():
            codec = _CODECS.get(key)
            if codec is None:
                continue
            try:
                bus._data[key] = codec.decode(encoded)
                bus.replayed.add(key)
            except Exception:  # noqa: BLE001
                continue
        return bus


class ScopedBus:
    """A stage's only view of the bus. Reads outside ``requires`` and writes
    outside ``produces`` raise — that is the whole point of this class."""

    def __init__(
        self,
        bus: ArtifactBus,
        stage_id: str,
        requires: frozenset[str],
        produces: frozenset[str],
    ) -> None:
        self._bus = bus
        self._stage = stage_id
        self._requires = requires
        self._produces = produces

    def get(self, key: str, default: Any = _MISSING) -> Any:
        if key not in self._requires:
            raise UndeclaredRead(
                f"stage {self._stage!r} read {key!r} without declaring it in requires; "
                f"declared: {sorted(self._requires)}"
            )
        if not self._bus.has(key):
            if default is not _MISSING:
                return default
            raise MissingArtifact(
                f"stage {self._stage!r} requires {key!r}, which no upstream stage produced"
            )
        self._bus.reads.append((self._stage, key))
        return self._bus.peek(key)

    def set(self, key: str, value: Any) -> None:
        if key not in self._produces:
            raise UndeclaredWrite(
                f"stage {self._stage!r} wrote {key!r} without declaring it in produces; "
                f"declared: {sorted(self._produces)}"
            )
        self._bus.writes.append((self._stage, key))
        self._bus._data[key] = value
        self._bus.replayed.discard(key)

    def has(self, key: str) -> bool:
        """Declared-requirement presence check — still scoped, so an undeclared
        key raises rather than quietly reporting False."""
        if key not in self._requires:
            raise UndeclaredRead(
                f"stage {self._stage!r} probed {key!r} without declaring it in requires"
            )
        return self._bus.has(key)


# ── default codec registrations (plain-data artifacts) ────────────────────────
# Registered here so the kernel's own artifact vocabulary is replayable out of the
# box. Vision registers its dataclass-backed keys at import time.

for _key in (
    "ocr_payload", "ocr_text", "doc_markdown", "source_pages",
    "part_family", "part_family_estimate", "part_catalog",
    "base_profile", "features", "dimensions", "sketch_ir",
    "cad_plan", "cad_artifacts", "verify_report", "envelope",
):
    register_json_codec(_key)

register_path_codec("source_doc")
