"""§7A.4 — an unknown enum/literal does not null the IR."""
from __future__ import annotations

from drawing_pipeline.ir.engineering_ir import parse_document
from drawing_pipeline.runtime.isolate import sanitize_ir


def test_an_unknown_literal_does_not_null_the_ir() -> None:
    raw = {
        "features": [
            {
                "id": "f1",
                "feature_type": "this_literal_does_not_exist_in_any_schema",
                "status": "brand_new_status",
            }
        ]
    }
    ir = parse_document(raw)
    assert ir is not None
    assert ir.get("features")
    feature = ir["features"][0]
    assert feature["status"] == "unknown"
    assert feature["raw_status"] == "brand_new_status"
    assert feature["feature_type"] == "this_literal_does_not_exist_in_any_schema"
    assert feature["status_unknown"] is True
    assert ir.get("dimensions") == []
    assert ir.get("relationships") == []
    assert ir.get("constraints") == []


def test_no_nan_or_infinity_enters_the_ir() -> None:
    raw = {"features": [{"id": "h1", "feature_type": "hole", "radius": float("inf")}]}
    ir = sanitize_ir(parse_document(raw))
    assert ir is not None
    dumped = str(ir)
    assert "nan" not in dumped.lower()
    assert "inf" not in dumped.lower()
    assert ir["features"][0].get("radius") is None
