"""A page's own thickness belongs to that page's part after the pages are joined.

MEASURED 2026-11-26 on 013-260303-4586-HT, a fax drawing two plates side by side, written `SUS304 (2B) 6ᵗ-1` and
`4ᵗ-1`. Each part was read alone and the size-note re-read set its own thickness: 44 -> 6 on the first, 25 -> 4 on
the second, each stated as a dimension on `thickness`. The join prefixes every target, so they became
`p1_thickness` and `p1b_thickness` -- names of no part. `resolve` keeps a thickness per part only when it names
one (`<profile>.t`), found none, and gave both plates the larger number: the 4 mm plate shipped 6 mm.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.page_catalog import combine_page_irs
from factory_kernel.resolve import _apply_thickness_to_extrude


def _plate(w: float, h: float, t: float, *, model_t: float) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": model_t, "op": "add"}],
        "features": [],
        "dimensions": [
            {"type": "linear", "id": "w", "value": w, "target": "plate.w"},
            {"type": "linear", "id": "note_thickness", "value": t, "target": "thickness", "source": "vlm"},
        ],
        "metadata": {},
    }


def _joined_heights(pages) -> list[float]:
    ir = parse_sketch_ir(combine_page_irs(pages)).ir
    assert ir is not None
    _apply_thickness_to_extrude(ir)
    return [float(o.height) for o in ir.ops]


def test_two_plates_keep_their_own_thickness() -> None:
    pages = [(1, _plate(150, 90, 6.0, model_t=6.0)), (2, _plate(170, 125, 4.0, model_t=4.0))]
    assert _joined_heights(pages) == [6.0, 4.0]


def test_the_thin_part_is_not_given_the_thick_one_s_in_either_order() -> None:
    pages = [(1, _plate(170, 125, 4.0, model_t=4.0)), (2, _plate(150, 90, 6.0, model_t=6.0))]
    assert _joined_heights(pages) == [4.0, 6.0]


def test_the_thickness_names_the_part_it_came_with() -> None:
    joined = combine_page_irs([(1, _plate(150, 90, 6.0, model_t=6.0)), (2, _plate(170, 125, 4.0, model_t=4.0))])
    plates = [o["profile"] for o in joined["ops"]]
    by_target = {d["target"]: d["value"] for d in joined["dimensions"] if d.get("id", "").endswith("note_thickness")}
    assert by_target == {f"{plates[0]}.t": 6.0, f"{plates[1]}.t": 4.0}


def test_a_page_of_two_parts_does_not_guess_whose_thickness_it_is() -> None:
    """Two extrudes on one page: the bare `thickness` could be either, so it is left as it was."""
    page = _plate(150, 90, 6.0, model_t=6.0)
    page["entities"].append({"kind": "rect", "id": "tab", "corner": [200.0, 0.0], "width": 40.0, "height": 40.0})
    page["ops"].append({"kind": "extrude", "profile": "tab", "height": 6.0, "op": "add"})
    joined = combine_page_irs([(1, page), (2, _plate(170, 125, 4.0, model_t=4.0))])
    targets = [d["target"] for d in joined["dimensions"] if d.get("id", "").endswith("note_thickness")]
    assert not targets[0].endswith(".t")


def test_a_formed_part_s_thickness_is_not_put_on_its_length() -> None:
    """A bar's extrude is its length: its gauge is inside the section, never `<section>.t`."""
    bar = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "polygon", "id": "section",
                      "points": [[0, 0], [70, 0], [70, 3.2], [3.2, 3.2], [3.2, 66.5], [0, 66.5]]}],
        "ops": [{"kind": "extrude", "profile": "section", "height": 2582.0, "op": "add"}],
        "features": [],
        "dimensions": [{"type": "linear", "id": "note_thickness", "value": 3.2, "target": "thickness"}],
        "metadata": {},
    }
    joined = combine_page_irs([(1, _plate(150, 90, 6.0, model_t=6.0)), (2, bar)])
    targets = [d["target"] for d in joined["dimensions"] if d.get("id", "").endswith("note_thickness")]
    assert not targets[1].endswith(".t")
