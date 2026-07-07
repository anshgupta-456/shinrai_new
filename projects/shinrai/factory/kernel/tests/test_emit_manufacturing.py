"""CadQuery + DXF emitter tests."""
from __future__ import annotations

import ast

from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_dxf import emit_dxf
from factory_kernel.ir import parse_sketch_ir


def _plate_ir() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "h1", "center": [50, 25], "diameter": 8}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
    }


def test_emit_cadquery_parses():
    parsed = parse_sketch_ir(_plate_ir())
    assert parsed.ok
    src = emit_cadquery(parsed.ir)
    assert "import cadquery as cq" in src
    assert "def build()" in src
    ast.parse(src)


def test_emit_dxf_contains_entities():
    parsed = parse_sketch_ir(_plate_ir())
    dxf = emit_dxf(parsed.ir)
    assert "SECTION" in dxf
    assert "LWPOLYLINE" in dxf
    assert "CIRCLE" in dxf
    assert dxf.strip().endswith("EOF")
