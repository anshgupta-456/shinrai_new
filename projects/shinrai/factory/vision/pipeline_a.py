"""Pipeline A — deterministic drawing parse → SketchIR (no VLM).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dispatch import DispatchResult, InputKind, classify_input
from engineering_parser import DrawingParseResult, parse_drawing_pages
from engineering_parser.ir_from_cv import build_cv_ir, corroborates
from factory_kernel.cad_j_repair import repair_ir_from_verify
from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.cad_workspace import build_cad_workspace
from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.ir_from_constraints import ir_from_constraints
from factory_kernel.merge import merge_sketch_ir
from factory_kernel.qa_drawing import qa_drawing_parity
from factory_kernel.verify import verify_sketch_ir

PIPELINE_MODE = os.environ.get("FACTORY_PIPELINE_MODE", "pipeline_a").strip().lower()
MIN_CONF = float(os.environ.get("FACTORY_PIPELINE_A_MIN_CONF", "0.72"))
# A CV-shaped part is a PROPOSAL. Capping its confidence below MIN_CONF guarantees
# it can never satisfy the VLM-skip gate on its own, so the model still reviews it
# and `verify` + the honesty scorer still adjudicate. This is the structural reason
# the lane cannot introduce a false-ready result.
CV_FALLBACK_CONF = float(os.environ.get("FACTORY_CV_FALLBACK_CONF", "0.45"))
CAD_J_REPAIR = os.environ.get("FACTORY_CAD_J_REPAIR", "1").strip().lower() not in ("0", "off", "false")


@dataclass
class PipelineAResult:
    validation: ValidationResult
    confidence: float
    dispatch: DispatchResult | None
    parse: DrawingParseResult | None
    skipped_vlm: bool = False


def _cv_observability(parse: DrawingParseResult) -> dict[str, Any]:
    """Always surface what the raster lane saw, even when it produced no IR.

    Without this the lane is unmeasurable: a run can show zero CV metadata either
    because the detector found nothing OR because control never reached it, and
    those demand opposite fixes. Recording it unconditionally distinguishes them.
    """
    geom = getattr(parse, "cv_geometry", None)
    if geom is None:
        return {"cv_geometry_available": False}
    try:
        return geom.to_metadata()
    except Exception:  # noqa: BLE001 — observability must never break the pipeline
        return {"cv_geometry_available": False}


def _cv_fallback_ir(
    parse: DrawingParseResult, graph: Any, ocr_text: str
) -> dict[str, Any] | None:
    """Build an IR from the raster when OCR alone could not.

    Numbers still come from OCR wherever OCR managed to read any: a single linear
    dimension is enough to scale the whole part, because the aspect ratio is
    measured from the pixels. With none, ``build_cv_ir`` returns a
    ``dimension_reference_required`` clarify — which tells an operator what was
    seen and what is missing, instead of the bare ``no_entities`` dead end.
    """
    geom = getattr(parse, "cv_geometry", None)
    if geom is None or not getattr(geom, "available", False) or geom.outline is None:
        return None

    linears = [v for v in (graph.linear_values() or []) if v and v > 0]
    thickness = graph.thickness()
    if thickness is not None:
        linears = [v for v in linears if abs(v - float(thickness)) > 0.01]
    # One reference is enough — the second extent follows from the measured aspect.
    width_mm = max(linears) if linears else None

    expected_holes = getattr(graph, "expected_hole_count", None)
    aspect_mm = None
    if len(linears) >= 2:
        hi, lo = max(linears), min(linears)
        aspect_mm = (hi / lo) if lo > 0 else None

    ir = build_cv_ir(
        geom,
        width_mm=width_mm,
        thickness_mm=thickness,
        corroborated=corroborates(geom, ocr_hole_count=expected_holes, aspect_mm=aspect_mm),
    )
    if ir is None:
        return None
    meta = ir.setdefault("metadata", {})
    meta["pipeline_a"] = True
    meta["pipeline_a_cv_fallback"] = True
    return ir


def pipeline_mode() -> str:
    return PIPELINE_MODE


def should_run_pipeline_a() -> bool:
    return PIPELINE_MODE not in ("fugu_legacy", "legacy", "vlm_first", "0", "off")


async def run_pipeline_a(
    image_path: Path,
    *,
    ocr_text: str,
    payload: dict[str, Any],
    vision_images: list[Path] | None = None,
) -> PipelineAResult:
    """Run deterministic Pipeline A; returns validation + confidence."""
    regions = list(payload.get("regions") or [])
    dispatch = classify_input(
        image_path,
        ocr_text=ocr_text,
        page_count=len(vision_images) if vision_images else 1,
    )

    if dispatch.kind == InputKind.PHOTO:
        stub = {
            "units": "mm",
            "view": "unknown",
            "entities": [],
            "clarify": [
                {
                    "code": "photo_input",
                    "message_en": "Photo inputs require the mesh/photo lane (not enabled). Upload an engineering drawing PDF.",
                    "message_ja": "写真入力は図面パイプライン非対応です — 技術図面PDFをアップロードしてください。",
                }
            ],
            "metadata": {"pipeline_a": True, "dispatch": dispatch.kind.value},
        }
        return PipelineAResult(
            validation=parse_sketch_ir(stub),
            confidence=0.0,
            dispatch=dispatch,
            parse=None,
        )

    selected_pages = vision_images if vision_images else [image_path]
    parse = parse_drawing_pages(selected_pages, ocr_text, regions=regions)

    bend_meta = None
    if parse.bend is not None:
        bend_meta = {
            "leg_a": parse.bend.leg_a,
            "leg_b": parse.bend.leg_b,
            "thickness": parse.bend.thickness,
            "radius": parse.bend.radius,
            "angle_deg": parse.bend.angle_deg,
        }

    graph = build_constraint_graph(
        ocr_text,
        part_family=parse.part_family.value,
        bend=bend_meta,
        parsed_dimensions=parse.dimensions,
    )
    source_meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    source_pages = source_meta.get("source_pages") if isinstance(source_meta, dict) else {}
    pages_read = (
        (source_pages or {}).get("read_pages")
        if isinstance(source_pages, dict)
        else None
    )
    if not pages_read:
        # Direct Pipeline A callers already provide the complete page list.
        pages_read = list(range(1, len(selected_pages) + 1))
    workspace = build_cad_workspace(
        graph,
        source_page_count=len(selected_pages),
        pages_read=pages_read,
        confidence=graph.confidence,
    )
    if not workspace.task_understood:
        # This is the DOMINANT dead end on real scans (source_pages_unread fires on
        # a third of the corpus), so the raster lane has to be offered here too —
        # not only on the ir_from_constraints path below. Measured: with the
        # fallback wired only into the lower branch it never executed once across
        # 68 drawings, because control never reached it.
        cv_ir = _cv_fallback_ir(parse, graph, ocr_text)
        if cv_ir is not None:
            cv_ir["clarify"] = (cv_ir.get("clarify") or []) + workspace.clarify_items()
            cv_ir["metadata"]["cad_workspace"] = workspace.model_dump()
            return PipelineAResult(
                validation=parse_sketch_ir(cv_ir),
                confidence=min(workspace.confidence, CV_FALLBACK_CONF),
                dispatch=dispatch,
                parse=parse,
            )
        return PipelineAResult(
            validation=parse_sketch_ir(
                {
                    "units": "mm",
                    "view": "unknown",
                    "entities": [],
                    "clarify": workspace.clarify_items(),
                    "metadata": {
                        "pipeline_a": True,
                        "cad_workspace": workspace.model_dump(),
                        **_cv_observability(parse),
                    },
                }
            ),
            confidence=workspace.confidence,
            dispatch=dispatch,
            parse=parse,
        )
    ir_dict, conf = ir_from_constraints(graph, ocr_text)
    if ir_dict is None:
        # OCR could not carry a part on its own. Before giving up, ask the
        # deterministic raster lane whether it can SEE one: measured on the
        # customer corpus, empty OCR text meant zero entities in 28 of 28 cases,
        # purely because nothing converted pixels into shape. CV supplies the
        # shape; any millimetre still has to come from OCR or the operator, so a
        # scale-less result becomes an actionable clarify rather than a guess.
        cv_ir = _cv_fallback_ir(parse, graph, ocr_text)
        if cv_ir is not None:
            validation = parse_sketch_ir(cv_ir)
            return PipelineAResult(
                validation=validation,
                confidence=min(conf, CV_FALLBACK_CONF),
                dispatch=dispatch,
                parse=parse,
            )
        cv_seen = _cv_observability(parse)
        return PipelineAResult(
            validation=ValidationResult(
                ok=False,
                # Carry CV observability in the error string: ValidationResult has
                # no metadata field and widening a core contract for diagnostics
                # is not worth it.
                errors=["pipeline_a_no_ir", f"cv_seen={cv_seen.get('cv_outline_found')}"],
            ),
            confidence=conf,
            dispatch=dispatch,
            parse=parse,
        )

    ir_dict = merge_sketch_ir(ir_dict, payload)
    page_views = parse.metadata.get("pages") if isinstance(parse.metadata, dict) else None
    if isinstance(page_views, list):
        ir_dict["views"] = [
            {
                "id": str(view.get("id") or f"page-{index + 1}"),
                "kind": str(view.get("kind") or "unknown"),
                "page": int(view.get("page") or index + 1),
                "bbox": view.get("bbox"),
                "entity_ids": [],
            }
            for index, view in enumerate(page_views)
            if isinstance(view, dict)
        ]
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"].update(
            {
                "pipeline_mode": "pipeline_a",
                "pipeline_a_confidence": conf,
                "dispatch_kind": dispatch.kind.value,
                "part_family": parse.part_family.value,
                "constraint_unresolved": graph.unresolved,
                "constraint_graph": graph.to_metadata(),
                "source_pages_fused": len(selected_pages),
                "cad_workspace": workspace.model_dump(),
            }
        )

    parsed = parse_sketch_ir(ir_dict)
    if not parsed.ok or parsed.ir is None:
        return PipelineAResult(
            validation=parsed,
            confidence=conf,
            dispatch=dispatch,
            parse=parse,
        )

    report = verify_sketch_ir(parsed.ir, ocr_text=ocr_text, vision_degraded=False)

    # CAD-J repair loop: only fixable, OCR-grounded mutations (never fabricates
    # new dimensions) — attempt before declaring the parse a clarify failure.
    # Includes bend_geometry → L-profile repair (not plate-family-only).
    if not report.ok and CAD_J_REPAIR:
        codes = {i.code for i in report.issues}
        family = parse.part_family.value if parse and parse.part_family else ""
        should_repair = (
            family == "plate"
            or "bend_geometry" in codes
            or family in ("l_profile", "sheet_metal_bend")
        )
        if should_repair:
            repaired_dict = repair_ir_from_verify(parsed.ir.model_dump(), ocr_text)
            repaired_parsed = parse_sketch_ir(repaired_dict)
            if repaired_parsed.ok and repaired_parsed.ir is not None:
                repaired_report = verify_sketch_ir(
                    repaired_parsed.ir, ocr_text=ocr_text, vision_degraded=False
                )
                if repaired_report.ok or repaired_report.score > report.score:
                    parsed = repaired_parsed
                    report = repaired_report

    qa = qa_drawing_parity(parsed.ir, ocr_text)
    ir_out = parsed.ir.model_dump()
    ir_out.setdefault("metadata", {})
    if isinstance(ir_out["metadata"], dict):
        ir_out["metadata"]["verify_report"] = report.to_dict()
        ir_out["metadata"]["qa_drawing"] = qa.to_dict()
        ir_out["metadata"]["ocr_text"] = ocr_text[:4000]

    combined_conf = min(conf, qa.score)
    if report.ok and qa.ok and combined_conf >= MIN_CONF:
        skipped = True
        return PipelineAResult(
            validation=parse_sketch_ir(ir_out),
            confidence=combined_conf,
            dispatch=dispatch,
            parse=parse,
            skipped_vlm=True,
        )

    if not report.ok:
        clarify = list(ir_out.get("clarify") or [])
        for issue in report.issues:
            if issue.severity == "error" and not any(
                isinstance(c, dict) and c.get("code") == issue.code for c in clarify
            ):
                clarify.append(
                    {
                        "code": issue.code,
                        "message_en": issue.message_en,
                        "message_ja": issue.message_ja,
                    }
                )
        # Repair may have produced a formed solid — drop stale bend_geometry.
        ops_out = ir_out.get("ops") or []
        ents_out = ir_out.get("entities") or []
        formed = any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in ops_out) or (
            any(isinstance(e, dict) and e.get("kind") == "polygon" for e in ents_out)
        )
        if formed:
            clarify = [
                c
                for c in clarify
                if not (isinstance(c, dict) and c.get("code") in {"bend_geometry", "degraded_flat_plate"})
            ]
        ir_out["clarify"] = clarify

    return PipelineAResult(
        validation=parse_sketch_ir(ir_out),
        confidence=combined_conf,
        dispatch=dispatch,
        parse=parse,
        skipped_vlm=False,
    )
