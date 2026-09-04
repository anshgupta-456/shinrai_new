"""The callout re-read reaches Pipeline A's parse — with a reader that is a fake.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

Image = pytest.importorskip("PIL.Image")

import callout_reread as cr  # noqa: E402
from engineering_parser import parse_drawing_pages  # noqa: E402

_OCR = "PLATE 120 x 80 t=6 Ø?"


def _page(tmp_path: Path) -> Path:
    out = tmp_path / "page-1.png"
    Image.new("RGB", (600, 400), "white").save(out)
    return out


def test_an_unparsed_callout_is_reread_and_lands_with_its_bbox(tmp_path):
    page = _page(tmp_path)
    regions = [
        {"id": "r-wxh", "page": 1, "bbox": [100, 20, 200, 40], "text": "120 x 80"},
        {"id": "r-phi", "page": 1, "bbox": [300, 200, 340, 220], "text": "Ø?"},  # unparsed
    ]
    parse = parse_drawing_pages([page], _OCR, regions=regions)
    before = len(parse.dimensions)
    seen: list[str] = []

    def fake_reader(crop):
        seen.append(crop.region_id)
        return "φ8"

    notes = cr.apply_callout_reread(
        parse, page=page, regions=regions, ocr_text=_OCR, units_per_px=1.0, reader=fake_reader,
    )
    assert seen == ["r-phi"], "only the callout the whole-sheet read could not parse is re-read"
    assert any(n.startswith("reread_dims=") for n in notes)
    dia = [d for d in parse.dimensions if d.kind == "diameter" and d.value == 8.0]
    assert len(dia) == 1 and dia[0].page == 1 and dia[0].bbox is not None
    assert len(parse.dimensions) == before + 1


def test_points_regions_are_scaled_to_pixels_for_the_crop():
    scaled = cr.regions_in_pixels([{"bbox": [72, 36, 144, 72]}], units_per_px=72.0 / 200.0)
    assert [round(v, 1) for v in scaled[0]["bbox"]] == [200.0, 100.0, 400.0, 200.0]


def test_no_ocr_url_is_a_note_not_a_change(tmp_path, monkeypatch):
    page = _page(tmp_path)
    regions = [{"id": "r", "page": 1, "bbox": [10, 10, 40, 20], "text": "Ø?"}]
    parse = parse_drawing_pages([page], _OCR, regions=regions)
    dims_before = list(parse.dimensions)
    monkeypatch.setattr(cr, "DIRECT_OCR_URL", "")
    notes = cr.apply_callout_reread(parse, page=page, regions=regions, ocr_text=_OCR)
    assert notes == ["reread_no_ocr_url"]
    assert parse.dimensions == dims_before


@pytest.mark.parametrize("raw, on", [(None, False), ("0", False), ("1", True)])
def test_the_flag_defaults_off(monkeypatch, raw, on):
    if raw is None:
        monkeypatch.delenv("FACTORY_CALLOUT_REREAD", raising=False)
    else:
        monkeypatch.setenv("FACTORY_CALLOUT_REREAD", raw)
    assert cr.callout_reread_enabled() is on
