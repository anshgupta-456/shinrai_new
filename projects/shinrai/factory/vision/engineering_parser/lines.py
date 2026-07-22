"""Line segment hints from raster pages (lightweight, no GPU).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    np = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment,misc]


@dataclass
class LineSegment:
    x0: float
    y0: float
    x1: float
    y1: float
    orientation: str  # horizontal | vertical | diagonal
    page: int = 1
    view_id: str | None = None


@dataclass
class LineParseResult:
    segments: list[LineSegment]
    view_frame_count: int


def _orientation(dx: float, dy: float) -> str:
    if abs(dx) >= abs(dy) * 2:
        return "horizontal"
    if abs(dy) >= abs(dx) * 2:
        return "vertical"
    return "diagonal"


def detect_lines(image_path: Path | None, *, max_segments: int = 64, page: int = 1) -> LineParseResult:
    """Detect coarse line segments via run-length edge clustering."""
    if Image is None or np is None or image_path is None or not image_path.is_file():
        return LineParseResult(segments=[], view_frame_count=0)

    arr = np.asarray(ImageOps.autocontrast(Image.open(image_path).convert("L")), dtype=np.uint8)
    h, w = arr.shape[:2]
    binary = arr < 128
    segments: list[LineSegment] = []

    # Horizontal runs on mid-band rows
    for row in range(h // 4, 3 * h // 4, max(1, h // 24)):
        cols = np.where(binary[row])[0]
        if len(cols) < 8:
            continue
        start = int(cols[0])
        prev = int(cols[0])
        for c in cols[1:]:
            c = int(c)
            if c - prev > 3:
                if prev - start >= w * 0.08:
                    segments.append(
                        LineSegment(
                            x0=float(start),
                            y0=float(row),
                            x1=float(prev),
                            y1=float(row),
                            orientation="horizontal",
                            page=page,
                            view_id=f"page-{page}",
                        )
                    )
                start = c
            prev = c
        if prev - start >= w * 0.08:
            segments.append(
                LineSegment(
                    x0=float(start),
                    y0=float(row),
                    x1=float(prev),
                    y1=float(row),
                    orientation="horizontal",
                    page=page,
                    view_id=f"page-{page}",
                )
            )

    # Vertical runs on mid-band cols
    for col in range(w // 4, 3 * w // 4, max(1, w // 24)):
        rows = np.where(binary[:, col])[0]
        if len(rows) < 8:
            continue
        start = int(rows[0])
        prev = int(rows[0])
        for r in rows[1:]:
            r = int(r)
            if r - prev > 3:
                if prev - start >= h * 0.08:
                    segments.append(
                        LineSegment(
                            x0=float(col),
                            y0=float(start),
                            x1=float(col),
                            y1=float(prev),
                            orientation="vertical",
                            page=page,
                            view_id=f"page-{page}",
                        )
                    )
                start = r
            prev = r
        if prev - start >= h * 0.08:
            segments.append(
                LineSegment(
                    x0=float(col),
                    y0=float(start),
                    x1=float(col),
                    y1=float(prev),
                    orientation="vertical",
                    page=page,
                    view_id=f"page-{page}",
                )
            )

    segments = segments[:max_segments]
    horiz = sum(1 for s in segments if s.orientation == "horizontal")
    vert = sum(1 for s in segments if s.orientation == "vertical")
    view_frames = 1
    if horiz >= 2 and vert >= 2:
        view_frames = 2
    if horiz >= 4 and vert >= 4:
        view_frames = 3
    return LineParseResult(segments=segments, view_frame_count=view_frames)
