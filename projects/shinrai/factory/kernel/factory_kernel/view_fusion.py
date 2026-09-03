"""Fusing what several views say about one part — §5.3.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Views were RECORDED and never USED. ``SourceView.entity_ids`` was populated with an
empty list at every call site, so the pipeline knew a sheet had a front view and a side
view and could not use the second to learn anything the first did not already show.
That is the whole reason a stepped shaft came out as a flat plate: the profile is in one
view and the steps are in the other, and nothing joined them.

TWO RULES, and the second is the one that matters:

1. The primary view supplies the profile; an adjacent view supplies depth and steps.
2. When two views dimension the same feature and DISAGREE, that is a ``view_conflict``
   clarify. Never an average, never a pick. Two numbers for one feature means one of
   them was misread, and the average of a right number and a wrong number is a third
   number that appears on no drawing — a value nobody can trace, which is precisely
   what the bbox-citation moat exists to make impossible.

Everything here is pure: measurements in, values and conflicts out. The views come from
``view_segment`` (CV) and the numbers from OCR, so this module can be exercised against
seeded inconsistent fixtures without either.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from factory_kernel.ir import ArcSegment, ClarifyItem, LineSegment, PathEntity

#: Two readings of one feature agree when they are within this fraction of each other.
#: Loose enough for the ±0.5 % a dimension read off two different views legitimately
#: differs by (rounding on the sheet, a 1 px OCR box edge), tight enough that a
#: transposed digit or a confused feature never passes as agreement.
AGREEMENT_REL_TOL = 0.02


@dataclass(frozen=True)
class ViewMeasurement:
    """One number, read in one view, about one member."""

    view_id: str
    member: str          # entity or feature id, as named in that view
    kind: str            # linear | diameter | radius | depth | thickness | …
    value: float
    source: str = "ocr"


@dataclass(frozen=True)
class ViewConflict:
    """Two views, one feature, two numbers."""

    member: str
    kind: str
    readings: tuple[tuple[str, float], ...]  # (view_id, value), in input order

    @property
    def spread(self) -> float:
        values = [v for _view, v in self.readings]
        return max(values) - min(values)


@dataclass
class FusionResult:
    """What the views agreed on, and what they did not."""

    values: dict[tuple[str, str], float] = field(default_factory=dict)
    conflicts: list[ViewConflict] = field(default_factory=list)
    clarify: list[ClarifyItem] = field(default_factory=list)
    #: member id -> the canonical id it was folded into, for provenance in the trace
    aliases: dict[str, str] = field(default_factory=dict)


def canonical_members(correspondences: list[tuple[str, str]]) -> dict[str, str]:
    """Union-find over ``"view/member"`` pairs → member id → canonical member id.

    A correspondence says "the ``p1`` in v1 and the ``p1_depth`` in v2 are the same
    thing". Without that statement two readings of one feature are just two numbers on
    one sheet, and the conflict below cannot be detected at all — a disagreement is only
    visible once you know the two readings are ABOUT the same feature.
    """
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        # The lexicographically smaller id wins, so the canonical name is stable
        # whichever order the correspondences arrive in — a trace that renames a
        # feature between runs is a trace nobody can diff.
        lo, hi = sorted((ra, rb))
        parent[hi] = lo

    for a, b in correspondences:
        union(_member_of(a), _member_of(b))
    return {m: find(m) for m in parent}


def _member_of(ref: str) -> str:
    """``"v1/p1"`` → ``"p1"``. A bare id is already a member."""
    return ref.partition("/")[2] if "/" in ref else ref


def fuse_measurements(
    measurements: list[ViewMeasurement],
    correspondences: list[tuple[str, str]] | None = None,
    *,
    rel_tol: float = AGREEMENT_REL_TOL,
) -> FusionResult:
    """Fold per-view readings into one value per (member, kind), or a conflict.

    Agreement collapses to the FIRST reading rather than the mean. Even among readings
    that agree, the mean is a number that appears on no view; the first is one an
    operator can find on the sheet and a citation can point at.
    """
    aliases = canonical_members(correspondences or [])
    grouped: dict[tuple[str, str], list[ViewMeasurement]] = {}
    for m in measurements:
        key = (aliases.get(m.member, m.member), m.kind)
        grouped.setdefault(key, []).append(m)

    result = FusionResult(aliases=aliases)
    for key, group in grouped.items():
        member, kind = key
        values = [m.value for m in group]
        if _all_agree(values, rel_tol):
            result.values[key] = values[0]
            continue
        conflict = ViewConflict(
            member=member,
            kind=kind,
            readings=tuple((m.view_id, m.value) for m in group),
        )
        result.conflicts.append(conflict)
        readings = ", ".join(f"{view}={value:g}" for view, value in conflict.readings)
        result.clarify.append(
            ClarifyItem(
                code="view_conflict",
                message_en=(
                    f"Views disagree about {kind} of {member}: {readings}. "
                    "Confirm which view is correct — the value was not averaged."
                ),
                message_ja=(
                    f"{member} の{kind}が図面ビュー間で一致しません: {readings}。"
                    "正しいビューを確認してください（平均値は使用していません）。"
                ),
            )
        )
    return result


def _all_agree(values: list[float], rel_tol: float) -> bool:
    if len(values) <= 1:
        return True
    lo, hi = min(values), max(values)
    if lo <= 0:
        return hi <= 0
    return (hi - lo) / lo <= rel_tol


# ── the stepped shaft: the part family the fusion was missing ───────────────


@dataclass(frozen=True)
class ShaftStep:
    """One turned section: a diameter over an axial length."""

    diameter: float
    length: float
    chamfer: float = 0.0
    fillet: float = 0.0


class ShaftGeometryError(ValueError):
    """A step stack that does not describe a shaft."""


def shaft_half_profile(steps: list[ShaftStep], *, profile_id: str = "shaft") -> PathEntity:
    """The half-profile of a stepped shaft, as a v2 path in the (radius, axis) plane.

    §5.3 made concrete. A shaft is drawn as a stack of side-view rectangles with a phi
    list beside it; revolving the half-profile is what turns that back into the part.
    Before v2 there was no way to WRITE this: a rect could not carry the steps and a
    polygon could not carry the shoulder fillets, so the extractor fell through op-less
    and ``ensure_plate_extrude`` extruded the outline as a plate — a wrong-FAMILY solid
    in which every dimension is real, the class no numeric check catches.

    The profile runs along +Y (the axis) with X the radius, matching the convention the
    emitters' revolve already uses, and closes back down the axis so the revolve gives a
    solid rather than a shell.

    SHOULDER FILLETS. The fillet rounds the INTERNAL corner — where the shoulder face
    meets the SMALLER cylinder — and which side that is depends on whether the step goes
    up or down. Getting that backwards produces a shaft with a bulge instead of a relief,
    which passes every dimensional check, so the two cases are written out separately
    rather than shared. A fillet too large for the step it rounds is refused: a fillet
    silently shrunk to fit is a stress concentration nobody signed off on.
    """
    if not steps:
        raise ShaftGeometryError("a shaft needs at least one step")
    for i, step in enumerate(steps):
        if step.diameter <= 0 or step.length <= 0:
            raise ShaftGeometryError(
                f"step {i} has a non-positive diameter/length ({step.diameter}/{step.length})"
            )

    # Corner list first, fillets second: the transition needs to see the segment BEFORE
    # it as well as the one after, which an incremental builder cannot do.
    radii = [step.diameter / 2.0 for step in steps]
    axial: list[float] = [0.0]
    for step in steps:
        axial.append(axial[-1] + step.length)
    total = axial[-1]

    segments: list[LineSegment | ArcSegment] = [LineSegment(to=[radii[0], 0.0])]
    for i, r in enumerate(radii):
        end_axis = axial[i + 1]
        fillet = float(steps[i].fillet or 0.0) if i > 0 else 0.0
        if i > 0:
            prev_r = radii[i - 1]
            shoulder = axial[i]
            if fillet > 0:
                _check_fillet(i, fillet, prev_r, r, steps)
                if r > prev_r:
                    # step UP: the internal corner is on the SMALLER (previous)
                    # cylinder, before the shoulder — so the previous run stops short.
                    segments[-1] = LineSegment(to=[prev_r, shoulder - fillet])
                    segments.append(
                        ArcSegment(to=[prev_r + fillet, shoulder], radius=fillet, sweep="cw")
                    )
                    segments.append(LineSegment(to=[r, shoulder]))
                else:
                    # step DOWN: the internal corner is on the smaller (next) cylinder,
                    # after the shoulder — so the shoulder face stops short instead.
                    segments.append(LineSegment(to=[r + fillet, shoulder]))
                    segments.append(
                        ArcSegment(to=[r, shoulder + fillet], radius=fillet, sweep="cw")
                    )
            else:
                segments.append(LineSegment(to=[r, shoulder]))
        segments.append(LineSegment(to=[r, end_axis]))

    segments.append(LineSegment(to=[0.0, total]))
    segments.append(LineSegment(to=[0.0, 0.0]))
    return PathEntity(id=profile_id, start=[0.0, 0.0], closed=True, segments=segments)


def _check_fillet(
    index: int, fillet: float, prev_r: float, r: float, steps: list[ShaftStep]
) -> None:
    """A fillet has to fit in the step it rounds, and in the runs on both sides."""
    rise = abs(r - prev_r)
    if fillet > rise:
        raise ShaftGeometryError(
            f"step {index}: fillet R{fillet:g} is larger than the {rise:g} shoulder it rounds"
        )
    if fillet >= steps[index - 1].length or fillet >= steps[index].length:
        raise ShaftGeometryError(
            f"step {index}: fillet R{fillet:g} does not fit between the adjacent lengths"
        )


def shaft_ir(steps: list[ShaftStep], *, profile_id: str = "shaft") -> dict:
    """A complete SketchIR fragment for a stepped shaft: the path plus its revolve."""
    profile = shaft_half_profile(steps, profile_id=profile_id)
    return {
        "entities": [profile.model_dump()],
        "ops": [{"kind": "revolve", "profile": profile_id, "angle": 360.0, "op": "add"}],
    }


def steps_from_views(
    side_view_lengths: list[float], diameters: list[float]
) -> list[ShaftStep]:
    """Pair a side view's rectangle stack with the φ list beside it.

    Refuses to guess when the two lists are different lengths. A shaft with four
    diameters and three lengths is a drawing we have not finished reading, and pairing
    the first three would produce a shaft that is confidently one step short.
    """
    if len(side_view_lengths) != len(diameters):
        raise ShaftGeometryError(
            f"{len(side_view_lengths)} step length(s) but {len(diameters)} diameter(s) — "
            "the pairing is unknown, not guessable"
        )
    return [
        ShaftStep(diameter=float(d), length=float(length))
        for d, length in zip(diameters, side_view_lengths)
    ]
