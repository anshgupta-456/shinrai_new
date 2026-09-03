"""`source` survives the IR boundary on every geometric dimension, and refuses to lie.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Load-bearing and non-obvious: LinearDimension/DiameterDimension/RadiusDimension carry no
`extra="allow"`, so before this field was declared, pydantic dropped `source` (and
`confidence`, `bbox`, `linked_ocr`) SILENTLY on parse — no error, no warning, and every
evidence field the vision prompt asks for vanished at the door. That is how a resolver
ends up with nothing but an id string to rank on. The round trip is pinned so the field
cannot quietly go missing again, and the closed vocabulary is pinned because the
fail-open alternative (any string) would let a typo rank as nothing.
"""
from __future__ import annotations

import pytest

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import materialize_dimensions


def _ir_with(dim: dict) -> dict:
    return {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 10, "height": 10},
            {"kind": "circle", "id": "disk", "center": [0, 0], "diameter": 10},
        ],
        "dimensions": [dim],
    }


@pytest.mark.parametrize(
    "dim",
    [
        {"type": "linear", "id": "w", "value": 240.0, "target": "plate.w", "source": "extent_guess"},
        {"type": "diameter", "id": "d", "value": 80.0, "target": "disk", "source": "ocr_callout"},
        {"type": "radius", "id": "r", "value": 40.0, "target": "disk", "source": "cv"},
    ],
    ids=["linear", "diameter", "radius"],
)
def test_source_survives_parse_and_dump(dim: dict) -> None:
    parsed = parse_sketch_ir(_ir_with(dim))
    assert parsed.ir is not None, parsed.errors
    assert parsed.ir.dimensions[0].source == dim["source"]
    assert parsed.ir.model_dump()["dimensions"][0]["source"] == dim["source"]


def test_an_absent_source_is_none_not_an_error() -> None:
    """Older jobs and hand-built IRs carry no source; they must still parse."""
    parsed = parse_sketch_ir(
        _ir_with({"type": "linear", "id": "w", "value": 240.0, "target": "plate.w"})
    )
    assert parsed.ir is not None, parsed.errors
    assert parsed.ir.dimensions[0].source is None


def test_an_unknown_source_is_refused_not_ignored() -> None:
    parsed = parse_sketch_ir(
        _ir_with({"type": "linear", "id": "w", "value": 240.0, "target": "plate.w",
                  "source": "made_up"})
    )
    assert parsed.ir is None
    assert any("source" in e for e in parsed.errors)


def test_materialize_commits_the_winner_and_keeps_the_loser_stamped() -> None:
    """The losing candidate is retained WITH its provenance — evidence is never
    rewritten to agree with the outcome."""
    data = {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 991.0, "height": 911.0}
        ],
        "dimensions": [
            {"type": "linear", "id": "ocr_w", "value": 991.0, "target": "plate.w",
             "source": "extent_guess"},
            {"type": "linear", "id": "w", "value": 495.0, "target": "plate.w", "source": "vlm"},
        ],
    }
    out = materialize_dimensions(data)
    assert out["entities"][0]["width"] == 495.0
    by_id = {d["id"]: d for d in out["dimensions"]}
    assert by_id["ocr_w"]["value"] == 991.0
    assert by_id["ocr_w"]["source"] == "extent_guess"
    assert by_id["w"]["source"] == "vlm"
