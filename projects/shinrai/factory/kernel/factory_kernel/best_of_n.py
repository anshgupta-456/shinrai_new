"""Choosing between several IR proposals — §6, best-of-N.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

When the extractor is unsure, sample N proposals and let the deterministic checks pick.
This is the architectural lever that makes a local model behave far above its weight on
a narrow domain: test-time compute spent against a renderer that cannot be fooled, rather
than against the model's own confidence, which can.

THE RULE THAT MAKES IT SAFE, and the one §11's P3 gate names: best-of-N must never
LOWER the verified accuracy. A selector that can return something worse than the first
proposal has turned a sampling budget into a regression risk, and it would do so
silently, on exactly the drawings that were hard enough to trigger sampling. So:

* a candidate that verifies is always preferred to one that does not;
* among candidates in the same class, a strictly better score wins;
* ties keep the FIRST — the greedy, temperature-0 proposal — so N=3 on an easy drawing
  returns bit-for-bit what N=1 would have.

The ordering is a total order over (verifies, reprojection, verify score, index), which
is why it can be stated as a property and tested as one rather than trusted.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Candidate:
    """One sampled proposal and everything the selector is allowed to consider.

    Deliberately NOT including the model's own confidence. The whole point of scoring
    against a deterministic renderer is that the model's self-report is the thing we
    stopped trusting; letting it back in as a tie-break would reintroduce it at the
    only moment it matters.
    """

    ir: dict[str, Any]
    verify_ok: bool
    verify_score: float = 0.0
    reprojection_iou: float | None = None
    label: str = ""


@dataclass
class Selection:
    """Which candidate won, and why — for the trace."""

    winner: Candidate
    index: int
    reason: str
    considered: int = 1
    rejected: list[str] = field(default_factory=list)


def _rank(candidate: Candidate, index: int) -> tuple:
    """The total order. Higher is better; index breaks ties toward the first."""
    return (
        1 if candidate.verify_ok else 0,
        candidate.reprojection_iou if candidate.reprojection_iou is not None else -1.0,
        candidate.verify_score,
        -index,
    )


def select_best(candidates: list[Candidate]) -> Selection:
    """Pick the best proposal under the ordering above.

    Raises on an empty list rather than returning a sentinel: "no candidates" is a
    pipeline bug, and a None winner would be discovered three layers downstream as a
    missing solid.
    """
    if not candidates:
        raise ValueError("no candidates to select from")

    best_index = 0
    best_rank = _rank(candidates[0], 0)
    for i, candidate in enumerate(candidates[1:], start=1):
        rank = _rank(candidate, i)
        if rank > best_rank:
            best_index, best_rank = i, rank

    winner = candidates[best_index]
    if best_index == 0:
        reason = "the first proposal was not beaten"
    elif winner.verify_ok and not candidates[0].verify_ok:
        reason = f"proposal {best_index} verifies and the first did not"
    elif (
        winner.reprojection_iou is not None
        and candidates[0].reprojection_iou is not None
        and winner.reprojection_iou > candidates[0].reprojection_iou
    ):
        reason = (
            f"proposal {best_index} matches the drawing better "
            f"(IoU {winner.reprojection_iou:.2f} vs {candidates[0].reprojection_iou:.2f})"
        )
    else:
        reason = f"proposal {best_index} verified better"

    return Selection(
        winner=winner,
        index=best_index,
        reason=reason,
        considered=len(candidates),
        rejected=[
            c.label or f"proposal {i}"
            for i, c in enumerate(candidates)
            if i != best_index
        ],
    )


def never_worse_than_first(selection: Selection, candidates: list[Candidate]) -> bool:
    """The §11 P3 property, checkable at runtime as well as in a test.

    Cheap enough to assert on every selection, and it is the one invariant whose failure
    would be invisible: a worse-but-chosen proposal still produces a solid.
    """
    first = _rank(candidates[0], 0)
    chosen = _rank(selection.winner, selection.index)
    return chosen >= (first[0], first[1], first[2], chosen[3])
