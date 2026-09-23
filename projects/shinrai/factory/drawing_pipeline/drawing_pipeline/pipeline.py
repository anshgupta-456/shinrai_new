"""Spec §5 / #10 — ten named stages, one funnel. Absence is an empty collection.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from pathlib import Path

from drawing_pipeline.ocr import call as ocr_call
from drawing_pipeline.runtime.isolate import isolate, staged

STAGES = ("render", "read", "measure", "assemble", "interpret", "bind", "represent", "build", "verify", "deliver")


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


def bind(job):
    """A read number meets a measured span — see `bind/resolve.py`."""
    from drawing_pipeline.bind import call as bind_call
    bound = bind_call("bind.resolve", job.get("package") or {}, features=job.get("features") or ())
    return {**job, "package": bound["package"], "features": bound["features"],
            "bind_report": bound["report"], "bind_defects": bound["defects"]}

def represent(job):
    from drawing_pipeline.ir import call as ir_call
    return {**job, "ir": ir_call("ir.represent", job.get("package") or {}, features=job.get("features") or (), assignment=job.get("assignment"))}


def build(job):
    from drawing_pipeline.cad import call as cad_call
    return {**job, "cad": cad_call("cad.build", job.get("ir") or {}, package=job.get("package") or {})}


def verify(job):
    """Judge, repair, rebuild, judge again — see `cad/repair.py`."""
    from drawing_pipeline.cad import call as cad_call
    return {**job, **cad_call("cad.verify_and_repair", job)}
def deliver(job):
    from drawing_pipeline.cad import call as cad_call
    return {**job, **cad_call("cad.deliver", job)}
STAGE_FNS = dict(zip(STAGES, (render, read, measure, assemble, interpret, bind, represent, build, verify, deliver)))

def run(document_id, **job):
    state = {
        "document_id": document_id, "pages": tuple(job.get("pages") or ()), "source": job.get("source"),
        "out_dir": job.get("out_dir"), "readers": job.get("readers"), "assignment": job.get("assignment"),
        "paddle_url": job.get("paddle_url") or "", "uocr_url": job.get("uocr_url") or "",
        "interpret_url": job.get("interpret_url") or "", "read_cache_dir": job.get("read_cache_dir") or "",
        "pdftext": job.get("pdftext") or (), "features": (), "package": None, "ir": None, "bind_report": (),
        "cad": (), "verify_report": {}, "cam_records": (), "ask": job.get("ask"), "plugin": job.get("plugin"),
        "interpret_errors": (), "stage_errors": (),
    }
    for name in STAGES:
        state = staged(name, STAGE_FNS[name], state)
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
    from drawing_pipeline.preprocess import preprocess
    from drawing_pipeline.runtime.images import read_gray, read_rgb
    path = str(page.image_path)
    gray = read_gray(path)
    return {
        "page_id": page.page_id, "page_number": page.page_number, "image_path": path,
        "gray": gray, "binary": gray, "rgb": read_rgb(path),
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
    from drawing_pipeline.runtime.images import read_gray
    path = page.get("image_path")
    return {True: lambda: read_gray(path), False: lambda: None}[bool(path)]()


def _read_isolated(page, job):
    boxed = isolate("page", page.get("page_id") or "page", _read_one, page, job)
    ok = boxed["value"] not in (None, ())
    return {True: boxed["value"], False: {**page, "ocr": (), "page_errors": boxed["errors"]}}[ok]


def _read_one(page, job):
    from drawing_pipeline.ocr.intake import read as intake_read
    from drawing_pipeline.evidence.builder import page_role
    body = ocr_call("read.cached", page, job, lambda: _READ["ocr" in page](page, job, intake_read))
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
    """Settled if the ladder settled, else the page read — `prefer_settled`."""
    settled = ocr_call("consensus.settle", row["readings"])
    text, source = ocr_call("consensus.prefer_settled", settled, region)
    folded = ocr_call("normalize", text)
    return {
        "id": region["id"], "text": text, "original_text": text,
        "normalized_text": folded["normalized_text"], "language": folded.get("language"), "bbox": region["final_bbox"],
        "consensus": settled.get("consensus"), "agreement": settled.get("agreement"), "iterations": settled.get("treatments_run"),
        "text_source": source,
    }


def _measure_one(page):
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


__all__ = ["FUNCTIONS", "STAGES", "call", "run"]
