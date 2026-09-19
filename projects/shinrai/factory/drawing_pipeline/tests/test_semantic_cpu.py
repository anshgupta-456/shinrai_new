"""CPU INTERPRET plugin. No GPU. Empty GPU URL falls back here."""
from __future__ import annotations

import ast
import inspect

import pytest

from drawing_pipeline.semantic import PLUGINS, call
from drawing_pipeline.semantic.cpu import ask as cpu_ask
from drawing_pipeline.semantic.openai_compat import ask as http_ask
from drawing_pipeline.semantic.skills import bundle


def _page(ocr, holes=(), spatial=(), extra=None):
    return {
        "page_id": "page_001",
        "ocr": ocr,
        "holes": holes,
        "page_notes": (),
        "geometry": {},
        "scale": {},
        "spatial": spatial,
        "links": (),
        **(extra or {}),
    }


def _pkg(page):
    return {"pages": (page,)}


def test_cpu_sku_skill_stamps_sized_outline_roles():
    page = _page(
        (
            {"id": "ocr_w", "text": "306", "original_text": "306"},
            {"id": "ocr_h", "text": "50", "original_text": "50"},
            {"id": "ocr_t", "text": "SS16t", "original_text": "SS16t"},
        ),
        extra={
            "geometry": {
                "outlines": (
                    {
                        "id": "outline_1",
                        "width_mm": 306.0,
                        "height_mm": 50.0,
                        "thickness_mm": 16.0,
                    },
                )
            }
        },
    )
    features = cpu_ask(package_page=page, package=_pkg(page), skills={})
    dims = {item["role"]: item for item in features if item.get("feature_type") == "dimension" and item.get("role")}
    assert dims["width"]["linked_ocr"] == ("ocr_w",)
    assert dims["height"]["linked_ocr"] == ("ocr_h",)
    assert dims["thickness"]["linked_ocr"] == ("ocr_t",)
    assert dims["width"]["geometry_refs"] == ("outline_1",)


def test_cpu_is_a_named_plugin_row():
    assert "cpu" in call("semantic.plugins")
    assert PLUGINS["cpu"]["ask"].endswith("cpu:ask")
    assert PLUGINS["qwen"]["fallback"] == "cpu"
    assert "fallback" not in PLUGINS["cpu"]


def test_cpu_module_never_mentions_gpu():
    import drawing_pipeline.semantic.cpu as mod

    src = inspect.getsource(mod)
    tree = ast.parse(src)
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert "cuda" not in names
    assert "torch" not in names
    assert "openai_compat" not in names
    assert "gpu" not in src.lower()


def test_cpu_covers_every_bundled_skill():
    from drawing_pipeline.semantic.cpu import SKILLS

    assert tuple(SKILLS) == bundle()


def test_2_cpu_four_circles_and_callout_are_one_pattern():
    page = _page(
        ({"id": "ocr_001", "text": "4-φ12", "original_text": "4-φ12"},),
        holes=tuple({"id": f"h{i}"} for i in range(1, 5)),
        spatial=(
            {
                "type": "rectangular_arrangement",
                "members": ("h1", "h2", "h3", "h4"),
            },
        ),
    )
    features = cpu_ask(package_page=page)
    patterns = tuple(item for item in features if item["feature_type"] == "hole_pattern")
    holes = tuple(item for item in features if item["feature_type"] == "hole")
    assert len(patterns) == 1
    assert patterns[0]["count"] == 4
    assert patterns[0]["geometry_refs"] == ("h1", "h2", "h3", "h4")
    assert patterns[0]["linked_ocr"] == ("ocr_001",)
    assert holes == ()
    assert "bbox" not in patterns[0]
    assert "center" not in patterns[0]
    assert "diameter_mm" not in patterns[0]


def test_cpu_does_not_invent_missing_holes():
    page = _page(({"id": "ocr_001", "text": "4-φ12"},), holes=())
    features = cpu_ask(package_page=page)
    patterns = tuple(item for item in features if item["feature_type"] == "hole_pattern")
    assert patterns
    assert patterns[0]["geometry_refs"] == ()
    assert patterns[0]["linked_ocr"] == ("ocr_001",)
    assert patterns[0]["count"] == 4


def test_cpu_phi_without_a_count_cites_the_drawn_hole():
    page = _page(
        ({"id": "ocr_001", "text": "φ12", "original_text": "φ12"},),
        holes=({"id": "h1"},),
    )
    features = cpu_ask(package_page=page)
    holes = tuple(item for item in features if item["feature_type"] == "hole")
    assert holes
    assert holes[0]["geometry_refs"] == ("h1",)
    assert holes[0]["linked_ocr"] == ("ocr_001",)


def test_4_cpu_chamfer_keeps_japanese_and_cites_ocr():
    page = _page(
        ({"id": "ocr_m", "text": "面取り", "original_text": "面取り", "language": "ja"},),
        holes=({"id": "edge_1"},),
    )
    features = cpu_ask(package_page=page)
    chamfers = tuple(item for item in features if item["feature_type"] == "chamfer")
    assert chamfers
    assert chamfers[0]["linked_ocr"] == ("ocr_m",)
    assert page["ocr"][0]["original_text"] == "面取り"


def test_cpu_empty_page_is_an_empty_collection():
    assert cpu_ask(package_page=_page((), holes=())) == ()


def test_cpu_cites_the_measured_outline():
    page = _page(
        ({"id": "ocr_w", "text": "80 mm"},),
        extra={"geometry": {"outlines": ({"id": "outline_1", "bbox": (0.0, 0.0, 80.0, 50.0)},)}},
    )
    features = cpu_ask(package_page=page)
    outlines = tuple(item for item in features if item["feature_type"] == "outline")
    assert outlines
    assert outlines[0]["geometry_refs"] == ("outline_1",)
    assert "bbox" not in outlines[0]
    assert "width_mm" not in outlines[0]


def test_cpu_does_not_promote_near_pairs_as_features():
    page = _page(
        ({"id": "ocr_001", "text": "φ12"},),
        holes=({"id": "h1"}, {"id": "h2"}),
        spatial=(
            {"type": "near", "members": ("h1", "h2")},
            {"type": "inside", "members": ("h1", "outline")},
            {"type": "concentric", "members": ("h1", "h2")},
        ),
    )
    features = cpu_ask(package_page=page)
    types = tuple(item["feature_type"] for item in features)
    assert "near" not in types
    assert "inside" not in types
    assert "concentric" in types


def test_cpu_spatial_member_dicts_become_ids():
    page = _page(
        ({"id": "ocr_001", "text": "φ12"},),
        holes=({"id": "h1"}, {"id": "h2"}),
        spatial=(
            {
                "type": "concentric",
                "members": ({"id": "h1", "angle_deg": 0.0}, {"id": "h2", "angle_deg": 180.0}),
            },
        ),
    )
    features = cpu_ask(package_page=page)
    rel = tuple(item for item in features if item["feature_type"] == "concentric")
    assert rel
    assert rel[0]["geometry_refs"] == ("h1", "h2")


def test_empty_gpu_url_falls_back_to_cpu():
    page = _page(
        ({"id": "ocr_001", "text": "4-φ12"},),
        holes=tuple({"id": f"h{i}"} for i in range(1, 5)),
    )
    features = http_ask(url="", spec=PLUGINS["qwen"], package_page=page, page=page)
    patterns = tuple(item for item in features if item["feature_type"] == "hole_pattern")
    assert patterns
    assert patterns[0]["count"] == 4


def test_http_error_falls_back_to_cpu_and_is_recorded():
    page = _page(
        ({"id": "ocr_001", "text": "φ12"},),
        holes=({"id": "h1"},),
    )
    log = []

    def post(_endpoint, _body, _spec):
        raise RuntimeError("plane down")

    features = http_ask(
        url="http://example",
        spec=PLUGINS["qwen"],
        package_page=page,
        page=page,
        post=post,
        errors=log,
    )
    assert log
    assert "plane down" in log[0]
    holes = tuple(item for item in features if item["feature_type"] == "hole")
    assert holes
    assert holes[0]["geometry_refs"] == ("h1",)


def test_interpret_without_injected_ask_uses_cpu_when_gpu_url_is_empty():
    pkg = _pkg(
        _page(
            ({"id": "ocr_001", "text": "4-φ12", "original_text": "4-φ12"},),
            holes=tuple({"id": f"h{i}"} for i in range(1, 5)),
            spatial=({"type": "same_radius", "members": ("h1", "h2", "h3", "h4")},),
        )
    )
    features = call("semantic.interpret", pkg)
    assert features
    assert features[0]["feature_type"] == "hole_pattern"
    assert "bbox" not in features[0]


def test_14_cpu_struck_text_is_not_driving():
    pkg = _pkg(
        _page(
            (
                {"id": "ocr_old", "text": "70", "original_text": "70", "struck": True},
                {"id": "ocr_new", "text": "51", "original_text": "51", "handwritten": True},
            ),
            holes=({"id": "h1"},),
        )
    )
    features = call("semantic.interpret", pkg, plugin="cpu")
    by_type = {item["feature_type"]: item for item in features}
    assert by_type["dimension"]["driving"] is False
    assert by_type["correction"]["driving"] is not False


def test_15_cpu_parenthesised_value_is_reference():
    pkg = _pkg(
        _page(
            (
                {"id": "ocr_ref", "text": "(46)", "original_text": "(46)"},
                {"id": "ocr_drv", "text": "143", "original_text": "143"},
            ),
            holes=({"id": "h1"},),
        )
    )
    features = call("semantic.interpret", pkg, plugin="cpu")
    roles = {item["linked_ocr"]: item for item in features if item["feature_type"] == "dimension"}
    assert roles[("ocr_ref",)]["driving"] is False
    assert roles[("ocr_ref",)]["role"] == "reference"
    assert roles[("ocr_drv",)]["driving"] is not False
