"""datasets/base.py — the common dataset interface (fixes W6).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every corpus — internal SketchIR goldens, customer PDF tiers, or a downloaded
public set — is plugged in behind ONE interface, so adding a dataset is a new
adapter class + a config entry, never a runner change (Open/Closed).

Each dataset exposes exactly the five things the spec calls for:
  * image location   — :attr:`Sample.images` (+ ``describe()['image_location']``)
  * annotations      — :attr:`Sample.golden`  (+ ``describe()['annotations']``)
  * metadata         — :attr:`Sample.metadata`
  * split            — :meth:`Dataset.splits` / the ``split`` selector
  * evaluation adapter — :meth:`Dataset.eval_adapter` (:class:`GoldenAdapter`)
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator


class DatasetUnavailable(RuntimeError):
    """Raised when a dataset's data is not present (not downloaded, root unset, …).

    Surfaced by the registry as a *skip-with-reason*, never as a crash — a public
    set that hasn't been fetched must not abort enumeration of the internal ones."""

    def __init__(self, key: str, reason: str):
        super().__init__(f"dataset '{key}' unavailable: {reason}")
        self.key = key
        self.reason = reason


@dataclass
class Sample:
    """One evaluable unit. Unlabeled samples (``golden is None``) still run through
    the pipeline (for outcome/honesty metrics); labeled ones are scored for accuracy."""

    sample_id: str
    dataset: str
    images: list[Path] = field(default_factory=list)   # rendered/drawing image(s) on disk
    source: Path | None = None                          # original artifact (PDF) when applicable
    golden: dict | None = None                          # ground-truth annotation
    tier: str | None = None                             # difficulty / split label
    language: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_labeled(self) -> bool:
        return self.golden is not None


# golden_kind → the metric keys that can score it (Phase 5 dispatches on this).
GOLDEN_KIND_METRICS: dict[str, list[str]] = {
    "sketchir": ["eud_facets", "geometry_prf", "pipeline_outcome"],
    "expected_geometry": ["geometry_honesty", "pipeline_outcome"],
    "layout_boxes": ["layout_map"],
    "kv": ["kv_f1"],
    "none": [],
}


class GoldenAdapter:
    """Declares a dataset's ground-truth family so heterogeneous goldens (SketchIR
    JSON, expected-geometry, layout boxes, KV) map onto shared metrics without a
    metric ever knowing which dataset it came from. Subclass ``normalize`` when a
    dataset needs real canonicalisation."""

    def __init__(self, golden_kind: str = "none", metrics: list[str] | None = None):
        self.golden_kind = golden_kind
        self._metrics = metrics

    def applicable_metrics(self) -> list[str]:
        if self._metrics is not None:
            return self._metrics
        return GOLDEN_KIND_METRICS.get(self.golden_kind, [])

    def normalize(self, golden: dict | None) -> dict | None:
        return golden


def infer_tier_from_ir(golden: dict | None) -> str:
    """Difficulty tier from an explicit label, else inferred from hole count —
    the same rule v1's ``factory_bench._tier_of`` used, kept identical for parity."""
    if not golden:
        return "unknown"
    meta = golden.get("meta") or {}
    label = meta.get("tier") or golden.get("tier")
    if label:
        return str(label)
    holes = sum(1 for f in (golden.get("features") or []) if (f.get("kind") or "") == "hole")
    if holes >= 4:
        return "complex"
    if holes >= 1:
        return "standard"
    return "easy"


def guess_language(*texts: str) -> str:
    """'ja' when any CJK/kana codepoint appears, else 'en' — a cheap tag, not a claim."""
    for t in texts:
        for ch in t or "":
            if "぀" <= ch <= "ヿ" or "一" <= ch <= "鿿":
                return "ja"
    return "en"


class Dataset(ABC):
    """Common base. Adapters implement :meth:`_load` (stream Samples) and
    :attr:`golden_kind`; the base handles split filtering, sample-cap limits,
    caching, availability, and ``describe()``."""

    adapter_name: str = "base"
    golden_kind: str = "none"

    def __init__(
        self,
        *,
        key: str,
        root: Path,
        entry: dict[str, Any] | None = None,
        language: str | None = None,
        split: str = "all",
        max_samples: int | None = None,
    ):
        self.key = key
        self.name = key
        self.root = Path(root)
        self.entry = entry or {}
        self.language = language or self.entry.get("language")
        self.split = split or self.entry.get("split") or "all"
        self.max_samples = max_samples
        self._cache: list[Sample] | None = None

    # ── adapter contract ─────────────────────────────────────────────────────
    @abstractmethod
    def _load(self) -> Iterator[Sample]:
        """Stream every sample (pre-filter). The base applies split + cap."""

    def check_available(self) -> None:
        """Raise :class:`DatasetUnavailable` when the data is missing. Adapters
        override with a specific, actionable reason. Default: root must exist."""
        if not self.root.exists():
            raise DatasetUnavailable(self.key, f"root not found: {self.root}")

    def image_location(self) -> str:
        return str(self.root)

    # ── shared behaviour ─────────────────────────────────────────────────────
    def _in_split(self, sample: Sample) -> bool:
        return self.split in ("all", None) or sample.tier == self.split

    def samples(self) -> list[Sample]:
        """Materialise (once) the filtered, capped sample list."""
        if self._cache is None:
            out: list[Sample] = []
            for s in self._load():
                if not self._in_split(s):
                    continue
                out.append(s)
                if self.max_samples and len(out) >= self.max_samples:
                    break
            self._cache = out
        return self._cache

    def __iter__(self) -> Iterator[Sample]:
        return iter(self.samples())

    def __len__(self) -> int:
        return len(self.samples())

    def splits(self) -> list[str]:
        tiers = sorted({s.tier for s in self.samples() if s.tier})
        return tiers or ["all"]

    def eval_adapter(self) -> GoldenAdapter:
        return GoldenAdapter(self.golden_kind)

    def describe(self) -> dict[str, Any]:
        ss = self.samples()
        labeled = sum(1 for s in ss if s.is_labeled)
        return {
            "name": self.name,
            "adapter": self.adapter_name,
            "root": str(self.root),
            "count": len(ss),
            "labeled": labeled,
            "image_location": self.image_location(),
            "annotations": self.golden_kind,
            "splits": self.splits(),
            "language": self.language,
            "eval_adapter": {
                "golden_kind": self.golden_kind,
                "metrics": self.eval_adapter().applicable_metrics(),
            },
            "sample_preview": [s.sample_id for s in ss[:3]],
        }
