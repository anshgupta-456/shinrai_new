"""§6.1.2 — attention flags regions. Fits decide. Nothing is deleted on a model's say-so."""
from __future__ import annotations

from drawing_pipeline.geometry.learned import apply_attention, look


def test_missing_hint_is_remeasured_and_yield_is_recorded():
    found = ({"id": "ink_hole_new", "radius_px": 8.0},)

    def measure_crop(_hint):
        return found

    out = apply_attention(
        hints=({"reason": "missing", "bbox": (10.0, 10.0, 40.0, 40.0)},),
        existing=(),
        measure_crop=measure_crop,
    )
    assert out["new"] == found
    assert out["attention_yield"] == 1.0
    assert out["existing"] == ()


def test_spurious_flag_does_not_delete_the_feature():
    existing = ({"id": "h1", "radius_px": 10.0},)
    out = apply_attention(
        hints=({"reason": "spurious", "id": "h1", "bbox": (0.0, 0.0, 20.0, 20.0)},),
        existing=existing,
        measure_crop=lambda _hint: ({"id": "h1", "radius_px": 10.1},),
    )
    assert out["existing"] == existing
    assert len(out["existing"]) == 1
    assert out["existing"][0]["id"] == "h1"
    assert out["remeasured"][0]["radius_px"] == 10.1


def test_empty_hints_yield_zero():
    out = apply_attention(hints=(), existing=({"id": "h1"},))
    assert out["new"] == ()
    assert out["attention_yield"] == 0.0
    assert out["existing"][0]["id"] == "h1"


def test_look_parses_missing_and_spurious_and_strips_measurements():
    def post(_url, _payload):
        return {
            "missing": (
                {"bbox": [1.0, 2.0, 3.0, 4.0], "diameter_mm": 12.0, "radius": 99.0},
            ),
            "spurious": ({"id": "h1", "bbox": [0.0, 0.0, 8.0, 8.0], "center": [4.0, 4.0]},),
        }

    out = look(overlay=({"id": "h1"},), post=post)
    assert out[0]["reason"] == "missing"
    assert out[0]["bbox"] == (1.0, 2.0, 3.0, 4.0)
    assert "diameter_mm" not in out[0]
    assert "radius" not in out[0]
    assert out[1]["reason"] == "spurious"
    assert out[1]["id"] == "h1"
    assert "center" not in out[1]


def test_look_openai_wrapper_and_a_dead_url_are_empty_or_hints():
    def openai(_url, _payload):
        return {
            "choices": [
                {
                    "message": {
                        "content": '{"missing": [{"bbox": [10, 10, 20, 20]}], "spurious": []}'
                    }
                }
            ]
        }

    wrapped = look(post=openai)
    assert wrapped == ({"reason": "missing", "bbox": (10, 10, 20, 20)},)

    def boom(_url, _payload):
        raise TimeoutError("down")

    assert look(post=boom) == ()
