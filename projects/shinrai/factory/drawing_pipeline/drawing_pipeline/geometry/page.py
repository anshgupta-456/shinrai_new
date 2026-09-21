"""§4.3 — one page, every producer, one pool.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This is the Stage 3 wire. Each named producer always runs. Missing pixels,
missing weights, missing vision URL: empty collections. Fits already own
the numbers by the time they land here. Millimetres are converted from
`px_per_mm` when that exists; they are never taken from a nearby φ callout.
"""
from __future__ import annotations

from drawing_pipeline.geometry.annotations import measure as annotations_measure
from drawing_pipeline.geometry.arrows import measure as arrows_measure
from drawing_pipeline.geometry.components import measure as components_measure
from drawing_pipeline.geometry.contrib import edlines, fld
from drawing_pipeline.geometry.corners import measure as corners_measure
from drawing_pipeline.geometry.cutouts import measure as cutouts_measure
from drawing_pipeline.geometry.engine import tag_restored_only
from drawing_pipeline.geometry.faces import measure as faces_measure
from drawing_pipeline.geometry.freehand import measure as freehand_measure
from drawing_pipeline.geometry.hatch import measure as hatch_measure
from drawing_pipeline.geometry.holes import measure as holes_measure
from drawing_pipeline.geometry.learned import apply_attention, look
from drawing_pipeline.geometry.learned import measure as learned_measure
from drawing_pipeline.geometry.links import measure as links_measure
from drawing_pipeline.geometry.mask import report as mask_report
from drawing_pipeline.geometry.mask import text_mask
from drawing_pipeline.geometry.ordinate import measure as ordinate_measure
from drawing_pipeline.geometry.ordinate import offsets as ordinate_offsets
from drawing_pipeline.geometry.ordinate import scale_candidate as ordinate_scale_candidate
from drawing_pipeline.geometry.outline import measure as outline_measure
from drawing_pipeline.geometry.outline import pick as outline_pick
from drawing_pipeline.geometry.primitives import measure as primitives_measure
from drawing_pipeline.geometry.scale import read as scale_read
from drawing_pipeline.geometry.scallops import measure as scallops_measure
from drawing_pipeline.geometry.skew import measure as skew_measure
from drawing_pipeline.geometry.slots import measure as slots_measure
from drawing_pipeline.geometry.spans import measure as spans_measure
from drawing_pipeline.geometry.spans import report as spans_report
from drawing_pipeline.geometry.spatial import measure as spatial_measure
from drawing_pipeline.geometry.stamps import measure as stamps_measure
from drawing_pipeline.geometry.split import measure as split_measure
from drawing_pipeline.geometry.typing import measure as typing_measure
from drawing_pipeline.geometry.views import measure as views_measure

KEYS = (
    "outline",
    "outline_candidates",
    "holes",
    "slots",
    "cutouts",
    "scallops",
    "stamps",
    "primitives",
    "typed_lines",
    "components",
    "split",
    "ink_mask",
    "corners",
    "skew",
    "arrows",
    "hatch",
    "ordinate",
    "scale",
    "spans",
    "span_report",
    "spatial",
    "links",
    "annotations",
    "freehand",
    "learned",
    "attention",
    "entities",
    "views",
    "faces",
)


def empty():
    return {
        "outline": None,
        "outline_candidates": (),
        "holes": (),
        "slots": (),
        "cutouts": (),
        "scallops": (),
        "stamps": (),
        "primitives": (),
        "typed_lines": (),
        "components": (),
        "split": (),
        "ink_mask": {"boxes": 0, "offered": 0, "erased_fraction": 0.0},
        "corners": (),
        "skew": (),
        "arrows": (),
        "hatch": (),
        "ordinate": {},
        "scale": {},
        "spatial": {},
        "links": (),
        "annotations": (),
        "freehand": {},
        "learned": {},
        "attention": {},
        "entities": (),
        "views": (),
        "faces": {},
    }


def _ids(prefix, entities):
    return tuple({**entity, "id": entity.get("id") or f"{prefix}{index}"} for index, entity in enumerate(entities, 1))


def _hole_key(hole):
    center = hole["center"]
    return (round(float(center[0])), round(float(center[1])), round(float(hole["radius_px"])))


def _merge_holes(primary, extra):
    kept = { _hole_key(hole): hole for hole in primary if "center" in hole and "radius_px" in hole }
    for hole in extra:
        key = _hole_key(hole) if "center" in hole and "radius_px" in hole else None
        {True: lambda: kept.setdefault(key, hole), False: lambda: None}[key is not None]()
    return tuple(kept.values())


def _mm(hole, ppm):
    return {
        **hole,
        "diameter_mm": 2.0 * float(hole["radius_px"]) / ppm,
        "center_mm": (float(hole["center"][0]) / ppm, float(hole["center"][1]) / ppm),
        "radius_mm": float(hole["radius_px"]) / ppm,
    }


def _box_mm(item, ppm):
    return {
        **item,
        "width_mm": float(item["width_px"]) / ppm,
        "height_mm": float(item["height_px"]) / ppm,
    }


def _round_mm(item, ppm):
    return {**item, "diameter_mm": 2.0 * float(item["radius_px"]) / ppm}


def _scaled(items, scale, convert, needs):
    """Millimetres for the aperture pools, on exactly the same terms holes
    already get them: from `px_per_mm`, never from a nearby number. Without
    them a measured cutout reaches the IR carrying only pixels, and §11.7's
    record has no XL to fill."""
    ppm = scale.get("px_per_mm")
    usable = ppm is not None and ppm > 0
    return {
        True: lambda: tuple(
            {True: lambda: convert(item, ppm), False: lambda: item}[
                all(key in item for key in needs)
            ]()
            for item in items
        ),
        False: lambda: items,
    }[usable]()


def _with_scale(holes, scale):
    ppm = scale.get("px_per_mm")
    return {True: lambda: tuple(_mm(hole, ppm) for hole in holes), False: lambda: holes}[ppm is not None]()


def _overlay(holes):
    return tuple(
        {
            "id": hole["id"],
            "bbox": (
                float(hole["center"][0] - hole["radius_px"]),
                float(hole["center"][1] - hole["radius_px"]),
                float(hole["center"][0] + hole["radius_px"]),
                float(hole["center"][1] + hole["radius_px"]),
            ),
        }
        for hole in holes
        if "center" in hole and "radius_px" in hole
    )


def _crop(gray, bbox):
    import numpy as np

    img = np.asarray(gray)
    x0, y0, x1, y1 = (int(v) for v in bbox)
    h, w = img.shape[:2]
    x0, x1 = max(0, x0), min(w, x1)
    y0, y1 = max(0, y0), min(h, y1)
    return img[y0:y1, x0:x1]


def _ann(rgb, regions, geometry):
    return {True: lambda: annotations_measure(rgb, regions=regions, geometry=geometry), False: lambda: {"annotations": (), "geometry": geometry}}[
        rgb is not None
    ]()


def _fh(binary):
    return {
        True: lambda: freehand_measure(binary),
        False: lambda: {"outline": (), "holes": (), "quantity_boxes": (), "sheet_style": None},
    }[binary is not None]()


def _spatial_entities(holes):
    return tuple({**hole, "radius": hole.get("radius", hole.get("radius_px")), "ok": True} for hole in holes)


def _layout_frames(learned_out):
    return tuple(item for item in learned_out.get("layout", ()) if item.get("kind") == "view_frame" and item.get("bbox"))


def measure(
    *,
    gray=None,
    binary=None,
    rgb=None,
    ocr_regions=(),
    segments=(),
    spans=(),
    leaders=(),
    frames=(),
    dpi=200.0,
    proposals=None,
    post=None,
    weights=None,
    learned=(),
    attention_hints=(),
):
    page = binary if binary is not None else gray
    # §6.6 — the text mask was COMPUTED AND DISCARDED while `holes`, `slots`
    # and `outline` read the raw page. 1327 holes on a 3-hole sheet, and the
    # chosen outline was a company logo. Both lanes feed the mask: OCR boxes
    # are the stronger evidence, Fletcher-Kasturi covers glyphs no engine read.
    components = components_measure(page)
    split = split_measure(page, components=components)
    # THE MISSING LANE. `spans` had five consumers and no producer, so
    # `px_per_mm` could only ever come from a printed 尺度 token. A caller's
    # spans still win: this fills the gap, it does not overrule evidence.
    spans = tuple(spans) or spans_measure(page, dpi=dpi)
    span_report = spans_report(page, dpi=dpi)
    _mask = {"regions": ocr_regions, "text": split["text"], "components": components}
    inked = text_mask(page, **_mask)
    inked_gray = text_mask(gray, **_mask)
    ink_mask = mask_report(page, **_mask)
    learned_out = learned_measure(proposals=proposals, weights=weights, binary=page, gray=gray)
    sam_rings = tuple(item for item in learned_out.get("sam", ()) if item.get("points") is not None)
    outline_candidates = outline_measure(
        binary=inked,
        segments=segments,
        learned=learned or sam_rings,
        attention=attention_hints,
    )
    outline = outline_pick(outline_candidates, page_shape=getattr(page, 'shape', None))
    holes = _ids("h", holes_measure(gray=inked_gray if inked_gray is not None else inked))
    slots = _ids("sl", slots_measure(inked))
    cutouts = _ids("cut", cutouts_measure(inked, outline=outline))
    primitives = primitives_measure(binary=page)
    line_seeds = fld(page) + edlines(page)
    typed_lines = typing_measure(
        line_seeds, outline=outline, regions=ocr_regions, geometry=holes
    )
    corners = corners_measure(page)
    skew = skew_measure(page)
    arrows = arrows_measure(inked, segments=line_seeds, components=components)
    hatch = hatch_measure(line_seeds)
    ordinate = ordinate_measure(ocr_regions, spans=spans)
    scale = scale_read(
        ocr_regions, dpi=dpi, spans=spans, extra=(ordinate_scale_candidate(ordinate),)
    )
    hints = look(overlay=_overlay(holes), post=post)

    def _crop_holes(hint):
        box = hint.get("bbox")
        img = gray if gray is not None else page
        return holes_measure(gray=_crop(img, box)) if img is not None and box is not None else ()

    attention = apply_attention(hints=hints, existing=holes, measure_crop=_crop_holes)
    holes = _ids("h", _merge_holes(holes, _ids("a", attention["new"])))
    holes = _with_scale(holes, scale)
    ordinate = {
        **ordinate,
        "offsets": tuple(
            row
            for datum in (ordinate.get("datums") or ())
            for row in ordinate_offsets(datum, holes, px_per_mm=scale.get("px_per_mm"))
        ),
    }
    scallops = _scaled(_ids("sc", scallops_measure(outline)), scale, _round_mm, ("radius_px",))
    # cutouts are measured before the scale is known, so they are converted here
    cutouts = _scaled(cutouts, scale, _box_mm, ("width_px", "height_px"))
    stamps = stamps_measure(holes, rgb=rgb)
    spatial = spatial_measure(_spatial_entities(holes), binary=page, outline=outline)
    links = links_measure(ocr_regions, holes, spans=spans, leaders=leaders, binary=page)
    annotations = _ann(rgb, ocr_regions, holes)
    freehand = _fh(page)
    faces = faces_measure(page)
    views = views_measure(
        ocr_regions=ocr_regions,
        frames=frames or _layout_frames(learned_out),
        spans=spans,
        symbols=learned_out.get("symbols", ()),
    )
    entities = holes + tuple(item for item in primitives if item.get("ok"))
    learned_out = {
        **learned_out,
        "restore": tag_restored_only(original=entities, restored=learned_out.get("restore") or ()),
    }
    return {
        "outline": outline,
        "outline_candidates": outline_candidates,
        "holes": holes,
        "slots": slots,
        "cutouts": cutouts,
        "scallops": scallops,
        "stamps": stamps,
        "primitives": primitives,
        "typed_lines": typed_lines,
        "components": components,
        "split": split,
        "ink_mask": ink_mask,
        "corners": corners,
        "skew": skew,
        "arrows": arrows,
        "hatch": hatch,
        "ordinate": ordinate,
        "scale": scale,
        "spans": spans,
        "span_report": span_report,
        "spatial": spatial,
        "links": links,
        "annotations": annotations,
        "freehand": freehand,
        "learned": learned_out,
        "attention": attention,
        "entities": entities,
        "views": views,
        "faces": faces,
    }
