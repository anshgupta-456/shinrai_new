"""Stage Capability metrics — how good is each stage at each engineering decision?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: ADR-0008 §5/§6/§7.

Coverage says *what* the pipeline understood. Root cause says *where* it failed.
Capability says **how capable a given stage is at a given decision**, across a corpus:

    Feature Recognition · through holes   99.1%
    Feature Recognition · chamfers        63.7%
    Feature Recognition · threads         36.4%

Coverage and Capability measure different things and must not be conflated:

* **Coverage** is end-to-end concept recall — *forgiving* of internal repair. If Feature
  Recognition misses a chamfer and ``cad_j_repair`` restores it, coverage scores a hit.
* **Capability** is stage-local — *unforgiving*. The same case is a Feature Recognition
  miss, which is exactly what you need to know: detection is weak even though the
  pipeline recovered.

**No new labels are required.** ADR-0007 already snapshots the Engineering IR after every
stage, so a stage's own output is observable:

    capability(stage S, concept C) =
        given the expected reading asserts C,
        was C present in the IR at the moment S finished?

Three rules keep the numbers from lying, all enforced here:

1. **Cascade exclusion.** A stage starved by a dead dependency is not scored. Without
   this an OCR outage tanks Feature Recognition and the roadmap points at the wrong stage.
2. **Unobservable ≠ failed.** If a stage never published output for a concept, the sample
   is excluded, not counted as a miss.
3. **Minimum-n gating.** A rate over 3 samples is noise. Cells below the threshold report
   ``sufficient=False`` and must render grey, never as a colour.
"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from factory_kernel.concepts import (
    CONCEPT_VOCAB_VERSION,
    CONCEPTS,
    ConceptKind,
    ExpectedUnderstanding,
    concepts_in_ir,
)
from factory_kernel.trace import (
    EngineeringTrace,
    StageId,
    StageStatus,
    stage_index,
)

#: Below this many scored samples a rate is noise. A red cell backed by three drawings
#: will misdirect the roadmap the heatmap exists to produce.
MIN_SAMPLES = 5

IRLookup = Callable[[str], "dict[str, Any] | None"]


class Outcome(str, Enum):
    HIT = "hit"
    MISS = "miss"
    #: scored neither way — see ExclusionReason
    EXCLUDED = "excluded"


class ExclusionReason(str, Enum):
    NONE = ""
    #: the owning stage was blocked or starved by an upstream dependency failure
    CASCADE = "cascade"
    #: the stage ran but never published output through which this concept is visible
    UNOBSERVABLE = "unobservable"
    #: the owning stage did not run at all on this drawing
    STAGE_ABSENT = "stage_absent"


class CapabilitySample(BaseModel):
    """One (drawing, stage, concept) observation."""

    model_config = ConfigDict(extra="ignore")
    drawing_id: str
    stage: StageId
    concept: str
    outcome: Outcome
    reason: ExclusionReason = ExclusionReason.NONE
    difficulty: str = "unknown"
    #: whether the expectation was evidence-backed; unevidenced expectations are
    #: hypotheses and are excluded from scoring by default
    evidenced: bool = True


class RunKey(BaseModel):
    """Runs are only comparable when these match. A vocabulary bump changes the
    denominator, so without this a version change reads as a regression."""

    model_config = ConfigDict(frozen=True)
    vocab_version: str = CONCEPT_VOCAB_VERSION
    corpus_version: str = "unknown"
    pipeline_sha: str | None = None
    model_id: str | None = None
    expected_source: str = "deterministic"
    #: "expected" (agreement, no labels) or "golden" (correctness, labeled subset)
    against: str = "expected"


def wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval — honest at small n, where the naive interval is not."""
    if n == 0:
        return (0.0, 1.0)
    p = hits / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0.0, centre - margin), min(1.0, centre + margin))


class CapabilityCell(BaseModel):
    """One (stage, concept, difficulty) cell of the heatmap."""

    model_config = ConfigDict(extra="ignore")
    stage: StageId
    concept: str
    difficulty: str = "all"
    hits: int = 0
    misses: int = 0
    excluded: int = 0
    exclusions: dict[str, int] = Field(default_factory=dict)

    @property
    def n(self) -> int:
        """Scored samples. Exclusions deliberately do NOT count."""
        return self.hits + self.misses

    @property
    def rate(self) -> float | None:
        return None if self.n == 0 else self.hits / self.n

    @property
    def interval(self) -> tuple[float, float]:
        return wilson(self.hits, self.n)

    @property
    def sufficient(self) -> bool:
        return self.n >= MIN_SAMPLES

    def band(self) -> str:
        """Heatmap colour. Insufficient evidence is GREY — a different and more
        useful statement than red."""
        if not self.sufficient:
            return "grey"
        r = self.rate or 0.0
        return "green" if r >= 0.90 else "amber" if r >= 0.70 else "red"

    def label(self) -> str:
        if not self.sufficient:
            return f"n={self.n} (insufficient)"
        lo, hi = self.interval
        return f"{self.rate:.0%} [{lo:.0%}–{hi:.0%}] n={self.n}"


class CapabilityReport(BaseModel):
    model_config = ConfigDict(extra="ignore")
    run: RunKey = Field(default_factory=RunKey)
    cells: list[CapabilityCell] = Field(default_factory=list)
    drawings: int = 0
    min_samples: int = MIN_SAMPLES

    def cell(self, stage: StageId, concept: str, difficulty: str = "all") -> CapabilityCell | None:
        return next(
            (c for c in self.cells
             if c.stage is stage and c.concept == concept and c.difficulty == difficulty),
            None,
        )

    def by_stage(self, stage: StageId, difficulty: str = "all") -> list[CapabilityCell]:
        return [c for c in self.cells if c.stage is stage and c.difficulty == difficulty]

    def scored(self) -> list[CapabilityCell]:
        return [c for c in self.cells if c.sufficient]

    def grey(self) -> list[CapabilityCell]:
        """Cells without enough evidence — this doubles as the labeling worklist."""
        return [c for c in self.cells if not c.sufficient and c.difficulty == "all"]


# ── scoring one drawing ───────────────────────────────────────────────────────

#: Concepts observable in the Engineering IR the owning stage published.
_IR_OBSERVABLE = frozenset({
    ConceptKind.BASE, ConceptKind.FEATURE, ConceptKind.RELATIONSHIP, ConceptKind.OPERATION,
})

#: Concepts observable in a stage's `understanding` block instead of the IR, with the
#: key that carries them.
_UNDERSTANDING_KEYS: dict[str, tuple[str, ...]] = {
    "units": ("units",),
    "projection": ("projection",),
    "view_set": ("pages_read", "page_views", "views"),
    "part_family": ("part_type", "part_family"),
    "manufacturing_process": ("estimated_process", "manufacturing_process"),
    "material": ("material",),
}


def _owning_stage_entry(trace: EngineeringTrace, stage: StageId):
    """Latest attempt of the owning stage, or None if it never ran."""
    return trace.latest(stage)


def _excluded_by_cascade(entry) -> bool:
    """ADR-0007 fault classes: a blocked stage, or one that produced nothing at all,
    was not given a fair chance and must not be scored."""
    if entry is None:
        return False
    if entry.status in (StageStatus.BLOCKED, StageStatus.SKIPPED):
        return True
    return entry.confidence == 0.0 and entry.status is StageStatus.DEGRADED


def _ir_at_stage(trace: EngineeringTrace, stage: StageId, ir_lookup: IRLookup | None) -> dict[str, Any] | None:
    """The Engineering IR as it stood when ``stage`` finished — the whole reason
    capability needs no per-stage labels."""
    if ir_lookup is None:
        return None
    entry = trace.latest(stage)
    if entry is None or entry.ir_version_after is None:
        return None
    version = trace.ir_version(entry.ir_version_after)
    return ir_lookup(version.sha256) if version else None


def score_drawing(
    *,
    drawing_id: str,
    trace: EngineeringTrace,
    expected: ExpectedUnderstanding,
    ir_lookup: IRLookup | None = None,
    difficulty: str = "unknown",
    score_hypotheses: bool = False,
) -> list[CapabilitySample]:
    """Per-(stage, concept) observations for one drawing.

    Only concepts the expected reading ASSERTS are scored — capability is recall of
    what the drawing actually communicates. Unevidenced expectations are hypotheses
    and are skipped unless ``score_hypotheses`` is set.
    """
    samples: list[CapabilitySample] = []

    for claim in expected.claims:
        if not claim.present:
            continue
        spec = CONCEPTS.get(claim.key)
        if spec is None:
            continue                                  # not in this vocabulary version
        if not claim.evidenced and not score_hypotheses:
            continue

        stage = spec.owner
        entry = _owning_stage_entry(trace, stage)

        def sample(outcome: Outcome, reason: ExclusionReason = ExclusionReason.NONE):
            return CapabilitySample(
                drawing_id=drawing_id, stage=stage, concept=claim.key,
                outcome=outcome, reason=reason, difficulty=difficulty,
                evidenced=claim.evidenced,
            )

        if entry is None:
            samples.append(sample(Outcome.EXCLUDED, ExclusionReason.STAGE_ABSENT))
            continue
        if _excluded_by_cascade(entry):
            samples.append(sample(Outcome.EXCLUDED, ExclusionReason.CASCADE))
            continue

        if spec.kind in _IR_OBSERVABLE:
            ir = _ir_at_stage(trace, stage, ir_lookup)
            if ir is None:
                # The stage ran but never published an IR — on the deterministic lane
                # `parse_drawing_pages` (Feature Recognition) does not snapshot. Its
                # capability is genuinely unobservable until the stage adapters land.
                samples.append(sample(Outcome.EXCLUDED, ExclusionReason.UNOBSERVABLE))
                continue
            present = claim.key in concepts_in_ir(ir)
            samples.append(sample(Outcome.HIT if present else Outcome.MISS))
            continue

        keys = _UNDERSTANDING_KEYS.get(claim.key)
        if not keys:
            samples.append(sample(Outcome.EXCLUDED, ExclusionReason.UNOBSERVABLE))
            continue
        understanding = entry.understanding or {}
        got = next((understanding[k] for k in keys if understanding.get(k)), None)
        if got is None:
            samples.append(sample(Outcome.MISS))
            continue
        if claim.qualifier and isinstance(got, str):
            hit = claim.qualifier.strip().lower() in got.strip().lower() or got.strip().lower() in claim.qualifier.strip().lower()
            samples.append(sample(Outcome.HIT if hit else Outcome.MISS))
        else:
            samples.append(sample(Outcome.HIT))

    return samples


# ── corpus aggregation ────────────────────────────────────────────────────────

def build_report(
    samples: list[CapabilitySample],
    *,
    run: RunKey | None = None,
    difficulties: tuple[str, ...] = ("easy", "standard", "complex"),
) -> CapabilityReport:
    """Aggregate per-drawing samples into (stage, concept) × difficulty cells.

    Every cell is emitted for the ``all`` slice plus each difficulty, so a grey cell
    is visible rather than silently absent — absence and insufficiency look identical
    otherwise, and only one of them is a labeling instruction.
    """
    buckets: dict[tuple[StageId, str, str], CapabilityCell] = {}

    def cell_for(stage: StageId, concept: str, diff: str) -> CapabilityCell:
        key = (stage, concept, diff)
        if key not in buckets:
            buckets[key] = CapabilityCell(stage=stage, concept=concept, difficulty=diff)
        return buckets[key]

    for s in samples:
        for diff in ("all", s.difficulty):
            if diff != "all" and diff not in difficulties:
                continue
            c = cell_for(s.stage, s.concept, diff)
            if s.outcome is Outcome.HIT:
                c.hits += 1
            elif s.outcome is Outcome.MISS:
                c.misses += 1
            else:
                c.excluded += 1
                c.exclusions[s.reason.value] = c.exclusions.get(s.reason.value, 0) + 1

    cells = sorted(
        buckets.values(),
        key=lambda c: (stage_index(c.stage), c.concept, c.difficulty),
    )
    return CapabilityReport(
        run=run or RunKey(),
        cells=cells,
        drawings=len({s.drawing_id for s in samples}),
    )


BAND_GLYPH = {"green": "🟢", "amber": "🟡", "red": "🔴", "grey": "⬜"}


def heatmap_rows(
    report: CapabilityReport,
    *,
    difficulties: tuple[str, ...] = ("easy", "standard", "complex"),
) -> list[dict[str, Any]]:
    """Capability × difficulty grid — one row per (stage, concept)."""
    seen: list[tuple[StageId, str]] = []
    for c in report.cells:
        if (c.stage, c.concept) not in seen:
            seen.append((c.stage, c.concept))

    rows: list[dict[str, Any]] = []
    for stage, concept in seen:
        overall = report.cell(stage, concept, "all")
        row: dict[str, Any] = {
            "stage": stage.value,
            "concept": concept,
            "label_en": CONCEPTS[concept].label_en if concept in CONCEPTS else concept,
            "overall": overall.label() if overall else "—",
            "overall_band": overall.band() if overall else "grey",
        }
        for diff in difficulties:
            c = report.cell(stage, concept, diff)
            row[diff] = c.band() if c else "grey"
            row[f"{diff}_n"] = c.n if c else 0
        rows.append(row)
    return rows
