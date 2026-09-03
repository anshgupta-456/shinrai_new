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


#: Ops that describe a whole part rather than a step in a feature tree. A bend, a loft
#: and a tray each define the entire solid from one profile — there is no meaningful
#: "add a tray to the existing part", and pretending otherwise would produce a shape no
#: drawing asked for.
#:
#: They do NOT appear alone in practice. An L-profile IR built by
#: ``ir_from_constraints`` carries a ``sheet_bend`` AND an ``extrude``, and the emitters
#: have always resolved that by letting the bend take over and ignoring the extrude.
#: That is the right resolution — the extrude is the flat blank the bend is formed from
#: — so it is stated here as a rule rather than left as the order the ``if`` branches
#: happen to be written in.
WHOLE_PART_OPS = frozenset({"sheet_bend", "loft", "sheet_tray"})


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
    ops = list(model.ops)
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
