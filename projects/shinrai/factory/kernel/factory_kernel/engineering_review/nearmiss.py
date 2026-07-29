"""Near-miss detection (§7) — four outcomes, not two.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

Pass/fail throws away the most actionable signal in the whole system. A pipeline
that found seven holes of eight is not "failed" — it is one hole from correct, and
that is a completely different engineering instruction from "the bolt circle was
never seen".

    CORRECT      present, complete, and supported by the drawing
    NEAR MISS    substantially right, with a stated shortfall
    INCORRECT    the drawing communicates it; the model never carried it
    UNSUPPORTED  the model asserts it; nothing in the drawing supports it

``completion`` is the number the trust ladder consumes, so the four outcomes are
not merely labels — a near miss genuinely scores partial credit, which is why a
seven-of-eight bolt circle depresses Feature Trust without collapsing it.

Everything is read from what ADR-0008 already computed: the comparator's
divergences, the concept knowledge graph's required properties, and the
information-loss lifecycles. No new inference.
"""
from __future__ import annotations

from factory_kernel.comparator import DivergenceKind
from factory_kernel.concepts import CONCEPTS, REQUIRED_PROPERTIES, ConceptKind, owner_of
from factory_kernel.semantic_flow import LifecycleEvent

from .context import ReviewContext
from .model import Correctness, NearMissAssessment, TraceRef, TraceRefKind

#: A count shortfall at or above this fraction is "nearly there" rather than wrong.
NEAR_MISS_FLOOR = 0.5

#: Concept kinds that describe SHAPE. Only these carry a structural/cosmetic
#: distinction; a missing material or tolerance is neither.
_GEOMETRY_KINDS = frozenset({
    ConceptKind.BASE, ConceptKind.FEATURE, ConceptKind.RELATIONSHIP, ConceptKind.OPERATION,
})


def _ref(concept: str, ctx: ReviewContext) -> list[TraceRef]:
    owner = owner_of(concept)
    return [TraceRef(
        kind=TraceRefKind.CONCEPT, ref=concept, stage=owner,
        detail_en=f"expected by the independent reading; owner is {owner.value if owner else 'unassigned'}",
    )]


def _label(concept: str) -> str:
    spec = CONCEPTS.get(concept)
    return spec.label_en if spec else concept


def _lifecycle(ctx: ReviewContext, concept: str):
    if not ctx.has_dual_path:
        return None
    return next(
        (lc for lc in ctx.dual.loss.lifecycles if lc.concept == concept),  # type: ignore[union-attr]
        None,
    )


def assess(ctx: ReviewContext) -> list[NearMissAssessment]:
    """Classify every concept this run had an opinion about."""
    if not ctx.has_dual_path:
        return _assess_without_second_reading(ctx)

    dual = ctx.dual
    assert dual is not None
    out: list[NearMissAssessment] = []
    seen: set[str] = set()

    divergence_by_concept = {d.concept: d for d in dual.comparison.divergences}
    expected = ctx.expected_concepts()

    for concept in sorted(expected):
        seen.add(concept)
        spec = CONCEPTS.get(concept)
        owner = owner_of(concept)
        div = divergence_by_concept.get(concept)
        life = _lifecycle(ctx, concept)
        gaps = ctx.incomplete.get(concept) or []
        provenance = _ref(concept, ctx)

        # ── never reached the model ──
        if div is not None and div.kind is DivergenceKind.MISSING:
            entered = life is not None and any(
                e.event is LifecycleEvent.DETECTED for e in life.events
            )
            if entered:
                # It WAS recognised and then dropped — much closer to correct than
                # never seeing it, and a completely different repair.
                out.append(NearMissAssessment(
                    concept=concept, label_en=_label(concept),
                    outcome=Correctness.NEAR_MISS, completion=0.5,
                    reason_en="Recognised during the reading but absent from the final model.",
                    reason_ja="読取時には認識されましたが、最終モデルに残っていません。",
                    shortfall_en=(
                        f"lost at {life.lost_at.value}" if life and life.lost_at
                        else "dropped before the model was committed"
                    ),
                    owner=owner, provenance=provenance,
                ))
            else:
                # The structural/cosmetic distinction only makes sense for GEOMETRY.
                # Calling a missing material specification "cosmetic" would be
                # actively wrong — it is the one thing a shop cannot start without.
                is_geometry = bool(spec and spec.kind in _GEOMETRY_KINDS)
                qualifier = ""
                if is_geometry and spec is not None:
                    qualifier = (
                        " This feature carries the part's function."
                        if spec.structural else
                        " Cosmetic rather than structural."
                    )
                out.append(NearMissAssessment(
                    concept=concept, label_en=_label(concept),
                    outcome=Correctness.INCORRECT, completion=0.0,
                    reason_en="Indicated on the drawing but never reconstructed." + qualifier,
                    reason_ja="図面に示されていますが、モデルに再現されていません。",
                    shortfall_en="absent from the model entirely",
                    owner=owner, provenance=provenance,
                ))
            continue

        # ── present, but how many? ──
        if div is not None and div.kind is DivergenceKind.COUNT_MISMATCH:
            want = div.expected if isinstance(div.expected, int) else 0
            got = div.actual if isinstance(div.actual, int) else 0
            ratio = min(1.0, got / want) if want else 0.0
            near = ratio >= NEAR_MISS_FLOOR
            out.append(NearMissAssessment(
                concept=concept, label_en=_label(concept),
                outcome=Correctness.NEAR_MISS if near else Correctness.INCORRECT,
                completion=round(ratio, 4),
                reason_en=(
                    f"The drawing indicates {want}; the model carries {got}. "
                    + ("Geometry is mostly correct but the pattern is incomplete."
                       if near else "Most of the pattern is missing.")
                ),
                reason_ja=f"図面は {want} 件、モデルは {got} 件です。",
                shortfall_en=f"{got} of {want} recovered",
                owner=owner, provenance=provenance,
            ))
            continue

        # ── present, but is it usable? ──
        if gaps:
            required = REQUIRED_PROPERTIES.get(concept, ())
            have = max(0, len(required) - len(gaps))
            ratio = have / len(required) if required else 0.5
            out.append(NearMissAssessment(
                concept=concept, label_en=_label(concept),
                outcome=Correctness.NEAR_MISS, completion=round(ratio, 4),
                reason_en=(
                    "Present in the model but not fully specified: missing "
                    + ", ".join(gaps) + "."
                ),
                reason_ja="モデルに存在しますが、" + "、".join(gaps) + " が未定義です。",
                shortfall_en="missing " + ", ".join(gaps),
                owner=owner, provenance=provenance,
            ))
            continue

        out.append(NearMissAssessment(
            concept=concept, label_en=_label(concept),
            outcome=Correctness.CORRECT, completion=1.0,
            reason_en="Recognised, complete, and supported by the drawing.",
            reason_ja="図面に基づき、完全な形で認識されています。",
            owner=owner, provenance=provenance,
        ))

    # ── asserted by the model, unsupported by the drawing ──
    for div in dual.comparison.divergences:
        if div.kind is not DivergenceKind.EXTRA or div.concept in seen:
            continue
        seen.add(div.concept)
        out.append(NearMissAssessment(
            concept=div.concept, label_en=_label(div.concept),
            outcome=Correctness.UNSUPPORTED, completion=0.0,
            reason_en=(
                "Carried by the model, but the independent reading found nothing on the "
                "drawing supporting it."
            ),
            reason_ja="モデルに含まれますが、図面からは確認できませんでした。",
            shortfall_en="no supporting annotation on the drawing",
            owner=div.owner, provenance=_ref(div.concept, ctx),
        ))

    out.sort(key=lambda n: (n.outcome.value, n.concept))
    return out


def _assess_without_second_reading(ctx: ReviewContext) -> list[NearMissAssessment]:
    """Degraded mode: no independent reading, so only INCOMPLETENESS is checkable.

    Absence cannot be assessed at all here — with nothing asserting what the
    drawing contains, a missed feature is indistinguishable from a feature that
    was never on the sheet. Reporting CORRECT for everything present would be a
    lie of omission, so this returns only what can honestly be checked.
    """
    out: list[NearMissAssessment] = []
    for concept, gaps in sorted(ctx.incomplete.items()):
        required = REQUIRED_PROPERTIES.get(concept, ())
        have = max(0, len(required) - len(gaps))
        out.append(NearMissAssessment(
            concept=concept, label_en=_label(concept),
            outcome=Correctness.NEAR_MISS,
            completion=round(have / len(required), 4) if required else 0.5,
            reason_en="Present in the model but not fully specified: missing "
                      + ", ".join(gaps) + ".",
            reason_ja="モデルに存在しますが、" + "、".join(gaps) + " が未定義です。",
            shortfall_en="missing " + ", ".join(gaps),
            owner=owner_of(concept), provenance=_ref(concept, ctx),
        ))
    return out
