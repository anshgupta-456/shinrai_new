"""Drawing page preprocessing — grayscale, threshold, deskew hints.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageFilter, ImageOps
except ImportError:  # pragma: no cover — optional in slim dev envs
    np = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment,misc]


@dataclass
class PreprocessResult:
    width: int
    height: int
    line_density: float
    skew_deg: float


def preprocess_page(image_path: Path | None) -> PreprocessResult:
    """Load page image and estimate line density + skew."""
    if Image is None or np is None or image_path is None or not image_path.is_file():
        return PreprocessResult(width=0, height=0, line_density=0.0, skew_deg=0.0)

    img = Image.open(image_path).convert("L")
    img = ImageOps.autocontrast(img)
    img = img.filter(ImageFilter.MedianFilter(size=3))
    arr = np.asarray(img, dtype=np.uint8)
    h, w = arr.shape[:2]
    binary = arr < 128
    edge_h = np.abs(np.diff(binary.astype(np.int8), axis=1)).sum()
    edge_v = np.abs(np.diff(binary.astype(np.int8), axis=0)).sum()
    pixels = max(w * h, 1)
    line_density = float(edge_h + edge_v) / pixels

    skew_deg = 0.0
    if line_density > 0.02:
        # Cheap skew hint from horizontal projection variance peaks
        row_sums = binary.sum(axis=1)
        if row_sums.max() > 0:
            active = np.where(row_sums > row_sums.max() * 0.3)[0]
            if len(active) >= 2:
                skew_deg = float(active[-1] - active[0]) / max(len(active), 1)

    return PreprocessResult(width=w, height=h, line_density=line_density, skew_deg=skew_deg)
