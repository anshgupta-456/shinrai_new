"""FACTORY API — sketch upload → SketchIR → OpenSCAD → preview (:8420).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import sys
import traceback
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

import httpx
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, computed_field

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

from factory_kernel import engineering_ir as eir
from factory_kernel.clarify_policy import always_emit, blocks_geometry, is_blocking, is_hard
from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_dxf import emit_dxf
from factory_kernel.switches import override_switches, parse_switch_header, switch_overrides_allowed
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.instruct import plan_instruction
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.spec_text import build_spec_text
from factory_kernel.stage_graph import STAGE_SPECS, rerun_plan
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.trace import NextAction, StageId, StageStatus
from factory_kernel.trace_report import build_report, is_infrastructure_code, stage_ladder
from factory_kernel.capability import CapabilitySample, RunKey, heatmap_rows
from factory_kernel.capability import build_report as build_capability_report
from factory_kernel.concepts import REQUIRED_PROPERTIES, incomplete_concepts
from factory_kernel.dual_path import load as load_dual_path
from factory_kernel.dual_path import run_dual_path
from factory_kernel.dual_path import save as save_dual_path
from factory_kernel.engineering_review import CapabilityFilter, build_review
from factory_kernel.engineering_review import aggregate as aggregate_reviews
from factory_kernel.engineering_review import heatmap_rows as review_heatmap_rows
from factory_kernel.engineering_review import load as load_review
from factory_kernel.engineering_review import save as save_review
from factory_kernel.trace_store import (
    NullRecorder,
    TraceRecorder,
    load_ir_blob,
    load_trace,
)
from factory_kernel.verify import verify_sketch_ir
from fastapi import Header

from validation import (  # noqa: E402
    append_event,
    load_or_build_envelope,
    read_events,
    save_envelope,
)
from samples import (  # noqa: E402
    SAMPLE_ID_RE,
    get_sample,
    list_samples_payload,
    load_sample_ir,
    stage_sample_source,
)
from corpus import (  # noqa: E402
    CORPUS_SLUG_RE,
    get_corpus_drawing,
    list_corpus_payload,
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
GENIUS_URL = os.environ.get("FACTORY_GENIUS_URL", os.environ.get("SHINRAI_GENIUS_URL", "http://127.0.0.1:8003/v1"))
MESH_URL = os.environ.get("FACTORY_MESH_URL", "").strip().rstrip("/")
FACTORY_MESH_ENABLED = bool(MESH_URL)
MAX_UPLOAD = int(os.environ.get("FACTORY_MAX_UPLOAD", str(10 * 1024 * 1024)))
PIPELINE_TIMEOUT_S = float(os.environ.get("FACTORY_PIPELINE_TIMEOUT", "1800"))


def _job_concurrency() -> int:
    raw = os.environ.get("FACTORY_JOB_CONCURRENCY") or os.environ.get("SHINRAI_AGENT_PARALLEL") or "8"
    try:
        n = int(raw)
    except ValueError:
        n = 8
    return max(1, min(n, 32))


_JOB_SEM = asyncio.Semaphore(_job_concurrency())
_PIXELRAG_MAX_PAGES = int(os.environ.get("FACTORY_PIXELRAG_MAX_PAGES", "20"))
FACTORY_MAX_SKETCH_PAGES = int(
    os.environ.get("FACTORY_MAX_SKETCH_PAGES", str(_PIXELRAG_MAX_PAGES))
)
FACTORY_SKETCH_RENDER_DPI = int(os.environ.get("FACTORY_SKETCH_RENDER_DPI", "200"))
# Engineering Trace (ADR-0007). Write-only observability: no gate reads it, so
# turning it off changes storage and nothing else.
FACTORY_TRACE = os.environ.get("FACTORY_TRACE", "1").strip().lower() not in ("0", "false", "off")
PIPELINE_SHA = os.environ.get("FACTORY_PIPELINE_SHA", "").strip() or None


class JobStatus(str, Enum):
    PENDING = "pending"
    EXTRACTING = "extracting"
    NEEDS_CLARIFY = "needs_clarify"
    EMITTING = "emitting"
    RENDERING = "rendering"
    READY = "ready"
    FAILED = "failed"


class JobReadiness(str, Enum):
    """Manufacturing confidence, separate from lifecycle status."""

    DRAFT = "draft"
    REVIEW_REQUIRED = "review_required"
    QUOTE_READY = "quote_ready"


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
    readiness: JobReadiness = JobReadiness.DRAFT
    quote_ready: bool = False
    artifact_state: dict[str, bool] = Field(default_factory=dict)
    geometry_metrics: dict[str, Any] | None = None
    part_catalog: list[dict[str, Any]] = Field(default_factory=list)
    selected_part_id: str | None = None
    parent_job_id: str | None = None
    mutation_nonce: str | None = None
    mutation_state: str | None = None
    # Per-job switch overrides (factory_kernel.switches) — the A/B config this job ran
    # under, carried on the record so a result is never joined to its config by a log line.
    switches: dict[str, str] | None = None

    @computed_field
    @property
    def blocking_clarify_codes(self) -> list[str]:
        codes = [
            str(item.get("code") or "")
            for item in self.clarify
            if isinstance(item, dict) and item.get("code")
        ]
        if isinstance(self.ir, dict):
            codes.extend(
                str(item.get("code") or "")
                for item in (self.ir.get("clarify") or [])
                if isinstance(item, dict) and item.get("code")
            )
        return sorted({code for code in codes if is_hard(code)})


_QUOTE_CRITICAL_CODES = frozenset(
    {
        "complex_drawing",
        "multi_part_drawing",
        "bend_geometry",
        "topology_mismatch",
        "degraded_flat_plate",
        "degraded_disk",
        "degraded_shaft",
        "vision_degraded",
        "feature_count_underfit",
        "ocr_underfit",
        "holes_off_plate",
        "invalid_ir",
        "no_entities",
        "dimension_mismatch",
        "qa_unavailable",
        "emit_failed",
        "source_pages_unread",
        # §6 — the solid did not match the drawing when projected back into its views.
        # Quote-critical by construction: it is the only gate that checks the SHAPE,
        # and it is the one a wrong-but-plausible solid fails while every numeric gate
        # passes. operator_confirmed does not soften it (see verify_sketch_ir).
        "reprojection_mismatch",
    }
)


def _set_readiness(job: JobRecord, readiness: JobReadiness) -> None:
    job.readiness = readiness
    job.quote_ready = readiness == JobReadiness.QUOTE_READY


def _quote_critical_verify_codes(report: dict[str, Any] | None) -> set[str]:
    if not isinstance(report, dict):
        return {"verify_report_missing"}
    return {
        str(issue.get("code") or "")
        for issue in (report.get("issues") or [])
        if isinstance(issue, dict)
        and (
            issue.get("severity") == "error"
            or str(issue.get("code") or "") in _QUOTE_CRITICAL_CODES
        )
    }


def _finalize_readiness(job: JobRecord, job_dir: Path, *, hitl_validated: bool = False) -> None:
    """Derive quote readiness from verified geometry and persisted artifacts.

    ``hitl_validated``: the operator reviewed every element (POST /validate), so a SOFT
    note on the worklist is one they have answered. Nothing else is softened: a hard
    clarify, a quote-critical verify code, a failed render or compile and a missing
    artifact still keep the job at review. /validate used to overwrite this function's
    answer with QUOTE_READY afterwards, which waved all of those through (audit
    2026-09-24, A4).
    """
    stl_ok = (job_dir / "model.stl").is_file() and (job_dir / "model.stl").stat().st_size > 0
    step_ok = bool(job.step_available and (job_dir / "model.step").is_file())
    dxf_ok = bool(job.dxf_available and (job_dir / "profile.dxf").is_file())
    scad_ok = bool(job.scad and (job_dir / "model.scad").is_file())
    job.artifact_state = {
        "scad": scad_ok,
        "stl": stl_ok,
        "step": step_ok,
        "dxf": dxf_ok,
    }
    # A job with no solid is not READY, whatever else succeeded.
    #
    # MEASURED 2026-09-10, 3d_1: scad, step and dxf all written, `stl` false, `errors`
    # empty, and the record said `status: ready`. The API, the operator and the STL gate
    # were all told the drawing was done while no model existed. Its IR adds the `disk`
    # profile four times and then cuts the SAME profile at the same height, which resolves
    # to nothing -- so the emitters ran, wrote their files, and produced no body.
    #
    # `readiness` already fell to review_required below, but readiness is the QUOTE claim.
    # `status` is what says the pipeline finished with something to look at, and the
    # always-emit rule names this as its one honest exception: "an empty solid presented as
    # a draft would be the very misleading placeholder the old rule was right about".
    #
    # Deliberately NOT conditioned on `errors` being empty. A mesh step that died for
    # infrastructure reasons also leaves no model, and `ready` is the wrong word for that
    # too -- the operator is owed the same answer either way.
    if job.status == JobStatus.READY and not stl_ok:
        codes = {
            str(c.get("code") or "")
            for c in (job.clarify or [])
            if isinstance(c, dict)
        }
        if "emit_empty" not in codes:
            job.clarify = list(job.clarify or []) + [{
                "code": "emit_empty",
                "message_en": (
                    "The pipeline finished but produced no solid, so there is no model to "
                    "review. The profile and operations resolve to an empty body."
                ),
                "message_ja": (
                    "処理は完了しましたが、"
                    "立体が生成されませんでした。"
                    "輪郭と操作の組み合わせが"
                    "空の形状になっています。"
                ),
            }]
        job.status = JobStatus.NEEDS_CLARIFY

    meta = (job.ir or {}).get("metadata") if isinstance(job.ir, dict) else {}
    review_notes = bool(meta.get("review_notes")) if isinstance(meta, dict) else False
    critical = _quote_critical_verify_codes(job.verify_report)
    open_items = [c for c in (job.clarify or []) if isinstance(c, dict)]
    if hitl_validated:
        open_items = [c for c in open_items if is_hard(str(c.get("code") or ""))]
    # A render or compile that failed this time is not rescued by a file from last time.
    emit_failed = any(
        str(e).startswith(("preview_unavailable:", "step_compile_unavailable:"))
        for e in (job.errors or [])
    )
    if (
        job.status == JobStatus.READY
        and not critical
        and not review_notes
        and not open_items           # an open operator worklist is never quote-ready
        and not emit_failed
        and all(job.artifact_state.values())
    ):
        _set_readiness(job, JobReadiness.QUOTE_READY)
    else:
        _set_readiness(job, JobReadiness.REVIEW_REQUIRED)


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
    if prov:
        job.doc_lane = str(prov.get("doc_lane") or prov.get("lane") or "") or None
        pc = prov.get("page_count")
        job.doc_pages = int(pc) if pc is not None else None
        bc = prov.get("baseline_chars") or prov.get("doc_chars")
        job.doc_chars = int(bc) if bc is not None else None
    parts = ir_dict.get("parts") if isinstance(ir_dict, dict) else None
    if isinstance(parts, list):
        job.part_catalog = [p for p in parts if isinstance(p, dict)]
    selected = ir_dict.get("selected_part_id") if isinstance(ir_dict, dict) else None
    if selected is not None:
        job.selected_part_id = str(selected)


async def _finalize_job_from_ir(job: JobRecord, job_dir: Path, ir_dict: dict[str, Any]) -> JSONResponse:
    """Validate IR, emit SCAD, render preview; mutate job in place."""
    await _finalize_job_from_ir_inplace(job, job_dir, ir_dict)
    if job.status == JobStatus.NEEDS_CLARIFY:
        return JSONResponse(status_code=422, content=job.model_dump())
    if job.status == JobStatus.FAILED:
        return JSONResponse(status_code=400, content=job.model_dump())
    return JSONResponse(content=job.model_dump())


async def _run_finalize_mutation(
    job_id: str,
    tenant_id: str | None,
    ir_dict: dict[str, Any],
    nonce: str,
) -> None:
    job = _load_job(job_id, tenant_id)
    if job.mutation_nonce != nonce:
        return
    try:
        await _finalize_job_from_ir_inplace(job, _job_path(job_id), ir_dict)
        job.mutation_state = "completed"
    except Exception as exc:  # noqa: BLE001
        job.status = JobStatus.FAILED
        job.errors = [f"finalize_failed: {exc}"]
        _set_readiness(job, JobReadiness.DRAFT)
        job.mutation_state = "failed"
    _save_job(job)


def _accept_finalize_mutation(
    job: JobRecord,
    background_tasks: BackgroundTasks,
    ir_dict: dict[str, Any],
    nonce: str,
) -> JSONResponse:
    if job.mutation_nonce == nonce:
        status = 202 if job.mutation_state == "running" else 200
        return JSONResponse(status_code=status, content=job.model_dump())
    if job.mutation_state == "running":
        raise HTTPException(status_code=409, detail="another job mutation is already running")
    # An OPERATOR submission: what the stored job knew about its own reading -- where each
    # unmoved hole came from, the evidence records -- is restored where the client
    # dropped it (audit 2026-09-24, A7). Here and not in the shared finalize, where
    # `job.ir` can still be a PREVIOUS extraction on a re-run.
    from factory_kernel.engineering_ir import restore_machine_provenance

    ir_dict = restore_machine_provenance(ir_dict, job.ir if isinstance(job.ir, dict) else None)
    job.mutation_nonce = nonce
    job.mutation_state = "running"
    job.status = JobStatus.EMITTING
    job.errors = []
    _set_readiness(job, JobReadiness.DRAFT)
    _save_job(job)
    background_tasks.add_task(
        _run_finalize_mutation,
        job.id,
        job.tenant_id,
        ir_dict,
        nonce,
    )
    return JSONResponse(status_code=202, content=job.model_dump())


def _mutation_nonce(supplied: str | None, payload: Any) -> str:
    if supplied and len(supplied) <= 128:
        return supplied
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def log(message: str) -> None:
    """Print a pipeline log line that can NEVER kill the job it is describing.

    A Japanese customer drawing —
    ``272-260701-4201-HX-CAD-272_坪井電機工業　株式会社_64280001_0001.pdf`` — failed the whole
    pipeline with ``'charmap' codec can't encode characters in position 95-105``. Nothing was
    wrong with the drawing or the extraction: the job died at the LOG LINE that announced it,
    because the process stdout was a Windows cp1252 console and the filename is not
    representable there.

    That is the worst shape a bug can have. The observability killed the work it existed to
    observe, and it did so for exactly the documents this product is FOR — a JA-first
    pipeline whose sources are Japanese filenames and Japanese title blocks.

    Two defences, because either alone is a thin reed:

    * the process should run UTF-8 (``PYTHONIOENCODING``/``-X utf8``), which is a deployment
      concern and therefore not guaranteed at the call site;
    * a log line must degrade to a lossy one rather than raise. Hence the fallback: encode to
      the stream's own charset, replacing what will not fit. A ``?`` in a console line costs
      nothing; losing the job costs the customer.

    Any exception at all is swallowed. There is no failure of printing that is worth more
    than the pipeline run.
    """
    try:
        print(message, flush=True)
    except UnicodeEncodeError:
        try:
            encoding = getattr(sys.stdout, "encoding", None) or "ascii"
            print(message.encode(encoding, "replace").decode(encoding), flush=True)
        except Exception:  # noqa: BLE001 — logging must never raise
            pass
    except Exception:  # noqa: BLE001 — logging must never raise
        pass


def _input_fingerprint(job: JobRecord, job_dir: Path) -> str:
    """Identity of this run's inputs — source bytes + part selection + the config
    that steers extraction. Two runs with the same fingerprint should be
    reproducible; a changed fingerprint invalidates every cached stage."""
    digest = hashlib.sha256()
    source = job_dir / (job.source_filename or "")
    try:
        if source.is_file():
            digest.update(source.read_bytes())
    except OSError:
        digest.update(b"<source-unreadable>")
    digest.update(str(job.selected_part_id or "").encode("utf-8"))
    for key in (
        "FACTORY_PIPELINE_MODE", "FACTORY_VISION_BACKEND",
        "FACTORY_VISION_MODEL", "FACTORY_EUD", "FACTORY_DOC_LANE", "FACTORY_CAD_J_REPAIR",
    ):
        digest.update(f"{key}={os.environ.get(key, '')}".encode("utf-8"))
    return digest.hexdigest()


def _job_recorder(job: JobRecord, job_dir: Path, *, fresh: bool = False) -> TraceRecorder:
    """Recorder bound to a job. Resumes the persisted trace so a later stage
    (finalize, HITL) appends to the same timeline instead of starting a new one."""
    if not FACTORY_TRACE:
        return NullRecorder()
    existing = None if fresh else load_trace(job_dir)
    return TraceRecorder(
        job_dir,
        job_id=job.id,
        tenant_id=job.tenant_id,
        pipeline_sha=PIPELINE_SHA,
        input_fingerprint=_input_fingerprint(job, job_dir),
        trace=existing,
    )


def _ocr_text_for_report(job: JobRecord, trace: Any = None) -> str:
    """Drawing text for the ADR-0008 second reading.

    The TRACE is the reliable source: Drawing Understanding records what it read
    regardless of what happened downstream. ``job.ir.metadata`` is only a
    fallback because it is empty in exactly the cases worth analysing — a run
    that failed before committing an IR (``job.ir is None``). Those cases
    silently skipped the dual path, reporting "no drawing text available to read"
    for drawings whose OCR had in fact succeeded.
    """
    if trace is not None:
        for st in getattr(trace, "stages", []):
            if st.stage is StageId.DRAWING_UNDERSTANDING:
                text = str((st.understanding or {}).get("ocr_text") or "")
                if text.strip():
                    return text
    meta = (job.ir or {}).get("metadata") if isinstance(job.ir, dict) else None
    return _ocr_text_from_ir_meta(meta) if isinstance(meta, dict) else ""


def _finish_trace(job: JobRecord, job_dir: Path, rec: TraceRecorder) -> None:
    """Close the run and attach the deterministic Engineering Report.

    Best-effort by contract (ADR-0007): a report failure must never touch job
    status, readiness, or geometry.
    """
    if isinstance(rec, NullRecorder):
        return
    try:
        rec.trace.report = build_report(
            rec.trace,
            ocr_text=_ocr_text_for_report(job, rec.trace),
            ir_lookup=lambda sha: load_ir_blob(job_dir, sha),
        )
    except Exception as exc:  # noqa: BLE001
        log(f"[factory] job={job.id} trace report failed: {exc}")

    # Dual-path (ADR-0008): read the drawing independently, compare, score capability.
    # Same best-effort contract — observability only, never touches job state.
    try:
        dual = run_dual_path(
            drawing_id=job.id,
            trace=rec.trace,
            final_ir=job.ir,
            ocr_text=_ocr_text_for_report(job, rec.trace),
            page_count=int(job.doc_pages or 1),
            difficulty=_job_difficulty(job),
            ir_lookup=lambda sha: load_ir_blob(job_dir, sha),
            run=RunKey(pipeline_sha=PIPELINE_SHA, corpus_version=_corpus_version()),
        )
        save_dual_path(job_dir, dual)
        if dual.ran:
            owner = dual.comparison.earliest_owner()
            log(
                f"[factory] job={job.id} dual-path coverage={dual.comparison.coverage.summary()} "
                f"divergences={len(dual.comparison.divergences)} "
                f"owner={owner.value if owner else 'none'}",
            )
    except Exception as exc:  # noqa: BLE001
        log(f"[factory] job={job.id} dual-path failed: {exc}")
        dual = None

    # Engineering Review (ADR-0009): the post-processing auditor. It runs LAST
    # because it consumes both blocks above, and under the same best-effort
    # contract — it is advisory, it calls no model, and a failure here must never
    # touch job status, readiness or geometry.
    try:
        review = build_review(
            trace=rec.trace,
            final_ir=job.ir,
            ocr_text=_ocr_text_for_report(job, rec.trace),
            dual=dual,
            ir_lookup=lambda sha: load_ir_blob(job_dir, sha),
            page_count=int(job.doc_pages or 1),
            difficulty=_job_difficulty(job),
            readiness=str(getattr(job.readiness, "value", job.readiness) or ""),
        )
        save_review(job_dir, review)
        if review.ran:
            log(
                f"[factory] job={job.id} engineering-review trust="
                f"{review.summary.engineering_trust:.2f} risk={review.risk.band.value} "
                f"root={review.root_cause.stage.value if review.root_cause.stage else 'none'} "
                f"blocking={len(review.blocking_violations())}",
            )
    except Exception as exc:  # noqa: BLE001
        log(f"[factory] job={job.id} engineering-review failed: {exc}")

    rec.finish()


def _job_difficulty(job: JobRecord) -> str:
    """Difficulty tier for capability slicing. Corpus drawings carry it from the
    staged manifest; uploads are unknown rather than guessed."""
    meta = (job.ir or {}).get("metadata") if isinstance(job.ir, dict) else None
    if isinstance(meta, dict):
        tier = meta.get("corpus_tier") or meta.get("tier")
        if tier:
            return str(tier)
        complexity = meta.get("drawing_complexity") or meta.get("complexity")
        if complexity in ("simple", "easy"):
            return "easy"
        if complexity == "complex":
            return "complex"
        if complexity:
            return "standard"
    return "unknown"


def _corpus_version() -> str:
    """Stamped on every capability run so a corpus change cannot read as a regression."""
    root = os.environ.get("FACTORY_CORPUS_DIR", "").strip()
    return Path(root).name if root else "none"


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
        log(f"[factory] job={job.id} mesh preview OK ({glb_path.stat().st_size} bytes)")
    else:
        job.mesh_available = False
        note = str(result.get("stderr") or "mesh_preview_failed")
        job.errors = list(job.errors or [])
        if not any(e.startswith("mesh_preview_") for e in job.errors):
            job.errors.append(note if note.startswith("mesh_preview_") else f"mesh_preview_unavailable: {note}")
        log(f"[factory] job={job.id} mesh skipped: {note[:120]}")
    _save_job(job)


def _ocr_text_from_ir_meta(meta: dict[str, Any] | None) -> str:
    if not isinstance(meta, dict):
        return ""
    # The FULL text first: `ocr_text` is capped at 4000 characters and the doc lane
    # comes first in it, so reading only that made the commit-point verify blind to
    # everything after it (audit 2026-09-24, A5).
    for key in ("ocr_text_full", "ocr_text", "document_context_text"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def cv_page_for_job(job_dir: Path, source_filename: str | None) -> Path | None:
    """The raster §6 compares against, for a job whose pages are ALREADY rendered.

    The synchronous twin of ``_image_paths_for_job``: it never renders, because it is
    called from sync paths after the pipeline has run. A PDF's drawing lives in its
    rendered ``<stem>-page1.png``; an image upload is its own page; nothing found →
    ``None`` → "not checked".
    """
    try:
        source = job_dir / (source_filename or "")
        if source_filename and source.is_file():
            if source.suffix.lower() == ".pdf":
                page = job_dir / f"{source.stem}-page1.png"
                return page if page.is_file() else None
            return source
        for path in sorted(job_dir.iterdir()):
            if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                return path
    except Exception:  # noqa: BLE001 — a page we cannot find is "not checked"
        return None
    return None


def _refresh_verify_on_operator_ir(
    ir_dict: dict[str, Any], *, cv_page: Path | None = None
) -> dict[str, Any]:
    """Re-run verify on operator-submitted IR; never trust a stale verify_report.

    Generate design PATCHes used to merge the previous failed verify_report into
    metadata, so even a corrected plate kept returning needs_clarify / 422 with
    empty clarify — looking like a dead button in the UI.

    ``operator_confirmed`` records review intent only. It never clears degraded
    extraction state or softens missing-geometry gates.

    If the operator (or a stale Flat-plate Review form) submits a rect+extrude
    while OCR says L型/bend, auto-repair to L-profile before verify so Generate
    is not a silent 422.
    """
    from factory_kernel.resolve import materialize_dimensions
    from reprojection_masks import edge_scorer_for

    # Sync labeled Ø / edges into entity fields before verify so Review and
    # holes_off_plate see the same numbers the emitter resolves. This is a COMMIT
    # point, so the ink may arbitrate here (FACTORY_EDGE_SCORER) before it is stored.
    out = materialize_dimensions(dict(ir_dict), view_scorer=edge_scorer_for(cv_page))
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    meta.pop("verify_report", None)
    operator_confirmed = bool(meta.get("operator_confirmed"))
    out["metadata"] = meta
    # THE RESET STAYS; THE RECORD SPEAKS. Emptying the list here is what keeps a stale
    # verify report from holding a corrected plate at needs_clarify, and it also
    # disposes of notes nobody misses at finalize -- a page choice, a VLM's
    # `op_profile_missing` for a profile that exists. Keeping every non-verify note
    # instead flipped six quote-ready drawings to review (MEASURED 2026-09-13). But it
    # also erased the two notes a reading attaches about its own geometry, and
    # 590-260625-9253-MH shipped `quote_ready` with a placed, unmeasured slot and an
    # empty worklist. So those are not carried as text at all: `standing_notes` reads
    # them off the IR's record -- a laid-out `position_source`, an unread length --
    # every time the list is rebuilt. See factory_kernel/standing_notes.py.
    from factory_kernel.standing_notes import standing_notes

    out["clarify"] = standing_notes(out)

    ocr_text = _ocr_text_from_ir_meta(meta)
    # Clamp plate extrude that equals outline W/H (Height:340 → solid cube).
    try:
        from factory_kernel.merge import sanitize_plate_extrude

        sanitize_plate_extrude(out, ocr_text=ocr_text)
        meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else meta
        if operator_confirmed:
            meta["operator_confirmed"] = True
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
    # NOT when the operator confirmed: the block below already leaves a confirmed IR
    # alone ("their IR is theirs"), and this one replaced a flat blank the operator had
    # chosen with an L built from the sheet's two largest numbers (audit 2026-09-24, E2).
    if is_flat and ocr_text and not operator_confirmed:
        try:
            from factory_kernel.cad_j_repair import repair_ir_from_verify

            repaired = repair_ir_from_verify(out, ocr_text)
            _is_bend = any(
                isinstance(o, dict) and o.get("kind") == "sheet_bend"
                for o in (repaired.get("ops") or [])
            )
            if _is_bend:
                # Kept only when it verifies BETTER -- the rule every other repair lives
                # by. This one was force-applied whenever it produced a bend, so a rebuild
                # the pipeline had already REJECTED (for introducing an underfit, say) was
                # applied here anyway (audit 2026-09-24, E2).
                from factory_pipeline import repair_verifies_better, verify_with_reprojection

                _before = parse_sketch_ir(out)
                _after = parse_sketch_ir(repaired)
                if _before.ir is not None and _after.ir is not None:
                    _vd = bool(meta.get("vision_degraded"))
                    _rb = verify_with_reprojection(
                        _before.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=_vd)
                    _ra = verify_with_reprojection(
                        _after.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=_vd)
                    _is_bend = repair_verifies_better(_rb, _ra, _after.clarify)
            if _is_bend:
                holes_before = sum(
                    1 for f in (out.get("features") or [])
                    if isinstance(f, dict) and f.get("kind") in ("hole", "feature", "rect_cutout")
                )
                holes_after = sum(
                    1 for f in (repaired.get("features") or [])
                    if isinstance(f, dict) and f.get("kind") in ("hole", "feature", "rect_cutout")
                )
                out = repaired
                # The rebuilt L carries a handful of keys; everything else the job had
                # recorded -- the CV circle count, every record a standing note is
                # derived from -- went with the flat IR. Keep it underneath.
                meta = {**meta, **dict(out.get("metadata") or {})}
                if holes_after < holes_before:
                    meta["bend_repair_dropped_features"] = holes_before - holes_after
                out["metadata"] = meta
                out["clarify"] = standing_notes(out)
        except Exception:  # noqa: BLE001 — fail-soft to submitted IR
            pass

    parsed = parse_sketch_ir(out)
    # `parsed.ok` is False for ANY clarify on the IR -- including the standing notes set
    # just above -- so testing it here skipped the verify (and the commit-point repair)
    # for exactly the jobs that carry a note, and they reached readiness with no report
    # at all. Only an IR that will not parse has nothing to verify.
    if parsed.ir is None:
        return out
    from factory_pipeline import verify_with_reprojection

    report = verify_with_reprojection(
        parsed.ir,
        cv_page=cv_page,
        ocr_text=ocr_text,
        vision_degraded=bool(meta.get("vision_degraded")),
        operator_confirmed=operator_confirmed,
    )
    # THE LAST VERIFY IS THE FIRST PLACE SOME OF THESE CODES APPEAR, so it has to be a
    # place the repair can run. The pipeline repairs against the report it holds during
    # Mechanical Review; this one is computed later, on the IR as it finally stands, and
    # it can surface a fault the earlier report did not have.
    #
    # MEASURED 2026-09-13 on 596-260702-3147-BIN. Its pipeline-time report said
    # `path_geometry_invalid`; by the time the IR reached here it said
    # `dimension_target_not_a_rect` + `dimension_mismatch` -- and the operator that
    # answers those never ran, because the codes that summon it did not exist yet when
    # the repair lane was asked. The job shipped an outline 15 % longer than its own
    # stated height. That is the third recorded instance of the same mistake: an
    # operator that exists and cannot be reached (`_REPAIRABLE` in the review stage,
    # and `repair_unbuildable_geometry`'s own docstring).
    #
    # Not when the operator has CONFIRMED: their IR is theirs, reshaping its outline
    # underneath them would undo a decision they made on purpose, and the acceptance
    # rule would be comparing a softened report against an unsoftened one.
    if not operator_confirmed:
        from factory_pipeline import repair_unbuildable_geometry

        _repaired = repair_unbuildable_geometry(
            parsed.ir,
            report,
            ocr_text=ocr_text,
            cv_page=cv_page,
            vision_degraded=bool(meta.get("vision_degraded")),
        )
        if _repaired is not None:
            _ir, report = _repaired
            parsed = parse_sketch_ir(_ir.model_dump())
            if parsed.ir is None:
                parsed = parse_sketch_ir(out)
                report = verify_with_reprojection(
                    parsed.ir,
                    cv_page=cv_page,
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
    refreshed["metadata"] = refreshed_meta
    # The evidence behind the model, beside the score that counts its contradictions
    # (K4). Recorded for the corpus to set a threshold on; it gates nothing yet.
    try:
        from factory_kernel.standing_notes import evidence_summary

        refreshed_meta["evidence"] = evidence_summary(refreshed)
    except Exception:  # noqa: BLE001 -- a record is never worth failing a job for
        pass
    # ASK THE RECORD AGAIN, because the record has changed since it was last asked. The
    # standing notes are derived near the top of this function, and the repair above can
    # add exactly the kind of fact they exist to report -- an outline rebuilt to fit its
    # own stated size. MEASURED 2026-09-13 on 596-260702-3147-BIN: its outline was
    # re-seated, `outline_reseated_in_extent` was on the metadata, and the job shipped
    # `quote_ready` with an EMPTY worklist, because the only other place the list is
    # rebuilt is the branch for a report that FAILED -- and this one now passes.
    from factory_kernel.standing_notes import with_standing_notes

    refreshed["clarify"] = with_standing_notes(refreshed, list(refreshed.get("clarify") or []))
    # Drop stale bend_geometry / multi_part hard codes when the solid is already formed.
    ops_now = refreshed.get("ops") or []
    ents_now = refreshed.get("entities") or []
    from factory_kernel.verify import _is_flat_polygon_blank

    # A polygon extruded by its GAUGE is a flat blank, not a formed part (F2).
    formed = any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in ops_now) or (
        any(isinstance(e, dict) and e.get("kind") == "polygon" for e in ents_now)
        and any(isinstance(o, dict) and o.get("kind") == "extrude" for o in ops_now)
        and not _is_flat_polygon_blank(parsed.ir)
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
    # WARNINGS THAT SAY "DO NOT QUOTE" reach the worklist. Only errors were copied above,
    # so a verify that said "check the hole pattern against the sheet before quoting"
    # passed as clean: KS-452 page 1 describes twelve perimeter holes in words, the model
    # placed two, and the only finding was this warning (audit 2026-09-24, A2). They stay
    # warnings -- severity, score and the repair lanes are unchanged -- and like every
    # "confirm this" note they are answered by an operator who confirms the model.
    if not operator_confirmed:
        clarify = list(refreshed.get("clarify") or [])
        codes = {c.get("code") for c in clarify if isinstance(c, dict)}
        for issue in report_dict.get("issues") or []:
            if not isinstance(issue, dict):
                continue
            code = str(issue.get("code") or "")
            if code in _REVIEW_REQUIRED_WARN_CODES and code not in codes:
                clarify.append({
                    "code": code,
                    "message_en": str(issue.get("message_en") or code),
                    "message_ja": str(issue.get("message_ja") or ""),
                })
                codes.add(code)
        refreshed["clarify"] = clarify
    return refreshed


#: Verify warnings whose own text tells the operator not to quote yet. Copied into the
#: worklist at the commit point (see `_refresh_verify_on_operator_ir`).
_REVIEW_REQUIRED_WARN_CODES: frozenset[str] = frozenset({
    "holes_described_not_placed",
    "slot_length_note",
    "hole_position",
})


# After HITL validation the human has reviewed every element, so only genuinely
# UN-EMITTABLE gates block CAD generation — everything else (dimensions, holes,
# material, quantity, tolerances) is a review concern the operator already
# answered and is kept as an advisory warning on the ready job (design §7).
def _spec_text_or_note(ir: Any, *, email_context: str = "", locale: str = "ja") -> dict[str, str]:
    """`build_spec_text`, or a spec that says why it could not be written.

    The spec text is a RENDERING of the model, and a rendering must never take the job
    down. MEASURED 2026-09-12: an 80 x 80 flange whose vision path carried an impossible
    arc reached this line with a model, a verify report and a clarify list -- and
    `resolve()` raised inside the spec text, so the operator got FAILED and no geometry
    instead of a flagged part.
    """
    try:
        return build_spec_text(ir, email_context=email_context, locale=locale)
    except Exception as exc:  # noqa: BLE001 -- the model stands; the text says why
        why = f"{type(exc).__name__}: {exc}"
        ja = f"【図面仕様】仕様テキストを生成できませんでした（{why}）。3Dモデルと検証結果を確認してください。"
        en = f"[Drawing spec] The spec text could not be rendered ({why}). Review the model and the verify report."
        return {"ja": ja, "en": en, "text": ja if locale.startswith("ja") else en}


def _outage_clarify(result: ValidationResult) -> list[Any]:
    """The clarify items that say a SERVICE was down, on a run that produced no geometry.

    An outage is not a review: nothing the operator confirms in the panel brings the OCR
    back. Such a job is FAILED with the reason in `errors`, so the rail says "retry" and
    not "needs your review" (2026-09-11 -- every upload during a tunnel drop was shown as
    a drawing with no geometry).
    """
    if result.ir is not None and result.ir.entities:
        return []
    return [c for c in (result.clarify or []) if is_infrastructure_code(getattr(c, "code", ""))]


_HITL_HARD_CODES = frozenset({
    "no_entities", "invalid_ir", "emit_failed", "emit_empty",
    "extrude_height", "synthetic_dimension",
})


async def _finalize_job_from_ir_inplace(
    job: JobRecord,
    job_dir: Path,
    ir_dict: dict[str, Any],
    *,
    hitl_validated: bool = False,
    recorder: TraceRecorder | None = None,
) -> None:
    """Validate IR, emit SCAD, render preview; mutate + persist job.

    hitl_validated: the operator validated every element (design §7). Review flags
    they already answered become advisory so Validate always yields a result;
    un-emittable geometry still blocks.

    recorder: receives the CAD Generation stage of the Engineering Trace (ADR-0007).
    """
    rec = recorder or _job_recorder(job, job_dir)
    _set_readiness(job, JobReadiness.DRAFT)
    job.artifact_state = {}
    # A dimension the operator changed or added is theirs; one they round-tripped
    # untouched keeps the machine's provenance. Decided by diff against the stored
    # job, never by blanket — see stamp_operator_dimension_edits.
    from factory_kernel.engineering_ir import stamp_operator_dimension_edits

    ir_dict = stamp_operator_dimension_edits(ir_dict, job.ir if isinstance(job.ir, dict) else None)
    # Operator clarify / Generate design always re-verifies the submitted IR — against
    # the drawing's ink too (§6), on the page the pipeline already rendered.
    ir_dict = _refresh_verify_on_operator_ir(
        ir_dict, cv_page=cv_page_for_job(job_dir, job.source_filename)
    )
    result = parse_sketch_ir(ir_dict)
    # HITL: once the operator validated every element, force CAD generation as long
    # as the geometry is emittable — parse_sketch_ir returns ok=False for ANY review
    # clarify (material/quantity/dimension_mismatch), which must not re-block here.
    hitl_emittable = bool(
        hitl_validated
        and result.ir is not None
        and result.ir.entities
        and not ({c.code for c in (result.ir.clarify or [])} & _HITL_HARD_CODES)
    )
    # ALWAYS EMIT, NEVER CLAIM (founder directive, 2026-09-05). The operator's job is to
    # CORRECT a model, not to unblock its generation — a job that stops before emit hands
    # them a clarify list and no geometry to check it against. So the HITL-emittable path
    # becomes the default: whenever a solid can be built, it is, and readiness (never
    # status) carries the honesty. `blocks_geometry` is the one remaining refusal, for
    # the case where there is genuinely nothing to model.
    emit_under_review = bool(
        always_emit()
        and result.ir is not None
        and result.ir.entities
        and not blocks_geometry([c.code for c in (result.ir.clarify or [])])
    )
    emittable = hitl_emittable or emit_under_review
    if not result.ok and not emittable:
        outage = _outage_clarify(result)
        job.status = JobStatus.FAILED if outage else (
            JobStatus.NEEDS_CLARIFY if result.clarify else JobStatus.FAILED
        )
        _set_readiness(
            job,
            JobReadiness.REVIEW_REQUIRED if (result.clarify and not outage) else JobReadiness.DRAFT,
        )
        job.errors = list(result.errors or []) + [
            f"{c.code}: {c.message_en}" for c in outage
        ]
        job.clarify = [c.model_dump() for c in result.clarify]
        job.tolerance = None
        if result.ir:
            job.ir = result.ir.model_dump()
            _apply_doc_provenance(job, job.ir)
        _save_job(job)
        if job.status == JobStatus.NEEDS_CLARIFY and job.ir:
            await _try_clarify_preview(job, job_dir, job.ir)
        _finish_trace(job, job_dir, rec)
        return

    assert result.ir is not None
    meta = result.ir.metadata or {}
    clarify_codes = [c.code for c in (result.ir.clarify or [])]
    verify_ok = True
    if isinstance(meta, dict):
        vr = meta.get("verify_report")
        if isinstance(vr, dict):
            verify_ok = bool(vr.get("ok", True))
    # HITL-validated jobs skip the review re-block entirely (operator is authority);
    # only the un-emittable gates above could have stopped them.
    review_block = (
        is_blocking(clarify_codes)
        or (isinstance(meta, dict) and meta.get("vision_degraded"))
        or not verify_ok
    )
    if not emittable and review_block:
        job.ir = result.ir.model_dump()
        _apply_doc_provenance(job, job.ir)
        job.clarify = [c.model_dump() for c in result.ir.clarify]
        job.status = JobStatus.NEEDS_CLARIFY
        _set_readiness(job, JobReadiness.REVIEW_REQUIRED)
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
        job.spec_text = _spec_text_or_note(result.ir, email_context=combined_ctx, locale="ja")
        _save_job(job)
        if job.ir:
            await _try_clarify_preview(job, job_dir, job.ir)
        _finish_trace(job, job_dir, rec)
        return

    job.ir = result.ir.model_dump()
    _apply_doc_provenance(job, job.ir)
    # A clean run carries only what its own record requires. A run emitting UNDER REVIEW
    # keeps every code: they are the reason a human is being asked to look, and clearing
    # them would hand the operator a flawed model that reports nothing wrong with it.
    #
    # `[]` FOR A CLEAN RUN THREW AWAY THE STANDING NOTES TOO, and those are the ones a
    # clean run most needs -- they say what the reading did to itself, which is invisible
    # in a model that verifies. MEASURED 2026-09-13 on 596-260702-3147-BIN: its outline
    # was rebuilt to fit its own stated height, `outline_reseated_note` was on the IR,
    # and the job shipped `quote_ready` with an EMPTY worklist. This is the second half
    # of the fix recorded above `standing_notes` in `_refresh_verify_on_operator_ir`:
    # deriving them is no use if the last hand-off drops them.
    from factory_kernel.standing_notes import standing_notes

    job.clarify = (
        [c.model_dump() for c in (result.ir.clarify or [])]
        if review_block
        else standing_notes(result.ir.model_dump())
    )
    job.tolerance = build_tolerance_report(result.ir)
    ctx = job.email_context or ""
    doc_ctx = ""
    meta = result.ir.metadata or {}
    if isinstance(meta, dict):
        doc_ctx = str(meta.get("document_context_text") or "")
        vr = meta.get("verify_report")
        if isinstance(vr, dict):
            job.verify_report = vr
    combined_ctx = "\n\n".join(x for x in (ctx, doc_ctx) if x.strip())
    job.spec_text = _spec_text_or_note(result.ir, email_context=combined_ctx, locale="ja")
    job.status = JobStatus.EMITTING
    _save_job(job)

    # ── CAD Generation (deterministic emit + compile) ─────────────────────────
    with rec.stage(StageId.CAD_GENERATION) as _st:
        scad = emit_openscad(result.ir)
        cadquery_src = emit_cadquery(result.ir)
        dxf_src = emit_dxf(result.ir)
        cv_scad = compile_verify(scad, lang="openscad")
        cv_cq = compile_verify(cadquery_src, lang="python")
        resolved_ops = [
            str(getattr(op, "kind", "")) for op in (result.ir.ops or [])
        ]
        _st.set_input(refs=["sketch_ir"], hitl_validated=hitl_validated)
        _st.set_understanding({
            "operations": resolved_ops,
            "entities": len(result.ir.entities or []),
            "features": len(result.ir.features or []),
            "emitters": ["openscad", "cadquery", "dxf"],
            "scad_compiles": bool(cv_scad.get("ok")),
            "cadquery_compiles": bool(cv_cq.get("ok")),
        })
        _st.set_confidence(
            1.0 if (cv_scad.get("ok") and cv_cq.get("ok")) else 0.0,
            basis="both emitters compiled (deterministic — emit is not a model)",
        )
        _st.set_output(scad_chars=len(scad), cadquery_chars=len(cadquery_src))
        if not cv_scad.get("ok"):
            _st.set_status(StageStatus.FAIL)
            _st.set_next_action(NextAction.ESCALATE)
            _st.warn(
                "scad_compile_failed", severity="error",
                en=str(cv_scad.get("stderr", "invalid scad"))[:400],
                ja="OpenSCADのコンパイルに失敗しました。",
            )
        elif not cv_cq.get("ok"):
            _st.set_status(StageStatus.FAIL)
            _st.set_next_action(NextAction.ESCALATE)
            _st.warn(
                "cadquery_compile_failed", severity="error",
                en=str(cv_cq.get("stderr", "invalid cadquery"))[:400],
                ja="CadQueryのコンパイルに失敗しました。",
            )

    if not cv_scad.get("ok"):
        job.status = JobStatus.FAILED
        job.errors = [f"scad_compile_failed: {cv_scad.get('stderr', 'invalid scad')}"]
        job.ir = result.ir.model_dump()
        _save_job(job)
        _finish_trace(job, job_dir, rec)
        return
    if not cv_cq.get("ok"):
        job.status = JobStatus.FAILED
        job.errors = [f"cadquery_compile_failed: {cv_cq.get('stderr', 'invalid cadquery')}"]
        job.ir = result.ir.model_dump()
        _save_job(job)
        _finish_trace(job, job_dir, rec)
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
    # Every artifact of an EARLIER finalize goes first, not only the preview. The
    # readiness gate checks that the files exist, so an STL or STEP left by the last run
    # passed for this IR when the render or compile failed to overwrite it -- the old
    # solid served as the new one (audit 2026-09-24, A6).
    for stale in ("preview.png", "model.stl", "model.step"):
        stale_path = job_dir / stale
        if stale_path.exists():
            stale_path.unlink()
    job.step_available = False
    try:
        render_info = await _render_scad(scad, include_stl=True)
        job.render_job_id = render_info.get("job_id")
        stl_bytes = render_info.get("stl_bytes")
        if stl_bytes:
            (job_dir / "model.stl").write_bytes(stl_bytes)
        elif render_info.get("stl_path") and job.render_job_id:
            local_stl = job_dir / "model.stl"
            async with httpx.AsyncClient(timeout=60.0) as client:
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
            metrics = compile_info.get("geometry_metrics")
            job.geometry_metrics = metrics if isinstance(metrics, dict) else None
            if compile_info.get("dxf_ok"):
                job.dxf_available = True
            async with httpx.AsyncClient(timeout=60.0) as client:
                if job.compile_job_id and job.step_available:
                    resp = await client.get(f"{COMPILE_URL}/step/{job.compile_job_id}")
                    if resp.status_code == 200:
                        (job_dir / "model.step").write_bytes(resp.content)
                    else:
                        job.step_available = False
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
    _finalize_readiness(job, job_dir, hitl_validated=hitl_validated)
    _save_job(job)
    _finish_trace(job, job_dir, rec)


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
    # A formed profile may preview while bend metadata is advisory, but a
    # multi-part sheet must never display a potentially wrong selected solid.
    block_codes = _NO_PREVIEW_CODES - ({"bend_geometry"} if formed else set())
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
        stl_bytes = render_info.get("stl_bytes")
        if stl_bytes:
            (job_dir / "model.stl").write_bytes(stl_bytes)
        elif render_info.get("stl_path") and job.render_job_id:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.get(f"{RENDER_URL}/stl/{job.render_job_id}")
                if resp.status_code == 200:
                    (job_dir / "model.stl").write_bytes(resp.content)
        if job.errors:
            job.errors = [e for e in job.errors if not e.startswith("preview_unavailable:")]
    except Exception as exc:  # noqa: BLE001
        job.errors = list(job.errors or []) + [f"preview_unavailable: {exc}"]
    _save_job(job)


def _apply_extraction_result(job: JobRecord, result: Any) -> None:
    """Persist hybrid extraction outcome (clarify, fail, or ready for finalize)."""
    from factory_kernel.hole_normalize import holes_off_plate_count
    from factory_kernel.resolve import materialize_dimensions
    from factory_pipeline import verify_with_reprojection
    from reprojection_masks import edge_scorer_for

    cv_page = cv_page_for_job(_job_path(job.id), job.source_filename)

    def _persist_ir(raw: dict[str, Any]) -> dict[str, Any]:
        """Sync labeled dims into entities and drop false disk holes_off_plate."""
        ir_dict = dict(raw) if isinstance(raw, dict) else {}
        # Last-chance flange bolt repair — Pipeline/VLM CV can leave partial Hough
        # holes even when OCR clearly has 「2×3-の6」 / P.C.D.
        try:
            from engineering_parser.cv_live import (
                family_for_bolt_repair,
                repair_disk_bolts_from_ocr,
            )

            meta0 = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
            ocr0 = _ocr_text_from_ir_meta(meta0)
            # The VLM route never writes `metadata.part_family`, so this was "unknown" for
            # every VLM job and any `n-φ` count made it a disk -- even a plate the
            # conductor had called a plate (audit 2026-09-24, E1).
            family0 = family_for_bolt_repair(meta0.get("part_family"), ir_dict, ocr0)
            repaired0, bolt_meta0 = repair_disk_bolts_from_ocr(ir_dict, ocr0, part_family=family0)
            if bolt_meta0.get("ocr_bolt_repair") and isinstance(repaired0, dict):
                ir_dict = repaired0
                md0 = dict(ir_dict.get("metadata") or {}) if isinstance(ir_dict.get("metadata"), dict) else {}
                md0.update(bolt_meta0)
                md0["cv_applied"] = True
                md0["cv_role"] = "ocr_pcd_bolts"
                # `vision_degraded` is KEPT. It was popped here ("geometry was
                # inferred"), which contradicted `_fallback_disk_ir` ("stays degraded so
                # review still owns it"): a hole repair does not make the vision lane
                # healthy (audit 2026-09-24, E1).
                ir_dict["metadata"] = md0
        except Exception:  # noqa: BLE001 — fail-soft; keep extracted IR
            pass

        ir_dict = materialize_dimensions(ir_dict, view_scorer=edge_scorer_for(cv_page))
        off = holes_off_plate_count(ir_dict)
        if off == 0:
            ir_dict["clarify"] = [
                c
                for c in (ir_dict.get("clarify") or [])
                if not (isinstance(c, dict) and c.get("code") == "holes_off_plate")
            ]
            meta = dict(ir_dict.get("metadata") or {}) if isinstance(ir_dict.get("metadata"), dict) else {}
            vr = meta.get("verify_report")
            if isinstance(vr, dict) and isinstance(vr.get("issues"), list):
                issues = [
                    i
                    for i in vr["issues"]
                    if not (isinstance(i, dict) and i.get("code") == "holes_off_plate")
                ]
                hard = [i for i in issues if isinstance(i, dict) and i.get("severity") == "error"]
                meta["verify_report"] = {**vr, "issues": issues, "ok": len(hard) == 0 and bool(vr.get("ok", True))}
                # If only soft/warn issues remain, prefer ok=True when no hard errors.
                if not hard:
                    meta["verify_report"]["ok"] = True
                ir_dict["metadata"] = meta
        # Re-verify when we just repaired bolts so readiness matches geometry.
        try:
            meta1 = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
            if meta1.get("ocr_bolt_repair"):
                from factory_kernel.ir import parse_sketch_ir
                parsed1 = parse_sketch_ir(ir_dict)
                if parsed1.ir is not None:
                    report1 = verify_with_reprojection(
                        parsed1.ir,
                        cv_page=cv_page,
                        ocr_text=_ocr_text_from_ir_meta(meta1),
                        vision_degraded=bool(meta1.get("vision_degraded")),
                    )
                    dumped = parsed1.ir.model_dump()
                    md1 = dict(dumped.get("metadata") or {})
                    md1.update(
                        {
                            k: v
                            for k, v in meta1.items()
                            if str(k).startswith("ocr_bolt") or str(k).startswith("cv_")
                        }
                    )
                    md1["verify_report"] = report1.to_dict() if hasattr(report1, "to_dict") else dict(report1)
                    dumped["metadata"] = md1
                    # Same rule as `_refresh_verify_on_operator_ir`: rebuilt from verify,
                    # plus what the IR's own record requires.
                    from factory_kernel.standing_notes import with_standing_notes

                    dumped["clarify"] = with_standing_notes(dumped, [
                        {
                            "code": i.code,
                            "message_en": i.message_en,
                            "message_ja": i.message_ja,
                        }
                        for i in (report1.issues or [])
                        if getattr(i, "severity", "") == "error"
                    ])
                    ir_dict = dumped
        except Exception:  # noqa: BLE001
            pass
        return ir_dict

    if not result.ok:
        outage = _outage_clarify(result)
        job.status = JobStatus.FAILED if outage else (
            JobStatus.NEEDS_CLARIFY if result.clarify else JobStatus.FAILED
        )
        _set_readiness(
            job,
            JobReadiness.REVIEW_REQUIRED if (result.clarify and not outage) else JobReadiness.DRAFT,
        )
        job.errors = list(result.errors or []) + [
            f"{c.code}: {c.message_en}" for c in outage
        ]
        job.clarify = [c.model_dump() for c in result.clarify]
        if result.ir:
            ir_dict = _persist_ir(result.ir.model_dump())
            job.ir = ir_dict
            _apply_doc_provenance(job, ir_dict)
            meta = ir_dict.get("metadata") or {}
            if isinstance(meta, dict) and meta.get("verify_report"):
                job.verify_report = meta["verify_report"]
            # Prefer clarify list from materialized IR (holes_off_plate may have cleared).
            if isinstance(ir_dict.get("clarify"), list):
                job.clarify = list(ir_dict["clarify"])
                if job.clarify:
                    job.status = JobStatus.NEEDS_CLARIFY
                    _set_readiness(job, JobReadiness.REVIEW_REQUIRED)
            ctx = job.email_context or ""
            doc_ctx = ""
            if isinstance(meta, dict):
                doc_ctx = str(meta.get("document_context_text") or "")
            combined_ctx = "\n\n".join(x for x in (ctx, doc_ctx) if x.strip())
            from factory_kernel.ir import parse_sketch_ir

            parsed = parse_sketch_ir(ir_dict)
            if parsed.ir is not None:
                job.spec_text = _spec_text_or_note(parsed.ir, email_context=combined_ctx, locale="ja")
        _save_job(job)
        return
    assert result.ir is not None
    ir_dict = _persist_ir(result.ir.model_dump())
    job.ir = ir_dict
    _apply_doc_provenance(job, ir_dict)
    if ir_dict.get("clarify"):
        job.clarify = list(ir_dict["clarify"])
        job.status = JobStatus.NEEDS_CLARIFY
        _set_readiness(job, JobReadiness.REVIEW_REQUIRED)
    meta = ir_dict.get("metadata") or {}
    if isinstance(meta, dict) and meta.get("verify_report"):
        job.verify_report = meta["verify_report"]


def _render_pdf_local(job_dir: Path, pdf_path: Path) -> list[Path]:
    """pypdfium2 fallback when the ingest render sidecar is unreachable (dev hosts
    without the container). Same output layout as the sidecar path."""
    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    doc = pdfium.PdfDocument(pdf_path.read_bytes())
    paths: list[Path] = []
    try:
        scale = FACTORY_SKETCH_RENDER_DPI / 72.0
        for i in range(min(len(doc), FACTORY_MAX_SKETCH_PAGES)):
            image = doc[i].render(scale=scale).to_pil().convert("RGB")
            out = job_dir / f"{pdf_path.stem}-page{i + 1}.png"
            image.save(str(out), format="PNG")
            paths.append(out)
    finally:
        doc.close()
    return paths


async def _render_pdf_pages_for_job(job_dir: Path, pdf_path: Path) -> list[Path]:
    """Render a PDF into per-page PNGs for vision. Keeps original PDF for OCR.
    Prefers the ingest render sidecar; falls back to local pypdfium2 when the
    sidecar is unreachable (connection error), so dev hosts work without Docker."""
    data = pdf_path.read_bytes()
    paths: list[Path] = []
    page_count = 1
    try:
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
    except httpx.TransportError as exc:
        # TransportError, not a hand-picked tuple. The old catch listed ConnectError,
        # ConnectTimeout and ReadError, so a sidecar that ACCEPTED the connection and then
        # dropped it raised RemoteProtocolError straight past the fallback and killed the
        # job. Measured 2026-09-06: that took 3 of the 5 customer drawings to `failed` in
        # ~5 s with "Server disconnected without sending a response" and no other clue.
        # Every transport-level failure means the same thing here — the sidecar did not
        # answer — and the docstring already promised to fall back on it.
        log(
            f"[factory] ingest render unreachable ({INGEST_URL}: "
            f"{type(exc).__name__}) — local pypdfium2 fallback"
        )
        return _render_pdf_local(job_dir, pdf_path)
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


async def _run_upload_pipeline(
    job_id: str,
    tenant_id: str,
    product: str,
    selected_part_id: str | None = None,
) -> None:
    """Background: OCR + vision extract → verify/redo → finalize or clarify."""
    async with _JOB_SEM:
        await _run_upload_pipeline_unlocked(job_id, tenant_id, product, selected_part_id)


async def _run_upload_pipeline_unlocked(
    job_id: str,
    tenant_id: str,
    product: str,
    selected_part_id: str | None = None,
) -> None:
    job = _load_job(job_id)
    job_dir = _job_path(job_id)
    # A fresh upload starts a fresh Engineering Trace; re-extraction of the same
    # job (part selection, split) starts a new run rather than appending to the
    # previous one, because the input fingerprint changed.
    rec = _job_recorder(job, job_dir, fresh=True)
    # The job's own A/B config, for exactly this run — see factory_kernel.switches.
    with override_switches(job.switches):
        await _run_upload_pipeline_switched(job, job_dir, rec, tenant_id, product, selected_part_id)


async def _run_upload_pipeline_switched(
    job: JobRecord,
    job_dir: Path,
    rec: Any,
    tenant_id: str,
    product: str,
    selected_part_id: str | None,
) -> None:
    job_id = job.id
    try:
        document_path, vision_images = await _image_paths_for_job(job_dir, job.source_filename)
        log(
            f"[factory] job={job_id} extract start source={document_path.name} vision_pages={len(vision_images)}",
        )
        result = await asyncio.wait_for(
            run_factory_fugu_pipeline(
                document_path,
                tenant_id=tenant_id,
                product=product,
                ingest_url=INGEST_URL,
                vision_images=vision_images,
                source_name=job.source_filename or document_path.name,
                selected_part_id=selected_part_id,
                recorder=rec,
            ),
            timeout=PIPELINE_TIMEOUT_S,
        )
        log(f"[factory] job={job_id} extract done ok={result.ok}")
        if result.ir:
            ir_dict = result.ir.model_dump()
            _apply_doc_provenance(job, ir_dict)
            meta = result.ir.metadata or {}
            if isinstance(meta, dict) and meta.get("verify_report"):
                job.verify_report = meta["verify_report"]
            fugu = meta.get("fugu") if isinstance(meta, dict) else {}
            if isinstance(fugu, dict) and fugu.get("doc_lane"):
                log(
                    f"[factory] job={job_id} doc_lane={fugu.get('doc_lane')} "
                    f"pages={job.doc_pages} chars={job.doc_chars}",
                )
            _save_job(job)
        if not result.ok:
            # Any unresolved extraction question remains review-required. Draft
            # previews may still render, but manufacturing outputs never promote.
            _apply_extraction_result(job, result)
            # OCR bolt repair inside _persist_ir can clear verify — promote then.
            vr = job.verify_report if isinstance(job.verify_report, dict) else {}
            meta = (job.ir or {}).get("metadata") if isinstance(job.ir, dict) else {}
            if not vr and isinstance(meta, dict) and isinstance(meta.get("verify_report"), dict):
                vr = meta["verify_report"]
            # ALWAYS EMIT, NEVER CLAIM — on the path users actually use.
            #
            # The clean promotion below requires verify to pass AND no clarify at all, so
            # every job with an open question stopped here with no geometry. That is the
            # behaviour the directive removed, and it was fixed only in
            # `_finalize_job_from_ir_inplace` — which this path reaches solely through the
            # condition below. `/jobs/from-ir` got the change; `/jobs` did not, and the
            # smoke that proved it passed because it tested from-ir. Measured on the
            # container 2026-09-06: two drawings produced an IR with a real plate and were
            # still handed to the operator as `needs_clarify` with no SCAD, no STL, no STEP.
            _codes = [
                str(c.get("code") or "") for c in (job.clarify or []) if isinstance(c, dict)
            ] + [str(c) for c in (job.blocking_clarify_codes or [])]
            emit_under_review = bool(
                always_emit()
                and isinstance(job.ir, dict)
                and (job.ir.get("entities") or [])
                and not blocks_geometry(_codes)
            )
            clean_promote = (
                isinstance(vr, dict)
                and vr.get("ok")
                and not (job.clarify or [])
                and not (job.blocking_clarify_codes or [])
            )
            if job.ir and (clean_promote or emit_under_review):
                await _finalize_job_from_ir_inplace(job, job_dir, job.ir, recorder=rec)
                log(
                    f"[factory] job={job_id} "
                    f"{'promoted-after-bolt-repair' if clean_promote else 'emitted-under-review'} "
                    f"status={job.status} readiness={job.readiness}"
                )
                if vision_images:
                    hero = _hero_vision_image(vision_images, job.ir)
                    await _try_mesh_preview(job, job_dir, hero)
                _finish_trace(job, job_dir, rec)
                return
            if job.status == JobStatus.NEEDS_CLARIFY and job.ir:
                await _try_clarify_preview(job, job_dir, job.ir)
            if vision_images:
                hero = _hero_vision_image(vision_images, job.ir)
                await _try_mesh_preview(job, job_dir, hero)
            _finish_trace(job, job_dir, rec)
            return
        await _finalize_job_from_ir_inplace(job, job_dir, result.ir.model_dump(), recorder=rec)
        log(f"[factory] job={job_id} finalized status={job.status}")
        if vision_images:
            hero = _hero_vision_image(vision_images, job.ir)
            await _try_mesh_preview(job, job_dir, hero)
    except TimeoutError:
        job.status = JobStatus.FAILED
        _set_readiness(job, JobReadiness.DRAFT)
        job.errors = [f"pipeline_timeout: exceeded {PIPELINE_TIMEOUT_S:.0f}s"]
        _save_job(job)
        _finish_trace(job, job_dir, rec)
        log(f"[factory] job={job_id} timeout after {PIPELINE_TIMEOUT_S:.0f}s")
    except Exception as exc:  # noqa: BLE001
        job.status = JobStatus.FAILED
        _set_readiness(job, JobReadiness.DRAFT)
        job.errors = [f"pipeline_failed: {exc}"]
        _save_job(job)
        _finish_trace(job, job_dir, rec)
        # The message alone said "Server disconnected without sending a response" and
        # named neither the call nor the line, which cost a container run to diagnose.
        log(f"[factory] job={job_id} failed: {type(exc).__name__}: {exc}")
        for _line in traceback.format_exc().splitlines():
            log(f"[factory]   {_line}")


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
    # encoding is explicit — the default locale codec (cp1252 on Windows) raises
    # UnicodeDecodeError on JA titles / φ / ° and turns a job read into a 500.
    job = JobRecord.model_validate_json(path.read_text(encoding="utf-8"))
    # Tenant wall: when the caller presents a tenant (Core BE always does), it
    # must match the job's owner. A mismatch is a 404 (never reveal existence).
    if tenant_id is not None and job.tenant_id is not None and job.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="job not found")
    return job


def _save_job(job: JobRecord) -> None:
    d = _job_path(job.id)
    d.mkdir(parents=True, exist_ok=True)
    job.updated_at = datetime.now(timezone.utc).isoformat()
    # ATOMIC write: write_text() truncates first, so a concurrent GET /jobs/{id}
    # (the operator UI / an eval poller) can read a 0-byte file mid-write and 500.
    # Write to a temp file in the same dir, then os.replace() — atomic on POSIX and
    # on Windows (MoveFileEx semantics). encoding is explicit: the default is the
    # locale codec (cp1252 on Windows), which mangles JA/φ/° job payloads.
    final = d / "job.json"
    tmp = d / f".job.json.{uuid.uuid4().hex}.tmp"
    try:
        tmp.write_text(job.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)


def _fail_orphaned_jobs() -> int:
    """BackgroundTasks are process-local; after a restart, in-flight jobs are dead."""
    count = 0
    for path in DATA_DIR.glob("*/job.json"):
        try:
            job = JobRecord.model_validate_json(path.read_text(encoding="utf-8"))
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
        log(f"[factory] marked {marked} orphaned in-flight jobs as failed")


_OPENSCAD_BIN = os.environ.get("FACTORY_OPENSCAD_BIN", "")


def _local_openscad_bin() -> str | None:
    """Locate a local OpenSCAD binary for the render fallback (dev hosts without
    the Docker render sidecar). STL export needs no X display."""
    if _OPENSCAD_BIN and Path(_OPENSCAD_BIN).is_file():
        return _OPENSCAD_BIN
    found = shutil.which("openscad")
    if found:
        return found
    for cand in (
        "D:/tools/openscad/openscad-2021.01/openscad.exe",
        "C:/Program Files/OpenSCAD/openscad.exe",
    ):
        if Path(cand).is_file():
            return cand
    return None


def _render_scad_local(scad: str) -> bytes | None:
    """Run local openscad → binary STL bytes. Returns None if unavailable/failed."""
    binpath = _local_openscad_bin()
    if not binpath:
        return None
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory(prefix="factory-scad-") as td:
        scad_path = Path(td) / "model.scad"
        stl_path = Path(td) / "model.stl"
        scad_path.write_text(scad, encoding="utf-8")
        try:
            subprocess.run(
                [binpath, "-o", str(stl_path), "--export-format", "binstl", str(scad_path)],
                capture_output=True, timeout=120, check=False,
            )
        except Exception:  # noqa: BLE001 — fail-soft to no-preview
            return None
        if stl_path.is_file() and stl_path.stat().st_size > 0:
            return stl_path.read_bytes()
    return None


async def _render_scad(scad: str, *, include_stl: bool = False) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{RENDER_URL}/render",
                json={"scad": scad, "include_stl": include_stl},
            )
            if resp.status_code >= 400:
                raise RuntimeError(resp.text)
            return resp.json()
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError):
        # Render sidecar unreachable → local OpenSCAD STL fallback (no Docker).
        stl = _render_scad_local(scad) if include_stl else None
        if stl is not None:
            log("[factory] render sidecar unreachable — local OpenSCAD STL fallback")
            return {"job_id": None, "stl_path": "local", "stl_bytes": stl}
        raise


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
def health() -> dict[str, Any]:
    samples = list_samples_payload()
    active = failed_recent = review_required = 0
    cutoff = datetime.now(timezone.utc).timestamp() - 86_400
    for path in DATA_DIR.glob("*/job.json"):
        try:
            job = JobRecord.model_validate_json(path.read_text(encoding="utf-8"))
            updated = datetime.fromisoformat(job.updated_at).timestamp()
        except Exception:
            continue
        if job.status in {JobStatus.PENDING, JobStatus.EXTRACTING, JobStatus.EMITTING, JobStatus.RENDERING}:
            active += 1
        if job.status == JobStatus.FAILED and updated >= cutoff:
            failed_recent += 1
        if job.readiness == JobReadiness.REVIEW_REQUIRED:
            review_required += 1
    gemma_payload: dict[str, Any] = {}
    try:
        from gemma_residency import probe_gemma_sync, residency_health_payload
        from gemma12b_auto_warm import probe_gemma12b_sync, residency_health_payload as g12_health

        gemma_status = probe_gemma_sync(GENIUS_URL)
        gemma_payload = residency_health_payload(gemma_status)
        gemma_payload.update(g12_health(warm=probe_gemma12b_sync()))
    except Exception:  # noqa: BLE001 — health must never fail closed on probe
        gemma_payload = {
            "gemma_residency_policy": "warm_required",
            "gemma_residency": "unknown",
            "gemma12b_residency_policy": "cold_ok_auto_warm",
            "gemma12b_residency": "unknown",
            "qwen_residency_policy": "cold_ok_auto_warm",
        }
    return {
        "status": "ok",
        "mesh_enabled": FACTORY_MESH_ENABLED,
        "mesh_url": MESH_URL or "",
        "genius_url": GENIUS_URL,
        "qwen9b_vl_url": os.environ.get("FACTORY_QWEN9B_VL_URL", "") or "",
        "qwen9b_vl_model": os.environ.get("FACTORY_QWEN9B_VL_MODEL", "") or "",
        "vision_backend": os.environ.get("FACTORY_VISION_BACKEND", "") or "",
        "spark_url": os.environ.get("FACTORY_SPARK_URL")
        or os.environ.get("SHINRAI_SPARK_URL")
        or "",
        "compile_url": COMPILE_URL,
        "compile_enabled": COMPILE_ENABLED,
        "samples_available": samples["sample_count"],
        "active_jobs": active,
        "failed_jobs_24h": failed_recent,
        "review_required_jobs": review_required,
        **gemma_payload,
    }


@app.get("/samples")
def list_samples() -> dict[str, Any]:
    return list_samples_payload()


@app.get("/corpus")
def list_corpus() -> dict[str, Any]:
    """The 69 raw customer drawings (AIテストデータ) — run through the real pipeline."""
    return list_corpus_payload()


@app.get("/corpus/{slug}/source")
def get_corpus_source(slug: str) -> FileResponse:
    try:
        drawing = get_corpus_drawing(slug)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="drawing not found") from exc
    return FileResponse(drawing.pdf_path, media_type="application/pdf", filename=drawing.filename)


@app.post("/corpus/{slug}/job")
async def create_job_from_corpus(
    slug: str,
    background_tasks: BackgroundTasks,
    x_shinrai_tenant: str = Header(default="factory-local"),
    x_shinrai_product: str = Header(default="factory"),
) -> JSONResponse:
    """Stage a customer drawing and run the FULL extraction pipeline (not golden IR)."""
    from vision_guard import vision_down_reason

    _down = await vision_down_reason()
    if _down:
        raise HTTPException(status_code=503, detail=f"vision_model_down: {_down}")
    if not CORPUS_SLUG_RE.match(slug):
        raise HTTPException(status_code=400, detail="invalid corpus slug")
    try:
        drawing = get_corpus_drawing(slug)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="drawing not found") from exc

    job_id = uuid.uuid4().hex
    job_dir = _job_path(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    # stage the source PDF under a sanitized name (real filenames carry JA + spaces)
    safe_name = f"{drawing.slug}.pdf"
    shutil.copy2(drawing.pdf_path, job_dir / safe_name)
    job = JobRecord(
        id=job_id,
        status=JobStatus.EXTRACTING,
        created_at=datetime.now(timezone.utc).isoformat(),
        updated_at=datetime.now(timezone.utc).isoformat(),
        source_filename=safe_name,
        tenant_id=x_shinrai_tenant,
    )
    _save_job(job)
    background_tasks.add_task(_run_upload_pipeline, job_id, x_shinrai_tenant, x_shinrai_product)
    return JSONResponse(status_code=202, content=job.model_dump())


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


async def prewarm_factory_vlm() -> str:
    """§7.3.1 — start the VLM alias load at INTAKE, not on the first job's request path.

    Today ``ensure_factory_vlm_ready`` runs inside extraction: the alias load (~10-25 s of
    probe-and-backoff) happens with the pipeline already waiting on it, so the operator
    pays it serialised in front of the work. Fired here, it overlaps the OCR/ingest phase
    that has to run first anyway, and by the time extraction wants the model it is warm.

    Fire-and-forget, and deliberately so:

    * it must never fail an upload. A cold VLM is a slow job, not a rejected one, and
      extraction still calls the real ``ensure_factory_vlm_ready`` — this is a head start,
      not a substitute for the check;
    * it must never block the 202. The upload response is what tells the FE the job
      exists, and holding it for a model load would trade the exact latency we are
      removing for a worse one.

    Returns a short reason string for the log, never raises.
    """
    try:
        from factory_vlm_spark import ensure_factory_vlm_ready
    except Exception:  # noqa: BLE001 — no Spark plane configured; nothing to warm
        return "prewarm_unavailable"
    try:
        ready, reason = await ensure_factory_vlm_ready()
        return f"prewarm_{'ready' if ready else 'cold'}:{reason}"
    except Exception as exc:  # noqa: BLE001 — a warm attempt never costs the upload
        return f"prewarm_failed:{type(exc).__name__}"


def _switches_from_header(raw: str | None) -> dict[str, str] | None:
    """The job's switch overrides, or a refusal. Fail closed on purpose: an A/B run that
    quietly fell back to the default config would report a difference never tested."""
    if raw is None or not raw.strip():
        return None
    if not switch_overrides_allowed():
        raise HTTPException(
            status_code=403,
            detail="switch overrides are disabled on this API (FACTORY_ALLOW_SWITCH_OVERRIDES=1 to enable)",
        )
    mapping, rejected = parse_switch_header(raw)
    if rejected:
        raise HTTPException(status_code=400, detail=f"unknown or malformed switches: {rejected}")
    return mapping or None


@app.post("/jobs")
async def create_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    x_shinrai_tenant: str = Header(default="factory-local"),
    x_shinrai_product: str = Header(default="factory"),
    x_factory_switches: str | None = Header(default=None),
) -> JSONResponse:
    """Upload sketch — returns 202 immediately; pipeline runs in background."""
    switches = _switches_from_header(x_factory_switches)
    from vision_guard import vision_down_reason

    _down = await vision_down_reason()
    if _down:
        raise HTTPException(status_code=503, detail=f"vision_model_down: {_down}")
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
        switches=switches,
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
    # §7.3.1 — queued BEFORE the pipeline so the alias load overlaps OCR/ingest instead
    # of serialising in front of extraction.
    background_tasks.add_task(prewarm_factory_vlm)
    background_tasks.add_task(_run_upload_pipeline, job_id, x_shinrai_tenant, x_shinrai_product)
    return JSONResponse(status_code=202, content=job.model_dump())


@app.patch("/jobs/{job_id}/ir")
async def update_job_ir(
    job_id: str,
    body: dict[str, Any],
    background_tasks: BackgroundTasks,
    x_shinrai_tenant: str | None = Header(default=None),
    x_idempotency_key: str | None = Header(default=None),
) -> JSONResponse:
    """Accept operator IR immediately; re-verify/emit/render in background."""
    job = _load_job(job_id, x_shinrai_tenant)
    return _accept_finalize_mutation(
        job,
        background_tasks,
        body,
        _mutation_nonce(x_idempotency_key, body),
    )


class SelectPartBody(BaseModel):
    part_id: str = Field(min_length=1, max_length=80)


@app.get("/jobs/{job_id}/parts")
def get_job_parts(
    job_id: str,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    return JSONResponse(
        {
            "job_id": job.id,
            "parts": job.part_catalog,
            "selected_part_id": job.selected_part_id,
        }
    )


@app.post("/jobs/{job_id}/select-part")
async def select_job_part(
    job_id: str,
    body: SelectPartBody,
    background_tasks: BackgroundTasks,
    x_shinrai_tenant: str | None = Header(default=None),
    x_shinrai_product: str = Header(default="factory"),
) -> JSONResponse:
    """Select one labeled part and re-run extraction on its OCR section."""
    job = _load_job(job_id, x_shinrai_tenant)
    if not any(str(part.get("id")) == body.part_id for part in job.part_catalog):
        raise HTTPException(status_code=422, detail="part_id not found in job catalog")
    job.selected_part_id = body.part_id
    job.status = JobStatus.EXTRACTING
    job.errors = []
    job.clarify = []
    job.scad = None
    job.cadquery = None
    job.render_job_id = None
    job.compile_job_id = None
    job.step_available = False
    job.dxf_available = False
    job.verify_report = None
    job.geometry_metrics = None
    job.artifact_state = {}
    _set_readiness(job, JobReadiness.DRAFT)
    _save_job(job)
    background_tasks.add_task(
        _run_upload_pipeline,
        job.id,
        job.tenant_id or x_shinrai_tenant or "factory-local",
        x_shinrai_product,
        body.part_id,
    )
    return JSONResponse(status_code=202, content=job.model_dump())


@app.post("/jobs/{job_id}/split")
async def split_job_parts(
    job_id: str,
    background_tasks: BackgroundTasks,
    x_shinrai_tenant: str | None = Header(default=None),
    x_shinrai_product: str = Header(default="factory"),
) -> JSONResponse:
    """Create one tenant-scoped child job per labeled part."""
    parent = _load_job(job_id, x_shinrai_tenant)
    if len(parent.part_catalog) < 2:
        raise HTTPException(status_code=422, detail="job does not contain multiple labeled parts")
    source = _job_path(parent.id) / (parent.source_filename or "")
    if not source.is_file():
        raise HTTPException(status_code=409, detail="source file unavailable")
    children: list[JobRecord] = []
    for part in parent.part_catalog:
        part_id = str(part.get("id") or "")
        if not part_id:
            continue
        child_id = uuid.uuid4().hex
        child_dir = _job_path(child_id)
        child_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, child_dir / source.name)
        child = JobRecord(
            id=child_id,
            status=JobStatus.EXTRACTING,
            created_at=datetime.now(timezone.utc).isoformat(),
            updated_at=datetime.now(timezone.utc).isoformat(),
            tenant_id=parent.tenant_id,
            source_filename=source.name,
            part_catalog=parent.part_catalog,
            selected_part_id=part_id,
            parent_job_id=parent.id,
        )
        _save_job(child)
        background_tasks.add_task(
            _run_upload_pipeline,
            child.id,
            child.tenant_id or x_shinrai_tenant or "factory-local",
            x_shinrai_product,
            part_id,
        )
        children.append(child)
    return JSONResponse(
        status_code=202,
        content={"parent_job_id": parent.id, "jobs": [child.model_dump() for child in children]},
    )


@app.post("/jobs/from-ir")
async def create_job_from_ir(
    body: dict[str, Any],
    background_tasks: BackgroundTasks,
    x_shinrai_tenant: str = Header(default="factory-local"),
    x_idempotency_key: str | None = Header(default=None),
) -> JSONResponse:
    """Create a job from SketchIR and finalize asynchronously."""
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
    _save_job(job)
    return _accept_finalize_mutation(
        job,
        background_tasks,
        body,
        _mutation_nonce(x_idempotency_key, body),
    )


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
    background_tasks: BackgroundTasks,
    x_shinrai_tenant: str | None = Header(default=None),
    x_idempotency_key: str | None = Header(default=None),
) -> JSONResponse:
    """Sketch copilot — classify source correction vs operator addition, patch IR."""
    job = _load_job(job_id, x_shinrai_tenant)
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
    return _accept_finalize_mutation(
        job,
        background_tasks,
        ir_dict,
        _mutation_nonce(x_idempotency_key, {"instruction": body.model_dump(), "ir": ir_dict}),
    )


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
    _hitl_export_gate(job)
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
    _hitl_export_gate(job)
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


# ── HITL v2 validation layer (docs/planning/hitl-v2-design.md §5–§6) ─────────
# Additive: no existing endpoint changes behavior. FACTORY_HITL=1 additionally
# gates manufacturing exports (STEP/DXF) on a validated envelope.

FACTORY_HITL = os.environ.get("FACTORY_HITL", "0") == "1"

_ELEMENT_ACTIONS = {
    "verify": eir.VERIFIED,
    "modify": eir.MODIFIED,
    "reject": eir.REJECTED,
    "delete": eir.DELETED,
}


class ElementActionBody(BaseModel):
    action: str = Field(pattern="^(verify|modify|reject|delete)$")
    value: dict[str, Any] | None = None
    actor: str = Field(default="operator", max_length=120)


class AddElementBody(BaseModel):
    collection: str = Field(pattern="^(entities|features|dimensions|ops)$")
    item: dict[str, Any]
    actor: str = Field(default="operator", max_length=120)


class ValidateBody(BaseModel):
    actor: str = Field(default="operator", max_length=120)


def _job_envelope(job: JobRecord) -> tuple[dict[str, Any], Path, bool]:
    if not job.ir:
        raise HTTPException(status_code=409, detail="job has no IR yet")
    job_dir = _job_path(job.id)
    envelope, persisted = load_or_build_envelope(
        job_dir, job.ir, pipeline_sha=os.environ.get("FACTORY_RELEASE_GIT_SHA")
    )
    return envelope, job_dir, persisted


def _sync_legacy_ir(job: JobRecord, job_dir: Path, envelope: dict[str, Any]) -> None:
    """Operator geometry edits must be visible to every legacy consumer."""
    job.ir = envelope["sketch_ir"]
    job.updated_at = datetime.now(timezone.utc).isoformat()
    (job_dir / "ir.json").write_text(json.dumps(job.ir, indent=2), encoding="utf-8")
    _save_job(job)


@app.get("/jobs/{job_id}/engineering-ir")
def get_engineering_ir(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> JSONResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    envelope, job_dir, persisted = _job_envelope(job)
    if FACTORY_HITL and not persisted:
        # persist on first view: once a job has entered review, the export gate
        # must bind — otherwise a viewed-but-untouched job slips through as legacy
        save_envelope(job_dir, envelope)
    return JSONResponse(envelope)


@app.patch("/jobs/{job_id}/elements/{element_id}")
def patch_element(
    job_id: str,
    element_id: str,
    body: ElementActionBody,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    envelope, job_dir, _persisted = _job_envelope(job)
    try:
        event = eir.transition(
            envelope, element_id, _ELEMENT_ACTIONS[body.action],
            actor=body.actor, value=body.value,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    save_envelope(job_dir, envelope)
    append_event(job_dir, {**event, "job_id": job_id})
    if body.action == "modify":
        _sync_legacy_ir(job, job_dir, envelope)
    return JSONResponse({
        "element": envelope["elements"][element_id],
        "validation": envelope["validation"],
    })


@app.post("/jobs/{job_id}/elements")
def post_element(
    job_id: str,
    body: AddElementBody,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    envelope, job_dir, _persisted = _job_envelope(job)
    try:
        key, event = eir.add_element(envelope, body.collection, body.item, actor=body.actor)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    save_envelope(job_dir, envelope)
    append_event(job_dir, {**event, "job_id": job_id})
    _sync_legacy_ir(job, job_dir, envelope)
    return JSONResponse(status_code=201, content={
        "element_id": key,
        "element": envelope["elements"][key],
        "validation": envelope["validation"],
    })


@app.post("/jobs/{job_id}/validate")
async def post_validate(
    job_id: str,
    body: ValidateBody,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    envelope, job_dir, _persisted = _job_envelope(job)
    try:
        event = eir.validate_job(envelope, actor=body.actor)
        projection = eir.validated_projection(envelope)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    save_envelope(job_dir, envelope)
    append_event(job_dir, {**event, "job_id": job_id})
    (job_dir / "validated_ir.json").write_text(
        json.dumps(projection, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # HITL design §7: CAD is generated ONLY from the validated representation.
    # The human validated every element, so stamp operator_confirmed (softens the
    # review gates the operator has already answered) and run the same finalize
    # path the operator "Generate design" uses — emit SCAD/CadQuery/DXF, render,
    # flip the job to ready. Hard emit/artifact gates still block invalid geometry.
    projection.setdefault("metadata", {})
    if isinstance(projection["metadata"], dict):
        projection["metadata"]["operator_confirmed"] = True
        projection["metadata"]["hitl_validated"] = True

    # HITL is stage 10 of the SAME timeline (ADR-0007 §7): the operator's decisions
    # become an attributed IR delta, so a correction is labeled ground truth against
    # the stage that proposed the element.
    rec = _job_recorder(job, job_dir)
    counts = envelope["validation"]["counts"]
    with rec.stage(StageId.HITL, actor=f"operator:{body.actor}") as _st:
        _st.set_input(refs=["envelope"], elements=sum(counts.values()))
        _st.set_understanding({
            "counts": counts,
            "validated_by": body.actor,
            "projected_elements": sum(
                len(projection.get(c) or []) for c in ("entities", "features", "dimensions", "ops")
            ),
        })
        _st.set_confidence(1.0, basis="operator validated every element (human authority)")
        _st.set_ir(projection)
        _st.set_output(state=envelope["validation"]["state"])
        if counts.get(eir.REJECTED) or counts.get(eir.DELETED):
            _st.note(
                f"Operator rejected {counts.get(eir.REJECTED, 0)} and deleted "
                f"{counts.get(eir.DELETED, 0)} element(s) the pipeline proposed.",
                ja=f"オペレーターがパイプライン提案のうち {counts.get(eir.REJECTED, 0)} 件を却下、"
                   f"{counts.get(eir.DELETED, 0)} 件を削除しました。",
            )

    try:
        await _finalize_job_from_ir_inplace(
            job, job_dir, projection, hitl_validated=True, recorder=rec
        )
        # The human validated every element, and `_finalize_readiness` counts that: their
        # soft notes are answered. It does NOT count as a licence past a hard clarify, a
        # quote-critical verify code or a missing STEP/DXF, which is what setting
        # QUOTE_READY here unconditionally did (audit 2026-09-24, A4).
    except Exception as exc:  # noqa: BLE001 — surface CAD-gen failure, don't 500
        job.status = JobStatus.FAILED
        job.errors = [f"cad_generation_failed: {exc}"]
        _save_job(job)

    return JSONResponse({"validation": envelope["validation"], "job": job.model_dump()})


@app.get("/jobs/{job_id}/audit")
def get_audit(job_id: str, x_shinrai_tenant: str | None = Header(default=None)) -> JSONResponse:
    job = _load_job(job_id, x_shinrai_tenant)
    return JSONResponse({"job_id": job_id, "events": read_events(_job_path(job.id))})


# ── Engineering Trace (ADR-0007) ──────────────────────────────────────────────
# Read-only observability. Every route is tenant-checked through _load_job, so a
# trace is walled exactly like the job it belongs to.

def _require_trace(job: JobRecord) -> tuple[Any, Path]:
    job_dir = _job_path(job.id)
    trace = load_trace(job_dir)
    if trace is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "no engineering trace for this job"
                if FACTORY_TRACE
                else "engineering trace is disabled (FACTORY_TRACE=0)"
            ),
        )
    return trace, job_dir


@app.get("/jobs/{job_id}/trace")
def get_trace(
    job_id: str,
    verbosity: str = "summary",
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """The full Engineering Trace: every stage's understanding, confidence,
    assumptions, warnings and IR delta. ``verbosity=full`` keeps bulky payloads."""
    job = _load_job(job_id, x_shinrai_tenant)
    trace, _ = _require_trace(job)
    payload = trace.to_public(verbosity="full" if verbosity == "full" else "summary")
    payload["ladder"] = stage_ladder(trace)
    payload["total_duration_ms"] = round(trace.total_duration_ms(), 1)
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@app.get("/jobs/{job_id}/trace/report")
def get_trace_report(
    job_id: str,
    refresh: bool = False,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """Root-cause analysis. ``refresh=1`` recomputes from the stored trace rather
    than returning the report written at the end of the run."""
    job = _load_job(job_id, x_shinrai_tenant)
    trace, job_dir = _require_trace(job)
    report = trace.report
    if report is None or refresh:
        report = build_report(
            trace,
            ocr_text=_ocr_text_for_report(job, trace),
            ir_lookup=lambda sha: load_ir_blob(job_dir, sha),
        )
    return JSONResponse(
        {"job_id": job_id, "report": report.model_dump(mode="json"), "ladder": stage_ladder(trace)},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/jobs/{job_id}/trace/ir/{version}")
def get_trace_ir_version(
    job_id: str,
    version: int,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """One Engineering IR snapshot (IR_v1 … IR_vN) with the delta that produced it."""
    job = _load_job(job_id, x_shinrai_tenant)
    trace, job_dir = _require_trace(job)
    iv = trace.ir_version(version)
    if iv is None:
        raise HTTPException(status_code=404, detail=f"no IR version {version}")
    ir = load_ir_blob(job_dir, iv.sha256)
    if ir is None:
        raise HTTPException(status_code=410, detail="IR snapshot is no longer on disk")
    producer = next(
        (s for s in trace.stages if s.ir_version_after == version), None
    )
    return JSONResponse(
        {
            "version": iv.version,
            "stage": iv.stage.value,
            "attempt": iv.attempt,
            "sha256": iv.sha256,
            "created_at": iv.created_at,
            "ir": ir,
            "delta": producer.ir_delta.model_dump(mode="json") if producer and producer.ir_delta else None,
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/jobs/{job_id}/trace/rerun-plan")
def get_trace_rerun_plan(
    job_id: str,
    stage: str,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """What a targeted rerun of ``stage`` would invalidate — computed from the
    stage dependency graph, shown BEFORE anything runs.

    Planning only: execution lands with the rerun endpoint (design Phase 4).
    """
    job = _load_job(job_id, x_shinrai_tenant)
    trace, _ = _require_trace(job)
    try:
        target = StageId(stage)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"unknown stage {stage!r}; expected one of {[s.value for s in StageId]}",
        ) from exc
    completed = {st.stage for st in trace.stages}
    if target not in completed:
        raise HTTPException(status_code=409, detail=f"stage {stage!r} did not run for this job")
    plan = rerun_plan(target, completed=completed)
    spec_ = STAGE_SPECS[target]
    replay_ms = sum(
        st.duration_ms for st in trace.latest_per_stage() if st.stage.value in plan["replayed"]
    )
    return JSONResponse(
        {
            "job_id": job_id,
            "stage": target.value,
            "plan": plan,
            "requires": list(spec_.requires),
            "produces": list(spec_.produces),
            "uses_model": spec_.uses_model,
            "fused_with": [s.value for s in spec_.fused_with],
            "estimated_saved_ms": round(replay_ms, 1),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/jobs/{job_id}/dual-path")
def get_dual_path(
    job_id: str,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """The second reasoning path and how it compared (ADR-0008).

    Everything here is ALREADY computed and persisted by ``_finish_trace`` —
    Expected Understanding, Comparator divergences, Coverage / over-capture,
    capability samples and the Information-Loss concept lifecycles. Until this
    route existed the whole layer was written to ``trace/dual_path.json`` and
    unreachable, so no surface could show what the pipeline was measured against.

    Read-only and tenant-walled exactly like the trace it sits beside. A job whose
    dual path never ran returns 404 rather than an empty result: "we could not
    read the drawing" and "the two readings agreed" must never look alike.
    """
    job = _load_job(job_id, x_shinrai_tenant)
    result = load_dual_path(_job_path(job.id))
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "no dual-path result for this job"
                if FACTORY_TRACE
                else "engineering trace is disabled (FACTORY_TRACE=0)"
            ),
        )
    payload = result.model_dump(mode="json")
    # `ran` is a property, so it is absent from model_dump — but it is the first
    # thing a consumer must branch on, so state it explicitly.
    payload["ran"] = result.ran
    payload["coverage_score"] = result.comparison.coverage.score
    # Engineering Knowledge Graph: feature -> required properties -> which are
    # missing. Deterministic (concepts.REQUIRED_PROPERTIES), no model involved —
    # this is what separates "we saw a hole" from "we can machine it".
    payload["knowledge_graph"] = [
        {
            "concept": concept,
            "element_id": element_id,
            "required": list(REQUIRED_PROPERTIES.get(concept, ())),
            "missing": gaps,
        }
        for concept, element_id, gaps in incomplete_concepts(job.ir)
    ]
    return JSONResponse({"job_id": job_id, "dual_path": payload}, headers={"Cache-Control": "no-store"})


# ── Engineering Review (ADR-0009) ─────────────────────────────────────────────
# The post-processing engineering auditor. Read-only and tenant-walled exactly
# like the trace it sits beside. Nothing here can change job state: the review is
# advisory by contract, and `verify.py` remains the authority on geometry.

@app.get("/jobs/{job_id}/review")
def get_engineering_review(
    job_id: str,
    refresh: bool = False,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """The Engineering Review for one completed run.

    Served from what ``_finish_trace`` already persisted. ``refresh=1`` recomputes
    from the stored trace — useful after a reviewer change, and safe because the
    computation is deterministic and reads nothing but the record.
    """
    job = _load_job(job_id, x_shinrai_tenant)
    job_dir = _job_path(job.id)
    review = None if refresh else load_review(job_dir)

    if review is None:
        trace, _ = _require_trace(job)
        review = build_review(
            trace=trace,
            final_ir=job.ir,
            ocr_text=_ocr_text_for_report(job, trace),
            dual=load_dual_path(job_dir),
            ir_lookup=lambda sha: load_ir_blob(job_dir, sha),
            page_count=int(job.doc_pages or 1),
            difficulty=_job_difficulty(job),
            readiness=str(getattr(job.readiness, "value", job.readiness) or ""),
        )
        if refresh:
            save_review(job_dir, review)

    return JSONResponse(
        {"job_id": job_id, "review": review.to_public()},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/corpus/review")
def get_corpus_review(
    drawing_type: str | None = None,
    difficulty: str | None = None,
    failure_category: str | None = None,
    pipeline_sha: str | None = None,
    part_family: str | None = None,
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """Cross-run capability heatmap over every persisted Engineering Review.

    Filters are applied to WHOLE reviews before any aggregation, so a filtered
    cell is never a subset of a number computed against a different denominator.
    Tenant-scoped: a job whose owner differs is skipped, never counted.
    """
    selector = CapabilityFilter(
        drawing_type=drawing_type or None,
        difficulty=difficulty or None,
        failure_category=failure_category or None,
        pipeline_sha=pipeline_sha or None,
        part_family=part_family or None,
    )

    reviews = []
    for job_dir in sorted(DATA_DIR.iterdir()) if DATA_DIR.is_dir() else []:
        if not job_dir.is_dir() or not _JOB_ID_RE.match(job_dir.name):
            continue
        try:
            _load_job(job_dir.name, x_shinrai_tenant)
        except HTTPException:
            continue  # foreign tenant or unreadable — never counted
        review = load_review(job_dir)
        if review is not None:
            reviews.append(review)

    corpus = aggregate_reviews(reviews, selector=selector)
    payload = corpus.model_dump(mode="json")
    payload["heatmap"] = review_heatmap_rows(corpus)
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@app.get("/corpus/capability")
def get_corpus_capability(
    x_shinrai_tenant: str | None = Header(default=None),
) -> JSONResponse:
    """Corpus-wide capability + root-cause aggregation across every recorded job.

    Reads only what each run already persisted (``trace/dual_path.json`` and
    ``trace/trace.json``) and hands the samples to the SAME
    ``capability.build_report`` the CLI evaluator uses — so the dashboard and the
    evaluator can never disagree about a number.

    Tenant-scoped: a job whose owner differs is skipped, never counted.
    """
    samples: list[CapabilitySample] = []
    drawings = 0
    skipped_no_dual = 0
    root_causes: dict[str, int] = {}
    infra_blocks: dict[str, int] = {}
    lost_concepts: dict[str, int] = {}
    never_entered: dict[str, int] = {}
    coverage_scores: list[float] = []
    over_captured_total = 0

    for job_dir in sorted(DATA_DIR.iterdir()) if DATA_DIR.is_dir() else []:
        if not job_dir.is_dir() or not _JOB_ID_RE.match(job_dir.name):
            continue
        try:
            job = _load_job(job_dir.name, x_shinrai_tenant)
        except HTTPException:
            continue  # foreign tenant or unreadable — never counted
        drawings += 1

        dual = load_dual_path(job_dir)
        if dual is None or not dual.ran:
            skipped_no_dual += 1
        else:
            samples.extend(dual.samples)
            score = dual.comparison.coverage.score
            if score is not None:
                coverage_scores.append(score)
            over_captured_total += len(dual.comparison.coverage.over_captured)
            for step in dual.loss.steps:
                for concept in step.lost:
                    lost_concepts[concept] = lost_concepts.get(concept, 0) + 1
            for concept in dual.loss.never_entered:
                never_entered[concept] = never_entered.get(concept, 0) + 1

        trace = load_trace(job_dir)
        report = trace.report if trace else None
        if report is not None:
            if report.earliest_root_cause is not None:
                key = report.earliest_root_cause.value
                root_causes[key] = root_causes.get(key, 0) + 1
            if report.blocked_by_infrastructure is not None:
                key = report.blocked_by_infrastructure.value
                infra_blocks[key] = infra_blocks.get(key, 0) + 1

    report = build_capability_report(samples, run=RunKey(
        pipeline_sha=PIPELINE_SHA, corpus_version=_corpus_version(),
    ))

    def _rank(counter: dict[str, int]) -> list[dict[str, Any]]:
        return [{"key": k, "count": v} for k, v in
                sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))]

    # Weakest = lowest rate among cells with ENOUGH evidence. A grey cell is not
    # weak, it is unmeasured, and conflating the two sends people to fix the wrong
    # thing — the same rule capability.band() already encodes.
    scored = report.scored()
    weakest = sorted(scored, key=lambda c: (c.rate or 0.0, c.concept))[:5]

    return JSONResponse(
        {
            "run": report.run.model_dump(mode="json"),
            "drawings": drawings,
            "drawings_with_dual_path": drawings - skipped_no_dual,
            "drawings_without_dual_path": skipped_no_dual,
            "mean_coverage": (
                round(sum(coverage_scores) / len(coverage_scores), 4) if coverage_scores else None
            ),
            "coverage_n": len(coverage_scores),
            "over_captured_total": over_captured_total,
            "capability": {
                "cells": [c.model_dump(mode="json") for c in report.cells],
                "heatmap": heatmap_rows(report),
                "min_samples": report.min_samples,
                "unmeasured_cells": len(report.grey()),
            },
            "weakest_capabilities": [
                {"stage": c.stage.value, "concept": c.concept, "label": c.label(), "band": c.band()}
                for c in weakest
            ],
            "root_cause_distribution": _rank(root_causes),
            "infrastructure_blocks": _rank(infra_blocks),
            "most_lost_concepts": _rank(lost_concepts),
            "most_never_entered": _rank(never_entered),
        },
        headers={"Cache-Control": "no-store"},
    )


def _hitl_export_gate(job: JobRecord) -> None:
    """With FACTORY_HITL=1, manufacturing artifacts require human validation
    (hitl-v2-design §7: CAD only from validated entities). Preview/mesh stay open."""
    if not FACTORY_HITL:
        return
    path = _job_path(job.id) / "engineering_ir.json"
    if not path.exists():
        return  # legacy job that predates the envelope — grandfathered
    envelope = json.loads(path.read_text(encoding="utf-8"))
    if envelope.get("validation", {}).get("state") != eir.JOB_VALIDATED:
        raise HTTPException(
            status_code=409,
            detail="job not validated — manufacturing exports require human validation (FACTORY_HITL)",
        )
