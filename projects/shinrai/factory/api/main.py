"""FACTORY API — sketch upload → SketchIR → OpenSCAD → preview (:8420).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

import httpx
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

# Vision lives in sibling directory per plan layout.
_VISION_ROOT = Path(__file__).resolve().parent.parent / "vision"
if str(_VISION_ROOT) not in sys.path:
    sys.path.insert(0, str(_VISION_ROOT))

from extract_sketch import extract_sketch_ir  # noqa: E402
from extract_hybrid import extract_sketch_hybrid, extract_sketch_hybrid_verified  # noqa: E402

from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.spec_text import build_spec_text
from fastapi import Header

app = FastAPI(title="FACTORY API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("FACTORY_CORS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = Path(os.environ.get("FACTORY_DATA_DIR", "/tmp/factory-jobs"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
RENDER_URL = os.environ.get("FACTORY_RENDER_URL", "http://127.0.0.1:8421").rstrip("/")
INGEST_URL = os.environ.get("FACTORY_INGEST_URL", "http://127.0.0.1:8209").rstrip("/")
GENIUS_URL = os.environ.get("FACTORY_GENIUS_URL", os.environ.get("SHINRAI_GENIUS_URL", "http://127.0.0.1:8090/v1"))
FACTORY_VERIFY_REDO = os.environ.get("FACTORY_VERIFY_REDO", "1") == "1"
FACTORY_VERIFY_MAX_REDO = int(os.environ.get("FACTORY_VERIFY_MAX_REDO", "1"))
MAX_UPLOAD = int(os.environ.get("FACTORY_MAX_UPLOAD", str(10 * 1024 * 1024)))


class JobStatus(str, Enum):
    PENDING = "pending"
    EXTRACTING = "extracting"
    NEEDS_CLARIFY = "needs_clarify"
    EMITTING = "emitting"
    RENDERING = "rendering"
    READY = "ready"
    FAILED = "failed"


class JobRecord(BaseModel):
    id: str
    status: JobStatus
    created_at: str
    updated_at: str
    # Owning namespace (tenant) — set at creation from the X-Shinrai-Tenant header
    # the Core BE binds from the verified principal. Every read/patch is checked
    # against this so one factory tenant can never read another's job (IDOR wall).
    tenant_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    clarify: list[dict[str, Any]] = Field(default_factory=list)
    ir: dict[str, Any] | None = None
    scad: str | None = None
    render_job_id: str | None = None
    source_filename: str | None = None
    tolerance: list[dict[str, Any]] | None = None
    verify_report: dict[str, Any] | None = None
    spec_text: dict[str, str] | None = None
    email_context: str | None = None


async def _finalize_job_from_ir(job: JobRecord, job_dir: Path, ir_dict: dict[str, Any]) -> JSONResponse:
    """Validate IR, emit SCAD, render preview; mutate job in place."""
    await _finalize_job_from_ir_inplace(job, job_dir, ir_dict)
    if job.status == JobStatus.NEEDS_CLARIFY:
        return JSONResponse(status_code=422, content=job.model_dump())
    if job.status == JobStatus.FAILED:
        return JSONResponse(status_code=400, content=job.model_dump())
    return JSONResponse(content=job.model_dump())


async def _finalize_job_from_ir_inplace(job: JobRecord, job_dir: Path, ir_dict: dict[str, Any]) -> None:
    """Validate IR, emit SCAD, render preview; mutate + persist job."""
    result = parse_sketch_ir(ir_dict)
    if not result.ok:
        job.status = JobStatus.NEEDS_CLARIFY if result.clarify else JobStatus.FAILED
        job.errors = result.errors
        job.clarify = [c.model_dump() for c in result.clarify]
        job.tolerance = None
        if result.ir:
            job.ir = result.ir.model_dump()
        _save_job(job)
        return

    assert result.ir is not None
    job.ir = result.ir.model_dump()
    job.clarify = []
    job.tolerance = build_tolerance_report(result.ir)
    ctx = job.email_context or ""
    job.spec_text = build_spec_text(result.ir, email_context=ctx, locale="ja")
    job.status = JobStatus.EMITTING
    _save_job(job)

    scad = emit_openscad(result.ir)
    job.scad = scad
    (job_dir / "model.scad").write_text(scad, encoding="utf-8")
    (job_dir / "ir.json").write_text(json.dumps(job.ir, indent=2), encoding="utf-8")

    job.status = JobStatus.RENDERING
    _save_job(job)
    preview_path = job_dir / "preview.png"
    if preview_path.exists():
        preview_path.unlink()
    try:
        render_info = await _render_scad(scad, include_stl=True)
        job.render_job_id = render_info.get("job_id")
        job.errors = []
    except Exception as exc:  # noqa: BLE001
        job.errors = [f"preview_unavailable: {exc}"]

    job.status = JobStatus.READY
    _save_job(job)


def _apply_extraction_result(job: JobRecord, result: Any) -> None:
    """Persist hybrid extraction outcome (clarify, fail, or ready for finalize)."""
    if not result.ok:
        job.status = JobStatus.NEEDS_CLARIFY if result.clarify else JobStatus.FAILED
        job.errors = result.errors
        job.clarify = [c.model_dump() for c in result.clarify]
        if result.ir:
            job.ir = result.ir.model_dump()
            meta = result.ir.metadata or {}
            if isinstance(meta, dict) and meta.get("verify_report"):
                job.verify_report = meta["verify_report"]
            ctx = job.email_context or ""
            job.spec_text = build_spec_text(result.ir, email_context=ctx, locale="ja")
        _save_job(job)
        return
    assert result.ir is not None
    job.ir = result.ir.model_dump()


def _image_path_for_job(job_dir: Path, filename: str | None) -> Path:
    candidate = job_dir / (filename or "sketch.png")
    if candidate.exists():
        return candidate
    for path in job_dir.iterdir():
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            return path
    raise FileNotFoundError("sketch image missing for job")


async def _run_upload_pipeline(job_id: str, tenant_id: str, product: str) -> None:
    """Background: OCR + vision extract → verify/redo → finalize or clarify."""
    job = _load_job(job_id)
    job_dir = _job_path(job_id)
    try:
        image_path = _image_path_for_job(job_dir, job.source_filename)
        if FACTORY_VERIFY_REDO:
            result = await extract_sketch_hybrid_verified(
                image_path,
                tenant_id=tenant_id,
                product=product,
                genius_url=GENIUS_URL,
                ingest_url=INGEST_URL,
                max_redo=FACTORY_VERIFY_MAX_REDO,
            )
        else:
            result = await extract_sketch_hybrid(
                image_path,
                tenant_id=tenant_id,
                product=product,
                genius_url=GENIUS_URL,
                ingest_url=INGEST_URL,
            )
        if result.ir:
            meta = result.ir.metadata or {}
            if isinstance(meta, dict) and meta.get("verify_report"):
                job.verify_report = meta["verify_report"]
        if not result.ok:
            _apply_extraction_result(job, result)
            return
        await _finalize_job_from_ir_inplace(job, job_dir, result.ir.model_dump())
    except Exception as exc:  # noqa: BLE001
        job.status = JobStatus.FAILED
        job.errors = [f"pipeline_failed: {exc}"]
        _save_job(job)


def _job_path(job_id: str) -> Path:
    return DATA_DIR / job_id


_JOB_ID_RE = __import__("re").compile(r"^[0-9a-f]{32}$")


def _load_job(job_id: str, tenant_id: str | None = None) -> JobRecord:
    # job_id is a server-minted uuid4 hex; reject anything else so it can never
    # escape DATA_DIR via a crafted path segment.
    if not _JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="invalid job id")
    path = _job_path(job_id) / "job.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="job not found")
    job = JobRecord.model_validate_json(path.read_text())
    # Tenant wall: when the caller presents a tenant (Core BE always does), it
    # must match the job's owner. A mismatch is a 404 (never reveal existence).
    if tenant_id is not None and job.tenant_id is not None and job.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="job not found")
    return job


def _save_job(job: JobRecord) -> None:
    d = _job_path(job.id)
    d.mkdir(parents=True, exist_ok=True)
    job.updated_at = datetime.now(timezone.utc).isoformat()
    (_job_path(job.id) / "job.json").write_text(job.model_dump_json(indent=2))


async def _render_scad(scad: str, *, include_stl: bool = False) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{RENDER_URL}/render",
            json={"scad": scad, "include_stl": include_stl},
        )
        if resp.status_code >= 400:
            raise RuntimeError(resp.text)
        return resp.json()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/jobs")
async def create_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    x_shinrai_tenant: str = Header(default="factory-local"),
    x_shinrai_product: str = Header(default="factory"),
) -> JSONResponse:
    """Upload sketch — returns 202 immediately; pipeline runs in background."""
    job_id = uuid.uuid4().hex
    job_dir = _job_path(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)

    job = JobRecord(
        id=job_id,
        status=JobStatus.PENDING,
        created_at=datetime.now(timezone.utc).isoformat(),
        updated_at=datetime.now(timezone.utc).isoformat(),
        source_filename=file.filename,
        tenant_id=x_shinrai_tenant,
    )
    _save_job(job)

    content = await file.read()
    if len(content) > MAX_UPLOAD:
        job.status = JobStatus.FAILED
        job.errors = ["upload_too_large"]
        _save_job(job)
        raise HTTPException(status_code=413, detail="upload too large")

    image_path = job_dir / (file.filename or "sketch.png")
    image_path.write_bytes(content)

    job.status = JobStatus.EXTRACTING
    _save_job(job)
    background_tasks.add_task(_run_upload_pipeline, job_id, x_shinrai_tenant, x_shinrai_product)
    return JSONResponse(status_code=202, content=job.model_dump())


@app.patch("/jobs/{job_id}/ir")
async def update_job_ir(
    job_id: str,
    body: dict[str, Any],
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """Operator clarify round-trip — patch SketchIR and re-emit + render."""
    job = _load_job(job_id, x_shinrai_tenant)
    job_dir = _job_path(job_id)
    return await _finalize_job_from_ir(job, job_dir, body)


@app.post("/jobs/from-ir")
async def create_job_from_ir(
    body: dict[str, Any],
    x_shinrai_tenant: str = Header(default="factory-local"),
) -> JSONResponse:
    """Create job from validated SketchIR JSON (no vision)."""
    job_id = uuid.uuid4().hex
    job_dir = _job_path(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    job = JobRecord(
        id=job_id,
        status=JobStatus.PENDING,
        created_at=datetime.now(timezone.utc).isoformat(),
        updated_at=datetime.now(timezone.utc).isoformat(),
        tenant_id=x_shinrai_tenant,
    )
    return await _finalize_job_from_ir(job, job_dir, body)


@app.get("/jobs/{job_id}")
def get_job(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> JobRecord:
    return _load_job(job_id, x_shinrai_tenant)


@app.get("/jobs/{job_id}/scad")
def get_scad(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> PlainTextResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    if not job.scad:
        path = _job_path(job_id) / "model.scad"
        if path.exists():
            return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="text/plain")
        raise HTTPException(status_code=404, detail="scad not ready")
    return PlainTextResponse(job.scad, media_type="text/plain")


@app.get("/jobs/{job_id}/ir")
def get_ir(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> JSONResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    if not job.ir:
        raise HTTPException(status_code=404, detail="ir not found")
    return JSONResponse(job.ir)


@app.get("/jobs/{job_id}/preview")
async def get_preview(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> FileResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    local = _job_path(job_id) / "preview.png"
    if local.exists():
        return FileResponse(local, media_type="image/png")
    if not job.render_job_id:
        raise HTTPException(status_code=404, detail="preview not ready")
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.get(f"{RENDER_URL}/preview/{job.render_job_id}")
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail="render sidecar preview failed")
        local.write_bytes(resp.content)
    return FileResponse(local, media_type="image/png")
