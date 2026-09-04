"""The side view's drawn depth is the part's thickness — bound, used, and kept."""
from __future__ import annotations

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.dimension_binding import AxisBinding, ExtentBinding, PositionedLinear, Span, bind_plate_extent
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.ir_from_constraints import ir_from_constraints
from factory_kernel.resolve import materialize_dimensions, resolve

OUTLINE = (0.20, 0.20, 0.45, 0.70)          # the front view: 0.25 x 0.50 of the page
SIDE = (0.55, 0.20, 0.65, 0.70)             # the side view: shares the rows, 0.10 wide


def _lin(value, x0, y0, x1, y1, rid):
    return PositionedLinear(value=value, bbox=(x0, y0, x1, y1), region_id=rid)


def test_a_span_across_the_side_view_is_the_depth():
    spans = [
        Span("x", (0.20, 0.76), (0.45, 0.76), 300.0),   # the width, under the front view
        Span("x", (0.55, 0.76), (0.65, 0.76), 120.0),   # across the side view
    ]
    linears = [
        _lin(495.0, 0.31, 0.72, 0.34, 0.75, "w"),
        _lin(198.0, 0.59, 0.72, 0.61, 0.75, "d"),
    ]
    b = bind_plate_extent(OUTLINE, linears, spans=spans, outline_px=(300.0, 600.0), side_extent=SIDE, side_px=(120.0, 600.0))
    assert b.width is not None and b.width.value == 495.0
    assert b.depth is not None and b.depth.value == 198.0 and b.depth.source == "ink_span"
    assert "side_view_height_agrees" in b.notes


def test_the_depth_is_measured_when_no_span_crosses_the_side_view():
    spans = [Span("x", (0.20, 0.76), (0.45, 0.76), 300.0)]
    linears = [_lin(495.0, 0.31, 0.72, 0.34, 0.75, "w")]
    b = bind_plate_extent(OUTLINE, linears, spans=spans, outline_px=(300.0, 600.0), side_extent=SIDE, side_px=(120.0, 600.0))
    assert b.depth is not None and b.depth.source == "cv" and b.depth.side == "measured"
    assert abs(b.depth.value - 120.0 / (300.0 / 495.0)) < 0.5
    assert "depth_measured_from_scale" in b.notes


def test_a_side_view_of_the_wrong_height_is_noted():
    b = bind_plate_extent(OUTLINE, [], side_extent=(0.55, 0.20, 0.65, 0.50), side_px=(120.0, 360.0))
    assert "side_view_height_disagrees" in b.notes and b.depth is None


def _binding(depth):
    return ExtentBinding(
        outline=OUTLINE,
        width=AxisBinding(1150.0, (0, 0, 0, 0), "w", "span", source="ink_span"),
        height=AxisBinding(600.0, (0, 0, 0, 0), "h", "span", source="ink_span"),
        candidates=2,
        depth=depth,
    )


def test_the_drawn_depth_is_the_thickness_and_a_gauge_that_disagrees_is_flagged():
    """normaldrawing_1: a 1150 x 600 x 191 block the pipeline read as a t=32 plate."""
    ocr = "BLOCK 1150 mm 600 mm t=32"
    graph = build_constraint_graph(ocr, part_family="plate")
    depth = AxisBinding(191.0, (0, 0, 0, 0), "d", "span", source="ink_span")
    ir, _ = ir_from_constraints(graph, ocr, positioned=_binding(depth))
    assert ir is not None
    assert ir["ops"][0]["height"] == 191.0
    assert ir["metadata"]["thickness_source"] == "ink_span"
    assert ir["metadata"]["thickness_conflict"] == [32.0, 191.0]
    assert any(c["code"] == "material_thickness_conflict" for c in ir["clarify"])
    d_t = next(d for d in ir["dimensions"] if d["id"] == "d_t")
    assert d_t["value"] == 191.0 and d_t["source"] == "ink_span" and d_t["target"] == "thickness"
    parsed = parse_sketch_ir(ir)
    assert parsed.ir is not None
    # and the resolver KEEPS it: the unstamped t=32 gauge reading used to win here
    assert resolve(parsed.ir).extrude_height == 191.0


def test_no_conflict_when_the_gauge_and_the_side_view_agree():
    ocr = "PLATE 495 mm 660 mm t6"
    graph = build_constraint_graph(ocr, part_family="plate")
    depth = AxisBinding(6.1, (0, 0, 0, 0), "d", "span", source="ink_span")
    ir, _ = ir_from_constraints(graph, ocr, positioned=_binding(depth))
    assert ir["ops"][0]["height"] == 6.1 and "thickness_conflict" not in ir["metadata"]
    assert not any(c["code"] == "material_thickness_conflict" for c in ir["clarify"])


def test_no_depth_leaves_the_thickness_path_as_it_was():
    ocr = "PLATE 495 mm 660 mm t6"
    graph = build_constraint_graph(ocr, part_family="plate")
    ir, _ = ir_from_constraints(graph, ocr, positioned=_binding(None))
    assert ir["ops"][0]["height"] == 6.0 and ir["metadata"]["thickness_source"] == "sheet_gauge"
    assert not any(d["id"] == "d_t" for d in ir["dimensions"])


def test_the_resolver_keeps_a_stamped_depth_over_a_gauge_and_leaves_cuts_alone():
    ir = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [
            {"id": "plate", "kind": "rect", "corner": [0, 0], "width": 100, "height": 80},
            {"id": "pocket", "kind": "rect", "corner": [10, 10], "width": 20, "height": 20},
        ],
        "dimensions": [
            {"type": "linear", "id": "t", "value": 32, "target": "thickness"},                       # unstamped gauge
            {"type": "linear", "id": "d_t", "value": 191, "target": "thickness", "source": "ink_span"},
        ],
        "features": [],
        "ops": [
            {"kind": "extrude", "profile": "plate", "height": 5, "op": "add"},
            {"kind": "extrude", "profile": "pocket", "height": 3, "op": "cut"},
        ],
    }).ir
    assert ir is not None
    # The thickness rule lives on the STORED-IR path (materialize_dimensions: Review,
    # operator PATCH); resolve() trusts the op height Pipeline A already wrote.
    out = materialize_dimensions(ir.model_dump())
    add = next(op for op in out["ops"] if op["kind"] == "extrude" and op.get("op", "add") == "add")
    cut = next(op for op in out["ops"] if op["kind"] == "extrude" and op.get("op") == "cut")
    assert add["height"] == 191.0, "the stamped depth beat the unstamped gauge"
    assert cut["height"] == 3.0 and cut["op"] == "cut", "a cut keeps its own depth and stays a cut"
    assert resolve(ir).extrude_height == 5.0, "resolve() itself trusts the op as written"
