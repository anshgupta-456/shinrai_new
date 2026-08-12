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
from .lines import LineParseResult, detect_lines
from .part_family import PartFamily, classify_part_family
from .preprocess import PreprocessResult, preprocess_page
from .title_block import TitleBlockInfo, extract_title_block

# Imported to PROBE the OpenCV backend, not to run it — `parse_drawing_page`
# below still calls neither detector. The probe exists so the lane's absence is
# stated rather than inferred.
from . import circles as _circles
from . import geometry_cv as _geometry_cv


@dataclass(frozen=True)
class CvBackendStatus:
    """Whether the OpenCV raster lane *could* run, and why not when it could not."""

    available: bool          # the wheel is importable
    geometry_enabled: bool   # FACTORY_CV_GEOMETRY
    detail: str              # the import error, or a present-and-usable note


def cv_backend_status() -> CvBackendStatus:
    """Report the OpenCV backend's state. Reports only — runs no detection.

    ``circles`` and ``geometry_cv`` both degrade to ``available=False`` when
    OpenCV is absent. That degradation is correct and deliberate, but it was
    INVISIBLE: a deploy missing the wheel recovers circular features from OCR
    callouts alone and emits no signal at all, so the failure mode looks exactly
    like a drawing that genuinely has no holes. Callers surface this so the
    absence lands in the Engineering Trace instead of being guessed at from a
    suspiciously low feature count.
    """
    available = _circles.cv2 is not None and _geometry_cv.cv2 is not None
    detail = _circles.CV_IMPORT_ERROR or _geometry_cv.CV_IMPORT_ERROR
    return CvBackendStatus(
        available=available,
        geometry_enabled=_geometry_cv.ENABLED,
        detail="opencv importable" if available else (detail or "opencv unavailable"),
    )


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
        page_meta.append(
            {
                "id": f"page-{index}",
                "page": index,
                "kind": _view_kind(text),
                "bbox": [0.0, 0.0, 1.0, 1.0],
                "dimension_count": len(parsed.dimensions),
                "segment_count": len(parsed.lines.segments),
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
        metadata={"pages": page_meta, "page_count": len(image_paths), "view_frames": total_frames},
    )
