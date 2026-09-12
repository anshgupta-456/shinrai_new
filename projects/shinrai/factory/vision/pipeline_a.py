"""Pipeline A — deterministic drawing parse → SketchIR (no VLM).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from callout_reread import apply_callout_reread, callout_reread_enabled
from dispatch import DispatchResult, InputKind, classify_input
from engineering_parser import DrawingParseResult, cv_backend_status, parse_drawing_pages
from engineering_parser.ink_dimensions import detect_dimension_lines, ink_dimensions_enabled
from engineering_parser.ink_faces import ink_faces_enabled, part_face
from factory_kernel.cad_j_repair import repair_ir_from_verify
from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.dimension_binding import ExtentBinding, Span, bind_plate_extent, positioned_linears
from factory_kernel.ink_holes import InkHolePx, InkHoles, holes_from_ink
from factory_kernel.switches import switch_on
from vector_pdf import (
    VectorPage,
    extract_vector_page,
    vector_bores,
    vector_outline,
    vector_pdf_enabled,
    vector_regions,
    write_outline_sidecar,
)
from factory_kernel.cad_workspace import build_cad_workspace
from callout_reread import regions_in_pixels
from engineering_parser.material_reread import (
    material_reread_enabled,
    reread_material_gauge,
    zoomed_crop_reader,
)
from engineering_parser.vertical_text import (
    reread_vertical_regions,
    rewrite_ocr_text,
    rotated_crop_reader,
    vertical_reread_enabled,
)
from factory_kernel.clarify_policy import always_emit, is_blocking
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


def _units_per_px(image_path: Path) -> float:
    """Region bbox units per rendered pixel: PDF points at the render DPI, else pixels."""
    if Path(image_path).suffix.lower() != ".pdf":
        return 1.0
    try:
        dpi = float(os.environ.get("FACTORY_SKETCH_RENDER_DPI", "200"))
    except (TypeError, ValueError):
        dpi = 200.0
    return 72.0 / dpi if dpi > 0 else 1.0


def extent_binding_enabled() -> bool:
    return switch_on("FACTORY_EXTENT_BINDING", default=True)


def _vector_page_for(image_path: Path) -> VectorPage | None:
    """Page 1 of a vector PDF as exact ink, or None (not a PDF, disabled, a scan)."""
    if not vector_pdf_enabled() or Path(image_path).suffix.lower() != ".pdf":
        return None
    vp = extract_vector_page(image_path, 0)
    if vp is None or not vp.is_drawing:
        return None
    return vp


def ink_holes_enabled() -> bool:
    return switch_on("FACTORY_INK_HOLES", default=True)


def _extent_binding_hint(
    pages: list[Path], image_path: Path, parse: DrawingParseResult,
    vector: VectorPage | None = None,
    ocr_text: str = "",
) -> tuple[ExtentBinding | None, InkHoles | None, str, list[tuple[float, float]] | None, float | None]:
    """``(extent binding, ink holes)`` for page 1 — the ink lane's evidence for the plate.

    The outline is the vector PDF's exact ink when there is one, else the face the
    THICK strokes enclose, else the raster contour; whichever it is, it is left beside
    the rendered page for the §6 mask. Dimension lines bind numbers to spans and give a
    scale; the face's circular holes become holes at that scale. ``(None, None)``
    whenever the page cannot be read: the caller keeps the old guess.

    The third element names WHICH lane found the outline — ``vector``, ``ink_faces``,
    ``contour`` or ``none``. A positional reading is only as good as the outline it was
    measured against, and ``contour`` is the blob-tracing fallback, so a caller weighing
    this evidence against another has to be able to tell them apart."""
    if not extent_binding_enabled() or not pages:
        return None, None, "none", None, None
    page = Path(pages[0])
    if page.suffix.lower() == ".pdf" or not page.is_file():
        return None, None, "none", None, None
    try:
        from PIL import Image

        outline_bbox = None
        outline_px: tuple[float, float] | None = None
        face = None
        # WHICH lane found the outline. A positional reading is only as good as the
        # outline it was positioned against, and `contour` is the blob-tracing
        # fallback — it closes gaps and takes the largest contour, so leaders and
        # extension lines join the shape. Callers that weigh this read against
        # another need to be able to tell those apart.
        outline_source = "none"
        # The measured PROFILE, normalised to the page. `detect_part_outline` documents
        # its points as normalised page coordinates and that was verified against a real
        # sheet (6 corners, aspect 2.215 vs a true 2.131).
        #
        # THE VECTOR LANE'S SPACE IS NOW CONFIRMED and it joins. It was held back because
        # each lane's polygon was in its own space and only the contour lane's had been
        # checked; ink_faces still waits its turn. MEASURED 2026-09-12 on 7098-TN: the
        # heavy ink chains into six vertices which, carried through `profile_to_mm`,
        # land on (0,210) (338,210) (338,80) (220,80) (120,0) (0,10) -- every one of
        # them within 0.1 mm of what the drawing dimensions, diagonal and 10 mm taper
        # included. That is the same normalised, y-down page frame the contour lane
        # uses, which is the fact this was waiting on.
        #
        # It matters because the bounding box is not the part: TN's box carries the
        # diagonal corner as solid material, and the sheet states the real boundary
        # exactly. Reading it and then quoting its box throws away the one lane that
        # cannot be wrong.
        outline_poly: list[tuple[float, float]] | None = None
        if vector is not None:
            bbox, polygon, _notes = vector_outline(vector)
            if bbox is not None and polygon is not None:
                outline_bbox = bbox
                outline_source = "vector"
                write_outline_sidecar(
                    page, polygon, bbox, (vector.width_pt, vector.height_pt),
                    bores=vector_bores(vector, polygon),
                )
                # Same rule the contour lane applies: a profile is worth carrying only
                # when it says something a rectangle does not. Four points ARE the
                # rectangle -- and a bbox fallback is exactly four.
                from engineering_parser.geometry_cv import PROFILE_MAX_CORNERS

                if 4 < len(polygon) <= PROFILE_MAX_CORNERS:
                    outline_poly = [(float(x), float(y)) for x, y in polygon]
        if outline_bbox is None and ink_faces_enabled():
            # The raster ink lane: the face the THICK lines enclose, as a clean polygon.
            face, _face_notes = part_face(page)
            if face is not None:
                outline_bbox = face.bbox
                outline_source = "ink_faces"
                # A dimension measures to the stroke's centreline; the face is its inner
                # edge. Measure the part where the draughtsman did.
                outline_px = face.centerline_px_extent
                write_outline_sidecar(
                    page, face.polygon, face.bbox,
                    (float(face.page_px[0]), float(face.page_px[1])), source="ink_faces",
                )
        if outline_bbox is None:
            from engineering_parser.geometry_cv import detect_part_outline

            from factory_kernel.ir_from_constraints import labelled_overall

            # What the sheet SAYS its part measures picks which contour is that part;
            # without it the largest survivor wins, and on a bordered sheet that is
            # the dimension-line cluster or the frame (MEASURED 2026-09-11).
            _read = labelled_overall(ocr_text or "")
            _expect = (_read[0] / _read[1]) if (_read and _read[1] > 0) else None
            outline, _rejected, _notes = detect_part_outline(page, expect_aspect=_expect)
            if outline is None:
                return None, None, "none", None, None
            outline_bbox = outline.bbox
            outline_source = "contour"
            from engineering_parser.geometry_cv import PROFILE_MAX_CORNERS

            if (not outline.is_rectangular
                    and 4 < outline.corner_count <= PROFILE_MAX_CORNERS):
                outline_poly = list(outline.points)
        with Image.open(page) as im:
            page_px = im.size
        # WHAT THE DRAWING'S PROPORTIONS ARE, in physical terms -- page fractions have a
        # different scale on each axis. Carried to the plate resolver so a labelled
        # pair the doc lane wrote the wrong way round can be oriented by the ink.
        drawn_aspect: float | None = None
        if outline_bbox is not None and page_px[0] > 0 and page_px[1] > 0:
            _dbw = (outline_bbox[2] - outline_bbox[0]) * page_px[0]
            _dbh = (outline_bbox[3] - outline_bbox[1]) * page_px[1]
            drawn_aspect = (_dbw / _dbh) if _dbh > 0 else None
        linears = positioned_linears(
            parse.dimensions or [], page_px, units_per_px=_units_per_px(image_path)
        )
        # Slice two of the ink lane: the dimension lines, so a number is bound to the
        # span it measures and the outline's pixel extent gets a scale.
        spans: list[Span] = []
        if ink_dimensions_enabled():
            lines, _line_notes = detect_dimension_lines(page)
            spans = [
                Span(axis=l.axis, start=l.start, end=l.end, span_px=l.span_px,
                     source=getattr(l, "source", "ink_span"))
                for l in lines
            ]
        if outline_px is None:
            outline_px = (
                (outline_bbox[2] - outline_bbox[0]) * page_px[0],
                (outline_bbox[3] - outline_bbox[1]) * page_px[1],
            )
        # The view sharing the primary's rows is the side view; the thick ink inside it
        # is the part's depth as drawn. Bound like the extent: a span across it, or the
        # scale over its pixels.
        side_extent = side_px = None
        if side_view_depth_enabled():
            side = _side_view_extent(page, outline_bbox)
            if side is not None:
                side_extent, side_px = side
        binding = bind_plate_extent(
            outline_bbox, linears, page=1, spans=spans, outline_px=outline_px,
            side_extent=side_extent, side_px=side_px,
        )

        # Slice three: the holes the sheet DREW, at that scale. A scale from the
        # dimension lines is preferred; failing that, the bound extent over the
        # outline's pixels is one — the same measurement from the other end.
        holes: InkHoles | None = None
        if ink_holes_enabled():
            px_per_mm: float | None = binding.scale.px_per_mm if binding.scale else None
            if not px_per_mm:
                if binding.width is not None and binding.width.value > 0:
                    px_per_mm = outline_px[0] / binding.width.value
                elif binding.height is not None and binding.height.value > 0:
                    px_per_mm = outline_px[1] / binding.height.value

            # The lane used to be GATED on the thick-line face — no face, no holes, and no
            # record of why. That coupled hole placement to a lane measured at 41 % coverage
            # on printed drawings and 30 % overall, so every drawing the face missed lost its
            # holes silently (complex_drawing_1, 2026-09-05: 244 interior fragments, no face,
            # nine holes dimensioned by the reader and none placed by anyone).
            #
            # A frame does not need the face. By this point `outline_bbox` is whichever
            # boundary was found — vector ink, the face, or the contour — because the
            # function has already returned when there was none. So the face now decides
            # only WHERE THE CIRCLES COME FROM, not whether holes may be placed at all.
            source: str
            if face is not None:
                holes_px = [InkHolePx(h.center, h.radius_px, h.circularity) for h in face.holes]
                frame_px = face.centerline_px_bbox
                stroke = face.stroke_px
                source = "ink_face"
            else:
                from engineering_parser.circles import detect_circles
                from engineering_parser.hole_symbols import (
                    hole_symbols_enabled,
                    match_hole_symbols,
                )

                # The hole MARK before the circle. Measured on complex_drawing_1: Hough
                # returns nothing at every accumulator down to 105 and floods above it —
                # 241 circles at 60, none hole-sized — while matching the drawn ring-plus-
                # centre-cross finds 32 inside the plate against the 35.5 the STL's own
                # volume deficit implies. 90 % of the budget, against 0 % or 1800 %.
                marks = match_hole_symbols(page) if hole_symbols_enabled() else None
                if marks is not None and marks.symbols:
                    holes_px = [
                        # the drawn ring is a SYMBOL: position and count only, never a
                        # diameter — the printed callout owns that.
                        InkHolePx(m.center_norm, m.radius_px, 1.0)
                        for m in marks.symbols
                    ]
                    found = None
                else:
                    found = detect_circles(page)
                    holes_px = [
                        # a Hough circle is round by construction
                        InkHolePx((c.cx / page_px[0], c.cy / page_px[1]), c.radius, 1.0)
                        for c in found.circles
                    ]
                frame_px = (
                    outline_bbox[0] * page_px[0], outline_bbox[1] * page_px[1],
                    outline_bbox[2] * page_px[0], outline_bbox[3] * page_px[1],
                )
                stroke = 0.0
                if found is None:
                    source = "hole_symbols"
                else:
                    source = "cv_circles" if found.available else "cv_unavailable"
            holes = holes_from_ink(
                holes_px,
                frame_px=frame_px,
                page_px=(float(page_px[0]), float(page_px[1])),
                px_per_mm=px_per_mm,
                stroke_px=stroke,
                ocr_text=ocr_text,
            )
            # Provenance, always: a hole placed from a face and one placed from a Hough
            # circle are not the same evidence, and the record has to say which it was.
            holes.notes.append(f"source={source}")
        return binding, holes, outline_source, outline_poly, drawn_aspect
    except Exception:  # noqa: BLE001 — a hint, never a gate
        return None, None, "none", None, None


def side_view_depth_enabled() -> bool:
    return switch_on("FACTORY_SIDE_VIEW_DEPTH", default=True)


def _side_view_extent(page: Path, primary: tuple[float, float, float, float]):
    """The thick-ink extent of the view that shares the primary's rows and sits beside
    it — the side view — as ``(normalised bbox, pixel extent)``, or None."""
    from engineering_parser.ink_faces import thick_extent_within
    from engineering_parser.view_segment import segment_views

    regions, _notes = segment_views(page)
    px0, py0, px1, py1 = primary
    best = None
    for r in regions:
        bx0, by0, bx1, by1 = r.bbox
        if r.role != "horizontal":
            continue
        if bx1 <= px0 or bx0 >= px1:  # beside the primary, not over it
            gap = min(abs(bx0 - px1), abs(px0 - bx1))
            if best is None or gap < best[0]:
                best = (gap, r.bbox)
    if best is None:
        return None
    return thick_extent_within(page, best[1])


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
    # A vector PDF's own text runs are positioned regions with no OCR in the loop; they
    # stand in only when the ingest supplied none, so a lane that already positioned
    # its text is never second-guessed.
    vector = _vector_page_for(image_path)
    if vector is not None and not regions and vector.texts:
        regions = vector_regions(vector)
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

    # A vertical dimension is written as rotated text and read the wrong way up: measured
    # on the corpus, `099` is the plate's 660 and `991`/`0911` — the values the 2026-09-04
    # re-score blamed for a 495 x 660 part reading as 991 x 911 — are the same error. This
    # runs BEFORE the parse, because the parse takes its values from the page text.
    vertical_notes: list[str] = []
    if vertical_reread_enabled():
        px_regions = regions_in_pixels(regions, _units_per_px(Path(selected_pages[0])))
        reader = rotated_crop_reader(Path(selected_pages[0]))
        fixed, vertical_notes = reread_vertical_regions(px_regions, reader)
        # The re-read worked on pixel copies; carry only the TEXT back to the originals so
        # every downstream reader keeps the bbox convention it was handed.
        by_index = {n: r for n, r in enumerate(fixed) if r.get("text_before_rotation")}
        if by_index:
            regions = [
                {**region, "text": by_index[n]["text"],
                 "text_before_rotation": by_index[n]["text_before_rotation"],
                 "source": "vertical_reread"}
                if n in by_index and isinstance(region, dict) else region
                for n, region in enumerate(regions)
            ]
            ocr_text, text_notes = rewrite_ocr_text(ocr_text, regions)
            vertical_notes += text_notes

    # The sheet gauge is the one number that sets material cost, and the whole-page read
    # does not return it at ANY render resolution — measured at 200/300/400 dpi on
    # normaldrawing_1, whose `材 料：3.2t` never appears. Cropped to its own title block
    # and enlarged, it does. See `material_reread`.
    material_notes: list[str] = []
    sheet_gauge: float | None = None
    if material_reread_enabled() and "t=" not in (ocr_text or ""):
        gauge, material_notes = reread_material_gauge(
            regions_in_pixels(regions, _units_per_px(Path(selected_pages[0]))),
            zoomed_crop_reader(Path(selected_pages[0])),
        )
        # Passed as a VALUE, never appended to `ocr_text`. Measured 2026-09-06: appending
        # `t=3.2` put a `t=` inside the 40-character window `_wxh_has_outline_context`
        # reads, which handed a stock-note callout the outline context it does not have —
        # and normaldrawing_1's plate went straight back to 51 x 40.
        sheet_gauge = gauge

    # ── Feature Recognition (deterministic lane) ──────────────────────────────
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        if material_notes:
            st.note(
                "title-block gauge: " + ", ".join(material_notes[:6]),
                ja="表題欄から板厚を読み直しました。",
            )
        if vertical_notes:
            st.note(
                "vertical re-read: " + ", ".join(vertical_notes[:8]),
                ja="縦書き寸法を180度回転して読み直しました。",
            )
        parse = parse_drawing_pages(selected_pages, ocr_text, regions=regions)
        if callout_reread_enabled():
            # §3.2 — a full-resolution second look at page 1's unresolved callouts.
            reread_notes = apply_callout_reread(
                parse, page=Path(selected_pages[0]), regions=regions,
                ocr_text=ocr_text, units_per_px=_units_per_px(image_path),
            )
            st.note(
                f"callout re-read: {', '.join(reread_notes[:8])}",
                ja="寸法注記の再読込を実行しました。",
            )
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

    # The ink lane's evidence for the plate — outline, bound extent, scale, drawn holes —
    # computed BEFORE the constraint stage, because a pattern the text cannot place but
    # the sheet drew must not block CAD planning on a missing pitch.
    positioned, ink_holes, outline_source, outline_poly, drawn_aspect = _extent_binding_hint(
        selected_pages, image_path, parse, vector=vector, ocr_text=ocr_text
    )
    drawn_holes = len(ink_holes.features) if ink_holes is not None else 0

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
            drawn_holes=drawn_holes,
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

    # An unresolved constraint used to end the run here, with an IR carrying NO entities
    # — so the operator got a clarify list and no geometry to check it against. Under the
    # always-emit directive (clarify_policy, 2026-09-05) the workspace's verdict becomes a
    # WORKLIST that rides on a best-estimate model instead of replacing it: the run
    # continues to Base Feature, and the unresolved codes travel with the IR so nothing
    # downstream can mistake this for a clean read.
    emit_under_review = always_emit()
    review_clarify: list[dict[str, str]] = []
    if not workspace.task_understood:
        if not emit_under_review:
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
        review_clarify = workspace.clarify_items()

    # ── Base Feature ──────────────────────────────────────────────────────────
    with rec.stage(StageId.BASE_FEATURE) as st:
        # The plate extent read by WHERE the numbers sit (dimension_binding) — the
        # answer to 991 x 911 on a 495 x 660 part — and the holes the sheet drew, both
        # computed above the constraint stage. None keeps the largest-linears guess.
        ir_dict, conf = ir_from_constraints(
            graph, ocr_text, positioned=positioned, ink_holes=ink_holes,
            sheet_gauge=sheet_gauge, profile_points=outline_poly,
            drawn_aspect=drawn_aspect,
        )
        st.set_input(refs=[A_CONSTRAINT_GRAPH, A_OCR_TEXT])
        if vector is not None and isinstance(ir_dict, dict):
            meta = ir_dict.setdefault("metadata", {})
            if isinstance(meta, dict):
                meta["vector_pdf"] = {
                    "segments": len(vector.segments),
                    "texts": len(vector.texts),
                    "notes": list(vector.notes),
                }
        if positioned is not None:
            st.note(
                "plate extent binding: "
                + (f"width={positioned.width.value} ({positioned.width.side})" if positioned.width else "width=unbound")
                + ", "
                + (f"height={positioned.height.value} ({positioned.height.side})" if positioned.height else "height=unbound")
                + f"; {', '.join(positioned.notes)}",
                ja="外形寸法を寸法記入位置から結び付けました。",
            )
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
                "outline_source": outline_source,
                **({k: v for k, v in (cv_meta or {}).items() if k.startswith("cv_")}),
            }
        )
        if review_clarify:
            ir_dict["metadata"]["emitted_under_review"] = True

    # The workspace's unresolved constraints ride ON the model rather than instead of
    # it. They are appended, never substituted for what the lanes already reported, so
    # the operator's worklist is the union of everything still open.
    if review_clarify:
        existing = [c for c in (ir_dict.get("clarify") or []) if isinstance(c, dict)]
        seen = {str(c.get("code") or "") for c in existing}
        ir_dict["clarify"] = existing + [
            c for c in review_clarify if str(c.get("code") or "") not in seen
        ]

    parsed = parse_sketch_ir(ir_dict)
    # `parsed.ir`, NOT `parsed.ok`. `parse_sketch_ir` reports ok=False for ANY clarify,
    # so an IR that honestly carries a review note was bounced here as if it had failed
    # to parse -- never verified, never checked for parity, never allowed to skip the
    # VLM. MEASURED 2026-09-12 on 162-260701-940-BIN: Pipeline A read an 80 x 150 plate
    # with its two 長穴 located by the sheet's own 25 | 100 | 25 chain, an IR that
    # verifies at 1.0 with no issues, and this line handed it to a vision model that saw
    # no features at all. The part shipped as an unbroken plate. Whether a clarify
    # should keep the VLM in play is the gate's question below, and it asks it.
    # (Third instance of the same trap: `repair_unbuildable_geometry` and
    # `try_verified_repair` in factory_pipeline record the first two.)
    if parsed.ir is None:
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
    # A HARD clarify names something the sheet did not state and a vision model might
    # still see, so it keeps the VLM in play exactly as before. A SOFT one is a review
    # note -- a placed feature, a material to confirm -- and does not, or a correct
    # reading would be discarded for the sake of a note attached to it.
    _codes = [str(c.code) for c in (parsed.ir.clarify or [])]
    if report.ok and qa.ok and combined_conf >= MIN_CONF and not is_blocking(_codes):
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
