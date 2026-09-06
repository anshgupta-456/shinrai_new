"""FACTORY sketch pipeline — Pipeline A first, VLM fallback.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, NamedTuple

from factory_kernel.clarify_policy import always_emit, blocks_geometry, is_blocking, is_soft
from factory_kernel.document_context import score_page_for_drawing
from factory_kernel.feature_cap import cap_features
from factory_kernel.hole_normalize import normalize_holes_in_plate
from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.merge import merge_sketch_ir
from factory_kernel.part_catalog import extract_part_catalog, select_part_text
from factory_kernel.stage_graph import (
    A_DOC_MARKDOWN,
    A_OCR_PAYLOAD,
    A_OCR_TEXT,
    A_SOURCE_DOC,
    A_SOURCE_PAGES,
)
from factory_kernel.trace import NextAction, StageId, StageStatus
from factory_kernel.trace_store import NullRecorder, TraceRecorder
from factory_kernel.verify import build_shaft_ir_from_ocr, verify_sketch_ir
from extraction_record import recording

from extract_sketch import extract_sketch_ir, vision_backend
from extract_eud import extract_sketch_ir_via_eud, factory_eud_enabled
from factory_rag import build_gbrain_context, factory_rag_enabled
from factory_conductor import FactoryExtractionPlan, plan_factory_extraction, resolve_worker_backend
from gemma_residency import ensure_gemma_warm
from gemma12b_auto_warm import ensure_gemma12b_warm
from qwen_auto_warm import ensure_qwen9b_warm
from factory_designer import (
    apply_designer_fusion,
    designer_enabled,
    plan_manufacturing_brief,
    select_geometry_pages,
)
from engineering_parser.cv_live import apply_cv_to_pipeline_ir
from engineering_parser.cv_stamp import stamp_cv_circles
from factory_ocr import (
    enrich_payload_with_regions,
    ocr_pages_direct_detail,
    attach_document_context,
    ingest_read_is_empty,
    ocr_pages_direct,
    enrich_payload_with_doc_md,
    hybrid_doc_markdown,
    markdown_page_count,
    fallback_clarify_stub,
    fallback_ir_from_ocr,
    ingest_sketch,
    ocr_source_path,
    ocr_text_from_ingest,
    order_form_clarify_stub,
    stamp_drawing_complexity,
)
from factory_kernel.document_context import form_without_drawing_geometry
from drawing_task_plan import (
    DrawingTaskPlan,
    attach_task_plan_metadata,
    extract_handwriting_annotations,
    merge_annotations_into_ir,
    mark_task_done,
    plan_drawing_tasks,
    should_plan_tasks,
)
from pipeline_a import PipelineAResult, run_pipeline_a, should_run_pipeline_a
from qa_review import qa_enabled, qa_reverify
from task_reverify import brief_task_reverify_with_qa
from view_crops import build_view_crops, view_crops_enabled, with_view_crops
from part_crops import crop_part, locate_catalog_on_page, part_crops_enabled, shift_regions, units_per_px_for
from cad_j_planner import (
    attach_cad_j_metadata,
    build_cad_j_output,
    build_cad_j_reflection,
    cad_j_enabled,
)

DEFAULT_QA_URL = os.environ.get(
    "FACTORY_QA_URL", os.environ.get("FACTORY_GENIUS_URL", "http://127.0.0.1:8003/v1")
).rstrip("/")
DEFAULT_QA_MODEL = os.environ.get("FACTORY_QA_MODEL", "shinrai-genius")
QA_REQUIRED = os.environ.get("FACTORY_QA_REQUIRED", "1").strip().lower() not in ("0", "false", "off")

# Small-VLM eval lanes (Fugu Worker). Production extraction uses gemma (26B+mmproj).
_EVAL_VLM_BACKENDS = frozenset(
    {"genie", "ernie", "geniesim", "genie-sim", "ernie-vl", "ernie4.5"}
)
#: Cap on the drawing text carried in the trace. Enough for the Tier-1 reasoner
#: to work with; small enough that a 12-page document cannot bloat trace.json.
_TRACE_OCR_TEXT_CAP = 20_000
_UNREAD_PAGE = re.compile(
    r"\[page\s+(?P<page>\d+)\s*:\s*vision fusion unavailable\]",
    re.IGNORECASE,
)


# Documented lane priors for the extraction plan's confidence. The conductor is a
# model classification, the heuristic is keyword matching — neither reports a score,
# so the trace records WHICH lane decided rather than inventing a number. Tunable,
# never silently wrong (same philosophy as engineering_ir._SOURCE_CONFIDENCE).
_PLAN_SOURCE_CONFIDENCE = {"conductor": 0.75, "heuristic": 0.5}

# Manufacturing process implied by a part family — an estimate for operator context,
# never an input to geometry or quoting.
_PROCESS_BY_FAMILY = {
    "plate": "machined_or_laser_cut_plate",
    "disk": "turned_or_laser_cut_disk",
    "shaft": "turned_shaft",
    "bracket": "sheet_metal_formed",
    "l_profile": "sheet_metal_formed",
    "sheet_metal_bend": "sheet_metal_formed",
}


# Backends served by the factory-vlm / Qwen lane. They never fall back to the genius:
# the whole point of that lane is that a tenant drawing stays on the small model.
_QWEN_VLM_BACKENDS = frozenset({"qwen9b", "qwen35", "qwen3.5", "qwen-9b"})


class FallbackDecision(NamedTuple):
    """Whether a failed vision extract may be retried on the genius, and why not."""

    retry: bool
    reason: str
    message_en: str
    message_ja: str
    kind: str  # trace note kind


def vlm_fallback_decision(
    *, backend: str, vision_ok: bool, genius_disabled: bool
) -> FallbackDecision:
    """The one place that decides whether a failed extract is retried on gemma.

    §3.6. This used to read ``if not factory_eud_enabled() and not vision_result.ok
    and allow_gemma_fallback``, so the retry existed ONLY on the one-shot lane. The
    EUD lane is the preferred lane and the one we are moving traffic to, and it was
    the lane with the weaker failure behaviour — a policy nobody chose, produced by
    a condition that grew a clause. Which lane extracted is not a fact about whether
    a retry is allowed, so it is not an input here.

    Pure, and separated from ``ensure_gemma_warm``: policy first, then reachability.
    A retry the policy forbids must never probe the genius at all, and a retry the
    policy allows must still be skipped if the genius is cold — two different noes
    that the old single boolean could not tell apart in the trace.
    """
    b = (backend or "").strip().lower()
    if vision_ok:
        return FallbackDecision(False, "vision_ok", "", "", "policy")
    if b in _QWEN_VLM_BACKENDS:
        return FallbackDecision(
            False, "qwen_lane_no_genius",
            "factory-vlm / Qwen failed — this lane does not fall back to Genius"
            + (" (FACTORY_VLM_NO_GENIUS_FALLBACK)." if genius_disabled else "."),
            "factory-vlm / Qwen が失敗。このレーンは Genius にフォールバックしません。",
            "policy",
        )
    if genius_disabled:
        return FallbackDecision(
            False, "genius_fallback_disabled",
            f"Backend '{backend}' failed; Genius fallback disabled "
            "(FACTORY_VLM_NO_GENIUS_FALLBACK).",
            f"バックエンド「{backend}」が失敗。Genius フォールバックは無効です。",
            "policy",
        )
    if b not in _EVAL_VLM_BACKENDS:
        return FallbackDecision(
            False, "backend_not_eligible",
            f"Backend '{backend}' failed; it is not an eval VLM lane, so there is "
            "nothing to fall back FROM.",
            f"バックエンド「{backend}」が失敗。評価用VLMレーンではないためフォールバックしません。",
            "policy",
        )
    return FallbackDecision(
        True, "retry_on_gemma",
        f"Backend '{backend}' returned no usable IR; retrying on gemma.",
        f"バックエンド「{backend}」が有効なIRを返さなかったため gemma で再試行しました。",
        "heuristic",
    )


def _process_for_family(family: str) -> str:
    return _PROCESS_BY_FAMILY.get((family or "").strip().lower(), "unknown")


def _extraction_backend(resolved_worker: str) -> str:
    """Honor FACTORY_VISION_BACKEND=gemma for production; conductor worker for eval VLMs."""
    configured = vision_backend()
    if configured not in _EVAL_VLM_BACKENDS:
        return configured
    return resolved_worker


def _stamp_cv_circles(payload: dict[str, Any], image_path: Path) -> None:
    """Deterministic circle detection → payload metadata (feature-flagged).

    The single-shot VLM UNDER-enumerates circular features on complex drawings
    (measured 32% recall on real drawings). This runs the deterministic Hough
    detector once and stashes the count + positions into the ingest payload
    metadata, so ``merge_sketch_ir`` carries it onto the IR and ``verify`` can
    cross-check the model's hole count against it — and (injection step) place
    holes the VLM missed.

    TRUST: CV owns COUNT and POSITION (topology, vision's domain) ONLY — never a
    diameter or any number, which remain OCR's authority. Additive and
    fail-open: any error or a missing OpenCV leaves the payload untouched and
    the pipeline falls back to the VLM count. Flag ``FACTORY_CV_DETECT`` (default
    on; ``0`` disables).
    """
    if os.environ.get("FACTORY_CV_DETECT", "1") != "1":
        return
    try:
        from engineering_parser.circles import detect_circles

        res = detect_circles(image_path)
    except Exception:  # noqa: BLE001 — detector is advisory; never block the pipeline
        return
    if not res.available:
        return
    meta = payload.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["cv_circle_count"] = res.count
        meta["cv_circles"] = [
            {"cx": c.cx, "cy": c.cy, "radius": c.radius} for c in res.circles
        ]


def verify_with_reprojection(ir: Any, *, cv_page: Path | None = None, **kw: Any) -> Any:
    """``verify_sketch_ir`` with the §6 re-projection report attached when the page can
    be read — the ONE place every verify site goes through, so the check cannot be
    present on one branch and absent on another (the drift §10 exists to end).

    No page, no OpenCV, no outline → ``reprojection=None`` ("not checked"). Never an
    empty report: ``ReprojectionReport.ok`` is False for no scores, and passing that
    would fail every job on a page the detector simply could not read.
    """
    report = None
    if cv_page is not None:
        try:
            from reprojection_masks import reprojection_report

            report = reprojection_report(ir, cv_page)
        except Exception:  # noqa: BLE001 — a mask we cannot build is "not checked"
            report = None
    return verify_sketch_ir(ir, reprojection=report, **kw)


def best_of_n_count() -> int:
    """How many VLM proposals to sample per drawing (``FACTORY_BEST_OF_N``); 1 = off."""
    from factory_kernel.switches import switch

    try:
        return max(1, min(8, int(switch("FACTORY_BEST_OF_N", "1"))))
    except (TypeError, ValueError):
        return 1


async def sample_best_of_n(
    first: ValidationResult,
    sampler: Any,
    *,
    n: int,
    cv_page: Path | None,
    ocr_text: str,
    stage: Any = None,
) -> ValidationResult:
    """§6 best-of-N on the extraction seam: ``n - 1`` further proposals from ``sampler``
    (``await sampler(seed_offset)`` → ``ValidationResult``), each put through the same
    pattern expansion and cap as the first, scored against the page's silhouette mask,
    and chosen by ``best_of_n.select_best`` — a total order under which the greedy first
    proposal is never beaten by a worse one. No mask, no sampling: without the ink there
    is nothing deterministic to choose by, and the calls would be spent for nothing.
    Never raises; a sampler failure is a missing proposal, not a failed job."""
    if n <= 1 or first.ir is None:
        return first
    from factory_kernel.best_of_n import Candidate, never_worse_than_first, select_best
    from reprojection_masks import front_mask_from_page, score_front

    mask = front_mask_from_page(cv_page)
    if mask is None:
        if stage is not None:
            try:
                stage.note("best-of-N skipped: no silhouette mask for this page", ja="ベストオブNをスキップ（マスクなし）。")
            except Exception:  # noqa: BLE001
                pass
        return first

    results: list[ValidationResult] = [first]
    for k in range(1, n):
        try:
            extra = await sampler(k)
        except Exception as exc:  # noqa: BLE001 — a missing proposal, never a failed job
            print(f"[factory] best-of-N proposal {k} failed: {exc}", flush=True)
            continue
        if extra is None or extra.ir is None:
            continue
        results.append(cap_vision_result(expand_pattern_result(extra), ocr_text=ocr_text))

    candidates: list[Candidate] = []
    for i, r in enumerate(results):
        assert r.ir is not None
        codes = [c.code for c in (r.ir.clarify or [])]
        try:
            iou: float | None = float(score_front(r.ir, mask))
        except Exception:  # noqa: BLE001 — an unprojectable proposal scores nothing
            iou = None
        candidates.append(Candidate(
            ir=r.ir.model_dump(), verify_ok=not is_blocking(codes),
            reprojection_iou=iou, label=f"proposal {i}",
        ))
    selection = select_best(candidates)
    if not never_worse_than_first(selection, candidates):
        # The property the module states; if it ever fails, keep the first and say so.
        print("[factory] best-of-N: selector would have returned a worse proposal; kept the first", flush=True)
        return first
    ious = [c.reprojection_iou for c in candidates]
    summary = f"n={len(candidates)} chosen={selection.index} ({selection.reason}); ious={ious}"
    print(f"[factory] best-of-N: {summary}", flush=True)
    if stage is not None:
        try:
            stage.note(f"best-of-N: {summary}", ja=f"ベストオブN: {len(candidates)}案から{selection.index}番を採用。")
        except Exception:  # noqa: BLE001
            pass
    winner = results[selection.index]
    assert winner.ir is not None
    ir_dict = winner.ir.model_dump()
    meta = dict(ir_dict.get("metadata") or {}) if isinstance(ir_dict.get("metadata"), dict) else {}
    meta["best_of_n"] = {
        "n": len(candidates), "chosen": selection.index, "reason": selection.reason,
        "ious": ious, "verify_ok": [c.verify_ok for c in candidates],
    }
    ir_dict["metadata"] = meta
    parsed = parse_sketch_ir(ir_dict)
    if parsed.ir is None:
        return winner
    return ValidationResult(ok=winner.ok, ir=parsed.ir, errors=list(winner.errors), clarify=parsed.clarify)


def expand_pattern_result(result: ValidationResult, *, stage: Any = None) -> ValidationResult:
    """§4.2 — a ``bolt_circle`` / ``hole_array`` the model stated as ONE feature becomes
    its holes, deterministically, from the numbers it read (``hole_pattern
    .expand_pattern_features``). Runs BEFORE the cap so the cap counts the placed holes
    against the sheet's callouts like any others. Never raises; a no-op returns the same
    result object."""
    if result.ir is None:
        return result
    try:
        from factory_kernel.hole_pattern import expand_pattern_features

        expanded, notes = expand_pattern_features(result.ir.model_dump())
    except Exception as exc:  # noqa: BLE001
        print(f"[factory] pattern expansion skipped: {exc}", flush=True)
        return result
    if expanded is None or not notes or not any(":expanded=" in n for n in notes):
        return result
    parsed = parse_sketch_ir(expanded)
    if parsed.ir is None:
        return result
    print(f"[factory] pattern expansion: {', '.join(notes)}", flush=True)
    if stage is not None:
        try:
            stage.note(f"pattern expansion: {', '.join(notes)}", ja="パターン注記から穴を配置しました。")
        except Exception:  # noqa: BLE001
            pass
    return ValidationResult(
        ok=result.ok and parsed.ok, ir=parsed.ir,
        errors=[*result.errors, *parsed.errors], clarify=parsed.clarify,
    )


def cap_vision_result(
    result: ValidationResult, *, ocr_text: str, stage: Any = None
) -> ValidationResult:
    """The deterministic cap on what the model enumerated, applied to the extraction
    result before anything merges it — ``factory_kernel.feature_cap``.

    Sits on the ONE seam every vision lane returns through (one-shot, EUD, the Gemma
    retry), so a runaway is bounded the same way whichever lane produced it. Pipeline A's
    own IR is not capped: its holes are PLACED from callouts, not enumerated.

    Never raises, and never makes a job worse: an IR the cap cannot re-parse keeps the
    original, and a no-op returns the same result object. ``ok`` follows the lane's own
    contract — ``parse_sketch_ir`` says a document with a clarify is not ``ok`` — so a
    capped reading takes the same head a reading with a model clarify already takes.
    """
    if result.ir is None:
        return result
    try:
        capped, report = cap_features(result.ir.model_dump(), ocr_text=ocr_text)
    except Exception as exc:  # noqa: BLE001 — the cap is a guard, not a gate
        print(f"[factory] feature cap skipped: {exc}", flush=True)
        return result
    if not report.applied:
        return result
    parsed = parse_sketch_ir(capped)
    if parsed.ir is None:
        print(f"[factory] feature cap produced an unparseable IR, kept the original: {parsed.errors[:1]}", flush=True)
        return result
    summary = (
        f"holes {report.holes_before}->{report.holes_after} (sheet supports "
        f"{report.expected_holes}); dropped duplicates={report.dropped_duplicates} "
        f"outside={report.dropped_outside} overrun={report.dropped_overrun} "
        f"features={report.dropped_features_overrun}"
    )
    print(f"[factory] feature cap applied: {summary}", flush=True)
    if stage is not None:
        try:
            stage.warn(
                "feature_cap",
                severity="warn",
                en=f"Feature cap applied — {summary}.",
                ja=f"フィーチャ上限を適用 — {summary}。",
            )
        except Exception:  # noqa: BLE001 — observability never blocks the job
            pass
    return ValidationResult(
        ok=result.ok and parsed.ok,
        ir=parsed.ir,
        errors=[*result.errors, *parsed.errors],
        clarify=parsed.clarify,
    )


def _cv_detect_page(image_path: Path, vision_images: list[Path] | None) -> Path:
    """The raster the detector should read.

    ``cv2.imread`` cannot open a PDF — it returns None, which ``detect_circles``
    reports as ``available=False``, i.e. indistinguishable from "no circles".
    A PDF's drawing lives in its RENDERED pages, so prefer those and fall back to
    the upload itself only for direct image uploads. (docs/CV-DETECTION-PIPELINE.md
    specified `vision_images[0]`; the original call site passed the raw upload,
    which silently no-opped on every PDF — the dominant input.)
    """
    if image_path.suffix.lower() == ".pdf" and vision_images:
        return vision_images[0]
    return image_path


def _source_pages_stub(source_pages: dict[str, Any]) -> ValidationResult:
    return parse_sketch_ir(
        {
            "units": "mm",
            "view": "unknown",
            "entities": [],
            "features": [],
            "ops": [],
            "clarify": [
                {
                    "code": "source_pages_unread",
                    "message_en": "All source pages must be read before the drawing can be understood or modeled.",
                    "message_ja": "図面を理解・生成する前に、すべての原稿ページを読み取る必要があります。",
                }
            ],
            "metadata": {"source_pages": source_pages},
        }
    )


def _merge_soft_notes(ir_dict: dict[str, Any], notes: list[dict[str, Any]]) -> dict[str, Any]:
    if not notes:
        return ir_dict
    clarify = list(ir_dict.get("clarify") or [])
    codes = {c.get("code") for c in clarify if isinstance(c, dict)}
    for n in notes:
        if isinstance(n, dict) and n.get("code") not in codes:
            clarify.append(n)
    ir_dict["clarify"] = clarify
    return ir_dict


def _stamp_part_scope(
    ir_dict: dict[str, Any],
    part_catalog: list[dict[str, Any]] | None,
    selected_part_id: str | None,
) -> dict[str, Any]:
    if part_catalog:
        ir_dict["parts"] = part_catalog
        ir_dict["selected_part_id"] = selected_part_id
        ir_dict.setdefault("metadata", {})
        if isinstance(ir_dict["metadata"], dict):
            ir_dict["metadata"]["selected_part_id"] = selected_part_id
            ir_dict["metadata"]["part_count"] = len(part_catalog)
    return ir_dict


def _clarify_from_verify(ir_dict: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    issues = report.get("issues") or []
    clarify = list(ir_dict.get("clarify") or [])
    for issue in issues:
        if not isinstance(issue, dict):
            continue
        if issue.get("severity") != "error":
            continue
        code = str(issue.get("code") or "verify_failed")
        if any(isinstance(c, dict) and c.get("code") == code for c in clarify):
            continue
        clarify.append(
            {
                "code": code,
                "message_en": str(issue.get("message_en") or code),
                "message_ja": str(issue.get("message_ja") or ""),
            }
        )
    ir_dict["clarify"] = clarify
    return ir_dict


def _page_texts_from_ocr(ocr_text: str, page_count: int) -> list[str]:
    if not ocr_text:
        return [""] * page_count
    parts = re.split(r"<PAGE>\s*", ocr_text, flags=re.IGNORECASE)
    if len(parts) >= page_count:
        return [p.strip() for p in parts[:page_count]]
    return [ocr_text] * page_count


def _document_read_pages(markdown: str, page_count: int) -> tuple[list[int], list[int]]:
    """Return read and unread page numbers without trusting marker count alone."""
    expected = max(1, int(page_count))
    if not markdown.strip():
        return [], list(range(1, expected + 1))

    unavailable = {
        int(match.group("page"))
        for match in _UNREAD_PAGE.finditer(markdown)
        if 1 <= int(match.group("page")) <= expected
    }
    marker_count = markdown_page_count(markdown)
    if marker_count != expected:
        read = list(range(1, min(expected, marker_count) + 1))
    else:
        read = [page for page in range(1, expected + 1) if page not in unavailable]
    read_set = set(read)
    return read, [page for page in range(1, expected + 1) if page not in read_set]


def _ingest_read_pages(payload: dict[str, Any], page_count: int) -> tuple[list[int], list[int]]:
    """Use ingest provenance to prove which source pages produced text."""
    expected = max(1, int(page_count))
    read: set[int] = set()
    has_text = False
    for chunk in payload.get("chunks") or []:
        if not isinstance(chunk, dict):
            continue
        if str(chunk.get("content") or chunk.get("text") or "").strip():
            has_text = True
        start = chunk.get("page_start")
        end = chunk.get("page_end")
        if not isinstance(start, int) or not isinstance(end, int):
            continue
        read.update(range(max(1, start), min(expected, end) + 1))
    if expected == 1 and has_text and not read:
        read.add(1)
    ordered = sorted(read)
    return ordered, [page for page in range(1, expected + 1) if page not in read]


def _stamp_cad_j(
    ir_dict: dict[str, Any],
    *,
    ocr_text: str,
    plan: FactoryExtractionPlan | None = None,
    skipped_vlm: bool = False,
) -> dict[str, Any]:
    """Attach CAD-J reflection + QA output bundle to job IR metadata."""
    if not cad_j_enabled():
        return ir_dict
    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    vr = meta.get("verify_report") if isinstance(meta.get("verify_report"), dict) else {}
    task_plan = meta.get("drawing_task_plan") if isinstance(meta.get("drawing_task_plan"), dict) else None
    fugu = meta.get("fugu") if isinstance(meta.get("fugu"), dict) else {}
    conf = float(
        fugu.get("pipeline_a_confidence")
        or meta.get("confidence")
        or vr.get("score")
        or 0
    )
    reflection = build_cad_j_reflection(
        ocr_text=ocr_text,
        part_family=str(vr.get("part_family") or (plan.part_family if plan else "unknown")),
        units=str(ir_dict.get("units") or "mm"),
        primary_view=str(ir_dict.get("view") or "unknown"),
        annotations=list(ir_dict.get("annotations") or []),
        task_plan_meta=task_plan,
        confidence=conf,
        verify_ok=vr.get("ok") if vr else None,
        skipped_vlm=skipped_vlm or bool(fugu.get("pipeline_a_skipped_vlm")),
        ir_dict=ir_dict,
    )
    output = build_cad_j_output(ir_dict, verify_report=vr)
    return attach_cad_j_metadata(ir_dict, reflection=reflection, output=output)


async def _run_reverify_pass(
    vision_input: Path | list[Path],
    ir_dict: dict[str, Any],
    *,
    ocr_text: str,
    page_count: int,
    complexity: str,
    brief: Any,
    doc_markdown: str = "",
    image_path: Path,
) -> dict[str, Any]:
    """Task-plan reverify (complex PDFs) or legacy qa_reverify."""
    if should_plan_tasks(page_count=page_count, complexity=complexity, ocr_text=ocr_text):
        task_plan = plan_drawing_tasks(
            ocr_text,
            page_count=page_count,
            complexity=complexity,
            source_path=str(image_path),
            designer_page=getattr(brief, "primary_geometry_page", None) if brief else None,
            brief_summary_en=getattr(brief, "summary_en", "") if brief else "",
            brief_summary_ja=getattr(brief, "summary_ja", "") if brief else "",
        )
        annotations = extract_handwriting_annotations(ocr_text, doc_markdown=doc_markdown)
        ir_dict = merge_annotations_into_ir(ir_dict, annotations)
        mark_task_done(task_plan, "extract_geometry")
        items = await brief_task_reverify_with_qa(
            vision_input,
            ir_dict,
            task_plan,
            ocr_text=ocr_text,
            genius_url=DEFAULT_QA_URL,
            model=DEFAULT_QA_MODEL,
        )
        ir_dict = attach_task_plan_metadata(ir_dict, task_plan)
        if items:
            ir_dict = _merge_soft_notes(ir_dict, items)
        return ir_dict

    if qa_enabled():
        try:
            qa_items = await qa_reverify(
                vision_input,
                ir_dict,
                ocr_text,
                genius_url=DEFAULT_QA_URL,
                model=DEFAULT_QA_MODEL,
            )
        except Exception as exc:
            ir_dict = _merge_soft_notes(
                ir_dict,
                [
                    {
                        "code": "qa_unavailable",
                        "message_en": f"Drawing QA was unavailable: {exc}",
                        "message_ja": "図面QAを実行できませんでした。技術確認が必要です。",
                    }
                ],
            )
            ir_dict.setdefault("metadata", {})
            if isinstance(ir_dict["metadata"], dict):
                ir_dict["metadata"]["qa_reverify"] = {"consistent": False, "unavailable": True}
            return ir_dict
        if qa_items:
            ir_dict = _merge_soft_notes(ir_dict, qa_items)
            if isinstance(ir_dict.get("metadata"), dict):
                ir_dict["metadata"]["qa_reverify"] = {"consistent": False, "count": len(qa_items)}
            return ir_dict
        if isinstance(ir_dict.get("metadata"), dict):
            ir_dict["metadata"]["qa_reverify"] = {"consistent": True, "count": 0}
    elif QA_REQUIRED:
        ir_dict = _merge_soft_notes(
            ir_dict,
            [
                {
                    "code": "qa_unavailable",
                    "message_en": "Drawing QA is required but disabled.",
                    "message_ja": "必須の図面QAが無効です。",
                }
            ],
        )
        ir_dict.setdefault("metadata", {})
        if isinstance(ir_dict["metadata"], dict):
            ir_dict["metadata"]["qa_reverify"] = {"consistent": False, "unavailable": True}
    return ir_dict


#: Sources that mean the extent was read from WHERE IT SITS on the page — a number in the
#: outline's own dimension band, or one on a dimension line whose ends are its edges.
#:
#: `ocr_callout` and `cv` are deliberately absent, and that is a measured decision rather
#: than caution. On normaldrawing_2 (container, 2026-09-06) there is no positional
#: evidence at all and the callout is `20×2`; admitting it here replaced a 702 × 94 read
#: with 20 × 2 for a 762 × 220 part. Position is the entire reason this preference is
#: allowed to override a degraded VLM — without it there is nothing to prefer.
_GROUNDED_EXTENT_SOURCES = frozenset({"ocr_positioned", "ink_span"})


def _pipeline_a_grounded(pa: "PipelineAResult | None") -> Any | None:
    """Pipeline A's IR when its plate extent came from evidence rather than a guess.

    Pipeline A is discarded above whenever its CONFIDENCE score misses
    ``FACTORY_PIPELINE_A_MIN_CONF``. That gate has exactly one job: decide whether a VLM
    call is worth making. When the VLM then fails, the gate has thrown away the only real
    reading of the sheet in favour of whatever the degraded lane can assemble.

    Measured in the container, 2026-09-06, normaldrawing_1: the outline's own dimension
    bands give 1150 x 550 — what the sheet states — and the degraded lane returned
    576 x 551, which are the R576 and R551 RADII picked up by the largest-two-linears
    fallback. Confidence said the first was uncertain; it was still right, and grounded.
    """
    if pa is None or pa.validation.ir is None or not pa.validation.ir.entities:
        return None
    # A position is measured against an OUTLINE, so the outline has to be a real one.
    # `contour` is the blob-tracing fallback and it is wrong often enough to matter:
    # measured on complex_drawing_1 (container, 2026-09-06), its positions give
    # 190 x 229 for a 660 x 495 part while the degraded lane at least recovers the 660.
    meta = pa.validation.ir.metadata if isinstance(pa.validation.ir.metadata, dict) else {}
    if str(meta.get("outline_source") or "") not in ("ink_faces", "vector"):
        return None
    for dim in (pa.validation.ir.dimensions or []):
        target = str(getattr(dim, "target", "") or "")
        source = str(getattr(dim, "source", "") or "")
        if target.startswith(("plate", "rect")) and source in _GROUNDED_EXTENT_SOURCES:
            return pa.validation.ir
    return None


async def _finalize_pipeline_a(
    pa: PipelineAResult,
    image_path: Path,
    *,
    ocr_text: str,
    payload: dict[str, Any],
    worker: str,
    plan: FactoryExtractionPlan,
    doc_lane: str | None,
    doc_markdown_meta: dict[str, Any],
    page_count: int = 1,
    brief: Any = None,
    doc_markdown: str = "",
    part_catalog: list[dict[str, Any]] | None = None,
    selected_part_id: str | None = None,
    cv_page: Path | None = None,
) -> ValidationResult | None:
    """Return finalized ValidationResult when Pipeline A skips VLM; else None."""
    if not pa.skipped_vlm or pa.validation.ir is None:
        return None

    ir_dict = attach_document_context(
        pa.validation.ir.model_dump(), payload, source_path=str(image_path)
    )
    ir_dict.setdefault("metadata", {})
    ir_dict = _stamp_part_scope(ir_dict, part_catalog, selected_part_id)
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["fugu"] = {
            "plan": {
                "worker": worker,
                "complexity": plan.complexity,
                "part_family": plan.part_family,
                "max_vision_pages": plan.max_vision_pages,
                "source": plan.source,
            },
            "doc_lane": doc_lane or payload.get("metadata", {}).get("doc_markdown_lane"),
            "pipeline_mode": "pipeline_a",
            "pipeline_a_confidence": pa.confidence,
            "pipeline_a_skipped_vlm": True,
            "pipeline_a_skipped_pixelrag": not doc_markdown_meta,
        }
        if doc_markdown_meta:
            ir_dict["metadata"]["doc_markdown"] = doc_markdown_meta
    parsed_pa = parse_sketch_ir(ir_dict)
    if parsed_pa.ir is None:
        return parsed_pa

    report = verify_with_reprojection(
        parsed_pa.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=False
    )
    ir_dict = parsed_pa.ir.model_dump()
    ir_dict = _stamp_part_scope(ir_dict, part_catalog, selected_part_id)
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["verify_report"] = report.to_dict()
    if not report.ok:
        ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
        ir_dict = _stamp_cad_j(ir_dict, ocr_text=ocr_text, plan=plan, skipped_vlm=True)
        return parse_sketch_ir(ir_dict)

    ir_dict = await _run_reverify_pass(
        image_path,
        ir_dict,
        ocr_text=ocr_text,
        page_count=page_count,
        complexity=plan.complexity,
        brief=brief,
        doc_markdown=doc_markdown,
        image_path=image_path,
    )
    ir_dict = _stamp_cad_j(ir_dict, ocr_text=ocr_text, plan=plan, skipped_vlm=True)
    return parse_sketch_ir(ir_dict)


def _vision_pages(
    vision_images: list[Path] | None,
    plan: FactoryExtractionPlan,
    *,
    ocr_text: str = "",
) -> list[Path] | Path:
    if not vision_images:
        return []
    limit = max(1, plan.max_vision_pages)
    if len(vision_images) <= limit:
        return vision_images[:limit]

    page_texts = _page_texts_from_ocr(ocr_text, len(vision_images))
    scored = [
        (score_page_for_drawing(page_texts[i]), i, img)
        for i, img in enumerate(vision_images)
    ]
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [img for _, _, img in scored[:limit]]


async def run_factory_fugu_pipeline(
    image_path: Path,
    *,
    tenant_id: str,
    product: str,
    ingest_url: str | None = None,
    vision_images: list[Path] | None = None,
    source_name: str = "",
    selected_part_id: str | None = None,
    recorder: TraceRecorder | None = None,
) -> ValidationResult:
    """Fugu loop: ingest OCR → Pipeline A (before PixelRAG) → doc lane → VLM fallback → verify → 26B qa_reverify.

    ``recorder`` receives an Engineering Trace entry per stage (ADR-0007). It is
    write-only: no gate below reads it, so tracing on and tracing off produce
    identical geometry.

    The raw model answers of every extraction lane called from here are retained under
    the same job dir (``extraction_record``) for as long as this runs. The NullRecorder
    has no job dir, so ``FACTORY_TRACE=0`` switches that off too — one kill switch, not
    two.
    """
    rec = recorder or NullRecorder()
    with recording(getattr(rec, "job_dir", None)):
        return await _run_factory_fugu_pipeline(
            image_path,
            tenant_id=tenant_id,
            product=product,
            ingest_url=ingest_url,
            vision_images=vision_images,
            source_name=source_name,
            selected_part_id=selected_part_id,
            rec=rec,
        )


async def _run_factory_fugu_pipeline(
    image_path: Path,
    *,
    tenant_id: str,
    product: str,
    ingest_url: str | None,
    vision_images: list[Path] | None,
    source_name: str,
    selected_part_id: str | None,
    rec: TraceRecorder,
) -> ValidationResult:
    # The raster §6 compares the solid against. Chosen once; the mask itself is built
    # lazily, and only after the gates below have decided there is a part to check.
    cv_page: Path | None = _cv_detect_page(image_path, vision_images)
    ocr_path = ocr_source_path(image_path, vision_images)
    ingest_error: str | None = None
    payload: dict[str, Any] = {"chunks": [], "regions": []}
    page_count = len(vision_images) if vision_images else 1

    # ── Drawing Understanding ─────────────────────────────────────────────────
    with rec.stage(StageId.DRAWING_UNDERSTANDING) as st:
        st.set_input(
            refs=[A_SOURCE_DOC],
            source=image_path.name,
            pages=page_count,
            selected_part_id=selected_part_id,
        )
        try:
            payload = await ingest_sketch(
                ocr_path, tenant_id=tenant_id, product=product, ingest_url=ingest_url
            )
        except Exception as exc:
            ingest_error = str(exc)

        # Ingest-first. PixelRAG/Qwen doc fusion is DEFERRED until Pipeline A
        # misses its confidence gate (or OCR is too sparse to even try A).
        ocr_text = ocr_text_from_ingest(payload)

        # RESCUE (2026-09-03): the sidecar can come back with nothing on a SCAN even
        # though the OCR service reads it perfectly well. Measured on a real customer
        # sheet: 30 items direct (1150, 551, R576, 475, Ø13, Ø10, 3.2t) versus six
        # chunks and five characters through the sidecar, which calls the same endpoint,
        # logs 200, and loses the result inside its vendored parser.
        #
        # Without this the run blocks at `source_pages_unread` below and the drawing is
        # reported as having no geometry — the pipeline never reaches the doc lane that
        # could have rescued it. So ask the OCR service directly, once, before that
        # verdict is taken. Fail-soft: no endpoint configured, or any error, and the
        # empty read stands exactly as before.
        if ingest_read_is_empty(payload):
            direct, direct_regions = await ocr_pages_direct_detail(
                vision_images or [image_path]
            )
            if direct.strip():
                print(
                    f"[factory] direct OCR rescue: {len(direct)} chars, "
                    f"{len(direct_regions)} regions "
                    f"({len(vision_images or [image_path])} page(s))",
                    flush=True,
                )
                payload = enrich_payload_with_doc_md(payload, direct, "direct_ocr")
                # The BOXES, not just the text. Without them every positioned lane —
                # dimension binding, the extent bands, callout contradiction — is dead in
                # a rescued job, and the extent falls back to the largest two linears.
                payload = enrich_payload_with_regions(payload, direct_regions)
                ocr_text = ocr_text_from_ingest(payload)
        payload = stamp_cv_circles(payload, image_path, vision_images=vision_images)
        uocr_md: str | None = None
        doc_lane: str | None = None
        doc_markdown_meta: dict[str, Any] = {}
        read_pages, unread_pages = _ingest_read_pages(payload, page_count)
        source_pages = {
            "expected_pages": page_count,
            "read_pages": read_pages,
            "unread_pages": unread_pages,
            "read_count": len(read_pages),
            "complete": len(unread_pages) == 0,
            "lane": "ingest",
            "pixelrag_deferred": True,
        }
        payload.setdefault("metadata", {})
        if isinstance(payload["metadata"], dict):
            payload["metadata"]["source_pages"] = source_pages
        # Deterministic circle detection → payload metadata (topology backstop for the
        # VLM's under-enumeration). Runs once here, flows into every downstream merge.
        _stamp_cv_circles(payload, _cv_detect_page(image_path, vision_images))

        st.set_understanding({
            "document_type": "engineering_drawing",
            "pages_expected": page_count,
            "pages_read": read_pages,
            "pages_unread": unread_pages,
            "doc_lane": "ingest",
            "doc_chars": len(ocr_text or ""),
            "ocr_chars": len(ocr_text or ""),
            "cv_circle_count": (payload.get("metadata") or {}).get("cv_circle_count"),
            "pixelrag_deferred": True,
            # The drawing text itself, so the ADR-0008 second reading has a
            # durable source. It previously came from `job.ir.metadata.ocr_text`,
            # which is empty whenever the run failed before committing an IR, or
            # took a path (form_only) whose metadata omits the key — i.e. the
            # dual path silently skipped exactly the drawings worth analysing.
            # Bounded so a long multi-page document cannot bloat the trace.
            "ocr_text": (ocr_text or "")[:_TRACE_OCR_TEXT_CAP],
        })
        st.set_confidence(
            len(read_pages) / max(1, page_count),
            basis="read_pages / expected_pages — page-coverage ledger from ingest provenance",
        )
        st.set_output(
            refs=[A_OCR_PAYLOAD, A_OCR_TEXT, A_SOURCE_PAGES],
            chunks=len(payload.get("chunks") or []),
            regions=len(payload.get("regions") or []),
            cv_circle_count=(payload.get("metadata") or {}).get("cv_circle_count"),
        )
        st.note(
            f"Read {len(read_pages)}/{page_count} source page(s) via ingest; "
            f"{len(ocr_text or '')} chars. PixelRAG deferred until Pipeline A misses.",
            ja=f"インジェストで {len(read_pages)}/{page_count} ページを読み取り。PixelRAGはPipeline A失敗時のみ。",
        )
        if ingest_error:
            st.set_status(StageStatus.DEGRADED)
            st.warn(
                "ingest_degraded", severity="warn",
                en=f"The ingest sidecar failed: {ingest_error}. OCR text may be incomplete.",
                ja=f"インジェストに失敗しました: {ingest_error}。OCRテキストが不完全な可能性があります。",
            )
        if unread_pages:
            st.set_status(StageStatus.BLOCKED if page_count > 1 else StageStatus.DEGRADED)
            st.warn(
                "source_pages_unread", severity="error",
                en=f"Pages {unread_pages} were not read — the drawing cannot be fully understood.",
                ja=f"ページ {unread_pages} を読み取れていません。図面を完全に理解できません。",
            )
            st.uncertain(
                "source_pages_unread",
                en="Every source page must be read before the drawing can be modelled.",
                ja="図面を生成する前に、すべての原稿ページを読み取る必要があります。",
                resolution="retry",
            )
            if page_count > 1:
                st.set_next_action(NextAction.ASK_OPERATOR)

    if page_count > 1 and not source_pages["complete"]:
        return _source_pages_stub(source_pages)

    # ── Mechanical Understanding ──────────────────────────────────────────────
    # What KIND of part is this, made how, and is it even a drawing? Every early
    # exit below is a mechanical-understanding verdict, so they are recorded here
    # and acted on after the stage closes.
    form_only = False
    multi_part_block = False
    invalid_part_selection = False
    pipeline_a_confidence = 0.0
    pipeline_a_skipped_vlm = False
    part_catalog: list[dict[str, Any]] = []
    plan = None
    worker = ""
    brief = None

    with rec.stage(StageId.MECHANICAL_UNDERSTANDING) as st:
        st.set_input(refs=[A_OCR_TEXT, A_SOURCE_PAGES], pages=page_count)
        form_only = form_without_drawing_geometry(ocr_text, source_path=str(image_path))
        if form_only:
            st.set_status(StageStatus.BLOCKED)
            st.set_next_action(NextAction.ASK_OPERATOR)
            st.set_understanding({"document_type": "order_form", "has_drawable_geometry": False})
            st.set_confidence(
                1.0, basis="form_without_drawing_geometry — deterministic order-form detector"
            )
            st.warn(
                "form_only_no_drawing", severity="error",
                en="This document is an order/quote form with no drawable geometry.",
                ja="この文書は図面ではなく注文・見積書式のため、形状を生成できません。",
            )
        else:
            plan = await plan_factory_extraction(
                ocr_text, page_count=page_count, source_name=source_name or image_path.name
            )
            worker = await resolve_worker_backend(plan)
            part_catalog = extract_part_catalog(ocr_text)

            if part_catalog and not selected_part_id:
                multi_part_block = True
            elif selected_part_id:
                scoped_text = select_part_text(ocr_text, selected_part_id)
                if not scoped_text:
                    invalid_part_selection = True
                else:
                    ocr_text = scoped_text
                    payload = {
                        **payload,
                        "chunks": [{"content": scoped_text}],
                        "metadata": {
                            **(payload.get("metadata") or {}),
                            "part_catalog": part_catalog,
                            "selected_part_id": selected_part_id,
                        },
                    }

            # Multi-part sheets: locate every ① part on its page from the markers and the
            # ink, and when one is selected, read ITS region — the crop becomes the page
            # for every lane (Pipeline A's faces, lines and holes, the extractor, CV, §6).
            if part_catalog and vision_images and part_crops_enabled() and not invalid_part_selection:
                page_index = 0
                if selected_part_id:
                    chosen = next((p for p in part_catalog if p.get("id") == selected_part_id), None)
                    page_index = max(0, min(len(vision_images) - 1, int((chosen or {}).get("page") or 1) - 1))
                upp = units_per_px_for(image_path)
                part_catalog, locate_notes = locate_catalog_on_page(
                    part_catalog, vision_images[page_index], payload.get("regions") or [],
                    units_per_px=upp, page=page_index + 1,
                )
                st.note(f"parts located: {', '.join(locate_notes[:6])}", ja="部品の位置を特定しました。")
                if selected_part_id:
                    chosen = next((p for p in part_catalog if p.get("id") == selected_part_id), None)
                    bbox = (chosen or {}).get("bbox")
                    cropped = crop_part(
                        vision_images[page_index], tuple(bbox), part_id=selected_part_id
                    ) if bbox else None
                    if cropped is not None:
                        crop_path, origin_px, crop_px = cropped
                        vision_images = [crop_path]
                        cv_page = crop_path
                        page_count = 1
                        payload = {
                            **payload,
                            "regions": shift_regions(
                                payload.get("regions") or [], origin_px, crop_px,
                                units_per_px=upp, page=page_index + 1,
                            ),
                        }
                        _stamp_cv_circles(payload, crop_path)
                        st.note(
                            f"selected part {selected_part_id} cropped to {crop_px[0]}x{crop_px[1]} px "
                            f"at {origin_px}; every lane reads the crop",
                            ja=f"選択部品 {selected_part_id} の領域を切り出しました。",
                        )
                    else:
                        st.note(
                            f"selected part {selected_part_id} has no located region; reading the whole page",
                            ja="選択部品の領域が特定できないため、ページ全体を読みます。",
                        )
                payload = {
                    **payload,
                    "metadata": {**(payload.get("metadata") or {}), "part_catalog": part_catalog},
                }

            if page_count > 1 and designer_enabled() and not multi_part_block:
                brief = await plan_manufacturing_brief(
                    ocr_text, page_count=page_count, source_name=source_name or image_path.name
                )

            st.set_understanding({
                "part_type": plan.part_family,
                "estimated_complexity": plan.complexity,
                "estimated_process": _process_for_family(plan.part_family),
                "worker_backend": worker,
                "max_vision_pages": plan.max_vision_pages,
                "plan_source": plan.source,
                "part_count": len(part_catalog),
                "selected_part_id": selected_part_id,
                "mental_3d_interpretation": (
                    getattr(brief, "summary_en", "") if brief is not None else ""
                ),
            })
            st.set_confidence(
                _PLAN_SOURCE_CONFIDENCE.get(plan.source, 0.5),
                basis=(
                    f"plan.source={plan.source} — documented lane prior "
                    f"(conductor={_PLAN_SOURCE_CONFIDENCE['conductor']}, "
                    f"heuristic={_PLAN_SOURCE_CONFIDENCE['heuristic']}); not a model-reported score"
                ),
            )
            st.set_output(part_family=plan.part_family, complexity=plan.complexity)
            if plan.source == "heuristic":
                st.assume(
                    "plan_from_heuristic",
                    en="The extraction plan came from keyword heuristics, not the conductor model.",
                    ja="抽出プランはコンダクターモデルではなくキーワード推定によるものです。",
                    basis="conductor unavailable or disabled",
                    impact="dimensional", reversible=True,
                )
            if plan.part_family == "unknown":
                st.uncertain(
                    "part_family_unknown",
                    en="The part family could not be determined from the drawing text.",
                    ja="図面テキストから部品種別を判定できませんでした。",
                )
            if multi_part_block:
                st.set_status(StageStatus.BLOCKED)
                st.set_next_action(NextAction.ASK_OPERATOR)
                st.warn(
                    "multi_part_drawing", severity="error",
                    en=f"{len(part_catalog)} labeled parts on one sheet — one must be selected.",
                    ja=f"1枚の図面に{len(part_catalog)}部品が含まれています。1部品を選択してください。",
                )
            if invalid_part_selection:
                st.set_status(StageStatus.FAIL)
                st.warn(
                    "part_selection_invalid", severity="error",
                    en="The selected part was not found in the drawing catalog.",
                    ja="選択した部品が図面カタログにありません。",
                )

    if form_only:
        stub = order_form_clarify_stub(payload, source_path=str(image_path))
        if isinstance(stub.get("metadata"), dict):
            stub["metadata"]["source_pages"] = source_pages
        return parse_sketch_ir(stub)

    assert plan is not None

    if multi_part_block:
        return parse_sketch_ir(
            {
                "units": "mm",
                "view": "unknown",
                "entities": [],
                "dimensions": [],
                "features": [],
                "ops": [],
                "parts": part_catalog,
                "clarify": [
                    {
                        "code": "multi_part_drawing",
                        "message_en": "Multiple labeled parts found — select one part or split the sheet.",
                        "message_ja": "複数部品を検出しました。1部品を選択するか図面を分割してください。",
                    }
                ],
                "metadata": {"ocr_text": ocr_text[:4000], "multi_part": True},
            }
        )
    if invalid_part_selection:
        return parse_sketch_ir(
            {
                "units": "mm",
                "view": "unknown",
                "entities": [],
                "parts": part_catalog,
                "selected_part_id": None,
                "clarify": [
                    {
                        "code": "part_selection_invalid",
                        "message_en": "Selected part was not found in the drawing catalog.",
                        "message_ja": "選択した部品が図面カタログにありません。",
                    }
                ],
                "metadata": {"ocr_text": ocr_text[:4000], "multi_part": True},
            }
        )

    async def _enrich_doc_lane(*, reason: str) -> None:
        """Run PixelRAG/Qwen doc fusion once Pipeline A has missed (or OCR is sparse)."""
        nonlocal payload, ocr_text, uocr_md, doc_lane, doc_markdown_meta
        if uocr_md:
            return
        print(f"[factory] doc_lane enrich reason={reason}", flush=True)
        md, lane = await hybrid_doc_markdown(ocr_path, vision_pages=vision_images)
        if not md:
            return
        uocr_md, doc_lane = md, lane
        payload = enrich_payload_with_doc_md(payload, uocr_md, doc_lane or "pixelrag")
        # Preserve CV stamp across enrich.
        payload = stamp_cv_circles(payload, image_path, vision_images=vision_images)
        doc_markdown_meta = {
            "lane": doc_lane or "pixelrag",
            "page_count": markdown_page_count(uocr_md),
            "doc_chars": len(uocr_md),
            "deferred_until": reason,
        }
        if isinstance(payload.get("metadata"), dict):
            doc_markdown_meta["unlimited_ocr"] = bool(payload["metadata"].get("unlimited_ocr"))
            doc_markdown_meta["pixelrag_doc"] = bool(payload["metadata"].get("pixelrag_doc"))
            payload["metadata"]["doc_markdown"] = doc_markdown_meta
            sp = dict(payload["metadata"].get("source_pages") or {})
            read_pages2, unread_pages2 = _document_read_pages(uocr_md, page_count)
            sp.update(
                {
                    "read_pages": read_pages2,
                    "unread_pages": unread_pages2,
                    "read_count": len(read_pages2),
                    "complete": len(unread_pages2) == 0,
                    "lane": doc_lane or "pixelrag",
                    "pixelrag_deferred": False,
                }
            )
            payload["metadata"]["source_pages"] = sp
        ocr_text = ocr_text_from_ingest(payload)
        print(
            f"[factory] doc_lane={doc_lane} pages={doc_markdown_meta.get('page_count')} "
            f"chars={doc_markdown_meta.get('doc_chars')} vision_pages={len(vision_images or [])}",
            flush=True,
        )

    # Sparse / noisy ingest OCR → enrich before first Pipeline A attempt.
    # Flange drawings often OCR φ as の and collapse PCD/t callouts; PixelRAG
    # recovers labels that ingest alone cannot — do not wait for a false-high
    # Pipeline A miss when the disk evidence set is already thin.
    from factory_kernel.merge import parse_ocr_dimensions as _parse_ocr_dims
    from factory_kernel.hole_pattern import parse_hole_pattern as _parse_hole_pat
    from engineering_parser.part_family import PartFamily, classify_part_family
    import re as _re

    ingest_dims = _parse_ocr_dims(ocr_text or "")
    ingest_dias = [d for d in ingest_dims if d.kind == "diameter"]
    ingest_family = classify_part_family(ocr_text or "")
    ingest_holes = _parse_hole_pat(ocr_text or "")
    disk_ocr_thin = (
        ingest_family == PartFamily.DISK
        and (
            len(ingest_dias) < 2
            or (
                ingest_holes.count < 2
                and bool(_re.search(r"[xX×].{0,6}[øØΦφの]\s*\d", ocr_text or ""))
            )
            or (
                ingest_holes.count >= 2
                and ingest_holes.pcd is None
                and not any(50.0 < d.value < 200.0 for d in ingest_dias[1:])
            )
        )
    )
    if len((ocr_text or "").strip()) < 40 or len(ingest_dims) < 2 or disk_ocr_thin:
        await _enrich_doc_lane(
            reason="sparse_disk_ocr" if disk_ocr_thin else "sparse_ingest_ocr"
        )

    pa: PipelineAResult | None = None
    if should_run_pipeline_a():
        pa = await run_pipeline_a(
            image_path,
            ocr_text=ocr_text,
            payload=payload,
            vision_images=vision_images,
            recorder=rec,
        )
        pipeline_a_confidence = pa.confidence
        ready = await _finalize_pipeline_a(
            pa,
            image_path,
            cv_page=cv_page,
            ocr_text=ocr_text,
            payload=payload,
            worker=worker,
            plan=plan,
            doc_lane=doc_lane,
            doc_markdown_meta=doc_markdown_meta,
            page_count=page_count,
            brief=brief,
            doc_markdown=uocr_md or "",
            part_catalog=part_catalog,
            selected_part_id=selected_part_id,
        )
        if ready is not None:
            pipeline_a_skipped_vlm = True
            return ready

        # Pipeline A missed — enrich OCR via PixelRAG, then one retry before VLM.
        await _enrich_doc_lane(reason="pipeline_a_miss")
        if uocr_md:
            pa = await run_pipeline_a(
                image_path,
                ocr_text=ocr_text,
                payload=payload,
                vision_images=vision_images,
                recorder=rec,
            )
            pipeline_a_confidence = pa.confidence
            ready = await _finalize_pipeline_a(
                pa,
                image_path,
                cv_page=cv_page,
                ocr_text=ocr_text,
                payload=payload,
                worker=worker,
                plan=plan,
                doc_lane=doc_lane,
                doc_markdown_meta=doc_markdown_meta,
                page_count=page_count,
                brief=brief,
                doc_markdown=uocr_md or "",
                part_catalog=part_catalog,
                selected_part_id=selected_part_id,
            )
            if ready is not None:
                pipeline_a_skipped_vlm = True
                return ready
    else:
        await _enrich_doc_lane(reason="pipeline_a_disabled")

    if brief is not None:
        pages = select_geometry_pages(vision_images, brief, max_pages=plan.max_vision_pages)
    else:
        pages = _vision_pages(vision_images, plan, ocr_text=ocr_text)
    vision_input: Path | list[Path] = pages if pages else image_path

    # §5.2 per-view crops (gated, FACTORY_VIEW_CROPS): the EXTRACTOR sees every page and
    # then every view at native resolution. Everything else — CV, the re-projection
    # mask, reverify, the part catalog — keeps reading `vision_input`, the pages alone.
    view_crops: list[Any] = []
    crop_notes: list[str] = []
    if pages and view_crops_enabled():
        job_dir = getattr(rec, "job_dir", None)
        crops_dir = (Path(job_dir) if job_dir else Path(pages[0]).parent) / "view-crops"
        view_crops, crop_notes = build_view_crops(pages, out_dir=crops_dir)
    extract_input: Path | list[Path] = (
        with_view_crops(pages, view_crops) if view_crops else vision_input
    )

    extract_backend = _extraction_backend(worker)

    # ── Feature Recognition (VLM / EUD lane) ──────────────────────────────────
    # Pipeline A did not clear its confidence gate, so topology comes from the
    # model here. OCR still owns every printed number (TRUST law) — the trace
    # records the model's proposals as such.
    # Model residency (not on Pipeline A hits):
    #   Qwen9B / Gemma12B → COLD OK, auto-warm on demand
    #   Gemma26          → WARM REQUIRED, probe only (never cold-start from Factory)
    if extract_backend in ("qwen9b", "qwen35", "qwen3.5", "qwen-9b"):
        warmed = await ensure_qwen9b_warm(reason="feature_recognition")
        if not warmed:
            print(
                "[factory] qwen still cold after auto-warm — VLM may fail-soft",
                flush=True,
            )
    elif extract_backend in ("gemma12b", "12b", "vision12b"):
        warmed = await ensure_gemma12b_warm(reason="feature_recognition")
        if not warmed:
            print(
                "[factory] gemma12b still cold after auto-warm — VLM may fail-soft",
                flush=True,
            )
    elif extract_backend in ("gemma", "gemma26b", "production", "26b"):
        if not await ensure_gemma_warm(reason="feature_recognition"):
            print(
                "[factory] gemma cold/unreachable — bring up genius (warm_required); "
                "Pipeline A / OCR path remains fail-soft",
                flush=True,
            )

    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        lane = "eud" if factory_eud_enabled() else "one_shot_vlm"
        st.set_input(
            refs=[A_SOURCE_DOC, A_OCR_TEXT],
            lane=lane,
            backend=extract_backend,
            vision_pages=len(pages) if pages else 1,
            view_crops=len(view_crops),
        )
        if view_crops or crop_notes:
            st.note(
                f"view crops: {len(view_crops)} ({', '.join(crop_notes[:8])})",
                ja=f"ビュー切り出し: {len(view_crops)}件",
                kind="derivation",
            )
        # Declared for both lanes: the §3.6 retry re-runs whichever lane extracted,
        # and the EUD retry needs the same reference context the first attempt had.
        gbrain_ctx = ""
        if factory_eud_enabled():
            # Understand-first EUD front-end (gated). Returns the same ValidationResult
            # as extract_sketch_ir; OCR remains authoritative for printed numbers.
            # Factory RAG (gated): retrieve similar PAST jobs and pass them as
            # gbrain_context — REFERENCE ONLY (never measurements for this drawing).
            if factory_rag_enabled():
                try:
                    gbrain_ctx = build_gbrain_context(
                        (ocr_text or source_name or image_path.name),
                        tenant_id=tenant_id, product=product,
                    )
                except Exception:  # noqa: BLE001 — RAG is advisory; never block the pipeline
                    gbrain_ctx = ""
            if gbrain_ctx:
                st.assume(
                    "gbrain_reference_context",
                    en="Similar past jobs were supplied as reference context (never as measurements).",
                    ja="類似の過去案件を参考情報として提示しました（寸法としては使用しません）。",
                    basis="factory_rag", impact="cosmetic", reversible=True,
                )
            vision_result = await extract_sketch_ir_via_eud(
                extract_input, ocr_markdown=ocr_text, gbrain_context=gbrain_ctx,
                backend=extract_backend,
            )
        else:
            vision_result = await extract_sketch_ir(extract_input, backend=extract_backend)
        # H200 factory-vlm path must never silently fall back to Genius/Gemma.
        from factory_vlm_spark import no_genius_fallback

        # §3.6 — one policy, both lanes. The retry used to be spelled inline with a
        # `not factory_eud_enabled()` clause, which made the PREFERRED lane the one
        # without a fallback. Decide first (pure), probe warmth second, and retry on
        # whichever lane extracted, so the two lanes cannot drift apart again.
        fb = vlm_fallback_decision(
            backend=extract_backend,
            vision_ok=vision_result.ok,
            genius_disabled=no_genius_fallback(),
        )
        if fb.message_en:
            st.note(fb.message_en, ja=fb.message_ja, kind=fb.kind)
        if fb.retry:
            if not await ensure_gemma_warm(reason="gemma_fallback"):
                st.note(
                    f"Backend '{extract_backend}' failed; Gemma fallback skipped (cold/unreachable).",
                    ja=f"バックエンド「{extract_backend}」失敗。Gemmaはコールドのためフォールバックしません。",
                    kind="policy",
                )
            else:
                if factory_eud_enabled():
                    gemma_retry = await extract_sketch_ir_via_eud(
                        extract_input, ocr_markdown=ocr_text, gbrain_context=gbrain_ctx,
                        backend="gemma",
                    )
                else:
                    gemma_retry = await extract_sketch_ir(extract_input, backend="gemma")
                if gemma_retry.ok or gemma_retry.ir is not None:
                    vision_result = gemma_retry
                    extract_backend = "gemma"

        # Bound the enumeration to the sheet BEFORE anything downstream reads it — the
        # 152-hole runaway (STL-RESCORE-2026-09-04) reached merge, CV and verify intact,
        # and verify's answer to it was NO-CAD for a plate that had been read correctly.
        vision_result = expand_pattern_result(vision_result, stage=st)
        vision_result = cap_vision_result(vision_result, ocr_text=ocr_text, stage=st)

        # §6 best-of-N: more proposals from the SAME lane, the silhouette picks. Only the
        # one-shot lane samples (EUD is a four-pass read whose passes are its sampling).
        n_proposals = best_of_n_count()
        if n_proposals > 1 and not factory_eud_enabled() and vision_result.ir is not None:
            _backend_for_samples = extract_backend

            async def _sample(seed_offset: int) -> ValidationResult:
                return await extract_sketch_ir(
                    extract_input, backend=_backend_for_samples, seed_offset=seed_offset
                )

            vision_result = await sample_best_of_n(
                vision_result, _sample, n=n_proposals, cv_page=cv_page, ocr_text=ocr_text, stage=st,
            )

        st.set_model(backend=extract_backend, prompt_version=lane)
        vres_ir = vision_result.ir.model_dump() if vision_result.ir is not None else {}
        detected = [
            {
                "type": str(f.get("feature_type") or f.get("kind") or "feature"),
                "id": f.get("id"),
                "confidence": f.get("confidence"),
                "source": f.get("source") or "vlm",
                "status": f.get("status") or "proposed",
            }
            for f in (vres_ir.get("features") or [])
            if isinstance(f, dict)
        ]
        st.set_understanding({
            "lane": lane,
            "backend": extract_backend,
            "detected": detected,
            "entities": [
                str(e.get("kind") or "") for e in (vres_ir.get("entities") or []) if isinstance(e, dict)
            ],
            "relationships": len(vres_ir.get("relationships") or []),
            "model_clarify": [
                c.get("code") for c in (vres_ir.get("clarify") or []) if isinstance(c, dict)
            ],
        })
        # A feature with NO confidence is not a confident feature. Both filters here
        # required `isinstance(..., (int, float))`, so an omitted score fell out of the
        # low-confidence list AND out of the stage minimum — the least-known features
        # were the ones the trace said nothing about. Unknown is reviewed like any other
        # reading we cannot stand behind.
        scored = [d for d in detected if isinstance(d.get("confidence"), (int, float))]
        unscored = [d for d in detected if not isinstance(d.get("confidence"), (int, float))]
        low_conf = [d for d in scored if d["confidence"] < 0.6]
        if unscored:
            stage_conf: float | None = 0.0
            basis = (
                f"{len(unscored)} of {len(detected)} feature(s) reported no confidence — "
                "unknown floors the stage"
            )
        elif scored:
            stage_conf = min(d["confidence"] for d in scored)
            basis = "min per-feature confidence self-reported by the vision model (low-trust basis)"
        else:
            stage_conf = None
            basis = "no features detected"
        st.set_confidence(stage_conf, basis=basis)
        st.set_output(features=len(detected), ok=vision_result.ok)
        for d in low_conf:
            st.uncertain(
                f"low_confidence_{d['type']}",
                en=f"{d['type']} detected at {d['confidence']:.2f} confidence — carried as proposed.",
                ja=f"{d['type']} を確信度 {d['confidence']:.2f} で検出しました（proposed として保持）。",
                affected=[f"feature:{d.get('id')}"],
            )
        for d in unscored:
            st.uncertain(
                f"unknown_confidence_{d['type']}",
                en=f"{d['type']} detected with NO confidence reported — carried as proposed, needs review.",
                ja=f"{d['type']} は確信度の報告がないまま検出されました（proposed として保持、要確認）。",
                affected=[f"feature:{d.get('id')}"],
            )
        if not vision_result.ok:
            st.set_status(StageStatus.DEGRADED if vision_result.ir is not None else StageStatus.FAIL)
            for err in (vision_result.errors or [])[:8]:
                st.warn(str(err), severity="error", en=str(err))
        elif vision_result.ir is not None:
            st.set_ir(vres_ir)

    if not vision_result.ok:
        # The VLM did not deliver. Before assembling something out of a degraded read,
        # take Pipeline A's if it was GROUNDED — see `_pipeline_a_grounded`. This cannot
        # fire while vision is working, and it never invents: it only declines to replace
        # a positioned reading with a guess.
        grounded_ir = _pipeline_a_grounded(pa)
        if grounded_ir is not None:
            print(
                "[factory] VLM degraded — keeping Pipeline A's grounded read "
                f"(confidence {pa.confidence:.2f})",
                flush=True,
            )
            report = verify_with_reprojection(
                grounded_ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=True
            )
            return finalize_verified(
                grounded_ir,
                report,
                ocr_text=ocr_text,
                vision_degraded=True,
                extra_meta={"pipeline_a_preferred_over_degraded_vlm": True},
            )
        if vision_result.ir is not None:
            merged = merge_sketch_ir(vision_result.ir.model_dump(), payload)
            # A degraded VLM still needs the OCR/CV topology repair the main branch
            # gets — previously this early-return skipped Dimension Assignment and left
            # origin holes. Both branches now run the SAME head, so that divergence
            # cannot come back by editing only one of them.
            merged, cv_meta, _cv_boost, bolt_ocr = apply_cv_and_bolt_repair(
                merged,
                payload=payload,
                ocr_text=ocr_text,
                image_path=image_path,
                vision_images=vision_images,
                part_family_hint=str(plan.part_family or "unknown"),
            )

            # Differs from the main branch deliberately: complexity is stamped from the
            # bolt-preferred OCR here and from the plain OCR there.
            merged = stamp_drawing_complexity(merged, bolt_ocr or ocr_text)

            merged = _stamp_part_scope(merged, part_catalog, selected_part_id)
            parsed = parse_sketch_ir(merged)
            if parsed.ir is not None:
                degraded = bool(
                    isinstance(merged.get("metadata"), dict)
                    and merged["metadata"].get("vision_degraded")
                ) or any(e.startswith("vision_") for e in (vision_result.errors or []))
                report = verify_with_reprojection(
                    parsed.ir,
                    cv_page=cv_page,
                    ocr_text=ocr_text,
                    vision_degraded=degraded,
                )
                return finalize_verified(
                    parsed.ir,
                    report,
                    ocr_text=ocr_text,
                    vision_degraded=degraded,
                    extra_meta=cv_provenance(cv_meta),
                )
            return parsed
        ocr_ir = fallback_ir_from_ocr(payload)
        if ocr_ir is not None:
            ocr_ir = _stamp_part_scope(ocr_ir, part_catalog, selected_part_id)
            parsed = parse_sketch_ir(ocr_ir)
            if parsed.ir is not None:
                report = verify_with_reprojection(
                    parsed.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=True
                )
                # NOTE: verify is told the vision was degraded, but the marker was never
                # stamped on the IR here the way the merged branch stamps it. Preserved
                # as-is rather than quietly changed — see finalize_verified.
                return finalize_verified(parsed.ir, report, ocr_text=ocr_text)
            return parsed
        stub = fallback_clarify_stub(payload, vision_result.errors)
        if stub is not None:
            return parse_sketch_ir(stub)
        errors = list(vision_result.errors)
        # Ingest is fail-soft — only surface when we have zero OCR text to recover from.
        if ingest_error and not ocr_text.strip():
            errors.insert(0, f"ingest_failed: {ingest_error}")
        return ValidationResult(ok=False, errors=errors)

    assert vision_result.ir is not None

    # ── Dimension Assignment (OCR owns numbers) + live OpenCV topology ────────
    with rec.stage(StageId.DIMENSION_ASSIGNMENT) as st:
        vlm_dims = len(vision_result.ir.dimensions or [])
        ir_merged = merge_sketch_ir(vision_result.ir.model_dump(), payload)
        fusion = "designer_brief" if brief is not None else "hole_normalize"
        if brief is not None:
            ir_merged = apply_designer_fusion(ir_merged, brief, ocr_text)
        else:
            ir_merged, hole_notes = normalize_holes_in_plate(ir_merged)
            if hole_notes:
                clarify = list(ir_merged.get("clarify") or [])
                clarify.extend(hole_notes)
                ir_merged["clarify"] = clarify
                for note in hole_notes:
                    if isinstance(note, dict):
                        st.assume(
                            str(note.get("code") or "hole_position"),
                            en=str(note.get("message_en") or ""),
                            ja=str(note.get("message_ja") or ""),
                            basis="hole_normalize — midline redistribution",
                            impact="dimensional", reversible=True,
                        )
        # CV was Pipeline-A-only; VLM fallback (most hard drawings) dropped it. This is
        # the same head the degraded branch runs — see apply_cv_and_bolt_repair.
        ir_merged, cv_meta, cv_boost, bolt_ocr = apply_cv_and_bolt_repair(
            ir_merged,
            payload=payload,
            ocr_text=ocr_text,
            image_path=image_path,
            vision_images=vision_images,
            part_family_hint=str(plan.part_family or "unknown"),
        )

        # Differs from the degraded branch deliberately: complexity is stamped from the
        # plain OCR here and from the bolt-preferred OCR there.
        ir_pre = stamp_drawing_complexity(ir_merged, ocr_text)
        ir_pre = _stamp_part_scope(ir_pre, part_catalog, selected_part_id)
        pre_parsed = parse_sketch_ir(ir_pre)
        if pre_parsed.ir is not None:
            vision_result = pre_parsed

        merged_dims = [d for d in (ir_pre.get("dimensions") or []) if isinstance(d, dict)]
        ocr_bound = [d for d in merged_dims if str(d.get("id") or "").startswith("ocr_")]
        st.set_input(refs=[A_OCR_PAYLOAD], vlm_dimensions=vlm_dims)
        st.set_understanding({
            "fusion": fusion,
            "bindings": [
                {
                    "id": d.get("id"),
                    "type": d.get("dim_type") or d.get("kind"),
                    "value": d.get("value"),
                    "source": "ocr" if str(d.get("id") or "").startswith("ocr_") else "vlm",
                }
                for d in merged_dims
            ],
            "ocr_bound": len(ocr_bound),
            "vlm_retained": len(merged_dims) - len(ocr_bound),
            "cv": {
                "applied": bool(cv_meta.get("cv_applied")),
                "role": cv_meta.get("cv_role"),
                "holes": cv_meta.get("cv_hole_count"),
                "boost": cv_boost,
            },
        })
        st.set_confidence(
            (len(ocr_bound) / len(merged_dims)) if merged_dims else 0.0,
            basis="share of dimensions bound to an OCR span (OCR owns numbers)",
        )
        st.set_ir(ir_pre)
        st.set_output(
            dimensions=len(merged_dims),
            cv_applied=bool(cv_meta.get("cv_applied")),
            cv_holes=cv_meta.get("cv_hole_count"),
        )
        if cv_meta.get("cv_applied"):
            st.note(
                f"OpenCV topology applied on VLM path ({cv_meta.get('cv_role')}).",
                ja=f"VLM経路でOpenCV位相を適用（{cv_meta.get('cv_role')}）。",
            )
        if merged_dims and not ocr_bound:
            st.set_status(StageStatus.DEGRADED)
            st.warn(
                "no_ocr_bound_dimensions", severity="warn",
                en="No dimension could be bound to an OCR span — every number is a model reading.",
                ja="OCRに紐づく寸法がありません。すべての数値がモデル読み取りです。",
            )

    clarify_codes = [c.code for c in vision_result.ir.clarify] if vision_result.ir else []
    # A blocking code used to end the run here — verified, then returned WITHOUT ever
    # reaching the emit path, so no SCAD, no STEP, no preview. Under the always-emit
    # directive it stops the run only when there is no geometry to build at all
    # (`blocks_geometry`); everything else carries on and keeps its codes as the
    # operator's worklist.
    emit_anyway = always_emit() and not blocks_geometry(clarify_codes)
    emitting_under_review = False
    if is_blocking(clarify_codes):
        if vision_result.ir is None:
            if not emit_anyway:
                return vision_result
        else:
            report = verify_with_reprojection(vision_result.ir, cv_page=cv_page, ocr_text=ocr_text)
            # apply_clarify=False: the IR already carries the blocking codes that routed
            # it here, and re-deriving them from verify would duplicate them.
            verified = finalize_verified(
                vision_result.ir, report, ocr_text=ocr_text, apply_clarify=False
            )
            if not emit_anyway:
                return verified
            # Emitting under review. The verify report is not a by-product of the old
            # early return — its findings ARE what the operator has to settle, so the
            # run keeps the verified IR and carries on to emit. Falling through without
            # this dropped `verify_ok` and every verify issue from the model, which the
            # §10 characterization goldens caught.
            emitting_under_review = True
            if verified.ir is not None:
                vision_result = verified

    model_clarify = [c.model_dump() for c in (vision_result.ir.clarify or [])] if vision_result.ir else []
    soft_notes = [c for c in model_clarify if is_soft(str(c.get("code") or ""))]

    ir_dict = attach_document_context(
        vision_result.ir.model_dump(), payload, source_path=str(image_path)
    )
    ir_dict = _stamp_part_scope(ir_dict, part_catalog, selected_part_id)
    # A clean run clears the list; a run emitting UNDER REVIEW must not — those codes
    # are the reason a human is being asked to look, and dropping them here would ship
    # a flawed model that reports nothing wrong with it.
    ir_dict["clarify"] = model_clarify if emitting_under_review else []
    ir_dict.setdefault("metadata", {})
    ir_dict = _stamp_part_scope(ir_dict, part_catalog, selected_part_id)
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["fugu"] = {
            "plan": {
                "worker": worker,
                "complexity": plan.complexity,
                "part_family": plan.part_family,
                "max_vision_pages": plan.max_vision_pages,
                "source": plan.source,
            },
            "doc_lane": doc_lane or payload.get("metadata", {}).get("doc_markdown_lane"),
            "pipeline_mode": "pipeline_a" if should_run_pipeline_a() else "fugu_legacy",
            "pipeline_a_confidence": pipeline_a_confidence,
            "pipeline_a_skipped_vlm": pipeline_a_skipped_vlm,
        }
        if doc_markdown_meta:
            ir_dict["metadata"]["doc_markdown"] = doc_markdown_meta
        if brief is not None:
            ir_dict["metadata"]["designer_brief"] = brief.to_metadata()
            ir_dict["metadata"]["designer_hero_page"] = brief.primary_geometry_page

    parsed = parse_sketch_ir(ir_dict)
    if not parsed.ok or parsed.ir is None:
        return _merge_notes_result(parsed, soft_notes)

    ir_dict = parsed.ir.model_dump()

    # ── Mechanical Review (verify · targeted repair) ──────────────────────────
    with rec.stage(StageId.MECHANICAL_REVIEW) as st:
        report = verify_with_reprojection(
            parsed.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=False
        )
        first_score = report.score
        repairs: list[str] = []

        if not report.ok and report.part_family == "shaft":
            accepted = try_verified_repair(
                build_shaft_ir_from_ocr(ocr_text, units=ir_dict.get("units") or "mm"),
                current_report=report,
                ocr_text=ocr_text,
                payload=payload,
                cv_page=cv_page,
            )
            if accepted:
                parsed, report, _ = accepted
                ir_dict = parsed.ir.model_dump()
                repairs.append("shaft_rebuild_from_ocr")

        # Flat plate on a bend/L-bracket drawing → try L-profile repair before clarify.
        if not report.ok and any(i.code == "bend_geometry" for i in report.issues):
            from factory_kernel.cad_j_repair import repair_ir_from_verify

            # merge=False: the L-profile repair already returns a complete IR built
            # from the merged one, so re-merging it against the payload would undo it.
            accepted = try_verified_repair(
                repair_ir_from_verify(ir_dict, ocr_text),
                current_report=report,
                ocr_text=ocr_text,
                payload=payload,
                merge=False,
                cv_page=cv_page,
            )
            if accepted:
                parsed, report, _ = accepted
                ir_dict = parsed.ir.model_dump()
                repairs.append("l_profile_repair")

        st.set_input(refs=["sketch_ir", A_OCR_TEXT])
        st.set_understanding({
            "verify_ok": report.ok,
            "verify_score": report.score,
            "part_family": report.part_family,
            "issues": [i.code for i in report.issues],
            "repairs_applied": repairs,
            "score_before_repair": first_score,
        })
        st.set_confidence(
            report.score, basis="verify_report.score — deterministic geometry/OCR parity gate"
        )
        st.set_output(verify_ok=report.ok, repairs=len(repairs))
        for name in repairs:
            st.note(
                f"Applied {name}; verify score {first_score:.2f} → {report.score:.2f}.",
                ja=f"{name} を適用し、検証スコアが {first_score:.2f} → {report.score:.2f} になりました。",
            )
        if repairs:
            st.set_ir(ir_dict)
        for issue in report.issues:
            st.warn(issue.code, severity=issue.severity, en=issue.message_en, ja=issue.message_ja)
        if not report.ok:
            st.set_status(StageStatus.DEGRADED)
            st.set_next_action(NextAction.ASK_OPERATOR)

    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["verify_report"] = report.to_dict()
        ir_dict["metadata"]["ocr_text"] = ocr_text[:4000]

    if not report.ok:
        ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
        ir_dict = _merge_soft_notes(ir_dict, soft_notes)
        ir_dict = _stamp_cad_j(ir_dict, ocr_text=ocr_text, plan=plan, skipped_vlm=pipeline_a_skipped_vlm)
        return parse_sketch_ir(ir_dict)

    if ingest_error and isinstance(ir_dict.get("metadata"), dict):
        ir_dict["metadata"]["ingest_degraded"] = ingest_error

    ir_dict = await _run_reverify_pass(
        vision_input,
        ir_dict,
        ocr_text=ocr_text,
        page_count=page_count,
        complexity=plan.complexity,
        brief=brief,
        doc_markdown=uocr_md,
        image_path=image_path,
    )
    ir_dict = _merge_soft_notes(ir_dict, soft_notes)
    ir_dict = _stamp_cad_j(ir_dict, ocr_text=ocr_text, plan=plan, skipped_vlm=pipeline_a_skipped_vlm)
    return parse_sketch_ir(ir_dict)


def apply_cv_and_bolt_repair(
    ir: dict[str, Any],
    *,
    payload: dict[str, Any],
    ocr_text: str,
    image_path: Path,
    vision_images: list[Path] | None,
    part_family_hint: str,
) -> tuple[dict[str, Any], dict[str, Any], float, str]:
    """The CV + bolt-repair head: choose the bolt OCR, resolve the family, run live CV,
    salvage the P.C.D bolts, and carry the provenance onto the IR.

    CADIMPROVEMENTPLAN §10. These sixty lines were written twice — once in the
    degraded-VLM branch and once in the main branch — and the file's own comment says
    what that cost the first time they fell out of step:

        "Degraded VLM still needs OCR/CV topology repair — previously this
         early-return skipped Dimension Assignment and left origin holes."

    The two copies were byte-identical here, which is exactly why this is worth doing
    now rather than after they diverge again: the next edit only has to land in one of
    them to reintroduce that bug, and nothing about the call sites would show it.

    Returns ``(ir, cv_meta, cv_boost, bolt_ocr)``. ``bolt_ocr`` comes back because the
    callers keep using it afterwards — the degraded branch stamps drawing complexity
    with it while the main branch stamps with the plain OCR, and that difference stays
    at the call sites where it is visible rather than being hidden behind a flag.
    """
    from engineering_parser.cv_live import repair_disk_bolts_from_ocr
    from factory_kernel.hole_pattern import parse_hole_pattern as _php

    # Prefer whichever OCR text actually carries the bolt callouts: PixelRAG markdown
    # can strip 2x3-no-6 style patterns that the ingest chunk text still holds.
    bolt_ocr = ocr_text or ""
    meta_ocr = ""
    if isinstance(ir.get("metadata"), dict):
        meta_ocr = str(ir["metadata"].get("ocr_text") or "")
    parts = [p for p in (bolt_ocr, meta_ocr) if str(p).strip()]
    if parts:
        best = max(parts, key=lambda t: (_php(t).count or 0, len(t)))
        bolt_ocr = "\n".join(dict.fromkeys([best, *parts]))

    family = str(part_family_hint or "unknown")
    if family in ("unknown", "") and _php(bolt_ocr).count >= 2:
        family = "disk"

    cv_page = None
    if vision_images:
        cv_page = next(
            (
                p
                for p in vision_images
                if p is not None and Path(p).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            ),
            None,
        )

    ir, cv_meta, cv_boost = apply_cv_to_pipeline_ir(
        ir,
        image_path=cv_page or image_path,
        ocr_text=bolt_ocr,
        part_family=family,
    )

    # Belt and suspenders: OCR P.C.D bolts must land even when Hough only recovered a
    # partial circle set.
    repaired, bolt_meta = repair_disk_bolts_from_ocr(ir, bolt_ocr, part_family=family)
    if bolt_meta.get("ocr_bolt_repair") and isinstance(repaired, dict):
        ir = repaired
        cv_meta = {**(cv_meta or {}), **bolt_meta, "cv_applied": True, "cv_role": "ocr_pcd_bolts"}
        cv_boost = max(float(cv_boost or 0), 0.07)

    # Carry the payload's CV honesty stamp into IR metadata without overwriting.
    md = dict(ir.get("metadata") or {}) if isinstance(ir.get("metadata"), dict) else {}
    pmeta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    for key in ("cv_circle_count", "cv_circles", "cv_detect", "cv_outline_circular", "cv_outline_found"):
        if key in pmeta and key not in md:
            md[key] = pmeta[key]
    md.update(cv_provenance(cv_meta))
    ir["metadata"] = md
    return ir, cv_meta, cv_boost, bolt_ocr


def finalize_verified(
    ir: Any,
    report: Any,
    *,
    ocr_text: str,
    vision_degraded: bool = False,
    extra_meta: dict[str, Any] | None = None,
    apply_clarify: bool = True,
) -> ValidationResult:
    """Stamp a verify report onto an IR, raise clarify from its errors, and re-parse.

    CADIMPROVEMENTPLAN §10. This tail was written out four times — the degraded-VLM
    branch, the OCR-fallback branch, the blocking-clarify branch and the main branch —
    and the copies had already drifted. The comment above the degraded branch records
    the cost of that in the codebase's own words: *"previously this early-return skipped
    Dimension Assignment and left origin holes."* A branch that re-implements the
    sequence is a branch that can be one step short of it, and nothing about it looks
    wrong at the call site.

    The variations are arguments, so a reader can see the whole matrix in one place:

    * ``vision_degraded`` — stamp the degraded marker (the merged degraded branch does,
      the OCR fallback passes it to verify but historically did not stamp it).
    * ``extra_meta``      — CV / bolt-repair provenance, merged branch only.
    * ``apply_clarify``   — the blocking-clarify branch deliberately does NOT raise
      clarify from verify: the IR already carries the blocking codes that sent it here,
      and re-deriving them would double them up. Kept as a flag rather than "fixed",
      because it is a real difference and not drift.
    """
    ir_dict = ir.model_dump()
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["verify_report"] = report.to_dict()
        ir_dict["metadata"]["ocr_text"] = ocr_text[:4000]
        if vision_degraded:
            ir_dict["metadata"]["vision_degraded"] = True
        if extra_meta:
            ir_dict["metadata"].update(extra_meta)
    if apply_clarify and not report.ok:
        ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
    return parse_sketch_ir(ir_dict)


def cv_provenance(meta: dict[str, Any] | None) -> dict[str, Any]:
    """The CV / OCR-bolt keys worth carrying onto an IR's metadata."""
    return {
        k: v
        for k, v in (meta or {}).items()
        if str(k).startswith("cv_") or str(k).startswith("ocr_bolt")
    }


def try_verified_repair(
    candidate_ir: dict[str, Any] | None,
    *,
    current_report: Any,
    ocr_text: str,
    payload: dict[str, Any],
    merge: bool = True,
    cv_page: Path | None = None,
) -> tuple[Any, Any, bool] | None:
    """Parse + verify a repair candidate; return it only if it verifies BETTER.

    The shaft rebuild and the L-profile repair are the same four steps — build, merge,
    parse, verify — with the same acceptance rule, written twice. The rule is the part
    worth having in one place: a repair is accepted only when it *verifies* better, so a
    repair can never lower the score it was invoked to raise.

    Returns ``(parsed, report, True)`` on acceptance, otherwise ``None`` — the caller
    keeps what it had.
    """
    if not candidate_ir:
        return None
    merged = merge_sketch_ir(candidate_ir, payload) if merge else candidate_ir
    parsed = parse_sketch_ir(merged)
    if not (parsed.ok and parsed.ir):
        return None
    report = verify_with_reprojection(parsed.ir, cv_page=cv_page, ocr_text=ocr_text)
    if report.ok or report.score > current_report.score:
        return parsed, report, True
    return None


def _merge_notes_result(result: ValidationResult, notes: list[dict[str, Any]]) -> ValidationResult:
    if not notes or result.ir is None:
        return result
    merged = _merge_soft_notes(result.ir.model_dump(), notes)
    return parse_sketch_ir(merged)
