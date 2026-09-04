"""Dimension extraction from OCR text (+ optional region bboxes).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from factory_kernel.merge import OcrDimension, parse_ocr_dimensions

from engineering_parser.callout_ocr import (
    CalloutCrop,
    merge_callout_reads,
    read_callouts,
    select_callouts,
)


@dataclass
class ParsedDimension:
    kind: str
    value: float
    unit: str | None
    source: str
    region_id: str | None = None
    page: int = 1
    bbox: list[float] | None = None
    view_id: str | None = None


def parse_dimensions_from_ocr(
    ocr_text: str,
    regions: list[dict[str, Any]] | None = None,
) -> list[ParsedDimension]:
    """Parse labeled dimensions; optionally attach nearest ingest region id."""
    dims = parse_ocr_dimensions(ocr_text)
    out: list[ParsedDimension] = []
    for d in dims:
        region = _match_region(d, regions or [])
        out.append(
            ParsedDimension(
                kind=d.kind,
                value=d.value,
                unit=d.unit,
                source=d.source,
                region_id=str(region.get("id") or region.get("region_id")) if region else None,
                page=max(1, int(region.get("page") or region.get("page_number") or 1)) if region else 1,
                bbox=list(region.get("bbox")) if region and isinstance(region.get("bbox"), (list, tuple)) else None,
                view_id=str(region.get("view_id")) if region and region.get("view_id") else None,
            )
        )
    return out


def parse_dimensions_with_callout_reread(
    ocr_text: str,
    regions: list[dict[str, Any]] | None,
    *,
    page_width: int,
    page_height: int,
    reader: Callable[[CalloutCrop], str] | None = None,
    max_crops: int = 40,
) -> tuple[list[ParsedDimension], list[str]]:
    """§3.2 — the whole-sheet read, plus a full-resolution second look at the callouts
    it could not resolve. Returns ``(dimensions, notes)``.

    ``reader`` is injected rather than imported: this module stays network-free, the
    selection policy stays unit-testable, and a deployment without a crop-capable OCR
    endpoint degrades to exactly today's behaviour by passing None. That degradation is
    the default on purpose — a lane that silently required a second service would turn
    an OCR outage into a parse failure.

    The notes are disagreements between the two reads, not errors. They exist so a
    conflicting number reaches review instead of being resolved by whichever pass ran
    last (invariant #3).
    """
    base = parse_dimensions_from_ocr(ocr_text, regions)
    if reader is None or not regions:
        return base, []

    crops = select_callouts(
        regions, page_width=page_width, page_height=page_height, max_crops=max_crops
    )
    if not crops:
        return base, []

    reads = read_callouts(crops, reader)
    if not reads:
        return base, []

    page_dims = parse_ocr_dimensions(ocr_text)
    _merged, notes = merge_callout_reads(page_dims, reads)

    seen = {(d.kind, round(d.value, 4)) for d in page_dims}
    out = list(base)
    for read in reads:
        for dim in read.dimensions:
            key = (dim.kind, round(dim.value, 4))
            if key in seen:
                continue
            seen.add(key)
            out.append(
                ParsedDimension(
                    kind=dim.kind,
                    value=dim.value,
                    unit=dim.unit,
                    source=dim.source,
                    region_id=read.crop.region_id,
                    page=read.crop.page,
                    bbox=[float(v) for v in read.crop.box],
                    view_id=None,
                )
            )
    return out, notes


def _match_region(dim: OcrDimension, regions: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not regions or not dim.source:
        return None
    needle = dim.source.strip()[:12]
    if not needle:
        return None
    # Digit-bounded on both sides: a plain substring test bound the feature dimension
    # "60" to the region that read "660", and a wrong bbox is worse than none.
    exact = re.compile(r"(?<![0-9.])" + re.escape(needle) + r"(?![0-9.])")
    for reg in regions:
        text = str(reg.get("text") or reg.get("content") or "")
        if exact.search(text):
            return reg
    # The OCR text and the regions need not spell a callout the same way ("495 mm" in
    # the page text, "495" in the run a vector PDF positions). Fall back to the number.
    number = re.match(r"\s*([0-9]+(?:\.[0-9]+)?)", needle)
    if number is None:
        return None
    token = re.compile(r"(?<![0-9.])" + re.escape(number.group(1)) + r"(?![0-9.])")
    for reg in regions:
        text = str(reg.get("text") or reg.get("content") or "")
        if token.search(text):
            return reg
    return None
