"""§4.2 2c — each rung is pixels, drawn from the Stage 1 variant cache."""
from __future__ import annotations

from pathlib import Path

import pytest

from drawing_pipeline.ocr.region_refiner import (
    PAGE_TREATMENTS,
    REGION_TREATMENTS,
    TREATMENTS,
    apply,
    engines_for,
    run_ladder,
)


def _variants(tmp_path: Path, img):
    import cv2
    from linear8.preprocess import preprocess
    from linear8.types import PageRaster

    path = tmp_path / "page.png"
    cv2.imwrite(str(path), img)
    height, width = img.shape[:2]
    page = PageRaster(
        page_id="page_001",
        source_file=path,
        page_number=1,
        image_path=path,
        width_px=width,
        height_px=height,
        dpi=200.0,
        vector_segments=(),
        rendered=True,
        native_dpi_x=200.0,
        native_dpi_y=200.0,
        pixel_aspect_source=1.0,
        page_rotate=0,
        upright_applied=True,
    )
    return preprocess(page)


def _callout_page(tmp_path: Path):
    import cv2
    import numpy as np

    img = np.full((80, 160, 3), 255, dtype=np.uint8)
    img[20:44, 40:100] = 30
    return _variants(tmp_path, img), (40.0, 20.0, 100.0, 44.0)


def test_every_treatment_is_a_named_apply() -> None:
    from drawing_pipeline.ocr.treatments import APPLY

    assert tuple(APPLY) == TREATMENTS
    with pytest.raises(KeyError):
        APPLY["greyscale"]


def test_page_rungs_are_the_preprocess_variants(tmp_path: Path) -> None:
    variants = _variants(
        tmp_path,
        __import__("numpy").full((40, 80, 3), 200, dtype=__import__("numpy").uint8),
    )
    original = apply("t1_original", variants=variants)
    clahe = apply("t2_clahe", variants=variants)
    otsu = apply("t5_otsu", variants=variants)
    assert original is variants.get("original")
    assert clahe is variants.get("clahe")
    assert original.ndim == 3
    assert clahe.ndim == 2
    assert set(__import__("numpy").unique(otsu).tolist()) <= {0, 255}


def test_tight_x3_is_three_times_the_snapped_crop(tmp_path: Path) -> None:
    variants, box = _callout_page(tmp_path)
    clusters = ({"id": "g1", "bbox": box},)
    crop = apply(
        "t13_tight_x3", variants=variants, box=box, clusters=clusters
    )
    assert crop.shape[0] == 24 * 3
    assert crop.shape[1] == 60 * 3


def test_padded_native_keeps_the_leading_digit(tmp_path: Path) -> None:
    variants, box = _callout_page(tmp_path)
    clusters = ({"id": "g1", "bbox": box},)
    tight = apply(
        "t9_tight_native", variants=variants, box=box, clusters=clusters
    )
    padded = apply(
        "t10_padded_native", variants=variants, box=box, clusters=clusters
    )
    assert padded.shape[0] > tight.shape[0]
    assert padded.shape[1] > tight.shape[1]


def test_inverted_is_the_complement_of_the_crop(tmp_path: Path) -> None:
    import numpy as np

    variants, box = _callout_page(tmp_path)
    clusters = ({"id": "g1", "bbox": box},)
    native = apply(
        "t9_tight_native", variants=variants, box=box, clusters=clusters
    )
    inverted = apply(
        "t24_inverted", variants=variants, box=box, clusters=clusters
    )
    assert inverted.shape == native.shape
    assert np.array_equal(inverted, 255 - native)


def test_undeployed_restore_is_the_empty_set(tmp_path: Path) -> None:
    variants, box = _callout_page(tmp_path)
    page = apply("t7_esrgan", variants=variants)
    crop = apply(
        "t21_tight_x3_esrgan",
        variants=variants,
        box=box,
        clusters=({"id": "g1", "bbox": box},),
    )
    assert page.shape == (0, 0)
    assert crop.shape == (0, 0)


def test_contact_sheet_is_pixels_with_a_white_separator(tmp_path: Path) -> None:
    import numpy as np

    from drawing_pipeline.ocr.treatments import compose_contact_sheet

    a = np.zeros((8, 10), dtype=np.uint8)
    b = np.full((8, 12), 40, dtype=np.uint8)
    sheet = compose_contact_sheet((a, b), separator=16)
    assert sheet["image"].shape == (8, 10 + 16 + 12)
    assert sheet["tiles"][1]["x"] == 10 + 16
    gap = sheet["image"][:, 10:26]
    assert set(gap.ravel().tolist()) == {255}


def test_run_ladder_posts_real_images(tmp_path: Path) -> None:
    variants, box = _callout_page(tmp_path)
    posted_pages = []
    posted_sheets = []

    def read_page(treatment, engine, image):
        posted_pages.append(image)
        return ()

    def read_sheet(treatment, engine, sheet):
        posted_sheets.append(sheet["image"])
        return {i: "" for i in range(len(sheet["tiles"]))}

    regions = (
        {
            "id": "r1",
            "final_bbox": box,
            "cluster_refs": ("g1",),
        },
    )
    run_ladder(
        regions,
        read_page=read_page,
        read_sheet=read_sheet,
        variants=variants,
        clusters=({"id": "g1", "bbox": box},),
    )
    # Paddle reads all 8 page rungs; UOCR reads the 3 page rungs in
    # UOCR_TREATMENTS -> 11. Region rungs: 16 Paddle + 5 UOCR -> 21.
    assert len(posted_pages) == sum(len(engines_for(t)) for t in PAGE_TREATMENTS)
    assert len(posted_sheets) == sum(len(engines_for(t)) for t in REGION_TREATMENTS)
    assert posted_pages[0].shape[0] > 0
    assert posted_sheets[0].ndim == 2
