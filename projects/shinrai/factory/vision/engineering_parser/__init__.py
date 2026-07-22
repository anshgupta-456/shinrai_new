"""Engineering drawing parser — deterministic OCR + raster hints.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any

from .bends import BendSpec, infer_bend_spec
from .dimensions import ParsedDimension, parse_dimensions_from_ocr
from .geometry_cv import CVGeometry, extract_cv_geometry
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
    # Deterministic raster geometry — the lane that lets a page with unreadable
    # text still yield a shape. Absent OpenCV it is an empty, unavailable result.
    cv_geometry: CVGeometry = field(default_factory=CVGeometry)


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
    cv_geometry = extract_cv_geometry(image_path)

    return DrawingParseResult(
        preprocess=prep,
        lines=line_result,
        dimensions=dims,
        title_block=title,
        part_family=family,
        bend=bend,
        regions_used=len(regions or []),
        cv_geometry=cv_geometry,
        metadata={
            "line_density": prep.line_density,
            "view_frames": line_result.view_frame_count,
            "segment_count": len(line_result.segments),
            **cv_geometry.to_metadata(),
        },
    )


def _view_kind(text: str) -> str:
    if re.search(r"正面図|front\s*view", text, re.I):
        return "front"
    if re.search(r"平面図|上面図|top\s*view|plan\s*view", text, re.I):
        return "top"
    if re.search(r"側面図|side\s*view", text, re.I):
        return "side"
    return "unknown"


def parse_drawing_pages(
    image_paths: list[Path],
    ocr_text: str,
    *,
    regions: list[dict[str, Any]] | None = None,
) -> DrawingParseResult:
    """Parse and fuse every selected page while retaining page/view provenance."""
    if not image_paths:
        return parse_drawing_page(None, ocr_text, regions=regions)
    page_texts = re.split(r"<PAGE>\s*", ocr_text or "", flags=re.I)
    if page_texts and not page_texts[0].strip():
        page_texts = page_texts[1:]
    all_dims: list[ParsedDimension] = []
    all_segments = []
    page_meta: list[dict[str, Any]] = []
    first_prep = None
    total_frames = 0
    # Keep the richest CV geometry across pages: on a multi-page set the drawing
    # sheet is usually one page among order forms and notes, so "the page with the
    # largest detected outline" is the part page.
    best_cv = CVGeometry()
    best_cv_area = -1.0
    for index, path in enumerate(image_paths, start=1):
        text = page_texts[index - 1] if index - 1 < len(page_texts) else ocr_text
        page_regions = [
            region
            for region in (regions or [])
            if int(region.get("page") or region.get("page_number") or index) == index
        ]
        parsed = parse_drawing_page(path, text, regions=page_regions)
        first_prep = first_prep or parsed.preprocess
        for dim in parsed.dimensions:
            dim.page = index
            dim.view_id = dim.view_id or f"page-{index}"
        all_dims.extend(parsed.dimensions)
        all_segments.extend(parsed.lines.segments)
        total_frames += parsed.lines.view_frame_count
        cv_geom = parsed.cv_geometry
        if cv_geom.outline is not None and cv_geom.outline.area_frac > best_cv_area:
            best_cv_area = cv_geom.outline.area_frac
            for hole in cv_geom.holes:
                hole.page = index
            best_cv = cv_geom
        page_meta.append(
            {
                "id": f"page-{index}",
                "page": index,
                "kind": _view_kind(text),
                "bbox": [0.0, 0.0, 1.0, 1.0],
                "dimension_count": len(parsed.dimensions),
                "segment_count": len(parsed.lines.segments),
                "cv_outline": cv_geom.outline is not None,
                "cv_hole_count": len(cv_geom.holes),
            }
        )
    family = classify_part_family(ocr_text, view_count=total_frames)
    bend = infer_bend_spec(ocr_text) if family in (PartFamily.SHEET_METAL_BEND, PartFamily.L_PROFILE) else None
    assert first_prep is not None
    return DrawingParseResult(
        preprocess=first_prep,
        lines=LineParseResult(segments=all_segments, view_frame_count=total_frames),
        dimensions=all_dims,
        title_block=extract_title_block(ocr_text),
        part_family=family,
        bend=bend,
        regions_used=len(regions or []),
        cv_geometry=best_cv,
        metadata={
            "pages": page_meta,
            "page_count": len(image_paths),
            "view_frames": total_frames,
            **best_cv.to_metadata(),
        },
    )
