"""FACTORY sketch pipeline — Pipeline A first, VLM fallback.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import asyncio
import math
import os
import re
import statistics
from contextvars import ContextVar
from pathlib import Path
from typing import Any, NamedTuple

from factory_kernel.clarify_policy import always_emit, blocks_geometry, is_blocking, is_soft
from factory_kernel.document_context import doc_text_looped, score_page_for_drawing
from factory_kernel.page_report import build_page_report
from page_triage import (
    drawing_map,
    family_map,
    parts_drawn_map,
    screen_pages,
    triage_pages_verdicts,
)
from factory_kernel.feature_cap import cap_features
from factory_kernel.hole_normalize import normalize_holes_in_plate
from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.merge import merge_sketch_ir, stamp_ocr_text
from factory_kernel.arc_relief import apply_arc_relief
from factory_kernel.stock_gauge import snap_proposed_gauge, thickness_provenance
from factory_kernel.degenerate_arc import degenerate_arc_path
from factory_kernel.dimension_chain import cross_check, find_chains
from factory_kernel.multi_body import split_disjoint_bodies
from factory_kernel.page_catalog import (
    build_page_catalog,
    choose_page,
    combine_page_irs,
    page_from_part_id,
    page_part_id,
    pages_are_one_part,
    part_index_from_id,
    parts_from_pages,
)
from factory_kernel.part_catalog import extract_part_catalog, select_part_text
from factory_kernel.stage_graph import (
    A_DOC_MARKDOWN,
    A_OCR_PAYLOAD,
    A_OCR_TEXT,
    A_SOURCE_DOC,
    A_SOURCE_PAGES,
)
from factory_kernel.trace import NextAction, StageId, StageStatus
from factory_kernel.trace_report import is_infrastructure_code
from reading_plane import services_down, wait_for_reading_plane
from factory_kernel.trace_store import NullRecorder, TraceRecorder
from factory_kernel.verify import build_shaft_ir_from_ocr, verify_sketch_ir
from extraction_record import recording

from extract_sketch import (
    _dangling_hole_ids,
    _normalize_vision_ir,
    extract_sketch_ir,
    vision_backend,
)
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
    stamp_drawing_complexity,
    direct_ocr_text,
)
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
    except Exception as exc:  # noqa: BLE001 — detector is advisory; never block the pipeline
        # Advisory, but never mute. `circles.py` states the rule itself: "Graceful
        # degradation that says nothing is indistinguishable from a drawing with no holes
        # in it." A crash here and a plate with no holes both used to leave
        # cv_circle_count unset, and the pipeline cannot tell those apart afterwards.
        print(f"[factory] cv circles failed: {type(exc).__name__}: {exc}", flush=True)
        return
    if not res.available:
        from engineering_parser import cv_backend_status

        st = cv_backend_status()
        # available=True here means OpenCV loaded and the IMAGE is what failed.
        print(
            f"[factory] cv circles unavailable: opencv_available={st.available} "
            f"detail={st.detail} image={image_path.name}",
            flush=True,
        )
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
        results.append(cap_vision_result(expand_pattern_result(extra, ocr_text=ocr_text), ocr_text=ocr_text))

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


def expand_pattern_result(
    result: ValidationResult, *, stage: Any = None, ocr_text: str | None = None
) -> ValidationResult:
    """§4.2 — a ``bolt_circle`` / ``hole_array`` the model stated as ONE feature becomes
    its holes, deterministically, from the numbers it read (``hole_pattern
    .expand_pattern_features``). Runs BEFORE the cap so the cap counts the placed holes
    against the sheet's callouts like any others. Never raises; a no-op returns the same
    result object."""
    if result.ir is None:
        return result
    try:
        from factory_kernel.hole_pattern import expand_pattern_features

        expanded, notes = expand_pattern_features(result.ir.model_dump(), ocr_text=ocr_text)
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


def recap_after_extent(ir: dict, *, ocr_text: str) -> dict:
    """Re-run the deterministic cap now that the OUTLINE is the part's real size.

    `cap_vision_result` runs on the vision lane's own IR, which is the only place a
    runaway enumeration can be bounded early. But two of the cap's rules -- "the hole is
    inside the outline" and "the hole fits in the part" -- are questions ABOUT THE
    OUTLINE, and at that moment the outline is still the model's proposal.

    MEASURED 2026-09-11 through the product API on RK01-00-002: the model proposed a
    a plate with a Ø38 hole. Judged against 125 x 80 the hole fits, so the cap
    kept it; the merge then read the sheet's printed "Overall Width: 38 mm" and corrected
    the plate to 38 x 80, at which point the hole is exactly as wide as the part -- and
    nothing asked again. The job shipped `holes_off_plate` for a hole that had already
    been checked, against a part that no longer existed.

    Cheap (pure geometry, no model call), never raises, and returns the input unchanged
    when nothing applied.
    """
    try:
        capped, report = cap_features(ir, ocr_text=ocr_text)
    except Exception as exc:  # noqa: BLE001 — the cap is a guard, not a gate
        print(f"[factory] post-merge feature cap skipped: {exc}", flush=True)
        return ir
    if not report.applied:
        return ir
    print(
        "[factory] post-merge feature cap: holes %d -> %d (impossible=%d outside=%d)"
        % (report.holes_before, report.holes_after,
           report.dropped_impossible, report.dropped_outside),
        flush=True,
    )
    return capped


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


def _service_unavailable_stub(
    source_pages: dict[str, Any], services: list[str], waited_s: float
) -> ValidationResult:
    """Nothing was read because nobody was there to read it. Says so, builds nothing."""
    names = ", ".join(services) or "reading services"
    return parse_sketch_ir(
        {
            "units": "mm",
            "view": "unknown",
            "entities": [],
            "features": [],
            "ops": [],
            "clarify": [
                {
                    "code": "service_unavailable",
                    "message_en": (
                        f"The reading services did not answer ({names}) for {waited_s:.0f} s, "
                        "so nothing on the drawing could be read. This is a service outage, "
                        "not a reading of the drawing: retry once they are back."
                    ),
                    "message_ja": (
                        f"読み取りサービス（{names}）が {waited_s:.0f} 秒間応答せず、"
                        "図面を読み取れませんでした。図面の問題ではなくサービス停止です。"
                        "復旧後に再実行してください。"
                    ),
                }
            ],
            "metadata": {
                "source_pages": source_pages,
                "service_unavailable": {"services": list(services), "waited_s": round(waited_s)},
                "retryable": True,
            },
        }
    )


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


def _bbox_area(bbox: Any) -> float:
    """Area of a located part's bbox, or 0.0 — an unlocated part cannot be the largest."""
    try:
        x0, y0, x1, y1 = (float(v) for v in bbox)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _stamp_part_scope(
    ir_dict: dict[str, Any],
    part_catalog: list[dict[str, Any]] | None,
    selected_part_id: str | None,
    *,
    autoselected: bool = False,
) -> dict[str, Any]:
    if part_catalog:
        ir_dict["parts"] = part_catalog
        ir_dict["selected_part_id"] = selected_part_id
        ir_dict.setdefault("metadata", {})
        if isinstance(ir_dict["metadata"], dict):
            ir_dict["metadata"]["selected_part_id"] = selected_part_id
            ir_dict["metadata"]["part_count"] = len(part_catalog)
            ir_dict["metadata"]["multi_part_autoselected"] = bool(autoselected)
        if autoselected:
            # Which part this model IS must be visible on the job, not just in metadata:
            # the sheet has several and nobody chose. The clarify also keeps the job off
            # quote_ready, so an unchosen part can never be quoted as though it were.
            chosen = next(
                (p for p in part_catalog if str(p.get("id") or "") == str(selected_part_id or "")),
                part_catalog[0],
            )
            label = str(chosen.get("label") or selected_part_id or "?")
            others = ", ".join(
                str(p.get("label") or p.get("id") or "?")
                for p in part_catalog
                if p is not chosen
            )
            clarify = list(ir_dict.get("clarify") or [])
            if not any(
                isinstance(c, dict) and c.get("code") == "multi_part_autoselected"
                for c in clarify
            ):
                clarify.append({
                    "code": "multi_part_autoselected",
                    "message_en": (
                        f"{len(part_catalog)} parts are drawn on this sheet. This model is "
                        f"'{label}', the first one. Also on the sheet: {others or 'none'}. "
                        "Select the part you want and re-run to model a different one."
                    ),
                    "message_ja": (
                        f"この図面には{len(part_catalog)}部品が描かれています。このモデルは最初の"
                        f"「{label}」です。他: {others or 'なし'}。別の部品が必要な場合は"
                        "部品を選択して再実行してください。"
                    ),
                })
                ir_dict["clarify"] = clarify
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


def _place_described_holes(
    child_irs: list[tuple[int, dict[str, Any]]],
    page_texts: list[str],
) -> list[dict[str, Any]]:
    """Second pass: place patterns the sheet states, once every part has been read.

    THE DESCRIPTION AND THE BORE LIVE IN DIFFERENT PARTS. Each child runs its own doc
    lane over its own crop, so on 452-260702-100-KS-452 the 308 plate's child holds the
    perimeter -- twelve holes, three a side, `74 | 80 | 80 | 74`, `25 | 258 | 25` -- and
    says nothing about their size, while `**Hole:** 13 φ` is written in the child two
    pages later. Neither exists while the other is being read, so no amount of threading
    text INTO the loop can put them together. MEASURED 2026-09-14: four rebuilds, the
    operator declining `no bore` on the plate that had the pattern and `pattern=None` on
    the part that had the size.

    Run here, between reading the parts and joining them, both are in hand -- and each
    part's own text is still FULL. The join caps the document's text at
    `PAGE_TEXT_CAP`, which truncates page 1's chain mid-number (`25 | 258 | 2`), so the
    numbers that locate these holes do not survive to the other side.

    The chains stay strictly part-local; only the BORE is taken from the document. A
    neighbouring part's dimensions balancing against this plate's side would put holes
    where that part has them.

    Returns ``(notes, total_placed)`` and edits `child_irs` in place.
    """
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    own: list[str] = []
    for index, ir_d in child_irs:
        meta = ir_d.get("metadata") if isinstance(ir_d.get("metadata"), dict) else {}
        page = page_texts[index - 1] if 0 <= index - 1 < len(page_texts) else ""
        own.append("\n".join(t for t in (str(page or ""), str(meta.get("ocr_text") or ""))
                             if t.strip()))
    document = "\n".join(t for t in own if t.strip())

    notes: list[dict[str, Any]] = []
    placed_total = 0
    for slot, (index, ir_d) in enumerate(child_irs):
        if not isinstance(ir_d.get("metadata"), dict):
            continue
        ir_d["metadata"]["document_ocr_text"] = document[:8000]
        try:
            placed = _repair_perimeter_holes(ir_d, own[slot])
        except Exception:  # noqa: BLE001 -- a placement is a help, never a gate
            placed = None
        if not placed:
            continue
        for note in (placed.get("clarify") or []):
            # Two plates described the same way is ONE fact about the document, and the
            # operator reads the worklist once.
            if (isinstance(note, dict)
                    and note.get("code") == "holes_placed_from_description"
                    and not any(n.get("code") == note.get("code") for n in notes)):
                notes.append(note)
        placed.pop("clarify", None)      # the note travels with the document, once
        _md = placed.get("metadata")
        if isinstance(_md, dict):
            try:
                placed_total += int(_md.get("holes_placed_from_description") or 0)
            except (TypeError, ValueError):
                pass
        child_irs[slot] = (index, placed)
    # The COUNT is what the join has to carry: `combine_page_irs` builds fresh metadata,
    # so a fact stamped on a child reaches the document only if it is handed over.
    return notes, placed_total


async def _bend_result(result: Any, *, page: "Path | None") -> Any:
    """``_bend_from_look`` applied to a finished single-part result -- the funnel every exit of
    the public wrapper passes through (the body has many early returns, one of which this part
    took: a hook placed inside it never ran). A joined document is never touched here; its
    panels are handled where each is read."""
    try:
        ir = getattr(result, "ir", None)
        if ir is None:
            return result
        meta = ir.metadata if isinstance(ir.metadata, dict) else {}
        if meta.get("keep_all_bodies") or meta.get("pages_modelled"):
            return result
        dumped = ir.model_dump(mode="json")
        seen = _SEEN_FAMILY.get() or {}
        built = await _bend_from_look(
            dumped, page=page, text=str(meta.get("ocr_text") or ""),
            seen_bent=len(seen) == 1 and _seen_bent(next(iter(seen.values()))),
        )
        if built is None:
            rounded = await _read_plate_from_page(dumped, page=page, text=str(meta.get("ocr_text") or ""))
            if rounded is dumped:
                return result
            again = parse_sketch_ir(rounded)
            return again if again.ir is not None else result
        new = parse_sketch_ir(built)
        # A VALID IR, not `ok`: a result that carries review questions is not `ok` -- the
        # one it replaces is not either -- and that is no reason to throw the bracket away.
        return new if new.ir is not None else result
    except Exception:  # noqa: BLE001 -- a bend we cannot read leaves the result as it was
        return result


def _stated_callouts(
    text: str, plate_mm: tuple[float, float], extra_diameters: "list[float] | None" = None
) -> list[tuple[int, list[float], float]]:
    """``[(count, drawn-ring diameters, nominal)]`` for every hole the sheet states.

    A counted callout (``4-\u00d86``, ``4-M5``) gives its count; a lone diameter (``\u00d812``) is one hole. A
    tapped hole's drawn ring is a little larger than its nominal size, so several diameters are
    offered. A diameter too big to be a hole in this plate (a pitch circle, the outline of a disk)
    is not a hole callout.
    """
    from factory_kernel.hole_pattern import parse_counted_hole_callouts
    from factory_kernel.merge import parse_ocr_dimensions

    import re
    import unicodedata

    # OCR writes the dash of `4-M8` as a long-vowel mark, a full-width bar or a minus, and the letters full-width
    text = re.sub(r"(?<=\d)\s*[ー―‐−－]\s*", "-", unicodedata.normalize("NFKC", text or ""))
    short = min(plate_mm)
    out: list[tuple[int, list[float], float]] = []
    counted: list[float] = []
    for c in parse_counted_hole_callouts(text or ""):
        if not (2.0 <= c.diameter <= 0.6 * short):
            continue
        ds = [c.diameter] if c.kind != "thread" else [c.diameter, 1.1 * c.diameter, 1.25 * c.diameter]
        out.append((int(c.count), ds, float(c.diameter)))
        counted.append(float(c.diameter))
    lone = [d.value for d in parse_ocr_dimensions(text or "") if d.kind == "diameter"]
    lone += [float(v) for v in (extra_diameters or [])]
    for v in sorted({round(float(x), 3) for x in lone}):
        if not (2.0 <= v <= 0.6 * short) or any(abs(v - c) <= 0.3 for c in counted):
            continue
        out.append((1, [v], v))
    return out


def _complete_stated_holes(
    ir: dict[str, Any], *, image_path: "Path | None", text: str = "",
    extra_diameters: "list[float] | None" = None,
) -> dict[str, Any]:
    """Holes the sheet states and the model did not place are found as drawn rings and added.

    The model drops holes (a tapped set, a centre bore) and the OCR cannot place any. For every
    stated hole whose count the model's holes do not reach, the page is searched for rings of that
    diameter (`stated_holes.locate_stated_holes`, which also decides which rectangle on the page is the
    plate by where the rings are); every stated hole must be found, and only holes not already there
    are added. ``FACTORY_EXTENT_FROM_INK=0`` switches it off. Recorded in
    ``metadata.stated_holes_completed``.
    """
    try:
        from engineering_parser.stated_holes import locate_stated_holes
        from factory_kernel.switches import switch_on

        if image_path is None or not switch_on("FACTORY_EXTENT_FROM_INK", default=True):
            return ir
        ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        rects = [e for e in ents if e.get("kind") == "rect"]
        if len(rects) != 1 or len(ents) != 1:
            return ir
        w_mm, h_mm = float(rects[0].get("width") or 0), float(rects[0].get("height") or 0)
        if w_mm <= 0 or h_mm <= 0:
            return ir
        holes = [f for f in (ir.get("features") or []) if isinstance(f, dict) and f.get("kind") == "hole"]
        wanted, every = [], []
        for count, diameters, nominal in _stated_callouts(text, (w_mm, h_mm), extra_diameters):
            have = sum(1 for f in holes
                       if nominal * 0.88 - 0.35 <= float(f.get("diameter") or 0) <= max(diameters) + 0.35)
            every.append((count, diameters))
            if have < count:
                wanted.append((count, diameters))
        if not wanted:
            if every:
                print(f"[factory] stated holes: the model already has all {sum(c for c, _ in every)} stated", flush=True)
            return ir
        # EVERY stated hole must be found in the mapping that is believed -- the ones the model already
        # placed are the anchors that say which rectangle on the page is the plate; only the missing
        # ones are added.
        # The holes the model placed are anchors too: a mapping is believed only if rings of THEIR sizes
        # are drawn the right number of times in it, whether or not the sheet's text states them.
        covered = [nominal for _c, _ds, nominal in _stated_callouts(text, (w_mm, h_mm), extra_diameters)]
        by_size: dict[float, int] = {}
        for f in holes:
            d_ = round(float(f.get("diameter") or 0), 1)
            if d_ >= 2.0 and not any(abs(d_ - c) <= 0.35 for c in covered):
                by_size[d_] = by_size.get(d_, 0) + 1
        every = every + [(n, [d_]) for d_, n in by_size.items()]
        located = locate_stated_holes(Path(image_path), (w_mm, h_mm), every)
        if located is None:
            print(f"[factory] stated holes: no mapping puts the stated holes {[(c, round(ds[0], 1)) for c, ds in every]} "
                  "on drawn rings", flush=True)
            return ir
        _frame, found = located
        existing = [(float(f["center"][0]), float(f["center"][1]), float(f.get("diameter") or 0))
                    for f in holes if f.get("center")]
        # CORROBORATION: the mapping is only believed if it puts at least one ring where the model had
        # already placed a hole. Without that, a page with many circles (hand-drawn ones, a photographed
        # sheet) can satisfy any list of stated diameters in a mapping that is not the plate's.
        if not any((x - ex) ** 2 + (y - ey) ** 2 <= (1.5 + 0.25 * max(d, ed)) ** 2
                   for x, y, d in found for ex, ey, ed in existing):
            print("[factory] stated holes: no found ring coincides with a hole the model placed — not believed",
                  flush=True)
            return ir
        new = [(x, y, d) for x, y, d in found
               if all((x - ex) ** 2 + (y - ey) ** 2 > (0.5 * max(d, ed)) ** 2 for ex, ey, ed in existing)]
        if not new:
            return ir
        used = {str(f.get("id") or "") for f in (ir.get("features") or []) if isinstance(f, dict)}
        out = dict(ir)
        feats = list(ir.get("features") or [])
        for x, y, d in new:
            n = 1
            while f"hs{n}" in used:
                n += 1
            used.add(f"hs{n}")
            feats.append({"kind": "hole", "id": f"hs{n}", "center": [x, y], "diameter": d,
                          "position_source": "ink_measured"})
        out["features"] = feats
        meta = dict(out.get("metadata") or {})
        meta["stated_holes_completed"] = {"added": len(new), "stated": sum(c for c, _ in wanted)}
        out["metadata"] = meta
        print(f"[factory] stated holes: {len(new)} the model missed found as drawn rings "
              f"(stated {[(c, round(ds[0], 1)) for c, ds in every]}, found {len(found)})", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- holes we cannot place stay unplaced
        print(f"[factory] stated holes skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir


def _apply_extent_and_stated_holes(
    ir: dict[str, Any], *, image_path: "Path | None", text: str = "",
    extra_numbers: "list[float] | None" = None,
) -> dict[str, Any]:
    """When the page contradicts the model's plate, take the plate and its stated holes from the page.

    The model sometimes returns a confident extent printed nowhere on the sheet and holes the sheet
    never draws (`engineering_parser/stated_holes.py`). The extent is tested against the ink -- is a
    plate of those proportions drawn? -- and, if not, replaced by the one printed number that makes
    the page's outline agree. Only then are the model's holes distrusted: each callout's count and
    diameter (`2-\u00d86`, `2-M5`) is looked for as drawn rings over the plate, and if every stated hole
    is found they replace the model's. Nothing is changed unless the page gives exactly one answer.
    ``FACTORY_EXTENT_FROM_INK=0`` switches it off. Recorded in ``metadata.extent_from_ink`` and
    ``metadata.stated_holes_from_ink``.
    """
    try:
        from engineering_parser.ink_frame import frame_for
        from engineering_parser.stated_holes import locate_stated_holes, repair_extent
        from factory_kernel.hole_pattern import parse_counted_hole_callouts
        from factory_kernel.merge import parse_ocr_dimensions
        from factory_kernel.switches import switch_on

        if image_path is None or not switch_on("FACTORY_EXTENT_FROM_INK", default=True):
            return ir
        ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        rects = [e for e in ents if e.get("kind") == "rect"]
        if len(rects) != 1 or len(ents) != 1:
            return ir
        rect = rects[0]
        w_mm, h_mm = float(rect.get("width") or 0), float(rect.get("height") or 0)
        if w_mm <= 0 or h_mm <= 0:
            return ir
        numbers = [d.value for d in parse_ocr_dimensions(text or "") if d.kind == "linear"]
        numbers += [float(v) for v in (extra_numbers or [])]
        # An extent the sheet PRINTS is not suspect, however poorly its outline can be traced (a thin
        # strip among its dimension lines): only a side printed nowhere is tested against the page.
        def _printed(v: float) -> bool:
            return any(abs(n - v) <= max(0.05, 0.005 * v) for n in numbers)

        if _printed(w_mm) and _printed(h_mm):
            return ir
        fixed = repair_extent(Path(image_path), w_mm, h_mm, numbers)
        if fixed is None:
            return ir
        nw, nh = fixed
        pid = str(rect.get("id") or "plate")
        out = dict(ir)
        out["entities"] = [{**rect, "width": nw, "height": nh}]

        def _keeps(d: Any) -> bool:
            if not isinstance(d, dict):
                return True
            root, _, prop = str(d.get("target") or "").partition(".")
            if root != pid or prop.lower() not in ("w", "h"):
                return True
            try:
                return abs(float(d.get("value")) - (nw if prop.lower() == "w" else nh)) <= 0.5
            except (TypeError, ValueError):
                return True

        out["dimensions"] = [d for d in (ir.get("dimensions") or []) if _keeps(d)]
        meta = dict(out.get("metadata") or {})
        meta["extent_from_ink"] = {"from": [w_mm, h_mm], "to": [nw, nh]}
        callouts = [(count, ds) for count, ds, _nominal in _stated_callouts(text, (nw, nh))]
        print(f"[factory] plate extent: {w_mm:g} x {h_mm:g} is not drawn on the page; "
              f"the printed {nw:g} x {nh:g} is", flush=True)
        if callouts:
            located = locate_stated_holes(Path(image_path), (nw, nh), callouts)
            stated = located[1] if located else None
            if stated:
                kept = [f for f in (ir.get("features") or [])
                        if isinstance(f, dict) and f.get("kind") not in ("hole", "feature")]
                kept += [
                    {"kind": "hole", "id": f"h{i + 1}", "center": [x, y], "diameter": d,
                     "position_source": "ink_measured"}
                    for i, (x, y, d) in enumerate(stated)
                ]
                out["features"] = kept
                meta["stated_holes_from_ink"] = {"count": len(stated), "callouts": [c[0] for c in callouts]}
                # records the model's own holes left behind describe holes that no longer exist
                for stale in ("hole_diameters_copied", "hole_normalize", "hole_diameters_from_ink",
                              "slots_from_ink", "hole_column_from_ink"):
                    meta.pop(stale, None)
                print(f"[factory] stated holes: {len(stated)} found as drawn rings", flush=True)
        out["metadata"] = meta
        return out
    except Exception as exc:  # noqa: BLE001 -- a plate we cannot test against the page stays as it was
        print(f"[factory] extent from ink skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir


def _arc_cut_from_ink(
    ir: dict[str, Any], *, image_path: "Path | None", text: str = ""
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The plate's circular cut-out placed from the arc the page draws, when the dimension stack cannot.

    The sheet prints the radius (``R551``) and draws the arc; `arc_from_ink` finds where a circle of a
    printed radius lies along ink, tells two concentric arcs apart by line weight, and the cut is built
    exactly as the stack-placed one is. Only for a lone flat plate with no cut yet, and a plate mapping
    three of whose four edges sit on ink. ``FACTORY_ARC_FROM_INK=0`` switches it off. Recorded in
    ``metadata.arc_relief`` (``stack`` empty marks it as measured).
    """
    try:
        from engineering_parser.arc_from_ink import find_arc_cut
        from engineering_parser.ink_frame import EDGE_OK, frame_candidates
        from factory_kernel.arc_relief import ArcRelief, MIN_DEPTH_FRAC, cut_relief, radius_callouts
        from factory_kernel.switches import switch_on

        if image_path is None or not switch_on("FACTORY_ARC_FROM_INK", default=True):
            return ir, []
        ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        if len(ents) != 1 or ents[0].get("kind") != "rect":
            return ir, []
        if any(isinstance(o, dict) and str(o.get("op") or "").lower() == "cut" for o in (ir.get("ops") or [])):
            return ir, []
        w, h = float(ents[0].get("width") or 0), float(ents[0].get("height") or 0)
        radii = radius_callouts(text)
        if w <= 0 or h <= 0 or not radii:
            print(f"[factory] arc cut from ink: nothing to place (plate {w:g} x {h:g}, radii {radii})", flush=True)
            return ir, []
        frames = [f for f in frame_candidates(Path(image_path), (w, h))
                  if f.source in ("face", "outline") and sum(1 for e in f.edges if e >= EDGE_OK) >= 3]
        if not frames:
            seen = [(f.source, round(f.scale, 3), tuple(round(e, 2) for e in f.edges))
                    for f in frame_candidates(Path(image_path), (w, h))[:3]]
            print(f"[factory] arc cut from ink: no plate mapping with three edges on ink for {w:g} x {h:g} "
                  f"in {Path(image_path).name}: {seen}", flush=True)
            return ir, []
        found = find_arc_cut(Path(image_path), frames[0], (w, h), radii)
        if found is None:
            print(f"[factory] arc cut from ink: no printed radius {radii} is drawn as one clear arc", flush=True)
            return ir, []
        radius, (cx, cy), evidence = found
        if cy >= h / 2.0:
            edge, depth, gap = "top", cy - radius, cy - h
        else:
            edge, depth, gap = "bottom", h - (cy + radius), -cy
        if abs(gap) >= radius or h - depth < MIN_DEPTH_FRAC * h:
            return ir, []                       # the circle does not bite into the plate
        relief = ArcRelief(radius=radius, centre=(cx, cy), edge=edge, depth=depth,
                           half_chord=(radius ** 2 - gap ** 2) ** 0.5, stack=())
        out, notes = cut_relief(ir, relief)
        if out is ir:
            return ir, []
        meta = dict(out.get("metadata") or {})
        meta["arc_relief_from_ink"] = evidence
        out["metadata"] = meta
        print(f"[factory] arc cut from ink: R{radius:g} centre ({cx:.0f}, {cy:.0f}) {evidence}", flush=True)
        return out, [n.model_dump() for n in notes]
    except Exception as exc:  # noqa: BLE001 -- an arc we cannot find stays uncut
        print(f"[factory] arc cut from ink skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir, []


#: More printed marks than this on one plate is a page of small round things, not a hole pattern.
MAX_HOLE_MARKS = int(os.environ.get("FACTORY_HOLE_MARKS_MAX", "64") or 64)


#: A mark whose centre is within this share of a cut's radius of its edge sits ON the edge.
EDGE_MARK_TOL = float(os.environ.get("FACTORY_HOLE_MARK_EDGE_TOL", "0.02") or 0.02)


def _holes_from_marks(
    ir: dict[str, Any], *, image_path: "Path | None", text: str = "",
    extra_diameters: "list[float] | None" = None,
) -> dict[str, Any]:
    """A plate the model gave no holes is searched for the hole marks the page prints.

    On a photographed sheet the model places nothing and no ring of a stated size is drawn (the printed
    symbol is not to scale), so holes are found as the small round marks with a solid centre dot
    (`engineering_parser.drawn_rings`). Only for a lone flat plate with NO holes, a sheet that states at
    least one hole diameter, and a plate mapping three of whose four edges sit on ink. Positions are
    measurements; the diameter is the sheet's -- when it states several and cannot say which mark
    carries which, the most frequent is assumed and the operator is asked. ``FACTORY_HOLE_MARKS=0``
    switches it off. Recorded in ``metadata.hole_marks_from_ink``.
    """
    try:
        from engineering_parser.drawn_rings import find_hole_marks
        from engineering_parser.ink_frame import EDGE_OK, frame_candidates
        from factory_kernel.switches import switch_on

        if image_path is None or not switch_on("FACTORY_HOLE_MARKS", default=True):
            return ir
        all_ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        cuts = [e for e in all_ents if e.get("kind") == "circle" and str(e.get("id") or "").endswith("_relief")]
        ents = [e for e in all_ents if e not in cuts]
        if len(ents) != 1 or ents[0].get("kind") != "rect":
            return ir
        if any(isinstance(f, dict) and f.get("kind") == "hole" for f in (ir.get("features") or [])):
            return ir
        w_mm, h_mm = float(ents[0].get("width") or 0), float(ents[0].get("height") or 0)
        if w_mm <= 0 or h_mm <= 0:
            return ir
        stated = _stated_callouts(text, (w_mm, h_mm), extra_diameters)
        if not stated:
            return ir
        frames = [f for f in frame_candidates(Path(image_path), (w_mm, h_mm))
                  if f.source in ("face", "outline") and sum(1 for e in f.edges if e >= EDGE_OK) >= 3]
        if not frames:
            return ir
        marks = find_hole_marks(Path(image_path), frames[0], (w_mm, h_mm))
        # a small circle ON the edge of a cut is where the laser enters, not a hole: no hole of any
        # size sits across the contour of the cut it would break
        def _on_a_cut_edge(x: float, y: float) -> bool:
            for c in cuts:
                cx, cy = (float(v) for v in (c.get("center") or (0.0, 0.0)))
                r = float(c.get("diameter") or 0) / 2.0
                if r > 0 and abs(((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 - r) <= EDGE_MARK_TOL * r:
                    return True
            return False

        marks = [m for m in marks if not _on_a_cut_edge(*m)]
        if not marks or len(marks) > MAX_HOLE_MARKS:
            return ir
        weight: dict[float, int] = {}
        for count, _ds, nominal in stated:
            weight[nominal] = weight.get(nominal, 0) + count
        diameter = max(weight, key=lambda d: (weight[d], d))
        ambiguous = len(weight) > 1 or sum(weight.values()) != len(marks)
        out = dict(ir)
        out["features"] = [*(ir.get("features") or []), *[
            {"kind": "hole", "id": f"hm{i + 1}", "center": [round(x, 1), round(y, 1)], "diameter": diameter,
             "position_source": "ink_measured"} for i, (x, y) in enumerate(marks)]]
        meta = dict(out.get("metadata") or {})
        meta["hole_marks_from_ink"] = {"count": len(marks), "diameter": diameter, "stated": sorted(weight)}
        out["metadata"] = meta
        if ambiguous:
            out["clarify"] = [*(ir.get("clarify") or []), {
                "code": "hole_diameters_assumed",
                "message_en": (f"{len(marks)} holes are drawn; the sheet states {sorted(weight)} mm. "
                               f"All are shown as {diameter:g} mm — confirm the diameter of each."),
                "message_ja": (f"図面には穴が{len(marks)}個描かれています(記載の径: {sorted(weight)} mm)。"
                               f"すべて {diameter:g} mm として表示しています。各穴の径をご確認ください。"),
            }]
        print(f"[factory] hole marks: {len(marks)} printed marks placed, diameter {diameter:g} "
              f"({'assumed' if ambiguous else 'stated'})", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- holes we cannot find stay unplaced
        print(f"[factory] hole marks skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir


def _without_relief(ir: dict[str, Any]) -> dict[str, Any]:
    """The IR with the circular cut-out (`arc_relief`) taken off, so a plate with a bite out of its
    edge is still read as the one plate it is."""
    ids = {str(e.get("id")) for e in (ir.get("entities") or [])
           if isinstance(e, dict) and e.get("kind") == "circle" and str(e.get("id") or "").endswith("_relief")}
    if not ids:
        return ir
    out = dict(ir)
    out["entities"] = [e for e in (ir.get("entities") or []) if not (isinstance(e, dict) and str(e.get("id")) in ids)]
    out["ops"] = [o for o in (ir.get("ops") or []) if not (isinstance(o, dict) and str(o.get("profile")) in ids)]
    return out


async def _plate_from_chains(
    ir_dict: dict[str, Any], *, page: Path, sheet: "Path | None" = None,
    origin: "tuple[int, int] | None" = None,
) -> dict[str, Any]:
    """The plate's size and holes from its drawn view and the chains printed around it (`plate_face`), or the IR
    as it was. ``sheet``/``origin``: the whole page and where ``page`` sits on it, when ``page`` is a part crop."""
    try:
        from plate_face import NO_RECT_OUTLINE, apply_to_ir, plate_chains_enabled, read_plate

        if not plate_chains_enabled():
            return ir_dict
        rects = [e for e in ir_dict.get("entities") or [] if isinstance(e, dict) and e.get("kind") == "rect"]
        if len(rects) != 1:
            return ir_dict
        model_size = (float(rects[0].get("width") or 0), float(rects[0].get("height") or 0))
        found = await read_plate(page, sheet=sheet or page, origin=origin if sheet is not None else None,
                                 model_size=model_size)
        if isinstance(found, str):
            print(f"[factory] plate chains: {found}", flush=True)
            if found == NO_RECT_OUTLINE:
                # no RECTANGLE drawn: the model may have squared off a plate with a cut corner (normaldrawing_2 ③)
                return await _plate_outline_from_chains(ir_dict, page=page, sheet=sheet, origin=origin)
            return ir_dict
        out = apply_to_ir(ir_dict, found)
        rec = (out.get("metadata") or {}).get("plate_from_chains") or {}
        if not rec.get("holes"):
            # the model's holes stay; any the new size leaves off the part are laid out on it again
            from factory_kernel.hole_normalize import relay_off_plate_holes

            out, relaid = relay_off_plate_holes(out)
            if relaid:
                out = {**out, "clarify": [*(out.get("clarify") or []), *relaid]}
        print(f"[factory] plate chains: {model_size[0]:g} x {model_size[1]:g} -> {found['width']:g} x "
              f"{found['height']:g} from the printed chains; "
              + (f"{rec.get('holes')} hole mark(s) placed on them, Ø{rec.get('diameter'):g} "
                 f"(size from the {rec.get('diameter_from')})" if rec.get("holes")
                 else f"no holes placed ({rec.get('why_no_holes') or 'none drawn'})"), flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- a plate we cannot read this way stays as it was
        print(f"[factory] plate chains skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir_dict


def _centre_thread_hole(ir_dict: dict[str, Any], page: Path) -> dict[str, Any]:
    """`plate_face.centre_thread_hole`, switched (`FACTORY_CENTRE_THREAD_HOLE`, on) and fail-soft."""
    try:
        from factory_kernel.switches import switch_on
        from plate_face import centre_thread_hole

        if not switch_on("FACTORY_CENTRE_THREAD_HOLE", default=True):
            return ir_dict
        out, record = centre_thread_hole(page, ir_dict)
        if record:
            print(f"[factory] centre thread hole: {record['thread']} drawn at the plate's centre -> "
                  f"Ø{record['diameter']:g} there", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- a hole we cannot place this way is left to the review
        print(f"[factory] centre thread hole skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir_dict


def _one_traced_plate(ir_dict: dict[str, Any]) -> bool:
    """One outline the model traced corner by corner (a path or polygon), extruded once, nothing formed or turned:
    the flat plate `_read_plate_from_page` offers the cut-corner lane (`plate_outline`)."""
    ents = [e for e in ir_dict.get("entities") or [] if isinstance(e, dict)]
    ops = [o for o in ir_dict.get("ops") or [] if isinstance(o, dict)]
    if len(ents) != 1 or ents[0].get("kind") not in ("path", "polygon"):
        return False
    if any(o.get("kind") in ("sheet_bend", "revolve", "loft", "sheet_tray") for o in ops):
        return False
    adds = [o for o in ops if o.get("kind") == "extrude" and str(o.get("op") or "add").lower() == "add"]
    return len(adds) == 1 and str(adds[0].get("profile") or "") == str(ents[0].get("id") or "")


async def _plate_outline_from_chains(
    ir_dict: dict[str, Any], *, page: Path, sheet: "Path | None" = None,
    origin: "tuple[int, int] | None" = None,
) -> dict[str, Any]:
    """A plate with a CUT CORNER (a chamfer, a notch) from its drawn outline and the chains around it
    (`plate_outline`), or the IR as it was. Asked only where no rectangle is drawn."""
    try:
        from plate_outline import apply_to_ir, model_extent, outline_entity, read_outline

        ent = outline_entity(ir_dict)
        if ent is None:
            return ir_dict
        found = await read_outline(page, sheet=sheet or page, origin=origin if sheet is not None else None,
                                   model_size=model_extent(ent))
        if isinstance(found, str):
            print(f"[factory] plate outline: {found}", flush=True)
            return ir_dict
        out = apply_to_ir(ir_dict, found)
        rec = (out.get("metadata") or {}).get("plate_from_chains") or {}
        print(f"[factory] plate outline: {len(found['corners'])} corners on the printed ticks, "
              f"{found['width']:g} x {found['height']:g}; "
              + (f"{rec.get('holes')} hole(s) placed on them ({'/'.join(f'Ø{d:g}' for d in rec.get('diameters') or [])})"
                 if rec.get("holes") else f"no holes placed ({rec.get('why_no_holes') or 'none on the ticks'})")
              + (f", {rec.get('unplaced')} drawn where no printed tick places them" if rec.get("unplaced") else "")
              + (f"; on a second look ({found['second_look'].get('first_refused')}), short lines "
                 f"{[(s['side'], s['numbers']) for s in found.get('short_lines') or []]}"
                 if found.get("second_look") else "")
              + (f"; {rec['rounded_corners_square']} rounded corner(s) built square"
                 if rec.get("rounded_corners_square") else "")
              + (f"; {rec['slots']} slot(s) {rec.get('slot_size')} placed along their chain at "
                 f"{[s['center'] for s in found.get('slots') or []]}" if rec.get("slots") else "")
              + (f"; slots drawn, not placed: {rec['why_no_slots']}" if rec.get("why_no_slots") else ""),
              flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- an outline we cannot read this way stays as it was
        print(f"[factory] plate outline skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir_dict


async def _thickness_from_sheet_note(
    ir_dict: dict[str, Any], *, sheet: Path, cache: dict[str, Any]
) -> dict[str, Any]:
    """A part crop that read no thickness of its own takes the one its SHEET's note states for its parts.

    MEASURED 2026-11-26 on KS-452 page 1: `・t3.2 切板 (ミガキ) 穴は13φ` is written once above both plates and is in
    neither crop, so each plate's own note re-read found nothing and the model's chain numbers (16, 25) shipped as
    the thickness. Only for a lone flat plate, only when its own reading found no note and the text no gauge (a
    part's own note -- 4586-HT's `6ᵗ` and `4ᵗ` -- always wins); the sheet is asked once (``cache``).
    """
    try:
        from note_reread import note_reread_enabled, read_size_note

        meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
        if not note_reread_enabled() or meta.get("size_note_reread"):
            return ir_dict
        rects = [e for e in ir_dict.get("entities") or [] if isinstance(e, dict) and e.get("kind") == "rect"]
        if not rects and (meta.get("plate_from_chains") or {}).get("outline") == "polygon":
            # a flat plate with a cut corner, built by `plate_outline` (any other polygon is a bent section, whose
            # extrude is a length): its sheet's gauge reaches it as it reaches a rectangle (normaldrawing_2 ③: t3.2)
            rects = [e for e in ir_dict.get("entities") or [] if isinstance(e, dict) and e.get("kind") == "polygon"]
        adds = [o for o in ir_dict.get("ops") or [] if isinstance(o, dict) and o.get("kind") == "extrude"
                and str(o.get("op") or "add").lower() == "add"]
        if len(rects) != 1 or len(adds) != 1 or str(adds[0].get("profile") or "") != str(rects[0].get("id") or ""):
            return ir_dict
        pid = str(rects[0].get("id"))
        dims = [d for d in ir_dict.get("dimensions") or [] if isinstance(d, dict)]

        def _is_thickness(d: dict) -> bool:
            tid, tgt = str(d.get("id") or "").lower(), str(d.get("target") or "").lower()
            return tid in {"ocr_thickness", "thickness", "t"} or tgt in {"thickness", "t", f"{pid.lower()}.t"}

        if any(_is_thickness(d) and str(d.get("source") or "") in ("ocr_callout", "operator", "ink_span")
               for d in dims):
            return ir_dict                                  # the text (or a person) gave one: not argued with
        key = str(sheet)
        if key not in cache:
            cache[key] = await asyncio.to_thread(read_size_note, sheet)
        note = cache[key] or {}
        if "thickness_mm" not in note:
            return ir_dict
        t = float(note["thickness_mm"])
        was = float(adds[0].get("height") or 0)
        if abs(t - was) <= 1e-9:
            return ir_dict                                  # already that gauge: nothing to say (7013: 4.5 -> 4.5)
        out = dict(ir_dict)
        out["ops"] = [{**o, "height": t} if o is adds[0] else o for o in ir_dict.get("ops") or []]
        out["dimensions"] = [d for d in dims if not _is_thickness(d)] + [
            {"type": "linear", "id": "note_thickness", "value": t, "target": f"{pid}.t", "source": "vlm"}]
        meta = dict(meta)
        meta["size_note_reread"] = {"thickness_mm": t, "was": was, "from": "sheet"}
        meta["thickness_source"] = "size_note_vlm"
        out["metadata"] = meta
        out["clarify"] = [*(ir_dict.get("clarify") or []), {
            "code": "thickness_from_size_note",
            "message_en": (f"This part's thickness is the {t:g} mm the sheet's material note states for its parts "
                           f"(the model was using {was:g}). Confirm against the sheet before quoting."),
            "message_ja": (f"この部品の板厚は、図面の材料記載が部品に対して示す {t:g} mm としました"
                           f"（従前は {was:g}）。見積前に図面でご確認ください。"),
        }]
        print(f"[factory] sheet note: thickness {was:g} -> {t:g} (the note written once for the sheet's parts)",
              flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- a note we cannot read leaves the part as it was
        print(f"[factory] sheet note skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir_dict


async def _read_plate_from_page(
    ir_dict: dict[str, Any], *, page: "Path | None", text: str,
    sheet: "Path | None" = None, origin: "tuple[int, int] | None" = None,
) -> dict[str, Any]:
    """What a flat plate's page shows that its text does not: where a centred column of holes sits,
    and which corners are rounded.

    The numbers behind both -- the distance across the plate a hole column is printed at, the corner
    radii -- are often written along slanted leaders the OCR misreads, so the model reads them once
    (`bend_look.ask_callouts`) as PROPOSALS and the page's ink decides (`_apply_hole_column`,
    `_apply_corner_radii`). Runs after the bend look has declined to form the part. Only for one flat
    plate; fail-soft, and a plate the page does not settle is returned as it was.
    """
    try:
        from bend_look import ask_callouts
        from factory_kernel.bend_build import is_flat_plate
        from factory_kernel.outline_rect import canonical_rects
        from factory_kernel.switches import switch_on

        # MEASURED 2026-11-26 (1823-NAM page 1): the same model wrote the same 80 x 80 plate as a `rect` on one
        # GPU and as a closed four-line `path` on another, and every step below stepped aside for the path.
        ir_dict = canonical_rects(ir_dict)
        if page is not None and _one_traced_plate(ir_dict):
            # A PLATE THE MODEL TRACED CORNER BY CORNER (normaldrawing_2 ①: its notch and chamfer). Every step below
            # works on a rectangle; the cut-corner lane reads this one from its drawn outline and printed chains.
            return await _plate_outline_from_chains(ir_dict, page=Path(page), sheet=sheet, origin=origin)
        if page is None or not is_flat_plate(_without_relief(ir_dict)):
            print(f"[factory] plate-from-page: not a lone flat plate "
                  f"({[e.get('kind') for e in ir_dict.get('entities') or []]}, "
                  f"{[o.get('kind') for o in ir_dict.get('ops') or []]})", flush=True)
            return ir_dict
        # THE PLATE'S PRINTED CHAINS FIRST: where they settle its size, nothing below may re-test that size against
        # the ink (a hand sketch is not to scale), and where they place its holes, nothing below re-places them.
        chained = await _plate_from_chains(ir_dict, page=Path(page), sheet=sheet, origin=origin)
        if ((chained.get("metadata") or {}).get("plate_from_chains") or {}).get("outline") == "polygon":
            return chained                       # a cut-corner outline: every step below reads a rectangle
        settled = chained is not ir_dict
        ir_dict = chained
        holes_placed = settled and bool(((ir_dict.get("metadata") or {}).get("plate_from_chains") or {}).get("holes"))
        if switch_on("FACTORY_DRAWN_HOLE_SIZE", default=True):
            # a stated size the drawing contradicts: the φ after a handwritten number read as a 0 (4586-HT: Ø100)
            from plate_face import phi_read_as_zero

            sized, size_notes = await asyncio.to_thread(phi_read_as_zero, Path(page), ir_dict)
            if size_notes:
                print(f"[factory] hole size: {size_notes[0]['message_en']}", flush=True)
                ir_dict = {**sized, "clarify": [*(sized.get("clarify") or []), *size_notes]}
        if not (switch_on("FACTORY_CORNER_RADII", default=True) or switch_on("FACTORY_HOLE_COLUMN", default=True)):
            return ir_dict
        proposed = await ask_callouts(Path(page)) or {}
        if holes_placed:
            return _apply_corner_radii(ir_dict, image_path=page, text=text, extra_radii=proposed.get("radii"))
        out = ir_dict if settled else await asyncio.to_thread(
            _apply_extent_and_stated_holes, ir_dict, image_path=page, text=text,
            extra_numbers=proposed.get("numbers"))
        extent_fixed = settled or out is not ir_dict
        completed = await asyncio.to_thread(
            _complete_stated_holes, out, image_path=page, text=text,
            extra_diameters=proposed.get("diameters"))
        extent_fixed = extent_fixed or completed is not out
        out = completed
        marked = await asyncio.to_thread(
            _holes_from_marks, out, image_path=page, text=text, extra_diameters=proposed.get("diameters"))
        extent_fixed = extent_fixed or marked is not out
        out = marked
        moved = _apply_hole_column(out, image_path=page, text=text, extra_numbers=proposed.get("numbers"))
        if moved is not out or extent_fixed:
            moved = _apply_hole_sizes(moved, image_path=page, text=text)     # the holes are where they are drawn now
        # LAST, and only if nothing above placed a hole: a tapped hole the sheet locates by the word "centre"
        moved = await asyncio.to_thread(_centre_thread_hole, moved, Path(page))
        return _apply_corner_radii(moved, image_path=page, text=text, extra_radii=proposed.get("radii"))
    except Exception as exc:  # noqa: BLE001 -- a plate we cannot read from its page stays as it was
        print(f"[factory] plate-from-page skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir_dict


#: The page-triage families (`page_triage.family_map`) that mean the model SAW a bent part.
_BENT_FAMILIES = frozenset({"sheet_metal_bend", "l_profile", "tray"})

#: What the page triage saw, by page, for the funnel that runs after the pipeline returns.
_SEEN_FAMILY: ContextVar[dict[int, str | None]] = ContextVar("factory_seen_family", default={})


def _seen_bent(family: str | None) -> bool:
    """Whether the page triage's answer for a page says it draws a bent part."""
    return str(family or "") in _BENT_FAMILIES


def _flanges_on_drawn_walls(
    seen: list[dict[str, Any]], walls: "set[str] | None"
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Flanges on the two opposite edges whose walls the plan view draws, at the height the model measured -- when the
    model put its flange(s) somewhere else. ``([], None)`` when this does not apply.

    MEASURED 2026-11-26 on 4586-HT part 1: the plan draws a wall inside its left and right edges (a channel); asked,
    the model answered one 44 mm flange on the BOTTOM edge, and an L was built. The height is a number the model reads
    well; which edge carries it is what the drawing shows. Only for exactly one opposite pair of walls and one height
    the model gave (several heights describe something else); where the model already named those edges, its own
    answer stands (`bend_look.corroborated_flanges`).
    """
    if not seen or not walls or walls not in ({"left", "right"}, {"top", "bottom"}):
        return [], None
    if {str(f.get("edge")) for f in seen} == walls:
        return [], None
    heights = {round(float(f.get("height") or 0), 1) for f in seen}
    if len(heights) != 1 or not next(iter(heights)) > 0:
        return [], None
    base = dict(seen[0])
    return ([{**base, "edge": e} for e in sorted(walls)],
            {"flanges_seen": len(seen), "kept": 2, "why": "edges from the walls the plan view draws"})


def _height_in_another_view(ir: dict[str, Any]) -> float | None:
    """The height the model measured that the plan view does not show, or ``None``.

    MEASURED 2026-11-26 on 4586-HT part 1, a channel faxed with no word for a bend: the model built the 150 x 90 plan
    44 mm "thick" -- the flange height in the side view -- and the part's own material note then said 6. A height
    three or more times the gauge its own note states, and no more than the plate's short side, is something else
    drawn in another view: the bend look is asked (its answer is still checked before it is built).
    """
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    rec = meta.get("size_note_reread")
    if not isinstance(rec, dict) or rec.get("from") == "sheet":
        return None
    rects = [e for e in ir.get("entities") or [] if isinstance(e, dict) and e.get("kind") == "rect"]
    try:
        t, was = float(rec.get("thickness_mm") or 0), float(rec.get("was") or 0)
        short = min(float(rects[0]["width"]), float(rects[0]["height"])) if len(rects) == 1 else 0.0
    except (KeyError, TypeError, ValueError):
        return None
    return was if t > 0 and was >= 3.0 * t and was <= short else None


async def _bend_from_look(
    ir_dict: dict[str, Any], *, page: "Path | None", text: str, ocr_text_for_verify: str = "",
    seen_bent: bool = False,
) -> dict[str, Any] | None:
    """The formed IR when the page shows a FORMED part and the IR is a flat plate, else ``None``.

    The flanges of a bent plate are numbers in another view; the OCR rarely carries them and the
    text-pattern bend repair then finds no leg (`bend_look.py` has the measurement). Asked only
    when the IR is one flat plate AND the sheet's own text names a bend; the model says which
    edges are bent, how tall, which way and at what angle; the kernel validates that against the
    plate and builds whatever section it makes -- an L, a channel, a Z -- with the plan's holes on
    the web (`factory_kernel.bend_build.form_flat_plate`). Accepted only if `bend_geometry` is
    retired and no NEW error appears -- a formed part that verifies worse than the flat plate it
    replaces is not kept. Fail-soft: any failure leaves the flat plate exactly as it was.
    """
    try:
        from bend_look import ask_bend_structure, bend_look_enabled, corroborated_flanges, flanges_of
        from factory_kernel.bend_build import form_flat_plate, is_flat_plate
        from factory_kernel.cad_j_repair import bend_evidence

        if page is None or not bend_look_enabled():
            return None
        from factory_kernel.outline_rect import canonical_rects

        ir_dict = canonical_rects(ir_dict)        # a rectangle the model wrote as a path is still a plate
        current = ir_dict
        named_form = None
        if not is_flat_plate(ir_dict):
            # AN L BUILT FROM WORDS FOR A SHEET THAT NAMES ANOTHER FORM. The text repair knows
            # two legs, so `t3.2 Z曲げ` came back as an L with a note saying so; it keeps the
            # plate it replaced, and the look is asked about THAT plate. Its answer replaces the
            # L only if it is a different section (more than one bend) -- one flange agrees with
            # the L the words already built.
            meta0 = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
            stash = meta0.get("flat_before_bend_repair")
            if not (meta0.get("bend_form_mismatch") and isinstance(stash, dict)):
                # NOT A PLAN VIEW. A bar drawn by its cross-section reads as an outline that is not a
                # plate -- KS-452 page 3's L, built flat. Asked separately (`_section_from_look`).
                return await _section_from_look(
                    ir_dict, page=page, text=text, ocr_text_for_verify=ocr_text_for_verify,
                    seen_bent=seen_bent,
                )
            keep = {k: v for k, v in meta0.items() if k not in (
                "flat_before_bend_repair", "bend_form_mismatch", "cad_j_bend_repair", "part_family",
                "bend_assumed", "fabricated_dimensions", "formed_section", "formed_solid",
                "extrude_is_bracket_width", "source")}
            flat = {"units": ir_dict.get("units") or "mm", "view": ir_dict.get("view") or "front",
                    **{k: stash.get(k) or [] for k in ("entities", "ops", "features", "dimensions")},
                    "clarify": [], "metadata": keep}
            if not is_flat_plate(flat):
                return None
            named_form = str(meta0.get("bend_form_mismatch"))
            ir_dict = flat
        height_seen = _height_in_another_view(ir_dict)
        if not bend_evidence(text or "") and not seen_bent and not height_seen:
            print("[factory] bend look: flat plate, but neither the sheet's text nor the page triage names a "
                  "bend — not asked", flush=True)
            return None
        if height_seen and not bend_evidence(text or "") and not seen_bent:
            print(f"[factory] bend look: no word for a bend, but the model measured {height_seen:g} mm of height "
                  "the plan view does not show — asked", flush=True)

        async def _as_a_bar(why: str) -> dict[str, Any] | None:
            # A FLAT "PLATE" ON A BENT PAGE THAT NO FLANGE FITS may be a bar drawn by its section and face
            # view. It is asked about its section whatever its proportions: MEASURED 2026-11-26, the same
            # KS-452 page 3 read as a 66.5 x 70 outline on one GPU and as a 258 x 53.5 plate on another, and
            # an aspect gate (>= 8, made for page 2's 650 x 20 strip) shut the second out. The section
            # answer guards itself (it must agree with itself, be a bar, and add no error).
            if named_form is not None:
                return None
            print(f"[factory] bend look: {why} — asking whether a bar is drawn by its section", flush=True)
            return await _section_from_look(
                ir_dict, page=page, text=text, ocr_text_for_verify=ocr_text_for_verify, seen_bent=True,
            )

        facts = await ask_bend_structure(Path(page))
        if not facts:
            print("[factory] bend look: the model sees no formed part here — keeping the plate flat",
                  flush=True)
            return await _as_a_bar("no flange seen")
        # More than one flange is built only when the sheet's words name such a form; the model
        # lists one flange once per view it is drawn in (`bend_look.corroborated_flanges`).
        seen_flanges = flanges_of(facts)
        from plate_face import drawn_bend_edges

        drawn = await asyncio.to_thread(drawn_bend_edges, Path(page), ir_dict, ["left", "right", "top", "bottom"])
        flanges, reduced = _flanges_on_drawn_walls(seen_flanges, drawn)
        if flanges:
            print(f"[factory] bend look: the plan draws flange walls on the {' and '.join(sorted(drawn))} edges; "
                  f"the model put its {flanges[0]['height']:g} mm flange on "
                  f"{', '.join(sorted({str(f.get('edge')) for f in seen_flanges}))} — building on the walls", flush=True)
        else:
            flanges, reduced = corroborated_flanges(seen_flanges, text or "", drawn)
        if reduced:
            print(f"[factory] bend look: the model saw {reduced['flanges_seen']} flanges; building "
                  f"{reduced['kept']} ({reduced['why']})", flush=True)
        elif drawn and len(flanges) > 1:
            print(f"[factory] bend look: {len(flanges)} flanges, their walls drawn in the plan view ({sorted(drawn)})",
                  flush=True)
        said = ", ".join(
            f"{f['height']:g} mm on the {f['edge']} edge bent {f['side']} at {f['angle_deg']:g}°" for f in flanges
        ) or "no readable flange"
        built = form_flat_plate(ir_dict, flanges) if flanges else None
        if built is None:
            print(f"[factory] bend look: the model's flanges ({said}) do not fit this plate — "
                  "keeping the flat plate", flush=True)
            return await _as_a_bar("the flanges do not fit")
        rec = built["metadata"].get("bend_read_by_model")
        if isinstance(rec, dict):
            if facts.get("direction_assumed"):
                rec["direction_assumed"] = True
            if reduced:
                rec["flanges_reduced"] = reduced
        if named_form is not None:
            bends = len(next((o for o in built["ops"] if o.get("kind") == "sheet_bend"), {}).get("turns_deg") or [])
            if bends < 2:
                print(f"[factory] bend look: the sheet names {named_form} but the model sees one flange — "
                      "keeping the section the words built", flush=True)
                return None
            built["metadata"]["bend_form_from_look"] = named_form
        before = parse_sketch_ir(current)
        after = parse_sketch_ir(built)
        if before.ir is None or after.ir is None:
            return None
        v_before = verify_with_reprojection(before.ir, cv_page=page, ocr_text=ocr_text_for_verify or text)
        v_after = verify_with_reprojection(after.ir, cv_page=page, ocr_text=ocr_text_for_verify or text)
        errors = lambda r: {i.code for i in r.issues if i.severity == "error"}  # noqa: E731
        new_errors = errors(v_after) - errors(v_before) - {"reprojection_mismatch"}
        if "bend_geometry" in {i.code for i in v_after.issues} or new_errors:
            print(f"[factory] bend look: bracket rejected (still bent-flat or new errors {sorted(new_errors)})",
                  flush=True)
            return None
        print(f"[factory] bend look: formed part — {said}", flush=True)
        # The views of a one-flange bracket (its web's free corners, its flange's corners and
        # hole) are read from the ink by `bracket_details`, which knows that one arrangement: a
        # square flange bent up from the plan's bottom edge. Any other section keeps what the
        # plan view carried onto it.
        if not (len(flanges) == 1 and flanges[0]["edge"] == "bottom" and flanges[0]["side"] == "up"
                and abs(flanges[0]["angle_deg"] - 90.0) < 1e-9):
            return built
        from bend_look import ask_callouts

        proposed = await ask_callouts(Path(page))
        one = {"flange_height": flanges[0]["height"], "runs_along": "horizontal_edge", "angle_deg": 90.0}
        return _with_bracket_details(
            built, ir_dict, page=Path(page), text=text, facts=one, proposed=proposed
        )
    except Exception as exc:  # noqa: BLE001 -- a bend we cannot read leaves the plate flat
        print(f"[factory] bend look skipped: {type(exc).__name__}: {exc}", flush=True)
        return None


def _bend_gate_text(own: str, page_text: str, ir_d: dict[str, Any] | None) -> str:
    """Every reading of one page, for the question "does this sheet name a bend?".

    A page of a document is read twice: by the parent (its OCR slice of the whole document) and by
    the child that models it (ingest of the page image). MEASURED 2026-11-24 on KS-452 page 3: the
    child read `一曲げ`, the parent's slice did not, and the bend hook was given only the slice -- so
    the bar was never asked about. Each distinct reading is included once.
    """
    child = str(((ir_d or {}).get("metadata") or {}).get("ocr_text") or "") if isinstance(ir_d, dict) else ""
    out: list[str] = []
    for t in (own, page_text, child):
        t = (t or "").strip()
        if t and t not in out:
            out.append(t)
    return chr(10).join(out)


async def _section_from_look(
    ir_dict: dict[str, Any], *, page: "Path | None", text: str, ocr_text_for_verify: str = "",
    seen_bent: bool = False,
) -> dict[str, Any] | None:
    """The bar a page draws by its cross-section, when the reader built something else, else ``None``.

    MEASURED 2026-11-24 on KS-452 page 3: `t3.2 L曲げ`, a 70 x 66.5 L and `ℓ=2582`, all garbled by the
    OCR, and the reader built the L's outline as a flat plate. Asked only when the page's text names a
    bend and the part is not already formed; the model describes the section (`bend_look.ask_section`,
    refused unless it agrees with itself) and the kernel builds it (`bend_build.form_bar_from_section`).
    Accepted only if `bend_geometry` is retired and no NEW error appears. Fail-soft: ``None``.
    """
    try:
        import bend_look as _bl
        from factory_kernel.bend_build import form_bar_from_section, is_already_formed
        from factory_kernel.cad_j_repair import bend_evidence

        if page is None or not _bl.section_look_enabled() or is_already_formed(ir_dict):
            return None
        if not bend_evidence(text or "") and not seen_bent:
            return None                       # a part whose sheet names no bend -- silent
        facts = await _bl.ask_section(Path(page))
        if not facts:
            print("[factory] section look: no consistent bent bar drawn by its section here", flush=True)
            return None
        # ONE LEG READ TWICE (two parallel legs one thickness apart): the section's two dimensioned
        # faces, and the face view's own height, decide the legs (`bend_look.reconcile_two_sided`).
        if facts.get("legs_from") == "letter_and_numbers":
            print(f"[factory] section look: its outline could not be traced — built as the letter "
                  f"{facts.get('looks_like')} from the numbers around its section: {facts['legs']}", flush=True)
        elif _bl.parallel_duplicate(facts):
            numbers = await _bl.ask_section_numbers(Path(page), facts)
            face_total = await _bl.ask_face_across(Path(page), facts)
            fixed = _bl.reconcile_two_sided(numbers, facts, face_total=face_total)
            if fixed is not None:
                print(f"[factory] section look: legs {facts['legs']} read twice -> {fixed['legs']} from the "
                      f"section's two faces (face view {face_total})", flush=True)
                facts = fixed
            else:
                print(f"[factory] section look: legs {facts['legs']} look read twice and the section's faces "
                      "do not settle them — building what was read", flush=True)
                facts = {**facts, "legs_doubtful": True}
        # THE HOLES ALONG IT: a second small question, about the face view, asked only once the
        # section is believed (it is told the legs and the length it must fit).
        raw_holes = await _bl.ask_bar_holes_answer(Path(page), facts)
        holes = _bl.clean_bar_holes(raw_holes, facts)
        # When the page says holes are drawn but its reading cannot place them (KS-452's Z: two staggered
        # rows, a count of 12 for 16), the face view is read the other way: cropped at full resolution and
        # stitched with the hole marks its own pixels show (`bar_face`).
        if holes is None and isinstance(raw_holes, dict) and raw_holes.get("has_holes") is True:
            import bar_face as _bf

            if _bf.face_view_enabled():
                stitched = await _bf.holes_from_face_view(
                    Path(page), facts, diameter=_bl._positive(raw_holes.get("hole_diameter_mm")))
                if isinstance(stitched, dict):
                    holes = stitched
                    print(f"[factory] face view: {stitched['count']} hole mark(s) in {len(stitched['rows'])} "
                          f"row(s) from its pixels, placed by the printed chains ({stitched['chain_from']}; "
                          f"the model counted {stitched.get('model_count')})", flush=True)
                else:
                    print(f"[factory] face view: holes not placed — {stitched}", flush=True)
        built = form_bar_from_section(ir_dict, facts, holes=holes)
        said = (f"{' x '.join(f'{v:g}' for v in facts['legs'])} mm section ({facts.get('looks_like')}), "
                f"t{facts['thickness']:g}, {facts['length']:g} mm long from the {facts['length_from']} length")
        if built is None:
            print(f"[factory] section look: {said} is not a bar — keeping the part as read", flush=True)
            return None
        before = parse_sketch_ir(ir_dict)
        after = parse_sketch_ir(built)
        if after.ir is None:
            return None
        errors = lambda r: {i.code for i in r.issues if i.severity == "error"}  # noqa: E731
        v_after = verify_with_reprojection(after.ir, cv_page=page, ocr_text=ocr_text_for_verify or text)
        old = (errors(verify_with_reprojection(before.ir, cv_page=page, ocr_text=ocr_text_for_verify or text))
               if before.ir is not None else set())
        new_errors = errors(v_after) - old - {"reprojection_mismatch"}
        if "bend_geometry" in {i.code for i in v_after.issues} or new_errors:
            print(f"[factory] section look: bar rejected (new errors {sorted(new_errors)})", flush=True)
            return None
        rec = built["metadata"].get("section_read_by_model") or {}
        holes_said = (f"{rec['holes_placed']} hole(s) Ø{holes['diameter']:g} along it ({rec.get('holes_chain_from')})"
                      if rec.get("holes_placed") else (rec.get("holes_refused") or "no holes read"))
        print(f"[factory] section look: bent bar — {said}; {holes_said}", flush=True)
        return built
    except Exception as exc:  # noqa: BLE001 -- a section we cannot read leaves the part as it was
        print(f"[factory] section look skipped: {type(exc).__name__}: {exc}", flush=True)
        return None


def _with_bracket_details(
    built: dict[str, Any], flat_ir: dict[str, Any], *, page: "Path", text: str, facts: dict[str, Any],
    proposed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A bracket plus what its other views show on its legs (``engineering_parser/bracket_details.py``).

    The bend look builds the bracket's section; the rounded free corners of the web, the rounded
    corners of the flange and a hole through the flange are drawn in views the section never reads.
    Each is chosen from the radii and diameters the sheet states and placed by where it is drawn,
    then carried as `ir.SideCut` documents. Only for a flange along the plan's horizontal edge;
    anything it cannot settle is left out, and the bracket stays what it was.
    ``FACTORY_BRACKET_DETAILS=0`` switches it off. Recorded in ``metadata.bracket_details_from_ink``.
    """
    try:
        from engineering_parser.bracket_details import bracket_side_cuts
        from factory_kernel.bend_build import _single_flat_plate
        from factory_kernel.merge import parse_ocr_dimensions
        from factory_kernel.switches import switch_on

        if not switch_on("FACTORY_BRACKET_DETAILS", default=True):
            return built
        found = _single_flat_plate(flat_ir)
        if found is None:
            return built
        rect, extrude = found
        w_mm, h_mm = float(rect.get("width") or 0), float(rect.get("height") or 0)
        t_mm = float(extrude.get("height") or 0)
        dims = parse_ocr_dimensions(text or "")
        radii = [d.value for d in dims if d.kind == "radius" and d.value > 0]
        diameters = [d.value for d in dims if d.kind == "diameter" and d.value > 0]
        # What the model READ off the slanted callouts the OCR misses. Proposals only: each is
        # believed when the page's ink has an arc or a ring of that size where it should be.
        radii += [v for v in (proposed or {}).get("radii", []) if v > 0]
        diameters += [v for v in (proposed or {}).get("diameters", []) if v > 0]
        if not radii and not diameters:
            return built
        numbers = [d.value for d in dims if d.kind == "linear" and d.value > 0]
        numbers += [v for v in (proposed or {}).get("numbers", []) if v > 0]
        cuts, record = bracket_side_cuts(
            Path(page), plan_mm=(w_mm, h_mm), flange_mm=float(facts["flange_height"]), thickness_mm=t_mm,
            radii=radii, diameters=diameters, numbers=numbers,
            flange_along_x=facts.get("runs_along") != "vertical_edge",
        )
        if not cuts:
            print(f"[factory] bracket details: none read ({record}; stated radii {sorted(set(radii))}, "
                  f"diameters {sorted(set(diameters))}, {len(numbers)} numbers)", flush=True)
            return built
        out = dict(built)
        # ADDED to what the plan view already put on the web -- never in place of it.
        out["side_cuts"] = list(built.get("side_cuts") or []) + list(cuts)
        meta = dict(out.get("metadata") or {})
        meta["bracket_details_from_ink"] = record
        out["metadata"] = meta
        if parse_sketch_ir(out).ir is None:
            return built
        print(f"[factory] bracket details: {len(cuts)} cut(s) read from the views {record} "
              f"(stated radii {sorted(set(radii))}, diameters {sorted(set(diameters))}, "
              f"{len(set(numbers))} numbers)", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- details we cannot read leave the bracket as it was
        print(f"[factory] bracket details skipped: {type(exc).__name__}: {exc}", flush=True)
        return built


def _text_inside_crop(
    payload: dict[str, Any], made: Any, page: int, image_path: Path
) -> str:
    """The sheet's OWN text that sits inside one crop, from the whole page's OCR regions.

    A crop is re-read on its own, and that second read can garble what the whole page read
    cleanly: MEASURED 2026-10-21 on a customer sheet, where the strip's title `SS4.5t` came
    back from the crop as `5ら45` while the full-page read had it right. The page's regions
    carry positions, so the text that belongs to a panel is simply the regions inside it --
    never the whole sheet's notes, which would give every panel the first gauge on the sheet.
    """
    try:
        _path, origin_px, crop_px = made
        regions = shift_regions(
            payload.get("regions") or [], origin_px, crop_px,
            units_per_px=units_per_px_for(image_path), page=page,
        )
        return " ".join(
            str(r.get("text") or r.get("content") or "") for r in regions if isinstance(r, dict)
        ).strip()
    except Exception:  # noqa: BLE001 -- a panel with no text of its own keeps what it had
        return ""


async def _split_numbered_stack(
    page_img: Path, index: int, reads: list[tuple[int, Path]], crop_on: dict[Path, Any],
    panel_text: dict[Path, str], payload: dict[str, Any], image_path: Path,
) -> None:
    """Cut a page into the parts its circled numbers label, one above another (`stacked_parts`); replaces the page's
    entry in ``reads`` with one crop per part. Fail-soft: the page stays whole."""
    try:
        from stacked_parts import numbered_stacked_parts, stacked_parts_enabled

        if not stacked_parts_enabled():
            return
        bands, why = await numbered_stacked_parts(Path(page_img))
        print(f"[factory] page {index} numbered parts: {why}", flush=True)
        if len(bands) < 2:
            return
        crops: list[Path] = []
        for n, (top, bottom) in enumerate(bands, start=1):
            made = crop_part(page_img, (0.0, top, 1.0, bottom), part_id=f"p{index}-{n}")
            if made is None:
                return
            crops.append(made[0])
            crop_on[made[0]] = (page_img, made[1])
            panel_text[made[0]] = _text_inside_crop(payload, made, index, image_path)
        reads[-1:] = [(index, c) for c in crops]
        print(f"[factory] page {index} draws {len(crops)} numbered parts one above another — reading each", flush=True)
    except Exception as exc:  # noqa: BLE001 -- a split we cannot make leaves the page whole
        print(f"[factory] page {index} numbered parts skipped: {type(exc).__name__}: {exc}", flush=True)


def _parts_on_page(page_img: Any, looked_parts: int | None = None) -> list[Any]:
    """The peer parts drawn on one page, or none. A split is a HELP, never a gate, so
    a detector that cannot run leaves the page whole rather than failing the job.

    Two ways a page shows several parts: contours of comparable size side by side
    (`detect_parts_on_page`), and a sheet RULED into panels by full-height vertical lines
    (`detect_panels_on_page`) -- the second is the one a sheet of unlike parts takes (a
    a strip, a a strip and a a plate on a customer sheet). A
    panel split is accepted only when the model that LOOKED at the page does not say it
    draws one part (``looked_parts`` of 0 or 1 refuses; no opinion allows it): a rule that
    divides two views of one part must not split it, and a wrong split is unrecoverable
    because every later lane reads the crop."""
    try:
        from engineering_parser.geometry_cv import detect_panels_on_page, detect_parts_on_page

        parts, _notes = detect_parts_on_page(page_img)
        if len(parts or []) >= 2:
            return list(parts)
        if looked_parts is not None and looked_parts <= 1:
            return []
        panels, _pnotes = detect_panels_on_page(page_img)
        return list(panels or [])
    except Exception:  # noqa: BLE001 -- see above
        return []


def parts_drawn_veto_enabled() -> bool:
    """Whether a model's part count may VETO an ink split. **Default off.**

    Off because the corpus does not yet say it should be on: swept over eleven drawings
    and eighteen pages, exactly ONE page splits, so ink false-positives are rare and the
    veto's expected benefit is small -- while its risk is undoing a measured win
    (KS-452 went from three flat rectangles to four parts on the strength of that split).
    Turning it on without a measured run is the same mistake as reading a bare score.
    """
    return os.environ.get("FACTORY_PARTS_DRAWN_VETO", "0").strip().lower() in (
        "1", "on", "true",
    )


def _child_recorder(rec: Any, child_id: str) -> Any:
    """A child part gets its OWN trace, under the parent's, instead of none at all.

    `NullRecorder()` was the right first answer and the wrong long-term one. It was there
    because a child writes the same `StageId`s as its parent into the same
    `{job}/trace/trace.json`, so handing it the parent's recorder would have the last
    child overwrite the document's own trace. The cost was that a multi-part job produced
    **no STAGE trace for any of its parts** -- and those are exactly the jobs that went
    wrong. (Raw model answers were never lost: `recording()` is opened once in the public
    wrapper, so a child's `extraction_record` blobs already land under the parent. What
    was missing is the reasoning between them -- which stage ran, what it read, what it
    decided, how long it took.) Three separate holes in the multi-part branch (a child never offered the
    repair a single-page job gets; a joined document never verified; a joined document
    never repaired) were each found by reading source, one at a time, because there was
    nothing recorded to read.

    So: its own `job_dir`, named with the id the operator already sees in `GET /parts`
    (`page-01`, `page-01b`), which is also the entity prefix `combine_page_irs` assigns.
    A child's trace lands at `{job}/children/page-01/trace/trace.json` and collides with
    nothing.

    Fail-soft in both directions: tracing off, no job dir, or any error making the
    directory returns `NullRecorder()` and the run is exactly as it was.
    """
    try:
        if not getattr(rec, "enabled", False):
            return NullRecorder()
        parent_dir = getattr(rec, "job_dir", None)
        if parent_dir is None:
            return NullRecorder()
        base = Path(parent_dir) / "children" / child_id
        base.mkdir(parents=True, exist_ok=True)
        parent_trace = getattr(rec, "trace", None)
        return TraceRecorder(
            base,
            job_id=f"{getattr(parent_trace, 'job_id', '') or ''}#{child_id}",
            tenant_id=getattr(parent_trace, "tenant_id", None),
            pipeline_sha=getattr(parent_trace, "pipeline_sha", None),
        )
    except Exception:  # noqa: BLE001 -- a trace is a record, never a gate
        return NullRecorder()


def family_from_vision_mode() -> str:
    """`off` (default) · `fill` · `on`. What a LOOK may do to the text's shape family.

    Three states, because they are three different risks and the corpus has measured
    none of them yet:

      off   record the disagreement, change nothing. The default.
      fill  a look may answer only where the text says `UNKNOWN` -- it can never
            contradict a reading, only supply one where there was none.
      on    a look wins any disagreement.

    `UNKNOWN` is not a rare state on the drawings that matter: `classify_part_family`
    falls through to it only when almost no dimensions parse, which is exactly the
    garbled-fax case that motivated asking at all.
    """
    raw = os.environ.get("FACTORY_FAMILY_FROM_VISION", "0").strip().lower()
    if raw in ("1", "on", "true"):
        return "on"
    if raw == "fill":
        return "fill"
    return "off"


def _family_with_vision(
    text_family: Any, looked_family: str | None
) -> tuple[Any, dict[str, Any] | None]:
    """Reconcile the shape family the TEXT inferred with the one a LOOK saw.

    `classify_part_family` decides plate / disk / shaft / bend / tray from OCR STRINGS
    and never looks at the drawing. That is a judgement about shape made without seeing
    the shape, and it is load-bearing: Pipeline A branches on it, so a shaft becomes a
    REVOLVE and a plate an EXTRUDE. Misreading it does not blur a number, it builds the
    wrong kind of solid -- and the repo already carries the scar ("Disk/flange before
    shaft: concentric φ drawings used to become shafts or bends").

    A look is the right instrument for this question in a way it is NOT for position:
    a shaft LOOKS like a shaft, whereas a coordinate has to be measured, and on this
    stack a model's own bbox scored IoU≈0 against known positions. What something IS,
    the model may answer; where it is stays with the deterministic lanes.

    Returns `(family, disagreement)`. The disagreement is recorded whatever the mode --
    that is the point of asking before acting.
    """
    if looked_family is None:
        return text_family, None
    text_value = getattr(text_family, "value", str(text_family))
    if text_value == looked_family:
        return text_family, None
    note = {"text": text_value, "looked": looked_family, "mode": family_from_vision_mode()}
    mode = family_from_vision_mode()
    if mode == "off":
        return text_family, note
    if mode == "fill" and text_value != "unknown":
        return text_family, note
    try:
        from engineering_parser.part_family import PartFamily as _PF

        return _PF(looked_family), note
    except Exception:  # noqa: BLE001 -- an unknown value must never break the job
        return text_family, note


def _document_has_several_parts(
    *, page_count: int, lone_page_parts: int, pages_one_part: bool,
    looked_parts: int | None = None,
) -> bool:
    """Whether this document must be read part by part rather than as one part.

    TWO SEPARATE QUESTIONS were being answered by one flag: does this DOCUMENT's pages
    describe different parts (`pages_are_one_part`), and does this PAGE draw several
    parts (`detect_parts_on_page`)? The second is true or false independently of how
    many pages there are, and the only splitter in the product sat inside
    `if page_count > 1` -- so it could never look at a one-page drawing, which is the
    commonest shape a customer fax takes. A single sheet drawing two plates side by side
    came back as one object (MEASURED 2026-09-14).

    The page-level answer is consulted for a LONE page, where nothing else could ever
    have found it; a multi-page document reaches the splitter through the branch it
    always did.
    """
    if lone_page_parts >= 2:
        # THE MODEL ALREADY LOOKED AT THIS PAGE AND COUNTED. `page_triage` asks for
        # `parts_drawn` on every page and the answer was thrown away, while the split is
        # decided by ink contours and OCR markers alone. That asymmetry matters because a
        # wrong split is UNRECOVERABLE: every lane after this reads the crop, so the model
        # never sees the whole sheet again and can never say "that was one part".
        #
        # The veto is DOWNWARD ONLY and cannot invent a part -- a model saying "three"
        # where the ink found one changes nothing here. It can only withhold a split the
        # ink proposed, and only when the model gave a definite count; no opinion
        # (`None`, a failed or disabled look) leaves the ink's decision exactly as it was.
        # Default OFF until a measured run says otherwise; the disagreement is recorded
        # either way, which is the point of wiring it now.
        if parts_drawn_veto_enabled() and looked_parts is not None and looked_parts <= 1:
            print(
                f"[factory] parts split vetoed: ink found {lone_page_parts}, the model "
                f"that looked says {looked_parts}",
                flush=True,
            )
            return False
        return True
    # `pages_are_one_part` compares pages with each other, so it says nothing useful
    # about a document that has only one.
    return page_count > 1 and not pages_one_part


#: Words that only a screenshot of a program's window carries: its title bar, its buttons,
#: its check boxes. None occurs on a drawing of a part.
_SOFTWARE_SCREEN = re.compile(
    r"Window\s*Title|UI\s*Configuration|OK\s*ボタン|キャンセル|ダイアログ|\bdialog\b|"
    r"チェックボックス|^\s*[-*]\s*\[[ xX]\]\s",
    re.IGNORECASE | re.MULTILINE,
)


def _first_heading(text: str) -> str:
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("#"):
            return s.lstrip("#").strip()
    return ""


def _page_texts_for(
    child_irs: list[tuple[int, dict[str, Any]]], page_texts: list[str] | None
) -> list[str]:
    """Each page's WHOLE text: what its own child read, and the parent's slice of it.

    `_all_page_texts` is the parent's PaddleOCR slice of each page -- NOT the doc-lane
    markdown, which every child page runs for itself and keeps on its own record. MEASURED
    2026-09-25 on a customer sheet: `Window Title` / `OKボタン` were only in the
    children's markdown, so a screen test given `_all_page_texts` saw none of them.
    """
    texts: dict[int, list[str]] = {}
    for i, d in child_irs:
        md = (d or {}).get("metadata") if isinstance((d or {}).get("metadata"), dict) else {}
        t = str((md or {}).get("ocr_text_full") or (md or {}).get("ocr_text") or "")
        if t:
            texts.setdefault(int(i), []).append(t)
    for i, t in enumerate(page_texts or [], start=1):
        if t:
            texts.setdefault(i, []).append(str(t))
    n = max(texts) if texts else 0
    return ["\n".join(texts.get(i, [])) for i in range(1, n + 1)]


def software_screen_pages(page_texts: list[str] | None) -> set[int]:
    """The pages that are screenshots of a program's dialogs, not drawings of a part.

    MEASURED 2026-09-25 on a customer sheet: page 1 draws a a plate; pages 2-4
    are the CAD program's `パターン作図 (Pattern Drawing)` dialog -- the same plate's
    rectangle, its Ø10.3 x 3 at pitch 143, its 17 x 12 slots, typed as parameters. The page
    triage looked, saw shapes and dimensions, and called each a drawing; the join then
    modelled a second 306 x 50, a 10 x 10 block, an obround and a "hole array" extruded as a
    body. A page that shows a window's title, buttons or check boxes is a screen; a page
    that opens with the same heading as a screen is another screen of the same dialog
    (page 4 shows no button in its text).
    """
    texts = list(page_texts or [])
    screens = {i for i, t in enumerate(texts, start=1) if _SOFTWARE_SCREEN.search(t or "")}
    heads = {_first_heading(texts[i - 1]) for i in screens} - {""}
    screens |= {i for i, t in enumerate(texts, start=1) if heads and _first_heading(t) in heads}
    return screens


def _has_body(ir: dict[str, Any] | None) -> bool:
    return any(isinstance(e, dict) for e in ((ir or {}).get("entities") or []))


def _clarify_of_parts(
    parts: list[tuple[int, dict[str, Any], list[dict[str, Any]]]],
) -> list[tuple[int, dict[str, Any]]]:
    """Each part's clarify, by page -- except that of a part that gave no body while another part of its PAGE did
    (a page read as several crops). That part's own clarify is emptied, in its IR too (the join copies an IR's).

    MEASURED 2026-11-27 on normaldrawing_2 with the numbered parts read apart: ⑤ is a pipe described in words under its
    number, `no_entities`; copied into the document, that one code said the whole document had no solid, and four
    read parts shipped no STEP (`needs_clarify`). The join still names it: `parts_without_body` ->
    `part_not_modelled`. A page read whole is its only part, so it keeps every word of its own, as does a page none
    of whose parts gave a body.
    """
    bodied_pages = {i for i, d, _c in parts if _has_body(d)}
    out: list[tuple[int, dict[str, Any]]] = []
    for i, d, own in parts:
        if i in bodied_pages and not _has_body(d):
            if isinstance(d, dict) and d.get("clarify"):
                d["clarify"] = []
            continue
        out.extend((i, c) for c in own)
    return out


def _drop_pages_that_are_not_parts(
    child_irs: list[tuple[int, dict[str, Any]]],
    clarify_by_page: list[tuple[int, dict[str, Any]]],
    page_report: dict[str, Any],
    page_texts: list[str] | None = None,
    looked_screens: set[int] | None = None,
) -> tuple[list[tuple[int, dict[str, Any]]], list[dict[str, Any]], set[int]]:
    """A COVER SHEET IS NOT A MISSING PART.

    When a document's pages state different parts, every page is read as a child, so a
    covering letter comes back with no body -- and its `no_entities` (hard) and "this is
    a business email cover sheet" were copied into the joined document, which then could
    not reach ready, while `part_not_modelled` named the letter as a part absent from the
    model. MEASURED 2026-09-24 on 570-260302-4566-YK (rk01): page 1 is the email,
    `kind: document`, `drawing_pages: [2]`.

    A page the report does not call a drawing AND that gave no body is left out of the
    join, with its clarify; one that did give a body (an order form with a sketch on it)
    stays. Only while another page still gives a body: a document in which no page
    modelled anything keeps every page's own account of why.
    """
    kinds = {
        int(p.get("page") or 0): str(p.get("kind") or "")
        for p in (page_report or {}).get("pages") or [] if isinstance(p, dict)
    }
    bodied = {
        i for i, d in child_irs
        if any(isinstance(e, dict) for e in ((d or {}).get("entities") or []))
    }
    screens = software_screen_pages(page_texts) | set(looked_screens or ())
    not_parts = {
        i for i, _ in child_irs
        if (kinds.get(i, "drawing") != "drawing" and i not in bodied) or i in screens
    }
    # Only while a page that is NOT being dropped still gives a body.
    if not (bodied - not_parts):
        not_parts = set()
    kept = [(i, d) for i, d in child_irs if i not in not_parts]
    clarify = [c for i, c in clarify_by_page if i not in not_parts]
    return kept, clarify, not_parts


def _several_parts_note(
    *, page_count: int, part_count: int, modelled: str
) -> dict[str, Any]:
    """The clarify that tells the operator why the model holds several parts.

    A one-page sheet used to be told "this document's 1 pages describe different parts",
    which is not true of it -- the SHEET draws several. Same fact, named after whichever
    thing actually carries the parts.
    """
    if page_count <= 1:
        return {
            "code": "pages_modelled",
            "message_en": (
                f"This sheet draws {part_count} separate parts, so each was read on its "
                f"own and placed side by side ({modelled}). Select one to extract it "
                "alone, or split into separate jobs."
            ),
            "message_ja": (
                f"この図面には{part_count}個の別部品が描かれています。"
                f"それぞれを個別に読み取り、横に並べました（{modelled}）。"
                "1つだけ必要な場合は選択して再実行するか、部品ごとに分割してください。"
            ),
        }
    return {
        "code": "pages_modelled",
        "message_en": (
            f"This document's {page_count} pages describe different parts, "
            f"so each page was modelled on its own and placed side by side ({modelled}). "
            "Select one page to extract it alone, or split into separate jobs."
        ),
        "message_ja": (
            f"この文書の{page_count}ページはそれぞれ異なる部品です。"
            f"各ページを個別に読み取り、横に並べました（{modelled}）。"
            "1ページだけ必要な場合は選択して再実行するか、部品ごとに分割してください。"
        ),
    }


def _label_parts_from_pages(
    parts: list[dict[str, Any]] | None,
    page_parts: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Give each MODELLED part the page-level label of the page it came off.

    Two lists describe the same document and each knows something the other does not.
    `combine_page_irs` returns one entry per part, with the distinct ids the picker needs;
    `parts_from_pages` returns one per page, carrying the label the operator actually
    reads (`p1 145 × 74`) and the excerpt that tells two pages apart.

    The join used to take the second wholesale -- `combined["parts"] = page_parts` -- so a
    four-part model shipped a three-entry picker and page 1's second plate had no entry at
    all. MEASURED 2026-09-14 on 452-260702-100-KS-452.

    A page drawing several parts numbers ALL of them, never just the later ones: an
    unnumbered entry beside a numbered one reads as the whole sheet rather than as the
    first part on it.
    """
    if not parts:
        return list(page_parts or [])
    by_page: dict[int, dict[str, Any]] = {}
    for entry in page_parts or []:
        try:
            by_page[int(entry.get("page"))] = entry
        except (TypeError, ValueError):
            continue
    counts: dict[int, int] = {}
    for part in parts:
        try:
            counts[int(part.get("page"))] = counts.get(int(part.get("page")), 0) + 1
        except (TypeError, ValueError):
            continue
    seen: dict[int, int] = {}
    out: list[dict[str, Any]] = []
    for part in parts:
        entry = dict(part)
        try:
            page = int(entry.get("page"))
        except (TypeError, ValueError):
            out.append(entry)
            continue
        source = by_page.get(page)
        nth = seen.get(page, 0)
        seen[page] = nth + 1
        if source is not None:
            label = str(source.get("label") or entry.get("label") or "")
            if counts.get(page, 0) > 1:
                label = f"{label} #{nth + 1}"
            entry["label"] = label
            entry["ocr_excerpt"] = source.get("ocr_excerpt") or entry.get("ocr_excerpt") or ""
        out.append(entry)
    return out


def _bodies_in(ir_dict: dict[str, Any]) -> int:
    """How many separate parts a joined IR carries.

    A joined document's bodies are its top-level profiles -- what `keep_all_bodies` keeps
    and what `/parts` offers the operator. Counted so a repair can be refused for costing
    one, which no single-part route ever has to think about.
    """
    ents = ir_dict.get("entities")
    return len(ents) if isinstance(ents, list) else 0


def _repair_joined_document(
    combined: dict[str, Any], ir: Any, report: Any, *, ocr_text: str
) -> tuple[dict[str, Any], Any, Any] | None:
    """Offer a joined document the repair every single-part job already gets.

    A DOCUMENT THAT IS JUDGED AND NEVER HELPED IS A DOCUMENT NOBODY FIXED. Last session
    closed the hole where a join shipped with no `verify_report` at all; it stamped the
    report and stopped there. So the joined IR was the one geometry in this pipeline that
    could be told exactly what was wrong with it and never offered an operator that fixes
    it -- `repair_unbuildable_geometry` is reached from the Mechanical Review stage and
    from `finalize_verified`, and a join returns through neither.

    MEASURED 2026-09-15, and every code is one the loop already answers:
      * `182-260302-NAM` shipped **0.0 and no solid** on `path_geometry_invalid` -- one arc
        claiming R5 across a 40 mm chord -- while `arc_to_chord`, written for exactly that
        and correctly gated on exactly that code, sat unreached.
      * `452-260702-100-KS-452` shipped 0.0 carrying `dimension_mismatch`,
        `feature_count_underfit` and `bend_geometry` -- whose answers are `dimension_match`,
        `perimeter_holes` and `bend_l_profile`.
    Ninth recorded instance of an operator that is registered and cannot be reached.

    A REPAIR MAY NOT COST A BODY, which is the one rule a join needs and a single part
    never does. The operators were written for ONE part: `hole_count` fills a plate,
    `bend_l_profile` returns a complete IR built from the merged one. Turned loose on four
    parts laid out side by side, the cheapest way to satisfy a complaint about part three
    is to stop having part three, and `repair_verifies_better` would not notice because the
    score goes up. So the body count is checked directly and a repair that reduces it is
    refused however well it verifies -- the same reasoning that stops
    `_keep_the_better_read` swapping a joined document for one child's plate.

    Returns ``None`` when there is nothing to repair or the repair did not earn its place,
    so a document that was already right is untouched and one beyond help still ships.
    """
    try:
        before = _bodies_in(combined)
        out = repair_unbuildable_geometry(ir, report, ocr_text=ocr_text, cv_page=None)
        if out is None:
            return None
        fixed_ir, fresh = out
        fixed = fixed_ir.model_dump(mode="json")
        if _bodies_in(fixed) < before:
            return None                     # a part was deleted to satisfy a complaint
        # The join's metadata is the document's own record -- `keep_all_bodies`,
        # `pages_modelled`, the per-page `ocr_text`, the page report. The repair works on
        # geometry and has no way to know any of that, so the document's own metadata is
        # carried over rather than taken from the repaired copy.
        meta = combined.get("metadata")
        if isinstance(meta, dict):
            merged = dict(meta)
            repaired_meta = fixed.get("metadata")
            if isinstance(repaired_meta, dict):
                for k, v in repaired_meta.items():
                    merged.setdefault(k, v)
            merged["joined_document_repaired"] = True
            fixed["metadata"] = merged
        reparsed = parse_sketch_ir(fixed)
        if reparsed.ir is None:
            return None
        return fixed, reparsed, fresh
    except Exception:  # noqa: BLE001 -- a repair is a help, never a gate
        return None


def _verify_joined_document(combined: dict[str, Any]) -> dict[str, Any]:
    """Judge a joined multi-part document and stamp the report that judged it.

    A DOCUMENT THAT SHIPS UNVERIFIED IS A DOCUMENT NOBODY CHECKED. Every single-part
    exit from this pipeline stamps `metadata.verify_report`; the multi-page join did
    not, so the drawings that most need checking -- several parts, several gauges --
    were the ones that arrived with no report at all. `errors: none` on those jobs never
    meant "nothing wrong"; it meant nobody looked.

    MEASURED 2026-09-14 on 452-260702-100-KS-452: `verify_report present: False`,
    `score: None`. Asked directly, the same joined IR answers at once -- `~18 holes
    called out, 2 modelled` (hard) and three dimensions that do not match geometry --
    which is exactly what the operator was owed and did not get.

    THE REPORT MUST BE THE ONE THAT JUDGED THE GEOMETRY, so this runs LAST, on the
    joined IR, after the holes are laid out. Each child page was verified inside its own
    run, but `_repair_child_page` reforms it afterwards and `normalize_holes_in_plate`
    moves the holes again after the join: every child report is stale by the time the
    document exists, in both directions.

    Judged against the document's OWN RECORDED text -- the per-page join in
    `metadata.ocr_text` -- so a report citing "~18 holes" can be checked against the
    text stored beside it rather than against something the reader saw once.

    No re-projection: there is no single page to project four parts back onto, and
    `VerifyReport.reprojection` documents `None` as meaning "never projected", which is
    the honest answer here rather than a silent pass.
    """
    parsed = parse_sketch_ir(combined)
    if parsed.ir is None:
        return combined                    # always-emit: ship it, uncheckable as it is
    meta = combined.get("metadata")
    # The whole of every page's text when the join carries it -- the same text the
    # commit-point verify reads, so the two judge the document alike (audit A5).
    text = (
        str(meta.get("ocr_text_full") or meta.get("ocr_text") or "")
        if isinstance(meta, dict) else ""
    )
    report = verify_sketch_ir(parsed.ir, ocr_text=text)
    repaired = _repair_joined_document(combined, parsed.ir, report, ocr_text=text)
    if repaired is not None:
        combined, parsed, report = repaired
    combined.setdefault("metadata", {})
    if isinstance(combined["metadata"], dict):
        combined["metadata"]["verify_report"] = report.to_dict()
    if not report.ok:
        # Written down where it is read: a report on the record that never reaches the
        # worklist leaves the operator looking at a clean screen.
        combined = _clarify_from_verify(combined, report.to_dict())
    return combined


def _page_texts_from_ocr(ocr_text: str, page_count: int) -> list[str]:
    if not ocr_text:
        return [""] * page_count
    parts = re.split(r"<PAGE>\s*", ocr_text, flags=re.IGNORECASE)
    if len(parts) >= page_count:
        return [p.strip() for p in parts[:page_count]]
    return [ocr_text] * page_count


async def _page_extents(pages: list[Path]) -> list[tuple[float, ...] | None]:
    """Each page's overall size, read by the vision lane. ``None`` where it could not.

    A FOCUSED read, not a whole SketchIR. Measured 2026-09-07,
    `extract_sketch_ir_qwen9b` returns no entities at all on easy_drawing_1's first page —
    the page this decision turns on — while the focused extent question reads it as
    80 x 80 and its sibling as 72 x 54, and was exact on all seven customer pages. Asked
    for a graph the model has many ways to produce something the schema rejects; asked
    for two numbers it answers two numbers.
    """
    from page_extents import read_page_extents

    try:
        return await read_page_extents(list(pages))
    except Exception:  # noqa: BLE001
        return [None] * len(pages)


#: The per-page record, handed from the pipeline body to the ONE public entry point.
#: `_run_factory_fugu_pipeline` has many exit points and the ones that SUCCEED return
#: early from Pipeline A, so stamping "at the end" reached only the jobs that failed.
#: Measured 2026-09-11, three times: via `source_pages` (stub path only), at the tail
#: (never reached when Pipeline A is ready), and on the two Pipeline A returns (a third
#: path, the CV/bolt repair, still missed it). A ContextVar is set once in the body and
#: read once in the wrapper, so a new exit point cannot silently drop the record.
#: Set inside the same task, so the wrapper's `await` sees it.
_PAGE_REPORT: ContextVar[dict[str, Any] | None] = ContextVar(
    "factory_page_report", default=None
)

#: Pipeline A's reading, handed to whichever exit finalizes the job. Same reason as the
#: record above, and the same mistake made again: the keep-the-better-read guard was
#: first wired into the branch that assembles a successful VLM read, and
#: 596-260702-3147-BIN does not take that branch -- `[GUARD]` never printed once. Six
#: call sites reach `finalize_verified`, so that is where the question gets asked, and a
#: ContextVar is how it gets there without threading `pa` through all of them.
#: SEVENTH recorded instance of an operator that exists and cannot be reached.
_PIPELINE_A: ContextVar[Any | None] = ContextVar("factory_pipeline_a", default=None)


def _keep_the_better_read(result: Any) -> Any:
    """Swap in Pipeline A's reading when the one that shipped does not verify and A's does.

    ASKED IN THE WRAPPER, because that is the only place every exit passes through. It
    was wired first into the branch that assembles a successful VLM read and then into
    `finalize_verified`, whose own docstring claims "every route returns through here" --
    and 596-260702-3147-BIN reaches NEITHER. A print at the top of `finalize_verified`
    did not fire once for that drawing. This is the same reason `_stamp_page_report` is
    here and not inside the body, and the eighth recorded instance of an operator that
    exists and cannot be reached.

    A JOINED DOCUMENT IS NEVER SWAPPED. The child pages of a multi-part sheet call the
    INNER function, so each publishes its own reading and the contextvar ends the loop
    holding the LAST CHILD's. Comparing a four-part document against one child's plate
    and preferring the plate would delete three parts to fix a verify score.

    CLEAN, NOT MERELY BETTER, as everywhere else: a shipped read that verifies is never
    replaced, whatever the scores; Pipeline A wins only when the shipped read fails and
    its own passes. Judged on the record -- the text each IR carries -- so the comparison
    can be repeated from the job afterwards.
    """
    pa = _PIPELINE_A.get()
    if pa is None or getattr(pa, "validation", None) is None:
        return result
    a_ir = pa.validation.ir
    shipped = getattr(result, "ir", None)
    if a_ir is None or not a_ir.entities or shipped is None or shipped is a_ir:
        return result
    meta = shipped.metadata if isinstance(shipped.metadata, dict) else {}
    if meta.get("keep_all_bodies") or meta.get("pages_modelled"):
        return result                  # a joined document; see above
    try:
        text = str(meta.get("ocr_text") or "")
        theirs = verify_sketch_ir(shipped, ocr_text=text)
        if theirs.ok:
            return result
        ours = verify_sketch_ir(a_ir, ocr_text=text)
        # CLEAN IS NOT THE ONLY BAR, and demanding it cost a whole drawing.
        #
        # MEASURED 2026-09-15 on 7098-TN. Its doc lane had been looping, so the drawing
        # ran on 187 characters and the VLM came back DEGRADED -- the older guard kept
        # Pipeline A's read and it shipped at 0.65. Restoring the text (the loop retry)
        # made the model healthy, so this guard became the only thing standing between
        # the operator and its answer: the trace records both reads against the SAME
        # text, Pipeline A at **0.65** and the vision model at **0.0**, and the 0.0 one
        # shipped -- because A's carries `synthetic_dimension` and is therefore not
        # `ok`. "Much better but not perfect" lost to "catastrophic". A's outline is a
        # 6-point polygon that CORROBORATES the CV silhouette; the model's is a 9-segment
        # path that does not (`cv_corroborated` True -> False on identical CV data), with
        # its holes off the plate.
        #
        # So the second bar is the rule this repo already uses to judge one reading
        # against another: `repair_verifies_better` -- higher score, or strictly retiring
        # a problem while introducing nothing it did not declare.
        #
        # A SCORE COMPARISON IS LEGITIMATE HERE and is not the trap of L-018. That lesson
        # is about comparing scores from DIFFERENT RUNS, where one read less and so had
        # less to contradict it. These two are verified against the same `ocr_text`, in
        # the same run, so the yield is identical and the comparison is apples to apples.
        if not (ours.ok or repair_verifies_better(theirs, ours, pa.validation.clarify)):
            return result
        out = a_ir.model_dump()
        out.setdefault("metadata", {})
        if isinstance(out["metadata"], dict):
            out["metadata"]["verify_report"] = ours.to_dict()
            out["metadata"]["kept_pipeline_a_over_vision"] = True
        parsed = parse_sketch_ir(out)
        if parsed.ir is None:
            return result
        print(
            "[factory] the read that shipped does not verify — keeping Pipeline A's "
            f"(confidence {getattr(pa, 'confidence', 0.0):.2f})",
            flush=True,
        )
        return parsed
    except Exception:  # noqa: BLE001 -- a comparison that cannot be made changes nothing
        return result


#: Observations the run made about ITSELF -- two readers disagreeing, a switch that could
#: have acted and did not. They exist to be read back after a corpus run, so they have to
#: survive to `ir.metadata` on EVERY exit, which `source_pages` does not.
_OBSERVED: ContextVar[dict[str, Any] | None] = ContextVar(
    "factory_observed", default=None
)


def _observe(key: str, value: Any) -> None:
    """Record something the run noticed, for the job record.

    MEASURED 2026-09-15: `parts_disagreement` and `family_disagreement` were written into
    `source_pages`, which is the obvious place and reaches nothing on a single-page job --
    `source_pages` is `None` on `ir.metadata` for 6 of the 9 corpus drawings, surviving
    only on the multi-page path. A whole sweep recorded no disagreement data at all, and
    it read as "the two readers agree everywhere" rather than as "nobody wrote it down".

    Same failure and same fix as the page report itself, whose own comment records three
    attempts before a ContextVar set in the body and read once in the wrapper worked.
    Third instance of a record that is built correctly and lands nowhere.
    """
    try:
        current = dict(_OBSERVED.get() or {})
        current[key] = value
        _OBSERVED.set(current)
    except Exception:  # noqa: BLE001 -- a record is never worth failing a job for
        pass


def _stamp_observations(result: Any) -> Any:
    """Attach what the run noticed to whatever it returned."""
    observed = _OBSERVED.get()
    if not observed:
        return result
    try:
        ir = getattr(result, "ir", None)
        if ir is not None and isinstance(getattr(ir, "metadata", None), dict):
            for key, value in observed.items():
                ir.metadata.setdefault(key, value)
    except Exception:  # noqa: BLE001
        pass
    return result


#: Which part of a multi-part sheet this run modelled, and whether a human chose it.
#: `_stamp_part_scope` ran on two exits only (the main route and the degraded merge), so
#: the better-read swap, the grounded and degenerate Pipeline A routes and the OCR
#: fallback shipped an AUTOSELECTED part with no flag and an empty part list (audit
#: 2026-09-24, G1). Same fix as the page report: set once in the body, stamped once in
#: the wrapper, which every exit passes.
_PART_SCOPE: ContextVar[dict[str, Any] | None] = ContextVar(
    "factory_part_scope", default=None
)


def _stamp_part_scope_everywhere(result: Any) -> Any:
    """Put the run's part scope on whatever it returned, whichever exit that was.

    Not on a joined document: its children call the inner function too, so the variable
    ends the loop holding the LAST child's scope, and a join describes every part.
    """
    scope = _PART_SCOPE.get()
    if not scope or not scope.get("catalog"):
        return result
    try:
        ir = getattr(result, "ir", None)
        meta = getattr(ir, "metadata", None)
        if ir is None or not isinstance(meta, dict):
            return result
        if meta.get("keep_all_bodies") or meta.get("pages_modelled"):
            return result
        from factory_kernel.ir import PartCandidate

        if not ir.parts:
            parts = []
            for p in scope["catalog"]:
                try:
                    parts.append(PartCandidate.model_validate(p))
                except Exception:  # noqa: BLE001 -- one malformed entry is not the list
                    continue
            ir.parts = parts
        selected = scope.get("selected")
        if selected and ir.selected_part_id is None and any(p.id == selected for p in ir.parts):
            ir.selected_part_id = selected
        meta.setdefault("selected_part_id", selected)
        meta["part_count"] = len(scope["catalog"])
        autoselected = bool(scope.get("autoselected"))
        # True wins: an exit that wrote False (the OCR fallback did, explicitly) did not
        # know the part was chosen by the pipeline. The note itself is re-derived from
        # this flag at the API commit point (standing_notes).
        meta["multi_part_autoselected"] = autoselected or bool(meta.get("multi_part_autoselected"))
        meta["part_selected_by"] = "pipeline" if meta["multi_part_autoselected"] else "operator"
        if scope.get("whole_page"):
            meta["part_scope"] = "whole_page"
    except Exception:  # noqa: BLE001 -- a record is never worth failing a job for
        pass
    return result


def _stamp_page_report(result: Any) -> Any:
    """Attach the per-page record to whatever the pipeline returned."""
    report = _PAGE_REPORT.get()
    if not report:
        return result
    try:
        ir = getattr(result, "ir", None)
        if ir is not None and isinstance(getattr(ir, "metadata", None), dict):
            ir.metadata["page_report"] = report
    except Exception:  # noqa: BLE001 — a record is never worth failing a job for
        pass
    return result


def _page_texts(payload: dict[str, Any], ocr_text: str, page_count: int) -> list[str]:
    """One text per page, from the REGIONS when they carry page numbers.

    `_page_texts_from_ocr` splits on `<PAGE>` markers and, when there are none, hands the
    WHOLE document back once per page. For scoring which page carries the most drawing
    that is merely unhelpful; for asking whether two pages describe the same part it is
    fatal, because identical texts always agree. The direct-OCR rescue path emits no
    markers — measured 2026-09-07, easy_drawing_1 reached the page check with both pages
    holding the full document's text, so a six-part quotation never split.

    The regions do carry a page number (`direct OCR rescue: ... (2 page(s))`), so they are
    the better source; the marker split stays as the fallback.
    """
    regions = payload.get("regions") or []
    by_page: dict[int, list[str]] = {}
    for r in regions:
        if not isinstance(r, dict):
            continue
        # The /ingest contract spells these `content` and `page_number`; the direct-OCR
        # rescue path writes `text` and `page`. Reading only one pair meant EVERY ingest
        # region was skipped, `by_page` stayed empty, and this fell through to the
        # whole-document fallback — so all nine pages of a 9-page RFQ came back byte
        # identical (13806 chars each, measured 2026-09-11) and "which page is a
        # different part" could never be answered, because identical texts always agree.
        # Same defect as arc_relief reading chunk["content"] where the writer put
        # chunk["text"]: two spellings of one field, and the lane silently reads nothing.
        text = str(r.get("content") or r.get("text") or "").strip()
        if not text:
            continue
        try:
            page = int(r.get("page_number") or r.get("page") or 1)
        except (TypeError, ValueError):
            page = 1
        by_page.setdefault(page, []).append(text)
    if len(by_page) >= 2:
        return [" ".join(by_page.get(i + 1, [])) for i in range(page_count)]
    return _page_texts_from_ocr(ocr_text, page_count)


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
) -> dict[str, Any]:
    """Attach CAD-J reflection + QA output bundle to job IR metadata."""
    if not cad_j_enabled():
        return ir_dict
    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    vr = meta.get("verify_report") if isinstance(meta.get("verify_report"), dict) else {}
    task_plan = meta.get("drawing_task_plan") if isinstance(meta.get("drawing_task_plan"), dict) else None
    conf = float(meta.get("confidence") or vr.get("score") or 0)
    reflection = build_cad_j_reflection(
        ocr_text=ocr_text,
        part_family=str(vr.get("part_family") or (plan.part_family if plan else "unknown")),
        units=str(ir_dict.get("units") or "mm"),
        primary_view=str(ir_dict.get("view") or "unknown"),
        annotations=list(ir_dict.get("annotations") or []),
        task_plan_meta=task_plan,
        confidence=conf,
        verify_ok=vr.get("ok") if vr else None,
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
            from qa_review import qa_answered

            # Only a QA that ANSWERED can call the model consistent. An outage stays
            # fail-soft -- "a flaky QA call can never block a good part" -- but the
            # record says it did not run (audit 2026-09-24, A8).
            ir_dict["metadata"]["qa_reverify"] = (
                {"consistent": True, "count": 0} if qa_answered()
                else {"consistent": None, "unavailable": True}
            )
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
            ir_dict["metadata"]["qa_reverify"] = {
                "consistent": False, "unavailable": True, "required": True,
            }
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


def _ocr_that_sizes_named_holes(ocr_text: str, extra: str) -> str:
    """The page that named the holes owns their diameter.

    Concatenating the whole FAX in front of a page's OCR made page 3 of
    Metalman 452-260702 inherit page 1's ``穴は 13φ`` (Ø13 on a ``5φ穴`` bar).
    When this page itself states a bore, that text wins.
    """
    from factory_kernel.hole_pattern import parse_hole_pattern

    page = (extra or "").strip()
    if page and parse_hole_pattern(page).diameter:
        return page
    return f"{ocr_text}\n{page}".strip() if page else (ocr_text or "")


async def _fill_holes_the_model_named(
    vision_result: ValidationResult,
    *,
    ocr_text: str,
    payload: dict[str, Any],
    page: Path | None,
) -> tuple[ValidationResult, str, dict[str, Any]]:
    """Create the holes the VLM dimensioned and never declared.

    Measured 2026-09-13 on Metalman FAX 452-260702: Qwen named ``h1``..``h9`` and
    left ``features: []``. Ingest of the mail-sheet header had no ``穴は 13φ``, so
    the first normalize could not size them. A second pass with the page's own
    OCR (direct, fail-soft) is what actually puts the bores on the solid.
    """
    if vision_result.ir is None:
        return vision_result, ocr_text, payload
    dumped = vision_result.ir.model_dump()
    if not _dangling_hole_ids(dumped):
        return vision_result, ocr_text, payload
    repaired = _normalize_vision_ir(dumped, ocr_text=ocr_text)
    if not _dangling_hole_ids(repaired):
        parsed = parse_sketch_ir(repaired)
        if parsed.ir is not None:
            return parsed, ocr_text, payload
    extra = ""
    if page is not None:
        extra = await direct_ocr_text(page)
        if not (extra or "").strip():
            md, _lane = await hybrid_doc_markdown(page, vision_pages=[page])
            extra = md or ""
    if not (extra or "").strip():
        parsed = parse_sketch_ir(repaired)
        return (parsed if parsed.ir is not None else vision_result), ocr_text, payload
    sizing = _ocr_that_sizes_named_holes(ocr_text, extra)
    ocr_text = f"{ocr_text}\n{extra}".strip()
    payload = enrich_payload_with_doc_md(payload, extra, "direct_ocr")
    repaired = _normalize_vision_ir(dumped, ocr_text=sizing)
    parsed = parse_sketch_ir(repaired)
    if parsed.ir is not None:
        # Said as it happened: this line used to report every id it TRIED as filled. MEASURED 2026-11-26 on
        # normaldrawing_2 part ①: "filled (9 ids)" with no hole made, the page's `φ8.2穴` OCR'd as `5$827`.
        named = len(_dangling_hole_ids(dumped))
        filled = named - len(_dangling_hole_ids(repaired))
        print(
            f"[factory] named holes filled from page OCR: {filled} of {named} ids"
            + ("" if filled else " (the page's OCR states no size for them)"),
            flush=True,
        )
        return parsed, ocr_text, payload
    return vision_result, ocr_text, payload


def _pipeline_a_grounded(pa: "PipelineAResult | None") -> Any | None:
    """Pipeline A's IR when its plate extent came from evidence rather than a guess.

    Pipeline A is a candidate kept beside the vision read. It is never a reason to skip
    the model. When the VLM then fails, a grounded Pipeline A extent is still the better
    outline: measured in the container, 2026-09-06, normaldrawing_1 — the outline's own
    dimension bands give 1150 x 550 (what the sheet states) and the degraded lane
    returned 576 x 551 (the R576 and R551 radii from the largest-two-linears fallback).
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


def _pipeline_a_outverifies(
    pa: "PipelineAResult | None", vision_ir: Any, *, cv_page: Path | None, ocr_text: str
) -> Any | None:
    """Pipeline A's IR when it VERIFIES better than what a degraded VLM read produced.

    `_pipeline_a_grounded` keeps Pipeline A's read over a degraded VLM only when its
    extent was positioned by the ink -- a deliberate, narrow rule, because a contour
    outline is wrong often enough to matter. This asks a different question of the
    same two readings: not where each came from, but what the verifier makes of each.
    A reading that verifies clean is not made worse by having come from a contour.

    MEASURED 2026-09-13 on 590-260625-9253-MH: Pipeline A read a a plate
    with its slot at (20, 30), verify 1.0, parity 1.0. Its confidence was 0.58 and two
    of its notes were hard, so the VLM was called; the VLM saw no features and
    proposed 50 x 50 x 12, verify 0.0 with four errors -- and because the contour lane
    had found the outline, `_pipeline_a_grounded` declined, and the worse reading
    replaced the better one wholesale. Same all-or-nothing mistake as the repair rule:
    judging by lane instead of by the record.

    Judged with `repair_verifies_better`, which already encodes "better": ok, or a
    higher score, or a fault retired with nothing undeclared introduced.
    """
    if pa is None or pa.validation.ir is None or not pa.validation.ir.entities:
        return None
    try:
        if vision_ir is None:
            ours = verify_with_reprojection(pa.validation.ir, cv_page=cv_page, ocr_text=ocr_text)
            return pa.validation.ir if ours.ok else None
        # The SAME verifier, the SAME flags, for both. `vision_degraded` marks the lane,
        # not the geometry, and passing it for one side only would make the other
        # side better by construction.
        theirs = verify_with_reprojection(vision_ir, cv_page=cv_page, ocr_text=ocr_text)
        ours = verify_with_reprojection(pa.validation.ir, cv_page=cv_page, ocr_text=ocr_text)
    except Exception:  # noqa: BLE001 -- a reading that cannot be verified cannot win here
        return None
    # CLEAN, NOT MERELY BETTER. `theirs` is the VLM's RAW read; the route it is on
    # goes on to apply the CV holes, the slot fit and the bolt repair, and a degraded
    # raw read often ends well. Pipeline A's read is finished. Judging the two by
    # score therefore compares a finished mediocre read with an unfinished poor one --
    # MEASURED 2026-09-13: a customer sheet (three slots, three holes, 0.9) fell to 0.0 with no
    # features and NGN (eight holes, 1.0) to 0.2 with five 0.3 mm phantoms, each
    # replaced by a Pipeline A read that scored higher than a raw VLM read and lower
    # than what that read would have become. So Pipeline A wins only when the
    # verifier passes it outright: a clean read is finished on any route.
    if ours.ok and not theirs.ok:
        return pa.validation.ir
    return None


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
    _PAGE_REPORT.set(None)
    _OBSERVED.set(None)
    _PIPELINE_A.set(None)
    _PART_SCOPE.set(None)
    with recording(getattr(rec, "job_dir", None)):
        _result = _keep_the_better_read(await _run_factory_fugu_pipeline(
            image_path,
            tenant_id=tenant_id,
            product=product,
            ingest_url=ingest_url,
            vision_images=vision_images,
            source_name=source_name,
            selected_part_id=selected_part_id,
            rec=rec,
        ))
        _result = await _bend_result(_result, page=(vision_images[0] if vision_images else image_path))
        return _stamp_observations(_stamp_page_report(_stamp_part_scope_everywhere(_result)))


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
    sheet_text: str = "",
) -> ValidationResult:
    # The raster §6 compares the solid against. Chosen once; the mask itself is built
    # lazily, and only after the gates below have decided there is a part to check.
    cv_page: Path | None = _cv_detect_page(image_path, vision_images)
    ocr_path = ocr_source_path(image_path, vision_images)

    def _read_ocr(p: dict[str, Any]) -> str:
        """What this image says, plus what its SHEET says.

        A crop of one part carries that part's own dimension chains and none of the
        page's standing notes -- the material, the gauge, the hole size -- because
        those are written once, off to the side, for every part on the sheet.
        MEASURED 2026-09-14 on 452-260702-100-KS-452 page 1: `穴は13φ` sits above both
        plates, outside either crop, and splitting the page took the hole size away
        from both of them. `sheet_text` is empty for anything that is not a crop, so
        a whole page reads exactly as it did.
        """
        own = ocr_text_from_ingest(p)
        if not sheet_text.strip():
            return own
        return SHEET_NOTE_JOIN.join(
            x for x in (own, SHEET_NOTE_MARK + sheet_text) if x.strip()
        )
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

        # Ingest-first. PixelRAG/Qwen doc fusion is DEFERRED until OCR is sparse
        # or Pipeline A underfits.
        ocr_text = _read_ocr(payload)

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
                ocr_text = _read_ocr(payload)
        # NOBODY THERE TO READ IT is not "could not be read". The OCR, the document lane
        # and the vision model sit behind a tunnel to the GPU box, and when it drops every
        # upload comes back with nothing on any page. That was reported below as
        # `source_pages_unread` + `no_entities` -- a verdict on the DRAWING for what was an
        # outage of the PLANE -- and the operator read it as the reader being wrong
        # (MEASURED 2026-09-11: a four-page PDF that reads 306 x 50 with six holes once the
        # tunnel is back was shown as a drawing with no geometry). So when NOTHING was
        # read, ask the services; if any is down, wait a bounded while for it -- the tunnel
        # self-heals in minutes -- read again, and if it is still down say THAT.
        plane_down: list[str] = []
        plane_waited = 0.0
        if not (ocr_text or "").strip():
            plane_down = await services_down()
            if plane_down or is_infrastructure_code(ingest_error or ""):
                print(
                    f"[factory] reading plane: {plane_down or ['ingest']} not answering; "
                    "waiting for it before judging the drawing",
                    flush=True,
                )
                plane_down, plane_waited = await wait_for_reading_plane()
                if not plane_down:
                    try:
                        payload = await ingest_sketch(
                            ocr_path, tenant_id=tenant_id, product=product, ingest_url=ingest_url
                        )
                        ingest_error = None
                    except Exception as exc:  # noqa: BLE001
                        ingest_error = str(exc)
                    ocr_text = _read_ocr(payload)
                    if ingest_read_is_empty(payload):
                        direct, direct_regions = await ocr_pages_direct_detail(
                            vision_images or [image_path]
                        )
                        if direct.strip():
                            payload = enrich_payload_with_doc_md(payload, direct, "direct_ocr")
                            payload = enrich_payload_with_regions(payload, direct_regions)
                            ocr_text = _read_ocr(payload)
                    if not (ocr_text or "").strip() and ingest_error:
                        plane_down = ["ingest"]
                st.note(
                    f"Reading plane probe: {', '.join(plane_down) or 'every service answered'} "
                    f"after {plane_waited:.0f} s; {len(ocr_text or '')} chars read on retry.",
                    ja=f"読み取りサービス確認: {plane_waited:.0f} 秒待機、再読取 {len(ocr_text or '')} 文字。",
                    kind="derivation",
                )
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
            # which is empty whenever the run failed before committing an IR —
            # i.e. the dual path silently skipped exactly the drawings worth analysing.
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
        if unread_pages and plane_down and not read_pages:
            names = ", ".join(plane_down)
            source_pages["service_unavailable"] = {
                "services": list(plane_down), "waited_s": round(plane_waited),
            }
            st.set_status(StageStatus.BLOCKED)
            st.warn(
                "service_unavailable", severity="error",
                en=(
                    f"The reading services did not answer ({names}) for {plane_waited:.0f} s; "
                    "nothing on the drawing was read. Retry once they are back."
                ),
                ja=(
                    f"読み取りサービス（{names}）が {plane_waited:.0f} 秒間応答せず、"
                    "図面を読み取れませんでした。復旧後に再実行してください。"
                ),
            )
            st.uncertain(
                "service_unavailable",
                en="No page was read because the reading services were down, not because of the drawing.",
                ja="図面ではなく読み取りサービスの停止により、ページを読み取れていません。",
                resolution="retry",
            )
            st.set_next_action(NextAction.RERUN_SELF)
        elif unread_pages:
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

    if plane_down and not read_pages:
        return _service_unavailable_stub(source_pages, plane_down, plane_waited)

    if page_count > 1 and not source_pages["complete"]:
        return _source_pages_stub(source_pages)

    # ── One document, one extractor pass per part ──────────────────────────────
    # Everything below treats an IR as ONE part, and the extractor was being handed every
    # page at once. Measured 2026-09-07 through the API: easy_drawing_1 (an a flange
    # on sheet 1/6 and a 72 x 54 on sheet 6/6) came back as a fragmented solid at 51.7 %
    # error, and normaldrawing_2's gauge as 2.0 where its pages state t1.6 and t3.2. Each
    # of those pages ALONE reads exactly right.
    #
    # Pages stating the same overall are views of one part and stay together; pages
    # stating different overalls are different parts. Each of those is extracted alone
    # (the mash is what broke the measurements above) and the solids sit side by side.
    # Locking to `page-02` or a circled-numeral part keeps the old one-page path, which
    # `/select-part` and `/split` still need. Measured 2026-09-13, Metalman FAX
    # 452-260702: three pages, three parts, one L built from page 2 against the page 1
    # plates the operator was looking at.
    page_catalog: list[Any] = []
    page_autoselected = False
    # Every page's reading is captured BEFORE the narrowing below, because the narrowing
    # is exactly what makes the other pages disappear: once page 2 of 9 is chosen,
    # nothing downstream says what the other eight held, so a second drawing or a bend
    # table on page 5 is not rejected — it is invisible. This is text-only and cheap.
    _all_page_texts = _page_texts(payload, ocr_text, page_count)
    # ONE LOOK BEFORE THE PAGES ARE CLASSIFIED. `score_page_for_drawing` scores the OCR
    # text, and on a bad fax that text is not the page: MH returns 217 characters of
    # garbage, scores 0.0, is filed `document`, and no geometry is ever built for it.
    # A model that can SEE the page settles that in one small question per page.
    #
    # Upgrade-only (enforced in `read_pages`), fail-soft to `None`, and cheap: one
    # bounded call per page, no geometry asked for. `FACTORY_PAGE_TRIAGE=0` restores the
    # text-only behaviour exactly.
    _looked: dict[int, bool | None] = {}
    _parts_seen: dict[int, int | None] = {}
    _family_seen: dict[int, str | None] = {}
    _screens_seen: set[int] = set()
    if vision_images:
        try:
            _verdicts = await triage_pages_verdicts(list(vision_images))
            _looked = drawing_map(_verdicts)
            # Pages the model SAW to be a program's window. Independent of the per-page
            # document-lane text, which is what `software_screen_pages` reads and which
            # varies from run to run.
            _screens_seen = screen_pages(_verdicts)
            # The SAME answer's other half. Recorded, not acted on -- see
            # `_document_has_several_parts` for why the ink still decides.
            _parts_seen = parts_drawn_map(_verdicts)
            # And what the part IS, from the only lane that can see it.
            _family_seen = family_map(_verdicts)
            _SEEN_FAMILY.set(dict(_family_seen))
        except Exception:  # noqa: BLE001 -- a look is a help, never a gate
            _looked = {}
            _parts_seen = {}
            _family_seen = {}
            _screens_seen = set()
    page_report = build_page_report(
        _all_page_texts, looked=_looked, parts_drawn=_parts_seen
    )
    # Carried INSIDE source_pages on purpose. That dict is already the record of how the
    # document was read and it is the one thing that reaches `ir.metadata` on every exit
    # path; a second key on payload.metadata reached none of them (measured — the report
    # was built correctly and then was nowhere in job.json). `payload["metadata"]
    # ["source_pages"]` holds a REFERENCE to this same dict, so mutating it here updates
    # what the payload and the IR stub both carry.
    source_pages["page_report"] = page_report.to_dict()
    _PAGE_REPORT.set(page_report.to_dict())
    # A PAGE-ID SELECTION NAMES A PART. The picker of a joined document offers `page-01`,
    # `page-01b`, `page-02`, and /select-part and /split send those ids back -- but every
    # one of them ended in `part_selection_invalid` with no geometry: the text lookup
    # below knows only the sheet's own ①② ids, and nothing re-cropped the second part of
    # a page, so the remedy every multi-part note points the operator to did not exist
    # (audit 2026-09-24, G6). When the selected page draws several parts, the chosen one
    # is cropped and read exactly as the join reads it: its own OCR, and the page's text
    # as the sheet notes a crop does not contain.
    _sel_page = page_from_part_id(selected_part_id)
    if _sel_page is not None and vision_images and 1 <= _sel_page <= len(vision_images):
        _sel_img = vision_images[_sel_page - 1]
        _sel_parts = _parts_on_page(_sel_img, _parts_seen.get(_sel_page))
        _nth = part_index_from_id(selected_part_id)
        if len(_sel_parts) >= 2 and _nth < len(_sel_parts):
            _sel_boxes = [o.bbox for o in _sel_parts]
            _made = crop_part(
                _sel_img, _padded_part_box(_sel_parts[_nth].bbox, _sel_boxes),
                part_id=f"p{_sel_page}-{_nth + 1}",
            )
            if _made is not None:
                _sheet = (
                    _all_page_texts[_sel_page - 1]
                    if 0 <= _sel_page - 1 < len(_all_page_texts) else ""
                )
                print(f"[factory] selected {selected_part_id}: reading part {_nth + 1} "
                      f"of {len(_sel_parts)} on page {_sel_page}", flush=True)
                chosen_part = await _run_factory_fugu_pipeline(
                    _made[0],
                    sheet_text=_sheet,
                    tenant_id=tenant_id,
                    product=product,
                    ingest_url=ingest_url,
                    vision_images=[_made[0]],
                    source_name=f"{source_name}#{selected_part_id}",
                    selected_part_id=None,
                    rec=rec,
                )
                if chosen_part.ir is not None and isinstance(chosen_part.ir.metadata, dict):
                    chosen_part.ir.metadata["selected_part_id"] = selected_part_id
                    chosen_part.ir.metadata["part_selected_by"] = "operator"
                return chosen_part
    # A LONE PAGE CAN DRAW SEVERAL PARTS, and until now nothing ever looked: the only
    # `detect_parts_on_page` call in the product is inside this branch, which a one-page
    # drawing never entered. Counted here, before the gate, so the gate can see it.
    _lone_page_parts = 0
    if page_count == 1 and vision_images and not selected_part_id:
        # THE SHEET'S OWN NUMBERING OUTRANKS A GEOMETRIC GUESS. A page that marks its
        # parts ① ② is already catalogued by `extract_part_catalog`, which knows their
        # labels and their order; splitting the same page again by contour replaces
        # `part-01` with `page-01b` and throws that naming away. The contour split
        # exists for the sheet that numbers NOTHING -- which is the case it was written
        # for (452-260702-100-KS-452 page 1 has no part numbers anywhere).
        if len(extract_part_catalog(ocr_text)) < 2:
            _lone_page_parts = len(_parts_on_page(vision_images[0], _parts_seen.get(1)))
    # THE OTHER HALF OF THE DISAGREEMENT. The comparison below runs only when the ink
    # found two or more parts; a lone page the MODEL says draws several, where the ink
    # found none, was never recorded anywhere (audit 2026-09-24, G4). Recorded, not acted
    # on -- stacked parts are exactly what the ink splitter refuses by design.
    if vision_images and page_count == 1 and _lone_page_parts < 2:
        _looked_alone = _parts_seen.get(1)
        if _looked_alone is not None and _looked_alone >= 2:
            _observe("parts_disagreement", {
                "page": 1, "ink": _lone_page_parts, "looked": _looked_alone,
                "veto_enabled": parts_drawn_veto_enabled(),
            })
    if vision_images and (page_count > 1 or _lone_page_parts >= 2):
        page_catalog = build_page_catalog(_all_page_texts)
        page_extents = await _page_extents(list(vision_images))
        _seen_on_1 = _parts_seen.get(1)
        if (
            _lone_page_parts >= 1 and _seen_on_1 is not None
            and _seen_on_1 != _lone_page_parts
        ):
            # RECORDED WHETHER OR NOT THE VETO IS ON. Two independent opinions about how
            # many parts a page draws -- ink contours and a model that looked at it -- and
            # until a measured run says which to believe, the honest thing is to write
            # down that they disagreed rather than pick one quietly.
            print(
                f"[factory] parts disagreement on page 1: ink {_lone_page_parts}, "
                f"model {_seen_on_1} (veto "
                f"{'on' if parts_drawn_veto_enabled() else 'off'})",
                flush=True,
            )
            _observe("parts_disagreement", {
                "page": 1, "ink": _lone_page_parts, "looked": _seen_on_1,
                "veto_enabled": parts_drawn_veto_enabled(),
            })
        if _document_has_several_parts(
            page_count=page_count,
            lone_page_parts=_lone_page_parts,
            pages_one_part=pages_are_one_part(page_catalog, page_extents),
            looked_parts=_seen_on_1,
        ):
            locked_page = page_from_part_id(selected_part_id)
            extract_every_page = locked_page is None and not selected_part_id
            if extract_every_page:
                page_parts = parts_from_pages(page_catalog, page_extents)
                parent_report = page_report.to_dict()
                child_irs: list[tuple[int, dict[str, Any]]] = []
                child_clarify: list[dict[str, Any]] = []
                _part_clarify: list[tuple[int, dict[str, Any], list[dict[str, Any]]]] = []
                print(
                    "[factory] pages state different parts "
                    f"({', '.join(str(e) for e in page_extents)}) "
                    f"— reading all {len(vision_images)} pages",
                    flush=True,
                )
                # A PAGE THAT DRAWS TWO PARTS IS READ AS TWO. `pages_are_one_part`
                # splits a DOCUMENT by page; nothing split a page by part, so a sheet
                # drawing two plates side by side was read as one and both their
                # dimension chains were bound to it. MEASURED 2026-09-14 on
                # 452-260702-100-KS-452 page 1: two plates, 308 x 170 and 308 x 308,
                # `x 4` beside each and no part numbers anywhere for the marker-driven
                # catalog to find -- so one plate came back and its holes were the two
                # chains crossed into a grid. `detect_parts_on_page` names the peers;
                # see its docstring for what separates them from a frame or a view.
                _reads: list[tuple[int, Path]] = []
                _panel_text: dict[Path, str] = {}
                # Where each part crop sits on its page: a plate's chains are read off the PAGE (`plate_face`),
                # because the crop can cut through them.
                _crop_on: dict[Path, tuple[Path, tuple[int, int]]] = {}
                _sheet_notes: dict[str, Any] = {}
                for index, page_img in enumerate(vision_images, start=1):
                    _reads.append((index, page_img))
                    _parts = _parts_on_page(page_img, _parts_seen.get(index))
                    if len(_parts) < 2:
                        # PARTS THE SHEET NUMBERS, ONE ABOVE ANOTHER (`stacked_parts`): asked only when the page
                        # look counted several parts and nothing above found them (normaldrawing_2).
                        if (_parts_seen.get(index) or 0) >= 2:
                            await _split_numbered_stack(
                                page_img, index, _reads, _crop_on, _panel_text, payload, image_path)
                        continue
                    # THE NUMBERS ARE DRAWN OUTSIDE THE PART. A part's bounding box is
                    # the part; its dimension chains, its `x 4` and its hole callouts
                    # all sit in the white around it, so cropping to the box hands the
                    # reader a plate with no numbers on it. MEASURED 2026-09-14: both of
                    # KS-452 page 1's plates came back 272 x 200 -- a guess -- from
                    # crops that contained neither the `25|258|25` across nor the
                    # `74|80|80|74` below.
                    #
                    # Padded toward the page, but never past the midline between two
                    # parts: pad far enough to swallow the neighbour and the split is
                    # undone, both crops showing both plates again.
                    _boxes = [o.bbox for o in _parts]
                    _crops: list[Path] = []
                    for _n, _outline in enumerate(_parts, start=1):
                        _crops_box = _padded_part_box(_outline.bbox, _boxes)
                        _made = crop_part(
                            page_img, _crops_box, part_id=f"p{index}-{_n}"
                        )
                        if _made is not None:
                            _crops.append(_made[0])
                            _crop_on[_made[0]] = (page_img, _made[1])
                            _panel_text[_made[0]] = _text_inside_crop(
                                payload, _made, index, image_path
                            )
                    if len(_crops) >= 2:
                        _reads[-1:] = [(index, c) for c in _crops]
                        print(
                            f"[factory] page {index} draws {len(_crops)} parts "
                            "— reading each",
                            flush=True,
                        )

                _split_pages = {i for i, _ in _reads if [k for k, _ in _reads].count(i) > 1}
                # Which occurrence of this page this is, so two crops of one sheet get
                # the two ids the picker already offers (`page-01`, `page-01b`).
                _seen_pages: dict[int, int] = {}
                for index, page_img in _reads:
                    _nth = _seen_pages.get(index, 0)
                    _seen_pages[index] = _nth + 1
                    _child_id = page_part_id(index, _nth)
                    # A CROP OF ONE PART HAS NONE OF ITS SHEET'S STANDING NOTES. The
                    # material, the gauge and the hole size are written once, off to the
                    # side, for every part on the page. MEASURED 2026-09-14 on
                    # 452-260702-100-KS-452 page 1: `穴は13φ` sits above both plates and
                    # inside neither crop, so splitting the page took the hole size away
                    # from both and the sheet came back with no holes at all. Only a
                    # CROP gets this; a whole page already has its own notes.
                    _sheet = (
                        _all_page_texts[index - 1]
                        if index in _split_pages and 0 <= index - 1 < len(_all_page_texts)
                        else ""
                    )
                    child = await _run_factory_fugu_pipeline(
                        page_img,
                        sheet_text=_sheet,
                        tenant_id=tenant_id,
                        product=product,
                        ingest_url=ingest_url,
                        vision_images=[page_img],
                        source_name=f"{source_name}#p{index}",
                        selected_part_id=None,
                        rec=_child_recorder(rec, _child_id),
                    )
                    ir_d: dict[str, Any] = (
                        child.ir.model_dump(mode="json") if child.ir is not None else {}
                    )
                    # A PAGE MODELLED ON ITS OWN IS MODELLED THE SAME WAY WHETHER IT IS
                    # THE DOCUMENT OR A PAGE OF ONE. The repair loop that turns a flat
                    # rect into a formed profile runs in the API's finalize, once, on
                    # whatever the pipeline returned -- and a child page lives INSIDE
                    # the pipeline, so it has never been offered it.
                    #
                    # MEASURED 2026-09-14 on 452-260702-100-KS-452, whose page 2 is
                    # `t3.2 Z曲げ` and page 3 `t3.2 L曲げ`. Submitted alone, either page
                    # comes back with a `polygon` profile -- formed. As pages of their
                    # own document they come back as flat rects, and the operator was
                    # shown three flat plates for a sheet that folds two of them. The
                    # children were right to return a rect; nothing had repaired them
                    # yet. This is the fourth recorded instance of an operator that
                    # exists and cannot be reached from the route that needs it.
                    # ITS OWN PAGE'S TEXT, because the child has not got it. The doc
                    # lane runs ONCE, at this level, over the whole document, so a
                    # child's `ocr_text` is only what ingest read off its page image --
                    # and on a handwritten fax that is PaddleOCR, which misses 曲げ
                    # entirely. The word that summons the bend repair lives in the doc
                    # lane's markdown (`**Description:** Z-bend (Z曲げ)`), which this
                    # level already sliced per page into `_all_page_texts`.
                    _page_text = (
                        _all_page_texts[index - 1]
                        if 0 <= index - 1 < len(_all_page_texts)
                        else ""
                    )
                    ir_d = _repair_child_page(
                        ir_d, cv_page=page_img, page_text=_page_text,
                        doc_text=ocr_text,
                    )
                    # THE GAUGE PRINTED INSIDE THIS PANEL. Only for a crop (a whole page has
                    # its own pass), only the text positioned inside it.
                    _own = _panel_text.get(page_img, "")
                    if ir_d:
                        # A PANEL WHOSE FLANGE IS A NUMBER IN ANOTHER VIEW (`_bend_from_look`):
                        # asked only when the panel's own text names a bend.
                        _bent = await _bend_from_look(
                            ir_d, page=page_img, text=_bend_gate_text(_own, _page_text, ir_d),
                            seen_bent=_seen_bent(_family_seen.get(index)),
                        )
                        _bent_text = chr(10).join(t for t in (_own, _page_text) if t)
                        if _bent is None:
                            _sheet_page, _origin = _crop_on.get(page_img, (None, None))
                            _bent = await _read_plate_from_page(ir_d, page=page_img, text=_bent_text,
                                                                sheet=_sheet_page, origin=_origin)
                            _bent = None if _bent is ir_d else _bent
                        if _bent is not None:
                            _pb = parse_sketch_ir(_bent)
                            if _pb.ir is not None:
                                ir_d = _pb.ir.model_dump(mode="json")
                        if page_img in _crop_on:
                            _noted = await _thickness_from_sheet_note(
                                ir_d, sheet=_crop_on[page_img][0], cache=_sheet_notes)
                            if _noted is not ir_d and parse_sketch_ir(_noted).ir is not None:
                                ir_d = _noted
                    if _own and ir_d:
                        from factory_kernel.merge import apply_printed_gauge, harvest_sheet_thickness

                        _printed = harvest_sheet_thickness(_own)
                        if _printed is not None:
                            ir_d = apply_printed_gauge(ir_d, _printed)
                    child_irs.append((index, ir_d))
                    _own_clarify: list[dict[str, Any]] = []
                    for raw in list(child.clarify or []):
                        dumped = raw.model_dump() if hasattr(raw, "model_dump") else raw
                        if isinstance(dumped, dict):
                            _own_clarify.append(dumped)
                    if child.ir is not None:
                        for raw in list(child.ir.clarify or []):
                            dumped = raw.model_dump() if hasattr(raw, "model_dump") else raw
                            if isinstance(dumped, dict):
                                _own_clarify.append(dumped)
                    if ir_d:
                        # what the child's checks said about an outline the cut-corner lane has since replaced
                        from plate_outline import without_replaced_outline_clarify

                        _own_clarify = without_replaced_outline_clarify(_own_clarify, ir_d)
                    _part_clarify.append((index, ir_d, _own_clarify))
                _clarify_by_page = _clarify_of_parts(_part_clarify)
                _PAGE_REPORT.set(parent_report)
                source_pages["page_report"] = parent_report
                _texts = _page_texts_for(child_irs, _all_page_texts)
                child_irs, child_clarify, _not_parts = _drop_pages_that_are_not_parts(
                    child_irs, _clarify_by_page, parent_report, _texts, _screens_seen
                )
                _screens = sorted(
                    (software_screen_pages(_texts) | _screens_seen) & _not_parts
                )
                # BEFORE the join, while each part's own text is still whole: the join
                # caps the document's text and truncates the chains that locate these
                # holes. See `_place_described_holes`.
                _described, _described_n = _place_described_holes(
                    child_irs, _all_page_texts
                )
                for _note in _described:
                    code = _note.get("code")
                    if code and not any(
                        isinstance(c, dict) and c.get("code") == code
                        for c in child_clarify
                    ):
                        child_clarify.append(_note)
                combined = combine_page_irs(child_irs)
                combined["parts"] = _label_parts_from_pages(
                    combined.get("parts"), page_parts
                )
                combined["selected_part_id"] = None
                meta = combined.get("metadata")
                if not isinstance(meta, dict):
                    meta = {}
                    combined["metadata"] = meta
                if _described_n:
                    meta["holes_placed_from_description"] = _described_n
                meta["source_pages"] = source_pages
                if _not_parts:
                    meta["pages_not_parts"] = sorted(_not_parts)
                if _screens:
                    meta["pages_software_screens"] = _screens
                meta["page_catalog"] = [e.to_dict() for e in page_catalog]
                # Only the pages that gave the model a body: `combine_page_irs` now says
                # which did, and re-stamping every child here put the over-count back
                # (audit 2026-09-24, G2).
                _built = set(meta.get("pages_modelled") or [])
                _bodyless = len(meta.get("parts_without_body") or [])
                meta["pages_modelled"] = [p for p, _ in child_irs if p in _built]
                meta["keep_all_bodies"] = True
                modelled = ", ".join(f"p{p}" for p in meta["pages_modelled"])
                note = _several_parts_note(
                    page_count=len(page_catalog),
                    part_count=max(0, len(child_irs) - _bodyless),
                    modelled=modelled,
                )
                clarify = list(combined.get("clarify") or [])
                seen_codes = {c.get("code") for c in clarify if isinstance(c, dict)}
                for c in child_clarify:
                    code = c.get("code") if isinstance(c, dict) else None
                    if code and code not in seen_codes:
                        clarify.append(c)
                        seen_codes.add(code)
                if "pages_modelled" not in seen_codes:
                    clarify.insert(0, note)
                combined["clarify"] = clarify
                combined.pop("views", None)
                combined.pop("correspondences", None)
                combined.pop("relationships", None)
                # Fill stamps `hole_position`, so each child parse is not ok and
                # takes the degraded head — which never reached hole_normalize.
                # Measured 2026-09-13, Metalman FAX 452-260702 job 60627faa:
                # nine even midline Ø13 on page 1, three on page 3, the pitch
                # chain sitting unused in dimensions. Lay the combined IR out
                # here, once, from those numbers.
                page_ocr = "\n".join(
                    t for t in _all_page_texts if isinstance(t, str) and t.strip()
                )
                combined, hole_notes = normalize_holes_in_plate(
                    combined, ocr_text=page_ocr or ocr_text
                )
                if hole_notes:
                    clarify = list(combined.get("clarify") or [])
                    seen_codes = {c.get("code") for c in clarify if isinstance(c, dict)}
                    for note in hole_notes:
                        code = note.get("code") if isinstance(note, dict) else None
                        if code and code not in seen_codes:
                            clarify.append(note)
                            seen_codes.add(code)
                    combined["clarify"] = clarify
                # LAST, so the report judges the geometry that actually ships.
                combined = _verify_joined_document(combined)
                return parse_sketch_ir(combined)

            chosen = None
            if locked_page is not None:
                chosen = next((p for p in page_catalog if p.page == locked_page), None)
            if chosen is None:
                chosen = choose_page(page_catalog)
            if chosen is not None and 1 <= chosen.page <= len(vision_images):
                # Re-verify the report against the page that will actually be modelled,
                # so `drawing_pages_not_modelled` names the sheets being set aside.
                # The SAME verdicts the first report used — rebuilding without them
                # would quietly un-rescue a page between the two reports.
                page_report = build_page_report(
                    _all_page_texts, selected_page=chosen.page, looked=_looked,
                    parts_drawn=_parts_seen,
                )
                source_pages["page_report"] = page_report.to_dict()
                _PAGE_REPORT.set(page_report.to_dict())
                vision_images = [vision_images[chosen.page - 1]]
                image_path = vision_images[0]
                cv_page = vision_images[0]
                # `ocr_source_path` hands back the WHOLE PDF on purpose — the first ingest
                # wants every page. Once a page is chosen it must not: `_enrich_doc_lane`
                # re-reads `ocr_path` and REPLACES ocr_text with what it finds, so leaving
                # it on the document silently re-widened the scope this block had just
                # narrowed. Measured 2026-09-08, easy_drawing_1: the split fired and logged
                # correctly, the doc lane then read the whole file again, and the job came
                # back `(no rect)` with `multi_part_drawing` — the two sheets' text back
                # together, counted as two labelled parts. In-process, where that lane is
                # unreachable and never runs, the same drawing reads 80 x 80 x 8.
                ocr_path = vision_images[0]
                page_count = 1
                page_autoselected = locked_page is None
                if chosen.text.strip():
                    ocr_text = chosen.text
                payload = {
                    **payload,
                    "chunks": [{"content": ocr_text}],
                    "regions": [
                        r for r in (payload.get("regions") or [])
                        if not isinstance(r, dict)
                        or int(r.get("page") or 1) in (1, chosen.page)
                    ],
                    "metadata": {
                        **(payload.get("metadata") or {}),
                        "page_autoselected": chosen.page,
                        "page_catalog": [e.to_dict() for e in page_catalog],
                        "source_pages": source_pages,
                    },
                }
                print(
                    "[factory] pages state different parts "
                    f"({', '.join(str(e) for e in page_extents)}) "
                    f"— reading page {chosen.page} of {len(page_catalog)}",
                    flush=True,
                )

    # ── Mechanical Understanding ──────────────────────────────────────────────
    # What KIND of part is this, made how. Early exits below are recorded here
    # and acted on after the stage closes.
    multi_part_block = False
    #: A multi-part sheet whose FIRST catalog part was read because none was chosen. The
    #: model is real; which part it is remains the operator's call.
    multi_part_autoselected = False
    part_not_located = False
    invalid_part_selection = False
    part_catalog: list[dict[str, Any]] = []
    plan = None
    worker = ""
    brief = None

    # Anything the document lane needs to tell the operator, carried out to `soft_notes`
    # below -- the lane runs long before that list exists.
    doc_lane_notes: list[dict[str, Any]] = []

    # Defined HERE, above the mechanical stage, because the order-form fast-path below
    # has to be able to ask the vision lane before it declares a sheet undrawable.

    async def _enrich_doc_lane(*, reason: str) -> None:
        """Run PixelRAG/Qwen doc fusion once Pipeline A has missed (or OCR is sparse)."""
        nonlocal payload, ocr_text, uocr_md, doc_lane, doc_markdown_meta
        if uocr_md:
            return
        print(f"[factory] doc_lane enrich reason={reason}", flush=True)
        md, lane = await hybrid_doc_markdown(ocr_path, vision_pages=vision_images)
        if not md:
            return
        # A LANE THAT REPEATS ITSELF HAS STOPPED READING. Enriching from a looped document
        # hands every stage downstream something that looks rich and is fiction -- on
        # 7098-TN a `Top Section / Bottom Section` block five times over became a
        # staircase outline the drawing does not have (2026-09-12). The ingest OCR the run
        # already holds is poorer and honest, so that is what it keeps.
        looped, loop_ratio = doc_text_looped(md)
        if looped:
            print(
                f"[factory] doc_lane {lane} looped (ratio {loop_ratio}) - not enriching",
                flush=True,
            )
            doc_lane_notes.append({
                "code": "doc_lane_looped",
                "message_en": (
                    f"The document reader repeated itself ({loop_ratio:.0%} of its lines), "
                    "so its output was discarded and the drawing was read from OCR alone. "
                    "Check every dimension against the sheet before generating."
                ),
                "message_ja": (
                    f"文書読取が同じ内容を繰り返したため（行の{loop_ratio:.0%}）、"
                    "その結果を破棄しOCRのみで読み取りました。"
                    "生成前に寸法を図面と照合してください。"
                ),
            })
            if isinstance(payload.get("metadata"), dict):
                payload["metadata"]["doc_lane_looped"] = {"lane": lane, "ratio": loop_ratio}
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
        ocr_text = _read_ocr(payload)
        print(
            f"[factory] doc_lane={doc_lane} pages={doc_markdown_meta.get('page_count')} "
            f"chars={doc_markdown_meta.get('doc_chars')} vision_pages={len(vision_images or [])}",
            flush=True,
        )

    # Sparse / noisy ingest OCR → enrich before first Pipeline A attempt.
    # Flange drawings often OCR φ as の and collapse PCD/t callouts; PixelRAG
    # recovers labels that ingest alone cannot — do not wait for a false-high
    # Pipeline A miss when the disk evidence set is already thin.

    with rec.stage(StageId.MECHANICAL_UNDERSTANDING) as st:
        st.set_input(refs=[A_OCR_TEXT, A_SOURCE_PAGES], pages=page_count)
        # THE CHILD'S PLAN IS NOT REDUNDANT, though it looks it. Skipping the model
        # here and using the deterministic heuristic instead cost 452-260702-100-KS-452
        # its whole perimeter: 14 holes -> 3, score 0.55 -> 0.20, every chain-placed Ø13
        # gone (MEASURED 2026-09-15). The plan feeds `resolve_worker_backend` and
        # `max_vision_pages`, so a cheaper plan is a weaker read, not the same read.
        plan = await plan_factory_extraction(
            ocr_text, page_count=page_count, source_name=source_name or image_path.name
        )
        worker = await resolve_worker_backend(plan)
        part_catalog = extract_part_catalog(ocr_text)

        if part_catalog and not selected_part_id:
            # A sheet with several labeled parts used to return here with NO geometry
            # at all, so the operator was asked to choose between parts they had not
            # been shown. Measured 2026-09-07: complex_drawing_2's main 500 x 480
            # panel is read correctly by the vision lane and was discarded by this
            # branch, and the founder's standing rule is that the pipeline always
            # produces a model and names what is wrong with it.
            #
            # So read the FIRST part in the catalog -- extract_part_catalog returns
            # them in sheet order, and the primary part is drawn first -- and say
            # plainly that this is what happened. The choice stays open: the full
            # catalog rides along, the clarify keeps the job off quote_ready, and
            # re-running with an explicit selection takes the branch below.
            # WHICH part is decided below, once the catalog has been LOCATED on the
            # page: the primary subject of a sheet is the part drawn largest, and
            # "first in the catalog" is only marker order. Measured 2026-09-07 on
            # complex_drawing_2, first-in-catalog picked a 100 mm bracket over the
            # 500 x 480 panel the sheet is about.
            multi_part_block = True
        elif selected_part_id and page_from_part_id(selected_part_id) is None:
            # A `page-NN` id was settled by the page lock above; this lookup knows only
            # the sheet's own ①② ids and failed every page id (G6).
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
            if not selected_part_id:
                # Nobody chose, and returning no geometry would ask the operator to
                # pick between parts they have not been shown. Read the LARGEST
                # located part -- the sheet's primary subject -- and say so; the full
                # catalog rides along and `multi_part_autoselected` keeps the job off
                # quote_ready until a human confirms which part this is.
                # LOCATED parts only. A catalog entry the ink lane cannot point to
                # on the page is a label the text matched, not a part we have seen —
                # measured 2026-09-07 on complex_drawing_2, where the catalog reports
                # six "parts" from stray numbering and none of them is the 500 x 480
                # panel the sheet is about. Scoping the read to one of those replaces
                # the sheet with a fragment, and the answer LOOKS like a part.
                ranked = sorted(
                    (c for c in part_catalog if c.get("bbox")),
                    key=lambda c: _bbox_area(c.get("bbox")),
                    reverse=True,
                )
                if not ranked:
                    # Nothing placeable: read the WHOLE sheet rather than a fragment
                    # or nothing at all, and say the labels were seen but not found.
                    multi_part_block = False
                    st.note(
                        f"{len(part_catalog)} part label(s) found in the text but none "
                        "could be located on the page — reading the whole sheet",
                        ja=f"{len(part_catalog)}件の部品名を検出しましたが図面上に位置を"
                           "特定できないため、図面全体を読み取ります。",
                    )
                for cand in ranked:
                    cid = str(cand.get("id") or "")
                    scoped = select_part_text(ocr_text, cid) if cid else ""
                    if not scoped:
                        continue
                    selected_part_id = cid
                    multi_part_autoselected = True
                    multi_part_block = False
                    ocr_text = scoped
                    payload = {
                        **payload,
                        "chunks": [{"content": scoped}],
                        "metadata": {
                            **(payload.get("metadata") or {}),
                            "part_catalog": part_catalog,
                            "selected_part_id": cid,
                            "multi_part_autoselected": True,
                        },
                    }
                    st.note(
                        f"no part selected — reading '{cand.get('label') or cid}', the "
                        f"largest of {len(part_catalog)} on the sheet",
                        ja=f"部品未選択のため、最大の「{cand.get('label') or cid}」を読み取ります。",
                    )
                    break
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
                    # Recorded, not only traced: every lane reads the WHOLE sheet for a
                    # part that was chosen and could not be found on it (G3).
                    part_not_located = True
            payload = {
                **payload,
                "metadata": {**(payload.get("metadata") or {}), "part_catalog": part_catalog},
            }
        if part_catalog:
            _PART_SCOPE.set({
                "catalog": part_catalog,
                "selected": selected_part_id,
                "autoselected": multi_part_autoselected,
                "whole_page": part_not_located,
            })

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

    from factory_kernel.merge import parse_ocr_dimensions as _parse_ocr_dims
    from factory_kernel.hole_pattern import parse_hole_pattern as _parse_hole_pat
    from engineering_parser.part_family import PartFamily, classify_part_family
    import re as _re

    ingest_dims = _parse_ocr_dims(ocr_text or "")
    ingest_dias = [d for d in ingest_dims if d.kind == "diameter"]
    ingest_family = classify_part_family(ocr_text or "")
    # ASK THE LANE THAT CAN SEE IT. Recorded always; it only CHANGES the family when
    # `FACTORY_FAMILY_FROM_VISION` says so, and that is off until the corpus has spoken.
    ingest_family, _family_note = _family_with_vision(
        ingest_family, _family_seen.get(1)
    )
    if _family_note:
        print(
            f"[factory] shape family: text says {_family_note['text']}, the look says "
            f"{_family_note['looked']} (mode {_family_note['mode']})",
            flush=True,
        )
        _observe("family_disagreement", _family_note)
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
    # An OUTLINE needs two linear extents. A diameter and a radius are features ON a
    # profile, not the profile itself, so "two dimensions" is not the same as "enough to
    # model the part" — and this gate is the only thing standing between a drawing and
    # the Qwen doc/vision lane.
    #
    # MEASURED 2026-09-11 on a 2-page customer RFQ (570-260302-4566-YK) whose page 1 is
    # an EMAIL PRINTOUT. Ingest returned 4101 characters — almost all of it the mail
    # header, the sender's address and a phone number — and exactly TWO dimensions:
    # Ø6 and R3. That cleared `len(ingest_dims) < 2` by a single dimension, so vision was
    # deferred, never ran, and the job finished `no_entities`: nothing had read the
    # outline, because the only lane that could was gated off by the email.
    #
    # A round part is the exception — its outline IS a diameter — so one is enough there.
    ingest_linears = [d for d in ingest_dims if d.kind == "linear"]
    _round = (PartFamily.DISK, PartFamily.SHAFT)
    outline_evidence_thin = (
        len(ingest_dias) < 1 if ingest_family in _round else len(ingest_linears) < 2
    )
    if (
        len((ocr_text or "").strip()) < 40
        or len(ingest_dims) < 2
        or outline_evidence_thin
        or disk_ocr_thin
    ):
        await _enrich_doc_lane(
            reason=(
                "sparse_disk_ocr" if disk_ocr_thin
                else "no_outline_evidence" if outline_evidence_thin
                else "sparse_ingest_ocr"
            )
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
        _PIPELINE_A.set(pa)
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
            _PIPELINE_A.set(pa)
    else:
        await _enrich_doc_lane(reason="pipeline_a_disabled")

    if brief is not None:
        pages = select_geometry_pages(vision_images, brief, max_pages=plan.max_vision_pages)
    else:
        pages = _vision_pages(vision_images, plan, ocr_text=ocr_text)
    vision_input: Path | list[Path] = pages if pages else image_path
    # Which pages the vision model was SHOWN. Chosen by the designer brief or the text
    # score and capped by the conductor, with nothing recorded, so a drawing page left
    # out of the model's input left no trace (audit 2026-09-24, G5).
    if vision_images and len(vision_images) > 1:
        _shown = [i + 1 for i, p in enumerate(vision_images) if p in (pages or [])]
        _observe("vision_pages", {
            "shown": _shown, "of": len(vision_images),
            "dropped": [i + 1 for i in range(len(vision_images)) if i + 1 not in _shown],
        })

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
    # Every drawing reaches the model. Pipeline A is a candidate kept beside this
    # read; OCR still owns every printed number (TRUST law).
    # Model residency:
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

    # A model that is still down after the warm attempt means no part: see `vision_guard`.
    from vision_guard import require_vision

    await require_vision()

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
        vision_result = expand_pattern_result(vision_result, stage=st, ocr_text=ocr_text)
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

        vision_result, ocr_text, payload = await _fill_holes_the_model_named(
            vision_result, ocr_text=ocr_text, payload=payload, page=cv_page,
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

    # A saddle the model drew as a closed path whose arc spans the whole part, corner to
    # corner. That forces the radius — no circle under half the chord can span it — so the
    # number is a consequence of the endpoints rather than a reading, and the shape is
    # wrong at both ends. It also defeats every lane that works on a rectangle:
    # `arc_relief` places the printed arc, `dimension_binding` binds the extent,
    # `stock_gauge` fixes the thickness, and none of them apply to a `path`.
    #
    # MEASURED 2026-09-07, normaldrawing_1: accepted, it shipped an outline extruded 50 mm
    # with no arc cut; Pipeline A's grounded 1150 x 550 rect with the printed R551 stack
    # cut into it passes at 0.00 % bbox and 0.79 % volume against the customer's solid.
    # So a grounded rect wins here, and only here — with no grounded reading to fall back
    # on, the model's path is still the best thing we have and is kept.
    # Checked on BOTH paths. It lived after the vision-ok gate, so the DEGRADED branch
    # -- which is the one normaldrawing_1 actually takes, its IR carrying clarify items
    # -- returned before ever reaching it, and that sheet kept shipping the model's path
    # extruded 50 mm with no arc cut. Measured 2026-09-08: no `degenerate outline arc`
    # line in the whole run.
    degenerate = (
        degenerate_arc_path(vision_result.ir.model_dump())
        if vision_result.ir is not None else None
    )
    if degenerate is not None:
        grounded_ir = _pipeline_a_grounded(pa)
        if grounded_ir is not None:
            print(f"[factory] degenerate outline arc — keeping the grounded read: {degenerate}",
                  flush=True)
            report = verify_with_reprojection(
                grounded_ir, cv_page=cv_page, ocr_text=ocr_text
            )
            return finalize_verified(
                grounded_ir,
                report,
                ocr_text=ocr_text,
                cv_page=cv_page,
                extra_meta={"degenerate_outline_arc": degenerate},
            )

    if not vision_result.ok:
        # The VLM did not deliver. Before assembling something out of a degraded read,
        # take Pipeline A's if it was GROUNDED — see `_pipeline_a_grounded`. This cannot
        # fire while vision is working, and it never invents: it only declines to replace
        # a positioned reading with a guess.
        grounded_ir = _pipeline_a_grounded(pa)
        preferred_why = "grounded"
        if grounded_ir is None:
            grounded_ir = _pipeline_a_outverifies(
                pa, vision_result.ir, cv_page=cv_page, ocr_text=ocr_text
            )
            preferred_why = "outverifies"
        if grounded_ir is not None:
            print(
                f"[factory] VLM degraded — keeping Pipeline A's read ({preferred_why})",
                flush=True,
            )
            # This branch reached neither correction, and it is the branch
            # normaldrawing_1 takes — the sheet whose arc is 64 % of its volume.
            grounded_dict, sheet_notes = apply_sheet_corrections(
                grounded_ir.model_dump(), payload=payload, ocr_text=ocr_text,
                image_path=image_path, vision_images=vision_images,
            )
            if sheet_notes:
                grounded_dict["clarify"] = [
                    *(grounded_dict.get("clarify") or []), *sheet_notes
                ]
            reparsed = parse_sketch_ir(grounded_dict)
            grounded_ir = reparsed.ir if reparsed.ir is not None else grounded_ir
            report = verify_with_reprojection(
                grounded_ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=True
            )
            return finalize_verified(
                grounded_ir,
                report,
                ocr_text=ocr_text,
                vision_degraded=True,
                cv_page=cv_page,
                extra_meta={"pipeline_a_preferred_over_degraded_vlm": preferred_why},
            )
        if vision_result.ir is not None:
            merged = merge_sketch_ir(
                vision_result.ir.model_dump(), payload, extent_source="vlm"
            )
            merged, hole_notes = normalize_holes_in_plate(merged, ocr_text=ocr_text)
            if hole_notes:
                merged["clarify"] = [*(merged.get("clarify") or []), *hole_notes]
            merged = recap_after_extent(merged, ocr_text=ocr_text)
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
            merged, chain_notes = apply_sheet_corrections(
                merged, payload=payload, ocr_text=ocr_text, image_path=image_path,
                vision_images=vision_images,
            )
            if chain_notes:
                merged["clarify"] = [*(merged.get("clarify") or []), *chain_notes]

            # Differs from the main branch deliberately: complexity is stamped from the
            # bolt-preferred OCR here and from the plain OCR there.
            merged = stamp_drawing_complexity(merged, bolt_ocr or ocr_text)

            merged = _stamp_part_scope(
                merged, part_catalog, selected_part_id,
                autoselected=multi_part_autoselected,
            )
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
                    cv_page=cv_page,
                    extra_meta=cv_provenance(cv_meta),
                )
            return parsed
        ocr_ir = fallback_ir_from_ocr(payload, page=cv_page or image_path)
        if ocr_ir is not None:
            ocr_ir = _stamp_part_scope(
                ocr_ir, part_catalog, selected_part_id, autoselected=multi_part_autoselected
            )
            parsed = parse_sketch_ir(ocr_ir)
            if parsed.ir is not None:
                report = verify_with_reprojection(
                    parsed.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=True
                )
                # NOTE: verify is told the vision was degraded, but the marker was never
                # stamped on the IR here the way the merged branch stamps it. Preserved
                # as-is rather than quietly changed — see finalize_verified.
                return finalize_verified(
                    parsed.ir, report, ocr_text=ocr_text, cv_page=cv_page
                )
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
        ir_merged = merge_sketch_ir(
            vision_result.ir.model_dump(), payload, extent_source="vlm"
        )
        fusion = "designer_brief" if brief is not None else "hole_normalize"
        if brief is not None:
            ir_merged = apply_designer_fusion(ir_merged, brief, ocr_text)
        else:
            ir_merged, hole_notes = normalize_holes_in_plate(ir_merged, ocr_text=ocr_text)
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
        # AFTER the fusion, not before it. The merge settles the part's real size and
        # the designer lane then REBUILDS the hole list against it -- padding to a
        # stated count and stamping one diameter across the row -- so a hole that
        # cannot exist is created after any earlier check has run. MEASURED 2026-09-11
        # on RK01-00-002: a Ø38 hole in a 38 mm-wide plate, reported to the operator as
        # `holes_off_plate`. The cap is pure geometry and idempotent, so running it at
        # the end of this stage costs nothing and closes the ordering.
        ir_merged = recap_after_extent(ir_merged, ocr_text=ocr_text)

        ir_merged, cv_meta, cv_boost, bolt_ocr = apply_cv_and_bolt_repair(
            ir_merged,
            payload=payload,
            ocr_text=ocr_text,
            image_path=image_path,
            vision_images=vision_images,
            part_family_hint=str(plan.part_family or "unknown"),
        )
        ir_merged, chain_notes = apply_sheet_corrections(
            ir_merged, payload=payload, ocr_text=ocr_text, image_path=image_path,
            vision_images=vision_images,
        )
        if chain_notes:
            ir_merged["clarify"] = [*(ir_merged.get("clarify") or []), *chain_notes]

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
                vision_result.ir, report, ocr_text=ocr_text, apply_clarify=False,
                # The page the report on the line above was verified against. Omitted
                # here, and only here, this route reached the shared tail with no page:
                # `adopt_stated_outline` returned at its first line and the repair ran
                # blind. MEASURED 2026-09-12 -- 7098-TN shipped an invented staircase
                # while its exact outline sat in the sidecar beside this very file.
                cv_page=cv_page,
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
    soft_notes = [c for c in model_clarify if is_soft(str(c.get("code") or ""))] + doc_lane_notes

    ir_dict = attach_document_context(
        vision_result.ir.model_dump(), payload, source_path=str(image_path)
    )
    ir_dict = _stamp_part_scope(
        ir_dict, part_catalog, selected_part_id, autoselected=multi_part_autoselected
    )
    # A clean run clears the list; a run emitting UNDER REVIEW must not — those codes
    # are the reason a human is being asked to look, and dropping them here would ship
    # a flawed model that reports nothing wrong with it.
    ir_dict["clarify"] = model_clarify if emitting_under_review else []
    ir_dict.setdefault("metadata", {})
    ir_dict = _stamp_part_scope(
        ir_dict, part_catalog, selected_part_id, autoselected=multi_part_autoselected
    )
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
        }
        if doc_markdown_meta:
            ir_dict["metadata"]["doc_markdown"] = doc_markdown_meta
        if brief is not None:
            ir_dict["metadata"]["designer_brief"] = brief.to_metadata()
            ir_dict["metadata"]["designer_hero_page"] = brief.primary_geometry_page

    parsed = parse_sketch_ir(ir_dict)
    if not parsed.ok or parsed.ir is None:
        return _merge_notes_result(parsed, soft_notes)

    # THE MAIN PATH DOES NOT RETURN THROUGH `finalize_verified` -- it carries on into
    # Mechanical Review, which repairs with `try_verified_repair`. So a boundary the
    # FILE states has to be adopted here as well, and this is the one point every
    # lane's IR passes through before review.
    #
    # MEASURED 2026-09-12 on 7098-TN. Pipeline A read that plate CORRECTLY -- a six
    # point polygon, `plate.w` 338, `plate.h` 210, straight off the file's own vectors.
    # The VLM replaced it anyway: Pipeline A's HOLES did not verify, so an entire
    # correct outline was discarded over an unrelated fault and replaced by an invented
    # eight-segment staircase. That is the same all-or-nothing mistake
    # `repair_verifies_better` was written to stop: judging a whole reading by one
    # number, and throwing away the part that was right.
    stated = adopt_stated_outline(
        parsed.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=False
    )
    if stated is not None:
        parsed = parse_sketch_ir(stated[0].model_dump())
        if parsed.ir is None:
            return _merge_notes_result(parse_sketch_ir(ir_dict), soft_notes)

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
        #
        # The condition names every code the repair loop can act on, not just the bend.
        # MEASURED 2026-09-10: `arc_to_chord` was registered in `_REPAIR_OPERATORS` and
        # correctly gated on `path_geometry_invalid` INSIDE the loop, and still never ran
        # once — because the loop's only entry point here demanded `bend_geometry`, which
        # easy_drawing_1 does not have. Registering an operator is not the same as being
        # able to reach it, and the job shipped NO-CAD with `cad_j_repair: None` on its
        # metadata to prove the loop was never entered.
        _REPAIRABLE = REPAIRABLE_CODES
        if not report.ok and any(i.code in _REPAIRABLE for i in report.issues):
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
        stamp_ocr_text(ir_dict["metadata"], ocr_text)

    if not report.ok:
        ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
        ir_dict = _merge_soft_notes(ir_dict, soft_notes)
        ir_dict = _stamp_cad_j(ir_dict, ocr_text=ocr_text, plan=plan)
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
    ir_dict = _stamp_cad_j(ir_dict, ocr_text=ocr_text, plan=plan)
    return parse_sketch_ir(ir_dict)


#: A sheet whose two claimed extents agree this closely is claimed to be square, so ONE
#: chain may legitimately correct both. On any other part a single chain describes one
#: axis, and letting it rewrite the other as well would be the ratio band's blind spot:
#: a claimed 200 x 100 with a chain summing to 190 is in band for BOTH.
_SQUARE_TOL = 0.02
_NUMERIC = re.compile(r"^\s*\(?(\d+(?:[.,]\d+)?)\)?\s*$")


def _positioned_numbers(payload: dict[str, Any]) -> tuple[list[Any], list[float]]:
    """Every bare number the OCR read, with its box, and the bare values alone.

    Raw region coordinates, not normalised: the chain law is scale-invariant, and every
    region on one page shares whatever convention that page's OCR used.
    """
    from factory_kernel.dimension_binding import PositionedLinear

    out: list[Any] = []
    values: list[float] = []
    for r in (payload.get("regions") or []):
        if not isinstance(r, dict):
            continue
        bbox = r.get("bbox")
        if not bbox:
            continue
        m = _NUMERIC.match(str(r.get("text") or r.get("content") or "").replace(" ", ""))
        if not m:
            continue
        try:
            value = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        if value <= 0:
            continue
        try:
            if isinstance(bbox[0], (list, tuple)):
                xs = [float(q[0]) for q in bbox]
                ys = [float(q[1]) for q in bbox]
                box = (min(xs), min(ys), max(xs), max(ys))
            else:
                box = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
        except (TypeError, ValueError, IndexError):
            continue
        out.append(PositionedLinear(value=value, bbox=box, page=1))
        values.append(value)
    return out, values


def apply_chain_cross_check(
    ir: dict[str, Any], *, payload: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Check the plate's extents against the sheet's own dimension chains.

    A drawing states each overall twice -- as the overall, and as a run of segments that
    sums to it -- and nothing here was reading the second one. Measured 2026-09-07,
    normaldrawing_2 sheet 2: the reader said 130 x 130 where the sheet's chain says
    20 | 70 | 20 = 110, and 130 appears nowhere on the page.

    Returns ``(ir, clarify_dicts)``; the SAME ``ir`` when nothing is said. Never raises --
    a page whose chains cannot be read is a page with no chains, not a failed job.
    """
    try:
        rect = next(
            (e for e in (ir.get("entities") or [])
             if isinstance(e, dict) and str(e.get("kind")) == "rect"),
            None,
        )
        if rect is None:
            return ir, []
        try:
            claimed_w = float(rect.get("width") or 0)
            claimed_h = float(rect.get("height") or 0)
        except (TypeError, ValueError):
            return ir, []
        if claimed_w <= 0 or claimed_h <= 0:
            return ir, []

        linears, printed = _positioned_numbers(payload)
        chains = find_chains(linears)
        if not chains:
            return ir, []

        verdicts = {
            "w": cross_check(chains, claimed_w, printed),
            "h": cross_check(chains, claimed_h, printed),
        }
        # One chain, two axes: allowed only when the part is CLAIMED square, where a
        # single run genuinely describes both. Otherwise the axis it fits worse keeps
        # its number and gets the finding instead of an edit.
        square = abs(claimed_w - claimed_h) <= _SQUARE_TOL * max(claimed_w, claimed_h)
        vw, vh = verdicts["w"], verdicts["h"]
        if (not square and vw.status == "corrected" and vh.status == "corrected"
                and vw.chain is not None and vh.chain is not None
                and vw.chain.values == vh.chain.values):
            loser = "h" if abs(vw.chain.total - claimed_w) / claimed_w <= \
                abs(vh.chain.total - claimed_h) / claimed_h else "w"
            keep = verdicts[loser]
            verdicts[loser] = type(keep)(
                "contradicted", None, keep.chain,
                f"{keep.note.split(', and')[0]}; the same chain already explains the other "
                "axis, so this one is reported rather than changed",
            )

        rid = str(rect.get("id") or "plate")
        dims = list(ir.get("dimensions") or [])
        notes: list[dict[str, Any]] = []
        meta_rows: list[dict[str, Any]] = []
        changed = False
        for key, prop, claimed in (("w", "width", claimed_w), ("h", "height", claimed_h)):
            v = verdicts[key]
            if v.chain is not None:
                meta_rows.append({"axis": prop, "status": v.status, **v.chain.to_dict()})
            if v.status == "confirmed":
                continue
            if v.status == "corrected" and v.value:
                # Park the contradicted reading rather than delete it: the number stays
                # in the record, and clearing its target takes it out of the election so
                # `resolve` cannot put it back on the next pass.
                for d in dims:
                    if isinstance(d, dict) and str(d.get("target") or "") == f"{rid}.{prop[0]}":
                        d["target"] = ""
                        d["id"] = f"{d.get('id', 'dim')}_superseded"
                rect[prop] = v.value
                dims.append({
                    "type": "linear", "id": f"chain_{prop[0]}", "value": v.value,
                    "target": f"{rid}.{prop[0]}", "source": "chain_sum",
                })
                changed = True
            if v.status in ("corrected", "contradicted"):
                notes.append({
                    "code": "chain_sum_mismatch",
                    "message_en": (
                        f"Plate {prop}: {v.note}. "
                        + ("The chain has been applied — confirm it is the right span."
                           if v.status == "corrected"
                           else "Not changed; confirm which number applies.")
                    ),
                    "message_ja": (
                        f"板の{'幅' if prop == 'width' else '高さ'}: 寸法列の合計が"
                        f"{v.chain.total:g}mm で、記載値と一致しません。"
                        + ("寸法列の値を採用しました — 対象範囲をご確認ください。"
                           if v.status == "corrected"
                           else "変更していません — どちらが該当するかご確認ください。")
                    ),
                })
        if not notes and not meta_rows:
            return ir, []
        out = dict(ir)
        out["dimensions"] = dims
        if changed:
            out["entities"] = [
                rect if isinstance(e, dict) and str(e.get("id") or "") == rid else e
                for e in (ir.get("entities") or [])
            ]
        meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
        meta["dimension_chains"] = meta_rows
        out["metadata"] = meta
        return out, notes
    except Exception:  # noqa: BLE001 -- a cross-check we cannot run is not a failed job
        return ir, []


def arc_placed(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """Whether the arc relief changed the plate's outline."""
    return before is not after


def apply_sheet_corrections(
    ir: dict[str, Any], *, payload: dict[str, Any], ocr_text: str = "",
    image_path: Path | None = None, vision_images: "list[Path] | None" = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Everything the sheet's own printed numbers can say about a plate we already read.

    Two checks, one seam, so no branch of the pipeline can get one and miss the other:
    the dimension-chain cross-check on the extents, then the arc relief on the outline.
    The chain also establishes the SHEET's scale, which is what lets the relief tell a
    real dimension stack from three numbers that happen to share an x.
    """
    def _plate_size(doc: dict[str, Any]) -> tuple[Any, Any] | None:
        rect = next((e for e in doc.get("entities") or [] if isinstance(e, dict) and e.get("kind") == "rect"), None)
        return (rect.get("width"), rect.get("height")) if rect else None

    size_before = _plate_size(ir)
    ir, notes = apply_chain_cross_check(ir, payload=payload)
    if _plate_size(ir) != size_before:
        # The holes were laid out on the plate the chains just replaced (normaldrawing_2 p2: 130 -> 110 left two
        # holes at y = 116 and 125); the ones now off the part are laid out again on the plate that exists.
        from factory_kernel.hole_normalize import relay_off_plate_holes

        ir, relaid = relay_off_plate_holes(ir)
        notes = [*notes, *relaid]
    ir_before_arc = ir
    try:
        linears, _ = _positioned_numbers(payload)
        chains = find_chains(linears)
        ir, arc = apply_arc_relief(
            ir,
            # `ocr_text_from_ingest`, not a hand-rolled join: it reads `content` OR
            # `text`, and this fallback used to read only `content`.
            #
            # MEASURED 2026-09-10, normaldrawing_1. `ir.metadata.ocr_text` is EMPTY on
            # that job, so the fallback is what runs -- and every chunk the direct-OCR
            # rescue inserts is keyed `text`. On this box the ingest sidecar is degraded,
            # so every job goes through that rescue, so this argument was "" on every job.
            # `radius_callouts` therefore never saw the printed R551/R576,
            # `find_arc_relief` answered "no dimension stack overshoots the part", and a
            # a saddle shipped with its arc uncut: exact envelope, 64 %
            # volume error.
            # The CALLER's text first. Re-deriving it here is how this lane kept
            # ending up with "": MEASURED 2026-09-10, normaldrawing_1 takes the
            # degraded branch, which hands over Pipeline A's grounded IR — whose
            # metadata carries no `ocr_text` — and the payload re-derivation did not
            # recover it either. Meanwhile the pipeline had the sheet's text in a local
            # the whole time, 264 characters of it, containing the R551 and R576 this
            # lane exists to place. Asked directly, the function returns
            # `arc_relief_unplaced` naming R576; asked to find its own text, it returned
            # nothing at all and the 64 % arc stayed uncut with no note.
            ocr_text=ocr_text
            or str((ir.get("metadata") or {}).get("ocr_text") or "")
            or ocr_text_from_ingest(payload),
            linears=linears,
            scale=chains[0].scale if chains else None,
        )
        notes = [*notes, *[c.model_dump() for c in arc]]
        print(f"[factory] arc relief: {len(chains)} chain(s), text {len(ocr_text or '')} chars, "
              f"placed={arc_placed(ir_before_arc, ir)} notes={[c.code for c in arc]}", flush=True)
        if not arc_placed(ir_before_arc, ir):
            # the stack could not place it (rotated numbers, a photographed sheet): the arc is DRAWN
            ink_ir, ink_notes = _arc_cut_from_ink(
                ir, image_path=_cv_detect_page(image_path, vision_images) if image_path else None,
                text=ocr_text or str((ir.get("metadata") or {}).get("ocr_text") or ocr_text_from_ingest(payload)))
            if ink_ir is not ir:
                ir = ink_ir
                notes = [n for n in notes if not (isinstance(n, dict) and n.get("code") == "arc_relief_unplaced")] + ink_notes
    except Exception as exc:  # noqa: BLE001 — a correction we cannot make is not a failed job
        # Fail-soft, but not SILENT. This lane spent a day disabled by a single wrong
        # dictionary key with nothing in any log to say so; a rescue that cannot say it
        # failed is indistinguishable from a drawing that had nothing to correct.
        print(f"[factory] arc relief skipped: {type(exc).__name__}: {exc}", flush=True)
    ir, note_notes = _apply_size_note(ir, ocr_text=ocr_text, image_path=image_path)
    notes = [*notes, *note_notes]
    ir, gauge_notes = _apply_stock_gauge(ir)
    notes = [*notes, *gauge_notes]
    ir = _apply_hole_column(ir, image_path=image_path, text=ocr_text)
    ir = _apply_hole_sizes(ir, image_path=image_path, text=ocr_text)
    ir = _apply_slot_symbols(ir, image_path=image_path)
    # A page was chosen because the document's pages describe DIFFERENT parts. The model
    # is real and is that page's; which page the customer wants is still open, so this
    # keeps the job off quote_ready and names the alternatives.
    meta = payload.get("metadata") or {}
    chosen_page = meta.get("page_autoselected")
    if chosen_page:
        cat = meta.get("page_catalog") or []
        others = ", ".join(
            f"p{e.get('page')} ({'x'.join(str(v) for v in (e.get('overalls') or [])[:1]) or '?'})"
            for e in cat if e.get("page") != chosen_page
        )
        notes.append({
            "code": "page_autoselected",
            "message_en": (
                f"This document's {len(cat)} pages describe different parts, so it was read "
                f"as page {chosen_page} alone. Also in the document: {others or 'none'}. "
                "Select another page to model it instead."
            ),
            "message_ja": (
                f"この文書の{len(cat)}ページはそれぞれ異なる部品です。{chosen_page}ページ目"
                f"のみを読み取りました。他: {others or 'なし'}。"
                "別のページが必要な場合は選択して再実行してください。"
            ),
        })
    return ir, notes


def _apply_hole_column(
    ir: dict[str, Any], *, image_path: "Path | None", text: str = "",
    extra_numbers: "list[float] | None" = None,
) -> dict[str, Any]:
    """A column of holes whose x was only CENTRED goes where the drawn centre line is.

    A layout from a pitch alone (`pitch_centred`) centres the column on the plate, because nothing
    in the pitch says where across the plate the holes sit. A sheet usually prints that distance
    somewhere (a ``9`` between the plate's edge and the hole column), but the OCR has no way to tell
    which number it is. The page can: a column of holes is drawn on a long dash-dot centre line, so
    the x at which ink runs along the column is where the column is
    (`hole_column.column_x_from_ink`). That measured x is only used to CHOOSE among the sheet's own
    printed numbers that fit across the plate (each, and the plate's width minus it): the nearest
    one, and only if it is clearly nearest. Only for one plain plate with a single column of holes
    all placed by centring; ``FACTORY_HOLE_COLUMN=0`` switches it off. Recorded in
    ``metadata.hole_column_from_ink``.
    """
    try:
        from engineering_parser.hole_column import column_x_from_ink
        from engineering_parser.ink_frame import frame_for
        from factory_kernel.merge import parse_ocr_dimensions
        from factory_kernel.switches import switch_on

        if image_path is None or not switch_on("FACTORY_HOLE_COLUMN", default=True):
            return ir
        ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        rects = [e for e in ents if e.get("kind") == "rect"]
        if len(rects) != 1 or len(ents) != 1:
            return ir
        rect = rects[0]
        w_mm, h_mm = float(rect.get("width") or 0), float(rect.get("height") or 0)
        x0, y0 = [float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2]]
        holes = [f for f in (ir.get("features") or [])
                 if isinstance(f, dict) and f.get("kind") == "hole" and f.get("center")]
        if len(holes) < 3 or w_mm <= 0 or h_mm <= 0 or abs(x0) > 1e-9 or abs(y0) > 1e-9:
            return ir
        xs = {round(float(h["center"][0]), 6) for h in holes}
        if len(xs) != 1 or any(h.get("position_source") != "pitch_centred" for h in holes):
            return ir
        current = xs.pop()
        diameters = {round(float(h.get("diameter") or 0), 3) for h in holes}
        cands = {round(current, 3)}
        printed = [d.value for d in parse_ocr_dimensions(text or "") if d.kind == "linear"]
        for value in [*printed, *[float(v) for v in (extra_numbers or [])]]:
            if not (0 < value < w_mm) or round(value, 3) in diameters:
                continue
            cands.update((round(value, 3), round(w_mm - value, 3)))
        cands = sorted(c for c in cands if 0 < c < w_mm)
        page, frame = frame_for(Path(image_path), (w_mm, h_mm), None)
        if frame is None:
            return ir
        ys = [float(h["center"][1]) for h in holes]
        measured = column_x_from_ink(page, frame, (w_mm, h_mm), min(ys), max(ys))
        if measured is None:
            return ir
        ranked = sorted(cands, key=lambda c: abs(c - measured))
        best = ranked[0]
        source = "read"
        if abs(best - measured) > HOLE_COLUMN_TOLERANCE_MM:
            # No printed number is near the drawn centre line (the OCR and the model both missed it):
            # the measurement itself, to the nearest half millimetre, still beats a guess at the middle.
            # It stays marked as a layout guess, not as read.
            best, source = round(measured * 2) / 2.0, "pitch_centred"
            if abs(best - round(current, 3)) < 1.0 or not (0 < best < w_mm):
                return ir
        elif len(ranked) > 1 and abs(ranked[1] - measured) - abs(best - measured) < HOLE_COLUMN_CLEARLY_MM:
            return ir                                   # two printed numbers are as near: not decided
        if abs(best - round(current, 3)) < 1e-6:
            return ir
        out = dict(ir)
        out["features"] = [
            {**f, "center": [best, f["center"][1]], "position_source": source}
            if isinstance(f, dict) and f.get("kind") == "hole" and f.get("center") else f
            for f in ir.get("features") or []
        ]
        meta = dict(out.get("metadata") or {})
        meta["hole_column_from_ink"] = {
            "from_x": current, "to_x": best, "holes": len(holes), "measured_x": round(measured, 2),
            "printed": source == "read",
        }
        out["metadata"] = meta
        print(f"[factory] hole column: centre line measured at x={measured:.2f} mm, "
              f"moved {len(holes)} holes from x={current:g} to the printed {best:g}", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- a column we cannot place stays where it was
        print(f"[factory] hole column skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir


#: How far (mm) the measured centre line may be from a printed number for that number to be chosen.
HOLE_COLUMN_TOLERANCE_MM = float(os.environ.get("FACTORY_HOLE_COLUMN_TOLERANCE_MM", "0.8"))
#: How much nearer (mm) the chosen number must be than the next one.
HOLE_COLUMN_CLEARLY_MM = float(os.environ.get("FACTORY_HOLE_COLUMN_CLEARLY_MM", "0.6"))


def _apply_hole_sizes(
    ir: dict[str, Any], *, image_path: "Path | None", text: str = ""
) -> dict[str, Any]:
    """Each hole gets the diameter its drawn symbol shows (``engineering_parser/hole_sizes.py``).

    The layout from the sheet's chains places holes but copies a neighbour's diameter onto the
    ones it adds. The sizes the sheet can mean are a short list -- the diameters already on the
    model's holes plus the ones its callouts state -- and the page, at its own scale, says which
    of them each hole is. Only for one plain plate with at least two sizes on offer; a hole the
    ink does not settle keeps what it had. ``FACTORY_HOLE_SIZES=0`` switches it off. Recorded in
    ``metadata.hole_diameters_from_ink``; a hole measured here is no longer a COPIED diameter.
    """
    try:
        from engineering_parser.hole_sizes import fit_hole_diameters
        from engineering_parser.ink_frame import frame_for
        from factory_kernel.hole_pattern import parse_counted_hole_callouts
        from factory_kernel.switches import switch_on

        if image_path is None or not switch_on("FACTORY_HOLE_SIZES", default=True):
            return ir
        ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        rects = [e for e in ents if e.get("kind") == "rect"]
        if len(rects) != 1 or any(e.get("kind") in ("polygon", "path") for e in ents):
            return ir
        rect = rects[0]
        w_mm, h_mm = float(rect.get("width") or 0), float(rect.get("height") or 0)
        x0, y0 = [float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2]]
        holes: list[tuple[str, float, float, float]] = []
        for f in ir.get("features") or []:
            if isinstance(f, dict) and f.get("kind") == "hole" and f.get("center"):
                try:
                    holes.append((str(f.get("id") or ""), float(f["center"][0]) - x0,
                                  float(f["center"][1]) - y0, float(f.get("diameter") or 0)))
                except (TypeError, ValueError, IndexError):
                    continue
        if not holes or w_mm <= 0 or h_mm <= 0:
            return ir
        candidates = [d for _i, _x, _y, d in holes if d > 0]
        candidates += [float(c.diameter) for c in parse_counted_hole_callouts(text or "")]
        if len({round(c, 3) for c in candidates}) < 2:
            return ir                                   # one size on offer: nothing to choose
        page, frame = frame_for(Path(image_path), (w_mm, h_mm), [(x, y, d) for _i, x, y, d in holes])
        if frame is None:
            return ir
        sized = fit_hole_diameters(page, frame, holes, candidates)
        if not sized:
            return ir
        current = {i: c for i, _x, _y, c in holes}
        changed = {hid: d for hid, d in sized.items() if abs(d - current.get(hid, d)) > 1e-6}
        out = dict(ir)
        out["features"] = [
            {**f, "diameter": sized[str(f.get("id") or "")]}
            if isinstance(f, dict) and f.get("kind") == "hole" and str(f.get("id") or "") in sized else f
            for f in ir.get("features") or []
        ]
        meta = dict(out.get("metadata") or {})
        meta["hole_diameters_from_ink"] = {
            "checked": len(sized), "changed": len(changed), "frame": frame.source,
        }
        copied = meta.get("hole_diameters_copied")
        if isinstance(copied, dict):
            left = [i for i in (copied.get("ids") or []) if i not in sized]
            if left:
                by_id = {str(f.get("id") or ""): f for f in out["features"] if isinstance(f, dict)}
                meta["hole_diameters_copied"] = {
                    **copied, "count": len(left), "ids": left,
                    "diameters": sorted({float(by_id[i].get("diameter") or 0) for i in left if i in by_id}),
                }
            else:
                meta.pop("hole_diameters_copied", None)
        out["metadata"] = meta
        print(f"[factory] hole sizes: {len(sized)} hole(s) measured from the page, {len(changed)} changed "
              f"({frame.source} frame, {frame.scale:.2f} px/mm)", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- a size we cannot measure stays as it was
        print(f"[factory] hole sizes skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir


def _apply_corner_radii(
    ir: dict[str, Any], *, image_path: "Path | None", text: str = "", extra_radii: "list[float] | None" = None
) -> dict[str, Any]:
    """Each corner of a plain plate takes the radius its drawn outline shows.

    A plate read as a rectangle has four sharp corners whatever the sheet drew. The radii the
    sheet can mean are the ``R`` values its own text states; the page, at its own scale
    (``engineering_parser/corner_radii.py``), says which corner is rounded and by which. Only
    for one plain rectangle; a corner the ink does not settle stays square. The rectangle
    becomes the same closed path a stated corner radius already builds
    (``paths.rounded_rect_path``). ``FACTORY_CORNER_RADII=0`` switches it off. Recorded in
    ``metadata.corner_radii_from_ink``.

    It runs from `_read_plate_from_page`, AFTER the bend look has declined to form the part: the plan
    view of a bracket is its WEB, whose free corners belong on the formed part, and a plate already
    turned into a rounded path can no longer be turned into a bracket. ``extra_radii`` are the radii the
    model read off the page's callouts (`bend_look.ask_callouts`); the ink must agree with each.
    """
    try:
        from engineering_parser.corner_radii import fit_corner_radii
        from engineering_parser.ink_frame import frame_for
        from factory_kernel.merge import parse_ocr_dimensions
        from factory_kernel.paths import rounded_rect_path
        from factory_kernel.switches import switch_on

        if image_path is None or not switch_on("FACTORY_CORNER_RADII", default=True):
            return ir
        ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        rects = [e for e in ents if e.get("kind") == "rect"]
        if len(rects) != 1 or len(ents) != 1:
            return ir
        rect = rects[0]
        w_mm, h_mm = float(rect.get("width") or 0), float(rect.get("height") or 0)
        x0, y0 = [float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2]]
        if w_mm <= 0 or h_mm <= 0 or abs(x0) > 1e-9 or abs(y0) > 1e-9:
            return ir
        radii = [d.value for d in parse_ocr_dimensions(text or "") if d.kind == "radius" and d.value > 0]
        radii += [float(v) for v in (extra_radii or []) if v > 0]
        if not radii:
            return ir
        holes = [
            (float(f["center"][0]), float(f["center"][1]), float(f.get("diameter") or 0))
            for f in ir.get("features") or []
            if isinstance(f, dict) and f.get("kind") == "hole" and f.get("center")
        ]
        page, frame = frame_for(Path(image_path), (w_mm, h_mm), holes)
        if frame is None:
            return ir
        found = fit_corner_radii(page, frame, (w_mm, h_mm), radii)
        if not found:
            return ir
        out = dict(ir)
        pid = str(rect.get("id") or "plate")
        out["entities"] = [rounded_rect_path(w_mm, h_mm, found, eid=pid)]
        # A rectangle's extent dimensions were resolved by evidence rank, so a stray `plate.w = 8` lost to
        # the printed 30; a path cannot apply them at all and would report every one as unapplied. The
        # ones that agree with the extent stay; the losers are dropped, as they effectively were.
        def _keeps(d: Any) -> bool:
            if not isinstance(d, dict):
                return True
            root, _, prop = str(d.get("target") or "").partition(".")
            if root != pid or prop.lower() not in ("w", "h"):
                return True
            try:
                return abs(float(d.get("value")) - (w_mm if prop.lower() == "w" else h_mm)) <= 0.5
            except (TypeError, ValueError):
                return True

        out["dimensions"] = [d for d in (ir.get("dimensions") or []) if _keeps(d)]
        meta = dict(out.get("metadata") or {})
        meta["corner_radii_from_ink"] = {"corners": found, "frame": frame.source}
        out["metadata"] = meta
        print(f"[factory] corner radii: {found} ({frame.source} frame, {frame.scale:.2f} px/mm)", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 -- a corner we cannot measure stays square
        print(f"[factory] corner radii skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir


def _apply_slot_symbols(ir: dict[str, Any], *, image_path: "Path | None") -> dict[str, Any]:
    """Holes the page DRAWS as slots become slots (``engineering_parser/slot_symbols.py``).

    Position and width stay with the chain / callout that placed the hole; the ink decides
    only round versus obround and how long. Fail-soft and silent when there is nothing to
    judge: one plain plate, holes with a position and a diameter, a readable page.
    ``FACTORY_SLOT_SYMBOLS=0`` switches it off. What was done is recorded in
    ``metadata.slots_from_ink``; the operator's note is derived from that record
    (``standing_notes``), so it survives the commit's reset.
    """
    try:
        from engineering_parser.slot_symbols import fit_hole_symbols
        from factory_kernel.switches import switch_on

        if image_path is None or not switch_on("FACTORY_SLOT_SYMBOLS", default=True):
            return ir
        ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        rects = [e for e in ents if e.get("kind") == "rect"]
        if len(rects) != 1 or any(e.get("kind") in ("polygon", "path") for e in ents):
            return ir
        rect = rects[0]
        w_mm, h_mm = float(rect.get("width") or 0), float(rect.get("height") or 0)
        x0, y0 = [float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2]]
        if w_mm <= 0 or h_mm <= 0:
            return ir
        holes: list[tuple[str, float, float, float]] = []
        for f in ir.get("features") or []:
            if isinstance(f, dict) and f.get("kind") == "hole" and f.get("center"):
                try:
                    holes.append((str(f.get("id") or ""), float(f["center"][0]) - x0,
                                  float(f["center"][1]) - y0, float(f.get("diameter") or 0)))
                except (TypeError, ValueError, IndexError):
                    continue
        if not holes:
            return ir
        from engineering_parser.ink_frame import frame_for

        # The part's contour when it is trustworthy, else the hole pattern's match -- so a slot on
        # a thin strip (whose contour is lost among its dimension lines) is still judged.
        from engineering_parser.geometry_cv import detect_part_outline

        # The part's own contour first (as before ink_frame existed: it is what a slot on a plain plate
        # was always judged against); the mapping from the page's rectangle or the hole pattern only
        # where the contour is lost, which is a thin strip among its dimension lines.
        bbox = None
        try:
            outline, _rej, _notes = detect_part_outline(Path(image_path), expect_aspect=w_mm / h_mm)
            if outline is not None:
                bx0, by0, bx1, by1 = outline.px_bbox
                sx_, sy_ = (bx1 - bx0) / w_mm, (by1 - by0) / h_mm
                if sx_ > 0 and sy_ > 0 and abs(sx_ - sy_) / max(sx_, sy_) <= 0.10:
                    bbox = outline.px_bbox
        except Exception:  # noqa: BLE001 -- no contour: fall back to the mapping
            bbox = None
        if bbox is None:
            _page, frame = frame_for(Path(image_path), (w_mm, h_mm), [(x, y, d) for _i, x, y, d in holes])
            if frame is None:
                return ir
            bbox = (frame.tx, frame.ty - frame.sy * h_mm, frame.tx + frame.scale * w_mm, frame.ty)
        fits = fit_hole_symbols(
            Path(image_path), plate_bbox_px=bbox, plate_mm=(w_mm, h_mm), holes=holes
        )
        slots = {hid: fit for hid, fit in fits.items() if fit.is_slot}
        if not slots:
            return ir
        # Slots of one width on one axis are one slot size: the ink resolves a length to
        # about half a millimetre, a drawing states whole millimetres.
        dia_of = {hid: dia for hid, _x, _y, dia in holes}
        lengths: dict[tuple[float, float], list[float]] = {}
        for hid, fit in slots.items():
            lengths.setdefault((round(dia_of[hid], 2), fit.angle_deg), []).append(fit.length_mm)
        final_len = {
            key: float(math.floor(statistics.median(vals) + 0.5)) for key, vals in lengths.items()
        }
        out_features = []
        done: list[dict[str, Any]] = []
        for f in ir.get("features") or []:
            hid = str(f.get("id") or "") if isinstance(f, dict) else ""
            if hid in slots:
                fit = slots[hid]
                length = final_len[(round(dia_of[hid], 2), fit.angle_deg)]
                width = dia_of[hid]
                f = {
                    "kind": "feature",
                    "id": hid,
                    "feature_type": "slot",
                    "center": f.get("center"),
                    "params": {"length": max(length, width + 1.0), "width": width,
                               "angle": fit.angle_deg},
                    "source": "ink",
                    "status": "proposed",
                    "position_source": f.get("position_source") or "read",
                }
                done.append({"id": hid, "length": f["params"]["length"], "width": width,
                             "angle": fit.angle_deg, "score": fit.slot_score})
            out_features.append(f)
        out = dict(ir)
        out["features"] = out_features
        meta = dict(out.get("metadata") or {})
        meta["slots_from_ink"] = {"count": len(done), "slots": done}
        out["metadata"] = meta
        print(f"[factory] slot symbols: {len(done)} hole(s) drawn as slots "
              f"({', '.join(str(d['width']) + 'x' + str(d['length']) for d in done[:4])})", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001 — a shape we cannot judge stays a hole
        print(f"[factory] slot symbols skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir


def _apply_size_note(
    ir: dict[str, Any], *, ocr_text: str, image_path: "Path | None"
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The sheet's size note, when the OCR lane read no thickness at all.

    Runs ONLY on that condition. A harvested gauge is a number off the page and outranks
    anything a model says, so this never competes with one — it fills a hole.

    MEASURED 2026-09-10. 3d_3_2's note "9t x 100 x 360" is absent from the OCR entirely
    while the harvest returns 6.0 out of the noise `ヨーł6`; 3d_4_1's table row reads
    `７ｏＸＳｏゝiＳぇiぱ`. Asked as one bounded question the VLM returned thickness 9 for
    both, which is what each sheet prints.

    Fail-soft and silent-never: switch off, no page, no endpoint, an unreadable note or an
    implausible number and the IR is returned untouched.
    """
    def _skip(why: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        # Declining is fine; declining SILENTLY is how a lane sits dead for a week.
        print(f"[factory] size note re-read: {why}", flush=True)
        return ir, []

    try:
        from note_reread import note_reread_enabled, read_size_note

        if not note_reread_enabled():
            return ir, []          # off is not news
        if image_path is None:
            return _skip("no page handed to the corrections")
        from factory_kernel.merge import harvest_sheet_thickness

        harvested = harvest_sheet_thickness(ocr_text or "")
        if harvested is not None:
            # the page said it; a model does not get to argue
            return _skip(f"the text already gives {harvested:g} mm")
        note = read_size_note(image_path)
        if not note or "thickness_mm" not in note:
            return _skip("the note could not be read")
        t = float(note["thickness_mm"])
        add = next(
            (o for o in (ir.get("ops") or [])
             if isinstance(o, dict) and str(o.get("op") or "add").lower() == "add"
             and float(o.get("height") or 0) > 0),
            None,
        )
        if add is None:
            return _skip("no add op to apply it to")
        # NOT "already t, nothing to do". The height is only half of it: `_apply_ocr_to_ir`
        # runs after this and rewrites EVERY extrude to whatever
        # `resolve_authoritative_thickness` says, and that falls back to a thickness
        # DIMENSION carried on the IR. MEASURED 2026-09-10 on 3d_3_2: this lane read 9,
        # the op was already 9, it declined as a no-op — and the job shipped 12, twice,
        # because the side view's 12 was still the only thickness dimension on the IR.
        # So the note has to be written down as a dimension, not just applied to an op.
        dims = [d for d in (ir.get("dimensions") or []) if isinstance(d, dict)]

        def _is_thickness(d: dict) -> bool:
            tid = str(d.get("id") or "").lower()
            tgt = str(d.get("target") or "").lower()
            return (tid in {"ocr_thickness", "thickness", "t"}
                    or tgt in {"thickness", "t"} or tgt.endswith(".t"))

        competing = [d for d in dims if _is_thickness(d)
                     and abs(float(d.get("value") or 0) - t) > 1e-9]
        height_ok = abs(float(add.get("height") or 0) - t) < 1e-9
        stated = any(_is_thickness(d) and abs(float(d.get("value") or 0) - t) < 1e-9
                     for d in dims)
        if height_ok and stated and not competing:
            return _skip(f"already {t:g} mm and stated as one")
        was = float(add.get("height") or 0)
        out = dict(ir)
        out["ops"] = [dict(o) if o is not add else {**o, "height": t}
                      for o in (ir.get("ops") or [])]
        # Drop the thickness dimensions that disagree and state this one, so the later
        # pass resolves to the note rather than to the side view's web. The note gives a
        # MATERIAL gauge; a number lifted off a side view is a length that was guessed to
        # be one, which is why this outranks it rather than merely joining it.
        out["dimensions"] = [d for d in dims if not (_is_thickness(d) and d in competing)]
        out["dimensions"].append({
            "type": "linear", "id": "note_thickness", "value": t,
            "target": "thickness", "source": "vlm",
        })
        meta = dict(out.get("metadata") or {})
        meta["size_note_reread"] = {"thickness_mm": t, "was": was,
                                    "spans_mm": [note.get("span_a_mm"), note.get("span_b_mm")]}
        meta["thickness_source"] = "size_note_vlm"
        # The fabrication flag the merge raised was about the height this re-read has
        # just replaced; left in place it would block a measured-good thickness (3d_3_2,
        # t=9) as fabricated. The re-read carries its own standing note instead, so the
        # job still goes to review (audit 2026-09-24, C1).
        fab = [d for d in (meta.get("fabricated_dimensions") or []) if d != "thickness"]
        if fab:
            meta["fabricated_dimensions"] = fab
        else:
            meta.pop("fabricated_dimensions", None)
        out["metadata"] = meta
        print(f"[factory] size note re-read: thickness {was} -> {t}", flush=True)
        return out, [{
            "code": "thickness_from_size_note",
            "message_en": (
                f"No thickness could be read from the drawing's text, so the material "
                f"size note was re-read and gives {t:g} mm (the model was using {was:g}). "
                "Confirm against the sheet before quoting."
            ),
            "message_ja": (
                f"図面の文字から板厚を読み取れなかったため、"
                f"材料サイズの記載を再読みして {t:g} mm としました"
                f"（従前は {was:g}）。見積前に図面でご確認ください。"
            ),
        }]
    except Exception as exc:  # noqa: BLE001 — a rescue never costs the job
        print(f"[factory] size note re-read skipped: {type(exc).__name__}: {exc}", flush=True)
        return ir, []


def _apply_stock_gauge(
    ir: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A thickness nobody read is a thickness a mill actually rolls.

    Measured 2026-09-07 on normaldrawing_2 sheet 2: the sheet says `ミガキ t3.2にて`, the
    OCR returns `も32` with the decimal gone and no zoom recovers it, so the harvest
    correctly finds nothing — and the extrude then carried the vision model's 3.0, a
    number printed nowhere and rolled by nobody, with no clarify against it.
    """
    from factory_kernel.merge import harvest_sheet_thickness

    try:
        add = next(
            (o for o in (ir.get("ops") or [])
             if isinstance(o, dict) and str(o.get("op") or "add").lower() == "add"
             and float(o.get("height") or 0) > 0),
            None,
        )
        if add is None:
            return ir, []
        height = float(add["height"])
        read = harvest_sheet_thickness(
            str((ir.get("metadata") or {}).get("ocr_text") or "")
        )
        snapped, note = snap_proposed_gauge(
            height,
            source=thickness_provenance(ir.get("dimensions") or []),
            read_gauge=read,
        )
        if note is None:
            return ir, []
        out = dict(ir)
        meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
        # The note's RECORD, written whether or not the value moved: `standing_notes`
        # re-derives `gauge_unread` from it, because the clarify item alone is erased at
        # the API commit point (audit 2026-09-24, A1).
        meta["gauge_unread"] = {"proposed": height, "used": snapped}
        if snapped != height:
            out["ops"] = [
                {**o, "height": snapped}
                if o is add or (isinstance(o, dict) and o.get("profile") == add.get("profile")
                                and str(o.get("op") or "add").lower() == "add")
                else o
                for o in (ir.get("ops") or [])
            ]
            meta["stock_gauge_snap"] = {"from": height, "to": snapped}
        out["metadata"] = meta
        return out, [{
            "code": "gauge_unread",
            "message_en": (
                f"Material thickness: {note}. Confirm the gauge before quoting — it sets "
                "the material cost and the bend allowance."
            ),
            "message_ja": (
                f"板厚: 図面から読み取れなかった値です（{height:g} mm）。"
                + (f"最も近い標準板厚 {snapped:g} mm として扱いました。"
                   if snapped != height else "")
                + "見積前に必ず板厚をご確認ください。"
            ),
        }]
    except Exception:  # noqa: BLE001
        return ir, []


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
    from factory_kernel.hole_normalize import (
        promote_flush_bosses_to_holes,
        promote_inner_circles_to_holes,
        reconcile_grid_pitches,
        reconcile_pitch_bound_as_coordinate,
    )
    from factory_kernel.hole_pattern import parse_hole_pattern as _php

    # A pitch the model bound as one hole's coordinate is settled HERE, for the reason
    # this head exists: it was first hooked into the main route's Dimension Assignment,
    # and KS-225 -- `180 -> h1.center.x` on a pair stacked at x = 90 -- never reached it,
    # because its vision result came back degraded and that route returns early
    # (2026-09-11). Both routes run this head; a rule that only one route sees is the
    # divergence the docstring above describes. Idempotent, so the main route's own
    # normalize pass having already settled it costs nothing.
    ir, pitch_notes = reconcile_pitch_bound_as_coordinate(ir)
    ir, grid_notes = reconcile_grid_pitches(ir)
    pitch_notes = [*pitch_notes, *grid_notes]
    # A circle drawn inside the part that no op extrudes is a bore, and every emitter
    # ignores it -- so it becomes a hole here, once, where all of them can see it.
    ir, promoted_bores = promote_inner_circles_to_holes(ir, position_source="vlm_proposed")
    if promoted_bores:
        print(f"[factory] promoted inner circles to holes: {promoted_bores}", flush=True)
    # So is a round "boss" that rises no higher than the sheet it sits in -- and it must be
    # a hole BEFORE the CV pass below, which keeps a bore it did not measure but replaces
    # every feature it does not recognise as one (250-260625-969-BIN, 2026-09-25).
    ir, flush_bosses = promote_flush_bosses_to_holes(ir)
    if flush_bosses:
        print(f"[factory] bosses no taller than the sheet read as holes: "
              f"{[b['id'] for b in flush_bosses]}", flush=True)
    if pitch_notes:
        clarify = list(ir.get("clarify") or [])
        clarify.extend(pitch_notes)
        ir["clarify"] = clarify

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

    from engineering_parser.cv_live import family_for_bolt_repair

    # A disk outline, not a hole count, is what makes an unknown part a disk (E1).
    family = family_for_bolt_repair(part_family_hint, ir, bolt_ocr)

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


#: Verify codes a targeted repair operator can actually act on.
REPAIRABLE_CODES = {
    "bend_geometry", "path_geometry_invalid", "dimension_target_not_a_rect",
    "outline_self_crossing",
}


def _perimeter_holes_resolve(ir: Any, ocr_text: str) -> bool:
    """Whether the described perimeter pattern resolves for this part."""
    try:
        from factory_kernel.cad_j_repair import _repair_perimeter_holes

        return _repair_perimeter_holes(ir.model_dump(), ocr_text) is not None
    except Exception:  # noqa: BLE001 -- a repair is a help, never a gate
        return False


def repair_verifies_better(before: Any, after: Any, declared: Any) -> bool:
    """Did this repair improve the model? Asked of the ISSUES, not only of the score.

    The score is an aggregate, and an aggregate can hide the thing you are asking about.
    MEASURED 2026-09-12 on a plate whose outline crossed itself AND whose hole count was
    short: the rebuild worked -- the self-crossing boundary became a rectangle and the
    hard `outline_self_crossing` error was replaced by the honest `outline_rebuilt`
    declaration -- but the unmet hole count pinned the score at 0.30 on both sides, so
    `after.score > before.score` was false and the repair was thrown away. The operator
    kept a boundary the drawing does not contain because of an unrelated problem with
    the holes. On real customer sheets, having two faults at once is the ordinary case.

    So a repair is also better when it strictly RETIRED a problem and introduced nothing
    it did not declare about itself. `declared` is the repair's own clarify list, which
    is why this needs no list of codes to be maintained: a repair that announces what it
    changed is allowed to raise exactly that, and anything else it introduces is a
    regression and rejected.
    """
    if after.ok or after.score > before.score:
        return True
    was = {i.code for i in before.issues}
    now = {i.code for i in after.issues}
    retired = was - now
    introduced = now - was
    if not retired:
        return False
    return introduced <= {c.code for c in (declared or [])}


#: How a page's standing notes are marked when they are handed to a crop of one part
#: on it, so a reader can tell the sheet's own words from the part's.
SHEET_NOTE_MARK = "[sheet notes]\n"
SHEET_NOTE_JOIN = "\n\n"
#: How far past a part's own outline its crop reaches, as a fraction of the part. A
#: drawing puts the dimension chains, the quantity box and the hole callouts in the
#: white AROUND the part, and a crop that stops at the outline throws all of them away.
PART_CROP_PAD_FRAC = 0.45


def _padded_part_box(
    box: tuple[float, float, float, float],
    others: list[tuple[float, float, float, float]],
) -> tuple[float, float, float, float]:
    """``box`` grown to take in the numbers drawn around it, without taking in a peer.

    Padding is what makes a cropped part readable -- its dimensions live outside it --
    and too much padding undoes the split, because a crop that reaches its neighbour
    shows two parts again. So each side grows by a fraction of the part, and then stops
    at the midline between this part and the nearest one on that side.
    """
    x0, y0, x1, y1 = box
    pad_x = max(0.0, (x1 - x0)) * PART_CROP_PAD_FRAC
    pad_y = max(0.0, (y1 - y0)) * PART_CROP_PAD_FRAC
    left, right = x0 - pad_x, x1 + pad_x
    top, bottom = y0 - pad_y, y1 + pad_y
    for ox0, oy0, ox1, oy1 in others:
        if (ox0, oy0, ox1, oy1) == tuple(box):
            continue
        if ox1 <= x0:                       # a peer to the LEFT
            left = max(left, (ox1 + x0) / 2.0)
        elif ox0 >= x1:                     # to the RIGHT
            right = min(right, (x1 + ox0) / 2.0)
        if oy1 <= y0:                       # ABOVE
            top = max(top, (oy1 + y0) / 2.0)
        elif oy0 >= y1:                     # BELOW
            bottom = min(bottom, (y1 + oy0) / 2.0)
    return (max(0.0, left), max(0.0, top), min(1.0, right), min(1.0, bottom))


def _repair_child_page(
    ir_dict: dict[str, Any], *, cv_page: Path | None, page_text: str = "",
    doc_text: str = "",
) -> dict[str, Any]:
    """Give one page of a multi-part document the repair a single-page job would get.

    The same rule, `repair_verifies_better`, and the same operators: a child is not a
    special case, it is a job that happens to be a page. Returns the IR unchanged when
    there is nothing to repair or the repair did not earn its place -- so a page that
    was already right is untouched, and one that cannot be helped is still modelled.
    """
    if not ir_dict:
        return ir_dict
    try:
        parsed = parse_sketch_ir(ir_dict)
        if parsed.ir is None:
            return ir_dict
        meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
        own = str(meta.get("ocr_text") or "")
        # The page's own doc-lane text FIRST: it is what names the bend, the gauge and
        # the material, and the child carries only what ingest read off the image.
        # Joined rather than chosen, so nothing the child did read is thrown away.
        ocr_text = "\n".join(t for t in (str(page_text or ""), own) if t.strip())
        # THE DOCUMENT'S text, carried for the BORE alone. A part read from its own page
        # has every number that PLACES its holes and, on KS-452, none that SIZES them --
        # the sheet writes `13 φ` once, on another page. Stamped rather than joined into
        # `ocr_text`, because another page's dimensions inside this child's text would
        # poison the constraint graph that sets its plate size.
        if doc_text.strip() and isinstance(ir_dict.get("metadata"), dict):
            ir_dict["metadata"]["document_ocr_text"] = doc_text[:4000]
            parsed = parse_sketch_ir(ir_dict)
            if parsed.ir is None:
                return ir_dict
        report = verify_with_reprojection(parsed.ir, cv_page=cv_page, ocr_text=ocr_text)
        repaired = repair_unbuildable_geometry(
            parsed.ir, report, ocr_text=ocr_text, cv_page=cv_page
        )
        if repaired is None:
            return ir_dict
        out = repaired[0].model_dump(mode="json")
        md = out.get("metadata")
        if isinstance(md, dict):
            md["child_page_repaired"] = True
        return out
    except Exception:  # noqa: BLE001 -- a repair is a help, never a gate
        return ir_dict


def _feature_count(ir: dict[str, Any]) -> int:
    return sum(
        1 for f in (ir.get("features") or [])
        if isinstance(f, dict) and f.get("kind") in ("hole", "feature", "rect_cutout")
    )


def _declare_features_dropped(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """A repair that leaves fewer features says how many, on the record.

    The acceptance rule compares verify reports, and a repair that deletes holes can
    verify BETTER: the L-profile rebuild returns `features: []`, and with no `n-φ` callout
    nothing counts the holes that went. Three located holes vanished under a score that
    rose from 0.65 to 0.9 (audit 2026-09-24, E3). The repair is still allowed -- it is how
    a flat plate becomes the formed part the drawing folds -- but it can no longer do so
    silently: `standing_notes` reports `features_dropped_by_repair` until the operator
    confirms.
    """
    lost = _feature_count(before) - _feature_count(after)
    if lost > 0 and isinstance(after, dict):
        meta = dict(after.get("metadata") or {}) if isinstance(after.get("metadata"), dict) else {}
        meta["features_dropped_by_repair"] = int(meta.get("features_dropped_by_repair") or 0) + lost
        after = {**after, "metadata": meta}
    return after


def repair_unbuildable_geometry(
    ir: Any,
    report: Any,
    *,
    ocr_text: str,
    cv_page: Path | None = None,
    vision_degraded: bool = False,
) -> tuple[Any, Any] | None:
    """Run the repair loop over geometry the verifier says cannot be built.

    Accepted only when it verifies BETTER -- `repair_verifies_better`, the one rule
    `try_verified_repair` also applies; returns ``None`` when there is nothing to repair
    or the repair did not earn its place.

    ON EVERY ROUTE, and that is the whole point of it living here. The Mechanical Review
    stage owned this call, and the degraded-VLM and OCR-fallback branches return through
    `finalize_verified` long before that stage — so a drawing whose VLM lane failed could
    never be repaired. MEASURED 2026-09-12: an a flange kept `path_geometry_invalid`
    and a score of 0.00 through two runs while the repair that fixes it sat one branch
    away. The same class of miss is recorded verbatim above `_REPAIRABLE` in the review
    stage — an operator that exists but cannot be reached — and this is that comment's
    second instance.
    """
    # A STATED PATTERN IS NOT A VERIFY FAILURE, and waiting for one never places it.
    #
    # MEASURED 2026-09-14 on KS-452. The perimeter operator was gated behind
    # `feature_count_underfit`, and the child page that draws the 308 plate never raises
    # it: `_expected_feature_count` reads `n-φd` callouts and is deliberately blind to a
    # count written in prose, so a page whose holes exist ONLY in its description expects
    # none, cannot underfit, and verifies clean with one hole. Three rebuilds went by
    # with the operator resolving all twelve when asked directly and the gate never
    # opening. Sixth instance of the same class of miss.
    #
    # So this one is offered on its OWN terms -- whenever the sheet states a pattern this
    # part has not got -- rather than as an answer to a complaint. `repair_verifies_better`
    # still decides, so a clean part can only stay clean or improve.
    if _perimeter_holes_resolve(ir, ocr_text):
        from factory_kernel.cad_j_repair import _repair_perimeter_holes

        candidate = _repair_perimeter_holes(ir.model_dump(), ocr_text)
        parsed = parse_sketch_ir(candidate) if candidate else None
        if parsed is not None and parsed.ir is not None:
            fresh = verify_with_reprojection(
                parsed.ir, cv_page=cv_page, ocr_text=ocr_text,
                vision_degraded=vision_degraded,
            )
            if repair_verifies_better(report, fresh, parsed.clarify):
                return parsed.ir, fresh
    # Unchanged below this line: the hole count still does NOT open this gate. Admitting
    # it lets `hole_count` answer the same complaint with an evenly-spaced row down the
    # midline -- MEASURED 2026-09-14, a drawing that honestly reported "4 called out, 1
    # modelled" became four holes at invented positions reading `verify_ok: True`, which
    # `test_pipeline_characterization` caught twice. The pattern above is placed because
    # the drawing says WHERE; a bare count never will be.
    if report.ok or not ({i.code for i in report.issues} & REPAIRABLE_CODES):
        return None
    from factory_kernel.cad_j_repair import repair_ir_from_verify

    candidate = repair_ir_from_verify(
        ir.model_dump(), ocr_text, skip=frozenset({"hole_count", "dimension_match"}),
    )
    if not candidate:
        return None
    candidate = _declare_features_dropped(ir.model_dump(), candidate)
    parsed = parse_sketch_ir(candidate)
    # `parsed.ir`, NOT `parsed.ok`: a repair that DECLARES itself carries a clarify item
    # (`outline_rebuilt`), and `parse_sketch_ir` reports ok=False for any clarify at all.
    # Requiring ok therefore rejected exactly the repairs that are honest about what they
    # changed. Whether the candidate is better is the verify comparison below, and that
    # is the only question this rule should be asking.
    if parsed.ir is None:
        return None
    fresh = verify_with_reprojection(
        parsed.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=vision_degraded
    )
    if repair_verifies_better(report, fresh, parsed.clarify):
        return parsed.ir, fresh
    return None


def _adopt_stated_bores(
    ir_dict: dict[str, Any],
    sidecar: dict[str, Any],
    polygon: list[Any],
    w: float,
    h: float,
    ocr_text: str,
) -> None:
    """Put the holes where the FILE draws them, when the sheet agrees they are there.

    The same heavy ink that states the boundary states the bores, and in the same frame,
    so once the outline is adopted the holes come almost free. What is not free is the
    right to believe them: a drawn ring could be a washer face, a counterbore edge, or a
    detail view. So the sheet has to corroborate -- its own `n-φd` callout must agree
    on BOTH the count and the diameter, and if it does not, nothing is touched.

    MEASURED 2026-09-12 on 7098-TN. The file's three rings are (64.9, 160.0),
    (64.9, 60.0) and (284.9, 145.0) at 24.4 mm; the sheet says `3-φ24.5` and the plate
    is 338 x 210. Every centre lands within 0.1 mm. What shipped instead were the VLM's
    (65,100) (118,50) (220,130) -- two of them outside the part, which is where
    `holes_off_plate` came from.

    The positions are the file's; the DIAMETER stays the sheet's stated φ. A printed
    callout outranks a measured edge, exactly as it does for slot width -- the ring is
    drawn at the hole's edge and reads a fraction small.
    """
    bores = sidecar.get("bores") or []
    if not bores or w <= 0 or h <= 0:
        return
    try:
        from factory_kernel.hole_pattern import parse_hole_pattern
    except Exception:  # noqa: BLE001
        return
    stated = parse_hole_pattern(ocr_text or "")
    count = int(getattr(stated, "count", 0) or 0)
    diameter = float(getattr(stated, "diameter", 0) or 0)
    if count != len(bores) or diameter <= 0:
        return                      # the sheet does not corroborate what was drawn

    ox = [float(p[0]) for p in polygon]
    oy = [float(p[1]) for p in polygon]
    x0, x1, y0, y1 = min(ox), max(ox), min(oy), max(oy)
    if x1 <= x0 or y1 <= y0:
        return
    features: list[dict[str, Any]] = []
    for i, (cx, cy, dia) in enumerate(bores):
        mm_x = (float(cx) - x0) / (x1 - x0) * w
        # Page fractions grow downward; a part's Y grows up.
        mm_y = (y1 - float(cy)) / (y1 - y0) * h
        measured = float(dia) / (x1 - x0) * w
        if abs(measured - diameter) > max(1.0, diameter * 0.15):
            return                  # a ring this size is not the hole the sheet names
        features.append({
            "kind": "hole", "id": f"h{i + 1}",
            "center": [round(mm_x, 2), round(mm_y, 2)],
            "diameter": diameter,
            "position_source": "read",
        })
    kept = [f for f in (ir_dict.get("features") or [])
            if isinstance(f, dict) and f.get("kind") != "hole"]
    ir_dict["features"] = kept + features
    meta = ir_dict.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["holes_from_vector_pdf"] = {"count": len(features), "diameter": diameter}


def adopt_stated_outline(
    ir: Any,
    *,
    cv_page: Path | None,
    ocr_text: str,
    vision_degraded: bool = False,
) -> tuple[Any, Any] | None:
    """Replace a PROPOSED outline with the one the drawing file states exactly.

    A vector PDF does not describe its part, it contains it. When the sidecar beside the
    rendered page carries a real loop -- `vector_pdf`, more than four points -- that is
    the boundary, and it outranks anything a vision model proposed about the shape. The
    sheet's own dimensions still set the SIZE: the loop is fitted onto the extent the IR
    already read, so this changes what the part IS, never how big it is.

    ON EVERY ROUTE, and that is the whole point of it living here. MEASURED 2026-09-12 on
    7098-TN: the lane extracted that outline correctly, wrote it to the sidecar, and the
    CV lane matched its prior at IoU 0.99 -- and the job still shipped an eight-segment
    staircase, because the drawing went down the hybrid VLM route while the code that
    turns the polygon into a profile lives in Pipeline A's binding hint. The exact
    boundary was read, written, used as a hint, and then the model was built from the
    invention anyway.

    This is the third instance of one mistake, and the other two are recorded a few
    hundred lines apart in this same file: above `_REPAIRABLE` ("Registering an operator
    is not the same as being able to reach it") and in `repair_unbuildable_geometry`
    ("ON EVERY ROUTE, and that is the whole point of it living here"). A capability
    wired into one lane is a capability the next drawing will not get.

    Only a loop of MORE than four points is adopted. Four points are a rectangle, which
    is what the IR already has, and a bbox fallback is exactly four -- so a sheet whose
    outline did not resolve says nothing here and is left alone.

    Returns ``(ir, report)`` re-verified against the new geometry, or ``None``.
    """
    if cv_page is None or ir is None:
        return None
    try:
        from vector_pdf import read_outline_sidecar

        from factory_kernel.ir_from_constraints import profile_to_mm
    except Exception:  # noqa: BLE001 — no vector lane: nothing is stated
        return None
    data = read_outline_sidecar(cv_page)
    if not isinstance(data, dict) or data.get("source") != "vector_pdf":
        return None
    polygon = data.get("polygon") or []
    if len(polygon) <= 4:
        return None

    ir_dict = ir.model_dump()
    entities = ir_dict.get("entities") or []
    if not entities:
        return None
    # The profile the part is extruded from; with one entity there is nothing to choose.
    target = None
    for op in ir_dict.get("ops") or []:
        if isinstance(op, dict) and op.get("kind") == "extrude" and op.get("profile"):
            target = str(op["profile"])
            break
    if target is None and len(entities) == 1:
        target = str(entities[0].get("id") or "")
    if not target:
        return None
    current = next((e for e in entities if str(e.get("id") or "") == target), None)
    if current is None:
        return None
    if str(current.get("kind")) == "polygon" and len(current.get("points") or []) > 4:
        return None                      # already carries a real profile

    # THE SIZE IS STILL THE SHEET'S. The loop says what the part is; the dimensions say
    # how big, and those are read evidence that a traced boundary does not outrank.
    w = h = 0.0
    for dim in ir_dict.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        eid, _, prop = str(dim.get("target") or "").partition(".")
        if eid != target:
            continue
        try:
            value = float(dim.get("value"))
        except (TypeError, ValueError):
            continue
        if prop == "w" and value > 0:
            w = value
        elif prop == "h" and value > 0:
            h = value
    if w <= 0 or h <= 0:
        try:
            w = w or float(current.get("width") or 0.0)
            h = h or float(current.get("height") or 0.0)
        except (TypeError, ValueError):
            return None
    if w <= 0 or h <= 0:
        return None

    points = profile_to_mm([(float(p[0]), float(p[1])) for p in polygon], w, h)
    if not points or len(points) <= 4:
        return None
    ir_dict["entities"] = [
        ({"kind": "polygon", "id": target, "points": points}
         if str(e.get("id") or "") == target else e)
        for e in entities
    ]
    meta = ir_dict.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["outline_from_vector_pdf"] = {
            "points": len(points), "replaced": str(current.get("kind")),
        }
    _adopt_stated_bores(ir_dict, data, polygon, w, h, ocr_text)
    parsed = parse_sketch_ir(ir_dict)
    if parsed.ir is None:
        return None
    fresh = verify_with_reprojection(
        parsed.ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=vision_degraded
    )
    return parsed.ir, fresh


def finalize_verified(
    ir: Any,
    report: Any,
    *,
    ocr_text: str,
    vision_degraded: bool = False,
    extra_meta: dict[str, Any] | None = None,
    apply_clarify: bool = True,
    cv_page: Path | None = None,
    repair: bool = True,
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
    # BEFORE THE REPAIR, because a repair asked to fix a proposed outline is answering
    # the wrong question when the file states the real one. Every route returns through
    # here, which is the only reason the exact boundary reaches the part at all.
    stated = adopt_stated_outline(
        ir, cv_page=cv_page, ocr_text=ocr_text, vision_degraded=vision_degraded
    )
    if stated is not None:
        ir, report = stated

    if repair:
        # Before the report is stamped: a repair accepted here is the model the operator
        # gets, and the report stamped with it must be the one that judged it.
        repaired = repair_unbuildable_geometry(
            ir, report, ocr_text=ocr_text, cv_page=cv_page, vision_degraded=vision_degraded
        )
        if repaired is not None:
            ir, report = repaired

    ir_dict = ir.model_dump()
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["verify_report"] = report.to_dict()
        stamp_ocr_text(ir_dict["metadata"], ocr_text)
        if vision_degraded:
            ir_dict["metadata"]["vision_degraded"] = True
        if extra_meta:
            ir_dict["metadata"].update(extra_meta)
    if apply_clarify and not report.ok:
        ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
    # Two parts drawn side by side are two parts. Everything from here down treats an IR
    # as ONE, so a sheet carrying both would emit their union — measured on
    # normaldrawing_2 as a 120 x 110 solid that is neither of the two parts on the page.
    # Split on geometry (non-touching added bodies), keep the largest, name the rest.
    ir_dict, split_notes = split_disjoint_bodies(ir_dict)
    if split_notes:
        ir_dict["clarify"] = [
            *(ir_dict.get("clarify") or []),
            *[c.model_dump() for c in split_notes],
        ]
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
    worth having in one place, and now it is: `repair_verifies_better`, so a repair can
    never lower what it was invoked to raise, and the two entry points cannot drift.

    Returns ``(parsed, report, True)`` on acceptance, otherwise ``None`` — the caller
    keeps what it had.
    """
    if not candidate_ir:
        return None
    merged = merge_sketch_ir(candidate_ir, payload) if merge else candidate_ir
    parsed = parse_sketch_ir(merged)
    # See `repair_unbuildable_geometry`: a repair that raises its own clarify is not an
    # invalid IR, and `ok` cannot tell the two apart.
    if parsed.ir is None:
        return None
    report = verify_with_reprojection(parsed.ir, cv_page=cv_page, ocr_text=ocr_text)
    if repair_verifies_better(current_report, report, parsed.clarify):
        return parsed, report, True
    return None


def _merge_notes_result(result: ValidationResult, notes: list[dict[str, Any]]) -> ValidationResult:
    if not notes or result.ir is None:
        return result
    merged = _merge_soft_notes(result.ir.model_dump(), notes)
    return parse_sketch_ir(merged)
