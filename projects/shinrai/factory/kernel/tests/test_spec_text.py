"""Spec text generation from SketchIR."""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.spec_text import build_spec_text


def test_spec_text_includes_plate_and_extrude():
    ir = parse_sketch_ir(
        {
            "units": "mm",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 80, "height": 50}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": 10}],
        }
    ).ir
    spec = build_spec_text(ir)
    assert "80" in spec["ja"]
    assert "押し出し" in spec["ja"]
    assert "Extrude" in spec["en"]


def test_spec_text_includes_email_context():
    ir = parse_sketch_ir(
        {
            "units": "mm",
            "entities": [{"kind": "rect", "id": "r", "corner": [0, 0], "width": 10, "height": 10}],
        }
    ).ir
    spec = build_spec_text(ir, email_context="アルミ A5052、数量500")
    assert "アルミ" in spec["ja"]
    assert "Email instructions" in spec["en"]
