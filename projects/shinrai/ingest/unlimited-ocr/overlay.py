"""Render-verified overlay for Unlimited-OCR 0–999 boxes.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Boxes are already in page pixels (grounding.norm_999_to_page_px). A wrong
convention (Y-flip, 0–1 instead of 0–999, resized-1024 pixels) lands off
the ink and this assertion fails. Same role as ingest/tests/overlay.py.
"""
from __future__ import annotations

from PIL import Image, ImageDraw

OVERLAY_RGB = (255, 0, 255)


def draw_overlay(img: Image.Image, boxes: list[tuple[float, float, float, float]]) -> Image.Image:
    out = img.copy()
    draw = ImageDraw.Draw(out)
    for box in boxes:
        x0, y0, x1, y1 = (int(v) for v in box)
        draw.rectangle([x0, y0, x1, y1], outline=OVERLAY_RGB, width=3)
    return out


def assert_overlay_lands(
    img: Image.Image,
    box: tuple[float, float, float, float],
    target_rgb: tuple[int, int, int],
    tol: int = 40,
) -> None:
    x0, y0, x1, y1 = box
    cx, cy = int((x0 + x1) / 2), int((y0 + y1) / 2)
    inside = img.getpixel((cx, cy))
    assert all(abs(a - b) <= tol for a, b in zip(inside, target_rgb)), (
        f"box center {cx, cy} sampled {inside}, expected ~{target_rgb} — "
        "the overlay does NOT land on the target ink (coordinate convention bug)"
    )
    ox, oy = max(0, int(x0) - 12), max(0, int(y0) - 12)
    outside = img.getpixel((ox, oy))
    assert any(abs(a - b) > tol for a, b in zip(outside, target_rgb)), (
        f"outside point {ox, oy} also sampled {outside} ~ {target_rgb} — "
        "the assertion is vacuous (target ink everywhere?)"
    )
