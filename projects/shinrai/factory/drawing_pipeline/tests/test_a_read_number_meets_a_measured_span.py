"""S5b BIND — the verb the spec never named, and the whole of §3.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The work existed in four modules that each did a quarter of it and none of
which could see the others: `wire._sized` took the two largest numbers,
`scale.py` starved for spans, `ir/features._params` carried only measured
millimetres, and `represent._link_dims` needed a role nobody assigned.

The case that motivates the stage is `596-BIN`. It produces **zero spans**
— its dimension lines are freehand and the morphological opening cannot
see them — so every lane that needs a span runs empty and `px_per_mm`
stays `None`. The reader still reads `9 × 30 × t2` off the sheet. A read
number over the pixels the ink measured is a scale on a sheet where the
span lane has nothing to offer, and that is the handshake of §5.1 done at
page level.
"""
from __future__ import annotations

from drawing_pipeline.bind import call

#: 800 × 400 px of plate. Nothing drew a dimension line on it.
PLATE = {"id": "outline_1", "bbox": (100.0, 50.0, 900.0, 450.0)}
HOLE = {"id": "h_001", "center": (200.0, 200.0), "radius_px": 40.0}


def _package(outline=None, extent=None, scale=None, holes=(HOLE,)):
    return {
        "pages": (
            {
                "page_id": "p1",
                "ocr": ({"id": "o1", "text": "30"},),
                "geometry": {
                    "outlines": (outline or PLATE,),
                    "extent": extent or {},
                    "scale": scale or {},
                    "holes": tuple(holes),
                },
            },
        )
    }


def _read(role, value, **extra):
    return {
        "id": "f1", "page_id": "p1", "feature_type": "dimension", "role": role,
        "value_mm": value, "value_source": "read", "linked_ocr": ("o1",), **extra,
    }


def _out(package, features=()):
    return call("bind.resolve", package, features=features)


def _outline(bound):
    return bound["package"]["pages"][0]["geometry"]["outlines"][0]


def _page(bound):
    return bound["package"]["pages"][0]["geometry"]


# --- ① the handshake --------------------------------------------------------

def test_a_read_number_becomes_the_extent_when_no_line_measures_it():
    """The 596-BIN case: no span, so the ink lane has no candidate at all."""
    bound = _out(_package(), (_read("width", 30.0),))
    assert _outline(bound)["width_mm"] == 30.0
    assert _outline(bound)["extent_source"] == "vlm"


def test_the_page_becomes_metric_from_a_read_number_and_measured_pixels():
    """800 px of plate over 30 stated mm is 26.67 px/mm — on a sheet where
    `px_per_mm` has only ever been `None`."""
    bound = _out(_package(), (_read("width", 30.0),))
    assert abs(bound["report"][0]["px_per_mm"] - 800.0 / 30.0) < 1e-9


def test_a_scale_is_never_taken_back_out_of_a_scale():
    """`cv` IS pixels over a scale. Deriving a scale from it returns the
    scale it was made from and would let one guess vote for itself twice."""
    outline = {**PLATE, "width_mm": 30.0, "extent_source": "cv"}
    bound = _out(_package(outline=outline))
    assert bound["report"][0]["px_per_mm"] is None


def test_spans_that_contradicted_each_other_do_not_supply_a_scale():
    """`binding.estimate_scale` already says so; BIND must not ignore it."""
    bound = _out(_package(extent={"px_per_mm": 97.0, "disagreed": True}))
    assert bound["report"][0]["px_per_mm"] is None


# --- ② millimetres across the pool -----------------------------------------

def test_the_pool_gains_millimetres_it_never_had():
    """The line `page.measure` was written for and has never executed: it
    resolved a better scale and then converted the holes with the old one."""
    bound = _out(_package(), (_read("width", 30.0),))
    hole = _page(bound)["holes"][0]
    assert abs(hole["diameter_mm"] - 80.0 / (800.0 / 30.0)) < 1e-6
    assert bound["report"][0]["millimetres_applied"] == 1


def test_a_millimetre_already_measured_is_not_restated():
    """This stage resolves; it does not re-measure."""
    measured = {**HOLE, "diameter_mm": 1.5}
    bound = _out(_package(holes=(measured,)), (_read("width", 30.0),))
    assert _page(bound)["holes"][0]["diameter_mm"] == 1.5


def test_no_scale_means_no_millimetres_and_not_a_zero():
    bound = _out(_package())
    assert "diameter_mm" not in _page(bound)["holes"][0]


# --- ③ roles ----------------------------------------------------------------

def test_the_axis_a_number_was_bound_to_reaches_the_feature_that_cites_it():
    """`represent._link_dims` has always had `ROLE_PARAMS` and has never
    been handed a role by anything but the model."""
    extent = {"width": {"value_mm": 30.0, "region_id": "o1", "source": "ink_span"}}
    plate = {**PLATE, "width_mm": 30.0, "extent_source": "ink_span"}
    other = {"id": "f2", "page_id": "p1", "feature_type": "dimension", "linked_ocr": ("o1",)}
    bound = _out(_package(outline=plate, extent=extent), (other,))
    assert bound["features"][0]["role"] == "width"
    assert bound["features"][0]["role_source"] == "bind"


def test_a_struck_row_is_never_restamped_as_an_axis():
    """`struck` and `reference` decide whether a dimension DRIVES and were
    established from the page itself."""
    extent = {"width": {"value_mm": 30.0, "region_id": "o1", "source": "ink_span"}}
    plate = {**PLATE, "width_mm": 30.0, "extent_source": "ink_span"}
    struck = {"id": "f2", "page_id": "p1", "role": "struck", "linked_ocr": ("o1",)}
    bound = _out(_package(outline=plate, extent=extent), (struck,))
    assert bound["features"][0]["role"] == "struck"


# --- ④ the ranked merge -----------------------------------------------------

def test_a_measured_span_is_not_displaced_by_a_reading():
    plate = {**PLATE, "width_mm": 29.8, "extent_source": "ink_span"}
    bound = _out(_package(outline=plate), (_read("width", 30.0),))
    assert _outline(bound)["width_mm"] == 29.8


def test_a_reading_that_contradicts_the_ink_is_recorded_not_dropped():
    plate = {**PLATE, "width_mm": 29.8, "extent_source": "ink_span"}
    bound = _out(_package(outline=plate), (_read("width", 45.0),))
    conflicts = bound["report"][0]["width"]["conflicts"]
    assert conflicts == ({"value": 45.0, "source": "vlm", "rank": 5},)
    assert bound["report"][0]["width"]["value"] == 29.8


def test_a_value_the_reader_did_not_declare_read_is_counted_not_used():
    """A magnitude with no provenance is a number the model produced."""
    bound = _out(_package(), ({**_read("width", 30.0), "value_source": None},))
    assert _outline(bound).get("width_mm") is None
    assert bound["report"][0]["width_unstamped"] == 1


def test_an_axis_nobody_stated_stays_absent():
    """Never zero, never a fallback — the repair ladder can act on absence
    and cannot act on a confident wrong number."""
    bound = _out(_package(), (_read("width", 30.0),))
    assert _outline(bound).get("height_mm") is None
    assert bound["report"][0]["height"] is None


def test_a_gauge_needs_no_role_because_no_one_dimensions_a_thickness():
    feature = {"id": "f1", "page_id": "p1", "thickness_mm": 2.0, "value_source": "read", "linked_ocr": ("o1",)}
    bound = _out(_package(), (feature,))
    assert _outline(bound)["thickness_mm"] == 2.0


def test_a_gauge_does_not_downgrade_a_measured_width():
    """`extent_source` describes the EXTENT and the gauge has its own stamp.

    Folded into one string, `rank.rank_of` takes the pair at the WEAKEST of
    three, so a `t3.2` token read off the sheet would demote a width that a
    dimension line measured. `wire._gauge` puts the gauge on the outline,
    which is the `ocr_callout` path."""
    plate = {**PLATE, "width_mm": 29.8, "extent_source": "ink_span", "thickness_mm": 3.2}
    out = _outline(_out(_package(outline=plate)))
    assert out["extent_source"] == "ink_span"
    assert out["thickness_source"] == "ocr_callout"


def test_a_gauge_the_reader_supplied_says_so():
    """The other half of the same rule: provenance follows the lane."""
    gauge = {"id": "f1", "page_id": "p1", "thickness_mm": 2.0, "value_source": "read", "linked_ocr": ("o1",)}
    out = _outline(_out(_package(), (gauge,)))
    assert out["thickness_mm"] == 2.0
    assert out["thickness_source"] == "vlm"


def test_a_second_outline_is_not_told_it_is_the_size_of_the_first():
    """The candidate came from the FIRST outline. Multi-part is out of
    scope for v2; this is the shape that stays correct when it arrives."""
    second = {"id": "outline_2", "bbox": (0.0, 0.0, 10.0, 10.0)}
    package = _package()
    page = package["pages"][0]
    package = {"pages": ({**page, "geometry": {**page["geometry"], "outlines": (PLATE, second)}},)}
    bound = _out(package, (_read("width", 30.0),))
    rows = bound["package"]["pages"][0]["geometry"]["outlines"]
    assert rows[0]["width_mm"] == 30.0
    assert "width_mm" not in rows[1]


# --- ⑤ the cross-check ------------------------------------------------------

def test_a_disagreeing_scale_is_a_defect_on_the_record():
    """`143-260302-5738-NGN-HX` resolved 97.0 px/mm on one page and 0.0371
    on the other. The only reason anybody knows is that it said so.

    ASSERTED ON WHAT `resolve` RETURNS, not on the helper. The first draft
    of this test called `bind.cross_check` itself and passed while the
    stage ignored it — proving the function worked and not that anything
    ran it. That is the defect this whole document is about, committed in
    the test written to prevent it; the mutation sweep caught it."""
    bound = _out(_package(extent={"px_per_mm": 97.0}, scale={"px_per_mm": 7.87, "source": "ocr_callout"}))
    assert bound["defects"]["scale_disagreement"][0]["page_id"] == "p1"
    assert call("bind.cross_check", bound["report"])[0]["page_id"] == "p1"


def test_pages_of_one_document_are_checked_against_each_other():
    assert call("bind.consistent", ({"px_per_mm": 7.87}, {"px_per_mm": 7.88}))
    assert not call("bind.consistent", ({"px_per_mm": 97.0}, {"px_per_mm": 0.0371}))


# --- the stage ---------------------------------------------------------------

def test_bind_is_in_the_spine_between_understanding_and_representing():
    from drawing_pipeline.pipeline import STAGES

    assert STAGES.index("bind") == STAGES.index("interpret") + 1
    assert STAGES.index("bind") == STAGES.index("represent") - 1


def test_the_stage_hands_on_the_bound_package_not_the_original():
    from drawing_pipeline.pipeline import call as pipeline_call

    job = {"package": _package(), "features": (_read("width", 30.0),)}
    out = pipeline_call("pipeline.bind", job)
    assert out["package"]["pages"][0]["geometry"]["outlines"][0]["width_mm"] == 30.0
    assert out["bind_report"][0]["px_per_mm"] is not None


def test_an_empty_job_binds_nothing_and_does_not_raise():
    out = call("bind.resolve", {}, features=())
    assert out["package"]["pages"] == ()
    assert out["report"] == ()
