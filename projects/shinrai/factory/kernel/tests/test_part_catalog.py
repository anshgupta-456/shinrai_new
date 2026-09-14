from factory_kernel.ir import parse_sketch_ir
from factory_kernel.part_catalog import extract_part_catalog, select_part_text


def test_extracts_circled_part_sections_and_pages():
    text = (
        "<PAGE>\n材質 SPHC 3.2t\n### 3.1 Item ①: HOPPER\n幅 300 高さ 220\n"
        "<PAGE>\n### 3.2 Item ②: BRACKET\n幅 80 高さ 30"
    )
    parts = extract_part_catalog(text)
    assert [p["id"] for p in parts] == ["part-01", "part-02"]
    assert parts[0]["page"] == 2
    assert parts[1]["page"] == 3
    scoped = select_part_text(text, "part-02")
    assert scoped is not None
    assert "BRACKET" in scoped
    assert "HOPPER" not in scoped
    assert "SPHC 3.2t" in scoped


def test_pixelrag_item_headings_are_a_part_catalog():
    """PixelRAG writes `### Item 1: L-Bend Part`, not `1.` or `①`. That spelling
    produced no catalog, so both items' dimensions were read as one part
    (Metalman FAX 452-260702, 2026-09-13)."""
    text = (
        "### Item 1: L-Bend Part\nOverall Length: 50.3 mm\n"
        "### Item 2: Z-Bend Part\nOverall Height: 125 mm"
    )
    parts = extract_part_catalog(text)
    assert [p["id"] for p in parts] == ["part-01", "part-02"]
    assert "L-Bend" in parts[0]["label"]
    scoped = select_part_text(text, "part-01")
    assert scoped is not None
    assert "50.3" in scoped
    assert "125" not in scoped


def test_selected_part_must_exist_in_catalog():
    parsed = parse_sketch_ir(
        {
            "units": "mm",
            "entities": [{"kind": "rect", "id": "p", "width": 10, "height": 10}],
            "ops": [{"kind": "extrude", "profile": "p", "height": 1}],
            "parts": [{"id": "part-01", "label": "① plate", "page": 1}],
            "selected_part_id": "part-02",
        }
    )
    assert not parsed.ok
    assert any("selected_part_id" in error for error in parsed.errors)

