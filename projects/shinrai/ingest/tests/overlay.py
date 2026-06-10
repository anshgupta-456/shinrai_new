"""The render-verified golden-overlay harness (INGEST-PLAN step 3, §6.1).

Renders a fixture page via pypdfium2 at a known dpi, draws canonical-points
boxes through coords.points_to_pixels, and pixel-asserts the overlay LANDS
on the target ink. A wrong coordinate convention renders wrong without
erroring — this harness is the only gate that sees it. Steps 5/6/7 each add
a fixture through here.
"""
from __future__ import annotations

from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

from shinrai_ingest.coords import points_to_pixels

GOLDEN_DIR = Path(__file__).resolve().parent / "goldens"
OVERLAY_RGB = (255, 0, 255)  # magenta — never used by fixture ink


def render_page(pdf_bytes: bytes, page_index: int = 0, dpi: float = 150.0) -> Image.Image:
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        page = doc[page_index]
        bitmap = page.render(scale=dpi / 72.0)
        return bitmap.to_pil().convert("RGB")
    finally:
        doc.close()


def draw_overlay(img: Image.Image, canonical_boxes: list[list[float]], dpi: float = 150.0) -> Image.Image:
    out = img.copy()
    d = ImageDraw.Draw(out)
    for box in canonical_boxes:
        x0, y0, x1, y1 = points_to_pixels(box, dpi)
        d.rectangle([x0, y0, x1, y1], outline=OVERLAY_RGB, width=3)
    return out


def assert_overlay_lands(
    img: Image.Image,
    canonical_box: list[float],
    target_rgb: tuple[int, int, int],
    dpi: float = 150.0,
    tol: int = 40,
) -> None:
    """Pixel-assert: the CENTER of the canonical box samples the target ink,
    and a point well OUTSIDE the box does not."""
    x0, y0, x1, y1 = points_to_pixels(canonical_box, dpi)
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


def check_golden(name: str, img: Image.Image, max_mean_diff: float = 2.0) -> None:
    """Compare against a checked-in golden PNG (mean abs channel diff ≤ tol).
    First run writes the golden (commit it)."""
    GOLDEN_DIR.mkdir(exist_ok=True)
    path = GOLDEN_DIR / f"{name}.png"
    if not path.exists():
        img.save(path)
        return
    golden = Image.open(path).convert("RGB")
    assert golden.size == img.size, f"golden {name} size {golden.size} != {img.size}"
    pairs = zip(golden.tobytes(), img.tobytes())
    total = sum(abs(a - b) for a, b in pairs)
    mean = total / (img.size[0] * img.size[1] * 3)
    assert mean <= max_mean_diff, f"golden {name} mean pixel diff {mean:.3f} > {max_mean_diff}"
