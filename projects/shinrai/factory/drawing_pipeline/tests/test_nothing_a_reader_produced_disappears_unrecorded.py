"""P5 ④ — `drop_unresolvable` became `mark_unresolved`, and why it had to.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED: **29 of 40** stored extractions cite an id they never declared —
`plate.t` against an entity called `outline`, `ha1` copied out of an
example. That is the common case on this corpus, not the rare one, and
`drop_unresolvable` DELETED every one of them.

The deletion destroyed two different things at once. A reader that read
`t2.0` correctly and then cited a name from an example lost the READING
along with the bad reference, and the record showed a sheet with no
thickness rather than a thickness whose citation was wrong. Only one of
those is the reader's defect and only one of them is actionable.

THE WIDENING IS OF THE RECORD, NEVER OF THE SOLID. A marked row keeps its
values and carries `resolved: False`; Stage 7 skips it, because a feature
with no geometry to point at has no geometry to realise — and a cut op
with no position lands wherever `_centres` guesses. That guard is the
reason this change is safe, so it is tested here beside the widening.
"""
from __future__ import annotations

from drawing_pipeline.evidence import call

PACKAGE = {
    "pages": (
        {
            "page_id": "p1",
            "ocr": ({"id": "o1", "text": "t2.0"},),
            "geometry": {"holes": ({"id": "h_001", "center": (5.0, 5.0), "radius_px": 2.0},)},
        },
    )
}


def _index():
    return call("provenance.index", PACKAGE)


def _mark(feature):
    return call("provenance.mark_unresolved", (feature,), _index())[0]


# --- the reading survives its citation --------------------------------------

def test_a_reading_with_a_fabricated_citation_keeps_its_value():
    """`plate.t` exists in no payload. The 2.0 was still read off the sheet."""
    row = _mark({"feature_type": "dimension", "thickness_mm": 2.0, "geometry_refs": ("plate.t",)})
    assert row["thickness_mm"] == 2.0
    assert row["resolved"] is False
    assert row["unresolved_refs"] == ("plate.t",)


def test_the_old_behaviour_is_still_available_and_still_deletes():
    """`builder.py`'s link features keep it: a link between two ids that do
    not exist is not a reading, it is a dangling edge."""
    kept = call("provenance.drop_unresolvable",
                ({"feature_type": "dimension", "geometry_refs": ("plate.t",)},), _index())
    assert kept == ()


def test_a_row_that_resolves_is_not_marked_at_all():
    row = _mark({"feature_type": "hole", "geometry_refs": ("h_001",)})
    assert "resolved" not in row
    assert "unresolved_refs" not in row


def test_a_half_resolved_row_names_only_the_half_that_failed():
    row = _mark({"feature_type": "hole", "geometry_refs": ("h_001", "ha1"), "linked_ocr": ("o1",)})
    assert row.get("resolved") is not False, "it has real geometry — it is buildable"
    assert row["unresolved_refs"] == ("ha1",)
    assert row["geometry_refs"] == ("h_001",)


def test_a_reading_that_cites_nothing_at_all_is_unresolved():
    """A magnitude with no citation cannot be checked against anything."""
    assert _mark({"feature_type": "dimension", "value_mm": 9.0})["resolved"] is False


# --- the solid does not widen with the record -------------------------------

def test_an_unresolved_feature_is_recorded_and_not_extruded():
    from drawing_pipeline.cad.features import features as cad_features

    ir = {
        "features": (
            {"id": "f1", "feature_type": "hole", "resolved": False, "params": {"diameter_mm": 9.0}},
            {"id": "f2", "feature_type": "hole", "center": (5.0, 5.0), "params": {"diameter_mm": 9.0}},
        ),
        "dimensions": (),
    }
    ops = cad_features(ir=ir, package=PACKAGE)["ops"]
    assert [op.get("id") for op in ops] == ["f2"]


def test_removing_that_guard_is_a_mutant():
    """If an unresolved feature ever reaches the op list, this says so."""
    from drawing_pipeline.cad.features import features as cad_features

    ir = {"features": ({"id": "f1", "feature_type": "hole", "resolved": False,
                        "params": {"diameter_mm": 9.0}},), "dimensions": ()}
    assert cad_features(ir=ir, package=PACKAGE)["ops"] == ()


def test_an_unresolved_dimension_is_recorded_and_does_not_drive():
    """There is no entity for Stage 8 to re-measure it against."""
    ir = {"dimensions": (
        {"id": "d1", "value_mm": 2.0, "resolved": False},
        {"id": "d2", "value_mm": 30.0},
    )}
    from drawing_pipeline.ir import call as ir_call

    assert [row["id"] for row in ir_call("ir.driving", ir)] == ["d2"]
