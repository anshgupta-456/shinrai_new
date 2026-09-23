"""Spec §5 name for Stage 2 READ.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every READ verb is a named function. Call it through `call(name, …)` or
`STEPS[name]` / `MAP[name]`. A typo is KeyError — never a silent skip — so a
debug dump of the table is the list of work that actually exists.

Engine parsers (`paddle.py`, `unlimited.py`) wrap `linear8.dual_ocr` and are
NOT imported here: the 0c suite must stay free of OpenCV / linear8. `live.py`
IS imported -- it is the ladder's transport -- but every linear8 and cv2 import
inside it is lazy for the same reason.
"""

from drawing_pipeline.ocr.clusters import ink_clusters
from drawing_pipeline.ocr.consensus import prefer_settled, settle
from drawing_pipeline.ocr.coords import round_trip, round_trip_rotated, to_page
from drawing_pipeline.ocr.normalize import normalize
from drawing_pipeline.ocr.pdftext import from_runs
from drawing_pipeline.ocr.region_refiner import apply, run_ladder
from drawing_pipeline.ocr.live import original, readers
from drawing_pipeline.ocr.read_cache import cached as read_cached
from drawing_pipeline.ocr.regions import form_regions

FUNCTIONS = {
    "normalize": normalize,
    "pdftext": from_runs,
    "coords.to_page": to_page,
    "coords.round_trip": round_trip,
    "coords.round_trip_rotated": round_trip_rotated,
    "clusters.ink": ink_clusters,
    "regions.form": form_regions,
    "refiner.run_ladder": run_ladder,
    "refiner.apply": apply,
    "consensus.settle": settle,
    "consensus.prefer_settled": prefer_settled,
    "live.original": original,
    "live.readers": readers,
    "read.cached": read_cached,
}

ENGINES = {
    "paddle": "drawing_pipeline.ocr.paddle:parse_body",
    "uocr": "drawing_pipeline.ocr.unlimited:parse_body",
}


def call(name: str, *args, **kwargs):
    return FUNCTIONS[name](*args, **kwargs)


__all__ = ["ENGINES", "FUNCTIONS", "call"]
