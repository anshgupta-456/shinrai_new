"""P0 — no number on a sheet may end the document.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-21: `596-BIN` spent twelve minutes in READ and then died with
an unhandled `IndexError` at `cad/standards.py::_band`, writing no `ir.json`
and no `verify_report.json` — only the rastered page. The number that did it
was `0369043998`, the fax header printed across the top of the sheet.

Two partial functions, the same shape, both reachable from a real drawing:

    standards._band   hits = (v for hi, v in table if nominal <= hi); hits[0]
    k_factor.lookup   hits = (k for hi, k in rows  if rt      <= hi); hits[0]

ISO 2768 legitimately stops at 4000 mm and the K-factor table at R/T 99. The
tables are right. The fault is asking them a question outside their range and
subscripting the empty answer.

A lookup that runs off the end of a table returns NO ROW, RECORDED — never
`hits[0]`. And a phone number is not a dimension, so it should not have
reached a tolerance table at all.
"""
from __future__ import annotations

import pytest

from drawing_pipeline.cad import call
from drawing_pipeline.cad.k_factor import lookup
from drawing_pipeline.cad.sheetmetal import sheetmetal


def _dim(text):
    return {"id": "d1", "original_text": text, "value_mm": None, "geometry_refs": ()}


# --- the two partial functions -------------------------------------------------

@pytest.mark.parametrize("text", ["6904", "0369043998", "90601248361", "175000811"])
def test_a_number_past_the_tolerance_table_does_not_raise(text):
    """The fax header killed a 12-minute job. It may cost a row, never the job."""
    rows = call("cad.standards", (_dim(text),))
    assert isinstance(rows, tuple)


def test_a_number_inside_the_table_still_resolves():
    """Totality must not be bought by making the lookup useless."""
    rows = call("cad.standards", (_dim("30"),))
    assert rows and rows[0]["nominal_mm"] == 30.0
    assert rows[0]["tolerance_mm"] == 0.2


@pytest.mark.parametrize("rt", [99.5, 120.0, 1e6])
def test_a_bend_ratio_past_the_k_table_does_not_raise(rt):
    """A radius misread as R120 on a t1.0 sheet is R/T 120 — and 曲げ is the
    core of what this factory quotes, so this path may not be allowed to die."""
    assert lookup("SPHC", rt) is None or isinstance(lookup("SPHC", rt), float)


@pytest.mark.parametrize("rt", [0.5, 1.0, 50.0, 99.0])
def test_a_bend_ratio_inside_the_k_table_still_resolves(rt):
    assert isinstance(lookup("SPHC", rt), float)


def test_sheetmetal_survives_an_impossible_bend_ratio():
    """End to end: the shape that crashed, through the public function."""
    ir = {
        "features": [{"id": "b1", "feature_type": "bend",
                      "params": {"angle_deg": 90, "radius_mm": 120.0}}],
        "dimensions": [],
        "thickness_mm": 1.0,
    }
    out = sheetmetal(ir, package={})
    assert isinstance(out, dict)


# --- business text is not a dimension -----------------------------------------

@pytest.mark.parametrize("text", [
    "TEL048-2229830",
    "Tel & Fax 03-6904-3998",
    "090-6012-4361",
    "〒175-0081",
    "2026年07月02日",
    "0369043998",
    "ページ 01/01",
])
def test_business_text_never_becomes_a_toleranced_feature(text):
    """`2026` did not crash — it silently became a 2026 mm toleranced feature.
    That is the same fault, not raising."""
    assert call("cad.standards", (_dim(text),)) == ()


@pytest.mark.parametrize("text", [
    "M8", "12H7", "5キリ", "8リーマ", "30", "φ12",
    "仕様 t3.2",   # 仕様 = SPECIFICATION; a bare `様` pattern ate this gauge
    "No.5 穴",     # reads as a numbered hole, not a drawing number
    "材質 SS400", "板厚 3.2", "8枚", "2-M6 深10",
])
def test_real_callouts_are_untouched_by_the_filter(text):
    """The filter must not cost a single engineering callout.

    The costs are not symmetric: refusing a real callout loses a dimension the
    part needs, while admitting a junk one costs a tolerance row nobody reads.
    Both entries flagged above were caught making the expensive mistake."""
    assert call("cad.standards", (_dim(text),)) != ()


# --- the fit path runs off a shorter table than the general one ---------------

@pytest.mark.parametrize("text", ["φ60H7", "80H7", "φ120G6"])
def test_a_fit_past_the_iso286_table_does_not_raise(text):
    """`_fit` UNPACKS `_band` into a pair, and `ISO_286_H7` stops at 50 mm —
    so a φ60H7 bore ran the same partial function and then destructured the
    result. Found by a surviving mutant: making `_band` total was not enough,
    because no test reached this branch."""
    rows = call("cad.standards", (_dim(text),))
    assert isinstance(rows, tuple)
    assert all(row["kind"] != "fit" or "upper_mm" in row for row in rows)


def test_a_fit_inside_the_iso286_table_still_resolves():
    rows = call("cad.standards", (_dim("φ12H7"),))
    assert rows[0]["upper_mm"] == 0.018
    assert rows[0]["lower_mm"] == 0.0


# --- determinism ---------------------------------------------------------------

def _ambiguous_arcs():
    """Two overlapping arcs: several circles fit, so WHICH one RANSAC returns
    depends on the samples it draws. Measured unseeded: 4 distinct answers in
    6 calls. A clean single circle cannot show this — which is why the first
    version of this guard was survived by its mutant."""
    import numpy as np

    t = np.linspace(0.0, 1.6 * np.pi, 60)
    return np.vstack([
        np.column_stack((50 + 20 * np.cos(t), 50 + 20 * np.sin(t))),
        np.column_stack((62 + 21 * np.cos(t), 47 + 21 * np.sin(t))),
    ])


def test_the_circle_fit_is_the_same_every_call():
    """§7A.1 — "a score that oscillates is not a measurement". Unseeded RANSAC
    made `test_golden_cad_ink_job_is_stable` pass alone and fail in-suite, and
    made `test_same_input_same_output` a claim the tree could not honour."""
    import numpy as np

    from drawing_pipeline.geometry.holes import _ransac_fit

    pts = _ambiguous_arcs()
    runs = []
    for _ in range(5):
        np.random.rand(997)            # perturb the global RNG between calls
        out = _ransac_fit(pts)
        runs.append(tuple(map(tuple, out[0]["points"].tolist())) if out else ())
    assert len(set(runs)) == 1, f"{len(set(runs))} different fits from one input"
