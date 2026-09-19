"""§4.4 typed evidence package. Missing evidence is an empty collection.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

DOCUMENT_KEYS = (
    "document_id",
    "pages",
    "parts",
    "bundle_segments",
    "missing_sheets",
    "segment_evidence",
    "cross_document_refs",
    "over_split",
    "under_merge",
    "handwritten_regions",
    "struck_through_values",
    "annotation_colour_px",
    "customer_emphasis_count",
    "boxed_quantities",
)
PAGE_KEYS = (
    "page_id",
    "page_notes",
    "ocr",
    "geometry",
    "holes",
    "scale",
    "spatial",
    "links",
    "annotations",
    "page_role",
    "sheet_style",
)


def empty_page(page_id=None):
    return {
        "page_id": page_id,
        "page_notes": (),
        "ocr": (),
        "geometry": {},
        "holes": (),
        "scale": {},
        "spatial": (),
        "links": (),
        "annotations": (),
        "page_role": "unknown",
        "sheet_style": None,
    }


def empty_document(document_id=None):
    return {
        "document_id": document_id,
        "pages": (),
        "parts": (),
        "bundle_segments": (),
        "missing_sheets": (),
        "segment_evidence": (),
        "cross_document_refs": (),
        "over_split": (),
        "under_merge": (),
        "handwritten_regions": (),
        "struck_through_values": (),
        "annotation_colour_px": 0,
        "customer_emphasis_count": 0,
        "boxed_quantities": (),
    }
