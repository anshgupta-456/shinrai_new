"""Spec §5 / #10 — nine named stages, one funnel. Absence is an empty collection.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from pathlib import Path

from drawing_pipeline.ocr import call as ocr_call
from drawing_pipeline.runtime.isolate import isolate

STAGES = ("render", "read", "measure", "assemble", "interpret", "represent", "build", "verify", "deliver")


def render(job):
    pages = tuple(job.get("pages") or ())
    built = _RENDER[len(pages) > 0](job, pages)
    return {**job, "pages": built["pages"], "pdftext": job.get("pdftext") or built.get("pdftext") or ()}


def read(job):
    return {**job, "pages": tuple(_read_isolated(page, job) for page in job["pages"])}

def measure(job):
    return {**job, "pages": tuple(_measure_one(page) for page in job["pages"])}

def assemble(job):
    from drawing_pipeline.evidence import call as evidence_call
    return {**job, "package": evidence_call("evidence.document", job["document_id"], pages=job["pages"], assignment=job.get("assignment"))}


def interpret(job):
    from drawing_pipeline.semantic import call as semantic_call
    log = []
    pages = job.get("pages") or ()
    features = semantic_call(
        "semantic.interpret", job.get("package") or {},
        images=tuple((page.get("page_id"), page.get("image_path")) for page in pages),
        ask=job.get("ask"), plugin=job.get("plugin"), errors=log,
        url=job.get("interpret_url") or "",
    )
    return {**job, "features": features, "interpret_errors": tuple(log)}


def represent(job):
    from drawing_pipeline.ir import call as ir_call
    return {**job, "ir": ir_call("ir.represent", job.get("package") or {}, features=job.get("features") or (), assignment=job.get("assignment"))}


def build(job):
    from drawing_pipeline.cad import call as cad_call
    return {**job, "cad": cad_call("cad.build", job.get("ir") or {}, package=job.get("package") or {})}


def verify(job):
    from drawing_pipeline.cad import call as cad_call
    return {**job, "verify_report": cad_call("cad.validate", job)}
def deliver(job):
    from drawing_pipeline.cad import call as cad_call
    return {**job, **cad_call("cad.deliver", job)}
STAGE_FNS = dict(zip(STAGES, (render, read, measure, assemble, interpret, represent, build, verify, deliver)))

def run(document_id, **job):
    state = {
        "document_id": document_id, "pages": tuple(job.get("pages") or ()), "source": job.get("source"),
        "out_dir": job.get("out_dir"), "readers": job.get("readers"), "assignment": job.get("assignment"),
        "paddle_url": job.get("paddle_url") or "", "uocr_url": job.get("uocr_url") or "",
        "interpret_url": job.get("interpret_url") or "",
        "pdftext": job.get("pdftext") or (), "features": (), "package": None, "ir": None,
        "cad": (), "verify_report": {}, "cam_records": (), "ask": job.get("ask"), "plugin": job.get("plugin"),
        "interpret_errors": (),
    }
    for name in STAGES:
        state = STAGE_FNS[name](state)
    return state


FUNCTIONS = {"pipeline.run": run, **{f"pipeline.{name}": STAGE_FNS[name] for name in STAGES}}
def call(name: str, *args, **kwargs):
    return FUNCTIONS[name](*args, **kwargs)
def _keep_pages(job, pages):
    return {"pages": tuple(_pixels(page) for page in pages), "pdftext": job.get("pdftext") or ()}


def _raster_pages(job, _pages):
    from drawing_pipeline.page_renderer import raster
    source = Path(job["source"])
    result = raster(source, Path(job["out_dir"]))
    return {"pages": tuple(_from_raster(page) for page in result.pages), "pdftext": _PDFTEXT[source.suffix.lower() == ".pdf"](source)}


_RENDER = {True: _keep_pages, False: _raster_pages}
def _extract_pdf(source):
    from drawing_pipeline.ocr.pdftext import extract_runs
    return ocr_call("pdftext", extract_runs(source))
_PDFTEXT = {True: _extract_pdf, False: lambda _source: ()}


def _from_raster(page):
    import cv2
    from drawing_pipeline.preprocess import preprocess
    path = str(page.image_path)
    gray = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    return {
        "page_id": page.page_id, "page_number": page.page_number, "image_path": path,
        "gray": gray, "binary": gray, "rgb": cv2.cvtColor(cv2.imread(path, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB),
        "dpi": page.dpi, "native_dpi_x": page.native_dpi_x, "native_dpi_y": page.native_dpi_y,
        "rotation": page.page_rotate, "page_size": (page.width_px, page.height_px),
        "segments": page.vector_segments, "variants": preprocess(page),
    }


def _pixels(page):
    gray = page.get("gray")
    loaded = {True: lambda: gray, False: lambda: _load(page)}[gray is not None]()
    binary = page.get("binary")
    return {**page, "gray": loaded, "binary": {True: binary, False: loaded}[binary is not None]}


def _load(page):
    path = page.get("image_path")
    import cv2
    return {True: lambda: cv2.imread(str(path), cv2.IMREAD_GRAYSCALE), False: lambda: None}[bool(path)]()


def _read_isolated(page, job):
    boxed = isolate("page", page.get("page_id") or "page", _read_one, page, job)
    ok = boxed["value"] not in (None, ())
    return {True: boxed["value"], False: {**page, "ocr": (), "page_errors": boxed["errors"]}}[ok]


def _read_one(page, job):
    from drawing_pipeline.ocr.intake import read as intake_read
    from drawing_pipeline.evidence.builder import page_role
    body = _READ["ocr" in page](page, job, intake_read)
    return {**body, "page_role": body.get("page_role") or page_role(ocr=body.get("ocr") or ())}


def _pdf_boxes(item, number):
    keep = item.get("page") == number or number is None
    return {True: ({"text": item["text"], "bbox": item["bbox_px"]},), False: ()}[keep]


def _ladder_read(page, job):
    clusters = ocr_call("clusters.ink", page["gray"])
    pdftext = tuple(box for item in (job.get("pdftext") or ()) for box in _pdf_boxes(item, page.get("page_number")))
    regions = ocr_call("regions.form", paddle=page.get("paddle") or (), paddle_en=page.get("paddle_en") or (), uocr=page.get("uocr") or (), clusters=clusters, pdftext=pdftext)
    pair = _PAIR[job.get("readers") is not None](job, page)
    ladder = ocr_call("refiner.run_ladder", regions, read_page=pair[0], read_sheet=pair[1], variants=page.get("variants"), clusters=clusters)
    return {**page, "ocr": tuple(_ocr_row(region, row) for region, row in zip(regions, ladder))}


_READ = {True: lambda page, _job, _intake: page, False: lambda page, job, intake: intake(page, job, call=ocr_call, refine=_ladder_read)}
def _given_readers(job, _page):
    given = job["readers"]
    return (given["read_page"], given["read_sheet"])
def _live_readers(job, page):
    live = ocr_call("live.readers", page, paddle_url=job.get("paddle_url") or "", uocr_url=job.get("uocr_url") or "")
    return (live.read_page, live.read_sheet)
_PAIR = {True: _given_readers, False: _live_readers}


def _ocr_row(region, row):
    settled = ocr_call("consensus.settle", row["readings"])
    folded = ocr_call("normalize", settled.get("text") or "")
    return {
        "id": region["id"], "text": settled.get("text") or "", "original_text": settled.get("text") or "",
        "normalized_text": folded["normalized_text"], "language": folded.get("language"), "bbox": region["final_bbox"],
        "consensus": settled.get("consensus"), "agreement": settled.get("agreement"), "iterations": settled.get("treatments_run"),
    }


SKIP_MEASURE = frozenset({"cam_screenshot"})
def _skip_measure(page):
    from drawing_pipeline.geometry.page import empty
    return {**page, "measure": empty()}
def _run_measure(page):
    from drawing_pipeline.geometry import call as geometry_call
    existing = page.get("measure")
    binary = page.get("binary")
    ink = {True: binary, False: page.get("gray")}[binary is not None]
    pool = {
        True: lambda: existing,
        False: lambda: geometry_call(
            "page.measure", gray=page.get("gray"), binary=ink, rgb=page.get("rgb"),
            ocr_regions=page.get("ocr") or page.get("ocr_regions") or (),
            segments=page.get("segments") or (), spans=page.get("spans") or (),
            leaders=page.get("leaders") or (), frames=page.get("frames") or (),
            dpi=page.get("dpi") or 200.0,
        ),
    }[existing is not None]()
    return {**page, "measure": pool}
_MEASURE_PAGE = {True: _skip_measure, False: _run_measure}
def _measure_one(page):
    return _MEASURE_PAGE[page.get("page_role") in SKIP_MEASURE](page)


__all__ = ["FUNCTIONS", "STAGES", "call", "run"]
