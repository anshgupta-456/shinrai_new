"""Spec §5 name for Stage 3 MEASURE.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every MEASURE verb is a named function. Call it through `call(name, …)`
or `FUNCTIONS[name]`. A typo is KeyError — never a silent skip — so a
debug dump of the table is the list of work that actually exists.

Fitting is numpy-only. Later producers (outline, holes, …) lazy-import
OpenCV the same way `ocr.treatments` does; this package is never imported
by `ocr/__init__.py`, so the 0c suite stays free of geometry's heavier
deps.
"""
from drawing_pipeline.geometry.annotations import measure as annotations_measure
from drawing_pipeline.geometry.arrows import measure as arrows_measure
from drawing_pipeline.geometry.binding import bind as binding_bind
from drawing_pipeline.geometry.components import measure as components_measure
from drawing_pipeline.geometry.contrib import edcircles, edlines, fld
from drawing_pipeline.geometry.cap import pools as cap_pools
from drawing_pipeline.geometry.corners import measure as corners_measure
from drawing_pipeline.geometry.cutouts import measure as cutouts_measure
from drawing_pipeline.geometry.engine import measure, tag_restored_only
from drawing_pipeline.geometry.faces import measure as faces_measure
from drawing_pipeline.geometry.fitting import circle, fit, line
from drawing_pipeline.geometry.freehand import measure as freehand_measure
from drawing_pipeline.geometry.hatch import measure as hatch_measure
from drawing_pipeline.geometry.holes import measure as holes_measure
from drawing_pipeline.geometry.hole_symbols import measure as hole_symbols_measure
from drawing_pipeline.geometry.learned import apply_attention, decode, look, present
from drawing_pipeline.geometry.learned import measure as learned_measure
from drawing_pipeline.geometry.links import measure as links_measure
from drawing_pipeline.geometry.mask import report as mask_report_fn
from drawing_pipeline.geometry.mask import text_mask as mask_text_fn
from drawing_pipeline.geometry.ordinate import measure as ordinate_measure
from drawing_pipeline.geometry.ordinate import offsets as ordinate_offsets
from drawing_pipeline.geometry.outline import measure as outline_measure
from drawing_pipeline.geometry.outline import pick as outline_pick
from drawing_pipeline.geometry.page import measure as page_measure
from drawing_pipeline.geometry.primitives import measure as primitives_measure
from drawing_pipeline.geometry.scale import read as scale_read
from drawing_pipeline.geometry.scallops import measure as scallops_measure
from drawing_pipeline.geometry.skew import measure as skew_measure
from drawing_pipeline.geometry.slots import measure as slots_measure
from drawing_pipeline.geometry.spans import measure as spans_measure
from drawing_pipeline.geometry.spans import arrow_confirmed as spans_arrow_confirmed
from drawing_pipeline.geometry.spans import report as spans_report_fn
from drawing_pipeline.geometry.spatial import measure as spatial_measure
from drawing_pipeline.geometry.split import measure as split_measure
from drawing_pipeline.geometry.stamps import measure as stamps_measure
from drawing_pipeline.geometry.typing import measure as typing_measure
from drawing_pipeline.geometry.views import measure as views_measure

FUNCTIONS = {
    "fitting.circle": circle,
    "fitting.line": line,
    "engine.measure": measure,
    "outline.measure": outline_measure,
    "holes.measure": holes_measure,
    "scale.read": scale_read,
    "primitives.measure": primitives_measure,
    "spans.measure": spans_measure,
    "spans.report": spans_report_fn,
    "spans.arrow_confirmed": spans_arrow_confirmed,
    "spatial.measure": spatial_measure,
    "links.measure": links_measure,
    "annotations.measure": annotations_measure,
    "freehand.measure": freehand_measure,
    "mask.text": mask_text_fn,
    "mask.report": mask_report_fn,
    "learned.measure": learned_measure,
    "learned.attention": apply_attention,
    "contrib.edcircles": edcircles,
    "learned.look": look,
    "contrib.edlines": edlines,
    "learned.weights": present,
    "engine.tag_restored_only": tag_restored_only,
    "page.measure": page_measure,
    "outline.pick": outline_pick,
    "contrib.fld": fld,
    "split.measure": split_measure,
    "typing.measure": typing_measure,
    "slots.measure": slots_measure,
    "corners.measure": corners_measure,
    "cap.pools": cap_pools,
    "binding.bind": binding_bind,
    "components.measure": components_measure,
    "skew.measure": skew_measure,
    "arrows.measure": arrows_measure,
    "hatch.measure": hatch_measure,
    "faces.measure": faces_measure,
    "views.measure": views_measure,
    "hole_symbols.measure": hole_symbols_measure,
    "learned.decode": decode,
    "scallops.measure": scallops_measure,
    "ordinate.measure": ordinate_measure,
    "ordinate.offsets": ordinate_offsets,
    "cutouts.measure": cutouts_measure,
    "stamps.measure": stamps_measure,
}


def call(name: str, *args, **kwargs):
    return FUNCTIONS[name](*args, **kwargs)


__all__ = ["FUNCTIONS", "call", "circle", "fit", "line", "measure"]
