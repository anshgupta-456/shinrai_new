"""CADIMPROVEMENTPLAN20260828 §3.6 — the schema may not drift from the model again.

``docs/sketchir-v1.schema.json`` was hand-written and had fallen behind ``ir.py``: no
radius dimension, no open ``dimension`` carrier, no ``SemanticFeature``, no
relationships, no manufacturing block. It read as documentation rot, but the schema is
the contract the VISION PROMPTS teach, so a narrow schema asks the model for less than
the kernel can carry — a counterbore on the sheet, a word the model was told did not
exist, a reading lost before any fail-closed check could see it.

The document is now derived, and this is the gate that keeps it derived. It fails when
someone edits ``ir.py`` without regenerating, and it fails when someone hand-edits the
JSON — both are the same defect wearing different clothes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

KERNEL = Path(__file__).resolve().parents[1]
if str(KERNEL) not in sys.path:
    sys.path.insert(0, str(KERNEL))

from factory_kernel import schema_export
from factory_kernel.ir import SketchIR


def test_the_checked_in_schema_matches_ir_py() -> None:
    """Regenerate with: python -m factory_kernel.schema_export"""
    on_disk = schema_export.SCHEMA_PATH.read_text(encoding="utf-8")
    assert on_disk == schema_export.render(), (
        "docs/sketchir.schema.json is out of date with ir.py — regenerate it with "
        "`python -m factory_kernel.schema_export` and read the diff. Never hand-edit "
        "the JSON: that is the drift this gate exists to close."
    )


def test_the_generated_schema_is_valid_json_with_the_expected_identity() -> None:
    doc = json.loads(schema_export.SCHEMA_PATH.read_text(encoding="utf-8"))
    assert doc["$id"] == schema_export.SCHEMA_ID
    assert doc["x-generated-from"] == "factory_kernel.ir.SketchIR"
    assert "x-do-not-edit" in doc


def test_every_top_level_field_of_the_model_is_described() -> None:
    """The failure mode was omission, so the assertion is about coverage."""
    doc = json.loads(schema_export.SCHEMA_PATH.read_text(encoding="utf-8"))
    assert set(doc["properties"]) == set(SketchIR.model_fields)


def test_the_fields_the_old_schema_omitted_are_present() -> None:
    """Named individually, because these are the ones the prompt was not taught."""
    doc = json.loads(schema_export.SCHEMA_PATH.read_text(encoding="utf-8"))
    for field in ("relationships", "manufacturing", "views", "annotations"):
        assert field in doc["properties"], field
    defs = doc["$defs"]
    for model in (
        "RadiusDimension",
        "SemanticDimension",
        "SemanticFeature",
        "Relationship",
        "Manufacturing",
        "SourceView",
    ):
        assert model in defs, f"{model} exists in ir.py but not in the published contract"


def test_write_round_trips(tmp_path: Path) -> None:
    target = schema_export.write(tmp_path / "nested" / "sketchir.schema.json")
    assert target.read_text(encoding="utf-8") == schema_export.render()


def test_the_retired_hand_written_schema_is_gone() -> None:
    """Two documents describing one model is the drift, not the fix for it."""
    assert not (schema_export.SCHEMA_PATH.parent / "sketchir-v1.schema.json").exists()
