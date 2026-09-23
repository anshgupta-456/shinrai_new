"""P4 — the schema used to forbid the one thing this lane is for.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`diameter_mm` sat in `FORBIDDEN` beside `bbox` and `center`, and every
brief ended with *"do not write millimetres"*. So a reader that had
correctly read `9 × 30 × t2` off `596-BIN` had no field to answer in, and
the IR shipped one dimension and no sized feature.

The distinction these tests pin is the whole of §6: a READ VALUE is not a
COORDINATE. A model's own bbox scored IoU≈0 on this stack, so positions
stay refused — in the schema, not merely in the prompt. A magnitude
printed on the sheet is evidence, ranked `vlm` = 5, level with the ink and
never above it.
"""
from __future__ import annotations

from drawing_pipeline.semantic import call
from drawing_pipeline.semantic.openai_compat import _compact

#: Position-shaped. Refused, permanently.
COORDINATES = {"bbox", "center", "points", "x", "y", "cx", "cy", "width_px", "height_px", "radius_px"}
#: Magnitude-shaped. The answer.
VALUES = {"value_mm", "diameter_mm", "thickness_mm", "pitch_mm", "pcd_mm", "corner_radius_mm", "quantity"}


def _inner():
    schema = call("semantic.schema")
    items = ((schema.get("properties") or {}).get("features") or {}).get("items") or {}
    return set(items.get("properties") or {})


# --- the schema -------------------------------------------------------------

def test_the_reader_has_a_field_for_every_magnitude_a_sheet_states():
    assert VALUES <= _inner()


def test_a_value_must_declare_that_it_was_read():
    """A magnitude with no provenance is a number the model produced."""
    inner = ((call("semantic.schema")["properties"]["features"]).get("items") or {})["properties"]
    assert inner["value_source"]["enum"] == ["read"]


def test_no_coordinate_survived_the_widening():
    """The point of P4 is a bigger answer, not a looser one."""
    assert _inner().isdisjoint(COORDINATES)


def test_a_coordinate_added_back_is_a_mutant():
    names = _inner() | {"cx"}
    assert not names.isdisjoint(COORDINATES)


def test_the_schema_still_refuses_anything_it_did_not_name():
    items = ((call("semantic.schema")["properties"]["features"]).get("items") or {})
    assert items["additionalProperties"] is False


def test_value_keys_are_published_for_the_lane_that_ranks_them():
    """BIND must not carry a second copy of this list."""
    assert VALUES <= set(call("semantic.value_keys"))


# --- the brief --------------------------------------------------------------

def test_the_brief_no_longer_forbids_the_answer():
    text = "\n".join(call("skills.load", name) for name in call("skills.bundle"))
    rendered = _render_all()
    assert "do not write millimetres" not in (text + rendered).lower()


def test_the_brief_asks_for_the_provenance_of_a_value():
    assert "value_source" in _render_all()


def test_the_brief_still_refuses_positions():
    assert "bbox" in _render_all().lower()


def _render_all():
    from drawing_pipeline.semantic.skills import _render, bundle

    return "\n".join(_render(name) for name in bundle())


# --- the payload ------------------------------------------------------------

PAGE = {
    "page_id": "p1",
    "page_size": (1000, 500),
    "ocr": ({"id": "o1", "text": "30"},),
    "geometry": {
        "holes": ({"id": "h_001", "center": (250.0, 100.0), "radius_px": 4.5, "diameter_mm": 9.0},),
        "slots": ({"id": "sl_001", "center": (500.0, 250.0), "width_px": 10.0, "length_px": 40.0},),
        "components": ({"id": "c_001", "center": (1.0, 2.0)},),
    },
}


def test_a_citable_id_arrives_with_a_size_and_a_place():
    """`{"id": "h_001"}` × 417 is a list to guess from, not evidence."""
    hole = _compact(PAGE, {})["geometry"]["holes"][0]
    assert hole["size_mm"] == (9.0, 9.0)
    assert hole["at"] == (0.25, 0.2)


def test_a_pool_nothing_can_cite_stays_a_bare_id():
    """Describing it costs tokens and buys nothing — a feature pointing
    into `components` is unresolvable by construction."""
    assert _compact(PAGE, {})["geometry"]["components"][0] == {"id": "c_001"}


def test_pixels_and_millimetres_are_never_confused():
    """A bare pair that might be either is a number nobody can rank."""
    slot = _compact(PAGE, {})["geometry"]["slots"][0]
    assert slot["size_px"] == (10.0, 40.0)
    assert "size_mm" not in slot


def test_no_place_without_a_page_to_normalise_against():
    page = {**PAGE, "page_size": None}
    assert "at" not in _compact(page, {})["geometry"]["holes"][0]


def test_a_circle_is_described_by_its_diameter_not_its_radius():
    page = {**PAGE, "geometry": {"holes": ({"id": "h", "center": (0.0, 0.0), "radius_px": 5.0},)}}
    assert _compact(page, {})["geometry"]["holes"][0]["size_px"] == (10.0, 10.0)
