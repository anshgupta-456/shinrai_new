"""Sheet is bought, not machined to size: a thickness nobody read is a stock thickness.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A mill rolls a fixed list of thicknesses and nothing between them, so a plate part
is 3.2 or 2.3 or 6.0 and never 3.0. That fact is already used one way -- `material_reread`
snaps a NUMBER IT READ to the nearest gauge when the read lands within a whisker of one,
which is how `3.21`, a `3.2t` whose `t` came back as a `1`, resolves without guessing.

This is the other way round, and it is about numbers nobody read at all.

MEASURED 2026-09-07, normaldrawing_2 sheet 2. The sheet states `ミガキ t3.2にて`; the OCR
returns `も32` -- the `t` read as a kana and the handwritten decimal point gone -- and a
zoomed re-read at 4x, 6x and 8x returns `亡321`, `32にこ` and `tう.`. The decimal is simply
not recoverable from that ink. So `harvest_sheet_thickness` correctly returns None, and
`resolve_authoritative_thickness` then falls back to a thickness dimension carried on the
IR -- which on that page is the vision model's 3.0, a number that appears nowhere on the
drawing and that no mill rolls. It shipped as the part's thickness with nothing said.

THE RULE. A thickness that was PROPOSED rather than read, and that is not a stock gauge,
becomes the nearest stock gauge -- and the job says so. It is gated on both halves:

* A READ gauge is never touched here. A drawing that states 3.0 means 3.0, and the mill
  will be asked for it; `PROPOSED_SOURCES` is what separates the two.
* A proposal that already IS a stock gauge is left alone, so the common case is a no-op.

The tolerance is deliberately wider than `material_reread`'s 4 %: that one is correcting
digits it actually read, where a large move would be inventing a different number, while
this one is choosing between stock for a value that carried no digit-level authority to
begin with. 3.0 to 3.2 is 6.7 %.

SCOPE. The gauge table is JIS (G 3131 / G 3141 / G 4305), which is this product's corpus.
On a drawing in another standard 3.0 is a real stock thickness, and the clarify this
raises is what lets an operator say so.
"""
from __future__ import annotations

from typing import Any, Iterable

#: JIS sheet and plate stock, in millimetres.
STANDARD_GAUGES: tuple[float, ...] = (
    0.8, 1.0, 1.2, 1.6, 2.0, 2.3, 2.6, 3.2, 4.0, 4.5, 5.0, 6.0,
    8.0, 9.0, 10.0, 12.0, 16.0, 19.0, 22.0, 25.0, 32.0,
)
#: How far a READ number may sit from a gauge and still be that gauge. 3.21 -> 3.2 is
#: 0.3 %; 3.5 -> 3.2 is 9 % and must NOT snap, because a drawing that says 3.5 means it.
READ_SNAP_FRAC = 0.04
#: How far a PROPOSED number may sit. Wider on purpose -- see the module docstring.
PROPOSED_SNAP_FRAC = 0.10
#: Dimension sources that are a reader's proposal rather than a number off the sheet.
PROPOSED_SOURCES = frozenset({"vlm", "constraint_graph", "extent_guess", "cv", ""})


def is_stock(value: float, *, tol: float = 1e-6) -> bool:
    """Is this exactly a thickness a mill rolls?"""
    return any(abs(value - g) <= tol for g in STANDARD_GAUGES)


def nearest_stock(value: float) -> float:
    return min(STANDARD_GAUGES, key=lambda g: abs(g - value))


def snap(value: float, *, frac: float = READ_SNAP_FRAC) -> tuple[float, bool]:
    """``(gauge, snapped)`` — the nearest stock thickness when one is within ``frac``."""
    if value <= 0:
        return value, False
    best = nearest_stock(value)
    if abs(best - value) <= frac * best:
        return best, best != value
    return value, False


def thickness_provenance(dimensions: Iterable[Any]) -> str | None:
    """The ``source`` of whatever dimension states the part's thickness, or ``None``.

    Reads the same shape `merge.resolve_authoritative_thickness` looks for: an id or a
    target naming a thickness. Returns the source string so the caller can tell a number
    read off the sheet from one a reader proposed.
    """
    for dim in dimensions or []:
        get = dim.get if isinstance(dim, dict) else (lambda k, _d=dim: getattr(_d, k, None))
        ident = str(get("id") or "").lower()
        target = str(get("target") or "").lower()
        if "thick" in ident or ident.endswith("_t") or ident == "t" or target.endswith(".t") \
                or "thick" in target:
            return str(get("source") or "")
    return None


def snap_proposed_gauge(
    value: float, *, source: str | None, read_gauge: float | None
) -> tuple[float, str | None]:
    """``(thickness, note)`` for a plate whose gauge may never have been read.

    ``read_gauge`` is what the OCR harvested, or ``None``. When it harvested anything at
    all this defers to it completely — a read beats a proposal, which is the same
    precedence the evidence table applies everywhere else in this kernel.
    """
    if value <= 0:
        return value, None
    if read_gauge is not None:
        return value, None
    if source is not None and source not in PROPOSED_SOURCES:
        return value, None
    if is_stock(value):
        return value, None
    snapped, did = snap(value, frac=PROPOSED_SNAP_FRAC)
    if not did:
        return value, (
            f"the thickness {value:g} mm was not read off the drawing and is not a stock "
            f"gauge; the nearest is {nearest_stock(value):g} mm"
        )
    return snapped, (
        f"the thickness {value:g} mm appears nowhere on the drawing and no mill rolls it; "
        f"read as {snapped:g} mm, the nearest stock gauge"
    )
