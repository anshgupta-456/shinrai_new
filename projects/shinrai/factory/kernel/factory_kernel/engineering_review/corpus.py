"""Cross-run capability heatmap (§14).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

One review says what happened to one drawing. This says what keeps happening —
which is the only view that can direct a roadmap.

Three rules are inherited verbatim from :mod:`factory_kernel.capability`, because
a heatmap that breaks any of them will send someone to fix the wrong thing:

1. **Minimum-n gating.** A rate over three drawings is noise. Cells below the
   threshold report ``sufficient=False`` and render grey — *unmeasured*, which is
   a labelling instruction, not a bad score.
2. **Runs are only comparable when the vocabulary and pipeline match.** Mixing
   them makes a version bump read as a regression.
3. **Recall never travels alone.** A capability rate is reported next to the
   near-miss share, because "60% correct" and "60% correct, 35% near miss" call
   for completely different work.

Filtering is by the dimensions an engineer actually slices on — drawing type,
difficulty, failure category, pipeline revision — and every filter is applied to
whole reviews before any aggregation, so a filtered cell is never a subset of a
number computed against a different denominator.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from factory_kernel.capability import MIN_SAMPLES, wilson
from factory_kernel.concepts import CONCEPTS
from factory_kernel.trace import StageId, stage_index

from .model import Correctness, EngineeringReview, RiskBand


class CapabilityFilter(BaseModel):
    """Slice selector. An unset field does not filter."""

    model_config = ConfigDict(extra="ignore")
    drawing_type: str | None = None
    difficulty: str | None = None
    #: root-cause stage — "which drawings failed for this reason"
    failure_category: str | None = None
    pipeline_sha: str | None = None
    part_family: str | None = None

    def matches(self, review: EngineeringReview) -> bool:
        meta = review.meta
        if self.drawing_type and self.drawing_type.lower() not in meta.drawing_type.lower():
            return False
        if self.difficulty and self.difficulty != meta.difficulty:
            return False
        if self.pipeline_sha and self.pipeline_sha != (meta.pipeline_sha or ""):
            return False
        if self.part_family and self.part_family.lower() != meta.part_family.lower():
            return False
        if self.failure_category:
            stage = review.root_cause.stage
            if (stage.value if stage else "none") != self.failure_category:
                return False
        return True


class CapabilityCell(BaseModel):
    """One (stage, concept) cell across the filtered corpus."""

    model_config = ConfigDict(extra="ignore")
    stage: StageId
    concept: str
    label_en: str = ""
    correct: int = 0
    near_miss: int = 0
    incorrect: int = 0
    unsupported: int = 0

    @property
    def n(self) -> int:
        return self.correct + self.near_miss + self.incorrect + self.unsupported

    @property
    def rate(self) -> float | None:
        return None if self.n == 0 else self.correct / self.n

    @property
    def near_miss_rate(self) -> float | None:
        return None if self.n == 0 else self.near_miss / self.n

    @property
    def sufficient(self) -> bool:
        return self.n >= MIN_SAMPLES

    @property
    def interval(self) -> tuple[float, float]:
        return wilson(self.correct, self.n)

    def band(self) -> str:
        if not self.sufficient:
            return "grey"
        r = self.rate or 0.0
        return "green" if r >= 0.90 else "amber" if r >= 0.70 else "red"

    def label(self) -> str:
        if not self.sufficient:
            return f"n={self.n} (insufficient)"
        lo, hi = self.interval
        near = f" · {self.near_miss_rate:.0%} near" if self.near_miss else ""
        return f"{self.rate:.0%} [{lo:.0%}–{hi:.0%}] n={self.n}{near}"


class TrustSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")
    level: str
    label_en: str = ""
    mean_effective: float = 0.0
    #: how often this level was the one that limited a downstream level
    capped_others: int = 0
    unmeasured: int = 0
    n: int = 0


class CorpusReview(BaseModel):
    """The cross-run view. Every count is over the FILTERED set."""

    model_config = ConfigDict(extra="ignore")
    schema_version: str = "engineering-review-corpus/v1"
    filter: CapabilityFilter = Field(default_factory=CapabilityFilter)
    drawings: int = 0
    drawings_matched: int = 0
    min_samples: int = MIN_SAMPLES

    cells: list[CapabilityCell] = Field(default_factory=list)
    unmeasured_cells: int = 0
    weakest: list[CapabilityCell] = Field(default_factory=list)
    #: cells where near misses dominate — closest to being fixed, highest leverage
    nearest_to_correct: list[CapabilityCell] = Field(default_factory=list)

    trust: list[TrustSummary] = Field(default_factory=list)
    mean_engineering_trust: float | None = None
    risk_distribution: dict[str, int] = Field(default_factory=dict)
    root_cause_distribution: list[dict[str, Any]] = Field(default_factory=list)
    blocking_rules: list[dict[str, Any]] = Field(default_factory=list)
    missing_information: list[dict[str, Any]] = Field(default_factory=list)
    observability_gaps: list[dict[str, Any]] = Field(default_factory=list)
    #: values available to filter on, so the UI never has to guess them
    available: dict[str, list[str]] = Field(default_factory=dict)


def _rank(counter: dict[str, int]) -> list[dict[str, Any]]:
    return [
        {"key": k, "count": v}
        for k, v in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def aggregate(
    reviews: Iterable[EngineeringReview],
    *,
    selector: CapabilityFilter | None = None,
) -> CorpusReview:
    """Aggregate persisted reviews into the capability heatmap."""
    selector = selector or CapabilityFilter()
    all_reviews = [r for r in reviews if r.ran]
    matched = [r for r in all_reviews if selector.matches(r)]

    cells: dict[tuple[StageId, str], CapabilityCell] = {}
    trust_totals: dict[str, list[float]] = defaultdict(list)
    trust_labels: dict[str, str] = {}
    capped_by: dict[str, int] = defaultdict(int)
    unmeasured_levels: dict[str, int] = defaultdict(int)
    risk_counts: dict[str, int] = defaultdict(int)
    root_causes: dict[str, int] = defaultdict(int)
    blocking: dict[str, int] = defaultdict(int)
    missing: dict[str, int] = defaultdict(int)
    gaps: dict[str, int] = defaultdict(int)
    overall: list[float] = []

    for review in matched:
        for n in review.near_misses:
            if n.owner is None:
                continue
            key = (n.owner, n.concept)
            cell = cells.get(key)
            if cell is None:
                spec = CONCEPTS.get(n.concept)
                cell = CapabilityCell(
                    stage=n.owner, concept=n.concept,
                    label_en=spec.label_en if spec else n.label_en or n.concept,
                )
                cells[key] = cell
            if n.outcome is Correctness.CORRECT:
                cell.correct += 1
            elif n.outcome is Correctness.NEAR_MISS:
                cell.near_miss += 1
            elif n.outcome is Correctness.INCORRECT:
                cell.incorrect += 1
            else:
                cell.unsupported += 1

        for m in review.trust.metrics:
            trust_labels[m.level.value] = m.label_en
            if m.measured:
                trust_totals[m.level.value].append(m.effective)
            else:
                unmeasured_levels[m.level.value] += 1
            if m.capped_by is not None:
                capped_by[m.capped_by.value] += 1

        overall.append(review.trust.overall)
        risk_counts[review.risk.band.value] += 1
        stage = review.root_cause.stage
        root_causes[stage.value if stage else "none"] += 1
        for v in review.rule_violations:
            if v.blocking:
                blocking[v.code] += 1
        for info in review.missing_information:
            missing[info.key] += 1
        for gap in review.observability:
            gaps[gap.stage.value] += 1

    ordered = sorted(cells.values(), key=lambda c: (stage_index(c.stage), c.concept))
    scored = [c for c in ordered if c.sufficient]

    trust_summary = [
        TrustSummary(
            level=level,
            label_en=trust_labels.get(level, level),
            mean_effective=round(sum(values) / len(values), 4) if values else 0.0,
            capped_others=capped_by.get(level, 0),
            unmeasured=unmeasured_levels.get(level, 0),
            n=len(values),
        )
        for level, values in sorted(trust_totals.items())
    ]

    return CorpusReview(
        filter=selector,
        drawings=len(all_reviews),
        drawings_matched=len(matched),
        cells=ordered,
        unmeasured_cells=sum(1 for c in ordered if not c.sufficient),
        weakest=sorted(scored, key=lambda c: (c.rate or 0.0, c.concept))[:8],
        # Highest leverage: mostly near misses rather than mostly absent. These are
        # the capabilities one fix away from working, which is where effort pays.
        nearest_to_correct=sorted(
            (c for c in scored if (c.near_miss_rate or 0) > 0),
            key=lambda c: (-(c.near_miss_rate or 0.0), c.concept),
        )[:8],
        trust=trust_summary,
        mean_engineering_trust=round(sum(overall) / len(overall), 4) if overall else None,
        risk_distribution={
            band.value: risk_counts.get(band.value, 0) for band in RiskBand
        },
        root_cause_distribution=_rank(dict(root_causes)),
        blocking_rules=_rank(dict(blocking)),
        missing_information=_rank(dict(missing)),
        observability_gaps=_rank(dict(gaps)),
        available={
            "drawing_type": sorted({r.meta.drawing_type for r in all_reviews if r.meta.drawing_type}),
            "difficulty": sorted({r.meta.difficulty for r in all_reviews if r.meta.difficulty}),
            "part_family": sorted({r.meta.part_family for r in all_reviews if r.meta.part_family}),
            "failure_category": sorted({
                (r.root_cause.stage.value if r.root_cause.stage else "none")
                for r in all_reviews
            }),
            "pipeline_sha": sorted({r.meta.pipeline_sha for r in all_reviews if r.meta.pipeline_sha}),
        },
    )


def heatmap_rows(corpus: CorpusReview) -> list[dict[str, Any]]:
    """Flat rows for the CLI and the review UI."""
    return [
        {
            "stage": c.stage.value,
            "concept": c.concept,
            "label_en": c.label_en,
            "correct": c.correct,
            "near_miss": c.near_miss,
            "incorrect": c.incorrect,
            "unsupported": c.unsupported,
            "n": c.n,
            "rate": c.rate,
            "near_miss_rate": c.near_miss_rate,
            "band": c.band(),
            "label": c.label(),
            "sufficient": c.sufficient,
        }
        for c in corpus.cells
    ]
