"""A part drawn in words alone does not stop the document's solid; what was said about a replaced outline goes with it.

MEASURED 2026-11-27 on normaldrawing_2, its numbered parts read apart: ⑤ is a pipe described in words under its circled
number (`t1.6 x 16 x 16 x 760`), its crop read `no_entities` + `complex_drawing`; copied into the document, `no_entities`
said the whole document had no solid (`blocks_geometry`), and four read parts shipped no STEP (`needs_clarify`). And ②'s
`path_geometry_invalid` -- said of the model's path, an R3 arc that cannot span its chord -- stayed on the document after
the cut-corner lane had replaced that path with the outline its chains place.
"""
from __future__ import annotations

from factory_kernel.clarify_policy import blocks_geometry
from factory_kernel.page_catalog import combine_page_irs

import factory_pipeline as FP
import plate_outline as PO


def _plate(w: float, extra: list | None = None) -> dict:
    return {"units": "mm", "view": "front",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": w}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
            "features": [], "dimensions": [], "clarify": list(extra or []), "metadata": {}}


NOTHING = [{"code": "no_entities", "message_en": "No geometry entities detected."},
           {"code": "complex_drawing", "message_en": "Drawing contains only a handwritten material specification."}]
NOTE = {"code": "tapped_hole_at_centre_note", "message_en": "M8 at the centre."}


def test_a_cropped_part_with_nothing_drawn_keeps_none_of_its_own_clarify() -> None:
    words = {"units": "mm", "entities": [], "ops": [], "clarify": list(NOTHING), "metadata": {}}
    parts = [(1, _plate(110), []), (2, _plate(110), []), (2, _plate(12.9, [NOTE]), [NOTE]), (2, words, list(NOTHING))]
    kept = FP._clarify_of_parts(parts)
    assert [c["code"] for _i, c in kept] == ["tapped_hole_at_centre_note"]
    assert words["clarify"] == [], "the join copies an IR's own clarify too"
    joined = combine_page_irs([(i, d) for i, d, _c in parts])
    codes = [c.get("code") for c in joined.get("clarify") or []]
    assert "no_entities" not in codes and not blocks_geometry(codes)
    assert joined["metadata"]["parts_without_body"] == [{"page": 2, "suffix": "c", "reason": "no_entities"}]


def test_a_page_read_whole_keeps_its_own_account() -> None:
    """A cover letter is `_drop_pages_that_are_not_parts`' to judge, with its words intact."""
    words = {"entities": [], "clarify": list(NOTHING)}
    kept = FP._clarify_of_parts([(1, _plate(110), []), (2, words, list(NOTHING))])
    assert [c["code"] for _i, c in kept] == ["no_entities", "complex_drawing"] and words["clarify"] == NOTHING


def test_a_split_page_none_of_whose_parts_gave_a_body_keeps_every_word() -> None:
    a, b = {"entities": [], "clarify": list(NOTHING)}, {"entities": [], "clarify": list(NOTHING)}
    kept = FP._clarify_of_parts([(1, _plate(110), []), (2, a, list(NOTHING)), (2, b, list(NOTHING))])
    assert [c["code"] for _i, c in kept] == ["no_entities", "complex_drawing"] * 2


def test_what_was_said_of_a_replaced_outline_goes_with_it() -> None:
    said = [{"code": "path_geometry_invalid"}, {"code": "outline_rebuilt"}, {"code": "material"}]
    replaced = {"metadata": {"plate_from_chains": {"outline": "polygon"}}}
    assert [c["code"] for c in PO.without_replaced_outline_clarify(said, replaced)] == ["material"]
    as_read = {"metadata": {"plate_from_chains": {"to": [308.0, 170.0]}}}
    assert PO.without_replaced_outline_clarify(said, as_read) == said, "a rectangle lane replaced nothing"


def test_the_replaced_outline_s_own_ir_says_nothing_of_its_old_path() -> None:
    ir = {"entities": [{"kind": "path", "id": "outline", "start": [0, 0], "segments": [
        {"kind": "line", "to": [90, 0]}, {"kind": "arc", "to": [90, 6], "radius": 3},
        {"kind": "line", "to": [0, 90]}, {"kind": "line", "to": [0, 0]}]}],
        "clarify": [{"code": "path_geometry_invalid"}, {"code": "material"}], "metadata": {}}
    found = {"width": 90.0, "height": 91.6, "corners": [(0, 0), (90, 0), (90, 6), (0, 90)], "holes": []}
    assert [c["code"] for c in PO.apply_to_ir(ir, found)["clarify"]] == ["material"]
