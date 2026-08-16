"""Pipeline A — deterministic drawing parse → SketchIR (no VLM).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dispatch import DispatchResult, InputKind, classify_input
from engineering_parser import DrawingParseResult, cv_backend_status, parse_drawing_pages
from factory_kernel.cad_j_repair import repair_ir_from_verify
from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.cad_workspace import build_cad_workspace
from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.ir_from_constraints import ir_from_constraints
from factory_kernel.merge import merge_sketch_ir
from factory_kernel.qa_drawing import qa_drawing_parity
from engineering_parser.cv_live import apply_cv_to_pipeline_ir
from factory_kernel.stage_graph import (
    A_CONSTRAINT_GRAPH,
    A_OCR_PAYLOAD,
    A_OCR_TEXT,
    A_SOURCE_DOC,
)
from factory_kernel.trace import NextAction, StageId, StageStatus
from factory_kernel.trace_store import NullRecorder, TraceRecorder
from factory_kernel.verify import verify_sketch_ir

PIPELINE_MODE = os.environ.get("FACTORY_PIPELINE_MODE", "pipeline_a").strip().lower()
MIN_CONF = float(os.environ.get("FACTORY_PIPELINE_A_MIN_CONF", "0.72"))
CAD_J_REPAIR = os.environ.get("FACTORY_CAD_J_REPAIR", "1").strip().lower() not in ("0", "off", "false")


@dataclass
class PipelineAResult:
    validation: ValidationResult
    confidence: float
    dispatch: DispatchResult | None
    parse: DrawingParseResult | None
    skipped_vlm: bool = False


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
    recorder: TraceRecorder | None = None,
) -> PipelineAResult:
    """Run deterministic Pipeline A; returns validation + confidence.

    ``recorder`` receives an Engineering Trace entry per stage (ADR-0007). It is
    write-only observability: nothing below reads it, so a disabled recorder and
    an enabled one produce byte-identical results.
    """
    rec = recorder or NullRecorder()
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
        rec.block(
            StageId.FEATURE_RECOGNITION,
            code="photo_input",
            en="Photo input — the drawing lane cannot recognise features on a photograph.",
            ja="写真入力のため、図面レーンでフィーチャ認識を実行できません。",
        )
        return PipelineAResult(
            validation=parse_sketch_ir(stub),
            confidence=0.0,
            dispatch=dispatch,
            parse=None,
        )

    selected_pages = vision_images if vision_images else [image_path]

    # ── Feature Recognition (deterministic lane) ──────────────────────────────
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        parse = parse_drawing_pages(selected_pages, ocr_text, regions=regions)
        detected = [
            {
                "type": str(getattr(d, "kind", "") or "dimension"),
                "value": getattr(d, "value", None),
                "source": "engineering_parser",
            }
            for d in (parse.dimensions or [])
        ]
        st.set_input(
            refs=[A_SOURCE_DOC, A_OCR_TEXT],
            pages=len(selected_pages),
            ocr_regions=len(regions),
        )
        st.set_understanding({
            "lane": "pipeline_a_deterministic",
            "part_family": parse.part_family.value,
            "detected": detected,
            "bend_detected": parse.bend is not None,
            "page_views": (parse.metadata or {}).get("pages") if isinstance(parse.metadata, dict) else None,
        })
        cv_backend = cv_backend_status()
        st.set_output(
            detected_count=len(detected),
            part_family=parse.part_family.value,
            cv_backend_available=cv_backend.available,
        )
        st.note(
            f"Deterministic parse of {len(selected_pages)} page(s) recognised "
            f"{len(detected)} dimensioned entities; part family = {parse.part_family.value}.",
            ja=f"{len(selected_pages)}ページの決定論的解析で{len(detected)}件の寸法要素を認識しました。",
        )
        if not detected:
            st.set_status(StageStatus.DEGRADED)
            st.warn(
                "no_parsed_dimensions", severity="warn",
                en="The deterministic parser found no dimensioned entities.",
                ja="決定論的パーサーが寸法要素を検出できませんでした。",
            )
            st.uncertain(
                "geometry_unreadable",
                en="Geometry could not be read deterministically; the VLM lane may be required.",
                ja="幾何形状を決定論的に読み取れません。VLMレーンが必要な可能性があります。",
                resolution="retry",
            )

        if not cv_backend.available:
            # The code deliberately does NOT end in "_unavailable":
            # trace_report.is_infrastructure_code() reads that suffix as a dead
            # dependency, which would mark EVERY job on an OpenCV-less deploy
            # "blocked by infrastructure" and blank out its real engineering root
            # cause. That classification would also be wrong on the merits — a
            # missing detector NARROWS this stage's recall, it does not starve it.
            # The OCR lane still ran, so this stage's reading is still fair to judge.
            st.warn(
                "opencv_missing", severity="warn",
                en=(
                    "OpenCV is not installed, so the raster geometry lane cannot run — "
                    "circular features are recovered from OCR callouts alone, and a hole "
                    f"drawn without a callout cannot be found at all. ({cv_backend.detail})"
                ),
                ja=(
                    "OpenCV が未インストールのため、ラスター幾何レーンを実行できません。"
                    "円形フィーチャは OCR の寸法記載のみから復元され、記載のない穴は検出できません。"
                ),
            )

    bend_meta = None
    if parse.bend is not None:
        bend_meta = {
            "leg_a": parse.bend.leg_a,
            "leg_b": parse.bend.leg_b,
            "thickness": parse.bend.thickness,
            "radius": parse.bend.radius,
            "angle_deg": parse.bend.angle_deg,
        }

    # ── Relationship & Constraint ─────────────────────────────────────────────
    with rec.stage(StageId.RELATIONSHIP_CONSTRAINT) as st:
        graph = build_constraint_graph(
            ocr_text,
            part_family=parse.part_family.value,
            bend=bend_meta,
            parsed_dimensions=parse.dimensions,
        )
        st.set_input(refs=[A_OCR_TEXT], part_family=parse.part_family.value, bend=bend_meta)
        st.set_understanding({
            "constraints": graph.to_metadata(),
            "unresolved": list(graph.unresolved or []),
            "part_family": parse.part_family.value,
        })
        st.set_confidence(
            graph.confidence,
            basis="constraint_graph.confidence — deterministic OCR→constraint resolution",
        )
        st.set_output(refs=[A_CONSTRAINT_GRAPH], unresolved=len(graph.unresolved or []))
        for code in graph.unresolved or []:
            st.uncertain(
                str(code),
                en=f"Constraint '{code}' could not be resolved from the drawing.",
                ja=f"制約「{code}」を図面から解決できませんでした。",
            )
        if graph.unresolved:
            st.set_status(StageStatus.DEGRADED)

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

    # ── CAD Planning (the pre-emit gate) ──────────────────────────────────────
    with rec.stage(StageId.CAD_PLANNING) as st:
        workspace = build_cad_workspace(
            graph,
            source_page_count=len(selected_pages),
            pages_read=pages_read,
            confidence=graph.confidence,
        )
        st.set_input(refs=[A_CONSTRAINT_GRAPH], pages_read=pages_read)
        st.set_understanding({
            "next_action": workspace.next_action,
            "task_understood": workspace.task_understood,
            "evidence_count": len(workspace.evidence),
            "facts": [f.model_dump() for f in workspace.facts][:40],
            "unresolved": list(workspace.unresolved),
        })
        st.set_confidence(
            workspace.confidence,
            basis="cad_workspace.confidence — evidence coverage over the constraint graph",
        )
        st.set_output(task_understood=workspace.task_understood)
        for code in workspace.blocking_codes():
            st.warn(
                code, severity="error",
                en="A manufacturing constraint is unresolved; CAD planning cannot proceed.",
                ja="未解決の製造条件があるため、CAD計画を続行できません。",
            )
        if not workspace.task_understood:
            st.set_status(StageStatus.BLOCKED)
            st.set_next_action(NextAction.ASK_OPERATOR)

    if not workspace.task_understood:
        return PipelineAResult(
            validation=parse_sketch_ir(
                {
                    "units": "mm",
                    "view": "unknown",
                    "entities": [],
                    "clarify": workspace.clarify_items(),
                    "metadata": {"pipeline_a": True, "cad_workspace": workspace.model_dump()},
                }
            ),
            confidence=workspace.confidence,
            dispatch=dispatch,
            parse=parse,
        )

    # ── Base Feature ──────────────────────────────────────────────────────────
    with rec.stage(StageId.BASE_FEATURE) as st:
        ir_dict, conf = ir_from_constraints(graph, ocr_text)
        st.set_input(refs=[A_CONSTRAINT_GRAPH, A_OCR_TEXT])
        if ir_dict is None:
            st.set_status(StageStatus.FAIL)
            st.set_next_action(NextAction.ESCALATE)
            st.warn(
                "pipeline_a_no_ir", severity="error",
                en="The constraint graph did not yield a base profile.",
                ja="制約グラフから基本プロファイルを生成できませんでした。",
            )
        else:
            base_entities = [e for e in (ir_dict.get("entities") or []) if isinstance(e, dict)]
            base_ops = [o for o in (ir_dict.get("ops") or []) if isinstance(o, dict)]
            st.set_understanding({
                "base_sketch": base_entities[0].get("kind") if base_entities else None,
                "solid_op": base_ops[0].get("kind") if base_ops else None,
                "extrude_mm": next(
                    (o.get("height") for o in base_ops if o.get("kind") == "extrude"), None
                ),
                "entity_count": len(base_entities),
            })
            st.set_confidence(
                conf, basis="ir_from_constraints confidence — resolved constraints / required constraints"
            )
            st.set_ir(ir_dict)
            st.set_output(entities=len(base_entities), ops=len(base_ops))

    if ir_dict is None:
        return PipelineAResult(
            validation=ValidationResult(ok=False, errors=["pipeline_a_no_ir"]),
            confidence=conf,
            dispatch=dispatch,
            parse=parse,
        )

    # ── Dimension Assignment (OCR owns numbers) + live OpenCV topology ────────
    cv_meta: dict[str, Any] = {}
    with rec.stage(StageId.DIMENSION_ASSIGNMENT) as st:
        before_dims = len(ir_dict.get("dimensions") or [])
        ir_dict = merge_sketch_ir(ir_dict, payload)
        # Live OpenCV lane: topology (outline / hole positions) × OCR millimetres.
        # Was implemented + tested but never called from Pipeline A — wire it here.
        cv_page = selected_pages[0] if selected_pages else image_path
        # Prefer merge/ingest OCR for bolt callouts — PixelRAG can drop 「2×3-の6」.
        from engineering_parser.cv_live import repair_disk_bolts_from_ocr
        from factory_kernel.hole_pattern import parse_hole_pattern as _php

        bolt_ocr = ocr_text or ""
        meta_ocr = ""
        if isinstance(ir_dict.get("metadata"), dict):
            meta_ocr = str(ir_dict["metadata"].get("ocr_text") or "")
        parts = [p for p in (bolt_ocr, meta_ocr) if str(p).strip()]
        if parts:
            # Always union OCR sources; pick the one that parses a hole pattern first.
            best = max(parts, key=lambda t: (_php(t).count or 0, len(t)))
            bolt_ocr = "\n".join(dict.fromkeys([best, *parts]))

        family = str(parse.part_family.value if parse.part_family else "unknown")
        if family in ("unknown", "") and _php(bolt_ocr).count >= 2:
            family = "disk"

        ir_dict, cv_meta, cv_boost = apply_cv_to_pipeline_ir(
            ir_dict,
            image_path=cv_page,
            ocr_text=bolt_ocr,
            part_family=family,
        )
        repaired, bolt_meta = repair_disk_bolts_from_ocr(
            ir_dict, bolt_ocr, part_family=family
        )
        if bolt_meta.get("ocr_bolt_repair") and isinstance(repaired, dict):
            ir_dict = repaired
            cv_meta = {
                **(cv_meta or {}),
                **bolt_meta,
                "cv_applied": True,
                "cv_role": "ocr_pcd_bolts",
            }
            cv_boost = max(float(cv_boost or 0), 0.07)
        if cv_boost:
            conf = min(1.0, float(conf) + float(cv_boost))
        after_dims = [d for d in (ir_dict.get("dimensions") or []) if isinstance(d, dict)]
        ocr_bound = [d for d in after_dims if str(d.get("id") or "").startswith("ocr_")]
        st.set_input(refs=[A_OCR_PAYLOAD], dimensions_before=before_dims)
        st.set_understanding({
            "bindings": [
                {
                    "id": d.get("id"),
                    "type": d.get("dim_type") or d.get("kind"),
                    "value": d.get("value"),
                    "source": "ocr" if str(d.get("id") or "").startswith("ocr_") else "derived",
                }
                for d in after_dims
            ],
            "ocr_bound": len(ocr_bound),
            "derived": len(after_dims) - len(ocr_bound),
            "cv": {
                "live": bool(cv_meta.get("cv_live")),
                "applied": bool(cv_meta.get("cv_applied")),
                "role": cv_meta.get("cv_role"),
                "holes": cv_meta.get("cv_hole_count"),
                "outline": cv_meta.get("cv_outline_found"),
                "corroborated": cv_meta.get("cv_corroborated"),
            },
        })
        st.set_confidence(
            (len(ocr_bound) / len(after_dims)) if after_dims else 0.0,
            basis="share of dimensions bound to an OCR span (OCR owns numbers)",
        )
        st.set_ir(ir_dict)
        st.set_output(
            dimensions=len(after_dims),
            cv_applied=bool(cv_meta.get("cv_applied")),
            cv_holes=cv_meta.get("cv_hole_count"),
        )
        for d in ocr_bound:
            st.cite(kind="ocr_span", text=str(d.get("value") or ""), ref=f"dimension:{d.get('id')}")
        if cv_meta.get("cv_applied"):
            st.note(
                f"OpenCV topology applied ({cv_meta.get('cv_role')}); "
                f"holes={cv_meta.get('cv_hole_count')} outline={cv_meta.get('cv_outline_found')}.",
                ja=f"OpenCV位相を適用（{cv_meta.get('cv_role')}）。",
            )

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
                **({k: v for k, v in (cv_meta or {}).items() if k.startswith("cv_")}),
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

    # ── Mechanical Review (verify · repair · drawing parity) ──────────────────
    with rec.stage(StageId.MECHANICAL_REVIEW) as st:
        report = verify_sketch_ir(parsed.ir, ocr_text=ocr_text, vision_degraded=False)
        repaired = False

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
                        st.note(
                            f"CAD-J repair improved the verify score "
                            f"{report.score:.2f} → {repaired_report.score:.2f}; repaired IR accepted.",
                            ja=f"CAD-J修復により検証スコアが {report.score:.2f} → {repaired_report.score:.2f} に改善しました。",
                        )
                        parsed = repaired_parsed
                        report = repaired_report
                        repaired = True

        qa = qa_drawing_parity(parsed.ir, ocr_text)
        st.set_input(refs=["sketch_ir", A_OCR_TEXT])
        st.set_understanding({
            "verify_ok": report.ok,
            "verify_score": report.score,
            "part_family": report.part_family,
            "issues": [i.code for i in report.issues],
            "drawing_parity_ok": qa.ok,
            "drawing_parity_score": qa.score,
            "repaired": repaired,
        })
        st.set_confidence(
            min(report.score, qa.score),
            basis="min(verify_report.score, qa_drawing_parity.score) — deterministic gates",
        )
        if repaired:
            st.set_ir(parsed.ir.model_dump())
        st.set_output(verify_ok=report.ok, parity_ok=qa.ok)
        for issue in report.issues:
            st.warn(
                issue.code,
                severity=issue.severity,
                en=issue.message_en,
                ja=issue.message_ja,
            )
        if not report.ok:
            st.set_status(StageStatus.DEGRADED)
            st.set_next_action(NextAction.ASK_OPERATOR)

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
