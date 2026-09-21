"""FACTORY CAD sidecar :8420. drawing_pipeline is the only mode in this tree.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from drawing_pipeline import corpus
from drawing_pipeline.job import run_file

HOST = os.environ.get("FACTORY_BIND", "0.0.0.0")
PORT = int(os.environ.get("FACTORY_PORT", "8420"))
DATA = Path(os.environ.get("FACTORY_DATA_DIR") or str(Path.cwd() / "jobs"))
SAMPLES = Path(os.environ.get("FACTORY_SAMPLES_DIR") or "")
TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".step": "application/step",
    ".stp": "application/step",
    ".stl": "model/stl",
    ".dxf": "image/vnd.dxf",
    ".svg": "image/svg+xml",
    ".json": "application/json",
}


def make_server(host="127.0.0.1", port=0, data_dir=None):
    dest = Path(data_dir) if data_dir is not None else DATA
    dest.mkdir(parents=True, exist_ok=True)
    globals()["DATA"] = dest
    _reap_interrupted(dest)
    return ThreadingHTTPServer((host, port), Handler)


def _reap_interrupted(root):
    # Workers are daemon threads of THIS process, so at startup nothing can be extracting.
    # A record that still says so lost its worker to a restart; left alone, the Sketch
    # page polls it for the full 30-minute pipeline timeout.
    stale = tuple(p.parent for p in root.glob("*/job.json") if _load_job(p.parent).get("status") == "extracting")
    for dest in stale:
        _write_job(dest, {**_load_job(dest), "id": dest.name, "status": "failed", "pipeline": "drawing_pipeline", "errors": ["interrupted: the CAD service restarted during extraction"]})
    return len(stale)


def serve(host=HOST, port=PORT, data_dir=None):
    httpd = make_server(host, port, data_dir)
    httpd.serve_forever()
    return httpd


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys_stderr = __import__("sys").stderr
        sys_stderr.write("[factory] " + (fmt % args) + "\n")

    def do_GET(self):
        GET.get(self._route(), _missing)(self)

    def do_POST(self):
        POST.get(self._route(), _missing)(self)

    def _route(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        known = {True: GET, False: POST}[self.command == "GET"]
        return {True: path, False: _wildcard(path, known)}[path in known]


def _wildcard(path, table):
    parts = path.strip("/").split("/")
    jobs = len(parts) >= 2 and parts[0] == "jobs"
    # /samples/<id>/job, /corpus/<slug>/job, /corpus/<slug>/source
    keyed = len(parts) == 3 and parts[0] in ("samples", "corpus")
    return {
        True: lambda: "/jobs/{id}" + {True: lambda: "/" + parts[2], False: lambda: ""}[len(parts) > 2](),
        False: lambda: {True: lambda: f"/{parts[0]}/{{id}}/{parts[-1]}", False: lambda: path}[keyed](),
    }[jobs]()


def _health(handler):
    _json(handler, 200, {"status": "ok", "pipeline": "drawing_pipeline", "pipeline_mode": "drawing_pipeline"})


def _new_job_id():
    # Core BE validJobId is ^[0-9a-f]{32}$ — a 12-char slice is 400 "invalid job id".
    return uuid.uuid4().hex


def _create(handler):
    filename, blob = _upload(handler)
    job_id = _new_job_id()
    dest = DATA / job_id
    dest.mkdir(parents=True, exist_ok=True)
    suffix = _source_suffix(filename, blob)
    source = dest / f"upload{suffix}"
    source.write_bytes(blob)
    _write_job(dest, {"id": job_id, "status": "extracting", "pipeline": "drawing_pipeline", "source_filename": filename})
    threading.Thread(target=_run, args=(job_id, source, dest), daemon=True).start()
    _json(handler, 202, {"id": job_id, "status": "extracting"})


def _run(job_id, source, dest):
    try:
        out = run_file(source, dest, document_id=job_id)
        record = _record(job_id, dest, out)
        _write_job(dest, record)
    except Exception as exc:
        _write_job(dest, {"id": job_id, "status": "failed", "errors": [str(exc)], "pipeline": "drawing_pipeline"})


def _job(handler):
    job_id = _id_of(handler.path, 1)
    dest = DATA / job_id
    missing = not (dest / "job.json").exists()
    return {True: lambda: _json(handler, 404, {"error": "not_found"}), False: lambda: _json(handler, 200, _load_job(dest))}[missing]()


def _artifact(handler):
    job_id = _id_of(handler.path, 1)
    name = _id_of(handler.path, 2)
    dest = DATA / job_id
    path = ARTIFACTS.get(name, lambda _d: None)(dest)
    missing = path is None or not path.exists()
    return {True: lambda: _json(handler, 404, {"error": "not_found"}), False: lambda: _bytes(handler, path)}[missing]()


def _samples(handler):
    rows = tuple(_sample_row(path) for path in _sample_files())
    _json(handler, 200, {"samples": list(rows)})


def _sample_job(handler):
    name = _id_of(handler.path, 1)
    matches = tuple(path for path in _sample_files() if path.stem == name)
    missing = len(matches) == 0
    return {True: lambda: _json(handler, 404, {"error": "not_found"}), False: lambda: _start_sample(handler, matches[0])}[missing]()


def _sample_image(handler):
    # The Sketch page shows the sample it is about to run. Without this route the page
    # throws "factory sample image 404" and the run never starts.
    name = _id_of(handler.path, 1)
    matches = tuple(path for path in _sample_files() if path.stem == name)
    missing = len(matches) == 0
    return {True: lambda: _json(handler, 404, {"error": "not_found"}), False: lambda: _bytes(handler, matches[0])}[missing]()


def _start_sample(handler, path):
    job_id = _new_job_id()
    dest = DATA / job_id
    dest.mkdir(parents=True, exist_ok=True)
    # Write "extracting" BEFORE the worker starts (as _create does): a job that ends
    # fast would otherwise have its final record overwritten and poll forever.
    _write_job(dest, {"id": job_id, "status": "extracting", "pipeline": "drawing_pipeline", "source_filename": path.name})
    threading.Thread(target=_run, args=(job_id, path, dest), daemon=True).start()
    _json(handler, 202, {"id": job_id, "status": "extracting"})


def _corpus(handler):
    _json(handler, 200, corpus.payload())


def _corpus_job(handler):
    row = corpus.find(_id_of(handler.path, 1))
    return {True: lambda: _json(handler, 404, {"error": "not_found"}), False: lambda: _start_sample(handler, row["path"])}[row is None]()


def _corpus_source(handler):
    row = corpus.find(_id_of(handler.path, 1))
    return {True: lambda: _json(handler, 404, {"error": "not_found"}), False: lambda: _bytes(handler, row["path"])}[row is None]()


def _missing(handler):
    _json(handler, 404, {"error": "not_found"})


GET = {
    "/health": _health,
    "/jobs/{id}": _job,
    "/jobs/{id}/ir": _artifact,
    "/jobs/{id}/step": _artifact,
    "/jobs/{id}/stl": _artifact,
    "/jobs/{id}/dxf": _artifact,
    "/jobs/{id}/preview": _artifact,
    "/jobs/{id}/source": _artifact,
    "/jobs/{id}/drawing": _artifact,
    "/samples": _samples,
    "/samples/{id}/image": _sample_image,
    "/corpus": _corpus,
    "/corpus/{id}/source": _corpus_source,
}
POST = {
    "/jobs": _create,
    "/samples/{id}/job": _sample_job,
    "/corpus/{id}/job": _corpus_job,
}
GET["/"] = _health
POST["/"] = _missing
GET["/jobs/{id}/parts"] = _artifact


def _id_of(path, index):
    return unquote(urlparse(path).path.strip("/").split("/")[index])


def _upload(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    body = handler.rfile.read(length)
    ctype = handler.headers.get("Content-Type") or ""
    return {True: lambda: _parse_multipart(ctype, body), False: lambda: ("sketch.png", body)}["multipart/form-data" in ctype]()


def _parse_multipart(ctype, body):
    boundary = _boundary(ctype)
    chunks = body.split(b"--" + boundary.encode())
    files = tuple(_part_file(chunk) for chunk in chunks)
    picked = tuple(item for item in files if item)
    return (picked + (("sketch.png", body),))[0]


def _boundary(ctype):
    token = tuple(part.strip() for part in ctype.split(";") if "boundary=" in part)
    raw = (token + ("boundary=",))[0]
    return raw.split("=", 1)[1].strip().strip('"')


def _part_file(chunk):
    header, sep, rest = chunk.partition(b"\r\n\r\n")
    named = b"filename=" in header
    name = _header_name(header)
    payload = rest.rsplit(b"\r\n", 1)[0]
    return {True: lambda: (name, payload), False: lambda: None}[named and bool(sep)]()


def _header_name(header):
    text = header.decode("utf-8", "replace")
    token = tuple(part for part in text.replace("'", '"').split("filename=") if part != text)
    raw = (token + ('"sketch.png"',))[0]
    return raw.split('"', 2)[1] if '"' in raw else "sketch.png"


def _source_suffix(filename, blob):
    named = Path(filename).suffix.lower()
    return {True: lambda: ".pdf", False: lambda: named or ".png"}[blob[:5] == b"%PDF-"]()


def _job_status(out):
    ready = bool(
        out.get("quote_ready")
        or out.get("readiness") == "quote_ready"
        or (out.get("verify_report") or {}).get("quote_ready")
    )
    return {True: "ready", False: "needs_clarify"}[ready]


def _public_ir(ir):
    body = ir if isinstance(ir, dict) else {}
    drop = frozenset({"near", "inside"})
    feats = tuple(
        item
        for item in (body.get("features") or ())
        if isinstance(item, dict) and item.get("feature_type") not in drop
    )
    rels = tuple(
        item
        for item in (body.get("relationships") or ())
        if isinstance(item, dict) and item.get("type") not in drop
    )
    return {
        "features": feats,
        "dimensions": tuple(body.get("dimensions") or ()),
        "relationships": rels,
        "constraints": (),
        "feature_count": len(feats),
    }


def _record(job_id, dest, out):
    report = out.get("verify_report") or {}
    step = (dest / "model.step").exists()
    stl = (dest / "model.stl").exists()
    dxf = (dest / "flat.dxf").exists()
    ready = _job_status(out) == "ready"
    return {
        "id": job_id,
        "status": _job_status(out),
        "pipeline": "drawing_pipeline",
        "pipeline_mode": "drawing_pipeline",
        "readiness": {True: "quote_ready", False: "review_required"}[ready],
        "quote_ready": ready,
        "verify_report": report,
        "ir": _public_ir(out.get("ir")),
        "cam_records": out.get("cam_records"),
        "artifact_state": {"step": step, "stl": stl, "dxf": dxf, "scad": False},
        "step_available": step,
        "dxf_available": dxf,
        "errors": list(out.get("interpret_errors") or ()),
        "source_filename": next((p.name for p in dest.glob("source.*")), None),
    }


def _write_job(dest, record):
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / "job.json"
    tmp = dest / f".job.{uuid.uuid4().hex}.tmp"
    tmp.write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    last = None
    for _ in range(40):
        try:
            tmp.replace(path)
            return
        except PermissionError as exc:
            last = exc
            time.sleep(0.05)
    tmp.unlink(missing_ok=True)
    raise last


def _load_job(dest):
    path = dest / "job.json"
    for _ in range(20):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {"id": dest.name, "status": "extracting", "pipeline": "drawing_pipeline"}
        except PermissionError:
            time.sleep(0.05)
    return {"id": dest.name, "status": "extracting", "pipeline": "drawing_pipeline"}


def _bytes(handler, path):
    blob = path.read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", TYPES.get(path.suffix.lower(), "application/octet-stream"))
    handler.send_header("Content-Length", str(len(blob)))
    handler.end_headers()
    handler.wfile.write(blob)


def _json(handler, status, payload):
    blob = json.dumps(payload, default=str).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(blob)))
    handler.end_headers()
    handler.wfile.write(blob)


def _pick_step(dest):
    return dest / "model.step"


def _pick_stl(dest):
    return dest / "model.stl"


def _pick_dxf(dest):
    return dest / "flat.dxf"


def _pick_preview(dest):
    return dest / "preview.png"


def _pick_ir(dest):
    return dest / "ir.json"


def _pick_drawing(dest):
    return dest / "drawing.svg"


def _pick_parts(dest):
    return dest / "parts.json"


def _pick_source(dest):
    matches = tuple(dest.glob("source.*")) + tuple(dest.glob("upload.*"))
    return (matches + (None,))[0]


ARTIFACTS = {
    "ir": _pick_ir,
    "step": _pick_step,
    "stl": _pick_stl,
    "dxf": _pick_dxf,
    "preview": _pick_preview,
    "source": _pick_source,
    "drawing": _pick_drawing,
    "parts": _pick_parts,
}


def _sample_files():
    root = SAMPLES if str(SAMPLES) else Path(__file__).resolve().parents[3] / "frontend" / "public" / "factory" / "samples"
    present = root.is_dir()
    return {True: lambda: tuple(sorted(p for p in root.iterdir() if p.suffix.lower() in TYPES)), False: lambda: ()}[present]()


def _sample_row(path):
    return {"id": path.stem, "title_en": path.stem, "title_ja": path.stem, "ocr_labels": []}


if __name__ == "__main__":
    DATA.mkdir(parents=True, exist_ok=True)
    serve()
