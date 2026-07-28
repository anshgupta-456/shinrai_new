"""Deterministic Comparator — what diverged, and which stage owns it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: ADR-0008 §2/§3/§4. Level 1 of the hierarchy:

    Comparator  (deterministic)  → WHAT differs?
    Reviewer    (model, gated)   → WHY did it diverge?   ← only if a divergence exists

**No model runs here.** The model's only job upstream is to produce the second
interpretation; localization is a lookup from divergence type to owning stage. That moves
the epistemics from *"does a model think this is wrong"* to *"do two independent readings
disagree, and which stage owns that property"*.

Comparison happens on **semantics only** — never coordinates. Both sides are projected
into the closed concept vocabulary first (:mod:`factory_kernel.concepts`).

Coverage is emitted alongside, with the three honesty rules from ADR-0008 §4:
recall ships with a precision companion, `vs_expected` and `vs_golden` are never
conflated, and the vocabulary version is stamped on every result.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from factory_kernel.concepts import (
    CONCEPT_VOCAB_VERSION,
    CONCEPTS,
    ConceptClaim,
    ExpectedUnderstanding,
    concepts_in_ir,
    owner_of,
)
from factory_kernel.trace import EvidenceRef, StageId, stage_index


class DivergenceKind(str, Enum):
    """The taxonomy. Each maps to exactly one owning stage via the concept vocabulary."""

    MISSING = "missing"              # Expected asserts it; the IR has nothing
    EXTRA = "extra"                  # the IR asserts it; Expected does not support it
    COUNT_MISMATCH = "count_mismatch"
    QUALIFIER_MISMATCH = "qualifier_mismatch"   # part_family plate vs bracket


class DivergenceSeverity(str, Enum):
    ERROR = "error"      # structural concept, evidenced on the Expected side
    WARN = "warn"        # cosmetic concept, or count disagreement
    INFO = "info"        # unevidenced Expected claim — a hypothesis, not a finding


class Divergence(BaseModel):
    """One semantic disagreement between the two reading paths."""

    model_config = ConfigDict(extra="ignore")
    concept: str
    kind: DivergenceKind
    severity: DivergenceSeverity
    owner: StageId
    expected: Any = None
    actual: Any = None
    #: an unevidenced Expected claim is a HYPOTHESIS — reported, never a root cause
    evidenced: bool = False
    statement_en: str = ""
    statement_ja: str = ""
    evidence: list[EvidenceRef] = Field(default_factory=list)


class Coverage(BaseModel):
    """Engineering understanding as a measured quantity (ADR-0008 §4).

    ``captured / expected`` is RECALL. It ships with ``over_captured`` because recall
    alone is trivially gamed: emit every concept always and score 100%.
    """

    model_config = ConfigDict(extra="ignore")
    vocab_version: str = CONCEPT_VOCAB_VERSION
    #: "expected" (no labels needed, all drawings) or "golden" (labeled subset only).
    #: Never conflate: the first measures AGREEMENT, the second measures CORRECTNESS.
    against: str = "expected"
    expected_concepts: list[str] = Field(default_factory=list)
    captured_concepts: list[str] = Field(default_factory=list)
    missed_concepts: list[str] = Field(default_factory=list)
    over_captured: list[str] = Field(default_factory=list)

    @property
    def score(self) -> float | None:
        n = len(self.expected_concepts)
        return None if n == 0 else len(self.captured_concepts) / n

    def summary(self) -> str:
        n = len(self.expected_concepts)
        if n == 0:
            return "no expected concepts — coverage undefined"
        return f"{len(self.captured_concepts)}/{n} = {self.score:.0%}"


class ComparisonResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    vocab_version: str = CONCEPT_VOCAB_VERSION
    expected_source: str = "deterministic"
    against: str = "expected"
    divergences: list[Divergence] = Field(default_factory=list)
    coverage: Coverage = Field(default_factory=Coverage)

    @property
    def diverged(self) -> bool:
        """Whether Level 2 (the Reviewer) should run at all."""
        return any(d.severity is not DivergenceSeverity.INFO for d in self.divergences)

    def earliest_owner(self) -> StageId | None:
        """Earliest stage (execution order) owning an actionable divergence.

        Hypotheses (INFO) are excluded: an unevidenced claim from the reasoner must
        never on its own send someone to fix a stage.
        """
        actionable = [d for d in self.divergences if d.severity is not DivergenceSeverity.INFO]
        if not actionable:
            return None
        return min(actionable, key=lambda d: (stage_index(d.owner), d.concept)).owner


# ── comparison ────────────────────────────────────────────────────────────────

def _severity(
    concept_key: str,
    kind: DivergenceKind,
    claim: ConceptClaim | None,
    *,
    expected_source: str = "deterministic",
) -> DivergenceSeverity:
    if kind is DivergenceKind.MISSING:
        if claim is not None and not claim.evidenced:
            return DivergenceSeverity.INFO          # hypothesis, not a finding
        spec = CONCEPTS.get(concept_key)
        return DivergenceSeverity.ERROR if (spec and spec.structural) else DivergenceSeverity.WARN
    if kind is DivergenceKind.EXTRA:
        # "The pipeline asserts something the independent reading did not support."
        #
        # At Tier 1 that is usually the READER'S blind spot, not the pipeline's error:
        # a deterministic text reader cannot see a chamfer that is drawn but never
        # labelled, and it does not claim `units` at all on many sheets. Treating that
        # as a finding would let reader gaps hijack root-cause localisation — during
        # development, a missing `units` claim (owned by Drawing Understanding)
        # out-ranked a genuinely missing chamfer, because it sits earlier in execution
        # order. So EXTRA is INFO here: visible in the table, never localising.
        #
        # Tier 2 has real recall, so an unsupported pipeline concept there is a
        # possible fabrication and is promoted to WARN.
        return (
            DivergenceSeverity.INFO
            if expected_source == "deterministic"
            else DivergenceSeverity.WARN
        )
    return DivergenceSeverity.WARN


def compare(
    expected: ExpectedUnderstanding,
    ir: dict[str, Any] | None,
    *,
    against: str = "expected",
) -> ComparisonResult:
    """Compare an independent reading against the pipeline's Engineering IR.

    ``against="golden"`` records that ``expected`` was built from verified ground truth
    rather than the Tier-1 reasoner — same machinery, different epistemic status, and
    the result says which so the two are never averaged together.
    """
    actual = concepts_in_ir(ir)
    exp_present = {c.key: c for c in expected.claims if c.present}

    divergences: list[Divergence] = []

    for key, claim in sorted(exp_present.items()):
        owner = owner_of(key)
        if owner is None:
            continue                      # not in this vocabulary version — ignore, don't guess
        spec = CONCEPTS[key]
        if key not in actual:
            sev = _severity(key, DivergenceKind.MISSING, claim)
            divergences.append(Divergence(
                concept=key, kind=DivergenceKind.MISSING, severity=sev, owner=owner,
                expected=claim.count or claim.qualifier or True, actual=None,
                evidenced=claim.evidenced, evidence=list(claim.evidence),
                statement_en=(
                    f"{spec.label_en} is indicated by the drawing "
                    f"({claim.basis}) but absent from the Engineering IR."
                ),
                statement_ja=f"図面は{spec.label_ja}を示していますが、Engineering IR にありません。",
            ))
        elif claim.count is not None and actual[key] != claim.count:
            divergences.append(Divergence(
                concept=key, kind=DivergenceKind.COUNT_MISMATCH,
                severity=DivergenceSeverity.WARN, owner=owner,
                expected=claim.count, actual=actual[key], evidenced=claim.evidenced,
                evidence=list(claim.evidence),
                statement_en=(
                    f"{spec.label_en}: drawing indicates {claim.count}, "
                    f"the Engineering IR carries {actual[key]}."
                ),
                statement_ja=f"{spec.label_ja}: 図面は {claim.count} 件、IR は {actual[key]} 件です。",
            ))

    for key in sorted(set(actual) - set(exp_present)):
        owner = owner_of(key)
        spec = CONCEPTS.get(key)
        if owner is None or spec is None:
            continue
        divergences.append(Divergence(
            concept=key, kind=DivergenceKind.EXTRA,
            severity=_severity(key, DivergenceKind.EXTRA, None,
                               expected_source=expected.source),
            owner=owner,
            expected=None, actual=actual[key], evidenced=False,
            statement_en=(
                f"{spec.label_en} appears in the Engineering IR but the independent "
                "reading found no support for it in the drawing."
            ),
            statement_ja=f"{spec.label_ja} は IR にありますが、図面からは確認できませんでした。",
        ))

    divergences.sort(key=lambda d: (stage_index(d.owner), d.concept))

    expected_keys = sorted(exp_present)
    captured = sorted(k for k in expected_keys if k in actual)
    coverage = Coverage(
        against=against,
        expected_concepts=expected_keys,
        captured_concepts=captured,
        missed_concepts=sorted(set(expected_keys) - set(captured)),
        over_captured=sorted(set(actual) - set(expected_keys)),
    )

    return ComparisonResult(
        expected_source=expected.source,
        against=against,
        divergences=divergences,
        coverage=coverage,
    )


def divergence_table(result: ComparisonResult) -> list[dict[str, Any]]:
    """Flat rows for the debug UI and the CLI."""
    return [
        {
            "concept": d.concept,
            "kind": d.kind.value,
            "severity": d.severity.value,
            "owner": d.owner.value,
            "expected": d.expected,
            "actual": d.actual,
            "evidenced": d.evidenced,
            "statement_en": d.statement_en,
        }
        for d in result.divergences
    ]
