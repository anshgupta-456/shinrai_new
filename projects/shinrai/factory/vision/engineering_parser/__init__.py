"""Engineering drawing parser — deterministic OCR + raster hints.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .bends import BendSpec, infer_bend_spec
from .dimensions import ParsedDimension, parse_dimensions_from_ocr
from .lines import LineParseResult, detect_lines
from .part_family import PartFamily, classify_part_family
from .preprocess import PreprocessResult, preprocess_page
from .title_block import TitleBlockInfo, extract_title_block


@dataclass
class DrawingParseResult:
    preprocess: PreprocessResult
    lines: LineParseResult
    dimensions: list[ParsedDimension]
    title_block: TitleBlockInfo
    part_family: PartFamily
    bend: BendSpec | None = None
    regions_used: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


def parse_drawing_page(
    image_path: Path | None,
    ocr_text: str,
    *,
    regions: list[dict[str, Any]] | None = None,
) -> DrawingParseResult:
    """Parse one drawing page from raster + OCR."""
    prep = preprocess_page(image_path)
    line_result = detect_lines(image_path)
    dims = parse_dimensions_from_ocr(ocr_text, regions)
    title = extract_title_block(ocr_text)
    family = classify_part_family(ocr_text, view_count=line_result.view_frame_count)
    bend = None
    if family in (PartFamily.SHEET_METAL_BEND, PartFamily.L_PROFILE):
        bend = infer_bend_spec(ocr_text)

    return DrawingParseResult(
        preprocess=prep,
        lines=line_result,
        dimensions=dims,
        title_block=title,
        part_family=family,
        bend=bend,
        regions_used=len(regions or []),
        metadata={
            "line_density": prep.line_density,
            "view_frames": line_result.view_frame_count,
            "segment_count": len(line_result.segments),
        },
    )
