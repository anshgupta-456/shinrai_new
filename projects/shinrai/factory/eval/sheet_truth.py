"""Score a solid against what the DRAWING says, not against the customer's STL.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. `run_stl_gate` compares our solid with the customer's STL, and on several pairs
those two are not the same object. `drawing_truth.json` records this per page as
`stl_matches_sheet`, and where it is false the gate is scoring a correct reading as a
failure:

    complex_drawing_2 — the sheet states t=2.0mm, the pipeline answered 2.0, and the
    STL is the FORMED panel at 15.0. Marked FAIL. The entry says
    `stl_matches_sheet: false` and "STL is the formed panel".

The signature repeats across the corpus: one or two axes match exactly, ours' Z is a
stock gauge (3.2, 9, 12, 2), the STL's Z is a formed depth (45.5, 49, 15). That is a
flat blank measured against a folded part, and no amount of pipeline work makes those
equal — chasing it invites "fixing" the reader until it matches a body the drawing does
not describe.

So this scores the other question: does the solid match the OUTLINE and THICKNESS the
sheet prints? It is not a replacement for the STL gate. The STL proves manufacture; this
proves READING, and reading is what the pipeline is currently limited by.

A sheet may describe several parts (easy_drawing_1 holds two, 80x80x8 and 72x54x8) and
the pipeline models one page at a time, so matching ANY of a sheet's parts is a match —
which page it chose is `page_autoselected`'s business, not this file's.
"""
from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

#: Read off the sheets by a human. See the file's own `_why` field.
DEFAULT_TRUTH = Path(__file__).resolve().parent / "corpus" / "drawing_truth.json"


def load_sheets(path: Path | None = None) -> dict[str, Any]:
    """The `sheets` map, or `{}` when the file is absent or unreadable.

    Absent is not an error: the gate must still run on a corpus that has no hand-read
    truth yet, and simply not report a sheet verdict for it.
    """
    p = path or DEFAULT_TRUTH
    try:
        return json.load(io.open(p, encoding="utf-8")).get("sheets") or {}
    except Exception:  # noqa: BLE001 — a missing truth file is a smaller problem
        return {}


def sheet_key(drawing_name: str) -> str:
    """`normaldrawing_1.pdf` -> `normaldrawing_1`, and `3d_3_2.png` -> `3d_3_2`."""
    return Path(drawing_name).stem


def expectations(drawing_name: str, sheets: dict[str, Any]) -> list[dict[str, Any]]:
    """Every part the sheet describes, as `{outline_mm, thickness_mm, part, ...}`.

    Empty when the sheet has no entry — this corpus has hand-read truth for five of
    thirteen, and the rest simply get no sheet verdict rather than a guessed one.
    """
    entry = sheets.get(sheet_key(drawing_name))
    if not isinstance(entry, dict):
        return []
    out: list[dict[str, Any]] = []
    for page in entry.get("pages") or []:
        if not isinstance(page, dict):
            continue
        outline = page.get("outline_mm")
        thickness = page.get("thickness_mm")
        if not isinstance(outline, (list, tuple)) or len(outline) < 2:
            continue
        if thickness is None:
            continue
        out.append({
            "part": str(page.get("part") or "?"),
            "outline_mm": [float(outline[0]), float(outline[1])],
            "thickness_mm": float(thickness),
            "stl_matches_sheet": bool(page.get("stl_matches_sheet", True)),
        })
    return out


def _within(a: float, b: float, tol: float) -> bool:
    """Relative agreement, with the larger side as the base so 0 never divides."""
    base = max(abs(a), abs(b))
    return base == 0.0 or abs(a - b) / base <= tol


def match_one(bounds_mm: list[float], want: dict[str, Any], *, tol: float) -> bool:
    """Does this solid's bounding box match one part of the sheet?

    The outline is compared UNORDERED — a 660x495 plate and a 495x660 plate are the same
    plate seen from a different corner, and which axis the reader called width is not
    something the drawing settles.
    """
    if not bounds_mm or len(bounds_mm) < 3:
        return False
    dims = sorted(float(v) for v in bounds_mm[:3])
    want_dims = sorted([*(float(v) for v in want["outline_mm"]), float(want["thickness_mm"])])
    return all(_within(a, b, tol) for a, b in zip(dims, want_dims))


def score(drawing_name: str, bounds_mm: list[float] | None, *, tol: float,
          sheets: dict[str, Any]) -> dict[str, Any]:
    """`{verdict, detail, part}` against the sheet, or `verdict=None` when unknown.

    `verdict` is None — NOT a failure — when the sheet has no hand-read entry. An
    unmeasured drawing must never be counted as a miss; that is how a corpus with
    partial truth quietly turns into a bad score.
    """
    wants = expectations(drawing_name, sheets)
    if not wants:
        return {"verdict": None, "detail": "no hand-read truth for this sheet"}
    if not bounds_mm:
        return {"verdict": "NO-CAD", "detail": "no solid to compare with the sheet",
                "expected": [w["outline_mm"] + [w["thickness_mm"]] for w in wants]}
    for w in wants:
        if match_one(bounds_mm, w, tol=tol):
            return {"verdict": "PASS", "part": w["part"],
                    "detail": f"matches the sheet: {w['outline_mm']} x {w['thickness_mm']}"}
    closest = min(
        wants,
        key=lambda w: sum(
            abs(a - b) for a, b in zip(
                sorted(float(v) for v in bounds_mm[:3]),
                sorted([*(float(v) for v in w["outline_mm"]), float(w["thickness_mm"])]),
            )
        ),
    )
    return {
        "verdict": "FAIL",
        "part": closest["part"],
        "detail": (
            f"ours {[round(float(v), 1) for v in bounds_mm[:3]]} vs the sheet's "
            f"{closest['outline_mm']} x {closest['thickness_mm']}"
        ),
    }


def disagrees_with_stl(drawing_name: str, sheets: dict[str, Any]) -> bool:
    """True when the sheet's own truth says the STL is NOT the drawn part.

    On those pairs the STL verdict is not evidence about the reader, and saying so is
    the point: `complex_drawing_2` is scored a failure for answering exactly what its
    sheet prints.
    """
    return any(not w["stl_matches_sheet"] for w in expectations(drawing_name, sheets))
