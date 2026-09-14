"""A page of a fax is a part, unless the pages agree they are views of one.

MEASURED 2026-09-07 through the product API on whole PDFs. `easy_drawing_1` is sheets 1/6
and 6/6 of a six-part quotation — an 80 x 80 flange and a 72 x 54 flange. Fed both pages
the job came back `holes_off_plate` with a fragmented solid at 51.7 % dimensional error;
fed either page alone, each reads exactly right. `normaldrawing_2` is five parts over two
pages and its gauge came back 2.0 where the pages state t1.6 and t3.2.

Per page the corpus scored 6 of 7 at 0.00 % on the envelope; through the API on whole
documents, 2 of 5. The difference was entirely that the extractor got every page at once.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.page_catalog import (
    build_page_catalog,
    choose_page,
    combine_page_irs,
    extents_agree,
    pages_are_one_part,
    parts_from_pages,
)

#: easy_drawing_1's two sheets, as their OCR reads.
FLANGE_80 = "部品見積依頼書 1/6 25A 特殊フランジ板 SUS304 No1 t8 80 62 60.1 40 P.C.D85 φ12"
FLANGE_72 = "部品見積依頼書 6/6 25A 特殊フランジ板 SUS304 No1 t8 72 62 54 40 5 7 φ30 4-φ5.5"
#: The same part drawn twice — a plan and a section.
PLAN = "図番 A-1 尺度 1:2 部品名称 ベース 1150 550 475 100 t3.2"
SECTION = "図番 A-1 尺度 1:2 部品名称 ベース 1150 550 215 t3.2"


def test_pages_stating_different_overalls_are_different_parts() -> None:
    cat = build_page_catalog([FLANGE_80, FLANGE_72])
    assert not pages_are_one_part(cat)
    # 85 and not 80 on the first page: its P.C.D 85 bolt circle is larger than its 80 mm
    # plate. This module asks "what size does this page state", not "which number is the
    # outline" — telling a pitch circle from an outline is `dimension_binding`'s job, and
    # the split decision does not need it.
    assert [e.overalls[0] for e in cat] == [85.0, 72.0]


def test_the_material_grade_is_not_a_dimension() -> None:
    """Both of easy_drawing_1's sheets say `SUS304`, so 304 was each page's largest number
    and the pages "agreed" on a 304 mm part — a six-part quotation read as one part drawn
    twice. Grades are stripped by the shared `strip_commercial_tokens`."""
    cat = build_page_catalog([FLANGE_80, FLANGE_72])
    assert all(304.0 not in e.overalls for e in cat)


def test_read_extents_decide_when_they_are_supplied() -> None:
    """A plan and its section must stay together, or the model loses a view. Text alone
    cannot say so — dropping what the pages share removes the part's own overall along
    with the fax number — so the reader's extents are the answer when they exist."""
    cat = build_page_catalog([PLAN, SECTION])
    assert pages_are_one_part(cat, [(1150.0, 550.0), (1150.0, 550.0)])
    assert not pages_are_one_part(cat, [(80.0, 80.0), (72.0, 54.0)])


def test_a_page_the_reader_could_not_measure_abstains() -> None:
    """An unreadable page is not evidence of a second part."""
    cat = build_page_catalog([PLAN, SECTION])
    assert pages_are_one_part(cat, [(1150.0, 550.0), None])
    assert pages_are_one_part(cat, [None, None])


def test_extents_agree_is_orientation_independent() -> None:
    assert extents_agree((80.0, 80.0), (80.0, 80.0))
    assert extents_agree((1150.0, 550.0), (550.0, 1150.0))
    assert not extents_agree((80.0, 80.0), (72.0, 54.0))


def test_a_page_with_no_overall_abstains_rather_than_splitting() -> None:
    """A cover letter is not evidence of a second part."""
    cat = build_page_catalog([PLAN, "いつもお世話になっております。よろしくお願いします。"])
    assert pages_are_one_part(cat)


def test_a_single_page_is_never_split() -> None:
    assert pages_are_one_part(build_page_catalog([FLANGE_80]))


def test_the_page_carrying_the_most_drawing_is_chosen() -> None:
    """Not the largest part — that is the rule for parts on ONE sheet. Across pages the
    document's own order decides, and a cover sheet loses on score."""
    cover = "見積依頼 いつもお世話になっております"
    cat = build_page_catalog([cover, PLAN])
    chosen = choose_page(cat)
    assert chosen is not None and chosen.page == 2


def test_when_no_page_is_a_drawing_the_first_page_is_modelled() -> None:
    """A MAIL SHEET fax with a sketch on every page scores ~0 on all of them —
    the printed header is TEL/FAX/株式会社, and handwriting OCR misses φ.
    Picking the 0.5-vs-0.0 winner modelled page 2's L against the page 1
    plates the operator was looking at (Metalman FAX 452-260702, 2026-09-13).
    Below the drawing threshold those scores are noise: document order wins."""
    mail = (
        "MAIL SHEET 株式会社メタルマン TEL:048-299-3396 FAX:048-299-3397 "
        "発注 KEYTEC いつもお世話になっております"
    )
    # One stray φ on page 2 is a 2-point bump, still far below a drawing page.
    cat = build_page_catalog([mail + " 切板", mail + " φ5 L曲げ"])
    assert all(e.score < 4.0 for e in cat)
    assert cat[1].score > cat[0].score
    chosen = choose_page(cat)
    assert chosen is not None and chosen.page == 1


def test_ties_go_to_the_earlier_page() -> None:
    cat = build_page_catalog([FLANGE_80, FLANGE_80])
    chosen = choose_page(cat)
    assert chosen is not None and chosen.page == 1


def test_an_empty_document_chooses_nothing() -> None:
    assert choose_page(build_page_catalog([])) is None


def test_three_pages_that_disagree_are_three_parts() -> None:
    """A FAX with a different part on each page is three jobs, not one page
    picked and two dropped (Metalman 452-260702: 切板, L曲げ, L曲げ)."""
    cat = build_page_catalog([
        "MAIL SHEET 切板 308 170 t3.2",
        "MAIL SHEET L曲げ 50.3 50 t2.3",
        "MAIL SHEET 長尺 2582 70 t3.2",
    ])
    assert not pages_are_one_part(cat)
    parts = parts_from_pages(cat)
    assert [p["id"] for p in parts] == ["page-01", "page-02", "page-03"]
    assert [p["page"] for p in parts] == [1, 2, 3]


def test_views_of_one_part_are_not_a_page_catalog() -> None:
    cat = build_page_catalog([PLAN, SECTION])
    assert parts_from_pages(cat, [(1150.0, 550.0), (1150.0, 550.0)]) == []


def test_combine_keeps_every_pages_solid() -> None:
    """Each page is extracted alone (so dimensions do not mash), then the solids
    sit side by side. Dropping all but the largest was the old one-part rule."""
    plate = lambda w, h, t: {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t, "op": "add"}],
        "features": [],
        "dimensions": [],
    }
    out = combine_page_irs([(1, plate(80, 80, 3.2)), (2, plate(50, 50, 2.3)), (3, plate(70, 66, 3.2))])
    profiles = [o["profile"] for o in out["ops"]]
    assert len(profiles) == 3
    assert len({p for p in profiles}) == 3
    assert out["metadata"]["keep_all_bodies"] is True
    assert [p["id"] for p in out["parts"]] == ["page-01", "page-02", "page-03"]
    xs = sorted(float(e["corner"][0]) for e in out["entities"])
    assert xs[0] == 0.0
    assert xs[1] > xs[0]
    assert xs[2] > xs[1]
    parsed = parse_sketch_ir(out)
    assert parsed.ir is not None
    assert len(parsed.ir.ops) == 3


def test_a_hole_on_the_second_page_moves_with_it() -> None:
    plate = lambda w, h, t: {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t, "op": "add"}],
        "features": [],
        "dimensions": [],
    }
    second = plate(50, 50, 2.3)
    second["features"] = [{"kind": "hole", "id": "h1", "center": [10.0, 10.0], "diameter": 5.0}]
    out = combine_page_irs([(1, plate(80, 80, 3.2)), (2, second)])
    hole = next(f for f in out["features"] if f["id"] == "p2_h1")
    assert hole["center"][0] > 80.0


def test_holes_on_every_page_are_cut_after_the_solids_are_joined() -> None:
    """Holes used to be drilled into the FIRST plate, then the other pages unioned
    on. A hole that belongs to page 2 never touched page 2 (Metalman 切板 13φ sat
    in the IR and vanished from the STEP). Cut in world XY after the join."""
    from factory_kernel.emit_cadquery import emit_cadquery
    from factory_kernel.emit_openscad import emit_openscad

    def plate(w: float, h: float, t: float, holes: list[tuple[str, float, float, float]]) -> dict:
        return {
            "units": "mm",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": t, "op": "add"}],
            "features": [
                {"kind": "hole", "id": hid, "center": [x, y], "diameter": d}
                for hid, x, y, d in holes
            ],
            "dimensions": [],
        }

    out = combine_page_irs([
        (1, plate(80, 80, 2.3, [("h1", 20.0, 20.0, 13.0)])),
        (2, plate(50, 50, 8.0, [("h1", 10.0, 10.0, 5.0)])),
    ])
    ids = [f["id"] for f in out["features"]]
    assert "p1_h1" in ids and "p2_h1" in ids
    parsed = parse_sketch_ir(out)
    assert parsed.ir is not None
    cq = emit_cadquery(parsed.ir)
    build = cq[cq.index("def build"):]
    assert "hcx_p1_h1" in cq and "hcx_p2_h1" in cq
    assert build.index("part = part.union(") < build.index("hcx_p2_h1")
    # Relative to the first plate's centre: that is the path that drilled page-2's
    # hole into page 1, then unioned page 2 on top of a solid that never had it.
    assert "center(hcx_p2_h1 - (" not in cq
    scad = emit_openscad(parsed.ir)
    assert "hcx_p1_h1" in scad and "hcx_p2_h1" in scad
    # Page 2 is thicker than page 1; a cylinder only as tall as the first extrude
    # stops inside the second body and the hole disappears in the preview.
    assert "max(" in scad


def test_two_bent_pages_keep_their_extrudes_not_two_sheet_bends() -> None:
    """The emitter refuses two sheet_bends on one IR. Each page already has the
    formed L as an extrude — joining those is three solids, not a typed failure."""
    from factory_kernel.emit_cadquery import emit_cadquery
    from factory_kernel.emit_openscad import emit_openscad

    def bent(leg_a: float, leg_b: float, t: float, length: float) -> dict:
        return {
            "units": "mm",
            "entities": [{
                "kind": "polygon",
                "id": "l_profile",
                "points": [
                    [0, 0], [leg_a, 0], [leg_a, t], [t, t], [t, leg_b], [0, leg_b],
                ],
            }],
            "ops": [
                {"kind": "extrude", "profile": "l_profile", "height": length, "op": "add"},
                {
                    "kind": "sheet_bend",
                    "profile": "l_profile",
                    "angle_deg": 90.0,
                    "radius": 1.0,
                    "thickness": t,
                    "length": length,
                    "leg_a": leg_a,
                    "leg_b": leg_b,
                },
            ],
            "features": [],
            "dimensions": [],
        }

    out = combine_page_irs([(1, bent(50.3, 50.0, 2.3, 40.0)), (2, bent(70.0, 66.0, 3.2, 64.0))])
    kinds = [o["kind"] for o in out["ops"]]
    assert kinds == ["extrude", "extrude"]
    parsed = parse_sketch_ir(out)
    assert parsed.ir is not None
    cq = emit_cadquery(parsed.ir)
    assert ".union(" in cq
    assert "union() {" in emit_openscad(parsed.ir)


def test_a_collapsed_polygon_does_not_keep_a_zero_length_edge() -> None:
    """CadQuery polyline raises StdFail_NotDone on a duplicate vertex."""
    from factory_kernel.emit_cadquery import emit_cadquery

    ir = {
        "units": "mm",
        "entities": [{
            "kind": "polygon",
            "id": "l_profile",
            "points": [[0, 0], [5, 0], [5, 3.2], [2.5, 3.2], [2.5, 3.2], [0, 3.2]],
        }],
        "ops": [{"kind": "extrude", "profile": "l_profile", "height": 10, "op": "add"}],
        "features": [],
        "dimensions": [],
    }
    out = combine_page_irs([(1, ir)])
    pts = out["entities"][0]["points"]
    assert pts.count([2.5, 3.2]) == 1
    parsed = parse_sketch_ir(out)
    assert parsed.ir is not None
    src = emit_cadquery(parsed.ir)
    assert "polyline" in src


def test_a_hole_diameter_never_makes_two_pages_disagree() -> None:
    """Only the page's LARGEST dimension is its part's overall; comparing whole sets
    would call two views different because one also dimensions a hole."""
    cat = build_page_catalog([
        "図番 B 部品名称 板 500 480 t2.0",
        "図番 B 部品名称 板 500 480 101.6 370 t2.0",
    ])
    assert pages_are_one_part(cat)
