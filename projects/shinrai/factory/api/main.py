"""FACTORY API — sketch upload → SketchIR → OpenSCAD → preview (:8420).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import asyncio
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
_ADAPTERS_ROOT = Path(__file__).resolve().parent.parent / "adapters"
if str(_VISION_ROOT) not in sys.path:
    sys.path.insert(0, str(_VISION_ROOT))
if str(_ADAPTERS_ROOT) not in sys.path:
    sys.path.insert(0, str(_ADAPTERS_ROOT))

from compile_verify import compile_verify  # noqa: E402
from extract_sketch import extract_sketch_ir  # noqa: E402
from factory_pipeline import run_factory_fugu_pipeline  # noqa: E402
from mesh_preview import request_mesh_preview  # noqa: E402

from factory_kernel.clarify_policy import is_blocking
from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_dxf import emit_dxf
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.instruct import plan_instruction
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.spec_text import build_spec_text
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir
from fastapi import Header

from samples import (  # noqa: E402
    SAMPLE_ID_RE,
    get_sample,
    list_samples_payload,
    load_sample_ir,
    stage_sample_source,
)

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
COMPILE_URL = os.environ.get("FACTORY_COMPILE_URL", "http://127.0.0.1:8422").rstrip("/")
COMPILE_ENABLED = os.environ.get("FACTORY_COMPILE_ENABLED", "1").strip() not in ("0", "false", "no")
INGEST_URL = os.environ.get("FACTORY_INGEST_URL", "http://127.0.0.1:8209").rstrip("/")
GENIUS_URL = os.environ.get("FACTORY_GENIUS_URL", os.environ.get("SHINRAI_GENIUS_URL", "http://127.0.0.1:8090/v1"))
MESH_URL = os.environ.get("FACTORY_MESH_URL", "").strip().rstrip("/")
FACTORY_MESH_ENABLED = bool(MESH_URL)
MAX_UPLOAD = int(os.environ.get("FACTORY_MAX_UPLOAD", str(10 * 1024 * 1024)))
PIPELINE_TIMEOUT_S = float(os.environ.get("FACTORY_PIPELINE_TIMEOUT", "1800"))
_PIXELRAG_MAX_PAGES = int(os.environ.get("FACTORY_PIXELRAG_MAX_PAGES", "20"))
FACTORY_MAX_SKETCH_PAGES = int(
    os.environ.get("FACTORY_MAX_SKETCH_PAGES", str(_PIXELRAG_MAX_PAGES))
)
FACTORY_SKETCH_RENDER_DPI = int(os.environ.get("FACTORY_SKETCH_RENDER_DPI", "200"))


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
    cadquery: str | None = None
    render_job_id: str | None = None
    compile_job_id: str | None = None
    step_available: bool = False
    dxf_available: bool = False
    source_filename: str | None = None
    tolerance: list[dict[str, Any]] | None = None
    verify_report: dict[str, Any] | None = None
    spec_text: dict[str, str] | None = None
    email_context: str | None = None
    mesh_available: bool = False
    doc_lane: str | None = None
    doc_pages: int | None = None
    doc_chars: int | None = None


def _doc_provenance_from_ir(ir_dict: dict[str, Any] | None) -> dict[str, Any]:
    if not ir_dict:
        return {}
    meta = ir_dict.get("metadata")
    if not isinstance(meta, dict):
        return {}
    out: dict[str, Any] = {}
    fugu = meta.get("fugu")
    if isinstance(fugu, dict) and fugu.get("doc_lane"):
        out["doc_lane"] = str(fugu["doc_lane"])
    doc = meta.get("doc_markdown")
    if isinstance(doc, dict):
        out.update({k: v for k, v in doc.items() if k in ("lane", "page_count", "baseline_chars", "fused_pages")})
        if doc.get("lane") and "doc_lane" not in out:
            out["doc_lane"] = str(doc["lane"])
    if meta.get("doc_markdown_lane"):
        out.setdefault("doc_lane", str(meta["doc_markdown_lane"]))
    return out


def _apply_doc_provenance(job: JobRecord, ir_dict: dict[str, Any] | None) -> None:
    prov = _doc_provenance_from_ir(ir_dict)
    if not prov:
        return
    job.doc_lane = str(prov.get("doc_lane") or prov.get("lane") or "") or None
    pc = prov.get("page_count")
    job.doc_pages = int(pc) if pc is not None else None
    bc = prov.get("baseline_chars") or prov.get("doc_chars")
    job.doc_chars = int(bc) if bc is not None else None


async def _finalize_job_from_ir(job: JobRecord, job_dir: Path, ir_dict: dict[str, Any]) -> JSONResponse:
    """Validate IR, emit SCAD, render preview; mutate job in place."""
    await _finalize_job_from_ir_inplace(job, job_dir, ir_dict)
    if job.status == JobStatus.NEEDS_CLARIFY:
        return JSONResponse(status_code=422, content=job.model_dump())
    if job.status == JobStatus.FAILED:
        return JSONResponse(status_code=400, content=job.model_dump())
    return JSONResponse(content=job.model_dump())


def _hero_vision_image(vision_images: list[Path], ir_dict: dict[str, Any] | None) -> Path | None:
    if not vision_images:
        return None
    if ir_dict:
        meta = ir_dict.get("metadata") or {}
        if isinstance(meta, dict):
            page = meta.get("designer_hero_page")
            if page is None and isinstance(meta.get("designer_brief"), dict):
                page = meta["designer_brief"].get("primary_geometry_page")
            try:
                idx = int(page) - 1
                if 0 <= idx < len(vision_images):
                    return vision_images[idx]
            except (TypeError, ValueError):
                pass
    return vision_images[0]


async def _try_mesh_preview(job: JobRecord, job_dir: Path, vision_image: Path | None) -> None:
    """Optional TRELLIS GLB reference mesh (P8.5). Fail-soft; never blocks job status."""
    if not FACTORY_MESH_ENABLED or not vision_image or not vision_image.is_file():
        return
    glb_path = job_dir / "preview_mesh.glb"
    result = await request_mesh_preview(vision_image, out_glb=glb_path)
    if result.get("ok"):
        job.mesh_available = True
        job.errors = [e for e in (job.errors or []) if not e.startswith("mesh_preview_")]
        print(f"[factory] job={job.id} mesh preview OK ({glb_path.stat().st_size} bytes)", flush=True)
    else:
        job.mesh_available = False
        note = str(result.get("stderr") or "mesh_preview_failed")
        job.errors = list(job.errors or [])
        if not any(e.startswith("mesh_preview_") for e in job.errors):
            job.errors.append(note if note.startswith("mesh_preview_") else f"mesh_preview_unavailable: {note}")
        print(f"[factory] job={job.id} mesh skipped: {note[:120]}", flush=True)
    _save_job(job)


def _ocr_text_from_ir_meta(meta: dict[str, Any] | None) -> str:
    if not isinstance(meta, dict):
        return ""
    for key in ("ocr_text", "document_context_text"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _refresh_verify_on_operator_ir(ir_dict: dict[str, Any]) -> dict[str, Any]:
    """Re-run verify on operator-submitted IR; never trust a stale verify_report.

    Generate design PATCHes used to merge the previous failed verify_report into
    metadata, so even a corrected plate kept returning needs_clarify / 422 with
    empty clarify — looking like a dead button in the UI.

    When metadata.operator_confirmed is set (Confirm extracted / Generate after
    review), underfit/false-family gates soften to warnings so a best-estimate
    solid can emit. holes_off_plate / emit failures stay hard.

    If the operator (or a stale Flat-plate Review form) submits a rect+extrude
    while OCR says L型/bend, auto-repair to L-profile before verify so Generate
    is not a silent 422.
    """
    out = dict(ir_dict)
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    meta.pop("verify_report", None)
    operator_confirmed = bool(meta.get("operator_confirmed"))
    # Operator review owns the solid — clear the auto vision_degraded latch so it
    # cannot keep blocking finalize after Confirm / Generate.
    if operator_confirmed:
        meta["vision_degraded"] = False
    out["metadata"] = meta
    out["clarify"] = []

    ocr_text = _ocr_text_from_ir_meta(meta)
    # Clamp plate extrude that equals outline W/H (Height:340 → solid cube).
    try:
        from factory_kernel.merge import sanitize_plate_extrude

        sanitize_plate_extrude(out, ocr_text=ocr_text)
        meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else meta
        if operator_confirmed:
            meta["operator_confirmed"] = True
            meta["vision_degraded"] = False
        out["metadata"] = meta
    except Exception:  # noqa: BLE001 — fail-soft
        pass
    # Flat plate submitted on a bend/L-bracket drawing → repair before verify.
    ops = out.get("ops") or []
    ents = out.get("entities") or []
    is_flat = (
        any(isinstance(o, dict) and o.get("kind") == "extrude" for o in ops)
        and any(isinstance(e, dict) and e.get("kind") == "rect" for e in ents)
        and not any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in ops)
        and not any(isinstance(e, dict) and e.get("kind") == "polygon" for e in ents)
    )
    if is_flat and ocr_text:
        try:
            from factory_kernel.cad_j_repair import repair_ir_from_verify

            repaired = repair_ir_from_verify(out, ocr_text)
            if any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in (repaired.get("ops") or [])):
                out = repaired
                meta = dict(out.get("metadata") or {})
                if operator_confirmed:
                    meta["operator_confirmed"] = True
                    meta["vision_degraded"] = False
                out["metadata"] = meta
                out["clarify"] = []
        except Exception:  # noqa: BLE001 — fail-soft to submitted IR
            pass

    parsed = parse_sketch_ir(out)
    if not parsed.ok or parsed.ir is None:
        return out
    report = verify_sketch_ir(
        parsed.ir,
        ocr_text=ocr_text,
        vision_degraded=bool(meta.get("vision_degraded")),
        operator_confirmed=operator_confirmed,
    )
    report_dict = report.to_dict() if hasattr(report, "to_dict") else dict(report)
    refreshed = parsed.ir.model_dump()
    refreshed_meta = dict(refreshed.get("metadata") or {})
    refreshed_meta["verify_report"] = report_dict
    if operator_confirmed:
        refreshed_meta["operator_confirmed"] = True
        refreshed_meta["vision_degraded"] = False
    refreshed["metadata"] = refreshed_meta
    # Drop stale bend_geometry / multi_part hard codes when the solid is already formed.
    ops_now = refreshed.get("ops") or []
    ents_now = refreshed.get("entities") or []
    formed = any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in ops_now) or (
        any(isinstance(e, dict) and e.get("kind") == "polygon" for e in ents_now)
        and any(isinstance(o, dict) and o.get("kind") == "extrude" for o in ops_now)
    )
    if formed:
        stale = {"bend_geometry", "degraded_flat_plate"}
        refreshed["clarify"] = [
            c
            for c in (refreshed.get("clarify") or [])
            if not (isinstance(c, dict) and c.get("code") in stale)
        ]
    if not report_dict.get("ok", True):
        clarify = list(refreshed.get("clarify") or [])
        codes = {c.get("code") for c in clarify if isinstance(c, dict)}
        for issue in report_dict.get("issues") or []:
            if not isinstance(issue, dict) or issue.get("severity") != "error":
                continue
            code = str(issue.get("code") or "verify_failed")
            if formed and code in {"bend_geometry", "degraded_flat_plate"}:
                continue
            if code in codes:
                continue
            clarify.append(
                {
                    "code": code,
                    "message_en": str(issue.get("message_en") or code),
                    "message_ja": str(issue.get("message_ja") or ""),
                }
            )
            codes.add(code)
        refreshed["clarify"] = clarify
    return refreshed


async def _finalize_job_from_ir_inplace(job: JobRecord, job_dir: Path, ir_dict: dict[str, Any]) -> None:
    """Validate IR, emit SCAD, render preview; mutate + persist job."""
    # Operator clarify / Generate design always re-verifies the submitted IR.
    ir_dict = _refresh_verify_on_operator_ir(ir_dict)
    result = parse_sketch_ir(ir_dict)
    if not result.ok:
        job.status = JobStatus.NEEDS_CLARIFY if result.clarify else JobStatus.FAILED
        job.errors = result.errors
        job.clarify = [c.model_dump() for c in result.clarify]
        job.tolerance = None
        if result.ir:
            job.ir = result.ir.model_dump()
        _save_job(job)
        if job.status == JobStatus.NEEDS_CLARIFY and job.ir:
            await _try_clarify_preview(job, job_dir, job.ir)
        return

    assert result.ir is not None
    meta = result.ir.metadata or {}
    clarify_codes = [c.code for c in (result.ir.clarify or [])]
    verify_ok = True
    if isinstance(meta, dict):
        vr = meta.get("verify_report")
        if isinstance(vr, dict):
            verify_ok = bool(vr.get("ok", True))
    if is_blocking(clarify_codes) or (isinstance(meta, dict) and meta.get("vision_degraded")) or not verify_ok:
        job.ir = result.ir.model_dump()
        job.clarify = [c.model_dump() for c in result.ir.clarify]
        job.status = JobStatus.NEEDS_CLARIFY
        job.tolerance = build_tolerance_report(result.ir)
        job.errors = []
        # Keep Extracted Spec in sync with the IR the operator is editing
        # (otherwise a prior ready PATCH can leave stale 360×80 text beside a broken form).
        ctx = job.email_context or ""
        doc_ctx = ""
        if isinstance(meta, dict):
            doc_ctx = str(meta.get("document_context_text") or "")
            if meta.get("verify_report"):
                job.verify_report = meta["verify_report"]
        combined_ctx = "\n\n".join(x for x in (ctx, doc_ctx) if x.strip())
        job.spec_text = build_spec_text(result.ir, email_context=combined_ctx, locale="ja")
        _save_job(job)
        if job.ir:
            await _try_clarify_preview(job, job_dir, job.ir)
        return

    job.ir = result.ir.model_dump()
    job.clarify = []
    job.tolerance = build_tolerance_report(result.ir)
    ctx = job.email_context or ""
    doc_ctx = ""
    meta = result.ir.metadata or {}
    if isinstance(meta, dict):
        doc_ctx = str(meta.get("document_context_text") or "")
    combined_ctx = "\n\n".join(x for x in (ctx, doc_ctx) if x.strip())
    job.spec_text = build_spec_text(result.ir, email_context=combined_ctx, locale="ja")
    job.status = JobStatus.EMITTING
    _save_job(job)

    scad = emit_openscad(result.ir)
    cadquery_src = emit_cadquery(result.ir)
    dxf_src = emit_dxf(result.ir)
    cv_scad = compile_verify(scad, lang="openscad")
    cv_cq = compile_verify(cadquery_src, lang="python")
    if not cv_scad.get("ok"):
        job.status = JobStatus.FAILED
        job.errors = [f"scad_compile_failed: {cv_scad.get('stderr', 'invalid scad')}"]
        job.ir = result.ir.model_dump()
        _save_job(job)
        return
    if not cv_cq.get("ok"):
        job.status = JobStatus.FAILED
        job.errors = [f"cadquery_compile_failed: {cv_cq.get('stderr', 'invalid cadquery')}"]
        job.ir = result.ir.model_dump()
        _save_job(job)
        return

    job.scad = scad
    job.cadquery = cadquery_src
    (job_dir / "model.scad").write_text(scad, encoding="utf-8")
    (job_dir / "build.py").write_text(cadquery_src, encoding="utf-8")
    (job_dir / "profile.dxf").write_text(dxf_src, encoding="utf-8")
    job.dxf_available = True
    (job_dir / "ir.json").write_text(json.dumps(job.ir, indent=2), encoding="utf-8")

    job.status = JobStatus.RENDERING
    _save_job(job)
    preview_path = job_dir / "preview.png"
    if preview_path.exists():
        preview_path.unlink()
    try:
        render_info = await _render_scad(scad, include_stl=True)
        job.render_job_id = render_info.get("job_id")
        stl_remote = render_info.get("stl_path")
        if stl_remote:
            local_stl = job_dir / "model.stl"
            async with httpx.AsyncClient(timeout=60.0) as client:
                if job.render_job_id:
                    resp = await client.get(f"{RENDER_URL}/stl/{job.render_job_id}")
                    if resp.status_code == 200:
                        local_stl.write_bytes(resp.content)
    except Exception as exc:  # noqa: BLE001
        job.errors = [f"preview_unavailable: {exc}"]

    if COMPILE_ENABLED:
        try:
            compile_info = await _compile_cadquery(cadquery_src, dxf_src=dxf_src)
            job.compile_job_id = compile_info.get("job_id")
            job.step_available = bool(compile_info.get("step_ok"))
            if compile_info.get("dxf_ok"):
                job.dxf_available = True
            async with httpx.AsyncClient(timeout=60.0) as client:
                if job.compile_job_id and job.step_available:
                    resp = await client.get(f"{COMPILE_URL}/step/{job.compile_job_id}")
                    if resp.status_code == 200:
                        (job_dir / "model.step").write_bytes(resp.content)
                if job.compile_job_id and compile_info.get("dxf_ok"):
                    resp = await client.get(f"{COMPILE_URL}/dxf/{job.compile_job_id}")
                    if resp.status_code == 200:
                        (job_dir / "profile.dxf").write_bytes(resp.content)
        except Exception as exc:  # noqa: BLE001
            if not job.errors:
                job.errors = []
            job.errors.append(f"step_compile_unavailable: {exc}")
            job.step_available = False

    job.status = JobStatus.READY
    _save_job(job)


async def _try_clarify_preview(job: JobRecord, job_dir: Path, ir_dict: dict[str, Any] | None) -> None:
    """Best-effort draft SCAD + PNG while job stays needs_clarify (P6.3). Fail-soft."""
    if not ir_dict:
        return
    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    if meta.get("vision_degraded"):
        return
    clarify = ir_dict.get("clarify") or []
    ops = ir_dict.get("ops") or []
    ents = ir_dict.get("entities") or []
    formed = any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in ops) or (
        any(isinstance(e, dict) and e.get("kind") == "polygon" for e in ents)
        and any(isinstance(o, dict) and o.get("kind") == "extrude" for o in ops)
    )
    _NO_PREVIEW_CODES = frozenset(
        {
            "complex_drawing",
            "bend_geometry",
            "multi_part_drawing",
            "topology_mismatch",
            "degraded_flat_plate",
            "degraded_disk",
            "degraded_shaft",
            "vision_degraded",
            "feature_count_underfit",
            "ocr_underfit",
        }
    )
    # Formed L-profile already present — allow draft preview even if multi_part remains.
    block_codes = _NO_PREVIEW_CODES - ({"bend_geometry", "multi_part_drawing"} if formed else set())
    if any(isinstance(c, dict) and c.get("code") in block_codes for c in clarify):
        return
    emit_ir = {**ir_dict, "clarify": []}
    parsed = parse_sketch_ir(emit_ir)
    if not parsed.ok or parsed.ir is None:
        return
    has_solid_op = any(getattr(op, "kind", "") in ("extrude", "revolve") for op in parsed.ir.ops)
    if not has_solid_op and not parsed.ir.entities:
        return
    try:
        scad = emit_openscad(parsed.ir)
    except Exception:  # noqa: BLE001
        return
    job.scad = scad
    (job_dir / "model.scad").write_text(scad, encoding="utf-8")
    preview_path = job_dir / "preview.png"
    if preview_path.exists():
        preview_path.unlink()
    try:
        render_info = await _render_scad(scad, include_stl=True)
        job.render_job_id = render_info.get("job_id")
        if job.errors:
            job.errors = [e for e in job.errors if not e.startswith("preview_unavailable:")]
    except Exception as exc:  # noqa: BLE001
        job.errors = list(job.errors or []) + [f"preview_unavailable: {exc}"]
    _save_job(job)


def _apply_extraction_result(job: JobRecord, result: Any) -> None:
    """Persist hybrid extraction outcome (clarify, fail, or ready for finalize)."""
    if not result.ok:
        job.status = JobStatus.NEEDS_CLARIFY if result.clarify else JobStatus.FAILED
        job.errors = result.errors
        job.clarify = [c.model_dump() for c in result.clarify]
        if result.ir:
            ir_dict = result.ir.model_dump()
            job.ir = ir_dict
            _apply_doc_provenance(job, ir_dict)
            meta = result.ir.metadata or {}
            if isinstance(meta, dict) and meta.get("verify_report"):
                job.verify_report = meta["verify_report"]
            ctx = job.email_context or ""
            doc_ctx = ""
            if isinstance(meta, dict):
                doc_ctx = str(meta.get("document_context_text") or "")
            combined_ctx = "\n\n".join(x for x in (ctx, doc_ctx) if x.strip())
            job.spec_text = build_spec_text(result.ir, email_context=combined_ctx, locale="ja")
        _save_job(job)
        return
    assert result.ir is not None
    ir_dict = result.ir.model_dump()
    job.ir = ir_dict
    _apply_doc_provenance(job, ir_dict)


async def _render_pdf_pages_for_job(job_dir: Path, pdf_path: Path) -> list[Path]:
    """Render a PDF into per-page PNGs for vision. Keeps original PDF for OCR."""
    data = pdf_path.read_bytes()
    paths: list[Path] = []
    page_count = 1
    async with httpx.AsyncClient(timeout=120.0) as client:
        for page in range(1, FACTORY_MAX_SKETCH_PAGES + 1):
            files = {"file": (pdf_path.name, data, "application/pdf")}
            resp = await client.post(
                f"{INGEST_URL}/render",
                data={"page": str(page), "dpi": str(FACTORY_SKETCH_RENDER_DPI)},
                files=files,
            )
            if resp.status_code >= 400:
                if page == 1:
                    raise RuntimeError(f"pdf_render_failed: {resp.text[:300]}")
                break
            if page == 1:
                try:
                    page_count = int(resp.headers.get("x-page-count") or "1")
                except ValueError:
                    page_count = 1
            out = job_dir / f"{pdf_path.stem}-page{page}.png"
            out.write_bytes(resp.content)
            paths.append(out)
            if page >= page_count:
                break
    return paths


async def _image_paths_for_job(job_dir: Path, filename: str | None) -> tuple[Path, list[Path]]:
    candidate = job_dir / (filename or "sketch.png")
    if candidate.exists():
        if candidate.suffix.lower() == ".pdf":
            return candidate, await _render_pdf_pages_for_job(job_dir, candidate)
        return candidate, [candidate]
    for path in job_dir.iterdir():
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            return path, [path]
    raise FileNotFoundError("sketch image missing for job")


async def _run_upload_pipeline(job_id: str, tenant_id: str, product: str) -> None:
    """Background: OCR + vision extract → verify/redo → finalize or clarify."""
    job = _load_job(job_id)
    job_dir = _job_path(job_id)
    try:
        document_path, vision_images = await _image_paths_for_job(job_dir, job.source_filename)
        print(
            f"[factory] job={job_id} extract start source={document_path.name} vision_pages={len(vision_images)}",
            flush=True,
        )
        result = await asyncio.wait_for(
            run_factory_fugu_pipeline(
                document_path,
                tenant_id=tenant_id,
                product=product,
                ingest_url=INGEST_URL,
                vision_images=vision_images,
                source_name=job.source_filename or document_path.name,
            ),
            timeout=PIPELINE_TIMEOUT_S,
        )
        print(f"[factory] job={job_id} extract done ok={result.ok}", flush=True)
        if result.ir:
            ir_dict = result.ir.model_dump()
            _apply_doc_provenance(job, ir_dict)
            meta = result.ir.metadata or {}
            if isinstance(meta, dict) and meta.get("verify_report"):
                job.verify_report = meta["verify_report"]
            fugu = meta.get("fugu") if isinstance(meta, dict) else {}
            if isinstance(fugu, dict) and fugu.get("doc_lane"):
                print(
                    f"[factory] job={job_id} doc_lane={fugu.get('doc_lane')} "
                    f"pages={job.doc_pages} chars={job.doc_chars}",
                    flush=True,
                )
            _save_job(job)
        if not result.ok:
            # Soft-only clarifies (hole positions estimated, finish/material notes,
            # corner radius, through-vs-tapped) do NOT block: a genius still emits a
            # best-estimate model and attaches the notes for operator confirmation.
            # Hard blockers (bend, wrong part type, ambiguous units, multi-part,
            # verify-gate failure) still stop at needs_clarify.
            advisory = [c.model_dump() for c in (result.clarify or [])]
            codes = [str(c.get("code") or "") for c in advisory]
            emittable = (
                result.ir is not None
                and bool(result.ir.entities)
                and any(getattr(o, "kind", "") in ("extrude", "revolve") for o in result.ir.ops)
            )
            if result.ir is not None and advisory and emittable and not is_blocking(codes):
                ir_dict = result.ir.model_dump()
                ir_dict["clarify"] = []
                await _finalize_job_from_ir_inplace(job, job_dir, ir_dict)
                if job.status == JobStatus.READY:
                    job.clarify = advisory  # advisory review notes on a ready model
                    if job.ir is not None:
                        job.ir.setdefault("metadata", {})
                        if isinstance(job.ir["metadata"], dict):
                            job.ir["metadata"]["review_notes"] = True
                    _save_job(job)
                    print(
                        f"[factory] job={job_id} best-estimate ready with {len(advisory)} advisory note(s)",
                        flush=True,
                    )
                    return
                # finalize could not produce a solid → fall back to clarify
                _apply_extraction_result(job, result)
                if job.status == JobStatus.NEEDS_CLARIFY and job.ir:
                    await _try_clarify_preview(job, job_dir, job.ir)
                if vision_images:
                    hero = _hero_vision_image(vision_images, job.ir)
                    await _try_mesh_preview(job, job_dir, hero)
                return
            _apply_extraction_result(job, result)
            if job.status == JobStatus.NEEDS_CLARIFY and job.ir:
                await _try_clarify_preview(job, job_dir, job.ir)
            if vision_images:
                hero = _hero_vision_image(vision_images, job.ir)
                await _try_mesh_preview(job, job_dir, hero)
            return
        await _finalize_job_from_ir_inplace(job, job_dir, result.ir.model_dump())
        print(f"[factory] job={job_id} finalized status={job.status}", flush=True)
        if vision_images:
            hero = _hero_vision_image(vision_images, job.ir)
            await _try_mesh_preview(job, job_dir, hero)
    except TimeoutError:
        job.status = JobStatus.FAILED
        job.errors = [f"pipeline_timeout: exceeded {PIPELINE_TIMEOUT_S:.0f}s"]
        _save_job(job)
        print(f"[factory] job={job_id} timeout after {PIPELINE_TIMEOUT_S:.0f}s", flush=True)
    except Exception as exc:  # noqa: BLE001
        job.status = JobStatus.FAILED
        job.errors = [f"pipeline_failed: {exc}"]
        _save_job(job)
        print(f"[factory] job={job_id} failed: {exc}", flush=True)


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


def _fail_orphaned_jobs() -> int:
    """BackgroundTasks are process-local; after a restart, in-flight jobs are dead."""
    count = 0
    for path in DATA_DIR.glob("*/job.json"):
        try:
            job = JobRecord.model_validate_json(path.read_text())
        except Exception:  # noqa: BLE001
            continue
        if job.status not in {
            JobStatus.PENDING,
            JobStatus.EXTRACTING,
            JobStatus.EMITTING,
            JobStatus.RENDERING,
        }:
            continue
        previous_status = job.status
        job.status = JobStatus.FAILED
        job.errors = [f"worker_restarted_before_completion: previous status was {previous_status}"]
        _save_job(job)
        count += 1
    return count


@app.on_event("startup")
def startup_cleanup() -> None:
    marked = _fail_orphaned_jobs()
    if marked:
        print(f"[factory] marked {marked} orphaned in-flight jobs as failed", flush=True)


async def _render_scad(scad: str, *, include_stl: bool = False) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{RENDER_URL}/render",
            json={"scad": scad, "include_stl": include_stl},
        )
        if resp.status_code >= 400:
            raise RuntimeError(resp.text)
        return resp.json()


async def _compile_cadquery(cadquery_src: str, *, dxf_src: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"cadquery": cadquery_src}
    if dxf_src:
        payload["dxf"] = dxf_src
    async with httpx.AsyncClient(timeout=180.0) as client:
        resp = await client.post(f"{COMPILE_URL}/compile", json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(resp.text)
        body = resp.json()
        body["step_ok"] = bool(body.get("step_path"))
        body["dxf_ok"] = bool(body.get("dxf_path"))
        return body


@app.get("/health")
def health() -> dict[str, str | bool | int]:
    samples = list_samples_payload()
    return {
        "status": "ok",
        "mesh_enabled": FACTORY_MESH_ENABLED,
        "mesh_url": MESH_URL or "",
        "genius_url": GENIUS_URL,
        "compile_url": COMPILE_URL,
        "compile_enabled": COMPILE_ENABLED,
        "samples_available": samples["sample_count"],
    }


@app.get("/samples")
def list_samples() -> dict[str, Any]:
    return list_samples_payload()


@app.get("/samples/{sample_id}/image")
def get_sample_image(sample_id: str) -> FileResponse:
    if not SAMPLE_ID_RE.match(sample_id):
        raise HTTPException(status_code=400, detail="invalid sample id")
    try:
        sample = get_sample(sample_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="sample not found") from exc
    return FileResponse(sample.image_path, media_type="image/png", filename=sample.image_path.name)


@app.post("/samples/{sample_id}/job")
async def create_job_from_sample(
    sample_id: str,
    x_shinrai_tenant: str = Header(default="factory-local"),
) -> JSONResponse:
    """Create a ready job from a verified corpus sample (ground-truth IR + sketch PNG)."""
    if not SAMPLE_ID_RE.match(sample_id):
        raise HTTPException(status_code=400, detail="invalid sample id")
    try:
        sample = get_sample(sample_id)
        ir_dict = load_sample_ir(sample_id)
        ir_dict.setdefault("metadata", {})
        if isinstance(ir_dict["metadata"], dict) and sample.ocr_labels:
            ir_dict["metadata"]["source_labels"] = " ".join(sample.ocr_labels)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="sample not found") from exc

    job_id = uuid.uuid4().hex
    job_dir = _job_path(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    job = JobRecord(
        id=job_id,
        status=JobStatus.PENDING,
        created_at=datetime.now(timezone.utc).isoformat(),
        updated_at=datetime.now(timezone.utc).isoformat(),
        tenant_id=x_shinrai_tenant,
        source_filename=stage_sample_source(job_dir, sample_id),
    )
    return await _finalize_job_from_ir(job, job_dir, ir_dict)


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


class InstructBody(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    locale: str = "en"
    confirm: bool = False


@app.post("/jobs/{job_id}/instruct")
async def instruct_job(
    job_id: str,
    body: InstructBody,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """Sketch copilot — classify source correction vs operator addition, patch IR."""
    job = _load_job(job_id, x_shinrai_tenant)
    job_dir = _job_path(job_id)
    if not job.ir:
        raise HTTPException(status_code=409, detail="job has no ir yet")
    plan = plan_instruction(
        body.instruction,
        job.ir,
        spec_text=job.spec_text,
        locale=body.locale,
        confirm=body.confirm,
    )
    if plan.get("status") == "confirm_required":
        return JSONResponse(status_code=409, content=plan)
    if plan.get("status") != "apply":
        return JSONResponse(status_code=422, content=plan)
    ir_dict = plan["ir"]
    return await _finalize_job_from_ir(job, job_dir, ir_dict)


@app.get("/jobs/{job_id}/source")
async def get_source_image(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> FileResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    job_dir = _job_path(job_id)
    try:
        _doc, images = await _image_paths_for_job(job_dir, job.source_filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="source not found") from exc
    path = images[0] if images else job_dir / (job.source_filename or "sketch.png")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="source not found")
    media = "application/pdf" if path.suffix.lower() == ".pdf" else "image/png"
    return FileResponse(path, media_type=media, filename=path.name)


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


@app.get("/jobs/{job_id}/mesh")
def get_mesh(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> FileResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    local = _job_path(job_id) / "preview_mesh.glb"
    if not local.is_file():
        raise HTTPException(status_code=404, detail="mesh preview not ready")
    return FileResponse(local, media_type="model/gltf-binary", filename="preview_mesh.glb")


@app.get("/jobs/{job_id}/stl")
async def get_stl(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> FileResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    local = _job_path(job_id) / "model.stl"
    if local.exists():
        return FileResponse(local, media_type="model/stl", filename="model.stl")
    if not job.render_job_id:
        raise HTTPException(status_code=404, detail="stl not ready")
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.get(f"{RENDER_URL}/stl/{job.render_job_id}")
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail="render sidecar stl failed")
        local.write_bytes(resp.content)
    return FileResponse(local, media_type="model/stl", filename="model.stl")


@app.get("/jobs/{job_id}/cadquery")
def get_cadquery(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> PlainTextResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    if job.cadquery:
        return PlainTextResponse(job.cadquery, media_type="text/plain")
    path = _job_path(job_id) / "build.py"
    if path.is_file():
        return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="text/plain")
    raise HTTPException(status_code=404, detail="cadquery not ready")


@app.get("/jobs/{job_id}/step")
async def get_step(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> FileResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    local = _job_path(job_id) / "model.step"
    if local.is_file():
        return FileResponse(local, media_type="application/step", filename="model.step")
    if not job.compile_job_id:
        raise HTTPException(status_code=404, detail="step not ready")
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.get(f"{COMPILE_URL}/step/{job.compile_job_id}")
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail="compile sidecar step failed")
        local.write_bytes(resp.content)
    return FileResponse(local, media_type="application/step", filename="model.step")


@app.get("/jobs/{job_id}/dxf")
async def get_dxf(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> FileResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    local = _job_path(job_id) / "profile.dxf"
    if local.is_file():
        return FileResponse(local, media_type="application/dxf", filename="profile.dxf")
    if job.compile_job_id:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.get(f"{COMPILE_URL}/dxf/{job.compile_job_id}")
            if resp.status_code == 200:
                local.write_bytes(resp.content)
                return FileResponse(local, media_type="application/dxf", filename="profile.dxf")
    raise HTTPException(status_code=404, detail="dxf not ready")
