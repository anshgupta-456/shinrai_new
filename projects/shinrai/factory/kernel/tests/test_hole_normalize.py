"""Tests for plate-local hole normalization."""
from factory_kernel.hole_normalize import (
    hole_inside_disk,
    hole_inside_plate,
    holes_off_plate_count,
    normalize_holes_in_plate,
    redistribute_linear_holes,
)


def test_redistribute_six_holes_on_midline():
    rect = {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 125, "height": 40}
    holes = [
        {"kind": "hole", "id": f"h{i}", "center": [30.0, 180.0], "diameter": 7.0}
        for i in range(1, 7)
    ]
    fixed = redistribute_linear_holes(holes, rect)
    assert len(fixed) == 6
    for h in fixed:
        assert hole_inside_plate(h, rect)
    ys = {h["center"][1] for h in fixed}
    assert ys == {20.0}


def test_normalize_repairs_off_plate_vision():
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 125, "height": 40}],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [16.5 + i * 20, 180.0], "diameter": 7.0}
            for i in range(6)
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
    }
    out, notes = normalize_holes_in_plate(ir)
    assert notes and notes[0]["code"] == "hole_position_adjusted"
    for h in out["features"]:
        assert hole_inside_plate(h, out["entities"][0])


def test_disk_center_holes_not_false_off_plate():
    disk = {"kind": "circle", "id": "outer", "center": [0.0, 0.0], "diameter": 100.0}
    holes = [
        {"kind": "hole", "id": "h1", "center": [0.0, 0.0], "diameter": 6.0},
        {"kind": "hole", "id": "h2", "center": [0.0, 0.0], "diameter": 2.0},
    ]
    for h in holes:
        assert hole_inside_disk(h, disk)
    ir = {
        "units": "mm",
        "entities": [disk, {"kind": "circle", "id": "inner", "center": [0, 0], "diameter": 62}],
        "features": holes,
        "ops": [{"kind": "extrude", "profile": "outer", "height": 0.5}],
    }
    assert holes_off_plate_count(ir) == 0


def test_disk_without_rect_no_longer_counts_all_holes_off():
    """Regression: circle-only IR used to return len(holes) when no rect existed."""
    ir = {
        "units": "mm",
        "entities": [{"kind": "circle", "id": "outer", "center": [0, 0], "diameter": 2}],
        "features": [{"kind": "hole", "id": "h1", "center": [0, 0], "diameter": 6}],
        "ops": [{"kind": "extrude", "profile": "outer", "height": 1}],
    }
    # Hole Ø6 cannot fit in disk Ø2 — still off. But not "always all holes".
    assert holes_off_plate_count(ir) == 1
    ir["entities"][0]["diameter"] = 100
    assert holes_off_plate_count(ir) == 0


def test_holes_on_a_second_plate_are_not_off_the_first():
    """Two pages extracted alone then sat side by side. Off-plate used only
    the first rect, so page-3 holes that sit on page 3 counted as off page 1.

    Measured 2026-09-13 on Metalman FAX 452-260702, job 795a718e: combined IR
    is p1 308×145 + p3 258×53.5 shifted by PAGE_GAP_MM, three Ø13 on p3, and
    the banner said ``3 hole(s) lie outside the plate outline``.
    """
    from factory_kernel.page_catalog import PAGE_GAP_MM

    p3_x0 = 308.0 + PAGE_GAP_MM
    ir = {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "p1_plate", "corner": [0, 0], "width": 308, "height": 145},
            {"kind": "rect", "id": "p3_plate", "corner": [p3_x0, 0], "width": 258, "height": 53.5},
        ],
        "features": [
            {"kind": "hole", "id": "p1_h1", "center": [30.8, 72.5], "diameter": 13.0},
            {"kind": "hole", "id": "p3_ha1", "center": [p3_x0 + 31.0, 26.75], "diameter": 5.0},
            {"kind": "hole", "id": "p3_ha2", "center": [p3_x0 + 95.5, 26.75], "diameter": 5.0},
            {"kind": "hole", "id": "p3_ha3", "center": [p3_x0 + 160.0, 26.75], "diameter": 5.0},
        ],
        "ops": [
            {"kind": "extrude", "profile": "p1_plate", "height": 3.2},
            {"kind": "extrude", "profile": "p3_plate", "height": 3.2},
        ],
    }
    assert holes_off_plate_count(ir) == 0
    ir["features"].append(
        {"kind": "hole", "id": "lost", "center": [p3_x0 + 800.0, 26.75], "diameter": 5.0}
    )
    assert holes_off_plate_count(ir) == 1


def _metalman_page1_placeholders():
    """Job 5bf52856 after the size-note cap fix: nine Ø13 on the 308×145
    midline, with the sheet's 74|80|80|74 chain and the 16/80 row bound as
    if they were nine hole coordinates."""
    return {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": 308.0, "height": 145.0},
        ],
        "features": [
            {
                "kind": "hole", "id": f"h{i}",
                "center": [30.8 * i, 72.5], "diameter": 13.0,
                "position_source": "midline_default",
            }
            for i in range(1, 10)
        ],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 308.0, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 145.0, "target": "plate.h"},
            {"type": "linear", "id": "d1", "value": 74.0, "target": "h1"},
            {"type": "linear", "id": "d2", "value": 80.0, "target": "h2"},
            {"type": "linear", "id": "d3", "value": 80.0, "target": "h3"},
            {"type": "linear", "id": "d4", "value": 74.0, "target": "h4"},
            {"type": "linear", "id": "d5", "value": 74.0, "target": "h5"},
            {"type": "linear", "id": "d6", "value": 80.0, "target": "h6"},
            {"type": "linear", "id": "d7", "value": 80.0, "target": "h7"},
            {"type": "linear", "id": "d8", "value": 74.0, "target": "h8"},
            {"type": "linear", "id": "d9", "value": 16.0, "target": "h9"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
    }


def test_a_pitch_chain_is_not_a_midline_row():
    """Metalman page 1 (FAX 452-260702). `74 | 80 | 80 | 74` sums to the 308
    width, so the holes sit at 74, 154, 234 — not nine even steps through
    the middle. 16 is the top inset and 80 the row pitch, so two rows at
    y = 49 and 129. Measured 2026-09-13, job 5bf52856: the operator saw a
    single centred row that matches none of the ink."""
    out, notes = normalize_holes_in_plate(_metalman_page1_placeholders())
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    centres = {(round(f["center"][0], 1), round(f["center"][1], 1)) for f in holes}
    assert centres == {
        (74.0, 49.0), (154.0, 49.0), (234.0, 49.0),
        (74.0, 129.0), (154.0, 129.0), (234.0, 129.0),
    }
    assert all(f.get("position_source") != "midline_default" for f in holes)
    assert any(n.get("code") == "hole_position" for n in notes)


def test_a_stated_length_plus_end_pitches_lays_the_row():
    """Metalman page 3: ℓ=2582, 31 from each end, 420 pitch — seven holes.
    The VLM dropped a digit (258×53.5) and placed three even placeholders.
    The chain 31 + 6×420 + 31 = 2582 is the bar the sheet wrote."""
    ir = {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": 258.0, "height": 53.5},
        ],
        "features": [
            {
                "kind": "hole", "id": f"ha{i}",
                "center": [64.5 * i, 26.75], "diameter": 5.0,
                "position_source": "midline_default",
            }
            for i in range(1, 4)
        ],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 258.0, "target": "plate.w"},
            {"type": "linear", "id": "d1", "value": 31.0, "target": "ha1"},
            {"type": "linear", "id": "d2", "value": 420.0, "target": "ha2"},
            {"type": "linear", "id": "d3", "value": 31.0, "target": "ha3"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
    }
    out, _ = normalize_holes_in_plate(ir, ocr_text="t3.2 L曲げ 5φ穴 ℓ=2582")
    plate = next(e for e in out["entities"] if e.get("id") == "plate")
    assert plate["width"] == 2582.0
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    xs = sorted(round(f["center"][0], 1) for f in holes)
    assert xs == [31.0, 451.0, 871.0, 1291.0, 1711.0, 2131.0, 2551.0]
    assert all(round(f["center"][1], 2) == 26.75 for f in holes)


def test_prefixed_combined_pages_still_lay_out():
    """Multi-page extract prefixes ids (`p1_h1`) then returns WITHOUT the
    Dimension Assignment stage — fill has already set `hole_position`, so
    `parse_sketch_ir` is not ok and the child takes the degraded head.
    Measured 2026-09-13, job 60627faa: nine midline Ø13 on p1 and three on
    p3, `hole_pitch_layout` absent. The combined IR still has the chain.
    """
    ir = {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "p1_plate", "corner": [0.0, 0.0], "width": 308.0, "height": 145.0},
            {"kind": "rect", "id": "p3_plate", "corner": [476.2, 0.0], "width": 258.0, "height": 53.5},
        ],
        "features": (
            [
                {
                    "kind": "hole", "id": f"p1_h{i}",
                    "center": [30.8 * i, 72.5], "diameter": 13.0,
                    "position_source": "midline_default",
                }
                for i in range(1, 10)
            ]
            + [
                {
                    "kind": "hole", "id": f"p3_ha{i}",
                    "center": [476.2 + 64.5 * i, 26.75], "diameter": 5.0,
                    "position_source": "midline_default",
                }
                for i in range(1, 4)
            ]
        ),
        "dimensions": [
            {"type": "linear", "id": "p1_d1", "value": 74.0, "target": "p1_h1"},
            {"type": "linear", "id": "p1_d2", "value": 80.0, "target": "p1_h2"},
            {"type": "linear", "id": "p1_d3", "value": 80.0, "target": "p1_h3"},
            {"type": "linear", "id": "p1_d4", "value": 74.0, "target": "p1_h4"},
            {"type": "linear", "id": "p1_d5", "value": 74.0, "target": "p1_h5"},
            {"type": "linear", "id": "p1_d6", "value": 80.0, "target": "p1_h6"},
            {"type": "linear", "id": "p1_d7", "value": 80.0, "target": "p1_h7"},
            {"type": "linear", "id": "p1_d8", "value": 74.0, "target": "p1_h8"},
            {"type": "linear", "id": "p1_d9", "value": 16.0, "target": "p1_h9"},
            {"type": "linear", "id": "p3_d1", "value": 31.0, "target": "p3_ha1"},
            {"type": "linear", "id": "p3_d2", "value": 420.0, "target": "p3_ha2"},
            {"type": "linear", "id": "p3_d3", "value": 31.0, "target": "p3_ha3"},
        ],
        "ops": [
            {"kind": "extrude", "profile": "p1_plate", "height": 3.2},
            {"kind": "extrude", "profile": "p3_plate", "height": 3.2},
        ],
    }
    out, notes = normalize_holes_in_plate(ir, ocr_text="t3.2 L曲げ 5φ穴 ℓ=2582")
    p1 = {
        (round(f["center"][0], 1), round(f["center"][1], 1))
        for f in out["features"]
        if str(f.get("id") or "").startswith("p1_")
    }
    assert p1 == {
        (74.0, 49.0), (154.0, 49.0), (234.0, 49.0),
        (74.0, 129.0), (154.0, 129.0), (234.0, 129.0),
    }
    p3_plate = next(e for e in out["entities"] if e.get("id") == "p3_plate")
    assert p3_plate["width"] == 2582.0
    p3_xs = sorted(
        round(f["center"][0] - 476.2, 1)
        for f in out["features"]
        if str(f.get("id") or "").startswith("p3_")
    )
    assert p3_xs == [31.0, 451.0, 871.0, 1291.0, 1711.0, 2131.0, 2551.0]
    assert any(n.get("code") == "hole_position" for n in notes)


def test_a_located_hole_is_not_moved_onto_the_chain():
    """Ink or a read centre outranks a pitch-chain lay-out."""
    ir = _metalman_page1_placeholders()
    ir["features"][0]["position_source"] = "read"
    ir["features"][0]["center"] = [40.0, 40.0]
    out, _ = normalize_holes_in_plate(ir)
    kept = next(f for f in out["features"] if f["id"] == "h1")
    assert kept["center"] == [40.0, 40.0]
    assert kept["position_source"] == "read"
