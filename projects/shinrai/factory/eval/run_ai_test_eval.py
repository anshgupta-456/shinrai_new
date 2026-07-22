#!/usr/bin/env python3
# DEPRECATED: superseded by SHINRAI Benchmark Suite v2
# (projects/shinrai/factory/benchmark/ -- see docs/MIGRATION.md). This script still
# works and v2 imports its scoring math; prefer `ops/ws-factory-bench-v2.sh` for new
# runs. Kept for back-compat with existing ops call-sites.
"""FACTORY AIテストデータ eval — customer PDF tiers → SketchIR → verify → 3D CAD.

Runs the engineer workflow on real manufacturing PDFs (簡単/普通/複雑):
  PDF → OCR document context → multi-page vision → SketchIR → verify/redo → OpenSCAD

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WS example:
  cd projects/shinrai/factory/kernel
  uv run python ../eval/run_ai_test_eval.py \\
    --dataset /mnt/e/ai/datasets/factory/ai-test-data \\
    --gate hybrid --limit 3 --tier easy
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import subprocess
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
KERNEL = ROOT.parent / "kernel"
VISION = ROOT.parent / "vision"
for p in (KERNEL, VISION):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from factory_kernel.document_context import parse_document_context, score_page_for_drawing  # noqa: E402
from factory_kernel.emit_openscad import emit_openscad  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402
from factory_kernel.verify import verify_sketch_ir  # noqa: E402
from factory_model_policy import (  # noqa: E402
    model_pool_decision,
    model_pool_turns,
    normalize_model_key,
)

try:
    from factory_pipeline import run_factory_fugu_pipeline  # noqa: E402
except ImportError:
    run_factory_fugu_pipeline = None  # type: ignore[misc, assignment]

VISION_BACKENDS = (
    "production",
    "gemma",
    "gemma26b",
    "gemma12b",
    "supernova7b",
    "ernie",
    "genie",
    "qwen9b",
)


def _backend_url(backend: str) -> str | None:
    b = normalize_model_key(backend)
    if b == "gemma26b":
        return os.environ.get("FACTORY_GENIUS_URL")
    if b in ("gemma12b", "supernova7b"):
        from factory_model_policy import model_spec

        spec = model_spec(b)
        return os.environ.get(spec.url_env, spec.default_url)
    if b == "qwen9b":
        return os.environ.get("FACTORY_QWEN9B_VL_URL", "http://127.0.0.1:8009/v1")
    if b == "ernie":
        return os.environ.get("FACTORY_ERNIE_VL_URL", "http://127.0.0.1:8007/v1")
    if b == "genie":
        return os.environ.get("FACTORY_GENIE_VL_URL", "http://127.0.0.1:8008/v1")
    return None


def _apply_vision_backend(backend: str) -> str | None:
    """Set FACTORY_VISION_BACKEND for this process; return vision URL for hybrid eval."""
    if backend == "production":
        return None
    os.environ["FACTORY_VISION_BACKEND"] = normalize_model_key(backend)
    return _backend_url(backend)


def _load_manifest(dataset: Path) -> dict[str, Any]:
    path = dataset / "manifest.json"
    if not path.is_file():
        raise FileNotFoundError(f"missing manifest: {path} — run build_ai_test_manifest.py")
    return json.loads(path.read_text(encoding="utf-8"))


def _render_pdf_local(pdf: Path, out_dir: Path, *, dpi: int = 200, max_pages: int = 8) -> list[Path]:
    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(pdf.read_bytes())
    paths: list[Path] = []
    try:
        scale = dpi / 72.0
        for i in range(min(len(doc), max_pages)):
            page = doc[i]
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil().convert("RGB")
            out = out_dir / f"{pdf.stem}-page{i + 1}.png"
            image.save(str(out), format="PNG")
            paths.append(out)
    finally:
        doc.close()
    return paths


async def _render_pdf_ingest(
    pdf: Path,
    out_dir: Path,
    *,
    ingest_url: str,
    dpi: int,
    max_pages: int,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = pdf.read_bytes()
    paths: list[Path] = []
    page_count = 1
    async with httpx.AsyncClient(timeout=120.0) as client:
        for page in range(1, max_pages + 1):
            files = {"file": (pdf.name, data, "application/pdf")}
            resp = await client.post(
                f"{ingest_url.rstrip('/')}/render",
                data={"page": str(page), "dpi": str(dpi)},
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
            out = out_dir / f"{pdf.stem}-page{page}.png"
            out.write_bytes(resp.content)
            paths.append(out)
            if page >= page_count:
                break
    return paths


async def _ingest_pdf(pdf: Path, *, ingest_url: str, tenant_id: str, product: str) -> dict[str, Any]:
    url = ingest_url.rstrip("/") + "/ingest"
    data = pdf.read_bytes()
    files = {"file": (pdf.name, data, "application/pdf")}
    form = {"tenant_id": tenant_id, "product": product}
    async with httpx.AsyncClient(timeout=180.0) as client:
        resp = await client.post(url, data=form, files=files)
        resp.raise_for_status()
        return resp.json()


def _ocr_text(payload: dict[str, Any]) -> str:
    # Doc-lane markdown lands under "text"; deterministic ingest chunks under
    # "content". Reading only "content" silently drops every VLM/OCR lane result —
    # `ocr_text_from_ingest` and `merge_sketch_ir` both read `content or text`.
    return "\n".join(
        str(c.get("content") or c.get("text") or "") for c in payload.get("chunks") or []
    )


def _status_label(result: Any, report: Any | None) -> str:
    if result.ok and report and report.ok:
        return "ready"
    if result.clarify or (result.ir and getattr(result.ir, "clarify", None)):
        return "needs_clarify"
    if report and not report.ok:
        return "verify_failed"
    return "failed"


def geometry_honesty(job: dict[str, Any], sample: dict[str, Any]) -> dict[str, Any]:
    """Score manufacturing truth; a false-ready job is always a release failure."""
    reasons: list[str] = []
    ir = job.get("ir") if isinstance(job.get("ir"), dict) else {}
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    verify = job.get("verify_report") if isinstance(job.get("verify_report"), dict) else {}
    expected = sample.get("expected_geometry") if isinstance(sample.get("expected_geometry"), dict) else {}
    expected_family = sample.get("expected_family") or expected.get("family")
    actual_family = verify.get("part_family")
    if expected_family and actual_family and str(expected_family) != str(actual_family):
        reasons.append("wrong_part_family")

    ops = [op for op in (ir.get("ops") or []) if isinstance(op, dict)]
    op_kinds = {str(op.get("kind") or "") for op in ops}
    formed_expected = str(expected_family or "").lower() in {"hopper", "tray", "l_profile", "sheet_metal_bend"}
    formed_actual = bool(op_kinds & {"sheet_bend", "loft", "sheet_tray"})
    if formed_expected and not formed_actual:
        reasons.append("formed_part_flat_or_missing")

    expected_holes = expected.get("hole_count")
    actual_holes = len([f for f in (ir.get("features") or []) if isinstance(f, dict) and f.get("kind") == "hole"])
    if isinstance(expected_holes, int) and actual_holes != expected_holes:
        reasons.append("hole_count_mismatch")
    expected_centers = expected.get("hole_centers_mm")
    if isinstance(expected_centers, list):
        actual_centers = [
            f.get("center")
            for f in (ir.get("features") or [])
            if isinstance(f, dict) and f.get("kind") == "hole" and isinstance(f.get("center"), list)
        ]
        if len(actual_centers) != len(expected_centers) or any(
            abs(float(actual[i]) - float(want[i])) > 0.5
            for actual, want in zip(actual_centers, expected_centers)
            for i in (0, 1)
        ):
            reasons.append("hole_layout_mismatch")
    if "multi_part_drawing" in (job.get("blocking_clarify_codes") or []) or (
        len(ir.get("parts") or []) > 1 and not ir.get("selected_part_id")
    ):
        reasons.append("unresolved_multi_part")
    if float(verify.get("score") or 0) < 0.75:
        reasons.append("low_verify_score")
    if not job.get("step_available"):
        reasons.append("missing_step")
    if not job.get("dxf_available"):
        reasons.append("missing_dxf")
    if meta.get("fabricated_dimensions"):
        reasons.append("fabricated_dimensions")
    if meta.get("vision_degraded") or meta.get("ingest_degraded"):
        reasons.append("degraded_extraction")
    metrics = job.get("geometry_metrics") if isinstance(job.get("geometry_metrics"), dict) else {}
    expected_bounds = expected.get("bounds_mm")
    actual_bounds = metrics.get("bounds_mm")
    if isinstance(expected_bounds, list):
        if not isinstance(actual_bounds, list) or len(actual_bounds) != 3 or any(
            abs(float(actual) - float(want)) > max(0.5, abs(float(want)) * 0.01)
            for actual, want in zip(actual_bounds or [], expected_bounds)
        ):
            reasons.append("bounds_mismatch")
    expected_volume = expected.get("volume_mm3")
    actual_volume = metrics.get("volume_mm3")
    if isinstance(expected_volume, (int, float)):
        if not isinstance(actual_volume, (int, float)) or abs(actual_volume - expected_volume) > max(
            1.0, abs(expected_volume) * 0.02
        ):
            reasons.append("volume_mismatch")
    if job.get("readiness") != "quote_ready" or not job.get("quote_ready"):
        reasons.append("not_quote_ready")

    score = max(0.0, 1.0 - 0.18 * len(set(reasons)))
    false_ready = bool(job.get("status") == "ready" and reasons)
    return {
        "score": round(score, 3),
        "pass": not reasons,
        "false_ready": false_ready,
        "reasons": sorted(set(reasons)),
    }


async def eval_sample_hybrid(
    pdf: Path,
    sample: dict[str, Any],
    *,
    tenant_id: str,
    product: str,
    genius_url: str | None,
    ingest_url: str,
    work_dir: Path,
    dpi: int,
    max_pages: int,
    max_redo: int,
    local_render: bool,
) -> dict[str, Any]:
    t0 = time.monotonic()
    notes: list[str] = []
    sample_id = sample["id"]
    job_dir = work_dir / sample_id
    job_dir.mkdir(parents=True, exist_ok=True)

    if run_factory_fugu_pipeline is None:
        return {"id": sample_id, "ok": False, "status": "failed", "notes": ["factory_pipeline not importable"]}

    ingest_payload: dict[str, Any] = {"chunks": [], "regions": []}
    ingest_error: str | None = None
    try:
        ingest_payload = await _ingest_pdf(
            pdf, ingest_url=ingest_url, tenant_id=tenant_id, product=product
        )
    except Exception as exc:  # noqa: BLE001
        ingest_error = str(exc)
        notes.append(f"ingest: {exc}")

    ocr_text = _ocr_text(ingest_payload)
    doc_ctx = parse_document_context(ocr_text, source_path=str(pdf))
    (job_dir / "document_context.json").write_text(
        json.dumps(doc_ctx.to_metadata(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    try:
        if local_render:
            vision_images = _render_pdf_local(pdf, job_dir / "pages", dpi=dpi, max_pages=max_pages)
        else:
            vision_images = await _render_pdf_ingest(
                pdf, job_dir / "pages", ingest_url=ingest_url, dpi=dpi, max_pages=max_pages
            )
    except Exception as exc:  # noqa: BLE001
        return {
            "id": sample_id,
            "tier": sample.get("tier"),
            "ok": False,
            "status": "failed",
            "notes": [f"render: {exc}"],
            "elapsed_s": round(time.monotonic() - t0, 2),
        }

    page_scores = []
    for i, img in enumerate(vision_images):
        # Per-page OCR is not available without re-ingest; use filename order + full-doc OCR density
        page_scores.append({"page": i + 1, "path": img.name, "score": score_page_for_drawing(ocr_text) / max(len(vision_images), 1)})

    result = await run_factory_fugu_pipeline(
        pdf,
        tenant_id=tenant_id,
        product=product,
        ingest_url=ingest_url,
        vision_images=vision_images,
        source_name=pdf.name,
    )

    report = None
    scad_len = 0
    part_family = "unknown"
    verify_score = 0.0
    doc_lane: str | None = None
    doc_md: dict[str, Any] | None = None
    if result.ir is not None:
        ir_dict = result.ir.model_dump()
        meta = ir_dict.setdefault("metadata", {})
        if isinstance(meta, dict):
            # Score the text the PIPELINE produced, not the pre-pipeline ingest
            # payload: the doc-lane markdown is injected inside the pipeline, so on
            # scanned PDFs `ocr_text` above is empty and every derived field is a
            # false negative. Fall back to the harness text only if the pipeline
            # carried none.
            pipeline_ocr = str(meta.get("ocr_text") or "")
            if pipeline_ocr.strip():
                ocr_text = pipeline_ocr
                doc_ctx = parse_document_context(ocr_text, source_path=str(pdf))
                (job_dir / "document_context.json").write_text(
                    json.dumps(doc_ctx.to_metadata(), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
            # Fill only what the pipeline left empty — a blanket update() overwrites
            # good pipeline values with harness-side blanks.
            for key, value in doc_ctx.to_metadata().items():
                if value not in (None, "", [], {}) and meta.get(key) in (None, "", [], {}):
                    meta[key] = value
                else:
                    meta.setdefault(key, value)
            if doc_ctx.spec_context() and not meta.get("document_context_text"):
                meta["document_context_text"] = doc_ctx.spec_context()
        fugu = meta.get("fugu") if isinstance(meta, dict) else {}
        doc_lane = fugu.get("doc_lane") if isinstance(fugu, dict) else None
        doc_md = meta.get("doc_markdown") if isinstance(meta, dict) else None
        report = verify_sketch_ir(result.ir, ocr_text=ocr_text)
        part_family = report.part_family
        verify_score = report.score
        (job_dir / "ir.json").write_text(json.dumps(ir_dict, indent=2), encoding="utf-8")
        if report.to_dict():
            (job_dir / "verify_report.json").write_text(
                json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        if result.ok:
            try:
                scad = emit_openscad(result.ir)
                scad_len = len(scad)
                (job_dir / "model.scad").write_text(scad, encoding="utf-8")
            except Exception as exc:  # noqa: BLE001
                notes.append(f"scad: {exc}")

    status = _status_label(result, report)
    ok = status == "ready" and scad_len >= 40
    if ingest_error:
        notes.append(f"ingest_degraded: {ingest_error}")
    if not result.ok:
        notes.extend([str(e) for e in (result.errors or [])[:5]])
        for c in result.clarify or []:
            code = c.get("code", "?") if isinstance(c, dict) else getattr(c, "code", "?")
            notes.append(f"clarify:{code}")

    return {
        "id": sample_id,
        "tier": sample.get("tier"),
        "filename": sample.get("filename"),
        "pages": sample.get("pages"),
        "vision_backend": os.environ.get("FACTORY_VISION_BACKEND", "gemma"),
        "doc_kind": doc_ctx.doc_kind,
        "part_name": doc_ctx.part_name,
        "material": doc_ctx.material,
        "thickness_mm": doc_ctx.thickness_mm,
        "ok": ok,
        "status": status,
        "part_family": part_family,
        "verify_score": round(verify_score, 3),
        "scad_bytes": scad_len,
        "vision_pages": len(vision_images),
        "doc_lane": doc_lane,
        "doc_pages": doc_md.get("page_count") if isinstance(doc_md, dict) else None,
        "doc_chars": doc_md.get("doc_chars") if isinstance(doc_md, dict) else None,
        "page_scores": page_scores,
        "notes": notes[:8],
        "elapsed_s": round(time.monotonic() - t0, 2),
    }


async def eval_sample_api(
    pdf: Path,
    sample: dict[str, Any],
    *,
    factory_url: str,
    tenant_id: str,
    poll_s: float = 2.0,
    timeout_s: float = 660.0,
) -> dict[str, Any]:
    t0 = time.monotonic()
    sample_id = sample["id"]
    headers = {"X-Shinrai-Tenant": tenant_id, "X-Shinrai-Product": "factory"}
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        data = pdf.read_bytes()
        files = {"file": (pdf.name, data, "application/pdf")}
        resp = await client.post(f"{factory_url.rstrip('/')}/jobs", headers=headers, files=files)
        if resp.status_code not in (200, 202):
            return {
                "id": sample_id,
                "tier": sample.get("tier"),
                "ok": False,
                "status": "failed",
                "notes": [f"api {resp.status_code}: {resp.text[:200]}"],
                "elapsed_s": round(time.monotonic() - t0, 2),
            }
        job = resp.json()
        job_id = job["id"]
        deadline = time.monotonic() + timeout_s
        st = "processing"
        while time.monotonic() < deadline:
            for attempt in range(5):
                try:
                    g = await client.get(f"{factory_url.rstrip('/')}/jobs/{job_id}", headers=headers)
                    g.raise_for_status()
                    job = g.json()
                    break
                except (httpx.ReadError, httpx.ConnectError, httpx.RemoteProtocolError):
                    if attempt >= 4:
                        raise
                    await asyncio.sleep(min(30, poll_s * (attempt + 1)))
            st = job.get("status")
            if st in {"ready", "failed", "needs_clarify"}:
                break
            await asyncio.sleep(poll_s)
        verify = job.get("verify_report") or {}
        scad = job.get("scad") or ""
        honesty = geometry_honesty(job, sample)
        ok = bool(job.get("quote_ready")) and honesty["pass"] and len(scad) >= 40
        clarify_codes = [
            c.get("code") for c in (job.get("clarify") or []) if isinstance(c, dict)
        ]
        ir = job.get("ir") or {}
        meta = ir.get("metadata") if isinstance(ir, dict) else {}
        meta = meta if isinstance(meta, dict) else {}
        fugu = meta.get("fugu") if isinstance(meta.get("fugu"), dict) else {}
        designer = meta.get("designer_brief") if isinstance(meta.get("designer_brief"), dict) else {}
        qa = meta.get("qa_reverify") if isinstance(meta.get("qa_reverify"), dict) else {}
        task_plan = meta.get("drawing_task_plan") if isinstance(meta.get("drawing_task_plan"), dict) else {}
        task_rev = meta.get("task_reverify") if isinstance(meta.get("task_reverify"), dict) else {}
        annotations = ir.get("annotations") if isinstance(ir, dict) else []
        ann_n = len(annotations) if isinstance(annotations, list) else 0
        return {
            "id": sample_id,
            "tier": sample.get("tier"),
            "filename": sample.get("filename"),
            "pages": sample.get("pages"),
            "ok": ok,
            "status": st,
            "readiness": job.get("readiness"),
            "quote_ready": bool(job.get("quote_ready")),
            "geometry_honesty": honesty,
            "part_family": verify.get("part_family", "unknown"),
            "verify_score": verify.get("score", 0),
            "scad_bytes": len(scad),
            "doc_lane": job.get("doc_lane"),
            "doc_pages": job.get("doc_pages"),
            "step_available": bool(job.get("step_available")),
            "dxf_available": bool(job.get("dxf_available")),
            "artifact_state": job.get("artifact_state") or {},
            "geometry_metrics": job.get("geometry_metrics") or {},
            "clarify_codes": clarify_codes,
            "has_spec_text": bool(job.get("spec_text")),
            "document_kind": meta.get("document_kind"),
            "annotation_count": ann_n,
            "designer_summary": (designer.get("summary_en") or designer.get("summary_ja") or "")[:200],
            "designer_page": designer.get("primary_geometry_page"),
            "qa_reverify": qa,
            "task_plan": {
                "tasks_done": task_plan.get("tasks_done"),
                "tasks_total": task_plan.get("tasks_total"),
                "geometry_page": task_plan.get("geometry_page"),
                "handwriting_notes": len(task_plan.get("handwriting_notes") or []),
            },
            "task_reverify": task_rev,
            "pipeline": {
                "pipeline_mode": fugu.get("pipeline_mode"),
                "skipped_vlm": fugu.get("pipeline_a_skipped_vlm"),
                "skipped_pixelrag": fugu.get("pipeline_a_skipped_pixelrag"),
                "confidence": fugu.get("pipeline_a_confidence"),
            },
            "notes": (job.get("errors") or [])[:5] + [f"clarify:{c}" for c in clarify_codes[:3]],
            "job_id": job_id,
            "elapsed_s": round(time.monotonic() - t0, 2),
        }


def _tier_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    by_tier: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        by_tier.setdefault(str(r.get("tier") or "unknown"), []).append(r)

    summary: dict[str, Any] = {}
    for tier, rows in sorted(by_tier.items()):
        n = len(rows)
        ready = sum(1 for r in rows if r.get("quote_ready") or r.get("ok"))
        lifecycle_ready = sum(1 for r in rows if r.get("status") == "ready")
        false_ready = sum(
            1
            for r in rows
            if isinstance(r.get("geometry_honesty"), dict)
            and r["geometry_honesty"].get("false_ready")
        )
        clarify = sum(1 for r in rows if r.get("status") == "needs_clarify")
        failed = n - ready - clarify
        summary[tier] = {
            "total": n,
            "ready": ready,
            "lifecycle_ready": lifecycle_ready,
            "false_ready": false_ready,
            "needs_clarify": clarify,
            "failed": failed,
            "ready_rate": round(ready / n, 3) if n else 0.0,
            "avg_verify_score": round(
                sum(float(r.get("verify_score") or 0) for r in rows) / n, 3
            )
            if n
            else 0.0,
            "avg_geometry_honesty": round(
                sum(float((r.get("geometry_honesty") or {}).get("score") or 0) for r in rows) / n,
                3,
            )
            if n
            else 0.0,
        }
    return summary


def _release_metadata() -> dict[str, Any]:
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            text=True,
            timeout=5,
        ).strip()
    except Exception:
        sha = os.environ.get("FACTORY_RELEASE_GIT_SHA", "unknown")
    env_keys = (
        "FACTORY_PIPELINE_MODE",
        "FACTORY_DOC_LANE",
        "FACTORY_VISION_BACKEND",
        "FACTORY_PIPELINE_TIMEOUT",
        "FACTORY_PIPELINE_A_MIN_CONF",
        "FACTORY_QA_REQUIRED",
        "FACTORY_PIXELRAG_MAX_PAGES",
    )
    return {
        "git_sha": sha,
        "model_hashes": {
            key: value
            for key, value in os.environ.items()
            if key.startswith("FACTORY_MODEL_HASH_") and value
        },
        "effective_env": {key: os.environ.get(key) for key in env_keys},
    }


async def _preflight_vision(backend: str) -> str | None:
    """Fail fast if the vision endpoint is unreachable. Returns an error, or None.

    Learned the expensive way: an SSH tunnel to the model host dropped mid-run and
    all 68 samples came back `qwen9b_vision_failed`. The harness happily reported
    that as a model result — a 41-sample "regression" that was pure infrastructure.
    A dead endpoint must abort the run, never be scored as a wrong answer. (This is
    the attribution principle Benchmark Suite v2 encodes in its status taxonomy;
    v1 has no equivalent, so the check goes here.)
    """
    url = _backend_url(backend) if backend else None
    if not url:
        return None
    probe = url.rstrip("/") + "/models"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(probe)
        if resp.status_code >= 400:
            return f"vision endpoint {probe} returned HTTP {resp.status_code}"
    except Exception as exc:  # noqa: BLE001
        return f"vision endpoint {probe} unreachable: {exc}"
    return None


async def run_eval(args: argparse.Namespace) -> int:
    if args.doc_lane:
        os.environ["FACTORY_DOC_LANE"] = str(args.doc_lane).strip().lower()
    if args.gate == "hybrid":
        err = await _preflight_vision(args.vision_backend)
        if err:
            print(f"PREFLIGHT FAILED: {err}", file=sys.stderr)
            print(
                "Aborting: a run against a dead endpoint scores infrastructure "
                "failure as model failure. Fix the endpoint and re-run.",
                file=sys.stderr,
            )
            return 2
    dataset = args.dataset.expanduser().resolve()
    manifest = _load_manifest(dataset)
    samples = manifest.get("samples") or []

    if args.tier:
        tiers = {t.strip() for t in args.tier.split(",")}
        samples = [s for s in samples if s.get("tier") in tiers]
    if args.limit:
        samples = samples[: args.limit]

    work_dir = Path(args.work_dir).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    backends: list[str]
    if args.model_pool:
        raw = args.backends or "gemma12b,supernova7b,gemma26b"
        backends = [normalize_model_key(b) for b in raw.split(",") if b.strip()]
    elif args.abc:
        raw = args.backends or "gemma,ernie,genie"
        backends = [b.strip().lower() for b in raw.split(",") if b.strip()]
    elif args.vision_backend:
        backends = [args.vision_backend.strip().lower()]
    elif args.gate == "api":
        backends = ["production"]
    else:
        backends = [os.environ.get("FACTORY_VISION_BACKEND", "gemma").strip().lower()]

    all_backend_reports: dict[str, Any] = {}

    for backend in backends:
        if backend not in VISION_BACKENDS:
            print(f"WARN: unknown backend {backend!r} — skip", file=sys.stderr)
            continue
        vision_url = _apply_vision_backend(backend)
        backend_dir = work_dir / backend if len(backends) > 1 else work_dir
        backend_dir.mkdir(parents=True, exist_ok=True)
        if len(backends) > 1:
            print(f"\n=== vision backend: {backend} ({vision_url or 'default'}) ===", flush=True)

        results: list[dict[str, Any]] = []
        for sample in samples:
            rel = sample.get("path") or ""
            pdf = dataset / rel
            if not pdf.is_file():
                pdf = dataset / sample.get("tier", "") / sample.get("filename", "")
            if not pdf.is_file():
                results.append(
                    {
                        "id": sample.get("id"),
                        "tier": sample.get("tier"),
                        "ok": False,
                        "status": "failed",
                        "notes": [f"missing pdf: {rel}"],
                    }
                )
                continue

            print(f"[ai-test/{backend}] {sample.get('tier')}/{sample.get('filename')} …", flush=True)
            if args.gate == "api":
                row = await eval_sample_api(
                    pdf,
                    sample,
                    factory_url=args.factory_url,
                    tenant_id=args.tenant_id,
                    timeout_s=float(args.api_timeout),
                )
            else:
                max_redo = args.max_redo
                if backend != "gemma" and max_redo > 0 and os.environ.get("FACTORY_EVAL_CRITIQUE_WITH_VISION", "") != "1":
                    # B/C vision lanes: skip genius critique redo (genius GPU is off; fair VLM compare).
                    max_redo = 0
                row = await eval_sample_hybrid(
                    pdf,
                    sample,
                    tenant_id=args.tenant_id,
                    product=args.product,
                    genius_url=vision_url or args.genius_url,
                    ingest_url=args.ingest_url,
                    work_dir=backend_dir,
                    dpi=args.dpi,
                    max_pages=args.max_pages,
                    max_redo=max_redo,
                    local_render=args.local_render,
                )
            results.append(row)
            mark = "OK" if row.get("ok") else row.get("status", "FAIL")
            print(f"  → {mark} family={row.get('part_family')} score={row.get('verify_score')}", flush=True)

        report = {
            "corpus": "ai-test-data",
            "gate": args.gate,
            "vision_backend": backend,
            "dataset": str(dataset),
            "sample_count": len(results),
            "release": _release_metadata(),
            "summary": _tier_summary(results),
            "results": results,
            "model_pool_turns": model_pool_turns(
                page_count=max((int(s.get("pages") or 1) for s in samples), default=1),
                complexity="complex" if "complex" in {str(s.get("tier")) for s in samples} else "simple",
                available=set(backends),
            ),
        }
        out_name = "ai_test_report.json" if len(backends) == 1 else f"ai_test_report_{backend}.json"
        out_path = backend_dir / out_name
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nwrote {out_path}")
        for tier, s in report["summary"].items():
            print(
                f"  {tier}: {s['ready']}/{s['total']} ready "
                f"(clarify={s['needs_clarify']} fail={s['failed']} avg_score={s['avg_verify_score']})"
            )
        all_backend_reports[backend] = report["summary"]

    last_results: list[dict[str, Any]] = []
    if len(backends) == 1:
        p = work_dir / "ai_test_report.json"
        if p.is_file():
            last_results = json.loads(p.read_text(encoding="utf-8")).get("results") or []
    elif backends:
        last = backends[-1]
        p = work_dir / last / f"ai_test_report_{last}.json"
        if p.is_file():
            last_results = json.loads(p.read_text(encoding="utf-8")).get("results") or []

    if len(backends) > 1:
        abc = {
            "corpus": "ai-test-data",
            "mode": "abc",
            "backends": backends,
            "dataset": str(dataset),
            "summary_by_backend": all_backend_reports,
        }
        abc_path = work_dir / "vision_abc_report.json"
        abc_path.write_text(json.dumps(abc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\n=== A/B/C summary → {abc_path} ===")
        for b, summ in all_backend_reports.items():
            total = sum(v.get("total", 0) for v in summ.values())
            ready = sum(v.get("ready", 0) for v in summ.values())
            rate = ready / total if total else 0.0
            print(f"  {b}: {ready}/{total} ready ({rate:.1%})")
        by_id: dict[str, list[dict[str, object]]] = {}
        for backend in backends:
            report_path = work_dir / backend / f"ai_test_report_{backend}.json"
            if not report_path.is_file():
                continue
            for row in json.loads(report_path.read_text(encoding="utf-8")).get("results") or []:
                by_id.setdefault(str(row.get("id")), []).append({**row, "model": backend})
        consensus = [
            {
                "id": sample_id,
                "models": rows,
                "decision": model_pool_decision(rows, backends),
            }
            for sample_id, rows in sorted(by_id.items())
        ]
        pool_path = work_dir / "model_pool_consensus.json"
        pool_path.write_text(
            json.dumps(
                {
                    "requested_models": backends,
                    "turn_order": model_pool_turns(page_count=2, complexity="complex", available=set(backends)),
                    "samples": consensus,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"=== model-pool consensus → {pool_path} ===")

    if args.require_ready_rate > 0:
        total = len(last_results)
        ready = sum(1 for r in last_results if r.get("ok"))
        rate = ready / total if total else 0.0
        if rate < args.require_ready_rate:
            print(f"FAIL ready_rate {rate:.2%} < {args.require_ready_rate:.2%}", file=sys.stderr)
            return 1
    false_ready = sum(
        1
        for row in last_results
        if isinstance(row.get("geometry_honesty"), dict)
        and row["geometry_honesty"].get("false_ready")
    )
    if false_ready and not args.allow_false_ready:
        print(f"FAIL false-ready/wrong-CAD jobs: {false_ready}", file=sys.stderr)
        return 1
    if args.require_terminal_count and len(last_results) != args.require_terminal_count:
        print(
            f"FAIL corpus coverage {len(last_results)} != {args.require_terminal_count}",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="FACTORY AIテストデータ tier eval")
    ap.add_argument("--dataset", type=Path, required=True)
    ap.add_argument("--gate", choices=["hybrid", "api"], default="hybrid")
    ap.add_argument("--tier", default="", help="Comma filter: easy,standard,complex,guide")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--work-dir", default="/tmp/factory-ai-test-eval")
    ap.add_argument("--tenant-id", default="factory-eval")
    ap.add_argument("--product", default="factory")
    ap.add_argument("--ingest-url", default=os.environ.get("FACTORY_INGEST_URL", "http://127.0.0.1:8209"))
    ap.add_argument("--genius-url", default=os.environ.get("FACTORY_GENIUS_URL"))
    ap.add_argument("--factory-url", default=os.environ.get("FACTORY_URL", "http://127.0.0.1:8420"))
    ap.add_argument("--dpi", type=int, default=int(os.environ.get("FACTORY_SKETCH_RENDER_DPI", "200")))
    ap.add_argument(
        "--max-pages",
        type=int,
        default=int(os.environ.get("FACTORY_PIXELRAG_MAX_PAGES", "20")),
    )
    ap.add_argument(
        "--doc-lane",
        default=os.environ.get("FACTORY_DOC_LANE", "pixelrag"),
        help="Doc markdown lane: pixelrag | qwen9b | unlimited-ocr | hybrid",
    )
    ap.add_argument("--max-redo", type=int, default=int(os.environ.get("FACTORY_VERIFY_MAX_REDO", "1")))
    ap.add_argument("--local-render", action="store_true", help="Use local pypdfium2 rendering instead of ingest /render")
    ap.add_argument("--require-ready-rate", type=float, default=0.0)
    ap.add_argument("--require-terminal-count", type=int, default=0)
    ap.add_argument("--allow-false-ready", action="store_true")
    ap.add_argument(
        "--api-timeout",
        type=float,
        default=float(os.environ.get("FACTORY_PIPELINE_TIMEOUT", "1800")),
        help="API poll timeout per PDF (default FACTORY_PIPELINE_TIMEOUT or 1800s)",
    )
    ap.add_argument(
        "--vision-backend",
        choices=list(VISION_BACKENDS),
        default="",
        help="Single backend override: gemma (26B), qwen9b (9B fast tier), ernie, genie",
    )
    ap.add_argument(
        "--abc",
        action="store_true",
        help="Run A/B/C eval across vision backends (writes vision_abc_report.json)",
    )
    ap.add_argument(
        "--model-pool",
        action="store_true",
        help="Run the complex model pool sequentially: 12B vision, Supernova 7B, then 26B.",
    )
    ap.add_argument(
        "--backends",
        default="gemma,ernie,genie",
        help="Comma list for --abc (default: gemma,ernie,genie)",
    )
    args = ap.parse_args()
    return asyncio.run(run_eval(args))


if __name__ == "__main__":
    raise SystemExit(main())
