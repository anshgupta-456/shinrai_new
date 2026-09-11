"""An overall dimension has to equal the sum of the chain that details it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A drawing states the same distance twice: once as the overall on an outer row, and
once as a run of segments on an inner row that adds up to it. That redundancy is put
there for the reader, and nothing in this pipeline was using it. Measured 2026-09-07,
normaldrawing_2 sheet 2: the vision model read the plate as 130 x 130 while the sheet's
own chain reads 20 | 70 | 20 = 110, three separate numbers the OCR got right.

THE HARD PART IS NOT SUMMING. It is knowing which numbers are a chain. Collinear numbers
are common on a busy sheet and most of them are unrelated: on complex_drawing_1 the runs
that share a row sum to 158, 375, 2513, 285 and 71, none of which is a dimension of
anything. Take a sum on faith and the reading gets WORSE -- that sheet's 495 x 660 is
correct today, and a naive rule would replace 495 with 375.

So a run has to EARN the name. On a real chain the label for segment v_i sits between the
two ticks that bound it, so consecutive labels stand (v_i + v_{i+1})/2 millimetres apart.
Fit one scale to the whole run and that law either holds to within a few percent or it
does not; unrelated numbers sharing a row do not obey it. On this corpus it separates
normaldrawing_1's 100 | 475 | 475 | 100 (residual 0.00, sums to the printed 1150) from
every coincidental run on the same sheets (residual 0.20 to 116).

WHAT IT WILL NOT DO. Overrule a number the sheet actually prints: when the claimed extent
appears as its own token the chain may corroborate or disagree, never replace -- that is
what stops complex_drawing_2's 601 chain from rewriting its printed 500. And it will not
correct across an implausible ratio, which keeps complex_drawing_1's 210.8 interior chain
away from its 495 outline. Those two guards are what make the remaining correction safe
rather than lucky.
"""
from __future__ import annotations
import re

from dataclasses import dataclass
from typing import Any, Iterable, Sequence

#: A run shorter than this is not a chain, it is two numbers on a line. Three is the
#: smallest run where the chain law has a residual to speak of at all.
MIN_MEMBERS = 3
#: Worst allowed relative deviation from the chain law. Measured on the customer corpus:
#: genuine chains land at 0.00-0.16, coincidental runs on the same sheets at 0.20-116.
#: The threshold sits above the highest real one and below the lowest false one.
MAX_RESIDUAL = 0.18
#: Labels share a row when their perpendicular centres are within this multiple of the
#: median text height. Generous, because a hand-lettered fax is not level.
ROW_TOL_FRAC = 0.6
#: A chain may only correct an extent within this ratio band of it. A run summing to a
#: third or triple the claimed size is dimensioning something else on the sheet.
RATIO_BAND = (0.5, 2.0)
#: Sums this close to the claimed extent count as agreement, not disagreement.
AGREE_TOL = 0.02


@dataclass(frozen=True)
class Chain:
    """A run of collinear numbers that obeys the chain law."""

    axis: str                      # "x" (a row of widths) | "y" (a column of heights)
    values: tuple[float, ...]
    total: float
    #: Page units per millimetre implied by this chain alone.
    scale: float
    #: Worst relative deviation from the chain law across the run; 0 is a perfect fit.
    residual: float
    span: tuple[float, float]      # first and last label centre, along ``axis``

    def to_dict(self) -> dict[str, Any]:
        return {
            "axis": self.axis,
            "values": [round(v, 4) for v in self.values],
            "total": round(self.total, 4),
            "residual": round(self.residual, 4),
        }


@dataclass(frozen=True)
class ChainVerdict:
    """What the chains say about one claimed extent."""

    #: ``confirmed`` -- a chain sums to it. ``corrected`` -- a chain contradicts it and
    #: the guards allow the chain to win. ``contradicted`` -- a chain disagrees but a
    #: guard refused the correction, so this is a finding for a human rather than an
    #: edit. ``inconclusive`` -- no chain speaks to this axis, the common case.
    status: str
    value: float | None
    chain: Chain | None
    note: str


#: How far a chain's sum may miss the overall it details and still be that chain.
CHAIN_SUM_TOL_MM = 0.5

#: A bare number: not glued to letters (`x4`, `M5`, `R6`, `No.7` are not dimensions).
_BARE_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")


def stations_from_text(text: str, extent: float) -> list[float]:
    """The interior stations of a dimension CHAIN that sums to ``extent``, from text.

    `find_chains` needs positioned regions; this is the text-only reading for the case
    an OCR line already carries the run intact -- MEASURED 2026-09-11 on 4117-NGN:
    PaddleOCR returned `25    30     40    30  25` as one line for a 150 wide plate and
    read not one of its eight φ labels. A run of three or more numbers on one line whose
    sum is the overall is that overall's chain, and each partial sum is a station where
    the drawing put something: a hole centre, a step, an edge.

    THE RUN MUST BE MAXIMAL -- the whole contiguous stretch of bare numbers on the line,
    bounded by non-numeric tokens or the line's ends. A sub-run is not a chain: the down
    chain `20 | 30 | 100 | 30 | 20` of that same sheet contains `20 + 30 + 100 = 150`,
    which is the plate's WIDTH, and reading it as the across chain put stations at 20
    and 50 that the drawing never dimensions across. Two numbers are not a chain (a
    pair sums to almost anything). Nothing here decides what sits at a station.
    """
    if not text or not extent or float(extent) <= 0:
        return []
    out: list[float] = []
    lines = str(text).splitlines()
    # A CHAIN WRITTEN DOWN THE PAGE. The doc lane tabulates a vertical chain one row
    # per segment -- `| W1 | 16 | ... |`, `| W2 | 24 | ... |`, `| W3 | 10 | ... |` -- and
    # a row holds ONE bare number each. Consecutive rows of exactly one bare number
    # are a column, and a column of three or more that sums to the extent is that
    # extent's chain, exactly as a run across a line is (074-NAM, 2026-09-11: the
    # across chain was on one line and read; the down chain was this table and not).
    column: list[float] = []

    def _flush_column() -> None:
        if len(column) >= 3 and all(v > 0 for v in column) \
                and abs(sum(column) - float(extent)) <= CHAIN_SUM_TOL_MM:
            pos = 0.0
            for v in column[:-1]:
                pos += v
                st = round(pos, 3)
                if all(abs(st - o) > 1e-6 for o in out):
                    out.append(st)

    # Rows are GROUPED BY THEIR LABEL: `L1..L4` are one chain, `W1..W3` the next, and
    # the doc lane writes them as one unbroken table. The alphabetic prefix of the
    # token before the number is the label's family; when it changes, the chain ends.
    # Rows with no label are one un-labelled column.
    prev_key = None
    for line in lines:
        parts = line.split()
        idx = [i for i, t in enumerate(parts) if _BARE_NUMBER.match(t)]
        if len(idx) == 1:
            i = idx[0]
            # the label is whatever letters precede the number on the row -- `| **L1** |`
            # sits two tokens back behind a pipe, so look at the whole prefix
            key = re.sub(r"[^A-Za-z]", "", " ".join(parts[:i])).upper()
            if column and key != prev_key:
                _flush_column()
                column = []
            column.append(float(parts[i]))
            prev_key = key
        else:
            _flush_column()
            column = []
            prev_key = None
    _flush_column()
    for line in lines:
        tokens = line.split()
        runs: list[list[float]] = []
        cur: list[float] = []
        for tok in tokens:
            if _BARE_NUMBER.match(tok):
                cur.append(float(tok))
            else:
                if cur:
                    runs.append(cur)
                cur = []
        if cur:
            runs.append(cur)
        for run in runs:
            if len(run) < 3 or any(v <= 0 for v in run):
                continue
            if abs(sum(run) - float(extent)) > CHAIN_SUM_TOL_MM:
                continue
            pos = 0.0
            for v in run[:-1]:
                pos += v
                st = round(pos, 3)
                if all(abs(st - o) > 1e-6 for o in out):
                    out.append(st)
    return sorted(out)


def _centre(box: Sequence[float], axis: str) -> float:
    return (box[0] + box[2]) / 2.0 if axis == "x" else (box[1] + box[3]) / 2.0


def _height(box: Sequence[float]) -> float:
    return abs(box[3] - box[1])


def _rows(items: list[Any], axis: str) -> list[list[Any]]:
    """Group by the PERPENDICULAR coordinate: a row for ``x``, a column for ``y``."""
    if not items:
        return []
    heights = sorted(_height(i.bbox) for i in items)
    tol = max(1e-9, ROW_TOL_FRAC * heights[len(heights) // 2])
    perp = "y" if axis == "x" else "x"
    ordered = sorted(items, key=lambda i: _centre(i.bbox, perp))
    groups: list[list[Any]] = []
    cur = [ordered[0]]
    for it in ordered[1:]:
        if _centre(it.bbox, perp) - _centre(cur[-1].bbox, perp) <= tol:
            cur.append(it)
        else:
            groups.append(cur)
            cur = [it]
    groups.append(cur)
    return [
        sorted(g, key=lambda i: _centre(i.bbox, axis))
        for g in groups
        if len(g) >= MIN_MEMBERS
    ]


def _fit(run: list[Any], axis: str) -> tuple[float, float] | None:
    """``(scale, worst relative residual)`` under the chain law, or ``None``."""
    pos = [_centre(i.bbox, axis) for i in run]
    vals = [float(i.value) for i in run]
    gaps = [pos[i + 1] - pos[i] for i in range(len(pos) - 1)]
    widths = [(vals[i] + vals[i + 1]) / 2.0 for i in range(len(vals) - 1)]
    den = sum(w * w for w in widths)
    if den <= 0:
        return None
    scale = sum(g * w for g, w in zip(gaps, widths)) / den
    if scale <= 0:
        return None
    worst = max(abs(g - scale * w) / max(scale * w, 1e-9) for g, w in zip(gaps, widths))
    return scale, worst


def find_chains(
    linears: Iterable[Any],
    *,
    page: int = 1,
    max_residual: float = MAX_RESIDUAL,
) -> list[Chain]:
    """Every collinear run of positioned numbers that obeys the chain law.

    Takes anything with ``.value`` and ``.bbox`` -- ``dimension_binding.PositionedLinear``
    is the intended input. Never raises: a page this cannot read yields no chains, which
    is the same as a page with none.
    """
    items: list[Any] = []
    for d in linears:
        try:
            if not getattr(d, "bbox", None) or float(getattr(d, "value", 0)) <= 0:
                continue
            if int(getattr(d, "page", 1) or 1) != page:
                continue
            if len(d.bbox) < 4:
                continue
        except (TypeError, ValueError):
            continue
        items.append(d)
    out: list[Chain] = []
    for axis in ("x", "y"):
        for run in _rows(items, axis):
            fit = _fit(run, axis)
            if fit is None or fit[1] > max_residual:
                continue
            vals = tuple(float(i.value) for i in run)
            out.append(Chain(
                axis=axis,
                values=vals,
                total=float(sum(vals)),
                scale=fit[0],
                residual=fit[1],
                span=(_centre(run[0].bbox, axis), _centre(run[-1].bbox, axis)),
            ))
    # Best first: closest fit, then longest run -- a four-segment chain has survived the
    # law three times over where a three-segment one survived it twice.
    out.sort(key=lambda c: (c.residual, -len(c.values)))
    return out


def cross_check(
    chains: Iterable[Chain],
    claimed: float,
    printed: Iterable[float],
    *,
    axis: str | None = None,
    agree_tol: float = AGREE_TOL,
) -> ChainVerdict:
    """What the chains say about ``claimed``, and whether they may replace it.

    ``printed`` is every number the OCR actually read on this page. A claimed extent that
    is among them was read off the sheet, and a DERIVED sum does not get to overrule a
    reading -- it can only disagree out loud, which is ``contradicted``.
    """
    try:
        claimed = float(claimed)
    except (TypeError, ValueError):
        return ChainVerdict("inconclusive", None, None, "no extent to check")
    if claimed <= 0:
        return ChainVerdict("inconclusive", None, None, "no extent to check")

    pool = [c for c in chains if axis is None or c.axis == axis]
    if not pool:
        return ChainVerdict("inconclusive", None, None, "no chain on this axis")

    for c in pool:
        if abs(c.total - claimed) / claimed <= agree_tol:
            return ChainVerdict(
                "confirmed", claimed, c,
                f"the chain {' + '.join(f'{v:g}' for v in c.values)} = {c.total:g} "
                f"confirms {claimed:g}",
            )

    lo, hi = RATIO_BAND
    near = [c for c in pool if lo <= c.total / claimed <= hi]
    if not near:
        return ChainVerdict(
            "inconclusive", None, None,
            "no chain within a plausible ratio of this extent",
        )
    best = near[0]
    was_printed = False
    for p in printed:
        try:
            pv = float(p)
        except (TypeError, ValueError):
            continue
        if pv > 0 and abs(pv - claimed) / pv <= agree_tol:
            was_printed = True
            break
    detail = (
        f"the chain {' + '.join(f'{v:g}' for v in best.values)} = {best.total:g} "
        f"disagrees with {claimed:g}"
    )
    if was_printed:
        return ChainVerdict(
            "contradicted", None, best,
            f"{detail}, but {claimed:g} is printed on the sheet — both are readings, so "
            "neither is assumed; confirm which one applies to this part",
        )
    return ChainVerdict(
        "corrected", best.total, best,
        f"{detail}, and {claimed:g} appears nowhere on the sheet — taking the chain",
    )
