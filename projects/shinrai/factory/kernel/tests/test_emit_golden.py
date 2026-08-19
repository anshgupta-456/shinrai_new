"""Golden tests — SketchIR → OpenSCAD emitter."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.ir import parse_sketch_ir

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "name",
    sorted(p.name for p in FIXTURES.glob("*.json")),
)
def test_emit_golden(name: str) -> None:
    # encoding is EXPLICIT: the emitter writes UTF-8 (the header carries an em-dash,
    # and JA part names reach these files), while `read_text()` would decode with the
    # platform's ANSI codepage — cp1252 on Windows. That mismatch mangles every golden
    # into a false failure off a UTF-8 locale, so the bug hides on Linux CI.
    ir_data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    result = parse_sketch_ir(ir_data)
    assert result.ok, result.errors
    scad = emit_openscad(result.ir)
    golden = (FIXTURES / name.replace(".json", ".scad")).read_text(encoding="utf-8")
    assert scad == golden


def test_parse_rejects_duplicate_entity_ids() -> None:
    data = {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "e1", "corner": [0, 0], "width": 10, "height": 10},
            {"kind": "rect", "id": "e1", "corner": [0, 0], "width": 5, "height": 5},
        ],
    }
    result = parse_sketch_ir(data)
    assert not result.ok


def test_clarify_when_no_entities() -> None:
    result = parse_sketch_ir({"units": "mm", "entities": []})
    assert not result.ok
    assert any(c.code == "no_entities" for c in result.clarify)


def test_extrude_missing_profile_fails_validation() -> None:
    data = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "e1", "corner": [0, 0], "width": 10, "height": 10}],
        "ops": [{"kind": "extrude", "profile": "missing", "height": 5}],
    }
    result = parse_sketch_ir(data)
    assert not result.ok
