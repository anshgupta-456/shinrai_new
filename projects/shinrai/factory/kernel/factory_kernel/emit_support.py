"""What the emitters can build, and what they must refuse to build silently.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

§4.3 gives SketchIR an ORDERED op list with ``add``/``cut``. That is a real expansion
of what the IR can say, and the danger it introduces is not that an emitter cannot
build a construct — it is that an emitter QUIETLY DOES NOT. A dropped cut produces a
solid that renders, compiles, measures plausibly and is missing a pocket; nothing
downstream can tell it from a part that never had one, because the difference between
"the drawing had no pocket" and "the pocket was dropped in emit" is exactly the
information that got dropped.

So every construct reaches one of two ends: geometry, or a typed ``UnsupportedOp``.
There is no third branch, and the coverage test enumerates the union of constructs and
asserts that each of them reaches one of the two.
"""
from __future__ import annotations

from dataclasses import dataclass

from factory_kernel.resolve import ResolvedModel, ResolvedOp


class UnsupportedOp(NotImplementedError):
    """An emitter was handed a construct it cannot build.

    Raised, never swallowed. The caller turns it into a clarify or a failed job; what
    it must not become is a solid that is missing the feature.
    """

    def __init__(self, emitter: str, kind: str, detail: str = "") -> None:
        self.emitter = emitter
        self.kind = kind
        self.detail = detail
        suffix = f" — {detail}" if detail else ""
        super().__init__(f"{emitter} cannot build op {kind!r}{suffix}")


#: Ops that describe a whole part rather than a step in a feature tree. A loft and a tray
#: each define the entire solid from one profile — there is no meaningful "add a tray to
#: the existing part", and pretending otherwise would produce a shape no drawing asked for.
#:
#: A ``sheet_bend`` is NOT one of them any more. It used to be, and the emitters built
#: every bent part as two boxes (``leg_a`` x t and t x ``leg_b``) and returned -- so the
#: section's real shape, a second bend, the angle, the radius and every cut through a leg
#: were dropped, and one IR could hold only one formed part. A formed part's SOLID is its
#: section extruded along its length (the ``extrude`` op of the same profile, which every
#: builder writes and `sheet_form.normalize_formed` supplies when an old record lacks it);
#: the ``sheet_bend`` op is the forming record beside it (`FORMING_RECORD_OPS`).
WHOLE_PART_OPS = frozenset({"loft", "sheet_tray"})

#: Ops that record how a solid was made without being a step that makes it.
FORMING_RECORD_OPS = frozenset({"sheet_bend"})


@dataclass(frozen=True)
class OpPlan:
    """The op list split into the roles an emitter actually has.

    ``base`` is the solid everything else applies to. ``whole_part``, when set, IS the
    solid: the emitter's dedicated branch builds it and nothing chains onto it.
    """

    base: ResolvedOp | None
    adds: tuple[ResolvedOp, ...]
    cuts: tuple[ResolvedOp, ...]
    whole_part: ResolvedOp | None = None

    @property
    def is_single_op(self) -> bool:
        """True for every v1 document — the emitters' unchanged path."""
        return not self.adds and not self.cuts


def plan_ops(model: ResolvedModel, *, emitter: str) -> OpPlan:
    """Split ``model.ops`` into base / adds / cuts, refusing what cannot be chained.

    The base is the FIRST add-extrude or add-revolve, which is what ``resolve`` puts
    in the legacy fields. In an ordered feature tree the first op is the stock; see the
    behaviour-change note in ``resolve`` for why "first" and not "last".

    Two shapes are refused rather than silently reduced, because both would emit a
    solid that is missing something the IR asked for:

    * two whole-part ops — a bend and a tray on one part is a document that means two
      different solids, and picking the earlier one is a coin flip with a shop floor
      at the other end;
    * a cut alongside a whole-part op — the dedicated bend/loft/tray branches build and
      RETURN in one step, so a cut queued behind one would simply never be applied.
    """
    ops = [op for op in model.ops if op.kind not in FORMING_RECORD_OPS]
    if not ops:
        return OpPlan(base=None, adds=(), cuts=())

    whole = [op for op in ops if op.kind in WHOLE_PART_OPS]
    if len(whole) > 1:
        raise UnsupportedOp(
            emitter,
            whole[1].kind,
            f"a part cannot be both a {whole[0].kind} and a {whole[1].kind}",
        )
    if whole:
        cuts = [op for op in ops if op.mode == "cut"]
        if cuts:
            raise UnsupportedOp(
                emitter,
                cuts[0].kind,
                f"a cut cannot be applied to a {whole[0].kind}: that branch builds the "
                "whole solid in one step",
            )
        # The bend/loft/tray branch owns the solid; any extrude beside it is the flat
        # blank it is formed from, which that branch already accounts for.
        return OpPlan(base=None, adds=(), cuts=(), whole_part=whole[0])

    base_index = None
    for i, op in enumerate(ops):
        if op.mode == "add" and op.kind in ("extrude", "revolve"):
            base_index = i
            break
    for i, op in enumerate(ops):
        if i == base_index:
            continue
        # Unreachable through today's ``Op`` union — every kind that is not an extrude
        # or a revolve is a whole-part op, handled above. It is here for the NEXT op
        # kind: the default for something this function has never seen must be a
        # refusal, not a fall-through that quietly drops it from the solid. Tested
        # directly against a ResolvedModel, since no document can currently reach it.
        if op.kind not in ("extrude", "revolve"):
            raise UnsupportedOp(emitter, op.kind, "cannot be chained onto a solid")

    base = ops[base_index] if base_index is not None else None
    adds = tuple(op for i, op in enumerate(ops) if i != base_index and op.mode == "add")
    cuts = tuple(op for op in ops if op.mode == "cut")
    return OpPlan(base=base, adds=adds, cuts=cuts)


def profile_kind(model: ResolvedModel, profile_id: str) -> str | None:
    """Which resolved geometry family a profile id names, or None if it names none."""
    for family, items in (
        ("rect", model.rects),
        ("circle", model.circles),
        ("polygon", model.polygons),
        ("path", model.paths),
    ):
        if any(item.id == profile_id for item in items):
            return family
    return None


#: A side cut is drawn this much longer than the leg it goes through, on both faces, so the
#: boolean never leaves a coplanar skin.
SIDE_CUT_EPS = 0.05


def _xyz(plane: str, u: float, v: float, w: float) -> tuple[float, float, float]:
    """A point in a side cut's own (u, v, w) axes as x, y, z. ``yz``: u=y v=z w=x; ``xz``: u=x v=z w=y."""
    return (w, u, v) if plane == "yz" else (u, w, v)


def _leg_axes(cut) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """An inclined leg's origin, direction and through-thickness normal (its left normal)."""
    ox, oy = float(cut.origin[0]), float(cut.origin[1])
    dx, dy = float(cut.direction[0]), float(cut.direction[1])
    return (ox, oy), (dx, dy), (-dy, dx)


def side_cut_solids(model: ResolvedModel) -> list[dict]:
    """The model's side cuts as 3-D tool bodies, for every emitter to draw in its own syntax.

    Each is ``{"box": (x0, y0, z0, x1, y1, z1) | None, "cyl": {"p", "dir", "r", "h"} | None,
    "prism": {...} | None}``: a ``corner_round`` is the box over the corner square minus the
    cylinder that stays; a ``hole`` is only the cylinder; a ``rect`` window is only the prism --
    a box given by a corner ``origin``, three unit ``axes`` (along u, along v, through the leg)
    and a ``size`` along each, so it can sit in a leg that is not axis-aligned. One place computes
    the geometry so OpenSCAD and CadQuery cannot disagree about where a cut is.
    """
    out: list[dict] = []
    for cut in getattr(model, "side_cuts", None) or []:
        plane = str(cut.plane)
        cu, cv = float(cut.center[0]), float(cut.center[1])
        w0 = float(cut.offset) - SIDE_CUT_EPS
        h = float(cut.depth) + 2 * SIDE_CUT_EPS
        if plane == "leg":
            (ox, oy), (dx, dy), (nx, ny) = _leg_axes(cut)
            if cut.kind == "hole":
                p = (ox + cu * dx + w0 * nx, oy + cu * dy + w0 * ny, cv)
                out.append({"box": None, "prism": None, "cyl": {
                    "p": p, "dir": (nx, ny, 0.0), "r": float(cut.diameter) / 2.0, "h": h}})
            elif cut.kind == "rect":
                su, sv = float(cut.size[0]), float(cut.size[1])
                a0 = cu - su / 2.0
                p = (ox + a0 * dx + w0 * nx, oy + a0 * dy + w0 * ny, cv - sv / 2.0)
                out.append({"box": None, "cyl": None, "prism": {
                    "origin": p, "axes": ((dx, dy, 0.0), (0.0, 0.0, 1.0), (nx, ny, 0.0)),
                    "size": (su, sv, h)}})
            continue
        axis = (1.0, 0.0, 0.0) if plane == "yz" else (0.0, 1.0, 0.0)
        if cut.kind == "hole":
            out.append({"box": None, "prism": None, "cyl": {
                "p": _xyz(plane, cu, cv, w0), "dir": axis, "r": float(cut.diameter) / 2.0, "h": h}})
            continue
        if cut.kind == "rect":
            su, sv = float(cut.size[0]), float(cut.size[1])
            u_axis = (0.0, 1.0, 0.0) if plane == "yz" else (1.0, 0.0, 0.0)
            out.append({"box": None, "cyl": None, "prism": {
                "origin": _xyz(plane, cu - su / 2.0, cv - sv / 2.0, w0),
                "axes": (u_axis, (0.0, 0.0, 1.0), axis), "size": (su, sv, h)}})
            continue
        r = float(cut.radius)
        su, sv = float(cut.inward[0]), float(cut.inward[1])
        u0, u1 = sorted((cu, cu + su * r))
        v0, v1 = sorted((cv, cv + sv * r))
        a = _xyz(plane, u0, v0, w0)
        b = _xyz(plane, u1, v1, w0 + h)
        out.append({
            "box": tuple(min(p, q) for p, q in zip(a, b)) + tuple(max(p, q) for p, q in zip(a, b)),
            "cyl": {"p": _xyz(plane, cu + su * r, cv + sv * r, w0 - SIDE_CUT_EPS), "dir": axis,
                    "r": r, "h": h + 2 * SIDE_CUT_EPS},
            "prism": None,
        })
    return out
