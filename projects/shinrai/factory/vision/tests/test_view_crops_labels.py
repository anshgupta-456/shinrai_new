"""A crop announces itself to every lane; a page is still "Drawing page n".

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

No OpenCV needed: the label is a function of the file name the crop builder chose.
"""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import extract_eud  # noqa: E402
import extract_sketch  # noqa: E402
import view_crops as vc  # noqa: E402
from extract_eud_multipass import build_pass_parts  # noqa: E402

CROP = "page-1.viewcrop-p1-v2-horizontal.png"


def test_labels_number_pages_among_themselves_and_name_crops():
    paths = [Path("job/page-1.png"), Path("job/view-crops") / CROP, Path("job/page-2.png")]
    labels = vc.image_labels(paths)
    assert labels[0] == "Drawing page 1"
    assert labels[2] == "Drawing page 2", "a crop must not consume a page number"
    assert "View crop 2 of drawing page 1" in labels[1] and "horizontal" in labels[1]
    assert vc.count_view_crops(paths) == 1
    assert vc.is_view_crop("C:\\job\\view-crops\\" + CROP), "Windows separators are fine"
    assert vc.crop_label("job/page-1.png") is None


def _files(tmp_path):
    page = tmp_path / "page-1.png"
    crop = tmp_path / CROP
    for p in (page, crop):
        p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)
    return page, crop


def test_one_shot_lane_labels_the_crop(tmp_path):
    page, crop = _files(tmp_path)
    parts = extract_sketch._vision_content("extract", [page, crop])
    texts = [p["text"] for p in parts if p["type"] == "text"]
    assert texts[0] == "extract"
    assert texts[1] == "Drawing page 1"
    assert "View crop 2 of drawing page 1" in texts[2]
    assert sum(1 for p in parts if p["type"] == "image_url") == 2


def test_eud_lane_labels_the_crop(tmp_path):
    page, crop = _files(tmp_path)
    parts = extract_eud._vision_content(
        [page, crop], ocr_markdown="", gbrain_context="",
        previous_page_context="", title_block="", revision_notes="",
    )
    texts = [p["text"] for p in parts if p["type"] == "text"]
    assert "Drawing page 1" in texts
    assert any("View crop 2 of drawing page 1" in t for t in texts)
    assert texts.index("Drawing page 1") < next(i for i, t in enumerate(texts) if "View crop" in t)


def test_multipass_parts_take_labels_and_keep_the_old_default():
    urls = ["data:image/png;base64,AA==", "data:image/png;base64,BB=="]
    plain = build_pass_parts(urls, "ask")
    assert [p["text"] for p in plain if p["type"] == "text"] == ["Drawing page 1", "Drawing page 2", "ask"]
    labelled = build_pass_parts(urls, "ask", labels=["Drawing page 1", "View crop 2 of drawing page 1 …"])
    assert [p["text"] for p in labelled if p["type"] == "text"][1].startswith("View crop 2")
    # A label list that does not match the images is ignored, not misaligned.
    mismatched = build_pass_parts(urls, "ask", labels=["only one"])
    assert [p["text"] for p in mismatched if p["type"] == "text"][:2] == ["Drawing page 1", "Drawing page 2"]
    # The prefix property multipass depends on: labels are a function of the image list.
    assert build_pass_parts(urls, "other ask", labels=["a", "b"])[:-1] == build_pass_parts(urls, "ask", labels=["a", "b"])[:-1]
