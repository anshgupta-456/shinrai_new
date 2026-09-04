"""view_crops — each view on the sheet becomes one image at native resolution.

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

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
Image = pytest.importorskip("PIL.Image")

import view_crops as vc  # noqa: E402


def _two_view_sheet(path: Path) -> Path:
    """The segmenter's own fixture: a front view and, sharing its rows, a side view."""
    page = np.full((800, 1200), 255, dtype=np.uint8)
    cv2.rectangle(page, (100, 200), (500, 600), 0, 3)
    cv2.rectangle(page, (800, 250), (950, 550), 0, 3)
    cv2.imwrite(str(path), page)
    return path


def test_two_views_become_two_crops_primary_first(tmp_path):
    page = _two_view_sheet(tmp_path / "page-1.png")
    crops, notes = vc.build_view_crops([page], out_dir=tmp_path / "crops")
    assert [c.role for c in crops] == ["primary", "horizontal"], notes
    assert [c.page for c in crops] == [1, 1]
    assert "crops=2" in notes
    with Image.open(page) as im:
        pw, ph = im.size
    for c in crops:
        assert c.path.is_file() and c.path.parent == tmp_path / "crops"
        assert vc.is_view_crop(c.path)
        with Image.open(c.path) as im:
            w, h = im.size
        assert w < pw and h < ph, "a crop is a region of the page, not the page"
        label = vc.crop_label(c.path)
        assert label and "drawing page 1" in label and c.role in label
        assert "not a separate part" in label


def test_a_view_the_size_of_the_page_is_not_cropped(tmp_path):
    """Cropping a view that IS the page would show the model the same pixels twice."""
    page = np.full((800, 1200), 255, dtype=np.uint8)
    cv2.rectangle(page, (100, 80), (1100, 720), 0, 3)
    path = tmp_path / "page-1.png"
    cv2.imwrite(str(path), page)
    crops, notes = vc.build_view_crops([path], out_dir=tmp_path / "crops")
    assert crops == []
    assert any("no_gain" in n for n in notes), notes


def test_max_crops_caps_after_the_primary(tmp_path):
    page = _two_view_sheet(tmp_path / "page-1.png")
    crops, notes = vc.build_view_crops([page], out_dir=tmp_path / "crops", max_crops=1)
    assert [c.role for c in crops] == ["primary"]
    assert "max_crops_reached" in notes


def test_pages_are_numbered_in_the_crop_names(tmp_path):
    p1 = _two_view_sheet(tmp_path / "page-1.png")
    p2 = _two_view_sheet(tmp_path / "page-2.png")
    crops, _ = vc.build_view_crops([p1, p2], out_dir=tmp_path / "crops", max_crops=8)
    assert [c.page for c in crops] == [1, 1, 2, 2]
    assert ".viewcrop-p2-v1-primary.png" in crops[2].path.name
    labels = vc.image_labels([p1, p2, *[c.path for c in crops]])
    assert labels[:2] == ["Drawing page 1", "Drawing page 2"]
    assert "drawing page 2" in labels[4]


def test_an_unreadable_page_is_a_note_not_a_failure(tmp_path):
    bogus = tmp_path / "page-1.png"
    bogus.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    crops, notes = vc.build_view_crops([bogus], out_dir=tmp_path / "crops")
    assert crops == []
    assert notes and notes[-1] == "crops=0"


def test_default_output_dir_sits_beside_the_page(tmp_path):
    page = _two_view_sheet(tmp_path / "page-1.png")
    crops, _ = vc.build_view_crops([page])
    assert crops and crops[0].path.parent == tmp_path / "view-crops"


@pytest.mark.parametrize("raw, on", [(None, False), ("0", False), ("1", True), ("on", True)])
def test_the_flag_defaults_off(monkeypatch, raw, on):
    if raw is None:
        monkeypatch.delenv("FACTORY_VIEW_CROPS", raising=False)
    else:
        monkeypatch.setenv("FACTORY_VIEW_CROPS", raw)
    assert vc.view_crops_enabled() is on
