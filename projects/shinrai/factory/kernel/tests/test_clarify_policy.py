"""Soft vs hard clarify policy — controls best-estimate generate vs stop."""
from __future__ import annotations

from factory_kernel.clarify_policy import is_blocking, is_soft, split_codes


def test_soft_codes_are_advisory():
    for code in [
        "hole_position",
        "hole_type",
        "corner_radius",
        "chamfer_note",
        "material_thickness",
        "thickness_ambiguity",
        "radius_diameter",
        "quantity",
        "tap_feature",
        "finish_note",
        "tolerance_note",
        "feature_detail",
    ]:
        assert is_soft(code), code


def test_hard_codes_block():
    for code in [
        "complex_drawing",
        "complex_geometry",
        "bend_geometry",
        "feature_type",
        "geometry_ambiguity",
        "no_outline",
        "units",
        "degraded_disk",
        "feature_count_underfit",
        "topology_mismatch",
        "qa_hole_count",
        "hole_count",
    ]:
        assert not is_soft(code), code


def test_is_blocking_semantics():
    assert is_blocking([]) is False
    assert is_blocking(["hole_position", "corner_radius"]) is False
    assert is_blocking(["hole_position", "complex_drawing"]) is True
    assert is_blocking(["complex_drawing"]) is True


def test_split_codes():
    hard, soft = split_codes(["hole_position", "complex_drawing", "material", ""])
    assert hard == ["complex_drawing"]
    assert soft == ["hole_position", "material"]


def test_unknown_code_is_blocking_fail_closed():
    assert is_soft("some_new_unrecognised_code") is False
    assert is_blocking(["some_new_unrecognised_code"]) is True
