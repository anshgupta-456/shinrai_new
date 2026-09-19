"""§4.4a — a part is a labelling over evidence ids.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Default-separate. Union only where the sheet states a link. Gauge blocks
an extent-only union. Footer n/m that contradicts the file splits the
bundle. Relabel never extracts again.
"""
from __future__ import annotations

import re

CIRCLED = {
    "①": "①",
    "②": "②",
    "③": "③",
    "④": "④",
    "⑤": "⑤",
    "⑥": "⑥",
    "⑦": "⑦",
    "⑧": "⑧",
    "⑨": "⑨",
    "⑩": "⑩",
}
QTY = re.compile(r"(?:[x×ｘX]|QTY|数量)\s*[:：]?\s*(\d+)|(\d+)\s*枚", re.I)
GAUGE = re.compile(r"t\s*(\d+(?:\.\d+)?)", re.I)
SHEET = re.compile(r"SHEET\s*\d+\s*OF\s*\d+|続き", re.I)
FOOTER = {
    "fax": re.compile(r"(\d{3})\s*/\s*(\d{3})"),
    "nm": re.compile(r"(?<![/\d])([1-9]\d?)\s*/\s*([1-9]\d?)(?![/\d])"),
}
PART_NO = re.compile(r"(?:品番|PART\s*NO\.?|item\s*(?:no|number))\s*[:：]?\s*([A-Za-z0-9][A-Za-z0-9._\-]*)", re.I)
ADDENDUM = re.compile(r"先程FAX|追加加工")
FAX_ID = re.compile(r"FAX\s+([\d\-]+)\s+(\S+)")
REV = re.compile(r"(?:REV(?:ISION)?|改訂|リビジョン)\s*[:：]?\s*([A-Za-z0-9]+)", re.I)
SEAM_VIA = {
    0: "footer_np",
    1: "geometry_seam",
    2: "template",
    3: "geometry_seam",
    4: "geometry_seam",
    5: "fax_header",
}


def _text_of(item):
    return item.get("normalized_text") or item.get("text") or item.get("original_text") or ""


def _center(bbox):
    return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)


def _dist(outline, ocr):
    a = _center(outline["bbox"])
    b = _center(ocr["bbox"])
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _outlines(page):
    geom = page.get("geometry") or {}
    listed = tuple(geom.get("outlines") or ())
    single = geom.get("outline")
    return {True: listed, False: {True: (single,), False: ()}[isinstance(single, dict)]}[len(listed) > 0]


def _joined(page):
    return " ".join(_text_of(ocr) for ocr in page.get("ocr") or ())


def _label_value(ocr):
    text = _text_of(ocr)
    marks = tuple(CIRCLED[mark] for mark in CIRCLED if mark in text)
    part = PART_NO.search(text)
    return {
        True: lambda: marks[0],
        False: lambda: {True: lambda m=part: m.group(1), False: lambda: None}[part is not None](),
    }[len(marks) > 0]()


def _qty_value(ocr):
    boxed = ocr.get("quantity")
    match = QTY.search(_text_of(ocr))
    from_text = {True: lambda: int(match.group(1) or match.group(2)), False: lambda: None}[match is not None]()
    return {True: lambda: int(boxed), False: lambda: from_text}[boxed is not None]()


def _boxed_ocr(page):
    freehand = (page.get("geometry") or {}).get("freehand") or {}
    boxes = tuple(freehand.get("quantity_boxes") or ())
    return tuple({"bbox": box["bbox"], "quantity": box.get("quantity")} for box in boxes if box.get("bbox") is not None)


def _assign_nearest(page, outlines, value_of):
    boxes = tuple(item for item in outlines if item.get("bbox"))
    mapping = {item["id"]: None for item in boxes}
    for ocr in page.get("ocr") or ():
        value = value_of(ocr)
        ranked = tuple(sorted(boxes, key=lambda item: _dist(item, ocr)))
        {True: lambda v=value, r=ranked: mapping.__setitem__(r[0]["id"], v), False: lambda: None}[
            value is not None and len(ranked) > 0
        ]()
    return mapping


def _gauge_of(page):
    found = tuple(match.group(1) for ocr in page.get("ocr") or () for match in (GAUGE.search(_text_of(ocr)),) if match)
    return {True: lambda: found[0], False: lambda: None}[len(found) > 0]()


def _drawing_no(page):
    geom = page.get("geometry") or {}
    return geom.get("drawing_no") or page.get("drawing_no")


def _revision(page):
    geom = page.get("geometry") or {}
    stated = geom.get("revision") or page.get("revision")
    found = tuple(match.group(1) for ocr in page.get("ocr") or () for match in (REV.search(_text_of(ocr)),) if match)
    return stated or {True: lambda: found[0], False: lambda: None}[len(found) > 0]()


def _fallback_seed(page):
    return ({"id": page["page_id"], "bbox": None, "page_id": page["page_id"]},)


SKIP_SEED = frozenset({"cam_screenshot"})


def _page_seeds(page):
    return {True: lambda: (), False: lambda: _live_seeds(page)}[page.get("page_role") in SKIP_SEED]()


def _live_seeds(page):
    outlines = _outlines(page)
    rows = {True: outlines, False: _fallback_seed(page)}[len(outlines) > 0]
    labels = _assign_nearest(page, rows, _label_value)
    qtys = _assign_nearest({**page, "ocr": tuple(page.get("ocr") or ()) + _boxed_ocr(page)}, rows, _qty_value)
    return tuple(
        {
            "id": item["id"],
            "page_id": page["page_id"],
            "page": page,
            "bbox": item.get("bbox"),
            "label": labels.get(item["id"]),
            "gauge": _gauge_of(page),
            "quantity": qtys.get(item["id"]) or 1,
        }
        for item in rows
    )


def _seeds(package):
    return tuple(seed for page in package["pages"] for seed in _page_seeds(page))


def _find(parent, node):
    while parent[node] != node:
        parent[node] = parent[parent[node]]
        node = parent[node]
    return node


def _union(parent, left, right):
    parent[_find(parent, right)] = _find(parent, left)
    return parent


def _label_edges(seeds, _package=None):
    buckets = {}
    for seed in seeds:
        {True: lambda s=seed: buckets.setdefault(s["label"], []).append(s["id"]), False: lambda: None}[seed["label"] is not None]()
    return tuple(
        (ids[0], other, f"label:{label}")
        for label, ids in buckets.items()
        for other in ids[1:]
    )


def _ink_edges(seeds, package):
    pairs = tuple(
        pair
        for page in package["pages"]
        for pair in ((page.get("geometry") or {}).get("connected") or ())
    )
    known = {seed["id"] for seed in seeds}
    return tuple((a, b, "ink_connectivity") for a, b in pairs if a in known and b in known)


def _view_edges(seeds, package):
    pairs = tuple(
        pair
        for page in package["pages"]
        for pair in ((page.get("geometry") or {}).get("view_links") or ())
    )
    known = {seed["id"] for seed in seeds}
    return tuple((a, b, "view_registration") for a, b in pairs if a in known and b in known)


def _sheet_edges(seeds, _package=None):
    buckets = {}
    for seed in seeds:
        marked = bool(SHEET.search(_joined(seed["page"])))
        key = (_drawing_no(seed["page"]), _revision(seed["page"]))
        {True: lambda s=seed, k=key: buckets.setdefault(k, []).append(s["id"]), False: lambda: None}[marked and key[0] is not None]()
    return tuple(
        (ids[0], other, "sheet_continuation")
        for ids in buckets.values()
        for other in ids[1:]
    )


def _size(bbox):
    return (round(bbox[2] - bbox[0], 1), round(bbox[3] - bbox[1], 1))


def _extent_edges(seeds, _package=None):
    sized = tuple(seed for seed in seeds if seed.get("bbox"))
    return tuple(
        (a["id"], b["id"], "extent")
        for i, a in enumerate(sized)
        for b in sized[i + 1 :]
        if _size(a["bbox"]) == _size(b["bbox"]) and a["page_id"] != b["page_id"]
    )


UNION = {
    "label": _label_edges,
    "ink_connectivity": _ink_edges,
    "view_registration": _view_edges,
    "sheet_continuation": _sheet_edges,
    "extent": _extent_edges,
}


def _gauges_conflict(left, right):
    return left is not None and right is not None and left != right


def _filter_edge(edge, seeds_by_id):
    left, right, why = edge
    blocked = why == "extent" and _gauges_conflict(seeds_by_id[left]["gauge"], seeds_by_id[right]["gauge"])
    return {True: None, False: edge}[blocked]


def _footer_pair(page):
    geom = page.get("geometry") or {}
    stated = geom.get("footer") or page.get("footer")
    text = stated or _joined(page)
    hits = tuple(pattern.search(text or "") for pattern in FOOTER.values())
    match = next((hit for hit in hits if hit is not None), None)
    return {True: lambda m=match: (int(m.group(1)), int(m.group(2))), False: lambda: None}[match is not None]()


def _fax_id(page):
    match = FAX_ID.search(_joined(page) or "")
    return {True: lambda m=match: (m.group(1), m.group(2)), False: lambda: None}[match is not None]()


def _geom_field(page, key):
    geom = page.get("geometry") or {}
    return geom[key] if key in geom and geom[key] is not None else page.get(key)


def _seam_key(page):
    footer = _footer_pair(page)
    return (
        {True: lambda: footer[1], False: lambda: None}[footer is not None](),
        _geom_field(page, "page_size"),
        _geom_field(page, "title_block"),
        _geom_field(page, "rotation"),
        _geom_field(page, "dpi") or _geom_field(page, "native_dpi_x"),
        _fax_id(page),
    )


def _via(left, right):
    return tuple(SEAM_VIA[i] for i, (a, b) in enumerate(zip(left, right)) if a != b)


def _runs(keyed):
    cuts = (0,) + tuple(i for i in range(1, len(keyed)) if keyed[i][0] != keyed[i - 1][0])
    bounds = cuts + (len(keyed),)
    return tuple(tuple(keyed[i][1]["page_id"] for i in range(a, b)) for a, b in zip(bounds[:-1], bounds[1:]))


def _bundle_segments(pages):
    keyed = tuple((_seam_key(page), page) for page in pages)
    return {True: lambda: _runs(keyed), False: lambda: ()}[len(keyed) > 0]()


def _segment_evidence(pages):
    segs = _bundle_segments(pages)
    keys = {page["page_id"]: _seam_key(page) for page in pages}

    def record(index, pages_in):
        via = {
            True: lambda: (),
            False: lambda: _via(keys[segs[index - 1][-1]], keys[pages_in[0]]),
        }[index == 0]()
        return {"pages": pages_in, "via": via}

    return tuple(record(index, seg) for index, seg in enumerate(segs))


def _handed(pages):
    evidence = tuple(ocr["id"] for page in pages for ocr in page.get("ocr") or () if "勝手違い" in _text_of(ocr))
    return {
        True: {"handed": True, "hands": ("R", "L"), "mirror_axis": "y", "evidence": evidence},
        False: {"handed": False, "hands": (), "mirror_axis": None, "evidence": ()},
    }[len(evidence) > 0]


def _pages_of(group):
    seen = []
    for seed in group:
        page = seed["page"]
        {True: lambda: seen.append(page), False: lambda: None}[page["page_id"] not in {item["page_id"] for item in seen}]()
    return tuple(seen)


def _union_evidence(group, edges):
    ids = {seed["id"] for seed in group}
    from_edges = tuple(why for a, b, why in edges if a in ids and b in ids)
    labels = tuple(f"label:{seed['label']}" for seed in group if seed["label"])
    return labels + from_edges


def _part_from_group(index, group, edges):
    pages = _pages_of(group)
    labels = tuple(seed["label"] for seed in group if seed["label"])
    qtys = tuple(seed["quantity"] for seed in group)
    geom_ids = tuple(seed["id"] for seed in group)
    ocr_ids = tuple(ocr["id"] for page in pages for ocr in page.get("ocr") or ())
    note_ids = tuple(note["id"] for page in pages for note in page.get("page_notes") or ())
    return {
        "part_id": f"part_{index}",
        "label": {True: lambda: labels[0], False: lambda: None}[len(labels) > 0](),
        "quantity": max(qtys) if qtys else 1,
        "pages": tuple(page["page_id"] for page in pages),
        "evidence_refs": {"geometry": geom_ids, "ocr": ocr_ids, "page_notes": note_ids},
        "union_evidence": _union_evidence(group, edges),
        **_handed(pages),
    }


def _missing_sheets(pages):
    parsed = tuple((_footer_pair(page), page) for page in pages)
    by_m = {}
    for pair, _page in parsed:
        {True: lambda n=pair: by_m.setdefault(n[1], []).append(n[0]), False: lambda: None}[pair is not None]()
    return tuple(index for total, numbers in by_m.items() for index in range(1, total + 1) if index not in set(numbers))


def _cross_document_refs(pages):
    return tuple(
        {
            "type": "references_prior_document",
            "page_id": page["page_id"],
            "evidence": (ocr["id"],),
            "kind": "addendum",
            "resolved_to": None,
            "status": "operator_review",
        }
        for page in pages
        for ocr in page.get("ocr") or ()
        if ADDENDUM.search(_text_of(ocr))
    )


def _geom_set(spec):
    return frozenset(spec.get("geometry") or ())


def _over_split(parts, gold):
    assigned = tuple(frozenset(part["evidence_refs"]["geometry"]) for part in parts)
    return tuple(
        part_id
        for part_id, spec in gold.items()
        if sum(1 for group in assigned if group & _geom_set(spec)) > 1
    )


def _under_merge(parts, gold):
    gold_sets = tuple(_geom_set(spec) for spec in gold.values())
    return tuple(
        part["part_id"]
        for part in parts
        if sum(1 for group in gold_sets if group & frozenset(part["evidence_refs"]["geometry"])) > 1
    )


def _bbox_area(bbox):
    return max(0.0, float(bbox[2] - bbox[0]) * float(bbox[3] - bbox[1]))


def _ledger(pages):
    anns = tuple(ann for page in pages for ann in page.get("annotations") or ())
    boxes = tuple(
        box
        for page in pages
        for box in (((page.get("geometry") or {}).get("freehand") or {}).get("quantity_boxes") or ())
    )
    return {
        "handwritten_regions": tuple(
            item
            for page in pages
            for item in (((page.get("geometry") or {}).get("learned") or {}).get("handwriting") or ())
        ),
        "struck_through_values": tuple(ocr for page in pages for ocr in page.get("ocr") or () if ocr.get("struck")),
        "annotation_colour_px": sum(_bbox_area(ann["bbox"]) for ann in anns if ann.get("bbox")),
        "customer_emphasis_count": sum(1 for ann in anns if ann.get("type") == "customer_emphasis"),
        "boxed_quantities": boxes,
    }


def _gold_metrics(parts, gold):
    return {
        True: lambda: {"over_split": _over_split(parts, gold), "under_merge": _under_merge(parts, gold)},
        False: lambda: {"over_split": (), "under_merge": ()},
    }[bool(gold)]()


def _package_fields(package, parts, gold=None):
    pages = package["pages"]
    return {
        **package,
        "parts": parts,
        "bundle_segments": _bundle_segments(pages),
        "missing_sheets": _missing_sheets(pages),
        "segment_evidence": _segment_evidence(pages),
        "cross_document_refs": _cross_document_refs(pages),
        **_gold_metrics(parts, gold),
        **_ledger(pages),
    }


def assign(package, gold=None, **_discarded):
    seeds = _seeds(package)
    parent = {seed["id"]: seed["id"] for seed in seeds}
    seeds_by_id = {seed["id"]: seed for seed in seeds}
    edges = tuple(edge for producer in UNION.values() for edge in producer(seeds, package))
    kept = tuple(edge for edge in (_filter_edge(edge, seeds_by_id) for edge in edges) if edge is not None)
    for left, right, _why in kept:
        _union(parent, left, right)
    groups = {}
    for seed in seeds:
        groups.setdefault(_find(parent, seed["id"]), []).append(seed)
    parts = tuple(_part_from_group(index, group, kept) for index, group in enumerate(groups.values(), 1))
    return _package_fields(package, parts, gold)


def _spec_geometry(spec):
    return tuple(spec.get("geometry") or ())


def _pages_for_ids(package, geom_ids):
    wanted = set(geom_ids)
    return tuple(
        page
        for page in package["pages"]
        if page["page_id"] in wanted or any(item.get("id") in wanted for item in _outlines(page))
    )


def _part_from_spec(package, part_id, spec):
    geom_ids = _spec_geometry(spec)
    pages = _pages_for_ids(package, geom_ids)
    ocr_ids = tuple(ocr["id"] for page in pages for ocr in page.get("ocr") or ())
    note_ids = tuple(note["id"] for page in pages for note in page.get("page_notes") or ())
    return {
        "part_id": part_id,
        "label": spec.get("label"),
        "quantity": spec.get("quantity") or 1,
        "pages": tuple(page["page_id"] for page in pages),
        "evidence_refs": {"geometry": geom_ids, "ocr": ocr_ids, "page_notes": note_ids},
        "union_evidence": ("operator_relabel",),
        **_handed(pages),
    }


def relabel(package, assignment, readers=None, **_discarded):
    del readers
    parts = tuple(_part_from_spec(package, part_id, spec) for part_id, spec in assignment.items())
    return _package_fields(package, parts)
