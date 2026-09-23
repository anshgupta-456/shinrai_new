"""Score a solid against what the DRAWING says, not against a customer STL.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Ported by shape from `eval/sheet_truth.py` in the SKU tree (deleted in
97c28535), whose reason is unchanged:

    `run_stl_gate` compares our solid with the customer's STL, and on
    several pairs those two are not the same object … complex_drawing_2 —
    the sheet states t=2.0 mm, the pipeline answered 2.0, and the STL is
    the FORMED panel at 15.0. Marked FAIL.

The STL proves manufacture; this proves READING, and reading is what the
pipeline is limited by.

TWO RULES THAT MATTER MORE THAN THE ARITHMETIC.

`verdict: None` when a sheet has no hand-read entry — never a miss. Truth
exists for 5 of the 69 here, and an unmeasured drawing counted as a failure
is how a corpus with partial truth quietly becomes a bad score.

The outline is compared UNORDERED. A 660 x 495 plate and a 495 x 660 plate
are the same plate seen from another corner, and which axis the reader
called width is not something the drawing settles.

WHICH DRAWING IS WHICH. The truth file is keyed by the STL set's names, and
those five files are RE-EXPORTS of drawings in the customer corpus — same
rendered pixels, different bytes, different filename. MEASURED 2026-09-22
by rendering all 69 and all 5 and matching page-1 hashes, so `ALIASES` is
not a guess about names, it is a pixel identity.
"""
from __future__ import annotations

import json
import pathlib

TRUTH = pathlib.Path(__file__).resolve().parent / "drawing_truth.json"

#: customer drawing stem -> the truth file's key for the same pixels.
ALIASES = {
    "182-260302-1823-NAM-88280001_0001": "easy_drawing_1",
    "023-260625-3835-NAM-CAD-製作依頼(注番2253-001)": "normaldrawing_1",
    "9423-260702-381-NAM--注文お願いいたします。（KDS什器）": "normaldrawing_2",
    "272-260701-4201-HX-CAD-272_坪井電機工業　株式会社_64280001_0001": "complex_drawing_1",
    "590-260624-9234-HX-MS-590_汎高圧工業株式会社_82400001_0001": "complex_drawing_2",
}

#: How far a built dimension may sit from the printed one and still match.
DEFAULT_TOL = 0.05


def load(path=None):
    """The `sheets` map, or `{}`. A missing truth file is not an error —
    the gate must still run on a corpus with no hand-read truth."""
    try:
        return json.loads((path or TRUTH).read_text(encoding="utf-8")).get("sheets") or {}
    except Exception:  # a missing truth file is the smaller problem
        return {}


def key_for(drawing):
    """`182-….pdf` -> `easy_drawing_1`; anything else -> its own stem."""
    stem = pathlib.Path(str(drawing)).stem
    return ALIASES.get(stem, stem)


def expectations(drawing, sheets):
    """Every part this sheet describes that can be scored at all."""
    entry = sheets.get(key_for(drawing))
    rows = tuple((entry or {}).get("pages") or ()) if isinstance(entry, dict) else ()
    return tuple(
        {
            "part": str(page.get("part") or "?"),
            "outline_mm": (float(outline[0]), float(outline[1])),
            "thickness_mm": float(page["thickness_mm"]),
            "stl_matches_sheet": bool(page.get("stl_matches_sheet", True)),
        }
        for page in rows
        if isinstance(page, dict) and page.get("thickness_mm") is not None
        for outline in (page.get("outline_mm"),)
        if isinstance(outline, (list, tuple)) and len(outline) >= 2
    )


def _within(a, b, tol):
    """Relative agreement, larger side as the base so zero never divides."""
    base = max(abs(a), abs(b))
    return base == 0.0 or abs(a - b) / base <= tol


def _dims(bounds):
    return sorted(float(v) for v in bounds[:3])


def _wanted(want):
    return sorted([float(want["outline_mm"][0]), float(want["outline_mm"][1]),
                   float(want["thickness_mm"])])


def matches(bounds, want, tol=DEFAULT_TOL):
    """Does this solid's bounding box match one part of the sheet?"""
    return _MATCH[bounds is not None and len(tuple(bounds)) >= 3](bounds, want, tol)


_MATCH = {
    True: lambda bounds, want, tol: all(
        _within(a, b, tol) for a, b in zip(_dims(bounds), _wanted(want))
    ),
    False: lambda _b, _w, _t: False,
}


def _miss(bounds, wants):
    """The nearest part it FAILED to be, so the number is readable."""
    closest = min(wants, key=lambda want: sum(
        abs(a - b) for a, b in zip(_dims(bounds), _wanted(want))))
    return {
        "verdict": "MISS", "part": closest["part"],
        "built_mm": _dims(bounds), "expected_mm": _wanted(closest),
    }


def _hit(bounds, want):
    return {"verdict": "PASS", "part": want["part"],
            "built_mm": _dims(bounds), "expected_mm": _wanted(want)}


def _judged(bounds, wants, tol):
    hits = tuple(want for want in wants if matches(bounds, want, tol))
    return _JUDGED[len(hits) > 0](bounds, hits, wants)


_JUDGED = {
    True: lambda bounds, hits, _w: _hit(bounds, hits[0]),
    False: lambda bounds, _h, wants: _miss(bounds, wants),
}
_SOLID = {
    True: _judged,
    False: lambda _b, wants, _t: {
        "verdict": "NO-CAD", "detail": "no solid to compare with the sheet",
        "expected_mm": [_wanted(want) for want in wants],
    },
}


def score(drawing, bounds=None, *, tol=DEFAULT_TOL, sheets=None):
    """`{verdict, …}` against the sheet, or `verdict: None` when unknown."""
    wants = expectations(drawing, sheets if sheets is not None else load())
    return _SCORE[len(wants) > 0](drawing, bounds, wants, tol)


_SCORE = {
    True: lambda _d, bounds, wants, tol: _SOLID[bool(bounds)](bounds, wants, tol),
    False: lambda _d, _b, _w, _t: {"verdict": None,
                                   "detail": "no hand-read truth for this sheet"},
}
