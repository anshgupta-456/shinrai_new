"""§4.4 document-level package. One block per page. Nothing is cropped.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A linked φ callout becomes diameter_mm here. A token with no annotates
link does not. Struck text is not a driving dimension.
"""
from __future__ import annotations

import re

from drawing_pipeline.evidence.models import empty_document, empty_page
from drawing_pipeline.evidence.provenance import drop_unresolvable, index as provenance_index, mint

NOTE = re.compile(r"穴は|材質|t\s*\d")
PHI = re.compile(r"[φΦ⌀Øø]\s*(\d+(?:\.\d+)?)")
PHI_TRAIL = re.compile(r"(\d+(?:\.\d+)?)\s*[φΦ⌀Øø]")
HOLE_JA = re.compile(r"穴は\s*(\d+(?:\.\d+)?)")
PRICE = re.compile(r"[¥￥円]|税込|税抜")
JA = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
CARRY = ("drawing_no", "footer", "page_role", "page_size", "title_block", "rotation", "dpi", "native_dpi_x", "native_dpi_y", "revision")
DRIVING = {"leader_line": True, "dimension_span": True}
ROLE_PATTERNS = (
    ("parametric_template", re.compile(r"φ\s*A\b|A\s*[×xX]\s*B\s*[×xX]\s*t")),
    ("order_form", re.compile(r"注文書|発注書")),
    ("cover_sheet", re.compile(r"送付状|送り状")),
    ("email_print", re.compile(r"From:|Subject:|送信済み")),
    ("cam_screenshot", re.compile(r"加工パス|NCプログラム|パターン作図")),
    ("spec_table", re.compile(r"仕様表|曲げ表")),
    ("continuation", re.compile(r"SHEET\s*\d+\s*OF\s*\d+|続き")),
    ("photo", re.compile(r"写真")),
    ("drawing", re.compile(r"[φΦ⌀Øø]|穴は|t\s*\d")),
)
_SEQ = {
    type(None): lambda v: (),
    tuple: lambda v: v,
    list: lambda v: tuple(v),
    dict: lambda v: tuple(v.get("relations") or ()),
}
_ANN = {
    type(None): lambda v: (),
    tuple: lambda v: v,
    list: lambda v: tuple(v),
    dict: lambda v: tuple(v.get("annotations") or ()),
}


def _text_of(item):
    return (item or {}).get("normalized_text") or (item or {}).get("text") or (item or {}).get("original_text") or ""


def _classify_role(text):
    hits = tuple(name for name, pattern in ROLE_PATTERNS if pattern.search(text or ""))
    return {True: lambda: hits[0], False: lambda: "unknown"}[len(hits) > 0]()


def page_role(text="", ocr=()):
    return _classify_role(text or " ".join(_text_of(item) for item in ocr or ()))


def _role_of(raw, geom, ocr):
    stated = raw.get("page_role") or geom.get("page_role")
    return stated or _classify_role(" ".join(_text_of(item) for item in ocr))


def _as_link_feature(link):
    return {
        **link,
        "geometry_refs": tuple(link.get("geometry_refs") or ()),
        "linked_ocr": tuple(ref for ref in (link.get("ocr_ref"),) if ref),
    }


def _from_link_feature(feat, page_id):
    ocr = feat.get("linked_ocr") or ()
    extra = {True: lambda: {"ocr_ref": ocr[0]}, False: lambda: {}}[len(ocr) > 0]()
    return {**feat, "geometry_refs": feat.get("geometry_refs") or (), "page_id": page_id, **extra}


def _live_links(page_id, ocr, holes, links):
    idx = provenance_index(
        {
            "pages": (
                {
                    "page_id": page_id,
                    "ocr": ocr,
                    "holes": holes,
                    "page_notes": (),
                    "geometry": {},
                    "scale": {},
                    "spatial": (),
                    "links": (),
                },
            )
        }
    )
    kept = drop_unresolvable(tuple(_as_link_feature(link) for link in _flat_links(links)), idx)
    return tuple(_from_link_feature(feat, page_id) for feat in kept)


def _phi_mm(text):
    hits = tuple(m.group(1) for m in (PHI.search(text or ""), HOLE_JA.search(text or ""), PHI_TRAIL.search(text or "")) if m)
    return {True: lambda: float(hits[0]), False: lambda: None}[len(hits) > 0]()


def _is_note(item):
    return bool(NOTE.search(_text_of(item)))


def _flat_links(links):
    return {
        True: lambda: tuple(item for group in (links or {}).values() for item in (group or ())),
        False: lambda: tuple(links or ()),
    }[isinstance(links, dict)]()


def _language(item, text):
    stated = item.get("language")
    return stated or {True: "ja", False: "und"}[bool(JA.search(text or ""))]


def _ocr_row(item, index, page_id):
    text = _text_of(item)
    return {
        **item,
        "id": item.get("id") or mint("ocr", index),
        "page_id": page_id,
        "original_text": item.get("original_text") or item.get("text") or text,
        "normalized_text": item.get("normalized_text") or text,
        "text": text,
        "language": _language(item, text),
    }


def _note_row(item, page_id):
    return {"id": item["id"], "page_id": page_id, "text": _text_of(item), "scope": "sheet"}


def _price(ocr):
    return bool(PRICE.search(_text_of(ocr)))


def _phi_from_link(ocr_by_id, link):
    ocr = ocr_by_id.get(link.get("ocr_ref")) or {}
    allowed = DRIVING.get(link.get("via"), False) and not ocr.get("struck") and not _price(ocr)
    live = {True: ocr, False: {}}[allowed]
    return _phi_mm(_text_of(live))


def _bind_map(ocr_by_id, links):
    pairs = tuple(
        (gid, value)
        for link in _flat_links(links)
        for gid in (link.get("geometry_refs") or ())
        for value in (_phi_from_link(ocr_by_id, link),)
        if value is not None
    )
    bound = {}
    for gid, value in pairs:
        bound.setdefault(gid, value)
    return bound


def _center_px(item):
    center = item.get("center_px") or item.get("center")
    return {True: lambda: tuple(float(c) for c in center), False: lambda: None}[center is not None]()


def _hole_row(item, index, bound, page_id):
    hid = item.get("id") or mint("ink_hole", index)
    extra = {True: lambda: {"diameter_mm": bound[hid]}, False: lambda: {}}[hid in bound]()
    row = {
        **item,
        "id": hid,
        "page_id": page_id,
        "status": item.get("status") or "proposed",
    }
    center = _center_px(item)
    placed = {True: {**row, "center_px": center}, False: row}[center is not None]
    return {**placed, **extra}


def _template(role, geom):
    return {
        True: lambda: {
            "template_geometry": {
                "holes": tuple(geom.get("holes") or ()),
                "outline": geom.get("outline"),
            }
        },
        False: lambda: {},
    }[role == "parametric_template"]()


def _seq(value):
    return _SEQ.get(type(value), lambda v: ())(value)


def _spatial_row(item):
    members = tuple(item.get("members") or item.get("geometry_refs") or ())
    return {**item, "members": members, "geometry_refs": tuple(item.get("geometry_refs") or members)}


def _spatial(geom, raw):
    src = geom.get("spatial") if geom.get("spatial") is not None else raw.get("spatial")
    return tuple(_spatial_row(item) for item in _seq(src))


def _live_covers(covers, known):
    return tuple(ref for ref in (covers or ()) if ref in known)


def _ann_row(item, page_id, known):
    return {**item, "page_id": page_id, "covers": _live_covers(item.get("covers"), known)}


def _annotations(raw, geom, page_id, known):
    src = geom["annotations"] if "annotations" in geom else raw.get("annotations")
    rows = _ANN.get(type(src), lambda v: ())(src)
    return tuple(_ann_row(item, page_id, known) for item in rows)


def _sheet_style(raw, geom):
    freehand = geom.get("freehand") if isinstance(geom.get("freehand"), dict) else {}
    return raw.get("sheet_style") or geom.get("sheet_style") or (freehand or {}).get("sheet_style")


def _carry(raw, geom, role=None):
    extra = {key: raw[key] for key in CARRY if key in raw and raw[key] is not None}
    outlines = tuple(geom.get("outlines") or ())
    used = role or raw.get("page_role") or extra.get("page_role")
    return {**geom, "outlines": outlines, **extra, **_template(used, geom)}


def _page(raw, index):
    geom = dict(raw.get("geometry") or {})
    page_id = raw.get("page_id") or mint("page", index)
    ocr = tuple(_ocr_row(item, i, page_id) for i, item in enumerate(raw.get("ocr") or (), 1))
    ocr_by_id = {item["id"]: item for item in ocr}
    links = geom.get("links") if geom.get("links") is not None else raw.get("links")
    role = _role_of(raw, geom, ocr)
    bound = {
        True: lambda: {},
        False: lambda: _bind_map(ocr_by_id, links),
    }[role == "parametric_template"]()
    holes_in = tuple(geom.get("holes") or raw.get("holes") or ())
    holes = tuple(_hole_row(item, i, bound, page_id) for i, item in enumerate(holes_in, 1))
    known = {item["id"] for item in ocr + holes}
    return {
        **empty_page(page_id),
        "page_notes": tuple(_note_row(item, page_id) for item in ocr if _is_note(item)),
        "ocr": ocr,
        "geometry": _carry(raw, geom, role),
        "holes": holes,
        "scale": geom.get("scale") or raw.get("scale") or {},
        "spatial": _spatial(geom, raw),
        "links": _live_links(page_id, ocr, holes, links),
        "annotations": _annotations(raw, geom, page_id, known),
        "page_role": role or "unknown",
        "sheet_style": _sheet_style(raw, geom),
    }


def assemble(document_id, pages=(), **_discarded):
    built = tuple(_page(page, index) for index, page in enumerate(pages or (), 1))
    return {**empty_document(document_id), "pages": built}
