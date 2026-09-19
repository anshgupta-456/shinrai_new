"""§4.2 2d — three sources, identity from ink, no IoU."""
from __future__ import annotations

from pathlib import Path

from drawing_pipeline.ocr.regions import SOURCES, form_regions


def test_a_callout_neither_engine_read_still_forms_a_region() -> None:
    regions = form_regions(
        paddle=(),
        uocr=(),
        clusters=({"id": "glyph_041", "bbox": (10.0, 20.0, 80.0, 40.0)},),
    )
    assert len(regions) == 1
    region = regions[0]
    assert region["cluster_refs"] == ("glyph_041",)
    assert region["final_bbox"] == (10.0, 20.0, 80.0, 40.0)
    assert region["region_sources"] == ("ink_cluster",)


def test_split_tokens_and_one_token_are_the_same_region() -> None:
    """Paddle `4-` + `φ12` and UOCR `4-φ12` share clusters → one region."""
    clusters = (
        {"id": "g1", "bbox": (0.0, 0.0, 20.0, 16.0)},
        {"id": "g2", "bbox": (22.0, 0.0, 50.0, 16.0)},
    )
    regions = form_regions(
        paddle=(
            {"bbox": (0.0, 0.0, 20.0, 16.0), "text": "4-"},
            {"bbox": (22.0, 0.0, 50.0, 16.0), "text": "φ12"},
        ),
        uocr=({"bbox": (0.0, 0.0, 50.0, 16.0), "text": "4-φ12"},),
        clusters=clusters,
    )
    assert len(regions) == 1
    region = regions[0]
    assert set(region["cluster_refs"]) == {"g1", "g2"}
    assert region["final_bbox"] == (0.0, 0.0, 50.0, 16.0)
    assert "paddle" in region["region_sources"]
    assert "uocr" in region["region_sources"]
    assert "ink_cluster" in region["region_sources"]


def test_sources_are_named_and_there_is_no_iou_constant() -> None:
    # paddle_en is PaddleOCR's LATIN engine: a third reader, and a real source
    # of regions -- 7 of its 29 boxes on a measured page land where nothing else
    # proposed anything.
    assert SOURCES == ("paddle", "paddle_en", "uocr", "ink_cluster")
    text = Path(__file__).resolve().parents[1].joinpath(
        "drawing_pipeline", "ocr", "regions.py"
    ).read_text(encoding="utf-8")
    assert "IOU" not in text.upper().replace("UNION", "")
    assert "AGREE_IOU" not in text


def test_a_latin_only_detection_becomes_a_region() -> None:
    """The Latin engine proposes positions the Japanese one drops OUTRIGHT.

    Measured on page 1 of `013-260303-4586-HT`: 59 JA boxes, 29 Latin boxes,
    only 22 of which land on a JA box -- seven are places nothing else proposed.
    Those are not garbled readings, they are text the JA recogniser discarded.
    Left out of region formation they become regions only if the ink lane
    happens to find them, and an ink cluster is exactly what a faint fax number
    does not reliably produce.
    """
    out = form_regions(
        paddle=({"text": "見積", "bbox": (10.0, 10.0, 60.0, 30.0)},),
        paddle_en=({"text": "048-222", "bbox": (400.0, 400.0, 520.0, 425.0)},),
        uocr=(),
        clusters=(),
    )
    boxes = [r["final_bbox"] for r in out]
    assert (400.0, 400.0, 520.0, 425.0) in boxes, "the Latin-only detection vanished"
    assert len(out) == 2

    latin = [r for r in out if r["final_bbox"][0] == 400.0][0]
    assert "paddle_en" in latin["region_sources"]


def test_the_two_paddle_engines_on_one_spot_are_one_region() -> None:
    """They read the same ink; agreeing about where it is must not split it."""
    box = (10.0, 10.0, 60.0, 30.0)
    out = form_regions(
        paddle=({"text": "TEL048", "bbox": box},),
        paddle_en=({"text": "048 - 222", "bbox": (12.0, 11.0, 58.0, 29.0)},),
        uocr=(),
        clusters=(),
    )
    assert len(out) == 1, f"one piece of ink became {len(out)} regions"
    assert set(out[0]["region_sources"]) >= {"paddle", "paddle_en"}


def test_the_pipeline_read_stage_forwards_the_latin_engine():
    """§2d takes four sources; the 9-stage pipeline must hand it all of them.

    `ladder_corpus` was fixed to pass `paddle_en` and `pipeline.read` was not --
    the same literal, in the other driver. It is a pass-through, so nothing
    breaks without it; the Latin engine's boxes simply never become regions on
    that path, silently.
    """
    import inspect

    from drawing_pipeline import pipeline

    text = inspect.getsource(pipeline)
    call = [line for line in text.splitlines() if "regions.form" in line][0]
    for source in ("paddle=", "paddle_en=", "uocr=", "clusters=", "pdftext="):
        assert source in call, f"{source} missing from the §2d call"


def test_an_inverted_engine_box_is_dropped_not_reordered():
    """THE nine-hour bug, in one assertion.

    An engine returned `(0.0, 413.0, 39.3, -534.8)` -- y1 negative and below y0.
    It became a region, `_crop` produced a zero-row array, `_scale` was asked for
    a NEGATIVE dimension, and `cv2.createCLAHE().apply()` on the result never
    returned: 99.6% CPU in one call for nine hours, both GPUs idle, 2 of 160
    pages delivered.

    Dropped, not corner-sorted: reordering invents a 947-px box starting off the
    page, and a coordinate no one measured is exactly what this pipeline refuses.
    """
    good = ({"text": "ok", "bbox": (10.0, 10.0, 60.0, 30.0)},)
    bad = ({"text": "boom", "bbox": (0.0, 413.0, 39.3, -534.8)},)

    out = form_regions(paddle=good + bad, clusters=())

    assert len(out) == 1, "the malformed box became a region"
    assert out[0]["final_bbox"] == (10.0, 10.0, 60.0, 30.0)
    for region in out:
        x0, y0, x1, y1 = region["final_bbox"]
        assert x1 > x0 and y1 > y0


def test_every_degenerate_shape_is_refused_from_every_engine():
    """Zero-width, zero-height, inverted, non-finite, malformed — from any
    source. One of these reaching OpenCV is a hang, not a bad answer."""
    shapes = (
        (10.0, 10.0, 10.0, 30.0),      # zero width
        (10.0, 10.0, 60.0, 10.0),      # zero height
        (60.0, 10.0, 10.0, 30.0),      # x inverted
        (10.0, 30.0, 60.0, 10.0),      # y inverted
        (0.0, 413.0, 39.3, -534.8),    # the real one
        (float("nan"), 0.0, 5.0, 5.0),  # non-finite
        (float("inf"), 0.0, 5.0, 5.0),
    )
    for box in shapes:
        item = ({"text": "x", "bbox": box},)
        for source in ("paddle", "paddle_en", "uocr", "pdftext"):
            out = form_regions(clusters=(), **{source: item})
            assert out == (), f"{source} {box} survived"


def test_a_good_box_from_every_engine_still_becomes_a_region():
    """The guard must not be a wall."""
    item = ({"text": "x", "bbox": (10.0, 10.0, 60.0, 30.0)},)
    for source in ("paddle", "paddle_en", "uocr", "pdftext"):
        out = form_regions(clusters=(), **{source: item})
        assert len(out) == 1, source
