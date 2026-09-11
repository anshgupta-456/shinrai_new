"""`h1.dia` is a hole's diameter, and must resolve like `target: h1, type: diameter` does.

MEASURED 2026-09-11 on KS-225. The vision model read the sheet's two Ø18 correctly and
bound them as `{"target": "h1.dia", "value": 18}`. The resolver's dotted-target branch
looks the id up in the ENTITY map, a hole is a FEATURE, so the lookup missed and the
dimension was skipped -- never applied to the hole, and then reported by the tolerance
lookup as `resolved: None`, which the verifier counts as a hard `dimension_mismatch`.
Two correct readings became two errors.

The un-dotted spelling always worked. A reader must not depend on which of two
equivalent spellings a model happened to choose.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import resolve
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir


def _ir(dims, *, hole_dia=0.0, circle=False):
    entities = [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                 "width": 270.0, "height": 240.0}]
    features = [{"kind": "hole", "id": "h1", "center": [45.0, 120.0],
                 "diameter": hole_dia if hole_dia else 1.0}]
    if circle:
        entities = [{"kind": "circle", "id": "disk", "center": [0.0, 0.0],
                     "diameter": 1.0}]
        features = []
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": entities, "features": features, "dimensions": dims, "ops": [],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _lin(target, value, type_="linear"):
    return {"type": type_, "id": "d_" + target.replace(".", "_"), "value": value,
            "target": target, "source": "vlm"}


def test_the_dotted_spelling_is_applied_to_the_hole() -> None:
    ir = _ir([_lin("h1.dia", 18.0)])
    hole = next(h for h in resolve(ir).holes if h.id == "h1")
    assert hole.diameter == 18.0


def test_all_three_spellings_agree() -> None:
    for prop in ("d", "dia", "diameter"):
        ir = _ir([_lin("h1." + prop, 18.0)])
        hole = next(h for h in resolve(ir).holes if h.id == "h1")
        assert hole.diameter == 18.0, prop


def test_the_tolerance_row_resolves_and_matches() -> None:
    rows = build_tolerance_report(_ir([_lin("h1.dia", 18.0)]))
    row = next(r for r in rows if r["target"] == "h1.dia")
    assert row["resolved"] == 18.0, row
    assert row["matched"] is True and row["ok"] is True, row


def test_a_correct_dotted_diameter_is_not_a_mismatch() -> None:
    report = verify_sketch_ir(_ir([_lin("h1.dia", 18.0)]), ocr_text="2-φ18 270 x 240")
    assert "dimension_mismatch" not in [i.code for i in report.issues]


def test_a_radius_callout_is_compared_as_the_diameter_it_implies() -> None:
    ir = _ir([_lin("h1.dia", 9.0, type_="radius")])
    hole = next(h for h in resolve(ir).holes if h.id == "h1")
    assert hole.diameter == 18.0
    rows = build_tolerance_report(ir)
    row = next(r for r in rows if r["target"] == "h1.dia")
    assert row["matched"] is True, row


def test_a_spacing_misread_still_does_not_become_a_hole_size() -> None:
    """The plausibility rule the un-dotted form has applies to the dotted one too."""
    ir = _ir([_lin("h1.dia", 114.0)], hole_dia=18.0)
    hole = next(h for h in resolve(ir).holes if h.id == "h1")
    assert hole.diameter == 18.0


def test_a_circle_entity_takes_the_dotted_spelling_too() -> None:
    ir = _ir([_lin("disk.dia", 200.0, type_="diameter")], circle=True)
    disk = next(c for c in resolve(ir).circles if c.id == "disk")
    assert disk.diameter == 200.0
    rows = build_tolerance_report(ir)
    row = next(r for r in rows if r["target"] == "disk.dia")
    assert row["resolved"] == 200.0 and row["matched"] is True, row


def test_an_unknown_id_is_still_unresolved() -> None:
    """The alias widens the spelling, not the set of things that exist."""
    rows = build_tolerance_report(_ir([_lin("h9.dia", 18.0)]))
    row = next(r for r in rows if r["target"] == "h9.dia")
    assert row["resolved"] is None
